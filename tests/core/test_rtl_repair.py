from pathlib import Path

from core.pdf_processing import rtl_repair
from core.pdf_processing.rtl_repair import looks_reversed, repair_page_text, reversed_word_counts

# Harel 512 §1.2 as PyMuPDF read it (client review round 5) and as printed.
_REVERSED = "המבוטח מחייב את ב4.2.1-1.2.1 םיפיעסב םיטרופמה םיאבה םיאנתהמ םיינש וב םימייקתמו ועוצי"
_CORRECT = "המבוטח מחייב את ביצועו ומתקיימים בו שניים מהתנאים הבאים המפורטים בסעיפים 1.2.1-1.2.4 לפחות"


def test_reversed_words_are_counted_by_leading_final_letter():
    assert reversed_word_counts(_REVERSED)[0] == 6
    assert reversed_word_counts(_CORRECT) == (0, 6)


def test_looks_reversed_needs_a_real_share_of_backwards_words():
    assert looks_reversed(_REVERSED)
    assert not looks_reversed(_CORRECT)
    # one stray hit in a long correct page is not a reversed page
    assert not looks_reversed(_CORRECT * 5 + " םיא")


def test_repair_uses_pdftotext_only_when_it_reads_better(monkeypatch):
    monkeypatch.setattr(rtl_repair, "pdftotext_page", lambda path, i: _CORRECT)
    assert repair_page_text(Path("x.pdf"), 0, _REVERSED) == _CORRECT
    # a correct page is never re-read
    monkeypatch.setattr(rtl_repair, "pdftotext_page", lambda path, i: "should not be used")
    assert repair_page_text(Path("x.pdf"), 0, _CORRECT) == _CORRECT
    # a few backwards lines on an otherwise clean page are re-read too
    monkeypatch.setattr(rtl_repair, "pdftotext_page", lambda path, i: _CORRECT * 20)
    assert repair_page_text(Path("x.pdf"), 0, _CORRECT * 19 + " " + _REVERSED) == _CORRECT * 20
    # an alternative that is just as reversed, or missing, keeps PyMuPDF's text
    monkeypatch.setattr(rtl_repair, "pdftotext_page", lambda path, i: _REVERSED)
    assert repair_page_text(Path("x.pdf"), 0, _REVERSED) == _REVERSED
    monkeypatch.setattr(rtl_repair, "pdftotext_page", lambda path, i: None)
    assert repair_page_text(Path("x.pdf"), 0, _REVERSED) == _REVERSED
