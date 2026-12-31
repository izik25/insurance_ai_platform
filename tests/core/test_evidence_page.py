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


# Global guardrails 2026-12-24 (#32 Migdal 2350): the quote joins the definition (page 1) and §4 (page 4, Hebrew words
# printed reversed); the answer's figure "90 ימים" is in §4, so the citation is page 4.
FACT_PAGES = [
    "הגדרות תקופת אכשרה תקופה המתחילה בתאריך הצטרפות המבוטח לתכנית הביטוח והמסתיימת בתום התקופה שצוינה לכל כיסוי",
    "כיסוי השתלות סכום הביטוח",
    "סכום פיצוי חד פעמי",
    "4 תקופת אכשרה " + " ".join(w[::-1] for w in "תקופת האכשרה לכיסוי השתלות וטיפולים מיוחדים מחוץ לישראל תהיה".split()) + " 90 יום למעט תאונה",
]
FACT_QUOTE = ("תקופה המתחילה בתאריך הצטרפות המבוטח לתכנית הביטוח והמסתיימת בתום התקופה שצוינה לכל כיסוי\n"
              "תקופת האכשרה לכיסוי השתלות וטיפולים מיוחדים מחוץ לישראל תהיה 90 יום למעט אם מקרה הביטוח נגרם בשל תאונה")


def test_fact_page_moves_to_the_clause_with_the_answer_figure() -> None:
    answer = "תקופת האכשרה היא 90 ימים מתאריך הצטרפות המבוטח"
    assert checked_page(1, FACT_QUOTE, FACT_PAGES, answer, "base.qualifying_period_details") == 4


def test_fact_page_only_for_period_questions_and_with_an_answer() -> None:
    answer = "תקופת האכשרה היא 90 ימים מתאריך הצטרפות המבוטח"
    assert checked_page(1, FACT_QUOTE, FACT_PAGES, answer, "base.cap_exists") == 1
    assert checked_page(1, FACT_QUOTE, FACT_PAGES) == 1


def test_fact_page_keeps_a_page_that_prints_the_figure() -> None:
    pages = [FACT_PAGES[0] + " תקופת האכשרה לכיסוי השתלות וטיפולים מיוחדים מחוץ לישראל תהיה 90 יום", *FACT_PAGES[1:]]
    assert checked_page(1, FACT_QUOTE, pages, "אכשרה 90 ימים", "base.qualifying_period_details") == 1


# ---------- TOC pages are never cited (client, 2026-12-27, #47 AIG Extra Care p.2) ----------
from core.questions.evidence_page import is_toc_page, off_toc_page  # noqa: E402

TOC_PAGES = [
    "פוליסה לביטוח מחלות קשות",
    "תוכן עניינים פרק א הגדרות 3 פרק ב מקרי הביטוח 4 פרק ג תגמולי הביטוח 10 פרק ד חריגים 14 חידוש 18",
    "פרק ג תגמולי הביטוח החברה תשלם את מלוא סכום הביטוח בקרות מקרה ביטוח בכפוף לתקופה של 180 ימים",
]


def test_toc_page_detected() -> None:
    assert is_toc_page(TOC_PAGES[1])
    assert is_toc_page("Table of Contents")
    assert not is_toc_page(TOC_PAGES[2])


def test_toc_page_with_scrambled_heading() -> None:
    # d4.pdf p.2 (AIG mortgage MAX): the heading reads "תהסילופה ןכו"; the "עמודים" column and the chapter list mark it
    d4_p2 = ("פוליסה לביטוח חיים להגנת הלוואות ומשכנתאות עמודים תהסילופה ןכו 2 תנאים כלליים לביטוח חיים 3 פרק 1 הגדרות 4 "
             "פרק 2 תשלום תגמולי הביטוח 5 פרק 3 תשלום דמי הביטוח 5-6 פרק 4 חובת הגילוי ותוצאותיה 6-7 פרק 6 שינויים 7 "
             "פרק 7 קביעת המוטב 7 פרק 9 הודעות ודיווחים 8")
    assert is_toc_page(d4_p2)
    assert not is_toc_page("פרק 1 הגדרות. כמפורט בפרק 2, פרק 3, פרק 4 ופרק 5 להלן; ראה פרק 6.")  # no "עמודים" head
    assert not is_toc_page("עמודים " + "פרק 1 " * 5 + "x" * 2100)  # a long body page


def test_toc_citation_moves_to_clause_page() -> None:
    quote = "החברה תשלם את מלוא סכום הביטוח בקרות מקרה ביטוח"
    assert off_toc_page(2, quote, TOC_PAGES) == 3
    assert checked_page(2, quote, TOC_PAGES) == 3
    # a quote found nowhere else gives no page rather than the TOC
    assert checked_page(2, "נוסח שלא מופיע בשום עמוד אחר כלל", TOC_PAGES) is None
