import re

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
CHUNKER_VERSION = f"v1-{CHUNK_SIZE}-{CHUNK_OVERLAP}"


def split_text(text, size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    """Split one page of text into overlapping pieces of at most `size` characters."""
    text = re.sub(r"[ \t]+", " ", text).strip()
    if not text:
        return []

    pieces = []
    start = 0
    n = len(text)
    while start < n:
        end = min(start + size, n)
        if end < n:
            # Prefer to cut at a space or line break in the second half of the window.
            cut = max(text.rfind(" ", start + size // 2, end), text.rfind("\n", start + size // 2, end))
            if cut > start:
                end = cut
        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= n:
            break
        start = max(end - overlap, start + 1)
    return pieces


def chunk_pages(pages):
    """pages is a list of strings, page 1 first. Every chunk keeps its page number."""
    chunks = []
    for page_number, text in enumerate(pages, start=1):
        for piece in split_text(text):
            chunks.append({"chunk_index": len(chunks), "page_number": page_number, "text": piece})
    return chunks
