"""Detect and repair Hebrew text that PyMuPDF reads with its letters reversed.

Some PDF generators store parts of a Hebrew line in visual order. PyMuPDF
then returns those runs with every word spelled backwards ("םיאנתהמ םיינש"
for "שניים מהתנאים"), and even the character positions it reports are
mirrored, so sorting by geometry does not help. Found on Harel 512: its
"two of four conditions" clause and its insured-event definition came out
reversed, the answering model could not read them, and it guessed "all four
conditions" (client review round 5, 2026-12-10). A corpus scan found 139 of
6,728 PDFs with such pages, across all companies.

Detection is a spelling rule: a Hebrew word never starts with a final letter
(ך ם ן ף ץ) and correctly read words often end with one, so a page where many
words start with a final letter was read backwards. Poppler's pdftotext
applies the bidi algorithm and reads those pages correctly (138 of the 139),
so a reversed page is re-read with it when it is installed.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

from core.utils.logging import get_logger

logger = get_logger(__name__)

_HEBREW_WORD = re.compile(r"[\u05d0-\u05ea]{2,}")
_FINAL_LETTERS = "ךםןףץ"
# Bidi control marks pdftotext wraps RTL runs in; they carry no content.
_BIDI_MARKS = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069]")
_FALLBACK_PATHS = (
    "C:/Program Files/Git/mingw64/bin/pdftotext.exe",
    "/usr/bin/pdftotext",
    "/usr/local/bin/pdftotext",
)


def reversed_word_counts(text: str) -> tuple[int, int]:
    """(words that start with a final letter, words that end with one)."""
    reversed_count = correct_count = 0
    for word in _HEBREW_WORD.findall(text):
        if word[0] in _FINAL_LETTERS:
            reversed_count += 1
        elif word[-1] in _FINAL_LETTERS:
            correct_count += 1
    return reversed_count, correct_count


def looks_reversed(text: str) -> bool:
    """True when a meaningful share of the Hebrew words is spelled backwards.

    A few stray hits (an OCR slip, a final letter after a hyphen) are normal,
    so this needs at least 3 such words and 15% of the words that carry a
    final letter at either end.
    """
    reversed_count, correct_count = reversed_word_counts(text)
    return reversed_count >= 3 and reversed_count > 0.15 * (reversed_count + correct_count)


@lru_cache(maxsize=1)
def _pdftotext_binary() -> str | None:
    found = shutil.which("pdftotext") or next((p for p in _FALLBACK_PATHS if Path(p).exists()), None)
    if found is None:
        logger.warning("pdftotext (poppler) not found: pages with reversed Hebrew text stay as PyMuPDF read them")
    return found


def pdftotext_page(pdf_path: Path, page_index: int) -> str | None:
    """One page's text as read by poppler's pdftotext, or None when unavailable."""
    binary = _pdftotext_binary()
    if binary is None:
        return None
    page_no = str(page_index + 1)
    try:
        result = subprocess.run(
            [binary, "-enc", "UTF-8", "-f", page_no, "-l", page_no, str(pdf_path), "-"],
            capture_output=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("pdftotext failed on %s page %s: %s", pdf_path, page_no, exc)
        return None
    if result.returncode != 0:
        return None
    return _BIDI_MARKS.sub("", result.stdout.decode("utf-8", errors="replace"))


def repair_page_text(pdf_path: Path, page_index: int, pymupdf_text: str) -> str:
    """Return the page text, re-read by pdftotext when PyMuPDF's has backwards runs.

    Any page with 3+ backwards words is re-read: on Harel 512 a few reversed
    lines on an otherwise clean page (8% of its words) still hid a whole
    clause. pdftotext's text is used only if it is itself not reversed and has
    fewer backwards words than PyMuPDF's; otherwise PyMuPDF's text is kept.
    """
    if reversed_word_counts(pymupdf_text)[0] < 3:
        return pymupdf_text
    alternative = pdftotext_page(pdf_path, page_index)
    if not alternative or not alternative.strip():
        return pymupdf_text
    if looks_reversed(alternative) or reversed_word_counts(alternative)[0] >= reversed_word_counts(pymupdf_text)[0]:
        return pymupdf_text
    return alternative
