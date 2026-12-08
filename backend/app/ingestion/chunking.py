"""Split page text into overlapping chunks that never cross a page boundary.

Keeping every chunk inside one page is what makes page-level citations exact:
a retrieved chunk always maps to a single page.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.ingestion.extractors import PageText

_SEPARATORS = ["\n\n", "\n", ". ", "; ", ", ", " "]
_WS = re.compile(r"[ \t\f\v]+")
_BLANKS = re.compile(r"\n{3,}")


@dataclass
class TextChunk:
    page_number: int
    page_label: str
    chunk_index: int  # position within the document
    content: str


def normalize(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("­", "")
    # Re-join words hyphenated across line breaks: "infor-\nmation" -> "information".
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = "\n".join(_WS.sub(" ", line).strip() for line in text.split("\n"))
    return _BLANKS.sub("\n\n", text).strip()


def _split(text: str, size: int, separators: list[str]) -> list[str]:
    """Recursively split ``text`` into pieces no longer than ``size``."""
    if len(text) <= size:
        return [text]
    for i, sep in enumerate(separators):
        if sep in text:
            pieces = text.split(sep)
            out: list[str] = []
            for j, piece in enumerate(pieces):
                if j < len(pieces) - 1:
                    piece += sep  # keep the separator so sentences stay readable
                if len(piece) > size:
                    out.extend(_split(piece, size, separators[i + 1 :]))
                elif piece:
                    out.append(piece)
            return out
    # No separator left: hard cut.
    return [text[k : k + size] for k in range(0, len(text), size)]


def split_text(text: str, chunk_size: int, overlap: int) -> list[str]:
    """Greedy packing of small pieces into chunks of ~chunk_size with overlap."""
    if overlap >= chunk_size:
        raise ValueError("overlap must be smaller than chunk_size")
    pieces = _split(text, chunk_size, _SEPARATORS)
    chunks: list[str] = []
    current: list[str] = []
    length = 0
    for piece in pieces:
        if current and length + len(piece) > chunk_size:
            chunks.append("".join(current).strip())
            # Carry trailing pieces forward as overlap.
            carry: list[str] = []
            carry_len = 0
            for prev in reversed(current):
                if carry_len + len(prev) > overlap:
                    break
                carry.insert(0, prev)
                carry_len += len(prev)
            current, length = carry, carry_len
        current.append(piece)
        length += len(piece)
    if current:
        tail = "".join(current).strip()
        if tail and (not chunks or tail not in chunks[-1]):
            chunks.append(tail)
    return [c for c in chunks if c]


def chunk_pages(pages: list[PageText], chunk_size: int, overlap: int) -> list[TextChunk]:
    chunks: list[TextChunk] = []
    for page in pages:
        text = normalize(page.text)
        if not text:
            continue
        for piece in split_text(text, chunk_size, overlap):
            chunks.append(
                TextChunk(
                    page_number=page.page_number,
                    page_label=page.label,
                    chunk_index=len(chunks),
                    content=piece,
                )
            )
    return chunks
