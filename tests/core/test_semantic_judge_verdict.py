from __future__ import annotations

import pytest

from core.matching.semantic_judge import JudgeVerdict


@pytest.mark.parametrize(
    ("event", "payment", "expected"),
    [
        ("same", "same", "same_coverage"),
        ("narrower_in_b", "same", "different_coverage"),
        ("narrower_in_a", "same", "different_coverage"),
        ("different", "same", "different_coverage"),
        ("same", "different", "different_coverage"),
        ("same", "unclear", "uncertain"),
        ("unclear", "same", "uncertain"),
    ],
)
def test_verdict_is_derived_from_core_axes(event: str, payment: str, expected: str) -> None:
    verdict = JudgeVerdict.model_validate_json(
        '{"core_insured_event": "%s", "core_payment_mechanism": "%s", '
        '"reasoning": "r", "material_differences": []}' % (event, payment)
    )
    assert verdict.verdict == expected


def test_model_supplied_verdict_is_overridden() -> None:
    """Term differences (ages, periods) must never turn into a verdict on
    their own - only the two core axes decide."""
    verdict = JudgeVerdict(
        core_insured_event="same",
        core_payment_mechanism="same",
        verdict="different_coverage",
        reasoning="גיל סיום שונה",
    )
    assert verdict.verdict == "same_coverage"


def test_vague_material_differences_are_dropped() -> None:
    from core.matching.semantic_judge import JudgeVerdict

    verdict = JudgeVerdict(
        core_insured_event="same",
        core_payment_mechanism="same",
        reasoning="r",
        material_differences=[
            {"topic": "חריגים", "document_a": "רשימה מפורטת", "document_b": "רשימה דומה, אך ייתכנו הבדלים דקים בניסוח"},
            {"topic": "גיל סיום", "document_a": "85", "document_b": "75"},
        ],
    )
    assert [d.topic for d in verdict.material_differences] == ["גיל סיום"]


def test_hedged_and_mutually_speculative_differences_are_dropped() -> None:
    from core.matching.semantic_judge import is_vague_difference

    assert is_vague_difference("נדרש רופא מומחה, אך לא צוין במפורש שהרופא מישראל.", "נדרש רופא מומחה בישראל.")
    assert is_vague_difference("ייתכנו מקרים בהם לא יוחרג", "לא פורטו מקרים, פרט לאפשרות פרשנות")
    assert not is_vague_difference("לא מוזכר בנספח (ייתכן מגבלה כללית)", "הכיסוי מסתיים בגיל 75")
    assert not is_vague_difference("85", "75")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ב-B נדרשת גם תקופת הישרדות", "אצל הראל נדרשת גם תקופת הישרדות"),
        ("בעוד שב-A אין", "בעוד שאצל כלל אין"),
        ("(ב-B 14 יום), וב-A לא", "(אצל הראל 14 יום), ואצל כלל לא"),
        ("במסמך A הכיסוי רחב", "בנספח כלל הכיסוי רחב"),
        ("בניגוד ל-B", "בניגוד להראל"),
        # real text that only looks like a side label stays as is
        ("צהבת B ומסלול A", "צהבת B ומסלול A"),
        ("HbA1c", "HbA1c"),
    ],
)
def test_name_sides_rewrites_only_side_labels(text: str, expected: str) -> None:
    from core.matching.semantic_judge import name_sides

    assert name_sides(text, "כלל", "הראל") == expected


def test_name_sides_latin_company_keeps_hyphen() -> None:
    from core.matching.semantic_judge import name_sides

    assert name_sides("בניגוד ל-A", "AIG", "הראל") == "בניגוד ל-AIG"


def test_negative_aside_in_summary_is_dropped() -> None:
    # Review round 2: "(לא סרטן מוקדם)" read as "early cancer is not covered".
    from core.matching.semantic_judge import drop_negative_asides

    text = "האירוע העיקרי הוא גילוי מחלת סרטן ממארת (לא סרטן מוקדם), לפי הגדרה דומה."
    assert drop_negative_asides(text) == "האירוע העיקרי הוא גילוי מחלת סרטן ממארת, לפי הגדרה דומה."
    kept = "תקופת הישרדות (14 יום) בשניהם."
    assert drop_negative_asides(kept) == kept


def test_guessed_and_definition_differences_are_dropped() -> None:
    # Review round 2: hedged sides and "definitions" topics.
    from core.matching.semantic_judge import JudgeVerdict

    verdict = JudgeVerdict(
        core_insured_event="same",
        core_payment_mechanism="same",
        reasoning="r",
        material_differences=[
            {"topic": "השתתפות עצמית", "document_a": "ייתכן שתהיה השתתפות עצמית כמפורט בדף פרטי הביטוח.", "document_b": "אין"},
            {"topic": "הגדרות טכניות ותנאים מהותיים", "document_a": "יש", "document_b": "אין"},
            {"topic": "גיל סיום", "document_a": "לא מוזכר בנספח (ייתכן מגבלה כללית)", "document_b": "75"},
        ],
    )
    assert [(d.topic, d.document_a) for d in verdict.material_differences] == [("גיל סיום", "לא מוזכר בנספח")]


def test_admin_topics_and_false_frequency_claims_are_dropped() -> None:
    from core.matching.semantic_judge import JudgeVerdict, drop_false_frequency_claims

    verdict = JudgeVerdict(
        core_insured_event="same",
        core_payment_mechanism="same",
        reasoning="r",
        material_differences=[
            {"topic": "תנאי חידוש והפסקת כיסוי", "document_a": "לא מוזכר", "document_b": "דו-שנתית"},
            {"topic": "סרטן מוקדם – מספר הפעמים", "document_a": "לא מוזכרת מגבלה על מספר הפעמים", "document_b": "פעם אחת"},
        ],
    )
    assert [d.topic for d in verdict.material_differences] == ["סרטן מוקדם – מספר הפעמים"]
    kept = drop_false_frequency_claims(verdict.material_differences, "פיצוי חד-פעמי של 15%", "")
    assert kept == []
    assert len(drop_false_frequency_claims(verdict.material_differences, "15% מסכום הביטוח", "")) == 1


def test_not_explicit_in_summary_becomes_not_mentioned() -> None:
    from core.matching.semantic_judge import drop_negative_asides

    assert drop_negative_asides("גיל הסיום (75 באיילון, לא צוין במפורש במגדל)") == "גיל הסיום (75 באיילון, לא מוזכר במגדל)"


def test_network_restriction_alone_is_not_a_narrower_event() -> None:
    from core.matching.semantic_judge import JudgeVerdict

    network = JudgeVerdict(
        core_insured_event="narrower_in_a", core_payment_mechanism="same",
        reasoning="אצל מגדל הכיסוי מוגבל לניתוחים אצל נותני שירות שבהסכם, בעוד אצל AIG אין מגבלה כזו.",
    )
    assert network.verdict == "same_coverage"
    closed_list = JudgeVerdict(
        core_insured_event="narrower_in_a", core_payment_mechanism="same",
        reasoning="אצל איילון רק ניתוחים מתוך רשימה סגורה, ואצל כלל כל ניתוח אצל נותני שירות שבהסכם.",
    )
    assert closed_list.verdict == "different_coverage"


def test_closed_organ_list_named_in_reasoning_is_narrower() -> None:
    from core.matching.semantic_judge import JudgeVerdict

    v = JudgeVerdict(
        core_insured_event="same", core_payment_mechanism="same",
        reasoning="ההבדלים העיקריים: במנורה רשימת האיברים להשתלה היא סגורה (לב, ריאות, כבד, כליה).",
    )
    assert v.verdict == "different_coverage"
    ci = JudgeVerdict(
        core_insured_event="same", core_payment_mechanism="same",
        reasoning="בשני הנספחים רשימה סגורה של מחלות קשות.",
    )
    assert ci.verdict == "same_coverage"
