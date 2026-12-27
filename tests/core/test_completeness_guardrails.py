"""Client 2026-12-27 (#22 / #23 / #29 / #34 / #38): BCC with SCC, inferred "ללא הגבלת זמן", disclosure citations, list completeness."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from core.questions.evidence_page import disclosure_pages, off_disclosure_page  # noqa: E402
from core.questions.validation import (  # noqa: E402
    UNLIMITED_NOTE,
    document_ties_spread_to_bcc,
    fix_bcc_spread,
    fix_unlimited_preexisting,
    preexisting_duration_unstated,
)

PDF_SEPARATE = ("3. מחלות עור מסוג: Hyperkeratosis ו- Basal Cell Carcinoma; 3.2 מחלות עור מסוג Squamous Cell Carcinoma אלא אם כן "
                "התפשטו לאיברים אחרים.")
PDF_VISUAL = "מחלות עור מסוג: .3 ;Basal Cell Carcinoma- וHyperkeratosis .1 אלא אם כן התפשטוSquamous Cell Carcinoma מחלות עור מסוג .2"


def test_joined_bcc_scc_is_split():
    for t in ("מחלות עור מסוג Basal Cell Carcinoma ו-Squamous Cell Carcinoma אלא אם התפשטו לאיברים אחרים",
              "Basal Cell Carcinoma/Squamous Cell Carcinoma ללא התפשטות",
              "Hyperkeratosis, Basal Cell Carcinoma, Squamous Cell Carcinoma מוחרגים אלא אם התפשטו"):
        out = fix_bcc_spread(t, PDF_SEPARATE)
        bcc, scc = out.split(";", 1)
        assert "Basal" in bcc and "התפשט" not in bcc
        assert "Squamous" in scc and "התפשט" in scc


def test_separate_items_untouched_and_visual_order_not_a_tie():
    t = "מחלות עור מסוג Basal Cell וHyperkeratosis, מחלות עור מסוג Squamous Cell אלא אם כן התפשטו"
    assert fix_bcc_spread(t, PDF_SEPARATE) == t
    assert not document_ties_spread_to_bcc(PDF_VISUAL)  # Clal 2909 / 2670, AIG, Ayalon 1346 read backwards


def test_unlimited_preexisting_only_where_the_pdf_defers():
    defers = 'סעיף 20 ("חריג מצב רפואי קודם") המופיע בתנאים הכלליים לתוכנית ביטוח בריאות חלים גם על תוכנית זו'
    own = "טיפול הנדרש עקב מצב בריאות שהיה קיים בעת הוצאת הפוליסה ו/או מצב רפואי שהוחרג במפורש בדף הרשימה."
    assert preexisting_duration_unstated(defers) and not preexisting_duration_unstated(own)
    assert fix_unlimited_preexisting("קיים חריג ללא הגבלת זמן", defers, True) == f"קיים חריג, {UNLIMITED_NOTE}"
    assert fix_unlimited_preexisting("החריג אינו מוגבל לתקופה אלא חל ללא הגבלת זמן.", defers, True) == f"{UNLIMITED_NOTE}."
    assert fix_unlimited_preexisting("חריג מצב רפואי קודם ללא הגבלת זמן", own, True) == "חריג מצב רפואי קודם ללא הגבלת זמן"
    # another subject in a mixed text is left alone
    assert fix_unlimited_preexisting("פיצוי ללא הגבלת זמן", defers) == "פיצוי ללא הגבלת זמן"


def test_disclosure_citation_moves_to_the_clause_page():
    pages = ["1. מבוא פוליסה המעניקה פיצוי", "2. מקרה הביטוח 2.1 מחלה קשה", "תמצית תנאי הביטוח - גילוי נאות לוח 1"]
    assert disclosure_pages(pages) == {3}
    assert off_disclosure_page([3, 2], pages) == 2
    assert off_disclosure_page([3], pages) is None


def test_missing_exclusion_family_and_event_list():
    import export_review_data as E
    pdf = ("5. חריגים החברה לא תחויב על פי פוליסה זו בגין מקרה ביטוח הנובע מאחד הגורמים הבאים: 5.8 . טיסה בכלי טייס כלשהו. "
           "5.9 . ניסיון התאבדות ו/או פגיעה עצמית מכוונת בין שהמבוטח היה שפוי בעת האירוע.ובין אם לאו 5.10 . פעילות ספורטיבית מקצוענית")
    d = {"cat": "health.critical_illness.general", "qa": {"base.exclusions": ["FOUND", "החריגים כוללים: טיסות מסוימות.", pdf, 14]},
         "qs": {"base.exclusions": {"pts": ["טיסות מסוימות"]}}}
    miss = E.missing_exclusions(d, pdf, [pdf])
    assert [m[0] for m in miss] == ["suicide"] and miss[0][1].startswith("ניסיון התאבדות") and miss[0][2] == "5.9"
    assert E._held("דום לב עם השתלת דפיברילטור", ["דום לב עם דפיברילטור"])
    assert not E._held("ניוון שרירים Limb Girdle", ["ניוון שרירים ALS"])
    assert not E._held("עמילואידוזיס ראשונית", ["תשישות נפש"])
