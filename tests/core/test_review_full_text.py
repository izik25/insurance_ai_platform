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
