#!/usr/bin/env python3
"""CLI script for syncing Google Drive folder to Pinecone."""

import argparse
import os
import sys
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv

from bot.ingestion.gdrive import get_folder_id_from_url
from bot.ingestion.sync import DriveSync


def main():
    parser = argparse.ArgumentParser(
        description="Sync files from Google Drive to Pinecone vector store"
    )
    parser.add_argument(
        "--folder",
        "-f",
        help="Google Drive folder ID or URL (defaults to GDRIVE_FOLDER_ID env var)",
    )
    parser.add_argument(
        "--credentials",
        "-c",
        help="Path to service account JSON (defaults to GOOGLE_SERVICE_ACCOUNT_FILE env var)",
    )
    parser.add_argument(
        "--dry-run",
        "-n",
        action="store_true",
        help="Show what would be done without making changes",
    )
    parser.add_argument(
        "--clear",
        action="store_true",
        help="Clear all synced data (vectors and state) before syncing",
    )
    parser.add_argument(
        "--clear-only",
        action="store_true",
        help="Only clear synced data, don't sync",
    )

    args = parser.parse_args()

    # Load environment variables
    load_dotenv()

    # Get folder ID
    folder_id = args.folder or os.environ.get("GDRIVE_FOLDER_ID")
    if not folder_id:
        print("Error: No folder ID provided.")
        print("Either pass --folder or set GDRIVE_FOLDER_ID environment variable.")
        sys.exit(1)

    # Extract folder ID from URL if needed
    folder_id = get_folder_id_from_url(folder_id)

    # Get credentials path
    credentials = args.credentials or os.environ.get("GOOGLE_SERVICE_ACCOUNT_FILE")

    print("=" * 60)
    print("Google Drive to Pinecone Sync")
    print("=" * 60)

    try:
        syncer = DriveSync(
            folder_id=folder_id,
            credentials_path=credentials,
        )

        if args.clear_only:
            syncer.clear_all()
            print("Done.")
            return

        if args.clear:
            syncer.clear_all()
            print()

        if args.dry_run:
            print("[DRY RUN] No changes will be made.\n")

        summary = syncer.sync(dry_run=args.dry_run)

        print()
        print("=" * 60)
        print("Summary:")
        print(f"  Added:     {summary['added']}")
        print(f"  Updated:   {summary['updated']}")
        print(f"  Deleted:   {summary['deleted']}")
        print(f"  Unchanged: {summary['unchanged']}")
        print(f"  Errors:    {summary['errors']}")
        print("=" * 60)

    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
