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


def test_page_inside_the_pdf_moves_to_the_page_holding_the_quote() -> None:
    # Ayalon 1346 (client QA 2026-12-23): the war exclusion (section 8, page 7) was cited on page 4.
    quote = "חריגים לכיסוי המבטח לא יחוב על פי תוכנית ביטוח זו במקרים המפורטים להלן"
    assert checked_page(1, quote, PAGES) == 3


def test_cited_page_holding_one_clause_of_a_stitched_quote_stands() -> None:
    quote = "תקופת האכשרה לכיסוי ניתוחים טיפולים מחליפי ניתוח ... המבטח לא יחוב על פי תוכנית ביטוח זו במקרים"
    assert checked_page(2, quote, PAGES) == 2
    assert checked_page(3, quote, PAGES) == 3


def test_reversed_word_order_still_matches() -> None:
    # The text layer prints some Hebrew lines word-reversed; pairs are order-free.
    pages = ["אחר עמוד בכלל אין כאן דבר", " ".join(reversed("החברה לא תשלם תגמולי ביטוח בגין מקרה שארע בתקופת האכשרה".split()))]
    assert checked_page(1, "החברה לא תשלם תגמולי ביטוח בגין מקרה שארע בתקופת האכשרה", pages) == 2


def test_page_without_text_layer_never_moves_a_citation() -> None:
    pages = ["", "", "חריגים לכיסוי המבטח לא יחוב"]
    assert checked_page(2, "תוכן שנמצא רק בעמוד הסרוק ואינו בשכבת הטקסט כלל", pages) == 2


def test_unknown_page_count_keeps_a_possible_page() -> None:
    assert checked_page(4, "x", []) == 4
    assert checked_page(0, "x", []) is None
    assert checked_page(None, "x", PAGES) is None
