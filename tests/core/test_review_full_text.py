"""Full-text mentions of the review page (scripts/export_review_data.py) - global guardrails 2026-12-24."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from export_review_data import _FullText  # noqa: E402


def test_exclusion_held_across_interleaved_columns() -> None:
    # Harel 541 §8.1: a two-column page interleaves the clause with the other column's lines.
    ft = _FullText(["השתתפות פעילה של המבוטח בפעולה לתקופה שלא תעלה על חצי שנה במהפכה משטרתית מלחמתית מתחילת תקופת הביטוח "
                    "במרד בפרעות במהומות ובמעשה חבלה"])
    assert ft.holds("מהפכה, מרד, פרעות, מהומות", False, "bad") == 1


def test_exclusion_is_not_negated_away() -> None:
    # Exclusion clauses are worded "החברה לא תשלם ... בגין": the negation does not hide them.
    ft = _FullText(["", "החברה לא תהיה חייבת לשלם בגין שימוש בסמים למעט שימוש בסמים רפואיים לפי הוראת רופא"])
    assert ft.holds("שימוש בסמים לא רפואיים", False, "bad") == 2


def test_nuclear_material_is_not_war() -> None:
    # Direct 220/01 §7.2.3: "חומר גרעיני מלחמתי" is nuclear material.
    ft = _FullText(["חשיפה כלשהי לקרינה מייננת, זיהום רדיואקטיבי, תהליכים גרעיניים, חומר גרעיני\nמלחמתי או פסולת גרעינית"])
    assert ft.holds("השתתפות פעילה בפעולה מלחמתית", False, "bad") is None
    assert ft.holds("פעולה מלחמתית", False, "bad") is None


def test_one_cause_of_a_listed_exclusion() -> None:
    # Ayalon 529 §7.3 holds "זיהום רדיואקטיבי" of Direct's five-cause nuclear item.
    ft = _FullText(["מקרה ביטוח שנגרם עקב ביקוע גרעיני או זיהום רדיואקטיבי קרינת רנטגן"])
    assert ft.holds("חשיפה לקרינה מייננת, זיהום רדיואקטיבי, תהליכים גרעיניים, פסולת גרעינית", False, "bad") == 1


def test_cover_inside_a_not_counted_list_is_not_held() -> None:
    ft = _FullText(["הגדרות סרטן " + "מילה " * 5 + "לא ייחשב סרטן לעניין פוליסה זו גידול שפיר דיספלזיה קשה של צוואר הרחם"])
    assert ft.holds("דיספלזיה קשה צוואר הרחם", False, "good", strict=True) is None
    # Clal 2670 §2.2.1: breast CIS is an early-cancer cover.
    clal = _FullText(["פיצוי בגין מקרה סרטן מוקדם יחשב לעניין זה אחד מהבאים CARCINOMA IN SITU גידולים המאובחנים כשינויים ממאירים של סרטן שד"])
    assert clal.holds("CARCINOMA IN SITU של סרטן השד", False, "good", strict=True) == 1


def test_one_word_cover_is_not_held_in_disease_lists() -> None:
    ft = _FullText(["ביצוע ניתוח לטיפול בסרטן הערמונית"])
    assert ft.holds("תגמולי ניתוח", False, "good", strict=True) is None


def test_early_cancer_cover_not_held_by_exclusion_list() -> None:
    # #7 Clal 2670 p.3 (client, 2026-12-25): CIN3 is under "מקרה הביטוח אינו כולל:" - not an early-cancer cover.
    from export_review_data import exclusion_spans  # noqa: PLC0415
    page = ("מקרה הביטוח אינו כולל: 1. Carcinoma in Situ כולל דיספלזיה של צוואר הרחם CIN1, CIN2, CIN3. "
            "2. מלנומה ממאירה בעובי פחות מ 0.75 מ\"מ.")
    ft = _FullText([page])
    assert exclusion_spans(page)
    assert ft.holds("CIN3 בצוואר הרחם", False, "good", strict=False, cover=True) is None
    assert ft.holds("CIN3 בצוואר הרחם", False, "good", strict=False) == 1  # without section-awareness it was a match


def test_inline_exclusion_masks_only_its_sentence() -> None:
    # An inline "לא ייחשבו" in one definition must not hide the next definitions (AIG Extra Care / Ayalon 307).
    from export_review_data import exclusion_spans  # noqa: PLC0415
    text = "גידול שפיר במוח. לא ייחשבו ציסטות. זאבת אדמנתית מערכתית עם פגיעה בכליות."
    spans = exclusion_spans(text)
    assert spans and text.index("זאבת") >= spans[-1][1]


def test_insurance_synonyms_are_held() -> None:
    # client 2026-12-25 (#4 Ayalon 1346): תשישות נפש = דמנציה; local breast / prostate cancer = CIS.
    ft = _FullText(["מקרה ביטוח: תשישות נפש חמורה שאובחנה על ידי רופא מומחה"])
    assert ft.holds("דמנציה", False, "good", strict=True) == 1
    clal = _FullText(["פיצוי בגין סרטן מוקדם: CARCINOMA IN SITU של השד"])
    assert clal.holds("סרטן שד מקומי", False, "good", strict=True) == 1
    migdal = _FullText(["סרטן ערמונית מקומי בדרגת גליסון נמוכה"])
    assert migdal.holds("Carcinoma in Situ של הערמונית", False, "good", strict=True) == 1


def test_local_excision_is_not_cis() -> None:
    ft = _FullText(["כריתה מקומית של גידול שפיר בעור"])
    assert ft.holds("Carcinoma in Situ", False, "good", strict=True) is None


# ---------- tier & synonym guardrails (client, 2026-12-26, #21 Harel 462) ----------
_DIRECT_200 = ("7.3. ניתוח או טיפול מחליף ניתוח שאינו נובע מצורך רפואי ונועד למטרות אסתטיקה, קוסמטיקה או תיקון קוצר ראיה, "
               "למעט הניתוחים הבאים: 7.3.1. ניתוח שיקום השד לאחר כריתת שד; 7.3.2. ניתוח בריאטרי למבוטח עם יחס BMI מעל36 "
               "הסובל בנוסף מבעיות של סכרת או לחץ דם או מבוטח עם יחס BMI גבוה מ- 40. "
               "7.7. מקרה ביטוח שארע באופן ישיר עקב פעילות מלחמתית או פעולת איבה או עקב פעילות בעלת אופי צבאי;")


def test_bariatric_carve_out_is_held() -> None:
    # "ניתוח לקיצור קיבה" (Harel 462 §4.3.2) = "ניתוח בריאטרי" (Direct 200/01 §7.3.2): a carve-out, beside "למעט".
    ft = _FullText(["", "", "", _DIRECT_200])
    assert ft.carve_out("ניתוח קיצור קיבה עם BMI מעל 36 עם סכרת או לחץ דם מכוסה") == (4, True)
    assert ft.carve_out("ניתוח קיצור קיבה עם BMI מעל 40 מכוסה") == (4, True)
    # Migdal 2356 §8.3.2 writes BMI 30: a point naming 40 is only a mention there
    migdal = _FullText(["ניתוח בריאטרי למבוטח עם יחס BMI מעל36 ... או למבוטח עם יחס BMI גבוה מ- 30"])
    assert migdal.carve_out("ניתוח קיצור קיבה עם BMI מעל 40 מכוסה") == (1, False)
    assert _FullText(["ניתוח שיקום השד לאחר כריתת שד"]).carve_out("ניתוח קיצור קיבה עם BMI מעל 40") is None


def test_security_body_service_is_military_activity() -> None:
    # Harel 462 §4.7 "שירות המבוטח בגוף ביטחוני או משטרתי" = Ayalon / Clal / AIG "פעילות (ישירה) בעלת אופי צבאי".
    ft = _FullText([_DIRECT_200])
    assert ft.holds("חריג שירות בגוף ביטחוני או משטרתי", True, "bad") == 1
    # the administrative notice "בעת שירות צבאי ... כפוף להנחיות הצבא" is no military exclusion
    clal = _FullText(["ניצול הזכויות כפוף, בעת שירות צבאי (סדיר, מילואים או קבע), להוראות ולהנחיות של הצבא"])
    assert clal.holds("חריג שירות בגוף ביטחוני או משטרתי", True, "bad") is None


# ---------- global guardrails (client, 2026-12-27, #47 AIG Extra Care) ----------
def test_self_harm_synonyms_are_held() -> None:
    # Harel §8.5 / Phoenix §4.3.5 "איבוד לדעת" opposite AIG's "התאבדות": never "✓ אין חריג כזה".
    ft = _FullText(["החברה לא תשלם בגין מקרה ביטוח שנגרם עקב איבוד לדעת או ניסיון לכך"])
    assert ft.holds("התאבדות או ניסיון התאבדות", False, "bad") == 1
    assert _FullText(["איבוד דעת"]).holds("פגיעה עצמית מכוונת והתאבדות", False, "bad") == 1


def test_after_end_of_period_is_held() -> None:
    # Harel §8.10 "לפני מועד תחילת תקופת הביטוח, או לאחר תום תקופת הביטוח".
    ft = _FullText(["מקרה ביטוח שאירע לפני מועד תחילת תקופת הביטוח, או לאחר תום תקופת הביטוח"])
    assert ft.holds("מקרה לאחר תום תקופת הביטוח", False, "bad") == 1


def test_recurrent_cancer_concept_is_held() -> None:
    # Hachshara 178 §1.4: "סרטן שני" after 60 months = AIG "סרטן חוזר".
    ft = _FullText(["", "1.4 גידול ממאיר נוסף שאובחן לאחר 60 חודשים מהאבחנה הראשונה"])
    assert ft.good_concept("סרטן חוזר אחרי 5 שנים") == 2
    # inside an exclusion section it is no cover
    exc = _FullText(["מקרה הביטוח אינו כולל: סרטן חוזר"])
    assert exc.good_concept("סרטן חוזר אחרי 5 שנים") is None


def test_named_bundle_part_is_held() -> None:
    # Menorah 903 "מקרה ביטוח מיוחד: ... צנתור כלילי טיפולי" opposite AIG §22 "צנתור כלילי טיפולי".
    ft = _FullText(["22. צנתור כלילי טיפולי - ביצוע צנתור לפתיחת חסימה בעורק כלילי"])
    assert ft.bundle_part("מקרה ביטוח מיוחד: מפרצת מוחית, צנתור כלילי טיפולי", False) == 1
    assert ft.bundle_part("צנתור כלילי טיפולי", False) is None
