"""Full-document text extraction with an OCR fallback, for any company's PDF.

Unlike `companies/migdal/extractor.py` (which only reads page 1's footer to
find an appendix number), this pulls the *entire* document's text - needed
as input to the structured-field LLM extraction, which has to see the whole
policy appendix, not just its first page.
"""

from __future__ import annotations

import re
from pathlib import Path

from core.models.enums import ExtractionMethod
from core.ocr.engine import TesseractEngine
from core.pdf_processing.digit_repair import apply_fixes
from core.pdf_processing.document import PdfDocument
from core.pdf_processing.rtl_repair import repair_page_text
from core.utils.logging import get_logger

logger = get_logger(__name__)

_WHITESPACE_RUN = re.compile(r"[ \t]+")
_HEBREW = re.compile(r"[א-ת]")
# A page whose text is mostly drawn as vector shapes or pictures keeps only a
# few real glyphs (headings), enough to pass has_text_layer: AIG Extra Care's
# page 15 has 319 characters while its printed clause "עם הגיעו לגיל המרבי
# ... דהיינו גיל 75" was never in the text (pilot 2026-12-21). A corpus scan
# found 1,576 low-text pages with graphics; about 1 in 10 hid a full page.
_LOW_TEXT_HEBREW = 400
_MANY_DRAWINGS = 300
_IMAGE_SHARE = 0.25  # a logo or signature is not a page of text
_HIDDEN_TEXT_MARGIN = 200


def _hebrew_count(text: str) -> int:
    return len(_HEBREW.findall(text))


def _may_hide_text(doc: PdfDocument, page_index: int, page_text: str) -> bool:
    if _hebrew_count(page_text) >= _LOW_TEXT_HEBREW:
        return False
    image_share, drawings = doc.graphics_count(page_index)
    return image_share > _IMAGE_SHARE or drawings > _MANY_DRAWINGS
_BLANK_LINE_RUN = re.compile(r"\n{3,}")


def clean_text(raw_text: str) -> str:
    """Normalize whitespace without touching real content.

    OCR and PDF text extraction both tend to leave runs of spaces/tabs and
    long stretches of blank lines; collapsing those keeps the text compact
    for the LLM prompt without altering any actual words.
    """
    collapsed = _WHITESPACE_RUN.sub(" ", raw_text)
    collapsed = _BLANK_LINE_RUN.sub("\n\n", collapsed)
    return "\n".join(line.strip() for line in collapsed.splitlines()).strip()


def get_document_text(
    pdf_path: Path, ocr_engine: TesseractEngine
) -> tuple[str, ExtractionMethod]:
    """Return a document's full text, using OCR only for pages that need it.

    Each page is handled independently: pages with a usable embedded text
    layer are read directly (fast, exact); pages without one (scans) are
    rendered to an image and OCR'd. The reported method reflects whichever
    path did the heavier lifting - OCR if any page needed it, else TEXT.
    A text-layer page whose Hebrew comes out spelled backwards is re-read
    with pdftotext (core/pdf_processing/rtl_repair.py). Hebrew lines that mix
    in numbers are rebuilt in printed order: PyMuPDF's stream turned Clal
    2909's "מגיל ביטוחי 70 ועד לגיל 75 ... 50%" into "... של75 ועד לגיל70",
    read as "from age 50" (client review round 6). Digits a broken font
    table maps to the wrong character (Migdal 2150: "90" read as "40") are
    read again from the page image (core/pdf_processing/digit_repair.py).
    """
    pages: list[str] = []
    used_ocr = False

    with PdfDocument(pdf_path) as doc:
        for page_index in range(doc.page_count):
            if doc.has_text_layer(page_index):
                visual = doc.extract_visual_text(page_index, repair_digits=True)
                page_text = repair_page_text(pdf_path, page_index, visual)
                if page_text is not visual and doc.digit_fixes.get(page_index):
                    page_text = apply_fixes(page_text, doc.digit_fixes[page_index])
                if _may_hide_text(doc, page_index, page_text):
                    ocr_text = ocr_engine.run(doc.render_page_to_image(page_index)).text
                    if _hebrew_count(ocr_text) > 3 * _hebrew_count(page_text) + _HIDDEN_TEXT_MARGIN:
                        logger.info("%s page %d: text drawn as graphics, read by OCR", pdf_path.name, page_index + 1)
                        page_text = ocr_text
                        used_ocr = True
                pages.append(page_text)
                continue

            used_ocr = True
            image = doc.render_page_to_image(page_index)
            result = ocr_engine.run(image)
            pages.append(result.text)

    method = ExtractionMethod.OCR if used_ocr else ExtractionMethod.TEXT
    return clean_text("\n".join(pages)), method
