"""Metadata schemas for documents and chunks."""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class DocumentMetadata:
    """Metadata for an ingested document."""

    doc_id: str
    title: str
    filename: str
    doc_type: str = "casebook"  # casebook | supplement | admin
    access_level: str = "class"  # class | staff
    class_number: Optional[int] = None
    week: Optional[int] = None
    total_pages: int = 0
    total_chunks: int = 0

    def to_dict(self) -> dict:
        return {
            "doc_id": self.doc_id,
            "title": self.title,
            "filename": self.filename,
            "doc_type": self.doc_type,
            "access_level": self.access_level,
            "class_number": self.class_number,
            "week": self.week,
            "total_pages": self.total_pages,
            "total_chunks": self.total_chunks,
        }


@dataclass
class ChunkMetadata:
    """Metadata for a text chunk."""

    doc_id: str
    chunk_id: int
    filename: str
    title: str
    page_start: int
    page_end: int
    char_start: int
    char_end: int
    doc_type: str = "casebook"
    access_level: str = "class"
    class_date: Optional[str] = None  # e.g., "2025-01-28"
    class_topic: Optional[str] = None  # e.g., "Week 3: Core Concepts"
    timestamp_start: Optional[str] = None  # e.g., "00:07:00" for transcripts
    timestamp_end: Optional[str] = None  # e.g., "00:12:00" for transcripts
    source_modified_time: Optional[str] = None  # Drive modifiedTime at index time

    def to_dict(self) -> dict:
        result = {
            "doc_id": self.doc_id,
            "chunk_id": self.chunk_id,
            "filename": self.filename,
            "title": self.title,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "char_start": self.char_start,
            "char_end": self.char_end,
            "doc_type": self.doc_type,
            "access_level": self.access_level,
        }
        # Only include optional fields if set
        if self.class_date:
            result["class_date"] = self.class_date
        if self.class_topic:
            result["class_topic"] = self.class_topic
        if self.timestamp_start:
            result["timestamp_start"] = self.timestamp_start
        if self.timestamp_end:
            result["timestamp_end"] = self.timestamp_end
        if self.source_modified_time:
            result["source_modified_time"] = self.source_modified_time
        return result

    def format_citation(self) -> str:
        """Format as a pinpoint citation."""
        if self.page_start == self.page_end:
            return f"{self.title} p. {self.page_start}"
        return f"{self.title} pp. {self.page_start}-{self.page_end}"
