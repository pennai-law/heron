"""Text chunking module with page tracking."""

import re
from typing import List, Tuple, Union

from bot.config import CHUNK_OVERLAP, CHUNK_SIZE

# Pattern for timestamp comments embedded by the markdown parser
_TIMESTAMP_PATTERN = re.compile(r'<!--\s*timestamp:(\d{1,2}:\d{2}(?::\d{2})?)\s*-->')


def chunk_text(
    pages: List[Union[Tuple[int, str], Tuple[int, str, str]]],
    chunk_size: int = CHUNK_SIZE,
    chunk_overlap: int = CHUNK_OVERLAP,
) -> List[dict]:
    """
    Chunk text while preserving page number and source information.

    Args:
        pages: List of (page_number, text) or (page_number, text, source_title) tuples
        chunk_size: Target size for each chunk in characters
        chunk_overlap: Overlap between chunks in characters

    Returns:
        List of chunk dicts with keys:
        - text: The chunk text
        - page_start: Starting page number
        - page_end: Ending page number
        - char_start: Character offset in full document
        - char_end: Character end offset
        - source_title: Source title (if provided)
    """
    chunks = []
    current_chunk = ""
    current_page_start = 1
    current_page_end = 1
    current_source = None
    current_ts_start = None  # First timestamp in the current chunk
    current_ts_end = None    # Most recent timestamp seen
    char_offset = 0
    chunk_char_start = 0

    for page_data in pages:
        # Handle both 2-tuple and 3-tuple formats
        if len(page_data) == 3:
            page_num, page_text, source_title = page_data
        else:
            page_num, page_text = page_data
            source_title = None

        # Extract embedded timestamp comment (if present)
        ts_match = _TIMESTAMP_PATTERN.search(page_text)
        section_timestamp = ts_match.group(1) if ts_match else None
        if section_timestamp:
            # Remove the timestamp comment from the text
            page_text = _TIMESTAMP_PATTERN.sub('', page_text).strip()
            if current_ts_start is None:
                current_ts_start = section_timestamp
            current_ts_end = section_timestamp

        # Add page text to current chunk
        if current_chunk:
            current_chunk += "\n\n"

        chunk_start_in_page = len(current_chunk)
        current_chunk += page_text
        current_page_end = page_num
        if source_title:
            current_source = source_title

        # Check if we need to split
        while len(current_chunk) >= chunk_size:
            # Find a good split point (end of sentence or paragraph)
            split_point = find_split_point(current_chunk, chunk_size)

            chunk_text_content = current_chunk[:split_point].strip()
            if chunk_text_content:
                chunk_dict = {
                    "text": chunk_text_content,
                    "page_start": current_page_start,
                    "page_end": current_page_end,
                    "char_start": chunk_char_start,
                    "char_end": chunk_char_start + len(chunk_text_content),
                }
                if current_source:
                    chunk_dict["source_title"] = current_source
                if current_ts_start:
                    chunk_dict["timestamp_start"] = current_ts_start
                if current_ts_end:
                    chunk_dict["timestamp_end"] = current_ts_end
                chunks.append(chunk_dict)

            # Move to next chunk with overlap
            overlap_start = max(0, split_point - chunk_overlap)
            current_chunk = current_chunk[overlap_start:]
            chunk_char_start += overlap_start
            current_page_start = current_page_end
            # Carry forward the last timestamp as the start of the next chunk
            current_ts_start = current_ts_end

        char_offset += len(page_text) + 2  # +2 for \n\n

    # Don't forget the last chunk
    if current_chunk.strip():
        chunk_dict = {
            "text": current_chunk.strip(),
            "page_start": current_page_start,
            "page_end": current_page_end,
            "char_start": chunk_char_start,
            "char_end": chunk_char_start + len(current_chunk.strip()),
        }
        if current_source:
            chunk_dict["source_title"] = current_source
        if current_ts_start:
            chunk_dict["timestamp_start"] = current_ts_start
        if current_ts_end:
            chunk_dict["timestamp_end"] = current_ts_end
        chunks.append(chunk_dict)

    return chunks


def find_split_point(text: str, target: int) -> int:
    """
    Find a good split point near the target position.
    Prefers paragraph breaks, then sentence ends, then word boundaries.
    """
    # Look for paragraph break near target
    search_start = max(0, target - 200)
    search_end = min(len(text), target + 200)
    search_region = text[search_start:search_end]

    # Try paragraph break first
    para_break = search_region.rfind("\n\n")
    if para_break != -1:
        return search_start + para_break + 2

    # Try sentence end
    for ending in [". ", ".\n", "? ", "?\n", "! ", "!\n"]:
        sent_end = search_region.rfind(ending)
        if sent_end != -1:
            return search_start + sent_end + len(ending)

    # Fall back to word boundary
    space = text.rfind(" ", search_start, target)
    if space != -1:
        return space + 1

    # Last resort: split at target
    return target
