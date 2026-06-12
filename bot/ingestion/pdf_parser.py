"""PDF text extraction module."""

from pathlib import Path
from typing import List, Tuple

from pypdf import PdfReader


def extract_text_from_pdf(pdf_path: str | Path) -> List[Tuple[int, str]]:
    """
    Extract text from a PDF file.

    Args:
        pdf_path: Path to the PDF file

    Returns:
        List of (page_number, text) tuples (1-indexed pages)
    """
    pdf_path = Path(pdf_path)
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    reader = PdfReader(pdf_path)
    pages = []

    for i, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        # Clean up text
        text = text.strip()
        if text:
            pages.append((i + 1, text))  # 1-indexed page numbers

    return pages


def get_pdf_page_count(pdf_path: str | Path) -> int:
    """Get the total number of pages in a PDF."""
    reader = PdfReader(pdf_path)
    return len(reader.pages)
