"""PDF loading, embedded-text extraction, and page rendering (PyMuPDF)."""

from __future__ import annotations

import re
from pathlib import Path
from types import TracebackType

import fitz
import numpy as np

from core.exceptions import PdfProcessingError
from core.utils.logging import get_logger

logger = get_logger(__name__)

_LETTER_RE = re.compile(r"[A-Za-zא-ת]")
_HEBREW_RE = re.compile(r"[א-ת]")
_ACTUALTEXT_RATIO = 1.3
_ACTUALTEXT_MARGIN = 100
# A smaller hidden run (AIG Extra Care page 14: the whole monthly-benefit clause 4.1-4.2,
# 288 letters, tagged as one space): read without ActualText only when that loses no
# word the tagged reading has - on most such pages the tagged reading is the one in
# logical order (audit 2026-12-21: 63 of 219 corpus pages qualify).
_ACTUALTEXT_SMALL_GAP = 60
_HEBREW_WORD_RE = re.compile(r"[א-ת]{2,}")


def _keeps_all_words(page, flags: int) -> bool:
    from collections import Counter

    tagged = Counter(_HEBREW_WORD_RE.findall(page.get_text(flags=flags)))
    untagged = Counter(_HEBREW_WORD_RE.findall(page.get_text(flags=flags | fitz.TEXT_IGNORE_ACTUALTEXT)))
    return sum((tagged - untagged).values()) <= 0.02 * max(sum(tagged.values()), 1)


class PdfDocument:
    """A PDF opened via PyMuPDF, with text extraction and page rendering.

    Use as a context manager to guarantee the underlying file handle closes:

        with PdfDocument(path) as doc:
            text = doc.extract_text(0)
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        try:
            self._doc = fitz.open(path)
        except Exception as exc:  # noqa: BLE001 - fitz raises assorted exception types
            raise PdfProcessingError(f"Failed to open PDF '{path}': {exc}") from exc
        self._digit_suspects: dict[str, set[str]] | None = None
        self._digit_reader = None
        self._text_flags: dict[int, int] = {}
        # page index -> [(number as the text layer read it, as printed)]
        self.digit_fixes: dict[int, list[tuple[str, str]]] = {}

    @property
    def page_count(self) -> int:
        return self._doc.page_count

    def _check_page_index(self, page_index: int) -> None:
        if not 0 <= page_index < self.page_count:
            raise PdfProcessingError(
                f"Page {page_index} out of range for '{self.path}' ({self.page_count} pages)"
            )

    def text_flags(self, page_index: int) -> int:
        """PyMuPDF text flags for one page. Some accessible ("מונגש") PDFs tag
        runs of text with an ActualText replacement that is much shorter than
        what is printed; PyMuPDF then returns the replacement and the clause is
        lost (AIG Extra Care page 15: 190 Hebrew letters of 1,617, among them
        "דהיינו גיל 75"; 171 pages in 20 documents of the corpus). Such a page
        is read without ActualText."""
        if page_index not in self._text_flags:
            page = self._doc[page_index]
            flags = fitz.TEXTFLAGS_TEXT
            try:
                tagged = len(_HEBREW_RE.findall(page.get_text(flags=flags)))
                untagged = len(_HEBREW_RE.findall(page.get_text(flags=flags | fitz.TEXT_IGNORE_ACTUALTEXT)))
            except Exception:  # noqa: BLE001 - keep PyMuPDF's default reading
                tagged = untagged = 0
            if untagged > tagged * _ACTUALTEXT_RATIO + _ACTUALTEXT_MARGIN or (
                untagged - tagged >= _ACTUALTEXT_SMALL_GAP and _keeps_all_words(page, flags)
            ):
                flags |= fitz.TEXT_IGNORE_ACTUALTEXT
                logger.info("%s page %d: ActualText hides text, read without it", self.path.name, page_index + 1)
            self._text_flags[page_index] = flags
        return self._text_flags[page_index]

    def extract_text(self, page_index: int) -> str:
        """Return the embedded text layer of one page, or '' if it has none."""
        self._check_page_index(page_index)
        return self._doc[page_index].get_text(flags=self.text_flags(page_index))

    def extract_visual_text(self, page_index: int, repair_digits: bool = False) -> str:
        """Like extract_text, but Hebrew lines that mix in numbers are rebuilt in
        printed order (see core/pdf_processing/reading_order.visual_page_text).
        With `repair_digits`, digits the text layer maps to the wrong character
        are read again from the page image (core/pdf_processing/digit_repair)."""
        from core.pdf_processing.reading_order import visual_page_text

        self._check_page_index(page_index)
        flags = self.text_flags(page_index)
        if not repair_digits:
            return visual_page_text(self._doc[page_index], flags=flags)
        if self._digit_suspects is None:
            from core.pdf_processing.digit_repair import document_suspects, tesseract_digit_reader

            self._digit_suspects = document_suspects(self._doc)
            self._digit_reader = tesseract_digit_reader() if self._digit_suspects else None
            if self._digit_suspects:
                logger.info("%s: text layer maps digits wrongly in %s", self.path.name, self._digit_suspects)
        self.digit_fixes[page_index] = []
        return visual_page_text(
            self._doc[page_index], self._digit_suspects, self._digit_reader, self.digit_fixes[page_index], flags=flags
        )

    def extract_all_text(self) -> str:
        return "\n".join(self.extract_text(i) for i in range(self.page_count))

    def extract_words(
        self, page_index: int
    ) -> list[tuple[float, float, float, float, str, int, int, int]]:
        """Return this page's words as (x0, y0, x1, y1, text, block_no, line_no, word_no).

        Coordinates are in PDF points from the page's top-left. Note that for
        some PDF generators, word order here (and in get_text()'s plain-text
        stream) does not match visual reading order for RTL text - see
        core/pdf_processing/reading_order.py.
        """
        self._check_page_index(page_index)
        return self._doc[page_index].get_text("words")

    def page_size(self, page_index: int) -> tuple[float, float]:
        """Return (width, height) of one page, in PDF points."""
        self._check_page_index(page_index)
        rect = self._doc[page_index].rect
        return (rect.width, rect.height)

    def has_text_layer(self, page_index: int, min_chars: int = 20) -> bool:
        """Heuristic: does this page carry a usable embedded text layer?

        Scanned documents produce empty or near-empty text even though
        get_text() succeeds, so a short length threshold distinguishes a
        real text layer from OCR-noise-free scans. Counting actual letters
        (not just any non-whitespace character) also catches a second,
        confirmed-live failure mode: some older PDFs embed a font with a
        broken/missing ToUnicode mapping, so get_text() succeeds and
        returns plenty of *characters* (whitespace, stray punctuation) but
        zero real letters - a plain `len(text.strip())` check would wrongly
        call that a usable text layer and never fall back to OCR, silently
        feeding garbage into every downstream consumer.
        """
        text = self.extract_text(page_index)
        return len(_LETTER_RE.findall(text)) >= min_chars

    def graphics_count(self, page_index: int) -> tuple[float, int]:
        """(share of the page covered by images, vector drawing paths) on one page."""
        self._check_page_index(page_index)
        page = self._doc[page_index]
        try:
            drawings = len(page.get_drawings())
        except Exception:  # noqa: BLE001 - a malformed content stream has no usable paths
            drawings = 0
        area = abs(page.rect)
        try:
            covered = sum(abs(fitz.Rect(info["bbox"]) & page.rect) for info in page.get_image_info())
        except Exception:  # noqa: BLE001
            covered = 0.0
        return (min(1.0, covered / area) if area else 0.0), drawings

    def render_page_to_image(self, page_index: int, dpi: int = 200) -> np.ndarray:
        """Rasterize a page to an RGB uint8 array of shape (height, width, 3)."""
        self._check_page_index(page_index)
        pixmap = self._doc[page_index].get_pixmap(dpi=dpi)
        image = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(
            pixmap.height, pixmap.width, pixmap.n
        )
        if pixmap.n == 4:
            return np.ascontiguousarray(image[:, :, :3])
        if pixmap.n == 1:
            return np.repeat(image, 3, axis=2)
        return image

    def close(self) -> None:
        self._doc.close()

    def __enter__(self) -> PdfDocument:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()
