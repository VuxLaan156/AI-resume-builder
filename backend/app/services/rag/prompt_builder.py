from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .pipeline import SearchChunk


def format_context(retrieved_chunks: Sequence[SearchChunk]) -> str:
    """Format ranked chunks with numbered citations and source metadata."""
    formatted_chunks = []
    for number, chunk in enumerate(retrieved_chunks, start=1):
        lines = [
            f"[Source {number}]",
            f"Document ID: {chunk.document_id}",
            f"Chunk ID: {chunk.chunk_id}",
        ]
        if chunk.page_number is not None:
            lines.append(f"Page: {chunk.page_number}")
        lines.extend(("Content:", chunk.text))
        formatted_chunks.append("\n".join(lines))
    return "\n\n".join(formatted_chunks)
