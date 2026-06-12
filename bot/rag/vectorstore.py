"""Pinecone vector store operations."""

from typing import List, Optional

from pinecone import Pinecone, ServerlessSpec

from bot.config import EMBEDDING_DIMENSIONS, PINECONE_API_KEY, PINECONE_INDEX_NAME

_pc = None
_index = None


def _get_pinecone() -> Pinecone:
    """Get or create Pinecone client."""
    global _pc
    if _pc is None:
        _pc = Pinecone(api_key=PINECONE_API_KEY)
    return _pc


def _get_index():
    """Get or create Pinecone index."""
    global _index
    if _index is None:
        pc = _get_pinecone()

        # Create index if it doesn't exist
        if PINECONE_INDEX_NAME not in pc.list_indexes().names():
            pc.create_index(
                name=PINECONE_INDEX_NAME,
                dimension=EMBEDDING_DIMENSIONS,
                metric="cosine",
                spec=ServerlessSpec(cloud="aws", region="us-east-1"),
            )

        _index = pc.Index(PINECONE_INDEX_NAME)
    return _index


class VectorStore:
    """Interface to Pinecone vector store."""

    def __init__(self):
        self.index = _get_index()

    def upsert(
        self,
        ids: List[str],
        embeddings: List[List[float]],
        metadata: List[dict],
        namespace: str = "",
    ) -> int:
        """
        Upsert vectors into the index.

        Args:
            ids: Vector IDs
            embeddings: Embedding vectors
            metadata: Metadata dicts for each vector
            namespace: Optional namespace

        Returns:
            Number of vectors upserted
        """
        vectors = [
            {"id": id_, "values": emb, "metadata": meta}
            for id_, emb, meta in zip(ids, embeddings, metadata)
        ]

        # Upsert in batches of 100
        batch_size = 100
        total_upserted = 0

        for i in range(0, len(vectors), batch_size):
            batch = vectors[i : i + batch_size]
            self.index.upsert(vectors=batch, namespace=namespace)
            total_upserted += len(batch)

        return total_upserted

    def query(
        self,
        embedding: List[float],
        top_k: int = 5,
        namespace: str = "",
        filter: Optional[dict] = None,
        include_metadata: bool = True,
    ) -> List[dict]:
        """
        Query the index for similar vectors.

        Args:
            embedding: Query embedding vector
            top_k: Number of results to return
            namespace: Optional namespace
            filter: Optional metadata filter
            include_metadata: Whether to include metadata in results

        Returns:
            List of matches with id, score, and metadata
        """
        results = self.index.query(
            vector=embedding,
            top_k=top_k,
            namespace=namespace,
            filter=filter,
            include_metadata=include_metadata,
        )

        return [
            {
                "id": match.id,
                "score": match.score,
                "metadata": match.metadata if include_metadata else {},
            }
            for match in results.matches
        ]

    def delete(
        self,
        ids: Optional[List[str]] = None,
        filter: Optional[dict] = None,
        namespace: str = "",
        delete_all: bool = False,
    ):
        """
        Delete vectors from the index.

        Args:
            ids: Specific vector IDs to delete
            filter: Metadata filter for deletion
            namespace: Optional namespace
            delete_all: Delete all vectors in namespace
        """
        if delete_all:
            self.index.delete(delete_all=True, namespace=namespace)
        elif ids:
            self.index.delete(ids=ids, namespace=namespace)
        elif filter:
            self.index.delete(filter=filter, namespace=namespace)

    def stats(self) -> dict:
        """Get index statistics."""
        return self.index.describe_index_stats()
