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


def test_network_restriction_other_wordings_are_not_a_narrower_event() -> None:
    """Harel Upgrade Extra vs AIG/Ayalon/Direct surgery (2026-12-11)."""
    from core.matching.semantic_judge import JudgeVerdict

    for reasoning in (
        "אצל הראל הכיסוי מוגבל לניתוחים וטיפולים שבוצעו אצל רופא או מוסד רפואי שיש למבטח עמו הסדר.",
        "אצל הראל הכיסוי מוגבל רק לניתוחים אצל רופא או מוסד רפואי שיש עמו הסדר עם החברה.",
        "אצל הראל הכיסוי מוגבל לרופאים ומוסדות שבהסדר בלבד.",
    ):
        v = JudgeVerdict(core_insured_event="narrower_in_b", core_payment_mechanism="same", reasoning=reasoning)
        assert v.verdict == "same_coverage", reasoning


def test_also_covering_israel_is_a_difference_not_a_narrower_event() -> None:
    """User decision 2026-12-11: Phoenix 191 vs the uniform abroad-only policies."""
    from core.matching.semantic_judge import JudgeVerdict

    wider = JudgeVerdict(
        core_insured_event="narrower_in_b", core_payment_mechanism="same",
        reasoning="במגדל האירוע הוא השתלה מחוץ לישראל, בעוד שבהפניקס האירוע הוא השתלה בישראל או בחו\"ל.",
    )
    assert wider.verdict == "same_coverage"
    closed = JudgeVerdict(
        core_insured_event="narrower_in_b", core_payment_mechanism="same",
        reasoning="אצל מנורה השתלת איברים בחו\"ל בלבד (רשימה סגורה של איברים), אצל הפניקס השתלה בישראל או בחו\"ל.",
    )
    assert closed.verdict == "different_coverage"


def test_capped_consultations_are_not_a_population_limit() -> None:
    """Harel 462 vs Direct 200/01 (2026-12-11): 'התייעצויות מוגבלות בתקרה'."""
    from core.matching.semantic_judge import JudgeVerdict

    v = JudgeVerdict(
        core_insured_event="narrower_in_a", core_payment_mechanism="same",
        reasoning="אצל הראל הכיסוי מוגבל רק לניתוחים אצל רופא או מוסד רפואי שיש עמו הסדר. "
        "בשני הנספחים יש גם כיסוי להתייעצויות מוגבלות בתקרה.",
    )
    assert v.verdict == "same_coverage"
    population = JudgeVerdict(
        core_insured_event="narrower_in_a", core_payment_mechanism="same",
        reasoning="הכיסוי מיועד לאנשים עם מוגבלות בלבד, אצל נותני שירות שבהסכם.",
    )
    assert population.verdict == "different_coverage"


def test_also_covering_special_treatment_abroad_is_a_difference() -> None:
    """AIG Medicare vs Menorah 704 (2026-12-11), like the 7 identical uniform policies."""
    from core.matching.semantic_judge import JudgeVerdict

    v = JudgeVerdict(
        core_insured_event="narrower_in_a", core_payment_mechanism="same",
        reasoning="אצל AIG הכיסוי מוגבל לניתוחים, טיפולים מחליפי ניתוח והשתלות, בעוד שמנורה מכסה גם "
        "טיפולים מיוחדים מחוץ לישראל בתנאים מסוימים.",
    )
    assert v.verdict == "same_coverage"


def test_surgery_list_limit_without_the_word_closed_is_narrower() -> None:
    from core.matching.semantic_judge import JudgeVerdict

    v = JudgeVerdict(
        core_insured_event="same", core_payment_mechanism="same",
        reasoning="באיילון הכיסוי מוגבל לניתוחים הכלולים ברשימת הניתוחים של החברה, ובהפניקס הכיסוי כולל כל ניתוח.",
    )
    assert v.verdict == "different_coverage"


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


def test_suicide_exclusion_shown_as_qualifying_period_is_dropped() -> None:
    from core.matching.semantic_judge import is_vague_difference

    # Direct 62/03 vs Menorah 689 (client review round 3).
    assert is_vague_difference(
        "קיימת תקופת אכשרה של שנה אחת לעניין התאבדות בלבד.",
        "לא מוזכרת תקופת אכשרה.",
        "תקופת אכשרה",
    )
    assert is_vague_difference("שנה", "לא מוזכר", "תקופת אכשרה לחריג התאבדות")
    # A real qualifying period against "none, only a suicide exclusion" stays.
    assert not is_vague_difference(
        "30 חודשים מתחילת הביטוח.", "אין תקופת אכשרה; רק חריג התאבדות בשנה הראשונה.", "תקופת אכשרה"
    )


def test_clause_shared_by_both_sides_is_not_a_difference() -> None:
    # Direct 62/03 vs Harel 481 (client review round 3): the suicide
    # exclusion is in both - only Harel's extra exclusion is a difference;
    # round 4: the shared one is still named, as shared, on each side.
    v = JudgeVerdict(
        core_insured_event="same", core_payment_mechanism="same", reasoning="x",
        material_differences=[
            {"topic": "חריגים", "document_a": "יש חריג: התאבדות בשנה הראשונה לביטוח.",
             "document_b": "יש חריג: התאבדות בשנה הראשונה לביטוח, וכן מקרה שבו מוטב גרם במתכוון למוות."},
            {"topic": "חריגים", "document_a": "התאבדות בשנה הראשונה.", "document_b": "התאבדות בשנה הראשונה."},
            {"topic": "סרטן מוקדם", "document_a": "15% מסכום הביטוח, ועד 50,000 ₪",
             "document_b": "15% מסכום הביטוח, בלי תקרה בשקלים"},
        ],
    )
    assert [(d.document_a, d.document_b) for d in v.material_differences] == [
        ("אין חריג נוסף בנספח. חריג משותף לשני הנספחים: התאבדות בשנה הראשונה לביטוח.",
         "יש חריג: מקרה שבו מוטב גרם במתכוון למוות. חריג משותף לשני הנספחים: התאבדות בשנה הראשונה לביטוח."),
        ("15% מסכום הביטוח, ועד 50,000 ₪", "15% מסכום הביטוח, בלי תקרה בשקלים"),
    ]


def test_limitation_shared_by_both_sides_is_kept() -> None:
    # Client (round 3): limitations like debt set-off matter even when both
    # appendices have them - a "סייגים" row keeps its shared items.
    from core.matching.semantic_judge import drop_shared_clauses, is_near_identical_list_row

    a = "החברה רשאית לנכות חוב לפוליסה מתגמולי הביטוח."
    b = "החברה רשאית לנכות חוב לפוליסה מתגמולי הביטוח. התיישנות תביעה – 5 שנים."
    assert drop_shared_clauses(a, b, "סייגים") == (a, b)
    assert drop_shared_clauses(a, b, "חריגים וסייגים") == (a, b)
    assert not is_near_identical_list_row(a, a + " ", "סייגים")


def test_item_on_both_sides_with_opposite_meaning_is_kept() -> None:
    from core.matching.semantic_judge import drop_shared_clauses

    a = "מוחרגים: ביקוע גרעיני, נשק לא קונבנציונלי או זיהום רדיואקטיבי; לא הוזכר רשלנות רפואית."
    b = "מוחרגים: רשלנות רפואית; לא הוזכר ביקוע גרעיני, נשק לא קונבנציונלי או זיהום רדיואקטיבי."
    assert drop_shared_clauses(a, b, "חריגים") == (a, b)


def test_same_exclusion_worded_differently_is_not_a_difference() -> None:
    from core.matching.semantic_judge import drop_shared_clauses, is_near_identical_list_row

    # Harel 481 vs Menorah 689 (round 3).
    assert is_near_identical_list_row(
        "יש חריג: מוות עקב התאבדות, אם התרחש בתוך שנה מיום תחילת הביטוח או מיום חידוש הפוליסה (לפי המאוחר).",
        "יש חריג: התאבדות תוך שנה מיום תחילת הביטוח או מיום חידוש הפוליסה לאחר שבוטלה, לפי המאוחר.",
        "חריגים",
    )
    # Direct 62/03 vs Migdal: a real difference in the same exclusion stays.
    assert not is_near_identical_list_row(
        "החריג הוא התאבדות של המבוטח בשנת הביטוח הראשונה, בין אם היה שפוי בדעתו ובין אם לאו.",
        "החריג הוא התאבדות בתוך שנה מיום כריתת החוזה או חידוש הפוליסה; בהגדלת סכום ביטוח – שנה מסיום ההגדלה.",
        "חריג התאבדות",
    )
    assert not is_near_identical_list_row("מלחמה, טרור, סמים", "מלחמה, טרור, סמים, ספורט אתגרי", "חריגים")
    # ", וחריג נוסף - ..." (no "וכן") still splits off the shared clause.
    assert drop_shared_clauses(
        "יש חריג: התאבדות בשנה הראשונה לביטוח.",
        "יש חריג: התאבדות בשנה הראשונה לביטוח, וחריג נוסף – מקרה ביטוח שנגרם במתכוון בידי מוטב.",
        "חריגים",
    ) == ("", "יש חריג: מקרה ביטוח שנגרם במתכוון בידי מוטב.")


def test_side_saying_same_provision_is_not_a_difference() -> None:
    from core.matching.semantic_judge import is_vague_difference

    assert is_vague_difference(
        "קיימת הוראה דומה – מעבר לפוליסת המשך במקרה ביטול שב\"ן, כולל רצף ביטוחי.",
        "קיימת אפשרות מעבר לפוליסת המשך תוך 60 יום מביטול החברות בשב\"ן.",
        "פוליסת המשך",
    )
    assert not is_vague_difference("קיימת אפשרות מעבר לפוליסת המשך.", "לא מוזכר בנספח.", "פוליסת המשך")


def test_terminal_illness_advance_is_not_a_broader_core_event() -> None:
    v = JudgeVerdict(
        core_insured_event="narrower_in_b", core_payment_mechanism="same",
        reasoning="האירוע העיקרי בשניהם הוא מות המבוטח. ב-AIG יש גם הקדמת מחצית מהתגמול באבחון מחלה סופנית, ולכן האירוע בהראל צר יותר.",
    )
    assert v.verdict == "same_coverage"
    v = JudgeVerdict(
        core_insured_event="narrower_in_b", core_payment_mechanism="same",
        reasoning="בשניהם מוות; אצל מגדל הכיסוי מוגבל לאנשים עם מוגבלות מקצרת חיים. ב-AIG יש הקדמה במחלה סופנית.",
    )
    assert v.verdict == "different_coverage"


def test_suicide_exclusion_worded_differently_on_both_sides_is_shared() -> None:
    from core.matching.semantic_judge import drop_shared_clauses

    a = "יש חריג: מוות עקב התאבדות בתוך שנה מתחילת הביטוח או מחידוש הפוליסה, וכן חריג נוסף – מקרה ביטוח שנגרם במתכוון בידי מוטב."
    b = "יש חריג: מוות עקב התאבדות בתוך 12 חודשים מתחילת הכיסוי או מחידושו."
    new_a, new_b = drop_shared_clauses(a, b, "חריגים")
    assert "התאבד" not in new_a and "במתכוון בידי מוטב" in new_a
    assert new_b == ""


def test_absent_suicide_exclusion_is_a_real_difference() -> None:
    from core.matching.semantic_judge import drop_shared_clauses

    a = "לא מוזכר חריג התאבדות בנספח."
    b = "יש חריג: החברה פטורה מתשלום אם המבוטח התאבד בתוך שנה ממועד תחילת הביטוח."
    assert drop_shared_clauses(a, b, "חריג התאבדות") == (a, b)


def test_item_inside_the_other_sides_suicide_clause_is_shared() -> None:
    from core.matching.semantic_judge import drop_shared_clauses

    a = "חריג התאבדות בשנה הראשונה, ופטירה בתקופת האכשרה."
    b = "חריג התאבדות בשנה הראשונה, פטירה בתקופת האכשרה, וחריג נוסף: מות המבוטח שנגרם בידי מוטב."
    new_a, new_b = drop_shared_clauses(a, b, "חריגים")
    assert new_a == "" and "פטירה" not in new_b and "בידי מוטב" in new_b


def test_shared_suicide_exclusion_is_named_not_hidden() -> None:
    # Client round 4 (Direct 62/03 vs Harel 481): Direct's side said
    # "אין חריג כזה בנספח" and the shared suicide exclusion vanished.
    v = JudgeVerdict(
        core_insured_event="same", core_payment_mechanism="same", reasoning="מוות מכל סיבה.",
        material_differences=[{
            "topic": "חריגים",
            "document_a": "יש חריג: התאבדות המבוטח בשנת הביטוח הראשונה.",
            "document_b": "יש חריג: התאבדות בתוך שנה מיום תחילת הביטוח או מיום חידוש הפוליסה, "
                          "וחריג נוסף – מקרה ביטוח שנגרם במתכוון בידי מוטב.",
        }],
    )
    (row,) = v.material_differences
    assert "אין חריג כזה" not in row.document_a
    assert row.document_a.startswith("אין חריג נוסף בנספח.")
    assert "חריג משותף לשני הנספחים: התאבדות המבוטח בשנת הביטוח הראשונה" in row.document_a
    assert row.document_b.startswith("יש חריג: מקרה ביטוח שנגרם במתכוון בידי מוטב.")
    assert "חריג משותף לשני הנספחים: התאבדות בתוך שנה מיום תחילת הביטוח" in row.document_b


def test_shared_suicide_exclusion_named_when_the_judge_left_it_out() -> None:
    """Round-4 note again on Harel 481 vs Menorah 689 (2026-12-11)."""
    from core.matching.semantic_judge import (
        DocumentJudgeInfo,
        JudgeAnswer,
        MaterialDifference,
        name_unmentioned_shared_suicide,
    )

    def info(company: str, exclusions: str) -> DocumentJudgeInfo:
        return DocumentJudgeInfo(
            company_id=company, answers=[JudgeAnswer(question="מהם החריגים?", status="FOUND", answer=exclusions)]
        )

    harel = info("harel", "1. התאבדות בתוך שנה מיום תחילת הביטוח. 2. מקרה שנגרם במתכוון על ידי מוטב.")
    menorah = info("menorah", "החברה תהיה פטורה אם נגרם מות המבוטח עקב התאבדות תוך שנה מיום תחילת הביטוח")
    row = MaterialDifference(topic="חריגים", document_a="יש חריג: מקרה שנגרם במתכוון על ידי מוטב", document_b="אין חריג כזה")
    (out,) = name_unmentioned_shared_suicide([row], harel, menorah)
    assert "חריג משותף לשני הנספחים: התאבדות בתוך שנה" in out.document_a
    assert out.document_b.startswith("אין חריג נוסף בנספח.") and "התאבדות תוך שנה" in out.document_b
    aig = info("aig", "3. התאבדות תוך 12 חודשים ממועד כריתת החוזה (חריגים נוספים – מלחמה, טרור)")
    row2 = MaterialDifference(topic="חריגים", document_a="יש חריג: מקרה שנגרם במתכוון על ידי מוטב", document_b="לא מוזכר בנספח.")
    (out2,) = name_unmentioned_shared_suicide([row2], harel, aig)
    assert out2.document_b == "אין חריג נוסף בנספח. חריג משותף לשני הנספחים: התאבדות תוך 12 חודשים ממועד כריתת החוזה."
    # One side without a suicide exclusion (Direct 189/01): row untouched.
    direct = info("directinsurance", "מות המבוטח בתקופת האכשרה")
    (same,) = name_unmentioned_shared_suicide([row], harel, direct)
    assert same.document_b == "אין חריג כזה"


def test_shared_suicide_note_takes_only_the_suicide_item_once() -> None:
    """Agent audit 2026-12-20: a comma-list exclusions answer was named whole
    as the shared exclusion, cut mid-word, and on every exclusions row."""
    from core.matching.semantic_judge import (
        DocumentJudgeInfo,
        JudgeAnswer,
        MaterialDifference,
        name_unmentioned_shared_suicide,
        suicide_exclusion_clause,
    )

    def info(company: str, exclusions: str) -> DocumentJudgeInfo:
        return DocumentJudgeInfo(
            company_id=company, answers=[JudgeAnswer(question="מהם החריגים?", status="FOUND", answer=exclusions)]
        )

    listed = info("phoenix", "חריגים: מלחמה ופעולות איבה, התאבדות בתוך 12 חודשים מתחילת הביטוח, שימוש בסמים, " + "נהיגה בשכרות " * 30)
    assert suicide_exclusion_clause(listed) == "התאבדות בתוך 12 חודשים מתחילת הביטוח."
    long_clause = info("harel", "התאבדות " + "בתוך שנה מיום תחילת הביטוח או חידושו " * 10)
    clause = suicide_exclusion_clause(long_clause)
    assert len(clause) <= 221
    assert clause.rstrip(".").split()[-1] in long_clause.answers[0].answer.split()  # no word cut in half
    other = info("aig", "התאבדות תוך שנה")
    rows = [
        MaterialDifference(topic="חריגים", document_a="יש חריג: מוטב", document_b="אין חריג כזה"),
        MaterialDifference(topic="חריג שהייה בחו\"ל", document_a="יש חריג", document_b="אין חריג כזה"),
    ]
    first, second = name_unmentioned_shared_suicide(rows, listed, other)
    assert "חריג משותף" in first.document_a
    assert "חריג משותף" not in second.document_a and second.document_b == "אין חריג כזה"


def test_clause_split_keeps_section_numbers_whole() -> None:
    """Harel 481: "סעיפים 11.1-11.2" showed as a clause "1-11.2;"."""
    from core.matching.semantic_judge import split_shared_clauses

    a = "חריגים: התאבדות בשנה הראשונה; חידוש לאחר ביטול לפי סעיפים 11.1-11.2"
    b = "חריגים: התאבדות בתוך שנה"
    kept_a, _, _, _ = split_shared_clauses(a, b, "חריגים")
    assert "11.1-11.2" in kept_a and not kept_a.startswith("1-")


def test_closed_surgery_list_in_answers_overrides_a_same_verdict() -> None:
    """Ayalon א"ל1 vs Direct 92/01 (2026-12-11): judge said "same", list not mentioned."""
    import json

    from core.matching.semantic_judge import DocumentJudgeInfo, JudgeAnswer, parse_judge_response

    listed = DocumentJudgeInfo(company_id="ayalon", answers=[JudgeAnswer(
        question="מהם האירועים המכוסים?", status="FOUND",
        answer="ביצוע ניתוח פולשני חדירתי שמטרתו ריפוי מחלה, וכלול ברשימת הניתוחים.",
    )])
    open_ = DocumentJudgeInfo(company_id="directinsurance", answers=[JudgeAnswer(
        question="מהם האירועים המכוסים?", status="FOUND", answer="ביצוע ניתוח בבית חולים פרטי לצורך רפואי.",
    )])
    reply = json.dumps({"core_insured_event": "same", "core_payment_mechanism": "same",
                        "verdict": "same_coverage", "reasoning": "בשניהם ניתוח לצורך רפואי.", "material_differences": []},
                       ensure_ascii=False)
    assert parse_judge_response(reply, listed, open_).verdict == "different_coverage"
    assert parse_judge_response(reply, listed, listed).verdict == "same_coverage"


def test_reasoning_has_no_guesses_or_etc() -> None:
    from core.matching.semantic_judge import tidy_summary

    text = ("ההבדלים: במנורה מגבלת גיל כניסה (עד 70), והכיסוי מחוץ להסדר מוגבל יותר (לפי הניסוח, ייתכן שאינו "
            "מכוסה כלל, אך יש החזר מסוים (לפי אתר החברה)). בכפוף לתנאים דומים (היעדר חלופה, חיוניות וכו').")
    assert tidy_summary(text) == (
        "ההבדלים: במנורה מגבלת גיל כניסה (עד 70), והכיסוי מחוץ להסדר מוגבל יותר. "
        "בכפוף לתנאים דומים (היעדר חלופה, חיוניות)."
    )


def test_extra_exclusion_label_is_not_left_half_stripped() -> None:
    # Harel 481 vs Direct 62/03: "יש חריג: נוסף: מקרה..." once the shared
    # suicide clause was taken out.
    from core.matching.semantic_judge import split_shared_clauses

    a, b, shared_a, _ = split_shared_clauses(
        "יש חריג: התאבדות בתוך שנה מיום תחילת הביטוח או מיום חידוש הפוליסה. "
        "חריג נוסף: מקרה שבו מקרה הביטוח נגרם במתכוון על ידי מוטב.",
        "חריג: התאבדות המבוטח בשנת הביטוח הראשונה.",
        "חריגים",
    )
    assert a == "יש חריג: מקרה שבו מקרה הביטוח נגרם במתכוון על ידי מוטב."
    assert "נוסף:" not in a
    assert b == ""
    assert shared_a.startswith("התאבדות")


def test_extra_exclusion_joiner_with_yesh_is_stripped() -> None:
    # Direct 62/03 vs Harel 481 (2026-12-17 re-judge): the reply wrote
    # "ויש חריג נוסף – מקרה..." and the page showed "יש חריג: ויש חריג נוסף – ...".
    from core.matching.semantic_judge import split_shared_clauses

    a, _, _, _ = split_shared_clauses(
        "יש חריג: התאבדות המבוטח בשנה הראשונה, ויש חריג נוסף – מקרה שבו המוטב גרם במתכוון למוות.",
        "חריג: התאבדות המבוטח בשנת הביטוח הראשונה.",
        "חריגים",
    )
    assert "ויש" not in a and "נוסף" not in a
    assert "המוטב גרם במתכוון למוות" in a


def test_special_treatment_condition_count_is_not_a_narrower_event() -> None:
    """2026-12-20: 2 of 4 conditions vs all 4 (Phoenix 191 vs Direct 198/01)."""
    for reasoning in (
        "אצל ביטוח ישיר די בכך שיתקיימו שניים מתוך ארבעה תנאים לטיפול מיוחד בחו\"ל, בעוד שבהפניקס נדרשים כל ארבעת התנאים במצטבר.",
        "בכלל הכיסוי לטיפול מיוחד מותנה בכך שמתקיימים לפחות שניים מתוך ארבעה תנאים רפואיים, בעוד שב-AIG אין פירוט של תנאים.",
        "אצל ביטוח ישיר די בשניים מתוך ארבעה תנאים, ובהפניקס כל ארבעת התנאים. ההבדלים העיקריים: בהפניקס יש מגבלת גיל סיום לקטינים.",
    ):
        v = JudgeVerdict(core_insured_event="narrower_in_a", core_payment_mechanism="same", reasoning=reasoning)
        assert v.verdict == "same_coverage", reasoning
    closed = JudgeVerdict(
        core_insured_event="narrower_in_a", core_payment_mechanism="same",
        reasoning="אצל מנורה רשימה סגורה של איברים, ונדרשים שניים מתוך ארבעה תנאים לטיפול מיוחד.",
    )
    assert closed.verdict == "different_coverage"


def test_closed_list_of_providers_is_a_network_restriction() -> None:
    """2026-12-20: Harel 462 vs Direct - "רשימה סגורה של נותני שירות"."""
    v = JudgeVerdict(
        core_insured_event="narrower_in_b", core_payment_mechanism="same",
        reasoning="אצל הראל הכיסוי מוגבל לניתוחים שבוצעו אצל רופא או מוסד רפואי שיש למבטח עמו הסדר בלבד – כלומר, רשימה סגורה של נותני שירות.",
    )
    assert v.verdict == "same_coverage"


def test_same_period_in_both_sides_is_not_a_difference() -> None:
    """2026-12-20: "30 חודשים (900 ימים)" vs "30 חודשים מלאים" (mortgage)."""
    from core.matching.semantic_judge import is_same_period_row

    assert is_same_period_row("30 חודשים (900 ימים) מיום תחילת הביטוח.", "30 חודשים מלאים מיום תחילת הביטוח.", "תקופת אכשרה")
    assert is_same_period_row("30 חודשים (2.5 שנים) מיום תחילת הכיסוי.", "30 חודשים מלאים מתאריך תחילת הביטוח.", "תקופת אכשרה")
    assert is_same_period_row("30 חודשים (730 ימים) מיום תחילת הביטוח", "30 חודשים (900 ימים) מיום תחילת הביטוח", "תקופת אכשרה")
    assert not is_same_period_row("30 חודשים מיום תחילת הביטוח", "24 חודשים מיום תחילת הביטוח", "תקופת אכשרה")
    assert not is_same_period_row("90 יום מתחילת הביטוח", "90 יום ממועד האבחנה", "תקופת המתנה")
    assert not is_same_period_row("אין תקופת אכשרה", "30 חודשים", "תקופת אכשרה")
    assert not is_same_period_row("30 חודשים", "30 חודשים", "סכום הביטוח")


# --- agent audit 2026-12-20 (page audit rounds 1-3) ---------------------------


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("אין השתתפות עצמית.", "לא מוזכרת השתתפות עצמית בנספח."),
        ("לא מוזכר", "אין"),
        ("ללא תקופת המתנה", "לא נקבעה תקופת המתנה"),
    ],
)
def test_both_sides_absent_is_not_a_difference(a: str, b: str) -> None:
    from core.matching.semantic_judge import is_both_absent_row

    assert is_both_absent_row(a, b)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("אין השתתפות עצמית.", "השתתפות עצמית של 500 ₪ לכל טיפול."),
        ("אין השתתפות עצמית, למעט בטיפולי שיניים.", "לא מוזכרת השתתפות עצמית."),
        ("אין תקופת המתנה; תקופת אכשרה 90 ימים.", "לא מוזכרת תקופת המתנה."),
        ("אין תקרה", "התקרה היא 2 מיליון ₪"),
        ("", "אין"),
    ],
)
def test_absent_vs_real_content_is_kept(a: str, b: str) -> None:
    from core.matching.semantic_judge import is_both_absent_row

    assert not is_both_absent_row(a, b)


def test_both_absent_row_is_dropped_from_the_verdict() -> None:
    v = JudgeVerdict(
        core_insured_event="same", core_payment_mechanism="same", reasoning="r",
        material_differences=[
            {"topic": "השתתפות עצמית", "document_a": "אין השתתפות עצמית.", "document_b": "לא מוזכרת השתתפות עצמית."},
            {"topic": "תקרה", "document_a": "תקרה של 100,000 ₪.", "document_b": "תקרה של 200,000 ₪."},
        ],
    )
    topics = [d.topic for d in v.material_differences]
    assert topics == ["תקרה"]


def test_list_answers_reach_the_judge_whole() -> None:
    """Harel 466 (round 3): the judge saw a cut exclusions/event list and wrote
    'not covered' for an event that sat past the 700-character cut."""
    from core.matching.semantic_judge import (
        _MAX_ANSWER_CHARS, DocumentJudgeInfo, JudgeAnswer, _format_side_v2,
    )

    long = "סרטן, " * 200  # 1200 characters
    info = DocumentJudgeInfo(
        company_id="harel",
        answers=[
            JudgeAnswer(question="מהי הרשימה המלאה של המחלות, הניתוחים והמצבים שמזכים בתשלום מלא?", status="FOUND", answer=long + "אלצהיימר"),
            JudgeAnswer(question="מהם תנאי הזכאות?", status="FOUND", answer=long + "אלצהיימר"),
        ],
    )
    text = _format_side_v2("צד א", info)
    first, second = [line for line in text.splitlines() if line.startswith("- ")]
    assert "אלצהיימר" in first
    assert "אלצהיימר" not in second and len(second) < _MAX_ANSWER_CHARS + 100


def test_shaban_layer_alone_is_not_a_narrower_event() -> None:
    # 2026-12-21 re-run: 30 surgery page pairs dropped over the SHABAN layer.
    v = JudgeVerdict(
        core_insured_event="narrower_in_b",
        core_payment_mechanism="same",
        reasoning='האירוע העיקרי בשני הנספחים הוא ביצוע ניתוח בישראל, אך אצל הכשרה הכיסוי מוגבל לרובד משלים שב"ן - '
        "המבוטח חייב למצות קודם את זכויותיו בשב\"ן. ההבדלים העיקריים: השתתפות עצמית.",
    )
    assert v.verdict == "same_coverage"


def test_missing_second_event_alone_is_not_a_narrower_event() -> None:
    # Ayalon 529 vs Clal 2670: "Clal has no second cancer event" is a difference.
    v = JudgeVerdict(
        core_insured_event="narrower_in_b",
        core_payment_mechanism="same",
        reasoning="בשני הנספחים האירוע העיקרי הוא גילוי מחלת סרטן. באיילון ניתן לקבל פיצוי גם במקרה שני, "
        "בעוד בכלל הכיסוי מסתיים לאחר מקרה ראשון. ההבדלים העיקריים: מקרה שני.",
    )
    assert v.verdict == "same_coverage"


def test_population_restriction_stays_narrower_even_with_shaban_words() -> None:
    v = JudgeVerdict(
        core_insured_event="narrower_in_a",
        core_payment_mechanism="same",
        reasoning='הכיסוי אצל א מיועד רק לילדים, והוא משלים שב"ן. ההבדלים העיקריים: גיל.',
    )
    assert v.verdict == "different_coverage"


def test_network_backstop_ignores_minor_ages_in_difference_list() -> None:
    v = JudgeVerdict(
        core_insured_event="narrower_in_b",
        core_payment_mechanism="same",
        reasoning="בשני הנספחים האירוע העיקרי הוא ניתוח בישראל, אך אצל מגדל הכיסוי רק אצל רופא או מוסד רפואי "
        "שיש להם הסדר עם החברה. ההבדלים העיקריים: סיום לקטינים בגיל 18.",
    )
    assert v.verdict == "same_coverage"


def test_direct_payment_vs_refund_is_the_same_indemnity() -> None:
    v = JudgeVerdict(
        core_insured_event="same",
        core_payment_mechanism="different",
        reasoning="האירוע העיקרי הוא ניתוח בישראל. מנגנון התגמול בכלל הוא שיפוי הוצאות בפועל, בעוד שבהראל "
        "מדובר בשיפוי ישיר לספק השירות בלבד. ההבדלים העיקריים: תקרות.",
    )
    assert v.verdict == "same_coverage"


def test_lump_sum_vs_indemnity_stays_different() -> None:
    v = JudgeVerdict(
        core_insured_event="same",
        core_payment_mechanism="different",
        reasoning="אצל א שיפוי ישיר לספק, אצל ב פיצוי חד-פעמי במקום שיפוי. ההבדלים העיקריים: סכום.",
    )
    assert v.verdict == "different_coverage"


def test_network_regex_matches_singular_doctor() -> None:
    from core.matching.semantic_judge import _NETWORK_ONLY

    assert _NETWORK_ONLY.search("אצל רופא/מוסד שבהסכם עם החברה")
    assert _NETWORK_ONLY.search("אצל רופא שבהסכם")


@pytest.mark.parametrize(
    "topic,a,b",
    [
        ("תקופת הביטוח", "24 חודשים, מתחדשת כל שנתיים.", "לכל החיים, מתחדשת כל שנתיים בהתאם לסעיף 6 לתנאים הכלליים."),
        ("תקופת הביטוח וזכות לשינוי תנאים", "תקופת הביטוח היא 24 חודשים, מתחדשת כל שנתיים; אין מידע מפורש על זכות המבטח לשנות תנאים.",
         "תקופת הביטוח מתחדשת כל שנתיים. המבטח רשאי לשנות את התנאים או דמי הביטוח בחידוש."),
        ("תקופת הביטוח והתחדשות", "לא נמצא מידע על תקופת הביטוח או חידוש.", "תקופת הביטוח מתחדשת כל שנתיים."),
    ],
)
def test_standard_two_year_renewal_rows_are_dropped(topic: str, a: str, b: str) -> None:
    from core.matching.semantic_judge import is_same_renewal_row

    assert is_same_renewal_row(a, b, topic)
    assert is_same_renewal_row(b, a, topic)


@pytest.mark.parametrize(
    "topic,a,b",
    [
        ("תקופת הביטוח", "תקופת הביטוח היא לכל החיים, אין חידוש אוטומטי.", "תקופת הביטוח מתחדשת כל שנתיים."),
        ("תקופת הביטוח והתחדשות", "הנספח תקף לחמש שנים, מתחדש בתנאים שייקבעו.", "24 חודשים, מתחדשת כל שנתיים."),
        ("תקופת הביטוח", "כל עוד הביטוח היסודי בתוקף, עם חידוש אוטומטי.", "24 חודשים, מתחדשת כל שנתיים."),
        ("משך תקופת הביטוח", "הכיסוי לכל החיים; החברה רשאית לשנות תנאים באישור המפקח.", "הפוליסה מתחדשת כל שנתיים."),
        ("מספר מקרי ביטוח בתקופת הביטוח", "עד 3 מקרי ביטוח, מרווח שנתיים.", "עד 2 מקרי ביטוח, מרווח שנתיים."),
        ("שינוי תנאים", "לא מצוין במפורש.", "הפניקס רשאית לשנות תנאים בחידוש."),
    ],
)
def test_other_renewal_regimes_stay(topic: str, a: str, b: str) -> None:
    from core.matching.semantic_judge import is_same_renewal_row

    assert not is_same_renewal_row(a, b, topic)


def test_difference_sentence_without_rows_is_replaced() -> None:
    from core.matching.semantic_judge import NO_DIFFERENCES, drop_unsupported_difference_sentence

    r = "האירוע זהה. ההבדלים העיקריים הם בניסוח תנאי החידוש."
    assert drop_unsupported_difference_sentence(r) == "האירוע זהה. " + NO_DIFFERENCES
    kept = "האירוע זהה. לא נמצאו הבדלים מהותיים בין הנספחים."
    assert drop_unsupported_difference_sentence(kept) == kept
    assert drop_unsupported_difference_sentence("האירוע זהה.") == "האירוע זהה."


def test_disclosure_summary_absence_is_not_a_difference() -> None:
    """Harel 516 (audit 2026-12-21): a "גילוי נאות" summary does not list the war
    exclusion; that is unknown, not "no exclusion"."""
    from core.matching.semantic_judge import (
        SUMMARY_SIDE_TEXT, DocumentJudgeInfo, MaterialDifference, is_disclosure_summary, mark_summary_absences,
    )

    summary = DocumentJudgeInfo(company_id="harel", appendix_name="גילוי נאות - ניתוחים וטיפולים מחליפי ניתוח בישראל")
    full = DocumentJudgeInfo(company_id="aig", appendix_name="פוליסת ניתוחים בישראל משלים שבן")
    assert is_disclosure_summary(summary) and not is_disclosure_summary(full)
    assert not is_disclosure_summary(DocumentJudgeInfo(company_id="migdal", appendix_name="אינטל מדיק גילוי נאות ופוליסה"))
    rows = [
        MaterialDifference(topic="חריגים למלחמה", document_a="לא מוזכרים חריגים כאלה במסמך.", document_b="יש חריג מלחמה."),
        MaterialDifference(topic="חריג מום מלידה", document_a="לא מצוין חריג כזה.", document_b="לא מצוין חריג למום מלידה."),
        MaterialDifference(topic="השתתפות עצמית", document_a="5,000 ₪ לניתוח.", document_b="אין השתתפות עצמית."),
    ]
    out = mark_summary_absences(rows, summary, full)
    assert [d.topic for d in out] == ["חריגים למלחמה", "השתתפות עצמית"]
    assert out[0].document_a == SUMMARY_SIDE_TEXT and out[0].document_b == "יש חריג מלחמה."
    assert out[1].document_b == "אין השתתפות עצמית."  # the full policy's own "none" stays
    flipped = mark_summary_absences(
        [MaterialDifference(topic="חריגים", document_a="יש חריג מלחמה.", document_b="לא נמצא במסמך")], full, summary)
    assert flipped[0].document_b == SUMMARY_SIDE_TEXT
    untouched = [MaterialDifference(topic="חריגים", document_a="לא מוזכר", document_b="יש")]
    assert mark_summary_absences(untouched, full, full)[0].document_a == "לא מוזכר"
