"""Pair-card layer (client, 2026-12-29): topic taxonomy (A1 / A4) and the text fixes (A2 / A5 / A6)."""
from core.matching import paircard_layer as L
from core.matching import topics as T


def test_consultation_topic_holds_other_wording():
    # d15 §3 p.5 "עלות התייעצות טרום ניתוחית עם מנתח הסכם" against "התייעצות עם רופא מומחה אגב ניתוח"
    need = T.line_need("התייעצות עם רופא מומחה אגב ניתוח או טיפול מחליף ניתוח")
    assert "consult" in need
    pages = ["עלות התייעצות טרום ניתוחית עם מנתח הסכם שיבצע את הניתוח בפועל; מלוא העלות"]
    h = T.holder(need - {"replacement"} or need, {"qs": {}, "qa": {}}, pages, None, bad=False)
    assert h and h["page"] == 1


def test_fertility_synonym():
    assert "fertility" in T.topics("טיפולים ו/או בדיקות הקשורים בפריון ו/או בעקרות")
    assert "fertility" in T.topics("עקרות, פוריות, עיקור מרצון")


def test_disjoint_prostate_vs_first_event():
    assert T.disjoint("ניתוח לטיפול בסרטן הערמונית Gleason עד 6", "מקרה ביטוח ראשון סרטן")
    assert not T.disjoint("התייעצות לפני ואחרי ניתוח", "התייעצות עם רופא מומחה")
    assert not T.disjoint("פגיעה ממלחמה או איבה", "פעילות חבלה, איבה או טרור")


def test_first_waiting_label():
    d = {"qs": {"base.qualifying_period_details": {"nums": [{"l": "אכשרה מקרה ראשון", "v": 90, "u": "ימים"},
                                                             {"l": "אכשרה מקרה שני", "v": 60, "u": "חודשים"}]}}}
    first, second = L.first_waiting(d), L.second_days(d)
    assert first == (90, "ימים")
    assert L.fix_first_waiting_text("אכשרה מקרה ראשון:60 חודשים", first, second) == "אכשרה מקרה ראשון:90 ימים"
    assert L.fix_first_waiting_text("תקופת אכשרה של 60 חודשים למקרה ביטוח ראשון", first, second) == \
        "תקופת אכשרה של 90 ימים למקרה ביטוח ראשון"
    nums = L.fix_first_waiting_nums([{"l": "אכשרה מקרה ראשון", "v": 60, "u": "חודשים"}], first, second)
    assert nums == [{"l": "אכשרה מקרה ראשון", "v": 90, "u": "ימים"}]


def test_unsupported_may_change_dropped():
    pdf = "תקופות ביטוח רצופות המתחדשות אחת לשנתיים ובהתאם ובכפוף למפורט בתנאים הכלליים. כל שינוי ו/או ויתור ... יהיה זכאי לקבל"
    bad = L.unsupported(pdf)
    assert any(n == "may_change" for n, _ in bad)
    t = "תקופת הביטוח מתחדשת כל שנתיים. המבטח רשאי לשנות את התנאים או דמי הביטוח בחידוש."
    assert L.drop_unsupported(t, bad) == "תקופת הביטוח מתחדשת כל שנתיים."
    assert L.drop_unsupported("המבטח רשאי לשנות תנאים או דמי ביטוח בחידוש", bad, point=True) is None
    assert not any(n == "may_change" for n, _ in L.unsupported("החידוש יכול שיהיה באותם תנאים או בתנאים שונים"))


def test_citation_pages_money_and_clause():
    pages = ["סעיף 1.7 תקופת הביטוח", "2.5.3.1 ולא יותר מסכום מירבי של 10,000 ₪"]
    assert L.citation_pages("תקרה 10,000 ₪ (סעיף 2.5.3.1)", [1], pages, set()) == [2]
    assert L.citation_pages("תקרה 10,000 ₪", [2], pages, set()) == []


def test_drop_unsupported_keeps_text_without_claim():
    bad = [(n, rx) for n, rx, _ in L.CLAIMS]
    assert L.drop_unsupported("התאבדות", bad, point=True) == "התאבדות"
    assert L.drop_unsupported("—", bad, point=True) == "—"


def test_garbled_visual_order_clause():
    # a PDF line read in visual order is shown as its page only (client spot check 2026-12-29, d42 / d32)
    assert T.garbled("AIDS .ה – סרטן הערמונית המאובחן בהיסטולוגיה עד ל TNM Classification T2 No Mo )כולל(")
    assert T.garbled("לתכנית הביטוח :חריגים בתנאים הכלליים וחריג מצב רפואי קודם פרק ב' סעיפי ם 20 - 17 6")
    assert not T.garbled("ניתוח או טיפול לעקרות, פוריות, עיקור מרצון, הפלה (למעט הפלה רפואית)")
    assert not T.garbled('החזר השתתפות עצמית ששולמה בשב"ן בגין ניתוחים')
