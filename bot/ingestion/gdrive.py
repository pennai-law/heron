"""Google Drive API client for accessing course materials."""

import io
import json
import os
from pathlib import Path
from typing import List, Optional

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload, MediaIoBaseUpload

# Scopes needed for read/write access to Drive
SCOPES = ["https://www.googleapis.com/auth/drive"]


class GoogleDriveClient:
    """Client for interacting with Google Drive API."""

    def __init__(self, credentials_path: Optional[str] = None):
        """
        Initialize the Drive client.

        Args:
            credentials_path: Path to service account JSON file.
                            Falls back to GOOGLE_SERVICE_ACCOUNT_JSON env var (JSON string)
                            or GOOGLE_SERVICE_ACCOUNT_FILE env var (file path).
        """
        credentials = None

        # Option 1: Explicit path provided
        if credentials_path and Path(credentials_path).exists():
            credentials = service_account.Credentials.from_service_account_file(
                credentials_path, scopes=SCOPES
            )

        # Option 2: JSON string in env var (for Railway/cloud deployment)
        if credentials is None:
            json_str = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
            if json_str:
                credentials_info = json.loads(json_str)
                credentials = service_account.Credentials.from_service_account_info(
                    credentials_info, scopes=SCOPES
                )

        # Option 3: File path in env var
        if credentials is None:
            file_path = os.environ.get("GOOGLE_SERVICE_ACCOUNT_FILE")
            if file_path and Path(file_path).exists():
                credentials = service_account.Credentials.from_service_account_file(
                    file_path, scopes=SCOPES
                )

        if credentials is None:
            raise ValueError(
                "Google service account credentials not found. "
                "Set GOOGLE_SERVICE_ACCOUNT_JSON (JSON string) or GOOGLE_SERVICE_ACCOUNT_FILE (file path)."
            )

        self.service = build("drive", "v3", credentials=credentials)

    def list_files_in_folder(self, folder_id: str) -> List[dict]:
        """
        List all files in a Google Drive folder.

        Args:
            folder_id: The ID of the folder (from the URL)

        Returns:
            List of file metadata dicts with id, name, mimeType, modifiedTime
        """
        files = []
        page_token = None

        while True:
            query = f"'{folder_id}' in parents and trashed = false"
            response = (
                self.service.files()
                .list(
                    q=query,
                    spaces="drive",
                    fields="nextPageToken, files(id, name, mimeType, modifiedTime)",
                    pageToken=page_token,
                    supportsAllDrives=True,
                    includeItemsFromAllDrives=True,
                )
                .execute()
            )

            files.extend(response.get("files", []))
            page_token = response.get("nextPageToken")

            if not page_token:
                break

        return files

    def download_file(self, file_id: str) -> bytes:
        """
        Download a file's content.

        Args:
            file_id: The file ID

        Returns:
            File content as bytes
        """
        request = self.service.files().get_media(fileId=file_id, supportsAllDrives=True)
        buffer = io.BytesIO()
        downloader = MediaIoBaseDownload(buffer, request)

        done = False
        while not done:
            _, done = downloader.next_chunk()

        buffer.seek(0)
        return buffer.read()

    def upload_file(
        self,
        filename: str,
        content: bytes,
        folder_id: str,
        mime_type: Optional[str] = None,
    ) -> dict:
        """
        Upload a file to Google Drive.

        Args:
            filename: Name for the file in Drive
            content: File content as bytes
            folder_id: ID of the folder to upload to
            mime_type: MIME type of the file (auto-detected if not provided)

        Returns:
            File metadata dict with id, name, etc.
        """
        # Auto-detect mime type if not provided
        if mime_type is None:
            ext = Path(filename).suffix.lower()
            mime_map = {
                ".pdf": "application/pdf",
                ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ".doc": "application/msword",
                ".md": "text/markdown",
                ".txt": "text/plain",
            }
            mime_type = mime_map.get(ext, "application/octet-stream")

        file_metadata = {
            "name": filename,
            "parents": [folder_id],
        }

        media = MediaIoBaseUpload(
            io.BytesIO(content),
            mimetype=mime_type,
            resumable=True,
        )

        file = (
            self.service.files()
            .create(
                body=file_metadata,
                media_body=media,
                fields="id, name, mimeType, modifiedTime",
                supportsAllDrives=True,
            )
            .execute()
        )

        return file

    def export_google_doc(self, file_id: str, mime_type: str = "text/plain") -> bytes:
        """
        Export a Google Doc/Sheet to a different format.

        Args:
            file_id: The file ID
            mime_type: Export format (text/plain, text/csv, etc.)

        Returns:
            Exported content as bytes
        """
        request = self.service.files().export_media(fileId=file_id, mimeType=mime_type)
        buffer = io.BytesIO()
        downloader = MediaIoBaseDownload(buffer, request)

        done = False
        while not done:
            _, done = downloader.next_chunk()

        buffer.seek(0)
        return buffer.read()

    def get_file_content(self, file_info: dict) -> Optional[str]:
        """
        Get text content from a file based on its type.

        Args:
            file_info: File metadata dict with id, name, mimeType

        Returns:
            Text content or None if unsupported type
        """
        file_id = file_info["id"]
        mime_type = file_info["mimeType"]
        name = file_info["name"]

        try:
            # Google Docs
            if mime_type == "application/vnd.google-apps.document":
                content = self.export_google_doc(file_id, "text/plain")
                return content.decode("utf-8")

            # Google Sheets
            elif mime_type == "application/vnd.google-apps.spreadsheet":
                content = self.export_google_doc(file_id, "text/csv")
                return content.decode("utf-8")

            # Regular files - download
            elif mime_type in [
                "text/plain",
                "text/markdown",
                "application/octet-stream",  # Sometimes used for .md
            ] or name.endswith((".md", ".txt")):
                content = self.download_file(file_id)
                return content.decode("utf-8")

            # PDF - return bytes for pdf parser
            elif mime_type == "application/pdf" or name.endswith(".pdf"):
                return self.download_file(file_id)

            # Word docs - return bytes for docx parser
            elif (
                mime_type
                == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                or name.endswith(".docx")
            ):
                return self.download_file(file_id)

            else:
                print(f"  Unsupported file type: {mime_type} ({name})")
                return None

        except Exception as e:
            print(f"  Error reading {name}: {e}")
            return None


def get_folder_id_from_url(url: str) -> str:
    """
    Extract folder ID from a Google Drive URL.

    Args:
        url: Google Drive folder URL

    Returns:
        Folder ID string
    """
    # Handle different URL formats
    # https://drive.google.com/drive/folders/FOLDER_ID
    # https://drive.google.com/drive/u/0/folders/FOLDER_ID
    if "/folders/" in url:
        folder_id = url.split("/folders/")[-1]
        # Remove any query params
        folder_id = folder_id.split("?")[0]
        return folder_id
    return url  # Assume it's already just the ID
