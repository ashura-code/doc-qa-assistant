"""Hybrid retrieval: vector search + keyword search, fused with RRF, then reranked."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import Text, cast, func, literal_column, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Chunk, Document
from app.rag.embeddings import embed_query, rerank


@dataclass
class Passage:
    chunk_id: int
    document_id: uuid.UUID
    filename: str
    page_number: int
    page_label: str
    content: str
    score: float = 0.0  # reranker score (0..1) once reranked, RRF score before
    vector_rank: int | None = None
    keyword_rank: int | None = None


def _ready_filter(stmt, document_ids: list[uuid.UUID] | None):
    stmt = stmt.join(Document, Document.id == Chunk.document_id).where(Document.status == "ready")
    if document_ids:
        stmt = stmt.where(Chunk.document_id.in_(document_ids))
    return stmt


def vector_search(
    db: Session, query_vec: list[float], k: int, document_ids: list[uuid.UUID] | None
) -> list[int]:
    stmt = select(Chunk.id).order_by(Chunk.embedding.cosine_distance(query_vec)).limit(k)
    return list(db.scalars(_ready_filter(stmt, document_ids)))


def keyword_search(
    db: Session, query: str, k: int, document_ids: list[uuid.UUID] | None
) -> list[int]:
    """Full-text search. Terms are OR-ed so a long question still matches chunks
    containing only some of its words; ts_rank_cd rewards chunks with more of
    them, close together."""
    english = literal_column("'english'::regconfig")
    # plainto_tsquery normalises/stems the words and drops stop words, giving
    # e.g. 'revenu' & '2024'; swapping & for | turns it into an OR query.
    tsquery = func.to_tsquery(
        english, func.replace(cast(func.plainto_tsquery(english, query), Text), "&", "|")
    )
    stmt = (
        select(Chunk.id)
        .where(Chunk.tsv.op("@@")(tsquery))
        .order_by(func.ts_rank_cd(Chunk.tsv, tsquery).desc())
        .limit(k)
    )
    return list(db.scalars(_ready_filter(stmt, document_ids)))


def reciprocal_rank_fusion(rankings: list[list[int]], k: int = 60) -> list[tuple[int, float]]:
    """Merge ranked id lists: score(id) = sum over lists of 1 / (k + rank)."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda kv: kv[1], reverse=True)


def hybrid_search(
    db: Session, query: str, document_ids: list[uuid.UUID] | None = None
) -> list[Passage]:
    """Return fused candidates (not yet reranked), best first."""
    s = get_settings()
    vec_ids = vector_search(db, embed_query(query), s.vector_top_k, document_ids)
    kw_ids = keyword_search(db, query, s.keyword_top_k, document_ids)
    fused = reciprocal_rank_fusion([vec_ids, kw_ids], k=s.rrf_k)[: s.rerank_candidates]
    if not fused:
        return []

    ids = [cid for cid, _ in fused]
    rows = db.execute(
        select(Chunk, Document.filename)
        .join(Document, Document.id == Chunk.document_id)
        .where(Chunk.id.in_(ids))
    ).all()
    by_id = {chunk.id: (chunk, filename) for chunk, filename in rows}
    vec_rank = {cid: r for r, cid in enumerate(vec_ids, start=1)}
    kw_rank = {cid: r for r, cid in enumerate(kw_ids, start=1)}

    passages = []
    for cid, score in fused:
        if cid not in by_id:
            continue
        chunk, filename = by_id[cid]
        passages.append(
            Passage(
                chunk_id=cid,
                document_id=chunk.document_id,
                filename=filename,
                page_number=chunk.page_number,
                page_label=chunk.page_label,
                content=chunk.content,
                score=score,
                vector_rank=vec_rank.get(cid),
                keyword_rank=kw_rank.get(cid),
            )
        )
    return passages


def rerank_passages(query: str, passages: list[Passage]) -> list[Passage]:
    """Score candidates with the cross-encoder; keep the best, drop irrelevant ones."""
    s = get_settings()
    if not passages:
        return []
    scores = rerank(query, [p.content for p in passages])
    for p, sc in zip(passages, scores, strict=True):
        p.score = sc
    ranked = sorted(passages, key=lambda p: p.score, reverse=True)
    kept = [p for p in ranked if p.score >= s.min_rerank_score][: s.final_top_k]
    return kept
