"""Background ingestion: extract -> chunk -> embed -> store."""

from __future__ import annotations

import logging
import uuid
from pathlib import Path

from sqlalchemy import delete

from app.config import get_settings
from app.db import SessionLocal
from app.ingestion.chunking import chunk_pages
from app.ingestion.extractors import ExtractionError, extract
from app.models import Chunk, Document
from app.rag.embeddings import embed_documents

log = logging.getLogger(__name__)

EMBED_BATCH = 64


def process_document(document_id: uuid.UUID) -> None:
    """Index one uploaded document. Never raises: failures are stored on the row."""
    settings = get_settings()
    db = SessionLocal()
    try:
        doc = db.get(Document, document_id)
        if doc is None:
            return
        try:
            pages = extract(Path(doc.storage_path), doc.file_type)
            chunks = chunk_pages(pages, settings.chunk_size, settings.chunk_overlap)
            if not chunks:
                raise ExtractionError("The document contains no indexable text")

            db.execute(delete(Chunk).where(Chunk.document_id == doc.id))  # re-index safe
            for start in range(0, len(chunks), EMBED_BATCH):
                batch = chunks[start : start + EMBED_BATCH]
                vectors = embed_documents([c.content for c in batch])
                db.add_all(
                    Chunk(
                        document_id=doc.id,
                        page_number=c.page_number,
                        page_label=c.page_label,
                        chunk_index=c.chunk_index,
                        content=c.content,
                        embedding=v,
                    )
                    for c, v in zip(batch, vectors, strict=True)
                )
            doc.num_pages = len(pages)
            doc.num_chunks = len(chunks)
            doc.ocr_pages = sum(p.ocr for p in pages)
            doc.status = "ready"
            doc.error = None
            db.commit()
            log.info("Indexed %s: %d pages, %d chunks", doc.filename, len(pages), len(chunks))
        except Exception as exc:  # noqa: BLE001 - report every failure to the user
            db.rollback()
            log.exception("Failed to index document %s", document_id)
            doc = db.get(Document, document_id)
            if doc is not None:
                doc.status = "failed"
                doc.error = str(exc) if isinstance(exc, ExtractionError) else f"Processing error: {exc}"
                db.commit()
    finally:
        db.close()
