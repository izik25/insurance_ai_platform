from core.questions.evidence_page import checked_page, locate_page

PAGES = [
    "תנאים כלליים הגדרות המבוטח החברה פוליסה",
    "תקופת האכשרה לכיסוי ניתוחים טיפולים מחליפי ניתוח או התייעצויות תהיה תשעים ימים",
    "חריגים לכיסוי המבטח לא יחוב על פי תוכנית ביטוח זו במקרים המפורטים להלן",
]


def test_existing_page_is_kept() -> None:
    assert checked_page(2, "whatever", PAGES) == 2


def test_page_past_the_end_is_located_from_the_quote() -> None:
    # Phoenix 1609 (client QA 2026-12-22): page 27 cited in a 16-page PDF.
    quote = "המבטח לא יחוב על פי תוכנית ביטוח זו במקרים המפורטים"
    assert checked_page(27, quote, PAGES) == 3


def test_page_past_the_end_without_a_clear_page_is_dropped() -> None:
    assert checked_page(5, "משפט שאינו מופיע באף עמוד במסמך הזה בכלל", PAGES) is None


def test_quote_on_two_pages_is_not_guessed() -> None:
    pages = ["המבוטח זכאי לתגמולי ביטוח בגין ניתוח", "המבוטח זכאי לתגמולי ביטוח בגין ניתוח"]
    assert locate_page("המבוטח זכאי לתגמולי ביטוח בגין ניתוח", pages) is None


def test_unknown_page_count_keeps_a_possible_page() -> None:
    assert checked_page(4, "x", []) == 4
    assert checked_page(0, "x", []) is None
    assert checked_page(None, "x", PAGES) is None
