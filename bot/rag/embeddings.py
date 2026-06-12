"""OpenAI embeddings client."""

from typing import List

from openai import OpenAI

from bot.config import EMBEDDING_MODEL, OPENAI_API_KEY

_client = None


def _get_client() -> OpenAI:
    """Get or create OpenAI client."""
    global _client
    if _client is None:
        _client = OpenAI(api_key=OPENAI_API_KEY)
    return _client


def get_embedding(text: str) -> List[float]:
    """
    Get embedding vector for a single text.

    Args:
        text: Text to embed

    Returns:
        Embedding vector as list of floats
    """
    client = _get_client()
    response = client.embeddings.create(
        model=EMBEDDING_MODEL,
        input=text,
    )
    return response.data[0].embedding


def get_embeddings(texts: List[str], batch_size: int = 100) -> List[List[float]]:
    """
    Get embedding vectors for multiple texts.

    Args:
        texts: List of texts to embed
        batch_size: Number of texts to embed per API call

    Returns:
        List of embedding vectors
    """
    client = _get_client()
    all_embeddings = []

    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        response = client.embeddings.create(
            model=EMBEDDING_MODEL,
            input=batch,
        )
        batch_embeddings = [item.embedding for item in response.data]
        all_embeddings.extend(batch_embeddings)

    return all_embeddings
