"""Numbered-source prompting and citation post-processing.

The LLM sees sources numbered [1]..[n] and cites them inline. Afterwards we
keep only the sources it actually cited, renumber them 1..m in order of first
appearance, and rewrite the markers to match. Each surviving source maps to
exactly one document page, because chunks never cross pages.
"""

from __future__ import annotations

import re

from app.rag.retrieval import Passage

# Matches [3], [1, 2], [1,2,5] and ranges such as [2-4].
_MARKER = re.compile(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]")
_RUN = re.compile(r"(?:\[\d+\]){2,}")
SNIPPET_CHARS = 320


def format_sources(passages: list[Passage]) -> str:
    blocks = []
    for i, p in enumerate(passages, start=1):
        blocks.append(
            f'<source id="{i}" document="{p.filename}" location="{p.page_label}">\n'
            f"{p.content}\n</source>"
        )
    return "\n\n".join(blocks)


def _expand(group: str) -> list[int]:
    nums: list[int] = []
    for part in re.split(r"\s*,\s*", group.strip()):
        if re.search(r"[-–]", part):
            a, b = (int(x) for x in re.split(r"\s*[-–]\s*", part))
            if a <= b and b - a < 20:
                nums.extend(range(a, b + 1))
        elif part:
            nums.append(int(part))
    return nums


def cited_numbers(answer: str) -> list[int]:
    """Source numbers in order of first appearance (duplicates removed)."""
    seen: list[int] = []
    for m in _MARKER.finditer(answer):
        for n in _expand(m.group(1)):
            if n not in seen:
                seen.append(n)
    return seen


def snippet(text: str, limit: int = SNIPPET_CHARS) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut + "…"


def resolve_citations(answer: str, passages: list[Passage]) -> tuple[str, list[dict]]:
    """Renumber markers to the cited subset and build citation dicts.

    Markers pointing at non-existent sources are removed rather than shown.
    """
    valid = [n for n in cited_numbers(answer) if 1 <= n <= len(passages)]
    mapping = {old: new for new, old in enumerate(valid, start=1)}

    def rewrite(m: re.Match) -> str:
        new = sorted({mapping[n] for n in _expand(m.group(1)) if n in mapping})
        return "".join(f"[{n}]" for n in new)

    text = _MARKER.sub(rewrite, answer)
    # Adjacent markers such as "[2][1][2]" read better as "[1][2]".
    text = _RUN.sub(
        lambda m: "".join(f"[{n}]" for n in sorted({int(x) for x in re.findall(r"\d+", m.group(0))})),
        text,
    )
    text = re.sub(r"[ \t]+([.,;:])", r"\1", text)  # tidy space left by removed markers

    citations = []
    for old, new in mapping.items():
        p = passages[old - 1]
        citations.append(
            {
                "index": new,
                "document_id": str(p.document_id),
                "filename": p.filename,
                "page_number": p.page_number,
                "page_label": p.page_label,
                "snippet": snippet(p.content),
                "score": round(float(p.score), 4),
            }
        )
    citations.sort(key=lambda c: c["index"])
    return text, citations
