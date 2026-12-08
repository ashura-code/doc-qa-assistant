import shutil

import pytest

from app.ingestion.extractors import detect_file_type, extract


def test_detect_file_type():
    assert detect_file_type("A.PDF") == "pdf"
    assert detect_file_type("x.xlsm") == "xlsx"
    assert detect_file_type("notes.txt") is None


def test_pdf_pages(samples_dir):
    pages = extract(samples_dir / "annual-report.pdf", "pdf")
    assert [p.page_number for p in pages] == [1, 2, 3]
    assert "4.2 million" in pages[1].text
    assert pages[1].label == "Page 2"
    assert not any(p.ocr for p in pages)


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract not installed")
def test_scanned_pdf_uses_ocr(samples_dir):
    pages = extract(samples_dir / "scanned-memo.pdf", "pdf")
    assert pages[0].ocr is True
    assert "warehouse" in pages[0].text.lower()


def test_docx_page_breaks_and_tables(samples_dir):
    pages = extract(samples_dir / "handbook.docx", "docx")
    assert len(pages) == 2
    assert "Working hours" in pages[0].text
    assert "28 days" in pages[1].text
    assert "Gym allowance | 50 EUR per month" in pages[1].text


def test_xlsx_one_page_per_sheet(samples_dir):
    pages = extract(samples_dir / "sales.xlsx", "xlsx")
    assert [p.label for p in pages] == ["Sheet: Q1", "Sheet: Q2"]
    assert "Region: Antarctica; Units: 3; Revenue: 900" in pages[1].text
