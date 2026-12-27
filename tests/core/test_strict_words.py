"""Whole-word matching for "נזכר בנוסח המלא" and the guardrails added with the systemic QA gate (client, 2026-12-27)."""

from core.matching.strict_words import WordIndex, distinctive, same_word, segments_hold
from core.questions.validation import apply_global_guardrails, fix_bcc_spread, inferred_denial


def test_whole_words_only():
    assert not same_word("פסיכולוגיים", "נוירופסיכולוגיות")
    assert same_word("פסיכולוגיים", "הפסיכולוגיים")
    assert same_word("טיפולים", "טיפול")


def test_final_letter_stop_words_are_not_distinctive():
    # "בגין" normalizes to "בגינ": the stop set is compared after norm() too
    assert distinctive("פיצוי בגין מחלות קשות") == ["מחלות", "קשות"]


def test_all_words_in_one_window():
    idx = WordIndex(["כיסוי לטיפולים פסיכולוגיים עד 12 מפגשים", "פגיעה פסיכולוגית. טיפול רפואי בחו\"ל"])
    assert idx.find(distinctive("טיפולים פסיכולוגיים")) == 1
    filler = " ".join(["ההחזר יינתן בכפוף להצגת קבלות מקוריות"] * 3)
    idx = WordIndex([f"פגיעה פסיכולוגית {filler}", f"{filler} טיפול רפואי ובדיקות נוירופסיכולוגיות"])
    assert idx.find(distinctive("טיפולים פסיכולוגיים")) is None


def test_own_answer_sentence():
    assert segments_hold(["חוות דעת פתולוגית שנייה בחו\"ל עד 10,000 ₪"], distinctive("חוות דעת פתולוגית שנייה"))
    assert not segments_hold(["חוות דעת רפואית שנייה. בדיקה פתולוגית"], distinctive("חוות דעת פתולוגית שנייה"))


def test_bcc_never_carries_the_scc_spread_clause():
    doc = "Basal Cell Carcinoma. Squamous Cell Carcinoma אלא אם כן התפשטו לאיברים אחרים."
    assert fix_bcc_spread("Basal Cell Carcinoma מוחרג אלא אם התפשט", doc) == "Basal Cell Carcinoma מוחרג"
    kept = "Squamous Cell Carcinoma מוחרג אלא אם התפשט"
    assert fix_bcc_spread(kept, doc) == kept


def test_mixed_side_drops_the_inferred_congenital_none():
    doc = "חריגים: מקרה ביטוח שארע עקב מצב רפואי קודם. בכפוף לתנאים הכלליים של הפוליסה."
    text = "קיים חריג למצב רפואי קודם, בכפוף לתקנות הפיקוח; לא נמצא חריג מפורש למחלה או מום מלידה."
    out = apply_global_guardrails("base.congenital_preexisting_exclusions", text, doc)
    assert "מלידה / תורשתית: כפוף לתנאים הכלליים (לא מפורט בנספח)" in out
    assert "לא נמצא חריג מפורש" not in out
    assert inferred_denial(doc)("אין חריג למחלה מלידה")
    assert not inferred_denial(doc + " חריג למום מלידה.")("אין חריג למחלה מלידה")
