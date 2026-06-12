"""Word document (.docx) parser."""

import io
from pathlib import Path
from typing import List, Tuple, Union

from docx import Document


def extract_text_from_docx(source: Union[str, Path, bytes]) -> List[Tuple[int, str]]:
    """
    Extract text from a Word document.

    Args:
        source: Path to .docx file or bytes content

    Returns:
        List of (page_number, text) tuples.
        Note: Word docs don't have reliable page numbers, so we use
        paragraph groups as "pages" (every ~10 paragraphs).
    """
    if isinstance(source, bytes):
        doc = Document(io.BytesIO(source))
    else:
        doc = Document(source)

    # Collect all paragraphs
    paragraphs = []
    for para in doc.paragraphs:
        text = para.text.strip()
        if text:
            paragraphs.append(text)

    # Also get text from tables
    for table in doc.tables:
        for row in table.rows:
            row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
            if row_text:
                paragraphs.append(row_text)

    if not paragraphs:
        return []

    # Group paragraphs into "pages" (roughly 10 paragraphs each)
    # This gives reasonable chunk boundaries
    page_size = 10
    pages = []

    for i in range(0, len(paragraphs), page_size):
        page_num = (i // page_size) + 1
        page_text = "\n\n".join(paragraphs[i : i + page_size])
        pages.append((page_num, page_text))

    return pages


def get_docx_page_count(source: Union[str, Path, bytes]) -> int:
    """Get approximate page count for a Word document."""
    pages = extract_text_from_docx(source)
    return len(pages)
