"""Retrieval module for finding relevant chunks."""

from typing import List, Optional, Tuple

from bot.config import MAX_CHUNKS, SIMILARITY_THRESHOLD
from bot.rag.embeddings import get_embedding
from bot.rag.vectorstore import VectorStore


def retrieve_chunks(
    query: str,
    top_k: int = MAX_CHUNKS,
    threshold: float = SIMILARITY_THRESHOLD,
    access_level: str = "class",
) -> Tuple[List[dict], bool]:
    """
    Retrieve relevant chunks for a query.

    Args:
        query: User's question
        top_k: Maximum number of chunks to retrieve
        threshold: Minimum similarity score
        access_level: User's access level for filtering

    Returns:
        Tuple of (chunks, has_relevant_results)
        - chunks: List of chunk dicts with text, metadata, and score
        - has_relevant_results: True if at least one chunk meets threshold
    """
    # Get query embedding
    query_embedding = get_embedding(query)

    # Query vector store
    store = VectorStore()

    # Filter by access level (class materials visible to all, staff only to staff)
    filter_dict = None
    if access_level == "class":
        filter_dict = {"access_level": "class"}
    # Staff can see everything, so no filter needed

    results = store.query(
        embedding=query_embedding,
        top_k=top_k,
        filter=filter_dict,
        include_metadata=True,
    )

    # Filter by threshold and format results
    chunks = []
    has_relevant = False

    for result in results:
        score = result["score"]
        metadata = result["metadata"]

        if score >= threshold:
            has_relevant = True

        chunk = {
            "text": metadata.get("text", ""),
            "score": score,
            "doc_id": metadata.get("doc_id", ""),
            "chunk_id": metadata.get("chunk_id", 0),
            "title": metadata.get("title", "Unknown"),
            "filename": metadata.get("filename", ""),
            "page_start": metadata.get("page_start", 0),
            "page_end": metadata.get("page_end", 0),
            "doc_type": metadata.get("doc_type", ""),
        }
        # Include timestamp fields for transcript citations
        if metadata.get("timestamp_start"):
            chunk["timestamp_start"] = metadata["timestamp_start"]
        if metadata.get("timestamp_end"):
            chunk["timestamp_end"] = metadata["timestamp_end"]
        chunks.append(chunk)

    return chunks, has_relevant
