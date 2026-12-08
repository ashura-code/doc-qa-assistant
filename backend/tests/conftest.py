"""Shared fixtures.

Unit tests need nothing external. Integration tests (marked ``integration``)
need a Postgres with pgvector at TEST_DATABASE_URL; they are skipped otherwise.

By default the embedding and reranking models are replaced by small
deterministic fakes so the suite runs offline in seconds. Set
``USE_REAL_MODELS=1`` to exercise the real ONNX models instead.
"""

from __future__ import annotations

import hashlib
import io
import math
import os
import re
import tempfile
from pathlib import Path

import pytest

TEST_DB = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://docqa:docqa@localhost:5432/docqa_test"
)
os.environ["DATABASE_URL"] = TEST_DB
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp(prefix="docqa-uploads-")
os.environ["ANTHROPIC_API_KEY"] = ""  # tests never call the real API
os.environ.setdefault("MIN_RERANK_SCORE", "0.05")

USE_REAL_MODELS = os.environ.get("USE_REAL_MODELS") == "1"

# ----------------------------------------------------------------- fake models

_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = {"the", "a", "an", "of", "in", "on", "was", "is", "what", "how", "did", "and", "to", "for", "it", "its", "many", "much", "which"}


def _tokens(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP]


def fake_embed(text: str, dim: int = 384) -> list[float]:
    vec = [0.0] * dim
    for tok in _tokens(text):
        h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
        vec[h % dim] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def fake_rerank(query: str, passages: list[str]) -> list[float]:
    q = set(_tokens(query))
    out = []
    for p in passages:
        overlap = len(q & set(_tokens(p))) / (len(q) or 1)
        out.append(round(overlap, 4))
    return out


@pytest.fixture(autouse=True)
def _fake_models(monkeypatch):
    if USE_REAL_MODELS:
        return
    import app.ingestion.pipeline as pipeline  # noqa: PLC0415
    import app.rag.retrieval as retrieval  # noqa: PLC0415

    monkeypatch.setattr(pipeline, "embed_documents", lambda texts: [fake_embed(t) for t in texts])
    monkeypatch.setattr(retrieval, "embed_query", fake_embed)
    monkeypatch.setattr(retrieval, "rerank", fake_rerank)


# ------------------------------------------------------------- sample files


@pytest.fixture(scope="session")
def samples_dir() -> Path:
    d = Path(tempfile.mkdtemp(prefix="docqa-samples-"))
    _make_pdf(d / "annual-report.pdf")
    _make_scanned_pdf(d / "scanned-memo.pdf")
    _make_docx(d / "handbook.docx")
    _make_xlsx(d / "sales.xlsx")
    return d


def _make_pdf(path: Path) -> None:
    import pymupdf as fitz  # noqa: PLC0415

    pages = [
        "Acme Corporation Annual Report 2024. This report covers the fiscal year ending "
        "December 31, 2024. Our mission is to build reliable widgets for industry.",
        "Financial results. Total revenue for fiscal year 2024 was $4.2 million, up 12% "
        "from 2023. Operating margin improved to 18 percent thanks to lower costs.",
        "People. At the end of 2024 Acme employed 57 full-time staff across two offices "
        "in Berlin and Toronto. Employee turnover fell to 6 percent.",
    ]
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        page.insert_textbox(fitz.Rect(72, 72, 520, 770), text, fontsize=12)
    doc.save(path)


def _make_scanned_pdf(path: Path) -> None:
    """A PDF whose only page is an image of text (no text layer) - needs OCR."""
    import pymupdf as fitz  # noqa: PLC0415
    from PIL import Image, ImageDraw, ImageFont  # noqa: PLC0415

    img = Image.new("RGB", (1700, 600), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 48)
    except OSError:
        font = ImageFont.load_default(size=48)
    draw.text((60, 120), "MEMO: The warehouse inspection is", fill="black", font=font)
    draw.text((60, 220), "scheduled for March 14 at 9 AM.", fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    doc = fitz.open()
    page = doc.new_page(width=612, height=216)
    page.insert_image(page.rect, stream=buf.getvalue())
    doc.save(path)


def _make_docx(path: Path) -> None:
    import docx  # noqa: PLC0415
    from docx.enum.text import WD_BREAK  # noqa: PLC0415

    d = docx.Document()
    d.add_heading("Employee Handbook", 0)
    d.add_paragraph("Working hours are 9:00 to 17:30, Monday to Friday.")
    d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    d.add_paragraph("Vacation policy: every employee receives 28 days of paid vacation per year.")
    table = d.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Benefit"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "Gym allowance"
    table.cell(1, 1).text = "50 EUR per month"
    d.save(path)


def _make_xlsx(path: Path) -> None:
    import openpyxl  # noqa: PLC0415

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Q1"
    ws.append(["Region", "Units", "Revenue"])
    ws.append(["North", 120, 36000])
    ws.append(["South", 80, 24000])
    ws2 = wb.create_sheet("Q2")
    ws2.append(["Region", "Units", "Revenue"])
    ws2.append(["North", 150, 45000])
    ws2.append(["Antarctica", 3, 900])
    wb.save(path)
