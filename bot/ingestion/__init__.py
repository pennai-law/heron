"""Document ingestion pipeline for IP course materials."""

from .chunker import chunk_text
from .md_parser import extract_text_from_markdown
from .metadata import ChunkMetadata, DocumentMetadata
from .pdf_parser import extract_text_from_pdf

__all__ = [
    "extract_text_from_pdf",
    "extract_text_from_markdown",
    "chunk_text",
    "DocumentMetadata",
    "ChunkMetadata",
]
