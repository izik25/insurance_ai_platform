"""Text a later white patch hides from the printed page.

Some insurers edit a released PDF by drawing an opaque white box over a word and
printing the new word on top - often as drawn shapes, not text; the old word
stays in the text layer. Hachshara's mortgage policy (appendix 665, audit
2026-12-22) reads "שלוש שנים" for the limitation period where the page prints
"חמש שנים", "6.9" where it prints "7.6", and an old address.

A character is a candidate when a word-sized opaque white fill drawn AFTER it
(a higher sequence number in the page's content) covers most of its box. Sequence
numbers alone mislead (the AIG consolidated health book draws its section titles
before a white fill and they still show; Clal 940 draws each table row three times
in optional-content layers), so the page image decides: on a copy of the page all
text on the patch is removed and the area rendered again - if no pixel changes, the
old text is not on the printed page and is left out. Whatever the patch shows instead
(drawn as shapes) is read by OCR and put in its place when Tesseract is confident;
otherwise the old text is only left out. When new text is printed on the patch,
the old text is left out and the new text, if it sits only on the patch, takes its place.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import fitz
import numpy as np

from core.utils.logging import get_logger

logger = get_logger(__name__)

_WHITE = 0.97  # every RGB component at least this - white
_MIN_OPACITY = 0.9
_MAX_PATCH_WIDTH = 200.0  # points: a word or a short phrase, not a table row's background
_MAX_PATCH_HEIGHT = 30.0
_COVER = 0.6  # share of a character's box the patch must cover
_INK = 160  # a gray pixel darker than this is printed
_DPI = 300
_MOSTLY = 0.5  # share of a new span's characters on the patch to move it there
_NEAR = 0.3  # points
_LINE = 2.0  # points between baselines of one line
_LTR_RUN = re.compile(r"[A-Za-z0-9]+(?:[.,/:\-][A-Za-z0-9]+)*")
_PIXEL_NOISE = 24  # gray levels: a removed glyph changes far more
_MIN_CONF = 75.0  # Tesseract word confidence (0-100) a replacement needs
_PLAIN = re.compile(r"[א-ת0-9 .,:;/%₪\"'()\-]+")

CharKey = tuple[str, float, float]
# (character, origin) -> patch group; group -> replacement text ("" = leave out)
Hidden = tuple[dict[CharKey, int], dict[int, str]]


def _key(c: str, origin) -> CharKey:
    return (c, round(origin[0], 1), round(origin[1], 1))


def _gray(page: fitz.Page, rect: fitz.Rect, dpi: int = _DPI) -> np.ndarray:
    pix = page.get_pixmap(clip=rect, dpi=dpi, colorspace=fitz.csGRAY)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.h, pix.w)


def _ocr(page: fitz.Page, rect: fitz.Rect) -> str | None:
    """The printed text in `rect`, or None without Tesseract's Hebrew model or without a
    confident reading (words of mean confidence under _MIN_CONF, or characters that are not
    Hebrew, digits or ordinary punctuation: Leumit's phone number read "DIN Nh II ["). A
    reading with no Hebrew letter is read again as digits, left to right (Hebrew OCR
    turned "7.6" into "6.7")."""
    prefix = os.environ.get("TESSDATA_PREFIX")
    if not prefix or not (Path(prefix) / "heb.traineddata").is_file():
        return None
    import pytesseract

    image = np.pad(_gray(page, rect), 15, constant_values=255)

    def read(lang: str, config: str) -> str | None:
        data = pytesseract.image_to_data(
            image, lang=lang, config=config, timeout=30, output_type=pytesseract.Output.DICT
        )
        words = [(w, float(c)) for w, c in zip(data["text"], data["conf"]) if w.strip() and float(c) >= 0]
        if not words or sum(c for _, c in words) / len(words) < _MIN_CONF:
            return None
        return re.sub(r"[\u200e\u200f]", "", " ".join(w for w, _ in words)).strip()

    try:
        text = read("heb+eng", "--psm 7")
        if text and not re.search("[א-ת]", text) and re.search(r"\d", text):
            if not (Path(prefix) / "eng.traineddata").is_file():
                return None
            text = read("eng", "--psm 7 -c tessedit_char_whitelist=0123456789.,/-")
    except (RuntimeError, pytesseract.TesseractError) as exc:
        logger.debug("patch OCR failed: %s", exc)
        return None
    if not text or not _PLAIN.fullmatch(text):
        return None
    return text


class _Probe:
    """A copy of the page on which text is removed patch by patch; each patch's area is
    compared with the real page. One copy per page (patches do not overlap one another)."""

    def __init__(self, page: fitz.Page) -> None:
        self.page = page
        self.copy: fitz.Page | None = None

    def invisible(self, rect: fitz.Rect) -> bool:
        """True when the text under `rect` puts no pixel on the page (the AIG consolidated
        health book draws its section titles before a white fill and they still show)."""
        if self.copy is None:
            doc = fitz.open()
            doc.insert_pdf(self.page.parent, from_page=self.page.number, to_page=self.page.number)
            self.copy = doc[0]
        inner = rect + (0.5, 0.5, -0.5, -0.5)
        before = _gray(self.page, inner, 150).astype(int)
        self.copy.add_redact_annot(rect)
        self.copy.apply_redactions(
            images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_NONE, text=fitz.PDF_REDACT_TEXT_REMOVE
        )
        after = _gray(self.copy, inner, 150).astype(int)
        return before.shape == after.shape and int(np.abs(before - after).max()) <= _PIXEL_NOISE


def _invisible(page: fitz.Page, rect: fitz.Rect) -> bool:
    return _Probe(page).invisible(rect)


def _in_reading_order(chars: list[tuple[CharKey, fitz.Rect]]) -> str:
    """Characters by line (top to bottom, a line = baselines within _LINE points), each line
    right to left when it holds Hebrew, else left to right; lines joined by a space."""
    lines: list[list[tuple[CharKey, fitz.Rect]]] = []
    for kb in sorted(chars, key=lambda kb: kb[0][2]):
        if lines and abs(kb[0][2] - lines[-1][0][0][2]) <= _LINE:
            lines[-1].append(kb)
        else:
            lines.append([kb])
    out = []
    for line in lines:
        hebrew = any("\u0590" <= k[0] <= "\u05ff" for k, _ in line)
        line.sort(key=lambda kb: kb[1].x0, reverse=hebrew)
        text = "".join(k[0] for k, _ in line).strip()
        if hebrew:  # a Latin word or a number inside a Hebrew line reads left to right
            text = _LTR_RUN.sub(lambda m: m.group(0)[::-1], text)
        out.append(text)
    return " ".join(t for t in out if t)


def hidden_chars(page: fitz.Page) -> Hidden:
    """The characters to leave out or replace; empty when nothing on the page is hidden."""
    try:
        patches = [
            (d["seqno"], d["rect"])
            for d in page.get_drawings()
            if d.get("fill")
            and all(v > _WHITE for v in d["fill"][:3])
            and (d.get("fill_opacity") or 1) > _MIN_OPACITY
            and d["rect"].width < _MAX_PATCH_WIDTH
            and d["rect"].height < _MAX_PATCH_HEIGHT
        ]
        if not patches:
            return {}, {}
        groups: dict[int, list[tuple[CharKey, fitz.Rect]]] = {}
        shown: dict[CharKey, fitz.Rect] = {}
        # patch -> spans printed on it afterwards: (all the span's chars as (key, box), mostly on the patch)
        printed: dict[int, list[tuple[list[tuple[CharKey, fitz.Rect]], bool]]] = {}
        for span in page.get_texttrace():
            if span.get("type") == 3:
                continue
            on: dict[int, list[tuple[CharKey, fitz.Rect]]] = {}
            for c in span["chars"]:
                box = fitz.Rect(c[3])
                key = _key(chr(c[0]), c[2])
                need = _COVER * box.get_area()
                covering = [
                    i for i, (s, r) in enumerate(patches) if not box.is_empty and (box & r).get_area() > need
                ]
                under = [i for i in covering if patches[i][0] > span["seqno"]]
                if under:
                    groups.setdefault(under[0], []).append((key, box))
                elif not chr(c[0]).isspace():
                    shown[key] = box
                    for i in covering:
                        on.setdefault(i, []).append((key, box))
            solid = sum(not chr(c[0]).isspace() for c in span["chars"])
            every = [(_key(chr(c[0]), c[2]), fitz.Rect(c[3])) for c in span["chars"]]
            for i, chars in on.items():
                printed.setdefault(i, []).append((every, len(chars) >= _MOSTLY * solid))
        members: dict[CharKey, int] = {}
        replace: dict[int, str] = {}
        probe = _Probe(page)
        moved: set[int] = set()
        for g, chars in groups.items():
            chars = [(k, b) for k, b in chars if k not in shown]  # the same text printed again on top
            if not any(k[0].strip() for k, _ in chars):
                continue
            area = patches[g][1]
            old = "".join(k[0] for k, _ in chars)
            if g in printed:
                # New text printed on the patch (Hachshara 665: "חמש" over "שלוש", "6.7" over
                # "6.9"). PyMuPDF files it in a line of its own or glued to a neighbour, and where
                # a new glyph sits exactly on an old one keeps only one of them (AIG's health book:
                # "02.2106" for the printed "02.2016"); when the new text is mostly on the patch it
                # is moved, whole, to the old text's place.
                text = ""
                spans = [every for every, _ in printed[g] if id(every) not in moved]
                if spans and all(whole for _, whole in printed[g]) and not any(
                    k[0] == "\ufffd" for every in spans for k, _ in every
                ):  # a font without a Unicode map stays where it is
                    moved.update(id(every) for every in spans)  # two patches under one new line
                    new = [kb for every in spans for kb in every]
                    text = _in_reading_order(new)
                    for k, _ in new:
                        members[k] = -1  # removed from where PyMuPDF put it
            elif not probe.invisible(area):
                continue  # the old text still shows: keep the text layer
            elif _gray(page, area + (-1, -1, 1, 1), 100).min() >= _INK:
                text = ""  # a blank patch
            else:
                text = _ocr(page, area + (-1, -1, 1, 1)) or ""  # the new word, drawn as shapes
            replace[g] = text
            for k, _ in chars:
                members[k] = g
            logger.info("page %d: %r under a white patch, page prints %r", page.number + 1, old.strip(), text)
        return members, replace
    except Exception:  # noqa: BLE001 - keep the page as PyMuPDF reads it
        return {}, {}


def drop_hidden(lines: list[dict], hidden: Hidden) -> int:
    """Apply `hidden` to rawdict lines in place: each group's first character carries the
    printed text (if any), its other characters are removed. Returns how many changed.
    Characters are matched by glyph and origin within _NEAR points (texttrace and rawdict
    round differently)."""
    members, replace = hidden
    by_char: dict[str, list[tuple[float, float, int]]] = {}
    for (ch, x, y), g in members.items():
        by_char.setdefault(ch, []).append((x, y, g))

    def group(c: dict) -> int | None:
        x, y = c["origin"]
        for mx, my, g in by_char.get(c["c"], ()):
            if abs(mx - x) <= _NEAR and abs(my - y) <= _NEAR:
                return g
        return None

    placed: set[int] = set()
    n = 0
    for line in lines:
        for span in line["spans"]:
            kept = []
            for c in span["chars"]:
                g = group(c)
                if g is None:
                    kept.append(c)
                    continue
                n += 1
                if g >= 0 and g not in placed and replace[g]:
                    kept.append({**c, "c": replace[g]})
                placed.add(g)
            span["chars"] = kept
    return n
