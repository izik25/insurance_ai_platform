"""Repair digits that a PDF's text layer maps to the wrong character.

Some PDFs embed a font whose ToUnicode table sends several digit glyphs to
one character: Migdal 2150's "90 ימים" reads "40", "400 ₪" reads "100" and
"15.12.2018" reads "15.12.2014" (9->4, 2/4/8->1; the page image is right).
PyMuPDF and pdftotext both trust that table, so the model read the wrong
numbers (agent audit 2026-12-20, pattern 1). A full-corpus scan found 153
such PDFs (Menorah 49, Clal 44, Migdal 38, Harel 16, others 6).

Detection needs no OCR: a digit that several *extra* glyphs map to is
suspect. A healthy font maps each digit to one glyph per embedded copy of
the font, so every digit has about the same number of glyphs; in Migdal
2150 "4" had 4 glyphs and bold "1" had 7, the other digits 1-2.

Repair: every number in a broken font is read again from the page
image (Tesseract, English digits and separators only). A read with a
different number of glyphs leaves the number as it is. A change to a digit that is not suspect needs a second
read at another resolution that agrees.
"""

from __future__ import annotations

import os
import re
import statistics
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path

import fitz
import numpy as np

from core.utils.logging import get_logger

logger = get_logger(__name__)

# (page, rect, number of glyphs, dpi) -> digits and separators as printed, left to right
DigitReader = Callable[[fitz.Page, fitz.Rect, int, int], str | None]
Suspects = dict[str, set[str]]

_MIN_DIGITS_SEEN = 6  # digits a font must show before its counts mean anything
_OCR_DPI = 300  # 400 read Arial's 5 as 9; 200-300 read every test number right
_SECOND_DPI = 200


def suspect_digits(glyphs_by_font: dict[str, dict[str, set[int]]]) -> Suspects:
    """{font: {digit: glyph ids}} -> {font: digits with extra glyphs}."""
    suspects: Suspects = {}
    for font, by_digit in glyphs_by_font.items():
        counts = {digit: len(glyphs) for digit, glyphs in by_digit.items() if glyphs}
        if len(counts) < _MIN_DIGITS_SEEN:
            continue
        typical = statistics.median(counts.values())
        bad = {digit for digit, count in counts.items() if count > typical + 1}
        if bad:
            suspects[font] = bad
    return suspects


def document_suspects(doc: fitz.Document) -> Suspects:
    glyphs: dict[str, dict[str, set[int]]] = defaultdict(lambda: defaultdict(set))
    for page in doc:
        try:
            trace = page.get_texttrace()
        except Exception:  # noqa: BLE001 - a page PyMuPDF cannot trace has nothing to vote
            continue
        for span in trace:
            for unicode, glyph, *_rest in span["chars"]:
                if 48 <= unicode <= 57:
                    glyphs[span["font"]][chr(unicode)].add(glyph)
    return suspect_digits(glyphs)


def _tokens(chars: list[dict]) -> list[list[dict]]:
    """Runs of digits, with a '.' or ',' allowed between two digits."""
    out: list[list[dict]] = []
    i = 0
    while i < len(chars):
        if not chars[i]["c"].isdigit():
            i += 1
            continue
        j = i
        while j < len(chars) and (
            chars[j]["c"].isdigit()
            or (chars[j]["c"] in ".," and j + 1 < len(chars) and chars[j + 1]["c"].isdigit())
        ):
            j += 1
        out.append(chars[i:j])
        i = j
    return out


def _read_ok(seen: str | None, n_glyphs: int) -> str | None:
    # A number starts and ends with a digit; a '.' at the edge is the
    # sentence's own full stop caught in the crop ("2020." at 200 dpi).
    seen = (seen or "").strip(".,")
    return seen if seen and len(seen) == n_glyphs else None


def repair_lines(
    page: fitz.Page, lines: list[dict], suspects: Suspects, read: DigitReader, fixes: list[tuple[str, str]] | None = None
) -> int:
    """Fix digits in rawdict `lines` in place; returns how many glyphs changed.
    Each changed number is added to `fixes` as (as read, as printed), left to right."""
    changed = 0
    for line in lines:
        for span in line["spans"]:
            bad = suspects.get(span["font"])
            if not bad:
                continue
            for token in _tokens(span["chars"]):
                # The broken table can swap a digit with the '.' too (Clal 2145:
                # "05.2015" read "05100.5"), so separators are read again as well,
                # and every glyph gets what the image shows at its position.
                ordered = sorted(token, key=lambda c: c["bbox"][0])
                rect = fitz.Rect()
                for c in token:
                    rect.include_rect(fitz.Rect(c["bbox"]))
                seen = _read_ok(read(page, rect, len(ordered), _OCR_DPI), len(ordered))
                if seen is None:
                    continue
                # A table can also swap digits one for one ("2020" read "0909"),
                # which adds no extra glyph, so a font that is broken at all has
                # every number read; a change to a digit that is not suspect is
                # made only when a second read at another resolution agrees.
                sound = [c["c"].isdigit() and c["c"] not in bad and c["c"] != s for c, s in zip(ordered, seen)]
                if any(sound) and _read_ok(read(page, rect, len(ordered), _SECOND_DPI), len(ordered)) != seen:
                    continue
                before = "".join(c["c"] for c in ordered)
                for c, s in zip(ordered, seen):
                    if c["c"] != s:
                        c["c"] = s
                        changed += 1
                if fixes is not None and before != seen:
                    fixes.append((before, seen))
    return changed


def tesseract_digit_reader() -> DigitReader | None:
    """A reader using Tesseract's English model, or None if it is missing.
    TESSDATA_PREFIX is set by core.ocr.engine.TesseractEngine."""
    prefix = os.environ.get("TESSDATA_PREFIX")
    if not prefix or not (Path(prefix) / "eng.traineddata").is_file():
        return None
    import pytesseract

    def read(page: fitz.Page, rect: fitz.Rect, n_digits: int, dpi: int = _OCR_DPI) -> str | None:
        clip = fitz.Rect(rect.x0 - 1, rect.y0 - 1, rect.x1 + 1, rect.y1 + 1)
        pix = page.get_pixmap(clip=clip, dpi=dpi, colorspace=fitz.csGRAY)
        image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.h, pix.w)
        image = np.pad(image, 15, constant_values=255)
        psm = "10" if n_digits == 1 else "7"
        try:
            text = pytesseract.image_to_string(
                image, lang="eng", config=f"--psm {psm} -c tessedit_char_whitelist=0123456789.,", timeout=30
            )
        except (RuntimeError, pytesseract.TesseractError) as exc:
            logger.debug("digit OCR failed: %s", exc)
            return None
        return re.sub(r"[^0-9.,]", "", text)

    return read


_NUMBER = re.compile(r"(?<![\d.,])\d(?:[\d.,]*\d)?(?![\d.,]*\d)")


def apply_fixes(text: str, fixes: list[tuple[str, str]]) -> str:
    """Carry a page's number fixes into another reading of the same page
    (pdftotext, used when PyMuPDF's Hebrew comes out backwards: it trusts
    the same broken table). A number read two ways on the page is left alone."""
    mapping: dict[str, str | None] = {}
    for before, after in fixes:
        mapping[before] = after if mapping.get(before, after) == after else None
    mapping = {k: v for k, v in mapping.items() if v is not None}
    if not mapping:
        return text
    return _NUMBER.sub(lambda m: mapping.get(m.group(0), m.group(0)), text)
