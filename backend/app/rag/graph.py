"""The question-answering workflow, as a LangGraph state graph.

    START
      │
      ▼
  condense ── rewrites a follow-up into a standalone question (skipped on turn 1)
      │
      ▼
  retrieve ── vector search + keyword search, fused with Reciprocal Rank Fusion
      │
      ▼
   rerank ─── cross-encoder scores; keeps the top passages above a threshold
      │
      ├── no relevant passages ──► no_answer ──► END
      ▼
  generate ── Claude answers from numbered sources (or extractive fallback)
      │
      ▼
    cite ──── keeps cited sources, renumbers markers, maps each to document + page
      │
      ▼
     END
"""

from __future__ import annotations

import re
import uuid
from functools import lru_cache
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.config import get_settings
from app.db import SessionLocal
from app.rag import llm
from app.rag.citations import format_sources, resolve_citations
from app.rag.retrieval import Passage, hybrid_search, rerank_passages

NO_ANSWER = (
    "I couldn't find anything in the uploaded documents that answers this question. "
    "Try rephrasing it, or check that the right documents are uploaded and selected."
)


class QAState(TypedDict, total=False):
    question: str
    history: list[dict]  # [{"role": "user"|"assistant", "content": str}, ...]
    document_ids: list[uuid.UUID] | None
    standalone_question: str
    candidates: list[Passage]
    passages: list[Passage]
    raw_answer: str
    answer: str
    citations: list[dict]


# ------------------------------------------------------------------------ nodes

_FOLLOW_UP_HINT = re.compile(
    r"\b(it|its|they|them|their|this|that|these|those|he|she|his|her|there|then|"
    r"same|above|previous|former|latter|also|more|else|other)\b",
    re.IGNORECASE,
)


def condense(state: QAState) -> QAState:
    history = state.get("history") or []
    question = state["question"].strip()
    if not history:
        return {"standalone_question": question}
    if get_settings().llm_enabled:
        return {"standalone_question": llm.condense_question(question, history)}
    # Extractive mode heuristic: short or referential follow-ups borrow the
    # previous user question's terms so retrieval keeps its context.
    last_user = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
    if last_user and (len(question.split()) <= 6 or _FOLLOW_UP_HINT.search(question)):
        return {"standalone_question": f"{question} (context: {last_user})"}
    return {"standalone_question": question}


def retrieve(state: QAState) -> QAState:
    with SessionLocal() as db:
        candidates = hybrid_search(db, state["standalone_question"], state.get("document_ids"))
    return {"candidates": candidates}


def rerank_node(state: QAState) -> QAState:
    return {"passages": rerank_passages(state["standalone_question"], state["candidates"])}


def route_after_rerank(state: QAState) -> str:
    return "generate" if state.get("passages") else "no_answer"


def no_answer(state: QAState) -> QAState:
    return {"answer": NO_ANSWER, "citations": []}


def _extractive_answer(passages: list[Passage]) -> str:
    lines = [
        "Claude is not configured (no ANTHROPIC_API_KEY), so here are the most relevant "
        "passages from your documents:",
        "",
    ]
    for i, p in enumerate(passages[:3], start=1):
        excerpt = " ".join(p.content.split())
        if len(excerpt) > 400:
            excerpt = excerpt[:400].rsplit(" ", 1)[0] + "…"
        lines.append(f"- “{excerpt}” [{i}]")
    return "\n".join(lines)


def generate(state: QAState) -> QAState:
    passages = state["passages"]
    if not get_settings().llm_enabled:
        return {"raw_answer": _extractive_answer(passages)}
    history = state.get("history") or []
    answer = llm.generate_answer(
        state["standalone_question"], format_sources(passages), history
    )
    return {"raw_answer": answer}


def cite(state: QAState) -> QAState:
    answer, citations = resolve_citations(state["raw_answer"], state["passages"])
    return {"answer": answer, "citations": citations}


# ------------------------------------------------------------------------ graph


@lru_cache
def build_graph():
    g = StateGraph(QAState)
    g.add_node("condense", condense)
    g.add_node("retrieve", retrieve)
    g.add_node("rerank", rerank_node)
    g.add_node("generate", generate)
    g.add_node("cite", cite)
    g.add_node("no_answer", no_answer)

    g.add_edge(START, "condense")
    g.add_edge("condense", "retrieve")
    g.add_edge("retrieve", "rerank")
    g.add_conditional_edges("rerank", route_after_rerank, ["generate", "no_answer"])
    g.add_edge("generate", "cite")
    g.add_edge("cite", END)
    g.add_edge("no_answer", END)
    return g.compile()


def answer_question(
    question: str,
    history: list[dict] | None = None,
    document_ids: list[uuid.UUID] | None = None,
) -> QAState:
    return build_graph().invoke(
        {"question": question, "history": history or [], "document_ids": document_ids}
    )
