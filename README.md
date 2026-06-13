# Course Teaching Assistant Bot

A RAG-powered Slack bot that answers student questions using your course materials. Works with any course - law, science, humanities, or anything else.

## Features

- **RAG-powered answers**: Searches your course readings and answers with citations
- **Multi-LLM support**: Works with OpenAI, Anthropic Claude, and Google Gemini
- **Automatic citations**: Cites specific pages from your materials
- **Google Drive sync**: Automatically syncs with your course materials folder
- **Usage analytics**: Track what topics students ask about most
- **Rate limiting**: Prevent abuse with configurable daily limits
- **Fully customizable**: Bot name, personality, prompts, and topic categories

## Quick Start

### 1. Fork This Repository

Click "Fork" on GitHub to create your own copy.

### 2. Run Setup Wizard

```bash
# Clone your fork
git clone https://github.com/YOUR_USERNAME/course-bot.git
cd course-bot

# Install dependencies
pip install -r requirements.txt

# Run the setup wizard
python scripts/setup.py
```

The wizard will ask about your course and generate `course_config.yaml`.

### 3. Create Slack App

1. Go to [api.slack.com/apps](https://api.slack.com/apps)
2. Click "Create New App" → "From scratch"
3. Name it (e.g., "Course Assistant") and select your workspace

#### Configure the app:

**OAuth & Permissions** → Add these Bot Token Scopes:
- `app_mentions:read`
- `channels:history`
- `channels:read`
- `chat:write`
- `files:read`
- `files:write`
- `groups:history`
- `groups:read`
- `im:history`
- `im:read`
- `im:write`
- `reactions:read`
- `users:read`

**Event Subscriptions** → Enable and subscribe to:
- `app_mention`
- `message.channels`
- `message.groups`
- `message.im`
- `reaction_added`

**Socket Mode** → Enable Socket Mode

**Slash Commands** → Create command matching your config (e.g., `/mybot`)

**Install App** → Install to workspace and copy the Bot Token

### 4. Set Environment Variables

Create a `.env` file (copy from `.env.example`):

```bash
# Required
SLACK_BOT_TOKEN=xoxb-your-bot-token
SLACK_APP_TOKEN=xapp-your-app-token
PINECONE_API_KEY=your-pinecone-key
OPENAI_API_KEY=your-openai-key  # Required for embeddings

# Optional - add API keys for additional LLM providers
ANTHROPIC_API_KEY=your-anthropic-key  # For Claude models
GEMINI_API_KEY=your-google-key        # For Gemini models

# Optional
GDRIVE_FOLDER_ID=your-google-drive-folder-id
ADMIN_USERS=U12345678,U87654321
ALLOWED_CHANNELS=C12345678
SYNC_INTERVAL_HOURS=24  # Auto-sync interval (default: 24)
```

### 5. Deploy to Railway

1. Go to [railway.app](https://railway.app)
2. New Project → Deploy from GitHub repo
3. Select your fork
4. Add environment variables in Settings
5. Railway will auto-deploy

### 6. Upload Course Materials

Sync from Google Drive:
```bash
python scripts/sync_drive.py --folder YOUR_FOLDER_ID
```

Or use the Slack command:
```
/yourbot sync
```

## Configuration

All customization is in `course_config.yaml`:

```yaml
course:
  name: "Introduction to Contract Law"
  short_name: "Contracts"
  subject_area: "contract law"

bot:
  name: "Clara"
  slash_command: "contracts"
  backstory: |
    I'm named after Clara Shortridge Foltz, a pioneering lawyer...
  capabilities:
    - "Questions about contract formation and consideration"
    - "Clarifying readings from the casebook"

prompts:
  with_materials: |
    You are a teaching assistant for {course_name}...
  general_knowledge: |
    Answer based on your knowledge of {subject_area}...

categories:
  Formation: [offer, acceptance, consideration]
  Performance: [breach, condition, remedy]
```

Run `python scripts/setup.py --validate` to check your config.

## Commands

Users can:
- `@bot question` - Ask a question
- `@bot help` - See what the bot can do

Admins can use slash commands:
- `/yourbot status` - Show stats
- `/yourbot health` - Check all external dependencies (Slack, Pinecone, OpenAI, LLM, Google Drive)
- `/yourbot model [name]` - Change LLM model
- `/yourbot sync` - Sync from Google Drive
- `/yourbot resync` - Clear all embeddings and re-sync from scratch
- `/yourbot export` - Export analytics CSV

Note: Sync runs automatically in the background (every 24 hours by default). Set `SYNC_INTERVAL_HOURS` to change the interval.

## Supported File Types

- PDF files (.pdf) — page numbers preserved for citations
- Word documents (.docx) — grouped into approximate "pages" (~10 paragraphs each)
- Markdown files (.md) — supports `<!-- Page N -->` markers and `### Source` sections for custom citation titles; YAML frontmatter (`date`, `topic`) for class metadata
- CSV files (.csv)
- Google Docs — exported as plain text
- Google Sheets — exported as CSV
- Plain text (.txt)

Citation titles in the **Sources:** section are derived from the Google Drive filename. For markdown files, `### Source` sections in the document can override the title for specific sections.

## LLM Models

The bot supports multiple AI providers via LiteLLM, organized by quality tier:

- **Tier 1 (Best quality)**: claude-opus-4-8, gpt-5.5, gemini-2.5-pro
- **Tier 2 (Great, faster)**: claude-sonnet-4-6 *(default)*, gpt-5.4-mini
- **Tier 3 (Good and fast)**: gemini-3.5-flash, claude-haiku-4-5, gpt-5.4-nano

Change models with `/yourbot model anthropic/claude-sonnet-4-6`

## Development

```bash
# Install dependencies
pip install -r requirements.txt

# Run locally
python -m bot.app

# Run tests
pytest tests/
```

## Troubleshooting

**Bot doesn't respond**
- Check ALLOWED_CHANNELS includes your channel ID
- Verify Socket Mode is enabled in Slack app
- Check Railway logs for `Slack health check failed` or `forcing reconnect` — the bot auto-recovers from dropped WebSocket connections, but if recovery fails repeatedly you may need to redeploy
- If logs show `Connected to Slack via Socket Mode` but no `Event: app_mention` lines, the channel allowlist is likely the issue

**"Config file not found"**
- Run `python scripts/setup.py` to create config

**"Rate limit exceeded"**
- Admins are exempt; check ADMIN_USERS env var
- Adjust rate_limit_per_day in course_config.yaml

**Citations show garbled names (e.g., "Tmpo62Ouoju")**
- This means markdown files were ingested before a title fix was applied
- Run `/yourbot resync` to clear all embeddings and re-ingest with correct titles

**Sync shows errors**
- The bot reports which files failed and why
- "insufficient_quota" (429): Add credits at platform.openai.com/account/billing
- "No content extracted": File may be unsupported, empty, or password-protected

## License

MIT License - see LICENSE file
