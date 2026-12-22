"""Text under a later white patch is not part of the page (Hachshara 665, audit 2026-12-22:
the text layer said 'שלוש שנים' where the page prints 'חמש שנים')."""
import fitz

from core.pdf_processing.hidden_text import hidden_chars
from core.pdf_processing.reading_order import visual_page_text


def _page(patch_first: bool = False, retype_same: bool = False, new: str | None = "five"):
    doc = fitz.open()
    page = doc.new_page(width=400, height=300)
    box = fitz.Rect(48, 88, 120, 104)
    if patch_first:
        page.draw_rect(box, color=None, fill=(1, 1, 1))
    page.insert_text((50, 100), "three years", fontsize=11)
    page.insert_text((50, 140), "limitation period", fontsize=11)
    if not patch_first:
        page.draw_rect(box, color=None, fill=(1, 1, 1))
        if retype_same:
            page.insert_text((50, 100), "three years", fontsize=11)
        elif new == "shape":  # the new word drawn as a shape, not text
            page.draw_line((52, 96), (110, 96), color=(0, 0, 0), width=3)
        elif new:
            page.insert_text((50, 100), new, fontsize=11)
    return doc, page


def test_text_under_a_later_white_patch_is_left_out():
    doc, page = _page(new=None)
    text = visual_page_text(page)
    assert "three" not in text
    assert "limitation period" in text


def test_new_text_printed_on_the_patch_takes_the_old_place():
    doc, page = _page()
    text = visual_page_text(page)
    assert "five" in text and "three" not in text
    assert text.index("five") < text.index("limitation period")


def test_white_box_drawn_before_the_text_hides_nothing():
    doc, page = _page(patch_first=True)
    assert hidden_chars(page) == ({}, {})
    assert "three years" in visual_page_text(page)


def test_same_text_reprinted_on_the_patch_is_kept():
    doc, page = _page(retype_same=True)
    assert "three years" in visual_page_text(page)


def test_shape_on_the_patch_without_ocr_leaves_the_old_text_out(monkeypatch):
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    doc, page = _page(new="shape")
    text = visual_page_text(page)
    assert "three" not in text and "limitation period" in text


def test_text_that_still_shows_is_kept():
    """The page image decides, not the drawing order (the AIG consolidated health book draws its
    section titles before a white fill and they still show)."""
    from core.pdf_processing.hidden_text import _invisible

    doc = fitz.open()
    page = doc.new_page(width=400, height=300)
    page.insert_text((50, 100), "general", fontsize=11)
    assert not _invisible(page, fitz.Rect(48, 88, 120, 104))
    page.draw_rect(fitz.Rect(48, 88, 120, 104), color=None, fill=(1, 1, 1))
    assert _invisible(page, fitz.Rect(48, 88, 120, 104))


def test_row_wide_white_background_is_not_a_patch():
    doc = fitz.open()
    page = doc.new_page(width=600, height=300)
    page.insert_text((50, 100), "covered services", fontsize=11)
    page.draw_rect(fitz.Rect(40, 88, 360, 104), color=None, fill=(1, 1, 1))  # Clal 940: table-row shading
    assert "covered services" in visual_page_text(page)


def test_moved_text_reads_in_order():
    from core.pdf_processing.hidden_text import _in_reading_order

    def chars(text, y, x0=10.0, rtl=False):
        xs = [x0 + 5 * i for i in range(len(text))]
        if rtl:
            xs = xs[::-1]
        return [((ch, x, y), fitz.Rect(x, y - 8, x + 4, y)) for ch, x in zip(text, xs)]

    # two lines on one patch stay two lines (AIG mortgage policy 2024: interleaved before)
    assert _in_reading_order(chars("3.7", 20) + chars("3.8", 32)) == "3.7 3.8"
    # Hebrew printed right to left, a web address inside it left to right
    line = chars("שלך", 50, x0=100, rtl=True) + chars("aig.co.il", 50, x0=40)
    assert _in_reading_order(line) == "שלךaig.co.il"  # (no space glyph in this test)
