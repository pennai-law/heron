#!/usr/bin/env python3
"""
Ingestion script for IP course materials.

Usage:
    python scripts/ingest.py <path> [--title "Document Title"] [--type casebook|supplement|admin]

Examples:
    python scripts/ingest.py docs/reader_ch1.pdf --title "Course Reader Chapter 1"
    python scripts/ingest.py docs/week1_overview.md --title "Week 1 Overview"
    python scripts/ingest.py docs/ --type supplement
"""

import argparse
import hashlib
import sys
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from bot.config import CHUNK_OVERLAP, CHUNK_SIZE
from bot.ingestion.chunker import chunk_text
from bot.ingestion.metadata import ChunkMetadata, DocumentMetadata
from bot.ingestion.md_parser import extract_text_from_markdown, get_markdown_section_count
from bot.ingestion.pdf_parser import extract_text_from_pdf, get_pdf_page_count
from bot.rag.embeddings import get_embeddings
from bot.rag.vectorstore import VectorStore


def generate_doc_id(filepath: Path) -> str:
    """Generate a unique document ID from filepath."""
    return hashlib.md5(str(filepath.absolute()).encode()).hexdigest()[:12]


def ingest_file(
    file_path: Path,
    title: str | None = None,
    doc_type: str = "casebook",
    access_level: str = "class",
) -> DocumentMetadata:
    """
    Ingest a single file (PDF or Markdown) into the vector store.

    Args:
        file_path: Path to file
        title: Document title (defaults to filename)
        doc_type: Type of document (casebook, supplement, admin)
        access_level: Access level (class, staff)

    Returns:
        DocumentMetadata for the ingested document
    """
    print(f"\nIngesting: {file_path}")

    # Generate metadata
    doc_id = generate_doc_id(file_path)
    title = title or file_path.stem.replace("_", " ").replace("-", " ").title()

    suffix = file_path.suffix.lower()

    # Extract text based on file type
    if suffix == ".pdf":
        total_pages = get_pdf_page_count(file_path)
        pages = extract_text_from_pdf(file_path)
        page_label = "pages"
    elif suffix in (".md", ".markdown", ".txt"):
        total_pages = get_markdown_section_count(file_path)
        pages = extract_text_from_markdown(file_path)
        page_label = "sections"
    else:
        raise ValueError(f"Unsupported file type: {suffix}")

    print(f"  Doc ID: {doc_id}")
    print(f"  Title: {title}")
    print(f"  {page_label.capitalize()}: {total_pages}")

    print(f"  Extracted {len(pages)} {page_label} with text")

    # Chunk text
    print("  Chunking text...")
    chunks = chunk_text(pages, CHUNK_SIZE, CHUNK_OVERLAP)
    print(f"  Created {len(chunks)} chunks")

    # Create chunk metadata
    chunk_metadata_list = []
    chunk_texts = []
    chunk_ids = []

    for i, chunk in enumerate(chunks):
        chunk_meta = ChunkMetadata(
            doc_id=doc_id,
            chunk_id=i,
            filename=file_path.name,
            title=title,
            page_start=chunk["page_start"],
            page_end=chunk["page_end"],
            char_start=chunk["char_start"],
            char_end=chunk["char_end"],
            doc_type=doc_type,
            access_level=access_level,
        )
        chunk_metadata_list.append(chunk_meta)
        chunk_texts.append(chunk["text"])
        chunk_ids.append(f"{doc_id}_chunk_{i}")

    # Generate embeddings
    print("  Generating embeddings...")
    embeddings = get_embeddings(chunk_texts)
    print(f"  Generated {len(embeddings)} embeddings")

    # Store in vector database
    print("  Storing in Pinecone...")
    store = VectorStore()

    # Include text in metadata for retrieval
    metadata_dicts = []
    for meta, text in zip(chunk_metadata_list, chunk_texts):
        meta_dict = meta.to_dict()
        meta_dict["text"] = text  # Store text for retrieval
        metadata_dicts.append(meta_dict)

    upserted = store.upsert(
        ids=chunk_ids,
        embeddings=embeddings,
        metadata=metadata_dicts,
    )
    print(f"  Stored {upserted} vectors")

    # Create document metadata
    doc_meta = DocumentMetadata(
        doc_id=doc_id,
        title=title,
        filename=file_path.name,
        doc_type=doc_type,
        access_level=access_level,
        total_pages=total_pages,
        total_chunks=len(chunks),
    )

    print(f"  Done: {title}")
    return doc_meta


def ingest_directory(
    dir_path: Path,
    doc_type: str = "casebook",
    access_level: str = "class",
) -> list[DocumentMetadata]:
    """Ingest all supported files in a directory."""
    supported_extensions = {".pdf", ".md", ".markdown", ".txt"}
    files = [f for f in dir_path.iterdir() if f.suffix.lower() in supported_extensions]

    print(f"Found {len(files)} supported files in {dir_path}")

    results = []
    for file_path in sorted(files):
        try:
            meta = ingest_file(file_path, doc_type=doc_type, access_level=access_level)
            results.append(meta)
        except Exception as e:
            print(f"  ERROR ingesting {file_path}: {e}")

    return results


def main():
    parser = argparse.ArgumentParser(description="Ingest course materials into vector store")
    parser.add_argument("path", help="File or directory to ingest (PDF, MD, TXT)")
    parser.add_argument("--title", "-t", help="Document title (for single file)")
    parser.add_argument(
        "--type",
        "-T",
        choices=["casebook", "supplement", "admin"],
        default="casebook",
        help="Document type",
    )
    parser.add_argument(
        "--access",
        "-a",
        choices=["class", "staff"],
        default="class",
        help="Access level",
    )

    args = parser.parse_args()
    path = Path(args.path)

    if not path.exists():
        print(f"Error: Path not found: {path}")
        sys.exit(1)

    if path.is_file():
        supported = {".pdf", ".md", ".markdown", ".txt"}
        if path.suffix.lower() not in supported:
            print(f"Error: Unsupported file type: {path.suffix}")
            print(f"Supported types: {', '.join(supported)}")
            sys.exit(1)
        ingest_file(path, title=args.title, doc_type=args.type, access_level=args.access)
    elif path.is_dir():
        results = ingest_directory(path, doc_type=args.type, access_level=args.access)
        print(f"\n=== Summary ===")
        print(f"Ingested {len(results)} documents")
        for meta in results:
            print(f"  - {meta.title}: {meta.total_chunks} chunks")
    else:
        print(f"Error: Invalid path: {path}")
        sys.exit(1)


if __name__ == "__main__":
    main()
