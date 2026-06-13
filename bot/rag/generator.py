"""LLM answer generation via LiteLLM."""

import re
from datetime import datetime
from typing import List

import litellm

from bot.config import DEFAULT_MODEL
from bot.course_config import get_config

# Load prompts from course config
_config = get_config()
_prompts = _config.formatted_prompts

# System prompts (loaded from course_config.yaml)
SYSTEM_PROMPT_WITH_MATERIALS = _prompts.with_materials
SYSTEM_PROMPT_GENERAL = _prompts.general_knowledge
OUTSIDE_SCOPE_DISCLAIMER = _prompts.out_of_scope_disclaimer


def generate_answer(
    question: str,
    chunks: List[dict],
    has_relevant: bool,
    model: str = DEFAULT_MODEL,
    conversation_history: List[dict] = None,
) -> str:
    """
    Generate an answer using retrieved chunks.

    Args:
        question: User's question
        chunks: Retrieved chunks with text and metadata
        has_relevant: Whether any chunks met the similarity threshold
        model: LLM model to use (via LiteLLM)
        conversation_history: Optional list of previous Q&A in thread
            Each item: {"question": str, "answer": str}

    Returns:
        Generated answer with citations, or refusal message
    """
    # Build conversation context if we have history
    context_text = ""
    if conversation_history:
        context_parts = []
        for item in conversation_history[-3:]:  # Last 3 exchanges max
            context_parts.append(f"Student: {item['question']}\nAssistant: {item['answer']}")
        context_text = "\n\n".join(context_parts)
        context_text = f"\n\n---\n\nPrevious conversation in this thread:\n{context_text}\n"

    # Choose prompt based on whether we have relevant materials
    if has_relevant and chunks:
        # Answer grounded in course materials
        chunks_text = _format_chunks(chunks)
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT_WITH_MATERIALS},
            {
                "role": "user",
                "content": f"""Here are relevant excerpts from the course readings:

{chunks_text}{context_text}

---

A student asks: {question}""",
            },
        ]
        outside_scope = False
    else:
        # Answer from general knowledge with disclaimer
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT_GENERAL},
            {
                "role": "user",
                "content": f"""A student asks: {question}{context_text}""",
            },
        ]
        outside_scope = True

    # Call LLM via LiteLLM
    try:
        # Detect model type
        is_openai_reasoning = any(x in model.lower() for x in ["o1", "o3", "o4", "gpt-5"])
        is_anthropic = "anthropic" in model.lower() or "claude" in model.lower()

        # Determine if model supports thinking and which variant
        ANTHROPIC_THINKING_MODELS = {"claude-opus", "claude-sonnet"}
        supports_thinking = is_anthropic and any(
            m in model.lower() for m in ANTHROPIC_THINKING_MODELS
        )

        # Detect model version for thinking parameter compatibility
        # Opus 4.7+ and Sonnet 4.7+ use adaptive thinking instead of budget_tokens
        model_lower = model.lower()
        uses_adaptive_thinking = False
        if supports_thinking:
            # Check for newer versions (4.7+, 4.8+, etc.)
            # Models like "claude-opus-4-8" or "claude-sonnet-4-7" should use adaptive
            for variant in ["-4-7", "-4-8", "-5-", "-6-"]:  # 4.7+, 4.8+, 5.x, 6.x
                if variant in model_lower:
                    uses_adaptive_thinking = True
                    break

        OUTPUT_TOKENS = 8000
        THINKING_BUDGET = 5000

        completion_kwargs = {
            "model": model,
            "messages": messages,
        }

        if supports_thinking:
            if uses_adaptive_thinking:
                # Newer models (4.7+): use adaptive thinking without budget_tokens
                completion_kwargs["thinking"] = {"type": "adaptive"}
                completion_kwargs["max_tokens"] = OUTPUT_TOKENS
            else:
                # Legacy models (4.6 and earlier): use enabled thinking with budget_tokens
                completion_kwargs["thinking"] = {"type": "enabled", "budget_tokens": THINKING_BUDGET}
                completion_kwargs["max_tokens"] = THINKING_BUDGET + OUTPUT_TOKENS
                completion_kwargs["temperature"] = 1  # Required for extended thinking
        else:
            completion_kwargs["max_tokens"] = OUTPUT_TOKENS

        # Only add temperature for models that support it
        # OpenAI reasoning models don't support temperature
        # Anthropic with legacy thinking requires temperature=1 (set above)
        # Anthropic with adaptive thinking uses default temperature
        if not is_openai_reasoning and not supports_thinking:
            completion_kwargs["temperature"] = 0.3
        elif is_anthropic and supports_thinking and uses_adaptive_thinking:
            # Adaptive thinking models use default temperature (don't set, let API default)
            pass

        response = litellm.completion(**completion_kwargs)
        print(f"LiteLLM response: {response}")
        answer = response.choices[0].message.content
        print(f"Answer content: {answer}")

        # Handle empty responses
        if not answer or not answer.strip():
            return f"The model `{model}` returned an empty response. Try a different model with `/heron model gpt-4.1`."
    except Exception as e:
        error_msg = str(e)
        print(f"LiteLLM error with model {model}: {error_msg}")
        # Return helpful error to user
        return f"**Error with model `{model}`:** {error_msg}\n\n_Try `/heron model gpt-4.1` to switch to a working model._"

    # Add disclaimer for out-of-scope answers
    if outside_scope:
        answer = f"{OUTSIDE_SCOPE_DISCLAIMER}{answer}"
    else:
        # Append sources for in-scope answers (if model didn't refuse)
        if "can't find support" not in answer.lower() and "cannot find support" not in answer.lower():
            sources = _format_sources(chunks)
            if sources:
                answer = f"{answer}\n\n**Sources:**\n{sources}"

    # Add model attribution and feedback hint
    answer = f"{answer}\n\n_Model: {model}_ · _React 👍 or 👎 to give feedback_"

    return answer


def _format_chunks(chunks: List[dict]) -> str:
    """Format chunks for inclusion in prompt."""
    formatted = []
    for chunk in chunks:
        citation = _format_citation(chunk)
        text = chunk.get("text", "")
        formatted.append(f"[{citation}]\n{text}")
    return "\n\n---\n\n".join(formatted)


def _format_citation(chunk: dict) -> str:
    """Format a chunk as a citation string."""
    title = chunk.get("title", "Unknown")
    filename = chunk.get("filename", "").lower()

    # Transcript citations use timestamps instead of page numbers
    ts_start = chunk.get("timestamp_start")
    if ts_start:
        ts_end = chunk.get("timestamp_end")
        start_display = _format_timestamp_display(ts_start)
        if ts_end and ts_end != ts_start:
            end_display = _format_timestamp_display(ts_end)
            return f"{title}, around the {start_display}–{end_display} mark"
        return f"{title}, around the {start_display} mark"

    # Slides citations: "Class N Slides, slide M"
    if "slide" in filename:
        class_num = _extract_class_number(filename)
        label = f"Class {class_num} Slides" if class_num else title
        page_start = chunk.get("page_start", 0)
        page_end = chunk.get("page_end", 0)
        if page_start == page_end:
            return f"{label}, slide {page_start}"
        return f"{label}, slides {page_start}–{page_end}"

    page_start = chunk.get("page_start", 0)
    page_end = chunk.get("page_end", 0)

    if page_start == page_end:
        return f"{title} p. {page_start}"
    return f"{title} pp. {page_start}-{page_end}"


def _extract_class_number(filename: str) -> str | None:
    """Extract the class number from a filename like '19.2026 - Slides - ...'."""
    match = re.match(r'(\d+)', filename)
    return match.group(1) if match else None


def _format_timestamp_display(ts: str) -> str:
    """
    Format a timestamp for display: strip leading zeros, keep readable.

    "00:07:00" → "7:00", "01:15:30" → "1:15:30", "5:30" → "5:30"
    """
    parts = ts.split(":")
    if len(parts) == 3:
        hours, mins, secs = int(parts[0]), parts[1], parts[2]
        if hours > 0:
            return f"{hours}:{mins}:{secs}"
        return f"{int(mins)}:{secs}"
    # Already MM:SS
    return f"{int(parts[0])}:{parts[1]}"


def _format_class_info(chunk: dict) -> str:
    """Format class date/topic info for a chunk."""
    class_date = chunk.get("class_date")
    class_topic = chunk.get("class_topic")

    if not class_date and not class_topic:
        return ""

    parts = []
    if class_date:
        # Format date nicely (e.g., "2025-01-28" -> "Jan 28")
        try:
            dt = datetime.strptime(str(class_date), "%Y-%m-%d")
            parts.append(dt.strftime("%b %d"))
        except Exception:
            parts.append(str(class_date))

    if class_topic:
        parts.append(class_topic)

    return f" ({', '.join(parts)})" if parts else ""


def _source_sort_key(chunk: dict) -> int:
    """Return sort priority for a source: readings first, slides second, transcripts last."""
    filename = chunk.get("filename", "").lower()
    if "reading" in filename:
        return 0
    if "slide" in filename:
        return 1
    if "transcript" in filename:
        return 2
    return 0  # Default to reading-level priority


def _format_sources(chunks: List[dict]) -> str:
    """Format sources list for end of answer, ordered by source type."""
    seen = set()
    sources = []

    # Sort chunks so readings come first, then slides, then transcripts
    sorted_chunks = sorted(chunks, key=_source_sort_key)

    for chunk in sorted_chunks:
        citation = _format_citation(chunk)
        class_info = _format_class_info(chunk)
        full_citation = f"{citation}{class_info}"

        if citation not in seen:  # Dedupe by base citation
            seen.add(citation)
            sources.append(f"- {full_citation}")

    return "\n".join(sources)
