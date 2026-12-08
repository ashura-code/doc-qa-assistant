"""End-to-end: upload real files, index them into Postgres, ask questions."""

from __future__ import annotations

import shutil

import pytest
from sqlalchemy import create_engine, text

from tests.conftest import TEST_DB


def _db_available() -> bool:
    try:
        with create_engine(TEST_DB).connect() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            conn.commit()
        return True
    except Exception:
        return False


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not _db_available(), reason="Postgres+pgvector test database not available"),
]


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient  # noqa: PLC0415

    from app.db import engine  # noqa: PLC0415
    from app.main import app  # noqa: PLC0415
    from app.models import Base  # noqa: PLC0415

    Base.metadata.drop_all(engine)
    with TestClient(app) as c:  # runs startup -> init_db()
        yield c


@pytest.fixture(scope="module")
def uploaded(client, samples_dir):
    ids = {}
    for name in ["annual-report.pdf", "handbook.docx", "sales.xlsx", "scanned-memo.pdf"]:
        with open(samples_dir / name, "rb") as fh:
            r = client.post("/api/documents", files={"file": (name, fh)})
        assert r.status_code == 201, r.text
        ids[name] = r.json()["id"]
    return ids


def test_health_reports_extractive_mode(client):
    assert client.get("/api/health").json() == {"status": "ok", "llm": "extractive"}


def test_rejects_unsupported_type(client):
    r = client.post("/api/documents", files={"file": ("notes.txt", b"hello")})
    assert r.status_code == 415


def test_documents_are_indexed(client, uploaded):
    docs = {d["filename"]: d for d in client.get("/api/documents").json()}
    for name in uploaded:
        assert docs[name]["status"] == "ready", docs[name]["error"]
        assert docs[name]["num_chunks"] >= 1
    assert docs["annual-report.pdf"]["num_pages"] == 3
    assert docs["sales.xlsx"]["num_pages"] == 2
    if shutil.which("tesseract"):
        assert docs["scanned-memo.pdf"]["ocr_pages"] == 1


def _ask(client, question, conversation_id=None, document_ids=None):
    r = client.post(
        "/api/chat",
        json={"question": question, "conversation_id": conversation_id, "document_ids": document_ids},
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_answer_cites_the_right_page(client, uploaded):
    res = _ask(client, "What was the total revenue in fiscal year 2024?")
    top = res["citations"][0]
    assert top["filename"] == "annual-report.pdf"
    assert top["page_number"] == 2
    assert "[1]" in res["answer"]


def test_follow_up_question_keeps_context(client, uploaded):
    first = _ask(client, "How many staff did Acme employ?")
    assert first["citations"][0]["page_number"] == 3
    follow = _ask(client, "Which offices were they in?", conversation_id=first["conversation_id"])
    assert follow["conversation_id"] == first["conversation_id"]
    assert follow["standalone_question"] != "Which offices were they in?"
    assert follow["citations"][0]["page_number"] == 3

    conv = client.get(f"/api/conversations/{first['conversation_id']}").json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant", "user", "assistant"]


def test_excel_citation_points_at_sheet(client, uploaded):
    res = _ask(client, "How many units were sold in Antarctica?")
    assert res["citations"][0]["page_label"] == "Sheet: Q2"


def test_scope_to_selected_documents(client, uploaded):
    res = _ask(client, "vacation days per year", document_ids=[uploaded["handbook.docx"]])
    assert {c["filename"] for c in res["citations"]} == {"handbook.docx"}
    assert res["citations"][0]["page_number"] == 2


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract not installed")
def test_ocr_text_is_searchable(client, uploaded):
    res = _ask(client, "When is the warehouse inspection scheduled?")
    assert res["citations"][0]["filename"] == "scanned-memo.pdf"


def test_unrelated_question_gets_no_answer(client, uploaded):
    res = _ask(client, "zebra migration patterns serengeti")
    assert res["citations"] == []
    assert "couldn't find" in res["answer"]


def test_llm_answer_is_renumbered(client, uploaded, monkeypatch):
    """With Claude enabled, uncited sources are dropped and markers renumbered."""
    from app.config import get_settings  # noqa: PLC0415
    from app.rag import llm  # noqa: PLC0415

    monkeypatch.setattr(get_settings(), "anthropic_api_key", "test-key")
    monkeypatch.setattr(llm, "generate_answer", lambda q, sources, h: "Revenue was $4.2 million [2][1].")
    res = _ask(client, "What was the total revenue in fiscal year 2024?")
    assert res["answer"] == "Revenue was $4.2 million [1][2]."
    assert [c["index"] for c in res["citations"]] == [1, 2]


def test_delete_document(client, uploaded):
    doc_id = uploaded["sales.xlsx"]
    assert client.delete(f"/api/documents/{doc_id}").status_code == 204
    assert client.get(f"/api/documents/{doc_id}").status_code == 404
