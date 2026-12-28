"""Round 2 of the PDF-grounding gate (client, 2026-12-28): generic exclusion families, cosmetic / military synonyms and sub-clause
matching before "לא מפורט בנספח"."""
import sys
from pathlib import Path

from core.matching.strict_words import abroad, clause_page, distinctive

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from export_review_data import _FullText, _TRANSPLANT_ITEM, bare_transplant, excl_family, exclusion_spans  # noqa: E402

D22 = ("סרטני עור למיניהם, למעט מלנומה ממארת בעומק של יותר מ-0.75 מ\"מ; גידולים או תופעות טרום סרטניות; סרטן מקומי (in situ) של "
       "צוואר הרחם; גידולים המופיעים בנוכחות הכשל החיסוני הנרכש (איידס)")


def test_generic_skin_exclusion_holds_its_members() -> None:
    # #18 Hachshara 49 §3ב p.1
    for line in ("Basal Cell Carcinoma", "Squamous Cell Carcinoma", "Hyperkeratosis", "מלנומה בעובי פחות מ-1.0 מ\"מ",
                 "T-cell lymphoma של העור", "סרקומת קפושי", "CIN1"):
        assert excl_family(line, [D22]), line


def test_member_exclusion_does_not_hold_the_family() -> None:
    # one way only: an appendix that excludes BCC alone holds no "סרטני עור למיניהם"
    assert excl_family("Squamous Cell Carcinoma", ["Basal Cell Carcinoma"]) is None
    assert excl_family("ניתוחי לב", [D22]) is None


def test_cosmetic_and_military_synonyms() -> None:
    # #39 Phoenix 191 §9 / §9.4.3, #1 Ayalon Mimonit §11ו
    ft = _FullText(["החברה לא תשלם בגין ניתוחים ו/או טיפולים קוסמטיים", "פעולה מלחמתית, צבאית או משטרתית"])
    assert ft.holds("ניתוחי יופי או אסתטיקה", False, "bad") == 1
    ft = _FullText(["החברה לא תהיה אחראית למקרה ביטוח שנגרם בעת שירותו של המבוטח בצה\"ל"])
    assert ft.holds("פעילות צבאית / שירות בצה\"ל", False, "bad") == 1


def test_one_sub_clause_holds_a_long_line() -> None:
    # #24 Harel 512 §4.2.2: the words stand in one sub-clause, past the word window
    pages = ["", "", "4.2.2 הערכה רפואית או תפקודית לפני ביצוע השתלה או טיפול מיוחד מחוץ לישראל לרבות טיסות הלוך ושוב למבוטח "
                     "ולמלווה אחד; 4.2.3 טיפולים רפואיים בחו\"ל"]
    dw = distinctive(abroad("טיסות להערכה בחו\"ל"))
    assert clause_page(pages, dw, exclusion_spans) == 3
    # a cover clause with a negation word is no cover
    assert clause_page(["החברה לא תשלם טיסות להערכה מחוץ לישראל"], dw, exclusion_spans) is None


def test_transplant_item_is_the_transplant_exclusion() -> None:
    # #42 Ayalon 1330 §5.4 "השתלה" against "השתלת איברים"
    assert _TRANSPLANT_ITEM.search("השתלת איברים")


def test_military_typo_in_the_pdf() -> None:
    # Menorah 709 §8.8 / Migdal 2350 §5.2 print "פעילות ישירה בעלת אופן צבאי"
    ft = _FullText(["מקרה ביטוח שאירע באופן ישיר עקב פעילות ישירה בעלת אופן צבאי"])
    assert ft.holds("שירות בצה\"ל עם זכאות ממשלתית", False, "bad") == 1


def test_a_denied_exclusion_names_nothing() -> None:
    # Direct 216/02: "אין חריג מפורש ... לפגיעה בשירות צבאי" is no military exclusion (QA check 20)
    from qa_grounding import _DENIAL  # noqa: PLC0415
    assert _DENIAL.search("אין חריג מפורש לתאונת דרכים, או לפגיעה בשירות צבאי שבגינה קיימת זכאות ממשלתית")
    assert not _DENIAL.search("חריג שירות צבאי פעיל")


def test_transplant_by_the_regulator_definition() -> None:
    # "השתלה כהגדרת הפיקוח" is the transplant exclusion; d35 §5.5 "השתלת איברים" sits on p.4, its chapter heading on p.3
    assert _TRANSPLANT_ITEM.search("השתלה כהגדרת הפיקוח")
    assert clause_page(["", "5.5 השתלת איברים; לעניין זה"], ["השתלת", "איברים"], exclusion_spans, "any") == 2


def test_a_transplant_restriction_is_no_bare_exclusion() -> None:
    # Clal 2909 / Phoenix 5282 cover transplants: their cover clause is no "השתלה רק לפי חוק השתלת איברים"
    assert bare_transplant("השתלת איברים, מח עצם מתורם, לב מלאכותי")
    assert not bare_transplant("השתלה רק לפי חוק השתלת איברים")
    assert not bare_transplant("תנאים מיוחדים לאישור השתלת איברים")


def test_qualifiers_are_soft_generic() -> None:
    # "בהסדר" / "כלול" / "אירוע" drop only while two other words say which line it is
    assert distinctive("שכר מנתח בהסדר") == ["שכר", "מנתח"]
    assert "אירוע" in distinctive("אירוע רפואי חמור")
