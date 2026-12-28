"""Client 2026-12-28 round 3 (#11 Direct 92/01 d15): the partial tag only on a disclosure-only PDF, and a deductible sent to
the policy schedule is unknown (never "קיימת השתתפות", never green opposite it)."""
import re
import sys
from pathlib import Path

from core.questions.evidence_page import disclosure_pages, is_disclosure_page
from core.questions.validation import (SCHEDULE_DEDUCTIBLE, apply_global_guardrails, deductible_in_schedule,
                                       fix_schedule_deductible)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from qa_all_48 import _POLICY_HEAD  # noqa: E402


def test_schedule_deductible_is_detected() -> None:
    assert deductible_in_schedule("השתתפות עצמית: כמפורט בדף פרטי הביטוח")
    assert deductible_in_schedule("קיימת השתתפות עצמית כפי שמפורט בדף פרטי הביטוח (לא פורט סכום).")
    assert deductible_in_schedule("ההשתתפות העצמית תהיה כמפורט במפרט הפוליסה")


def test_a_stated_amount_or_none_is_no_schedule_deductible() -> None:
    assert not deductible_in_schedule("השתתפות עצמית 3,000 ₪ כמפורט בדף פרטי הביטוח")
    assert not deductible_in_schedule("השתתפות עצמית של 10% כמפורט בדף פרטי הפוליסה")
    assert not deductible_in_schedule("אין השתתפות עצמית, כמפורט בדף פרטי הביטוח")
    assert not deductible_in_schedule("השתתפות עצמית: 300 ₪ למרשם")


def test_schedule_deductible_gets_the_neutral_wording() -> None:
    once = fix_schedule_deductible("קיימת השתתפות עצמית כפי שמפורט בדף פרטי הביטוח.")
    assert once == SCHEDULE_DEDUCTIBLE + "."
    assert fix_schedule_deductible(once) == once
    assert "קיימת" not in once
    assert fix_schedule_deductible("השתתפות עצמית 1,500 ₪") == "השתתפות עצמית 1,500 ₪"


def test_guardrail_applies_only_to_the_deductible_question() -> None:
    text = "קיימת השתתפות עצמית כפי שמפורט בדף פרטי הביטוח."
    assert apply_global_guardrails("base.deductible_exists", text, "").startswith(SCHEDULE_DEDUCTIBLE)
    assert "קיימת השתתפות" in apply_global_guardrails("base.exclusions", text, "")


def test_policy_cover_table_heading_is_a_disclosure_summary() -> None:
    assert is_disclosure_page("ריכוז הכיסויים ומאפייניהם בפוליסה")
    assert is_disclosure_page("פירוט הכיסויים בפוליסה")
    assert not is_disclosure_page("3. חבות החברה\nבקרות מקרה ביטוח תשפה החברה את המבוטח")
    assert disclosure_pages(["גילוי נאות", "ריכוז תנאים", "פרק א: הגדרות"]) >= {1, 2}


def test_policy_chapter_heading_marks_full_terms() -> None:
    assert _POLICY_HEAD.search(re.sub(r"\s+", " ", "8. חריגים כלליים לחבות החברה"))
    assert not _POLICY_HEAD.search("תמצית תנאי הביטוח – חריגים: ראה סעיף 8")


def test_summary_point_of_a_schedule_deductible_is_neutral() -> None:
    from export_review_data import _guard_side  # noqa: PLC0415
    d = {"qa": {"base.deductible_exists": ["FOUND", SCHEDULE_DEDUCTIBLE + ".", "", 1]}}
    text, sh = _guard_side("קיימת השתתפות עצמית", None, "השתתפות עצמית", d)
    assert text == SCHEDULE_DEDUCTIBLE + "." and sh == {"pts": [SCHEDULE_DEDUCTIBLE]}
    assert _guard_side("אין השתתפות עצמית", None, "השתתפות עצמית", d)[0] == "אין השתתפות עצמית"
    assert _guard_side("קיימת השתתפות עצמית", None, "החזר השתתפות עצמית", d)[0] == "קיימת השתתפות עצמית"
    other = {"qa": {"base.deductible_exists": ["FOUND", "השתתפות עצמית 5,000 ₪", "", 1]}}
    assert _guard_side("קיימת השתתפות עצמית", None, "השתתפות עצמית", other)[0] == "קיימת השתתפות עצמית"
