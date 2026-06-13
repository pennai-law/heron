"""Sync logic for Google Drive to Pinecone."""

import hashlib
import io
import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Optional

from bot.config import CHUNK_OVERLAP, CHUNK_SIZE
from bot.ingestion.chunker import chunk_text
from bot.ingestion.doc_parser import extract_text_from_docx
from bot.ingestion.gdrive import GoogleDriveClient
from bot.ingestion.md_parser import extract_text_from_markdown, extract_yaml_frontmatter
from bot.ingestion.metadata import ChunkMetadata, DocumentMetadata
from bot.ingestion.pdf_parser import extract_text_from_pdf
from bot.rag.embeddings import get_embeddings
from bot.rag.vectorstore import VectorStore

# Default state file location
DEFAULT_STATE_FILE = Path(__file__).parent.parent.parent / "data" / "sync_state.json"


class DriveSync:
    """Handles syncing files from Google Drive to Pinecone."""

    def __init__(
        self,
        folder_id: str,
        credentials_path: Optional[str] = None,
        state_file: Optional[Path] = None,
    ):
        """
        Initialize the sync handler.

        Args:
            folder_id: Google Drive folder ID
            credentials_path: Path to service account JSON
            state_file: Path to state tracking file
        """
        self.folder_id = folder_id
        self.drive = GoogleDriveClient(credentials_path)
        self.vectorstore = VectorStore()
        self.state_file = state_file or DEFAULT_STATE_FILE

        # Ensure state directory exists
        self.state_file.parent.mkdir(parents=True, exist_ok=True)

        # Load existing state
        self.state = self._load_state()

    def _load_state(self) -> dict:
        """Load sync state from file."""
        if self.state_file.exists():
            with open(self.state_file) as f:
                state = json.load(f)
            if state.get("files"):
                return state
        return {"files": {}, "last_sync": None}

    def _rebuild_state_from_pinecone(self, drive_files: list) -> int:
        """Rebuild sync state by checking which Drive files are already in Pinecone.

        For each Drive file, computes the doc_id and checks if chunk_0 exists
        in Pinecone. If it does, the file is marked as synced with its current
        modified_time (so it won't be re-ingested unless Drive has a newer version).

        Returns:
            Number of files found in Pinecone.
        """
        if not drive_files:
            return 0

        print("State file is empty — checking Pinecone for existing vectors...")

        # Build mapping: chunk_0 vector ID -> drive file info
        check_map = {}
        for f in drive_files:
            doc_id = self._generate_doc_id(f["id"])
            chunk_0_id = f"{doc_id}_chunk_0"
            check_map[chunk_0_id] = (f["id"], f["name"], f["modifiedTime"], doc_id)

        # Batch fetch from Pinecone (up to 1000 IDs per call)
        recovered = 0
        chunk_0_ids = list(check_map.keys())
        batch_size = 1000

        for i in range(0, len(chunk_0_ids), batch_size):
            batch = chunk_0_ids[i : i + batch_size]
            try:
                result = self.vectorstore.index.fetch(ids=batch)
                for vec_id in result.vectors:
                    if vec_id in check_map:
                        file_id, name, modified_time, doc_id = check_map[vec_id]
                        chunk0_meta = getattr(result.vectors[vec_id], "metadata", None)
                        indexed_time = self._resolve_indexed_time(chunk0_meta, modified_time)
                        self.state["files"][file_id] = {
                            "name": name,
                            "doc_id": doc_id,
                            "modified_time": indexed_time,
                            "chunks": -1,  # unknown, reconstructed from Pinecone
                        }
                        recovered += 1
            except Exception as e:
                print(f"  Warning: Pinecone fetch failed: {e}")

        if recovered:
            print(f"  Recovered state for {recovered}/{len(drive_files)} files from Pinecone")
            self._save_state()
        else:
            print("  No existing vectors found — full sync needed")

        return recovered

    def _save_state(self):
        """Save sync state to file."""
        self.state["last_sync"] = datetime.now().isoformat()
        with open(self.state_file, "w") as f:
            json.dump(self.state, f, indent=2)

    def sync(self, dry_run: bool = False) -> dict:
        """
        Sync files from Google Drive to Pinecone.

        Args:
            dry_run: If True, only report what would be done

        Returns:
            Summary dict with added, updated, deleted, unchanged counts
        """
        print(f"Syncing from Google Drive folder: {self.folder_id}")
        print(f"State file: {self.state_file}")

        # Get current files in Drive
        drive_files = self.drive.list_files_in_folder(self.folder_id)
        print(f"Found {len(drive_files)} files in Drive folder")

        # If state is empty, try to rebuild from Pinecone
        if not self.state["files"] and not dry_run:
            self._rebuild_state_from_pinecone(drive_files)

        # Track what we find
        current_file_ids = set()
        summary = {"added": 0, "updated": 0, "deleted": 0, "unchanged": 0, "errors": 0, "failed_files": []}

        # Process each file
        for file_info in drive_files:
            file_id = file_info["id"]
            file_name = file_info["name"]
            modified_time = file_info["modifiedTime"]
            current_file_ids.add(file_id)

            # Check if file is in state
            if file_id in self.state["files"]:
                stored = self.state["files"][file_id]
                if stored["modified_time"] == modified_time:
                    print(f"  [unchanged] {file_name}")
                    summary["unchanged"] += 1
                    continue
                else:
                    print(f"  [updated] {file_name}")
                    if not dry_run:
                        # Delete old vectors
                        self._delete_file_vectors(stored["doc_id"])
                        # Re-ingest
                        success, error = self._ingest_file(file_info)
                        if success:
                            summary["updated"] += 1
                            self._save_state()
                        else:
                            summary["errors"] += 1
                            summary["failed_files"].append({"name": file_name, "error": error})
                    else:
                        summary["updated"] += 1
            else:
                print(f"  [new] {file_name}")
                if not dry_run:
                    success, error = self._ingest_file(file_info)
                    if success:
                        summary["added"] += 1
                        self._save_state()
                    else:
                        summary["errors"] += 1
                        summary["failed_files"].append({"name": file_name, "error": error})
                else:
                    summary["added"] += 1

        # Check for deleted files
        stored_file_ids = set(self.state["files"].keys())
        deleted_ids = stored_file_ids - current_file_ids

        for file_id in deleted_ids:
            stored = self.state["files"][file_id]
            print(f"  [deleted] {stored['name']}")
            if not dry_run:
                self._delete_file_vectors(stored["doc_id"])
                del self.state["files"][file_id]
            summary["deleted"] += 1

        # Save state
        if not dry_run:
            self._save_state()

        print(f"\nSync complete: {summary}")
        return summary

    @staticmethod
    def _resolve_indexed_time(chunk0_metadata, current_modified_time: str) -> str:
        """Pick the modifiedTime to store in sync state for a recovered file.

        Prefer the index-time value persisted in chunk metadata; fall back to
        the current Drive modifiedTime for chunks indexed before that field
        existed (no regression vs. legacy behavior).
        """
        if chunk0_metadata:
            indexed = chunk0_metadata.get("source_modified_time")
            if indexed:
                return indexed
        return current_modified_time

    def _generate_doc_id(self, file_id: str) -> str:
        """Generate a document ID from file ID."""
        return hashlib.md5(file_id.encode()).hexdigest()[:12]

    def _ingest_file(self, file_info: dict) -> tuple[bool, str | None]:
        """
        Ingest a single file into Pinecone.

        Returns:
            Tuple of (success, error_message). error_message is None if successful.
        """
        file_id = file_info["id"]
        file_name = file_info["name"]
        mime_type = file_info["mimeType"]
        modified_time = file_info["modifiedTime"]

        doc_id = self._generate_doc_id(file_id)
        default_title = " ".join(Path(file_name).stem.replace("_", " ").replace("-", " ").split()).title()

        # Extract frontmatter for markdown files
        frontmatter = {}
        if file_name.endswith((".md", ".txt")):
            try:
                content = self.drive.download_file(file_id)
                text_content = content.decode("utf-8")
                frontmatter = extract_yaml_frontmatter(text_content)
                if frontmatter:
                    print(f"    Found frontmatter: date={frontmatter.get('date')}, topic={frontmatter.get('topic')}")
            except Exception as e:
                print(f"    Could not extract frontmatter: {e}")

        # Extract class_date and class_topic from frontmatter
        class_date = frontmatter.get("date")
        if class_date and not isinstance(class_date, str):
            class_date = str(class_date)  # Handle date objects
        class_topic = frontmatter.get("topic") or frontmatter.get("title")

        try:
            # Get content based on file type
            pages = self._extract_pages(file_info)

            if not pages:
                print(f"    No content extracted from {file_name}")
                return False, "No content extracted (unsupported format or empty file)"

            print(f"    Extracted {len(pages)} pages/sections")

            # Chunk the text
            chunks = chunk_text(pages, CHUNK_SIZE, CHUNK_OVERLAP)
            print(f"    Created {len(chunks)} chunks")

            # Create metadata and texts
            chunk_texts = []
            chunk_ids = []
            metadata_dicts = []

            for i, chunk in enumerate(chunks):
                # Use source_title from chunk if available, otherwise default
                title = chunk.get("source_title", default_title)

                chunk_meta = ChunkMetadata(
                    doc_id=doc_id,
                    chunk_id=i,
                    filename=file_name,
                    title=title,
                    page_start=chunk["page_start"],
                    page_end=chunk["page_end"],
                    char_start=chunk["char_start"],
                    char_end=chunk["char_end"],
                    class_date=class_date,
                    class_topic=class_topic,
                    timestamp_start=chunk.get("timestamp_start"),
                    timestamp_end=chunk.get("timestamp_end"),
                    source_modified_time=modified_time,
                )
                meta_dict = chunk_meta.to_dict()
                meta_dict["text"] = chunk["text"]
                metadata_dicts.append(meta_dict)
                chunk_texts.append(chunk["text"])
                chunk_ids.append(f"{doc_id}_chunk_{i}")

            # Generate embeddings
            print(f"    Generating embeddings...")
            embeddings = get_embeddings(chunk_texts)

            # Store in Pinecone
            print(f"    Storing in Pinecone...")
            self.vectorstore.upsert(
                ids=chunk_ids,
                embeddings=embeddings,
                metadata=metadata_dicts,
            )

            # Update state
            self.state["files"][file_id] = {
                "name": file_name,
                "doc_id": doc_id,
                "modified_time": modified_time,
                "chunks": len(chunks),
            }

            print(f"    Done: {title} ({len(chunks)} chunks)")
            return True, None

        except Exception as e:
            error_msg = str(e)
            print(f"    Error ingesting {file_name}: {error_msg}")
            return False, error_msg

    def _extract_pages(self, file_info: dict) -> list:
        """Extract pages/sections from a file."""
        file_name = file_info["name"]
        mime_type = file_info["mimeType"]

        # Google Docs - export as text
        if mime_type == "application/vnd.google-apps.document":
            content = self.drive.export_google_doc(file_info["id"], "text/plain")
            text = content.decode("utf-8")
            # Split by double newlines for "pages"
            sections = [s.strip() for s in text.split("\n\n\n") if s.strip()]
            return [(i + 1, s) for i, s in enumerate(sections)] if sections else [(1, text)]

        # Google Sheets - export as CSV
        elif mime_type == "application/vnd.google-apps.spreadsheet":
            content = self.drive.export_google_doc(file_info["id"], "text/csv")
            text = content.decode("utf-8")
            return [(1, text)]

        # CSV files
        elif file_name.endswith(".csv") or mime_type == "text/csv":
            content = self.drive.download_file(file_info["id"])
            text = content.decode("utf-8")
            return [(1, text)]

        # Markdown/text files
        elif file_name.endswith((".md", ".txt")) or mime_type in ["text/plain", "text/markdown"]:
            content = self.drive.download_file(file_info["id"])
            # Write to temp file for md_parser, pass real filename for titles
            with tempfile.NamedTemporaryFile(mode="wb", suffix=".md", delete=False) as f:
                f.write(content)
                temp_path = f.name
            # Derive a clean title from the Drive filename (not the temp path)
            source_title = " ".join(Path(file_name).stem.replace("_", " ").replace("-", " ").split()).title()
            try:
                pages = extract_text_from_markdown(temp_path, default_source=source_title)
            finally:
                os.unlink(temp_path)
            return pages

        # PDF files
        elif file_name.endswith(".pdf") or mime_type == "application/pdf":
            content = self.drive.download_file(file_info["id"])
            with tempfile.NamedTemporaryFile(mode="wb", suffix=".pdf", delete=False) as f:
                f.write(content)
                temp_path = f.name
            try:
                pages = extract_text_from_pdf(temp_path)
            finally:
                os.unlink(temp_path)
            return pages

        # Word documents
        elif file_name.endswith(".docx") or "wordprocessingml" in mime_type:
            content = self.drive.download_file(file_info["id"])
            return extract_text_from_docx(content)

        else:
            print(f"    Unsupported file type: {mime_type}")
            return []

    def _delete_file_vectors(self, doc_id: str):
        """Delete all vectors for a document."""
        print(f"    Deleting vectors for doc_id: {doc_id}")
        try:
            self.vectorstore.delete(filter={"doc_id": doc_id})
        except Exception as e:
            print(f"    Error deleting vectors: {e}")

    def clear_all(self):
        """Clear all synced data (vectors and state)."""
        print("Clearing all synced data...")

        # Delete all vectors for tracked files
        for file_id, info in self.state["files"].items():
            self._delete_file_vectors(info["doc_id"])

        # Clear state
        self.state = {"files": {}, "last_sync": None}
        self._save_state()

        print("All synced data cleared.")
