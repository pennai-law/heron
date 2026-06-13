"""Course Slack Bot - RAG-powered teaching assistant."""

import csv
import io
import json
import os
import random
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Optional

from slack_sdk import WebClient

# Add project root to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

import re

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from bot.config import (
    ADMIN_CHANNEL_ID,
    ALLOWED_CHANNELS,
    DEFAULT_MODEL,
    PRIVACY_NOTICE,
    RATE_LIMIT_PER_DAY,
    SLACK_APP_TOKEN,
    SLACK_BOT_TOKEN,
)
from bot.course_config import get_config
from bot.analytics import (
    log_query,
    log_feedback,
    reset_analytics,
    check_rate_limit,
    categorize_question,
)
from bot.rag.generator import generate_answer
from bot.rag.retriever import retrieve_chunks

# Load course configuration
_course_config = get_config()

app = App(token=SLACK_BOT_TOKEN)

# Persistent storage paths
DATA_DIR = Path(__file__).parent.parent / "data"
PRIVACY_STATE_FILE = DATA_DIR / "privacy_state.json"
ADMIN_STATE_FILE = DATA_DIR / "admin_state.json"

# Admin user IDs (can be extended via config)
ADMIN_USERS = set(
    u.strip() for u in os.environ.get("ADMIN_USERS", "").split(",") if u.strip()
)

# Models organized by quality tier for experimentation
AVAILABLE_MODELS = {
    "Tier 1 - Best quality": [
        "anthropic/claude-opus-4-8",
        "gpt-5.5",
        "gemini/gemini-2.5-pro",
    ],
    "Tier 2 - Great quality, faster": [
        "anthropic/claude-sonnet-4-6",
        "gpt-5.4-mini",
    ],
    "Tier 3 - Good and fast": [
        "gemini/gemini-3.5-flash",
        "anthropic/claude-haiku-4-5",
        "gpt-5.4-nano",
    ],
}

# Flat list for validation
ALL_MODELS = [model for models in AVAILABLE_MODELS.values() for model in models]


def _load_privacy_state() -> set:
    """Load users who have seen the privacy notice."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if PRIVACY_STATE_FILE.exists():
        with open(PRIVACY_STATE_FILE) as f:
            data = json.load(f)
            return set(data.get("seen_users", []))
    return set()


def _save_privacy_state(seen_users: set):
    """Save users who have seen the privacy notice."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(PRIVACY_STATE_FILE, "w") as f:
        json.dump({"seen_users": list(seen_users)}, f)


def _load_admin_state() -> dict:
    """Load admin state (current model, etc.)."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if ADMIN_STATE_FILE.exists():
        try:
            with open(ADMIN_STATE_FILE) as f:
                state = json.load(f)
                # Validate saved model is in allowed list, otherwise reset to default
                saved_model = state.get("model", "")
                if saved_model not in ALL_MODELS:
                    print(f"Saved model '{saved_model}' not in allowed list, resetting to {DEFAULT_MODEL}")
                    state["model"] = DEFAULT_MODEL
                    _save_admin_state(state)
                print(f"Loaded admin state from {ADMIN_STATE_FILE}: {state}")
                return state
        except Exception as e:
            print(f"ERROR loading admin state: {e}")
    return {"model": DEFAULT_MODEL}


def _save_admin_state(state: dict):
    """Save admin state."""
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(ADMIN_STATE_FILE, "w") as f:
            json.dump(state, f, indent=2)
        print(f"Admin state saved to {ADMIN_STATE_FILE}: {state}")
    except Exception as e:
        print(f"ERROR saving admin state: {e}")


# Load persistent state
_seen_privacy_notice: set = _load_privacy_state()
_admin_state: dict = _load_admin_state()

# Varied acknowledgment messages (from course config)
THINKING_MESSAGES = _course_config.bot.thinking_messages


def _get_help_text() -> str:
    """Generate help text from course config."""
    bot = _course_config.bot
    course = _course_config.course
    capabilities = "\n".join(f"• {cap}" for cap in bot.capabilities)

    return f"""Hi! I'm {bot.name}, the {_course_config.ui.assistant_title} bot for this course.

*Why "{bot.name}"?*
{bot.backstory}
*What I can help with:*
{capabilities}

*How I work:*
I search through the assigned course readings to find relevant passages, then answer your question with citations to specific pages. If your question goes beyond the readings, I'll let you know and share what I can from general {course.subject_area} knowledge.

*Tips:*
• Ask specific questions for the best answers
• I'll cite page numbers so you can find the source material
• Reply in a thread if you have follow-up questions
• React with 👍 or 👎 to give feedback on my answers

*Keep in mind:*
• I can't help with graded assignments
• I don't give legal advice for real situations
• When in doubt, ask in class or office hours!"""


def is_dm(channel_type: str) -> bool:
    """Check if the message is a direct message."""
    return channel_type in ("im", "mpim")


def is_allowed_channel(channel_id: str) -> bool:
    """Check if the channel is in the allowlist."""
    return channel_id in ALLOWED_CHANNELS


def strip_bot_mention(text: str) -> str:
    """Remove bot mention from the beginning of text."""
    # Remove <@USERID> pattern
    return re.sub(r"^<@[A-Z0-9]+>\s*", "", text).strip()


def handle_question(
    question: str,
    user_id: str,
    say: Callable,
    is_first_dm: bool = False,
    thread_ts: Optional[str] = None,
    channel_id: Optional[str] = None,
    client: Optional[WebClient] = None,
) -> None:
    """
    Process a question through the RAG pipeline.

    Args:
        question: User's question (with bot mention stripped)
        user_id: Slack user ID
        say: Slack say function
        is_first_dm: Whether to show privacy notice
        thread_ts: Thread timestamp (if in a thread)
        channel_id: Channel ID (for fetching thread history)
        client: Slack client (for fetching thread history)
    """
    # Show privacy notice on first DM
    if is_first_dm:
        say(f"_{PRIVACY_NOTICE}_", thread_ts=thread_ts)

    # Quick ping/pong test
    if re.search(r"\bping\b", question, re.IGNORECASE):
        say("pong", thread_ts=thread_ts)
        return

    # Help command
    if re.search(r"^(help|what can you do|what do you do|who are you)\??$", question, re.IGNORECASE):
        help_text = _get_help_text()
        say(help_text, thread_ts=thread_ts)
        return

    # Exam cutoff check
    config = get_config()
    if config.exam_cutoff and config.exam_cutoff.enabled:
        from zoneinfo import ZoneInfo
        now = datetime.now(ZoneInfo(config.exam_cutoff.timezone_name))
        if now >= config.exam_cutoff.dt:
            say(config.exam_cutoff.message, thread_ts=thread_ts)
            return

    # Check rate limit (admins exempt; RATE_LIMIT_PER_DAY <= 0 means unlimited)
    if RATE_LIMIT_PER_DAY > 0 and not is_admin(user_id):
        is_allowed, remaining = check_rate_limit(user_id, RATE_LIMIT_PER_DAY)
        if not is_allowed:
            say(
                f"You've reached your daily limit of {RATE_LIMIT_PER_DAY} questions. "
                "Your limit resets in 24 hours. For urgent questions, please ask in class or office hours.",
                thread_ts=thread_ts,
            )
            return

    # Get current model for acknowledgment message
    current_state = _load_admin_state()
    model = current_state.get("model", DEFAULT_MODEL)
    model_short = model.split("/")[-1]  # Remove provider prefix for display

    # Send immediate acknowledgment with model info
    say(f"_{random.choice(THINKING_MESSAGES)}_ (`{model_short}`)", thread_ts=thread_ts)
    print(f"Processing question from {user_id}: {question[:100]}...")

    try:
        # Fetch conversation history if in a thread
        conversation_history = None
        print(f"Thread context check: thread_ts={thread_ts}, channel_id={channel_id}, has_client={client is not None}")
        if thread_ts and channel_id and client:
            conversation_history = _get_thread_history(client, channel_id, thread_ts)
            if conversation_history:
                print(f"Found {len(conversation_history)} previous exchanges in thread")
                for i, item in enumerate(conversation_history):
                    print(f"  Exchange {i}: Q={item['question'][:50]}... A={item['answer'][:50]}...")
            else:
                print("No conversation history found in thread")

        # Retrieve relevant chunks
        chunks, has_relevant = retrieve_chunks(
            query=question,
            access_level="class",  # TODO: Check user role for staff access
        )

        print(f"Retrieved {len(chunks)} chunks, has_relevant={has_relevant}")
        print(f"Using model: {model} (from file: {current_state})")
        answer = generate_answer(
            question=question,
            chunks=chunks,
            has_relevant=has_relevant,
            model=model,
            conversation_history=conversation_history,
        )

        # Send answer and get message timestamp for feedback tracking
        result = say(answer, thread_ts=thread_ts)
        message_ts = result.get("ts", "") if isinstance(result, dict) else ""

        # Log query for analytics
        log_query(
            user_id=user_id,
            question=question,
            channel_id=channel_id or "",
            message_ts=message_ts,
            chunks_retrieved=len(chunks),
            has_relevant=has_relevant,
            model=model,
            in_thread=bool(conversation_history),
        )

    except Exception as e:
        print(f"Error processing question: {e}")
        say(
            "I encountered an error processing your question. "
            "Please try again or ask in class/office hours.",
            thread_ts=thread_ts,
        )


def _get_thread_history(client, channel_id: str, thread_ts: str) -> list:
    """
    Fetch previous Q&A exchanges from a thread.

    Returns list of {"question": str, "answer": str} dicts.
    """
    try:
        print(f"Fetching thread history: channel={channel_id}, thread_ts={thread_ts}")

        result = client.conversations_replies(
            channel=channel_id,
            ts=thread_ts,
            limit=20,
        )

        messages = result.get("messages", [])
        print(f"Thread has {len(messages)} messages")

        if len(messages) <= 1:
            print("Only 1 message in thread, no history")
            return []

        # Get bot's user ID for identifying bot messages
        bot_info = client.auth_test()
        bot_user_id = bot_info.get("user_id", "")
        print(f"Bot user ID: {bot_user_id}")

        # Parse messages into Q&A pairs
        history = []
        current_question = None

        for msg in messages[:-1]:  # Exclude the current message
            msg_user = msg.get("user", "")
            text = msg.get("text", "").strip()

            print(f"  Message from {msg_user}: {text[:50]}...")

            # Skip thinking messages and empty messages
            if not text or (text.startswith("_") and text.endswith("_")):
                print("    Skipping (empty or thinking message)")
                continue

            if msg_user == bot_user_id:
                # This is a bot response
                if current_question:
                    # Remove sources and model attribution for context
                    answer = text.split("\n\n**Sources:**")[0]
                    answer = answer.split("\n\n_Model:")[0]
                    history.append({
                        "question": current_question,
                        "answer": answer[:500],  # Truncate long answers
                    })
                    print(f"    Added Q&A pair to history")
                    current_question = None
            else:
                # This is a user question
                current_question = strip_bot_mention(text)
                print(f"    Set current question: {current_question[:50]}...")

        print(f"Final history has {len(history)} exchanges")
        return history

    except Exception as e:
        print(f"Error fetching thread history: {e}")
        import traceback
        traceback.print_exc()
        return []


@app.event("app_mention")
def handle_mention(event, say, logger, client):
    """Handle @mentions of the bot in channels."""
    channel_id = event.get("channel", "unknown")
    user_id = event.get("user", "unknown")
    text = event.get("text", "")
    thread_ts = event.get("thread_ts") or event.get("ts")  # Use thread_ts if in thread, else message ts

    print(f"Event: app_mention | Channel: {channel_id} | User: {user_id}")

    # Check allowlist for channel messages
    if not is_allowed_channel(channel_id):
        print(f"Channel {channel_id} not in allowlist, ignoring mention")
        return

    # Strip bot mention and process question
    question = strip_bot_mention(text)
    if question:
        handle_question(
            question,
            user_id,
            say,
            thread_ts=thread_ts,
            channel_id=channel_id,
            client=client,
        )


@app.event("message")
def handle_message(event, say, logger, client):
    """Handle direct messages."""
    channel_id = event.get("channel", "unknown")
    channel_type = event.get("channel_type", "")
    user_id = event.get("user", "unknown")
    subtype = event.get("subtype")
    text = event.get("text", "")
    thread_ts = event.get("thread_ts") or event.get("ts")

    print(f"Event: message | Channel: {channel_id} | Type: {channel_type} | User: {user_id}")

    # Ignore bot messages and message changes
    if subtype is not None:
        return

    # Only handle DMs here (channel mentions handled by app_mention)
    if not is_dm(channel_type):
        return

    # Only admins can DM the bot directly
    if not is_admin(user_id):
        say("I'm only available in the course channel. Please ask your question there so other students can benefit from the discussion!")
        return

    # Check if first DM from this user
    is_first = user_id not in _seen_privacy_notice
    if is_first:
        _seen_privacy_notice.add(user_id)
        _save_privacy_state(_seen_privacy_notice)

    # Process the question
    if text.strip():
        handle_question(
            text.strip(),
            user_id,
            say,
            is_first_dm=is_first,
            thread_ts=thread_ts,
            channel_id=channel_id,
            client=client,
        )


# =============================================================================
# Feedback (Reactions)
# =============================================================================

POSITIVE_REACTIONS = {"+1", "thumbsup", "white_check_mark", "heart", "star"}
NEGATIVE_REACTIONS = {"-1", "thumbsdown", "x", "disappointed"}


@app.event("reaction_added")
def handle_reaction(event, logger):
    """Track feedback reactions on bot messages."""
    reaction = event.get("reaction", "")
    item = event.get("item", {})
    user_id = event.get("user", "")

    # Only track reactions on messages
    if item.get("type") != "message":
        return

    message_ts = item.get("ts", "")

    if reaction in POSITIVE_REACTIONS:
        log_feedback(message_ts, "positive", user_id)
        print(f"Positive feedback from {user_id} on message {message_ts}")
    elif reaction in NEGATIVE_REACTIONS:
        log_feedback(message_ts, "negative", user_id)
        print(f"Negative feedback from {user_id} on message {message_ts}")


# =============================================================================
# File Ingestion Helper
# =============================================================================

SUPPORTED_FILE_TYPES = {".pdf", ".docx", ".doc", ".md", ".txt"}
UNSUPPORTED_WITH_MESSAGE = {
    ".gdoc": "Google Doc shortcuts can't be ingested directly. Either export as PDF/DOCX first, or add the Google Doc to the Drive folder and run `/heron sync`.",
    ".gsheet": "Google Sheet shortcuts can't be ingested directly. Add the Google Sheet to the Drive folder and run `/heron sync`.",
}


def ingest_file_from_slack(file_id: str, respond, client) -> bool:
    """
    Download a file from Slack, upload to Drive, and ingest.

    Returns True on success, False on failure.
    """
    import requests

    try:
        # Get file info
        file_info = client.files_info(file=file_id)["file"]
        filename = file_info.get("name", "")
        file_ext = Path(filename).suffix.lower()

        # Check if it's a supported file type
        if file_ext in UNSUPPORTED_WITH_MESSAGE:
            respond(f"⚠️ {UNSUPPORTED_WITH_MESSAGE[file_ext]}")
            return False
        if file_ext not in SUPPORTED_FILE_TYPES:
            respond(f"⚠️ Unsupported file type `{file_ext}`. Supported: {', '.join(sorted(SUPPORTED_FILE_TYPES))}")
            return False

        # Download file from Slack
        url_private = file_info.get("url_private")
        headers = {"Authorization": f"Bearer {SLACK_BOT_TOKEN}"}

        response = requests.get(url_private, headers=headers)
        if response.status_code != 200:
            respond(f"❌ Failed to download file from Slack.")
            return False

        file_content = response.content

        # Upload to Google Drive
        folder_id = os.environ.get("GDRIVE_FOLDER_ID")
        if not folder_id:
            respond("❌ GDRIVE_FOLDER_ID not configured.")
            return False

        respond(f"📤 Uploading `{filename}` to Google Drive...")

        from bot.ingestion.gdrive import GoogleDriveClient, get_folder_id_from_url
        drive = GoogleDriveClient()
        folder_id = get_folder_id_from_url(folder_id)

        drive.upload_file(
            filename=filename,
            content=file_content,
            folder_id=folder_id,
        )

        # Trigger sync to ingest the new file
        respond(f"🔄 Syncing to ingest `{filename}`...")

        from bot.ingestion.sync import DriveSync
        syncer = DriveSync(folder_id=folder_id)
        summary = syncer.sync()

        msg = f"✅ `{filename}` uploaded and ingested! (Added: {summary['added']}, Updated: {summary['updated']})"
        # Report any errors
        failed_files = summary.get("failed_files", [])
        if failed_files:
            msg += "\n\n⚠️ *Some files failed:*"
            for f in failed_files:
                error = f["error"]
                if error and len(error) > 100:
                    error = error[:100] + "..."
                msg += f"\n• `{f['name']}`: {error}"
        respond(msg)
        return True

    except Exception as e:
        print(f"Error ingesting file: {e}")
        respond(f"❌ Error processing file: {e}")
        return False


# =============================================================================
# Slash Commands (/heron)
# =============================================================================


def is_admin(user_id: str) -> bool:
    """Check if user is an admin."""
    return user_id in ADMIN_USERS


@app.command("/heron")
def handle_heron_command(ack, command, respond):
    """Handle /heron slash commands."""
    ack()  # Acknowledge immediately

    user_id = command.get("user_id", "")

    # All slash commands are admin-only
    if not is_admin(user_id):
        respond("⛔ This command requires admin privileges.")
        return

    text = command.get("text", "").strip()
    parts = text.split(maxsplit=1)
    subcommand = parts[0].lower() if parts else "help"
    args = parts[1] if len(parts) > 1 else ""

    if subcommand == "status":
        _handle_status(respond)
    elif subcommand == "health":
        _handle_health(respond)
    elif subcommand == "sync":
        _handle_sync(respond)
    elif subcommand == "resync":
        _handle_resync(respond)
    elif subcommand == "model":
        _handle_model(args, respond)
    elif subcommand == "clear-privacy":
        _handle_clear_privacy(respond)
    elif subcommand == "ingest":
        _handle_ingest(command, respond, app.client)
    elif subcommand == "reset-analytics":
        _handle_reset_analytics(respond)
    elif subcommand == "archive-purge":
        _handle_archive_purge(respond)
    elif subcommand == "export":
        _handle_export(command, respond, app.client)
    else:
        _handle_help(respond)


def _handle_help(respond):
    """Show help for /heron commands."""
    current_model = _admin_state.get("model", DEFAULT_MODEL)
    help_text = f"""*{_course_config.ui.commands_title}*

`/heron status` - Show bot status and stats
`/heron health` - Check all external dependencies (admin only)
`/heron model [name]` - Show or change LLM model (admin only)
`/heron sync` - Trigger Google Drive sync (admin only)
`/heron resync` - Clear all embeddings and re-sync from scratch (admin only)
`/heron ingest` - Ingest a file from this thread/channel (admin only)
`/heron export` - Export analytics as CSV (admin only)
`/heron clear-privacy` - Reset privacy notice tracking (admin only)
`/heron reset-analytics` - Clear all analytics data (admin only)
`/heron archive-purge` - Permanently delete the archived query log (admin only)

_Current model: {current_model}_"""
    respond(help_text)


def _handle_ingest(command: dict, respond, client):
    """Ingest files from the current thread or channel."""
    channel_id = command.get("channel_id", "")
    user_id = command.get("user_id", "")

    respond("🔍 Looking for files to ingest...")

    try:
        # Check if we're in a thread - look for files there first
        # Get recent messages to find files
        result = client.conversations_history(
            channel=channel_id,
            limit=20,
        )

        files_found = []
        for msg in result.get("messages", []):
            if "files" in msg:
                for f in msg["files"]:
                    file_ext = Path(f.get("name", "")).suffix.lower()
                    if file_ext in SUPPORTED_FILE_TYPES:
                        files_found.append({
                            "id": f["id"],
                            "name": f["name"],
                            "user": msg.get("user", "unknown"),
                        })

        if not files_found:
            respond(f"No supported files found in recent messages. Supported types: {', '.join(sorted(SUPPORTED_FILE_TYPES))}")
            return

        # Show what we found
        if len(files_found) == 1:
            # Just ingest the one file
            f = files_found[0]
            respond(f"Found `{f['name']}` - ingesting...")
            ingest_file_from_slack(f["id"], respond, client)
        else:
            # Multiple files - ingest all of them
            respond(f"Found {len(files_found)} files - ingesting all...")
            for f in files_found:
                respond(f"📄 Processing `{f['name']}`...")
                ingest_file_from_slack(f["id"], respond, client)

    except Exception as e:
        print(f"Error in ingest command: {e}")
        respond(f"❌ Error: {e}")


def _handle_status(respond):
    """Show bot status."""
    from bot.analytics import get_analytics_summary
    from bot.rag.vectorstore import VectorStore

    current_model = _admin_state.get("model", DEFAULT_MODEL)
    num_users = len(_seen_privacy_notice)

    # Get vector store stats
    try:
        vs = VectorStore()
        stats = vs.index.describe_index_stats()
        total_vectors = stats.get("total_vector_count", 0)
    except Exception as e:
        total_vectors = f"Error: {e}"

    # Get sync state
    sync_state_file = DATA_DIR / "sync_state.json"
    if sync_state_file.exists():
        with open(sync_state_file) as f:
            sync_state = json.load(f)
        last_sync = sync_state.get("last_sync", "Never")
        num_files = len(sync_state.get("files", {}))
    else:
        last_sync = "Never"
        num_files = 0

    # Get analytics
    analytics = get_analytics_summary()

    # Format categories
    categories = analytics.get("categories", {})
    if categories:
        # Sort by count descending
        sorted_cats = sorted(categories.items(), key=lambda x: x[1], reverse=True)
        cat_lines = [f"  • {cat}: {count}" for cat, count in sorted_cats]
        cat_text = "\n".join(cat_lines)
    else:
        cat_text = "  • No data yet"

    status_text = f"""*{_course_config.ui.status_title}*

📊 *Index Stats*
• Vectors: {total_vectors:,}
• Synced files: {num_files}
• Last sync: {last_sync}

🤖 *Model*
• Current: `{current_model}`

👥 *Users*
• Privacy notices sent: {num_users}
• Unique users (queries): {analytics['unique_users']}

📈 *Analytics*
• Total queries: {analytics['total_queries']}
• Queries (24h): {analytics['queries_last_24h']}
• With results: {analytics['queries_with_results']}
• Thread follow-ups: {analytics['thread_queries']}
• 👍 Positive: {analytics['positive_feedback']} | 👎 Negative: {analytics['negative_feedback']}

📚 *Question Categories*
{cat_text}"""

    respond(status_text)


def _handle_health(respond):
    """Run health checks against all external dependencies."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    respond("🏥 Running health checks...")

    def _check_slack():
        """Check Slack REST API connectivity."""
        app.client.auth_test()
        return "Token valid, API reachable"

    def _check_pinecone():
        """Check Pinecone index connectivity."""
        from bot.rag.vectorstore import VectorStore
        vs = VectorStore()
        stats = vs.index.describe_index_stats()
        count = stats.get("total_vector_count", 0)
        return f"{count:,} vectors"

    def _check_openai():
        """Check OpenAI API connectivity."""
        from bot.rag.embeddings import _get_client
        from bot.config import EMBEDDING_MODEL
        client = _get_client()
        client.models.retrieve(EMBEDDING_MODEL)
        return f"`{EMBEDDING_MODEL}` available"

    def _check_llm():
        """Check current LLM provider with a minimal completion."""
        import litellm
        model = _load_admin_state().get("model", DEFAULT_MODEL)
        litellm.completion(
            model=model,
            messages=[{"role": "user", "content": "Say OK"}],
            max_tokens=3,
            temperature=0.3,
        )
        return f"`{model.split('/')[-1]}` responded"

    def _check_gdrive():
        """Check Google Drive service account auth with a single API call."""
        folder_id = os.environ.get("GDRIVE_FOLDER_ID")
        if not folder_id:
            return "⚠️ GDRIVE_FOLDER_ID not configured"
        from bot.ingestion.gdrive import GoogleDriveClient, get_folder_id_from_url
        drive = GoogleDriveClient()
        fid = get_folder_id_from_url(folder_id)
        result = (
            drive.service.files()
            .list(
                q=f"'{fid}' in parents and trashed = false",
                pageSize=1,
                fields="files(id)",
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            )
            .execute()
        )
        return "Auth valid, folder accessible"

    checks = {
        "Slack API": _check_slack,
        "Pinecone": _check_pinecone,
        "OpenAI Embeddings": _check_openai,
        "LLM Provider": _check_llm,
        "Google Drive": _check_gdrive,
    }

    def _timed_check(fn):
        """Wrap a check function to measure its execution time."""
        start = time.time()
        try:
            detail = fn()
            return ("✅", detail, time.time() - start)
        except Exception as e:
            err = str(e)
            if len(err) > 80:
                err = err[:80] + "..."
            return ("❌", err, time.time() - start)

    results = {}
    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = {
            executor.submit(_timed_check, fn): name
            for name, fn in checks.items()
        }
        for future in as_completed(futures):
            name = futures[future]
            results[name] = future.result(timeout=60)

    # Format output in the order the checks were defined
    lines = ["*🏥 Health Check Results*\n"]
    all_ok = True
    for name in checks:
        icon, detail, elapsed = results[name]
        lines.append(f"{icon} *{name}* ({elapsed:.1f}s) — {detail}")
        if icon == "❌":
            all_ok = False

    if all_ok:
        lines.append("\n_All systems operational._")
    else:
        lines.append("\n_⚠️ Some checks failed — see above._")

    respond("\n".join(lines))


def _format_sync_summary(summary: dict, title: str = "Sync complete!") -> str:
    """Format sync summary for Slack response."""
    msg = f"""✅ *{title}*

• Added: {summary['added']}
• Updated: {summary['updated']}
• Deleted: {summary['deleted']}
• Unchanged: {summary['unchanged']}
• Errors: {summary['errors']}"""

    # Add failed files details if any
    failed_files = summary.get("failed_files", [])
    if failed_files:
        msg += "\n\n*Failed files:*"
        for f in failed_files:
            # Truncate long error messages
            error = f["error"]
            if error and len(error) > 100:
                error = error[:100] + "..."
            msg += f"\n• `{f['name']}`: {error}"

    return msg


def _handle_sync(respond):
    """Trigger Google Drive sync in a background thread."""
    folder_id = os.environ.get("GDRIVE_FOLDER_ID")
    if not folder_id:
        respond("❌ GDRIVE_FOLDER_ID not configured.")
        return

    respond("🔄 Starting Google Drive sync (running in background)...")

    def _run_sync():
        try:
            from bot.ingestion.gdrive import get_folder_id_from_url
            from bot.ingestion.sync import DriveSync

            fid = get_folder_id_from_url(folder_id)
            syncer = DriveSync(folder_id=fid)
            summary = syncer.sync()
            respond(_format_sync_summary(summary))
        except Exception as e:
            respond(f"❌ Sync failed: {e}")

    threading.Thread(target=_run_sync, daemon=True).start()


def _handle_resync(respond):
    """Clear all embeddings and re-sync from scratch in a background thread."""
    folder_id = os.environ.get("GDRIVE_FOLDER_ID")
    if not folder_id:
        respond("❌ GDRIVE_FOLDER_ID not configured.")
        return

    respond("🔄 Clearing all embeddings and re-syncing from scratch (running in background — this may take several minutes)...")

    def _run_resync():
        try:
            from bot.ingestion.gdrive import get_folder_id_from_url
            from bot.ingestion.sync import DriveSync

            fid = get_folder_id_from_url(folder_id)
            syncer = DriveSync(folder_id=fid)

            # Clear all existing data
            syncer.clear_all()
            respond("🗑️ Cleared existing embeddings. Now re-syncing...")

            # Re-sync everything
            summary = syncer.sync()
            respond(_format_sync_summary(summary, "Resync complete!"))
        except Exception as e:
            respond(f"❌ Resync failed: {e}")

    threading.Thread(target=_run_resync, daemon=True).start()


def _handle_model(args: str, respond):
    """Show or change LLM model."""
    global _admin_state

    current_model = _admin_state.get("model", DEFAULT_MODEL)

    if not args:
        # Show current model and options organized by tier
        models_text = ""
        for tier, models in AVAILABLE_MODELS.items():
            models_text += f"\n*{tier}:*\n"
            for m in models:
                marker = " → " if m == current_model else "   "
                models_text += f"{marker}• `{m}`\n"

        respond(f"""*Current model:* `{current_model}`
{models_text}
To change: `/heron model <model-name>`

_Anthropic models require ANTHROPIC_API_KEY, Gemini models require GEMINI_API_KEY_""")
        return

    new_model = args.strip()

    # Validate model name (allow any model, but warn if not in list)
    _admin_state["model"] = new_model
    _save_admin_state(_admin_state)

    # Debug: verify the change took effect
    print(f"Model changed: {current_model} -> {new_model}")
    print(f"_admin_state now: {_admin_state}")

    warning = ""
    if new_model not in ALL_MODELS:
        warning = "\n⚠️ Note: This model is not in the predefined list. Make sure it's valid."

    # Verify by reading back
    verified_model = _admin_state.get("model", "UNKNOWN")
    respond(f"✅ Model changed from `{current_model}` to `{new_model}`{warning}\n_Verified: now using `{verified_model}`_")


def _handle_clear_privacy(respond):
    """Clear privacy notice tracking."""
    global _seen_privacy_notice

    count = len(_seen_privacy_notice)
    _seen_privacy_notice = set()
    _save_privacy_state(_seen_privacy_notice)

    respond(f"✅ Cleared privacy tracking for {count} users. All users will see the privacy notice again on their next DM.")


def _handle_reset_analytics(respond):
    """Reset all analytics data."""
    summary = reset_analytics()

    respond(
        f"✅ Analytics reset!\n"
        f"• Queries cleared: {summary['queries_cleared']}\n"
        f"• Feedback entries cleared: {summary['feedback_cleared']}"
    )


def _handle_archive_purge(respond):
    """Permanently delete the analytics archive (admin only)."""
    from bot.analytics import purge_archive

    removed = purge_archive()
    respond(
        f"🗑️ Analytics archive purged — {removed} archived row(s) deleted.\n"
        f"_The live working set (last 1000) is untouched._"
    )


def _handle_export(command: dict, respond, client):
    """Export analytics as CSV file."""
    from bot.analytics import load_full_history

    respond("📊 Generating analytics export...")

    try:
        queries = load_full_history()

        if not queries:
            respond("No analytics data to export.")
            return

        # Create CSV in memory
        output = io.StringIO()
        fieldnames = [
            "timestamp", "user_id", "question", "category", "model",
            "has_relevant", "chunks_retrieved", "in_thread", "channel_id"
        ]
        writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(queries)

        csv_content = output.getvalue()

        # Upload to Slack
        channel_id = command.get("channel_id", "")
        filename = f"heron_analytics_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"

        client.files_upload_v2(
            channel=channel_id,
            content=csv_content,
            filename=filename,
            title=_course_config.ui.export_title,
        )

        respond(f"✅ Exported {len(queries)} queries to `{filename}`")

    except Exception as e:
        print(f"Export error: {e}")
        respond(f"❌ Export failed: {e}")


# =============================================================================
# Automatic Daily Sync
# =============================================================================

# Sync interval in seconds (default: 24 hours)
SYNC_INTERVAL = int(os.environ.get("SYNC_INTERVAL_HOURS", "24")) * 3600


def _run_scheduled_sync():
    """Run Google Drive sync."""
    try:
        from bot.ingestion.gdrive import get_folder_id_from_url
        from bot.ingestion.sync import DriveSync

        folder_id = os.environ.get("GDRIVE_FOLDER_ID")
        if not folder_id:
            print("Scheduled sync skipped: GDRIVE_FOLDER_ID not configured")
            return

        folder_id = get_folder_id_from_url(folder_id)
        print(f"Starting scheduled Drive sync at {datetime.now().isoformat()}...")

        syncer = DriveSync(folder_id=folder_id)
        summary = syncer.sync()

        print(
            f"Scheduled sync complete: "
            f"added={summary['added']}, updated={summary['updated']}, "
            f"deleted={summary['deleted']}, errors={summary['errors']}"
        )

    except Exception as e:
        print(f"Scheduled sync failed: {e}")


def _background_sync_loop():
    """Background thread that syncs Drive periodically."""
    # Wait a bit before first sync to let the app start up
    time.sleep(60)

    while True:
        try:
            _run_scheduled_sync()
            print(f"Next scheduled sync in {SYNC_INTERVAL // 3600} hours")
            time.sleep(SYNC_INTERVAL)
        except Exception as e:
            # Never let the sync thread die — log and retry after the normal interval
            print(f"Background sync loop error: {e}")
            import traceback
            traceback.print_exc()
            time.sleep(SYNC_INTERVAL)


def start_background_sync():
    """Start the background sync thread."""
    sync_thread = threading.Thread(target=_background_sync_loop, daemon=True)
    sync_thread.start()
    print(f"Background sync enabled (every {SYNC_INTERVAL // 3600} hours)")


# =============================================================================
# Weekly Usage Reports
# =============================================================================


def _get_seconds_until_sunday_6pm() -> int:
    """Calculate seconds until next Sunday at 6pm local time."""
    now = datetime.now()
    # Find next Sunday
    days_until_sunday = (6 - now.weekday()) % 7
    if days_until_sunday == 0 and now.hour >= 18:
        days_until_sunday = 7  # Already past 6pm Sunday, wait for next week

    next_sunday = now.replace(hour=18, minute=0, second=0, microsecond=0)
    next_sunday = next_sunday + timedelta(days=days_until_sunday)

    return int((next_sunday - now).total_seconds())


def _run_weekly_report():
    """Generate and post weekly usage report."""
    from bot.analytics import get_analytics_summary

    if not ADMIN_CHANNEL_ID:
        print("Weekly report skipped: ADMIN_CHANNEL_ID not configured")
        return

    try:
        analytics = get_analytics_summary()

        # Format categories
        categories = analytics.get("categories", {})
        if categories:
            sorted_cats = sorted(categories.items(), key=lambda x: x[1], reverse=True)
            cat_lines = [f"  • {cat}: {count}" for cat, count in sorted_cats[:5]]
            cat_text = "\n".join(cat_lines)
        else:
            cat_text = "  • No data"

        # Calculate feedback rate
        total_feedback = analytics["positive_feedback"] + analytics["negative_feedback"]
        if total_feedback > 0:
            positive_rate = analytics["positive_feedback"] / total_feedback * 100
            feedback_text = f"👍 {analytics['positive_feedback']} ({positive_rate:.0f}%) | 👎 {analytics['negative_feedback']}"
        else:
            feedback_text = "No feedback yet"

        report = f"""📊 *{_course_config.ui.weekly_report_title}*
_Week ending {datetime.now().strftime('%B %d, %Y')}_

*Usage*
• Total queries: {analytics['total_queries']}
• Queries this week: {analytics['queries_last_24h']} (last 24h)
• Unique users: {analytics['unique_users']}
• Thread follow-ups: {analytics['thread_queries']}

*Top Question Categories*
{cat_text}

*Feedback*
{feedback_text}

*Coverage*
• Answered from materials: {analytics['queries_with_results']}
• General knowledge: {analytics['queries_without_results']}
"""

        app.client.chat_postMessage(
            channel=ADMIN_CHANNEL_ID,
            text=report,
        )
        print(f"Weekly report posted to {ADMIN_CHANNEL_ID}")

    except Exception as e:
        print(f"Weekly report failed: {e}")


def _weekly_report_loop():
    """Background thread that posts weekly reports on Sunday evenings."""
    # Wait until first Sunday 6pm
    wait_seconds = _get_seconds_until_sunday_6pm()
    print(f"First weekly report in {wait_seconds // 3600} hours")
    time.sleep(wait_seconds)

    while True:
        try:
            _run_weekly_report()
            time.sleep(7 * 24 * 3600)
        except Exception as e:
            # Never let the report thread die — log and retry next week
            print(f"Weekly report loop error: {e}")
            import traceback
            traceback.print_exc()
            time.sleep(7 * 24 * 3600)


def start_weekly_reports():
    """Start the weekly report background thread."""
    report_thread = threading.Thread(target=_weekly_report_loop, daemon=True)
    report_thread.start()
    print("Weekly reports enabled (Sundays at 6pm)")


if __name__ == "__main__":
    print("Starting IP Slackbot in Socket Mode...")
    print(f"Allowed channels: {ALLOWED_CHANNELS or 'None (DMs only)'}")
    print(f"Admin users: {ADMIN_USERS or 'None configured'}")
    print(f"Current model: {_admin_state.get('model', DEFAULT_MODEL)}")
    print("RAG pipeline enabled")

    # Start background Drive sync
    if os.environ.get("GDRIVE_FOLDER_ID"):
        start_background_sync()

    # Start weekly reports
    if ADMIN_CHANNEL_ID:
        start_weekly_reports()

    # Connect with auto-recovery.
    # SocketModeHandler.start() blocks forever on Event().wait(), even when the
    # WebSocket dies and auto-reconnect fails (e.g. BrokenPipeError). Instead,
    # we use connect() + a health-check loop that detects dead connections and
    # forces a full reconnect with exponential backoff.
    HEALTH_CHECK_INTERVAL = 30  # seconds between checks
    MAX_CONSECUTIVE_FAILURES = 3  # failures before reconnecting
    retry_delay = 5

    while True:
        handler = None
        try:
            handler = SocketModeHandler(app, SLACK_APP_TOKEN)
            handler.connect()
            print("Connected to Slack via Socket Mode")
            retry_delay = 5  # Reset backoff on successful connection

            consecutive_failures = 0
            while consecutive_failures < MAX_CONSECUTIVE_FAILURES:
                time.sleep(HEALTH_CHECK_INTERVAL)

                # Primary check: is the WebSocket itself still alive?
                # is_connected() inspects the actual SSL socket — no I/O.
                if not handler.client.is_connected():
                    consecutive_failures += 1
                    print(f"WebSocket disconnected ({consecutive_failures}/{MAX_CONSECUTIVE_FAILURES})")
                    continue

                # Secondary check: can we still reach Slack's REST API?
                # Catches token revocation, network-level failures, etc.
                try:
                    app.client.auth_test()
                    consecutive_failures = 0
                except Exception as e:
                    consecutive_failures += 1
                    print(f"Slack API health check failed ({consecutive_failures}/{MAX_CONSECUTIVE_FAILURES}): {e}")

            print("Slack connection appears dead — forcing reconnect")

        except KeyboardInterrupt:
            print("Shutting down...")
            if handler:
                try:
                    handler.close()
                except Exception:
                    pass
            break
        except Exception as e:
            print(f"Socket Mode error: {e}")

        if handler:
            try:
                handler.close()
            except Exception:
                pass

        print(f"Reconnecting in {retry_delay}s...")
        time.sleep(retry_delay)
        retry_delay = min(retry_delay * 2, 300)
