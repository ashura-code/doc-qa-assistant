"""Turn uploaded files into a list of pages of text.

Every extractor returns ``list[PageText]``. A "page" is whatever unit a reader
would cite:

* PDF   - a real page (text layer, or OCR when the page is a scan)
* DOCX  - a page as Word last laid it out (``lastRenderedPageBreak`` markers),
          falling back to explicit page breaks, then to a size-based estimate
* XLSX  - one worksheet
* Image - one frame (multi-page TIFFs have several)
"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass
from pathlib import Path

from app.config import get_settings

log = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS: dict[str, str] = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".xlsx": "xlsx",
    ".xlsm": "xlsx",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".tif": "image",
    ".tiff": "image",
}

# Used only when a .docx carries no page-break information at all.
DOCX_CHARS_PER_PAGE = 3000


@dataclass
class PageText:
    page_number: int  # 1-based
    label: str  # e.g. "Page 3" or "Sheet: Revenue"
    text: str
    ocr: bool = False


class ExtractionError(Exception):
    pass


def detect_file_type(filename: str) -> str | None:
    return SUPPORTED_EXTENSIONS.get(Path(filename).suffix.lower())


def extract(path: Path, file_type: str) -> list[PageText]:
    extractor = {
        "pdf": extract_pdf,
        "docx": extract_docx,
        "xlsx": extract_xlsx,
        "image": extract_image,
    }.get(file_type)
    if extractor is None:
        raise ExtractionError(f"Unsupported file type: {file_type}")
    pages = extractor(path)
    if not any(p.text.strip() for p in pages):
        raise ExtractionError(
            "No text could be extracted from this file (is it empty, or a scan with OCR disabled?)"
        )
    return pages


# --------------------------------------------------------------------------- OCR


def ocr_image(image) -> str:  # image: PIL.Image.Image
    import pytesseract  # noqa: PLC0415 - optional system dependency

    settings = get_settings()
    return pytesseract.image_to_string(image, lang=settings.ocr_language)


# --------------------------------------------------------------------------- PDF


def extract_pdf(path: Path) -> list[PageText]:
    import pymupdf as fitz  # noqa: PLC0415
    from PIL import Image  # noqa: PLC0415

    settings = get_settings()
    pages: list[PageText] = []
    try:
        doc = fitz.open(path)
    except Exception as exc:  # corrupt / encrypted files
        raise ExtractionError(f"Could not open PDF: {exc}") from exc

    with doc:
        if doc.needs_pass:
            raise ExtractionError("PDF is password protected")
        for i, page in enumerate(doc, start=1):
            text = page.get_text("text") or ""
            used_ocr = False
            if settings.ocr_enabled and len(text.strip()) < settings.ocr_min_chars:
                # Little or no text layer: probably a scanned page. Render and OCR it.
                try:
                    pix = page.get_pixmap(dpi=settings.ocr_dpi)
                    img = Image.open(io.BytesIO(pix.tobytes("png")))
                    ocr_text = ocr_image(img)
                    if len(ocr_text.strip()) > len(text.strip()):
                        text, used_ocr = ocr_text, True
                except Exception:  # OCR is best effort
                    log.exception("OCR failed on %s page %d", path.name, i)
            label = page.get_label() or str(i)
            pages.append(PageText(page_number=i, label=f"Page {label}", text=text, ocr=used_ocr))
    return pages


# --------------------------------------------------------------------------- DOCX

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx_blocks(document) -> list[tuple[str, int]]:
    """Walk the body in order, yielding (text, page_breaks_before_text).

    Tables are flattened to "cell | cell" lines. Page boundaries come from
    ``w:lastRenderedPageBreak`` (written by Word on save) and ``w:br w:type=page``.
    """
    blocks: list[tuple[str, int]] = []

    def para_parts(p_el) -> list[tuple[str, int]]:
        # Split a paragraph at page-break markers so text lands on the right page.
        parts: list[tuple[str, int]] = []
        buf: list[str] = []
        pending = 0
        for el in p_el.iter():
            tag = el.tag
            if tag in (f"{_W}lastRenderedPageBreak",) or (
                tag == f"{_W}br" and el.get(f"{_W}type") == "page"
            ):
                if buf:
                    parts.append(("".join(buf), pending))
                    buf, pending = [], 0
                pending += 1
            elif tag == f"{_W}t" and el.text:
                buf.append(el.text)
            elif tag == f"{_W}tab":
                buf.append("\t")
        if buf or pending:
            parts.append(("".join(buf), pending))
        return parts

    for child in document.element.body.iterchildren():
        if child.tag == f"{_W}p":
            blocks.extend(para_parts(child))
        elif child.tag == f"{_W}tbl":
            breaks = sum(
                1
                for el in child.iter()
                if el.tag == f"{_W}lastRenderedPageBreak"
                or (el.tag == f"{_W}br" and el.get(f"{_W}type") == "page")
            )
            rows = []
            for tr in child.iter(f"{_W}tr"):
                cells = []
                for tc in tr.iter(f"{_W}tc"):
                    cells.append("".join(t.text or "" for t in tc.iter(f"{_W}t")).strip())
                if any(cells):
                    rows.append(" | ".join(cells))
            blocks.append(("\n".join(rows), breaks))
    return blocks


def extract_docx(path: Path) -> list[PageText]:
    import docx  # python-docx  # noqa: PLC0415

    try:
        document = docx.Document(str(path))
    except Exception as exc:
        raise ExtractionError(f"Could not open Word document: {exc}") from exc

    blocks = _docx_blocks(document)
    has_breaks = any(b for _, b in blocks)

    pages: list[list[str]] = [[]]
    if has_breaks:
        for text, breaks in blocks:
            for _ in range(breaks):
                if pages[-1]:  # ignore a break at the very top of an empty page
                    pages.append([])
            pages[-1].append(text)
        estimated = False
    else:
        size = 0
        for text, _ in blocks:
            if size >= DOCX_CHARS_PER_PAGE:
                pages.append([])
                size = 0
            pages[-1].append(text)
            size += len(text)
        estimated = len(pages) > 1

    result = []
    for i, parts in enumerate(pages, start=1):
        label = f"Page ~{i}" if estimated else f"Page {i}"
        result.append(PageText(page_number=i, label=label, text="\n".join(parts)))
    return result


# --------------------------------------------------------------------------- XLSX


def _fmt(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def extract_xlsx(path: Path) -> list[PageText]:
    import openpyxl  # noqa: PLC0415

    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:
        raise ExtractionError(f"Could not open Excel workbook: {exc}") from exc

    pages = []
    try:
        for i, ws in enumerate(wb.worksheets, start=1):
            rows = [[_fmt(v) for v in row] for row in ws.iter_rows(values_only=True)]
            rows = [r for r in rows if any(r)]
            lines = [f"Sheet: {ws.title}"]
            if rows:
                header = rows[0]
                use_header = sum(bool(h) for h in header) >= max(1, len(header) // 2)
                if use_header:
                    lines.append("Columns: " + " | ".join(h for h in header if h))
                    body = rows[1:]
                else:
                    body = rows
                for r_idx, row in enumerate(body, start=2 if use_header else 1):
                    if use_header:
                        cells = [
                            f"{header[c] or f'col{c + 1}'}: {v}"
                            for c, v in enumerate(row)
                            if v and c < len(header)
                        ] + [v for c, v in enumerate(row) if v and c >= len(header)]
                    else:
                        cells = [v for v in row if v]
                    lines.append(f"Row {r_idx}: " + "; ".join(cells))
            pages.append(PageText(page_number=i, label=f"Sheet: {ws.title}", text="\n".join(lines)))
    finally:
        wb.close()
    return pages


# --------------------------------------------------------------------------- Images


def extract_image(path: Path) -> list[PageText]:
    from PIL import Image, ImageSequence  # noqa: PLC0415

    if not get_settings().ocr_enabled:
        raise ExtractionError("Image uploads need OCR, which is disabled (OCR_ENABLED=false)")
    try:
        img = Image.open(path)
    except Exception as exc:
        raise ExtractionError(f"Could not open image: {exc}") from exc
    pages = []
    with img:
        for i, frame in enumerate(ImageSequence.Iterator(img), start=1):
            text = ocr_image(frame.convert("RGB"))
            pages.append(PageText(page_number=i, label=f"Page {i}", text=text, ocr=True))
    return pages
