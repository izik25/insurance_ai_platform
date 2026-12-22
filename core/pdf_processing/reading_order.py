"""Reconstruct visual reading order from PyMuPDF word bounding boxes.

Works around a PyMuPDF/RTL stream-order quirk seen on some PDF generators:
`page.get_text()`'s plain-text stream can emit words of a single visual line
out of order when the line mixes RTL text with an LTR run (e.g. digits) -
confirmed on a real document where "מספר נספח 531" (visual reading order)
came out of get_text() as "531 נספח מספר" (stream order). Individual words
are spelled correctly; only their emission order is wrong, so this is a pure
text/geometry fix, not an OCR concern.
"""

from __future__ import annotations

import re

import fitz

from core.utils.logging import get_logger

logger = get_logger(__name__)

Word = tuple[float, float, float, float, str, int, int, int]


def reconstruct_rtl_line_order(words: list[Word], y_tolerance: float = 3.0) -> str:
    """Reconstruct visual reading order for a set of words (e.g. from `PdfDocument.extract_words`).

    Clusters words into visual lines purely by y-proximity (ignores
    PyMuPDF's own block_no/line_no grouping, since that's derived from the
    same untrustworthy stream), then sorts each line's words by x0
    descending (right-to-left) to reconstruct true reading order. Lines are
    joined top-to-bottom in the returned string.
    """
    if not words:
        return ""

    ordered = sorted(words, key=lambda w: w[1])
    lines: list[list[Word]] = []
    current: list[Word] = [ordered[0]]
    current_y = ordered[0][1]
    for word in ordered[1:]:
        if abs(word[1] - current_y) <= y_tolerance:
            current.append(word)
        else:
            lines.append(current)
            current = [word]
            current_y = word[1]
    lines.append(current)

    return "\n".join(
        " ".join(word[4] for word in sorted(line, key=lambda w: -w[0])) for line in lines
    )


# --- Hebrew lines that mix in numbers (client review round 6, 2026-12-17) ---
#
# PyMuPDF's plain-text stream emits the runs of such a line in content-stream
# order, which some generators write out of visual order: Clal 2909's "החל
# מגיל ביטוחי 70 ועד לגיל 75 יקטנו ... בשיעור של 50%" came out as "50% יקטנו
# ... בשיעור של75 ועד לגיל70", and the answering model read "from age 50".
# Ayalon 1346's "15,000 ₪ בגילים 20 עד 69, וסך 7,500 ₪ בגילים 70 עד 75" came
# out with the ages swapped the same way. 73 of the 78 review-page PDFs have
# such lines. The words themselves are right; only their order is wrong, and
# their positions on the page are reliable, so a line is rebuilt from its
# words sorted right-to-left. PyMuPDF's own block/line grouping is kept, so
# side-by-side columns stay apart (pdftotext would interleave them).

_HEBREW = re.compile(r"[\u05d0-\u05ea]")
_LATIN = re.compile(r"[A-Za-z]")
_DIGIT = re.compile(r"\d")


def _visual_line(words: list[Word]) -> str:
    """One line's words in reading order: right to left, except that a run of
    non-Hebrew words holding Latin letters ("Basal Cell Carcinoma", "Gleason
    Score 6") reads left to right, as it is printed."""
    ordered = sorted(words, key=lambda w: -w[0])
    tokens = [w[4] for w in ordered]
    out: list[str] = []
    i = 0
    while i < len(tokens):
        if _HEBREW.search(tokens[i]):
            out.append(tokens[i])
            i += 1
            continue
        j = i
        while j < len(tokens) and not _HEBREW.search(tokens[j]):
            j += 1
        run = tokens[i:j]
        out.extend(reversed(run) if any(_LATIN.search(t) for t in run) else run)
        i = j
    text = " ".join(out)
    # A comma or period printed after a Hebrew word sits left of it, so it
    # comes out as its own token: "שרכשת ," -> "שרכשת,".
    return re.sub(r" (?=[.,;:!?](?: |$))", "", text)


def _line_words(line: dict) -> list[Word]:
    """A rawdict line's words, with their boxes. A word ends at a space or where
    the next character is not printed next to the previous one: the stream can
    glue "של" to a "75" printed elsewhere on the line ("של75")."""
    words: list[Word] = []
    chars: list[dict] = [c for span in line["spans"] for c in span["chars"]]
    current: list[dict] = []

    def flush() -> None:
        if current:
            x0 = min(c["bbox"][0] for c in current)
            x1 = max(c["bbox"][2] for c in current)
            y0 = min(c["bbox"][1] for c in current)
            y1 = max(c["bbox"][3] for c in current)
            words.append((x0, y0, x1, y1, "".join(c["c"] for c in current), 0, 0, len(words)))
            current.clear()

    zero_width_gap = False
    for c in chars:
        if not c["c"].strip():
            # A zero-width tab between two digits is not a space: AIG Extra Care
            # writes "65" as "6\t5" (audit 2026-12-21), and split in two the
            # digits came out right to left, "5 6" - the model read 56. Between
            # words it still separates them.
            if c["bbox"][2] - c["bbox"][0] > 0.05:
                flush()
            else:
                zero_width_gap = True
            continue
        if zero_width_gap:
            zero_width_gap = False
            if not (current and current[-1]["c"].isdigit() and c["c"].isdigit()):
                flush()
        if current:
            p = current[-1]["bbox"]
            b = c["bbox"]
            gap = min(abs(b[0] - p[2]), abs(p[0] - b[2]))
            if gap > 0.25 * max(b[3] - b[1], 1.0):
                flush()
        current.append(c)
    flush()
    return words


def _line_text(line: dict) -> str:
    stream = "".join(c["c"] for span in line["spans"] for c in span["chars"])
    if _HEBREW.search(stream) and _DIGIT.search(stream):
        return _visual_line(_line_words(line))
    return stream


# Two-column pages (Harel 541/466/462, Menorah 319/689/128, Direct 92/01 -
# 8 of the 78 review-page PDFs, agent audit 2026-12-21). PyMuPDF keeps most
# lines to one column but emits them in y order across BOTH columns, and
# merges a few lines that share a baseline into one line spanning the page,
# so the right column's exclusion list came out interleaved with the left
# column's early-cancer clause and the model listed exclusions as 15%
# coverage. On such a page each band of lines is read right column first,
# then left column (Hebrew order); lines that span the gutter are split at
# it, and a line printed across the gutter (a full-width title) ends a band.
_COLUMN_MIN_GUTTER = 6.0  # points of empty width between the columns
_COLUMN_MIN_HEBREW = 300  # Hebrew letters on each side - prose, not a table
_MARGIN = 70.0  # header/footer zone, left in place


def _chars(line: dict) -> list[dict]:
    return [c for span in line["spans"] for c in span["chars"] if c["c"].strip()]


def _widest_gap(chars: list[dict], lo: int, hi: int) -> tuple[int, float | None]:
    """The widest x band in [lo, hi) that no character covers: (width, middle)."""
    if hi <= lo:
        return 0, None
    covered = [False] * (hi - lo)
    for c in chars:
        for x in range(max(lo, int(c["bbox"][0])), min(hi, int(c["bbox"][2]) + 1)):
            covered[x - lo] = True
    best_len, best_mid, run = 0, None, 0
    for i, cov in enumerate(covered):
        run = 0 if cov else run + 1
        if run > best_len:
            best_len, best_mid = run, lo + i - run / 2
    return best_len, best_mid


def _find_gutter(lines: list[dict], width: float, height: float) -> float | None:
    body = [c for line in lines for c in _chars(line) if _MARGIN < c["bbox"][1] < height - _MARGIN]
    best_len, best_mid = _widest_gap(body, int(width * 0.38), int(width * 0.62))
    if best_mid is None or best_len < _COLUMN_MIN_GUTTER:
        return None
    # A table (Direct 92/01's "סוג הוצאות | תגמולי הביטוח | אופן התשלום") is
    # already read row by row, and a split would tear its rows apart. Two prose
    # columns are equally wide (Harel 541: 232 / 231 points; that table: 116 /
    # 228) and have no second gap in their middle (section numbers hang at
    # their edge, so the edges are not checked).
    widths = []
    for side in ([c for c in body if c["bbox"][2] < best_mid], [c for c in body if c["bbox"][0] > best_mid]):
        if not side:
            return None
        x0 = min(c["bbox"][0] for c in side)
        x1 = max(c["bbox"][2] for c in side)
        widths.append(x1 - x0)
        inner, _ = _widest_gap(side, int(x0 + (x1 - x0) * 0.25), int(x1 - (x1 - x0) * 0.25))
        if inner >= _COLUMN_MIN_GUTTER:
            return None
    if min(widths) < 0.75 * max(widths):
        return None
    left = sum(1 for c in body if c["bbox"][2] < best_mid and _HEBREW.match(c["c"]))
    right = sum(1 for c in body if c["bbox"][0] > best_mid and _HEBREW.match(c["c"]))
    if left < _COLUMN_MIN_HEBREW or right < _COLUMN_MIN_HEBREW:
        return None
    return best_mid


def _sub_line(line: dict, keep) -> dict:
    return {"bbox": line["bbox"], "spans": [{"chars": [c for c in span["chars"] if keep(c)]} for span in line["spans"]]}


def _column_page_text(lines: list[dict], gutter: float, height: float) -> str:
    def centre(c: dict) -> float:
        return (c["bbox"][0] + c["bbox"][2]) / 2

    out: list[str] = []
    band_right: list[tuple[float, float, dict]] = []
    band_left: list[tuple[float, float, dict]] = []

    def flush() -> None:
        for part in (band_right, band_left):
            for _y, _x, ln in sorted(part, key=lambda t: (round(t[0]), -t[1])):
                text = _line_text(ln)
                if text.strip():
                    out.append(text)
            part.clear()

    header: list[str] = []
    footer: list[str] = []
    for line in sorted(lines, key=lambda ln: ln["bbox"][1]):
        chars = _chars(line)
        y0 = line["bbox"][1]
        if not chars:
            continue  # an empty line must not end the band
        if y0 < _MARGIN or y0 > height - _MARGIN:
            (header if y0 < _MARGIN else footer).append(_line_text(line))
            continue
        if any(c["bbox"][0] < gutter < c["bbox"][2] for c in chars):
            flush()  # printed across the gutter: a full-width line
            out.append(_line_text(line))
            continue
        right = [c for c in chars if centre(c) > gutter]
        left = [c for c in chars if centre(c) <= gutter]
        if right:
            band_right.append((y0, max(c["bbox"][2] for c in right), _sub_line(line, lambda c: centre(c) > gutter)))
        if left:
            band_left.append((y0, max(c["bbox"][2] for c in left), _sub_line(line, lambda c: centre(c) <= gutter)))
    flush()
    out = header + out + footer
    return "\n".join(out) + ("\n" if out else "")


def visual_page_text(page, digit_suspects=None, digit_reader=None, digit_fixes=None, flags=None) -> str:  # page: fitz.Page
    """The page's text with each Hebrew line that holds a digit rebuilt from
    its characters' positions; every other line is kept exactly as PyMuPDF's
    plain text has it. A two-column page is read column by column. With
    `digit_suspects` and `digit_reader`, digits the text layer maps wrongly
    are first read again from the page image (core/pdf_processing/digit_repair)."""
    blocks = [
        b
        for b in page.get_text("rawdict", flags=fitz.TEXTFLAGS_TEXT if flags is None else flags)["blocks"]
        if b.get("type") == 0
    ]
    lines = [line for block in blocks for line in block["lines"]]
    from core.pdf_processing.hidden_text import drop_hidden, hidden_chars

    hidden = hidden_chars(page)
    if hidden[0]:
        dropped = drop_hidden(lines, hidden)
        logger.info("page %d: %d characters hidden under a white patch left out", page.number + 1, dropped)
        for block in blocks:
            block["lines"] = [ln for ln in block["lines"] if any(c["c"].strip() for s in ln["spans"] for c in s["chars"])]
        lines = [line for block in blocks for line in block["lines"]]
    if digit_suspects and digit_reader is not None:
        from core.pdf_processing.digit_repair import repair_lines

        changed = repair_lines(page, lines, digit_suspects, digit_reader, digit_fixes)
        if changed:
            logger.info("page %d: %d digits re-read from the page image", page.number + 1, changed)
    gutter = _find_gutter(lines, page.rect.width, page.rect.height)
    if gutter is not None:
        return _column_page_text(lines, gutter, page.rect.height)
    blocks_out: list[str] = []
    for block in blocks:
        blocks_out.append("\n".join(_line_text(line) for line in block["lines"]))
    return "\n".join(blocks_out) + ("\n" if blocks_out else "")
