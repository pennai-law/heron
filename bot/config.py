"""Centralized configuration for the Course Slackbot."""

import os

from dotenv import load_dotenv

from bot.course_config import get_config

load_dotenv()

# Load course-specific config
_course_config = get_config()

# Slack
SLACK_BOT_TOKEN = os.environ["SLACK_BOT_TOKEN"]
SLACK_APP_TOKEN = os.environ["SLACK_APP_TOKEN"]
ALLOWED_CHANNELS = set(
    ch.strip() for ch in os.environ.get("ALLOWED_CHANNELS", "").split(",") if ch.strip()
)

# Pinecone (default from course config)
PINECONE_API_KEY = os.environ.get("PINECONE_API_KEY", "")
PINECONE_INDEX_NAME = os.environ.get(
    "PINECONE_INDEX_NAME",
    _course_config.defaults.pinecone_index_name
)

# OpenAI (for embeddings)
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
EMBEDDING_MODEL = "text-embedding-3-large"
EMBEDDING_DIMENSIONS = 3072

# LLM (via LiteLLM)
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
DEFAULT_MODEL = os.environ.get("DEFAULT_MODEL", "anthropic/claude-sonnet-4-6")

# RAG Settings (defaults from course config)
SIMILARITY_THRESHOLD = float(os.environ.get(
    "SIMILARITY_THRESHOLD",
    str(_course_config.defaults.similarity_threshold)
))
MAX_CHUNKS = int(os.environ.get(
    "MAX_CHUNKS",
    str(_course_config.defaults.max_chunks)
))
CHUNK_SIZE = int(os.environ.get("CHUNK_SIZE", "1000"))
CHUNK_OVERLAP = int(os.environ.get("CHUNK_OVERLAP", "200"))

# Rate Limiting (default from course config)
RATE_LIMIT_PER_DAY = int(os.environ.get(
    "RATE_LIMIT_PER_DAY",
    str(_course_config.defaults.rate_limit_per_day)
))

# Admin Channel (for weekly reports)
ADMIN_CHANNEL_ID = os.environ.get("ADMIN_CHANNEL_ID", "")

# Privacy notice for first DM
PRIVACY_NOTICE = (
    "Do not share grades, accommodations, or personal information. "
    "This bot uses third-party AI services."
)

# Refusal message when no relevant materials found
REFUSAL_MESSAGE = (
    "I can't find support for that in the assigned course materials. "
    "You should check the relevant reading or ask in class/office hours."
)
