"""A PDF's text page by page, read the way the pipeline reads it, cached by the file's md5.

core/extraction/text_extraction.get_document_text joins the pages; the review page needs them apart (a mention or a citation is
a page). Same reading: visual order, a page whose Hebrew comes out spelled backwards re-read (rtl_repair), a scanned page and a
page drawn as graphics read by OCR. A scanned appendix (Phoenix 1541 / 1609 / 191, AIG's transplant disclosure) has no text layer
at all: PyMuPDF's get_text() gives nothing there, so the full-text mentions and the QA gate (scripts/qa_all_48.py) never saw it.
No digit repair: words are what is matched (the answers keep their own repaired figures).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

_CACHE_DIR = Path(__file__).resolve().parents[2] / "data" / "processed" / "qa_page_text"


def page_texts(path: Path) -> list[str]:
    md5 = hashlib.md5(Path(path).read_bytes()).hexdigest()
    cache = _CACHE_DIR / f"{md5}.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    from core.config.settings import get_settings  # noqa: PLC0415
    from core.extraction.text_extraction import _HIDDEN_TEXT_MARGIN, _hebrew_count, _may_hide_text  # noqa: PLC0415
    from core.ocr.engine import TesseractEngine  # noqa: PLC0415
    from core.pdf_processing.document import PdfDocument  # noqa: PLC0415
    from core.pdf_processing.rtl_repair import repair_page_text  # noqa: PLC0415

    engine = TesseractEngine(get_settings().tessdata_dir)
    pages: list[str] = []
    with PdfDocument(Path(path)) as doc:
        for k in range(doc.page_count):
            if doc.has_text_layer(k):
                text = repair_page_text(Path(path), k, doc.extract_visual_text(k))
                if _may_hide_text(doc, k, text):
                    ocr = engine.run(doc.render_page_to_image(k)).text
                    if _hebrew_count(ocr) > 3 * _hebrew_count(text) + _HIDDEN_TEXT_MARGIN:
                        text = ocr
            else:
                text = engine.run(doc.render_page_to_image(k)).text
            pages.append(text)
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
    return pages
