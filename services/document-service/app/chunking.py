"""Splits a document section into retrieval chunks.

Sections are the natural unit (BR-DOC-2), so short sections stay whole. Long sections are split on
paragraph, then sentence boundaries into pieces of at most `max_chars`, with `overlap` characters
carried over so a fact that spans a boundary is still retrievable.
"""

from __future__ import annotations

import re

SENTENCE = re.compile(r"(?<=[.!?])\s+")


def split_text(text: str, max_chars: int = 1200, overlap: int = 150) -> list[str]:
    text = text.strip()
    if len(text) <= max_chars:
        return [text]
    units: list[str] = []
    for raw in re.split(r"\n\s*\n|\n(?=- )", text):
        para = raw.strip()
        if not para:
            continue
        if len(para) <= max_chars:
            units.append(para)
        else:
            units.extend(s for s in SENTENCE.split(para) if s)
    chunks: list[str] = []
    current = ""
    for unit in units:
        u = unit
        while len(u) > max_chars:  # a single very long sentence
            head, u = u[:max_chars], u[max_chars - overlap :]
            if current:
                chunks.append(current)
                current = ""
            chunks.append(head)
        candidate = f"{current}\n{u}" if current else u
        if len(candidate) <= max_chars:
            current = candidate
        else:
            chunks.append(current)
            tail = current[-overlap:] if overlap else ""
            current = f"{tail}\n{u}" if tail else u
    if current:
        chunks.append(current)
    return chunks
