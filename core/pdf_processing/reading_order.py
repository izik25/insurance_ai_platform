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

    for c in chars:
        if not c["c"].strip():
            flush()
            continue
        if current:
            p = current[-1]["bbox"]
            b = c["bbox"]
            gap = min(abs(b[0] - p[2]), abs(p[0] - b[2]))
            if gap > 0.25 * max(b[3] - b[1], 1.0):
                flush()
        current.append(c)
    flush()
    return words


def visual_page_text(page) -> str:  # page: fitz.Page
    """The page's text with each Hebrew line that holds a digit rebuilt from
    its characters' positions; every other line is kept exactly as PyMuPDF's
    plain text has it."""
    blocks_out: list[str] = []
    for block in page.get_text("rawdict", flags=fitz.TEXTFLAGS_TEXT)["blocks"]:
        if block.get("type") != 0:
            continue
        lines_out: list[str] = []
        for line in block["lines"]:
            stream = "".join(c["c"] for span in line["spans"] for c in span["chars"])
            if _HEBREW.search(stream) and _DIGIT.search(stream):
                lines_out.append(_visual_line(_line_words(line)))
            else:
                lines_out.append(stream)
        blocks_out.append("\n".join(lines_out))
    return "\n".join(blocks_out) + ("\n" if blocks_out else "")
