"""Client 2026-12-28 round 4: a survival period is never labeled "אכשרה" / "המתנה" (#6 Clal 2909 d10 "אכשרה: 14 ימים", #7 Clal 2670
"המתנה לאחר גילוי"), and a pair summary never says a schedule-deductible appendix "has" a deductible (#11 Direct 92/01 vs Clal 4055 /
Hachshara 536)."""
import sys
from pathlib import Path

from core.questions.validation import fix_survival_label, fix_survival_nums, survival_only_days

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from export_review_data import SCHED_SUMMARY, sched_summary_fix  # noqa: E402

D10 = {"base.survival_period_details": ["FOUND", "תקופת ההישרדות היא 14 יום לאחר גילוי המחלה הקשה."],
       "base.qualifying_period_details": ["FOUND", "90 ימים מיום תחילת הביטוח."]}


def test_survival_days_exclude_the_qualifying_figures() -> None:
    assert survival_only_days(D10) == {14}
    same = {**D10, "base.qualifying_period_details": ["FOUND", "14 ימים"]}
    assert survival_only_days(same) == set()


def test_a_survival_figure_labeled_qualifying_is_relabeled() -> None:
    assert fix_survival_label("אכשרה: 14 ימים", {14}) == "הישרדות: 14 ימים"
    assert fix_survival_label("תקופת האכשרה היא 14 יום", {14}) == "תקופת ההישרדות היא 14 יום"
    assert fix_survival_label("ההמתנה: 14 יום", {14}) == "ההישרדות: 14 יום"
    # the qualifying period's own figure, and a sentence that names both periods, stay
    assert fix_survival_label("אכשרה 90 ימים", {14}) == "אכשרה 90 ימים"
    ok = "לאחר תום תקופת האכשרה, ובתנאי שהמבוטח לא נפטר במשך 14 יום"
    assert fix_survival_label(ok, {14}) == ok


def test_figure_chips_get_the_survival_label() -> None:
    nums = [{"l": "אכשרה", "v": 14, "u": "ימים"}, {"l": "המתנה לאחר גילוי", "v": 14, "u": "ימים"}, {"l": "אכשרה", "v": 90, "u": "ימים"}]
    assert [n["l"] for n in fix_survival_nums(nums, {14})] == ["הישרדות", "הישרדות לאחר גילוי", "אכשרה"]


S, CLAL, HACH, HAREL, AIG = ({"co": "ביטוח ישיר"}, {"co": "כלל"}, {"co": "הכשרה"}, {"co": "הראל"}, {"co": "AIG"})


def test_summary_claims_of_the_schedule_appendix_are_rewritten() -> None:
    t = "ההבדלים העיקריים: בכלל אין השתתפות עצמית לניתוחים, בעוד שבביטוח ישיר קיימת השתתפות עצמית;"
    assert sched_summary_fix(t, S, CLAL) == f"ההבדלים העיקריים: בכלל אין השתתפות עצמית לניתוחים, בעוד שבביטוח ישיר {SCHED_SUMMARY};"
    t = "ההבדלים העיקריים: בישיר קיימת השתתפות עצמית (כמפורט בדף פרטי הביטוח) ובכיסוי של הכשרה אין השתתפות עצמית כלל;"
    assert "קיימת" not in sched_summary_fix(t, S, HACH) and "הכשרה אין השתתפות" in sched_summary_fix(t, S, HACH)
    t = "ב-AIG אין השתתפות עצמית ובביטוח ישיר יש, בביטוח ישיר יש כיסוי לאשפוז."
    assert sched_summary_fix(t, S, AIG) == f"ב-AIG אין השתתפות עצמית ובביטוח ישיר {SCHED_SUMMARY}, בביטוח ישיר יש כיסוי לאשפוז."
    both = sched_summary_fix("בשני הנספחים קיימת השתתפות עצמית, אך גובהה שונה.", S, HAREL)
    assert both.startswith("בהראל קיימת השתתפות עצמית;") and "גובהה" not in both


def test_the_other_company_keeps_its_own_deductible() -> None:
    t = "בהכשרה קיימת השתתפות עצמית של 5,000 ₪."
    assert sched_summary_fix(t, S, HACH) == t
    assert sched_summary_fix("בישיר קיימת השתתפות עצמית", S, HACH, point=True) == "ביטוח ישיר: ההשתתפות העצמית כמפורט בדף פרטי הביטוח"
    assert sched_summary_fix("בהכשרה אין השתתפות עצמית", S, HACH, point=True) == "בהכשרה אין השתתפות עצמית"
