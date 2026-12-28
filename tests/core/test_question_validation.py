from __future__ import annotations

from core.questions.schema import QuestionAnswerBatch, QuestionAnswerItem
from core.questions.validation import validate_answers

_DOCUMENT = (
    "במקרה של גילוי מחלת הסרטן במשך תקופה של 0? יום החל מיום תחילת הביטוח לא תהיה לחברה אחריות. "
    "תקופת ההמתנה היא שלושה חודשים. סכום הביטוח 150,000 ש\"ח."
)


def _batch(*answers: QuestionAnswerItem) -> QuestionAnswerBatch:
    return QuestionAnswerBatch(answers=list(answers))


def test_number_missing_from_document_is_downgraded() -> None:
    document = (
        "במקרה של גילוי מחלת הסרטן במשך תקופה של 0? יום החל מיום תחילת הביטוח "
        "לא תהיה לחברה אחריות."
    )
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.qualifying_period_details",
            status="FOUND",
            answer_text="תקופת האכשרה היא 90 יום מתחילת הביטוח.",
            evidence_text="במשך תקופה של 90 יום החל מיום תחילת הביטוח",
        )
    )
    reasons = validate_answers(batch, document)
    assert batch.answers[0].status == "AMBIGUOUS"
    assert "90" in reasons["base.qualifying_period_details"]


def test_converted_and_spelled_out_numbers_are_accepted() -> None:
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.waiting_period_details",
            status="FOUND",
            answer_text="3 חודשים (90 יום)",
            evidence_text="תקופת ההמתנה היא שלושה חודשים",
        ),
        QuestionAnswerItem(
            question_id="base.insurance_amount_details",
            status="FOUND",
            answer_text="150000 ש\"ח",
            evidence_text="סכום הביטוח 150,000 ש\"ח",
        ),
    )
    assert validate_answers(batch, _DOCUMENT) == {}
    assert all(a.status == "FOUND" for a in batch.answers)


def test_paraphrased_evidence_is_downgraded() -> None:
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.special_definitions",
            status="FOUND",
            answer_text="יש הגדרות מיוחדות",
            evidence_text=(
                "סעיף 2 הגדרות מפרט הגדרות מיוחדות למונחים שונים המשפיעים על משמעות הכיסוי"
            ),
        )
    )
    validate_answers(batch, _DOCUMENT)
    assert batch.answers[0].status == "AMBIGUOUS"


def test_non_found_answers_are_left_alone() -> None:
    batch = _batch(QuestionAnswerItem(question_id="base.cap_exists", status="NOT_FOUND"))
    assert validate_answers(batch, _DOCUMENT) == {}
    assert batch.answers[0].status == "NOT_FOUND"


def test_waiting_period_quoting_a_survival_clause_is_downgraded() -> None:
    document = "החברה תשלם את סכום הביטוח כאשר המבוטח חי תקופה העולה על יום 14 לאחר קרות מקרה הביטוח."
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.waiting_period_details",
            status="FOUND",
            answer_text="תקופת ההמתנה היא 14 ימים מקרות מקרה הביטוח",
            evidence_text="כאשר המבוטח חי תקופה העולה על יום 14 לאחר קרות מקרה הביטוח",
        ),
        QuestionAnswerItem(
            question_id="base.survival_period_details",
            status="FOUND",
            answer_text="תקופת ההישרדות היא 14 יום",
            evidence_text="כאשר המבוטח חי תקופה העולה על יום 14 לאחר קרות מקרה הביטוח",
        ),
    )
    reasons = validate_answers(batch, document)
    assert batch.answers[0].status == "NOT_FOUND"
    assert batch.answers[0].answer_text is None
    assert "survival" in reasons["base.waiting_period_details"]
    assert batch.answers[1].status == "FOUND"


def test_ambiguous_waiting_answer_about_survival_is_not_found() -> None:
    # Review round 2: Direct Insurance 220/1 has a qualifying + survival period only.
    document = "ובתנאי שהמבוטח לא נפטר מהמחלה במשך 14 הימים הסמוכים לאחר אבחונה."
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.waiting_period_exists",
            status="AMBIGUOUS",
            answer_text="הפוליסה דורשת שהמבוטח ישרוד 14 יום אחרי אבחנת המחלה. ייתכן בלבול טרמינולוגי.",
            evidence_text="ובתנאי שהמבוטח לא נפטר מהמחלה במשך 14 הימים הסמוכים לאחר אבחונה.",
        )
    )
    validate_answers(batch, document)
    assert batch.answers[0].status == "NOT_FOUND"


def test_hedge_about_unattached_general_terms_becomes_not_found() -> None:
    # Review round 2: Clal 2670 extensions.
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.extensions_exist",
            status="AMBIGUOUS",
            answer_text="לא צוינו במסמך זה הרחבות לכיסוי הבסיסי, אך ייתכן שישנן בתנאים הכלליים שלא צורפו.",
            evidence_text="כל האמור לעיל כפוף לתנאי הפוליסה המלאים",
        )
    )
    reasons = validate_answers(batch, "כל האמור לעיל כפוף לתנאי הפוליסה המלאים")
    assert batch.answers[0].status == "NOT_FOUND"
    assert batch.answers[0].answer_text is None
    assert "base.extensions_exist" in reasons


def test_hedge_sentence_is_removed_but_content_kept() -> None:
    document = "יחשב לעניין זה כאבחנה חד משמעית בכתב של רופא מומחה."
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.claim_requirements",
            status="FOUND",
            answer_text="נדרשת אבחנה חד משמעית בכתב של רופא מומחה. ייתכן שפירוט נוסף נמצא בתנאים כלליים שלא צורפו.",
            evidence_text="יחשב לעניין זה כאבחנה חד משמעית בכתב של רופא מומחה.",
        )
    )
    validate_answers(batch, document)
    assert batch.answers[0].status == "FOUND"
    assert batch.answers[0].answer_text == "נדרשת אבחנה חד משמעית בכתב של רופא מומחה."


def test_definite_no_answer_stays_found() -> None:
    document = "הכיסוי ניתן ללא השתתפות עצמית."
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.deductible_exists",
            status="FOUND",
            answer_text="אין השתתפות עצמית.",
            evidence_text="הכיסוי ניתן ללא השתתפות עצמית.",
        )
    )
    assert validate_answers(batch, document) == {}
    assert batch.answers[0].status == "FOUND"


def test_real_waiting_period_mentioning_survival_word_is_kept() -> None:
    document = "תקופת המתנה של 90 יום מקרות מקרה הביטוח, ובלבד שהמבוטח בחיים בתומה."
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.waiting_period_details",
            status="FOUND",
            answer_text="90 יום",
            evidence_text="תקופת המתנה של 90 יום מקרות מקרה הביטוח, ובלבד שהמבוטח בחיים בתומה",
        )
    )
    validate_answers(batch, document)
    assert batch.answers[0].status == "FOUND"


def test_debt_set_off_and_if_any_mention_are_not_a_deductible() -> None:
    # Client review 2026-11: Harel 481 (set-off) and Harel 466 (indexation boilerplate).
    document = (
        "החברה רשאית לנכות מסכום הביטוח המשולם למוטב, כל חוב המגיע לה מהמבוטח על פי פוליסה זו. "
        "כל הסכומים הנקובים בפוליסה זו, לרבות סכומי הביטוח, הפרמיות וגובה ההשתתפות העצמית (אם קיימת) "
        "צמודים למדד. השתתפות עצמית בגובה 5,000 ₪ למקרה ביטוח."
    )
    set_off = QuestionAnswerItem(
        question_id="base.deductible_exists",
        status="FOUND",
        answer_text="קיימת השתתפות עצמית עקב חוב שניתן לנכות מסכום הביטוח.",
        evidence_text="החברה רשאית לנכות מסכום הביטוח המשולם למוטב, כל חוב המגיע לה מהמבוטח",
    )
    batch = _batch(set_off)
    reasons = validate_answers(batch, document)
    assert batch.answers[0].status == "NOT_FOUND"
    assert "set-off" in reasons["base.deductible_exists"]

    boilerplate = _batch(QuestionAnswerItem(
        question_id="base.deductible_exists",
        status="FOUND",
        answer_text="במסמך מצוין כי קיימת השתתפות עצמית הצמודה למדד.",
        evidence_text="וגובה ההשתתפות העצמית (אם קיימת) צמודים למדד",
    ))
    validate_answers(boilerplate, document)
    assert boilerplate.answers[0].status == "NOT_FOUND"

    real = _batch(QuestionAnswerItem(
        question_id="base.deductible_exists",
        status="FOUND",
        answer_text="קיימת השתתפות עצמית של 5,000 ₪ לכל מקרה ביטוח.",
        evidence_text="השתתפות עצמית בגובה 5,000 ₪ למקרה ביטוח",
    ))
    assert validate_answers(real, document) == {}
    assert real.answers[0].status == "FOUND"


def test_amount_answer_quoting_the_deductible_is_downgraded() -> None:
    document = "כיסוי מלא בניכוי השתתפות עצמית למקרה ביטוח בגובה 5,000 ₪. סכום הביטוח 150,000 ש\"ח."
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.insurance_amount_details",
            status="FOUND",
            answer_text="סכום ההשתתפות העצמית הוא 5,000 ₪, זהו סכום הביטוח.",
            evidence_text="בניכוי השתתפות עצמית למקרה ביטוח בגובה 5,000 ₪",
        ),
        QuestionAnswerItem(
            question_id="base.insurance_amount_exists",
            status="FOUND",
            answer_text="כן, 150,000 ש\"ח ללא השתתפות עצמית.",
            evidence_text="סכום הביטוח 150,000 ש\"ח",
        ),
    )
    reasons = validate_answers(batch, document)
    assert batch.answers[0].status == "AMBIGUOUS"
    assert "deductible" in reasons["base.insurance_amount_details"]
    assert batch.answers[1].status == "FOUND"


def test_explicit_no_deductible_in_document_is_an_answer() -> None:
    document = "ניתוחים וטיפולים מחליפי הניתוח בישראל (ניתוחים משלים שב\"ן ללא השתתפות עצמית) 535 נספח מספר"
    batch = _batch(QuestionAnswerItem(question_id="base.deductible_exists", status="NOT_FOUND"))
    reasons = validate_answers(batch, document)
    assert batch.answers[0].status == "FOUND"
    assert "אין השתתפות עצמית" in batch.answers[0].answer_text
    assert "ללא השתתפות עצמית" in batch.answers[0].evidence_text
    assert "base.deductible_exists" in reasons


def test_not_attached_aside_and_guess_are_removed() -> None:
    document = "הכיסוי מסתיים בהגיע המבוטח לגיל 75 או לפי סעיף 10 לתנאים הכלליים."
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.termination_conditions",
            status="FOUND",
            answer_text="בגיל 75, או לפי סעיף 10 לתנאים הכלליים (שלא צורפו לכאן). כנראה יש מקרים נוספים.",
            evidence_text="הכיסוי מסתיים בהגיע המבוטח לגיל 75 או לפי סעיף 10 לתנאים הכלליים.",
        )
    )
    validate_answers(batch, document)
    assert batch.answers[0].answer_text == "בגיל 75, או לפי סעיף 10 לתנאים הכלליים."
    assert batch.answers[0].status == "FOUND"


def test_empty_ambiguous_answer_shows_quote_or_becomes_not_found() -> None:
    document = "השתתפות עצמית כמפורט בדף פרטי הביטוח. הכל כפוף לתנאים הכלליים."
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.deductible_exists",
            status="AMBIGUOUS",
            evidence_text="השתתפות עצמית כמפורט בדף פרטי הביטוח.",
        ),
        QuestionAnswerItem(
            question_id="base.claim_requirements",
            status="AMBIGUOUS",
            evidence_text="הכל כפוף לתנאים הכלליים.",
        ),
        QuestionAnswerItem(
            question_id="base.limitations",
            status="AMBIGUOUS",
            evidence_text="[pipeline: model did not return an answer for this question]",
        ),
    )
    validate_answers(batch, document)
    # a deductible sent to the policy schedule is unknown: the neutral wording (client, 2026-12-28, #11 d15)
    assert batch.answers[0].answer_text == "ההשתתפות העצמית כמפורט בדף פרטי הביטוח – הסכום לא מפורט בנספח."
    assert batch.answers[1].status == "NOT_FOUND"
    assert batch.answers[2].status == "AMBIGUOUS"


def test_guess_in_yes_no_row_is_removed() -> None:
    document = "חריג ניתוח שאינו הכרחי רפואית לא יחול אם הסיבה הרפואית אושרה בידי רופא החברה."
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.exceptions_to_exceptions",
            status="FOUND",
            answer_text=(
                "חריג מצב רפואי קודם – בכפוף לתקנות, ייתכן שבמקרים מסוימים המקרה מכוסה. "
                "חריג ניתוח שאינו הכרחי רפואית – לא חל אם הסיבה הרפואית אושרה בידי רופא החברה."
            ),
            evidence_text="חריג ניתוח שאינו הכרחי רפואית לא יחול אם הסיבה הרפואית אושרה בידי רופא החברה.",
        )
    )
    validate_answers(batch, document)
    assert batch.answers[0].answer_text == "חריג ניתוח שאינו הכרחי רפואית – לא חל אם הסיבה הרפואית אושרה בידי רופא החברה."


def test_list_numbering_and_scale_words_are_not_missing_numbers() -> None:
    document = "השתלת מח עצם עצמית - עד 150,000 ש\"ח. טיפול מיוחד בחו\"ל - עד 1,000,000 ש\"ח."
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.cap_exists",
            status="FOUND",
            answer_text="9) השתלה עצמית: עד 150 אלף ₪; 10) טיפול מיוחד: עד 1 מיליון ₪.\n11. אין תקרה נוספת.",
            evidence_text="השתלת מח עצם עצמית - עד 150,000 ש\"ח. טיפול מיוחד בחו\"ל - עד 1,000,000 ש\"ח.",
        )
    )
    assert validate_answers(batch, document) == {}
    assert batch.answers[0].status == "FOUND"


def test_scaled_number_missing_from_document_is_still_caught() -> None:
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.cap_exists",
            status="FOUND",
            answer_text="עד 300 אלף ₪.",
            evidence_text="השתלת מח עצם עצמית - עד 150,000 ש\"ח.",
        )
    )
    validate_answers(batch, "השתלת מח עצם עצמית - עד 150,000 ש\"ח.")
    assert batch.answers[0].status == "AMBIGUOUS"


def test_inline_list_numbers_and_comma_lists_are_not_figures() -> None:
    document = "מקרה הביטוח אינו כולל CIN1, CIN2, CIN3 וטיפולי ריפוי בעיסוק."
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.exclusions",
            status="FOUND",
            answer_text="7. גידולים טרום ממאירים (CIN1,2,3); 8. טיפולי ריפוי בעיסוק",
            evidence_text="מקרה הביטוח אינו כולל CIN1, CIN2, CIN3 וטיפולי ריפוי בעיסוק.",
        )
    )
    assert validate_answers(batch, document) == {}


def test_inline_numbering_after_a_full_stop_is_not_a_figure() -> None:
    document = "פוליפים במעי. MGUS. מחלה שטחית ב-T-cell lymphoma."
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.exclusions",
            status="FOUND",
            answer_text="9. פוליפים במעי. 10. MGUS. 11. מחלה שטחית ב-T-cell lymphoma.",
            evidence_text="פוליפים במעי. MGUS. מחלה שטחית ב-T-cell lymphoma.",
        )
    )
    assert validate_answers(batch, document) == {}


def test_age_only_in_premium_context_is_not_an_end_age() -> None:
    # Review round 2: Migdal 2360's "עד גיל 66 ... 66 הפרמיה קבועה" and a "66 ואילך" premium row.
    document = (
        "עלות הביטוח: עד גיל 66 הפרמיה משתנה. מגיל 66 הפרמיה קבועה. 61-65 497.4 66 ואילך 743.5. "
        "הכיסוי יסתיים בתום תקופת הביטוח. גיל 75 הוא גיל ההצטרפות המרבי לפי תעריף 75."
    )
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.termination_conditions",
            status="FOUND",
            answer_text="הכיסוי מסתיים בהגיעו של המבוטח לגיל 66; בתום תקופת הביטוח.",
            evidence_text="הכיסוי יסתיים בתום תקופת הביטוח.",
        ),
        QuestionAnswerItem(
            question_id="base.age_limitations",
            status="FOUND",
            answer_text="הכיסוי חל עד גיל 66 ואילך (לפי תעריפי הפרמיה).",
            evidence_text="עלות הביטוח: עד גיל 66 הפרמיה משתנה.",
        ),
    )
    validate_answers(batch, document)
    assert batch.answers[0].answer_text == "בתום תקופת הביטוח."
    assert batch.answers[1].status == "NOT_FOUND"


def test_real_end_age_is_kept() -> None:
    document = "הכיסוי יסתיים בהגיע המבוטח לגיל 75. דמי הביטוח לפי טבלה: 61-65 497.4 66 ואילך 743.5."
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.age_limitations",
            status="FOUND",
            answer_text="הכיסוי מסתיים בגיל 75.",
            evidence_text="הכיסוי יסתיים בהגיע המבוטח לגיל 75.",
        )
    )
    assert validate_answers(batch, document) == {}


def test_suicide_exclusion_is_not_a_qualifying_period() -> None:
    # Direct 62/03 (client review round 3): the first-year suicide exclusion
    # came back as a one-year qualifying period.
    document = "מות המבוטח מכל סיבה שהיא, למעט התאבדות המבוטח בשנת הביטוח הראשונה."
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.qualifying_period_exists",
            status="FOUND",
            answer_text="כן, קיימת תקופת אכשרה של שנה אחת לעניין התאבדות בלבד.",
            evidence_text="למעט התאבדות המבוטח בשנת הביטוח הראשונה",
        ),
        QuestionAnswerItem(
            question_id="base.qualifying_period_details",
            status="FOUND",
            answer_text="תקופת אכשרה של 90 יום מתחילת הביטוח; התאבדות מוחרגת בשנה הראשונה.",
            evidence_text="למעט התאבדות המבוטח בשנת הביטוח הראשונה",
        ),
    )
    validate_answers(batch, document + " 90 יום")
    assert batch.answers[0].status == "NOT_FOUND"
    assert batch.answers[0].answer_text is None
    assert batch.answers[1].answer_text == "תקופת אכשרה של 90 יום מתחילת הביטוח"


def test_suicide_window_is_not_an_exception_to_the_exclusion() -> None:
    # Harel 481 (round 3): "suicide is excluded only within the first year"
    # is the exclusion itself; a real exception ("unless ...") stays.
    document = "מות המבוטח עקב התאבדות בתוך שנה. נגרם בידי מוטב במתכוון. פוליסה קודמת."
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.exceptions_to_exceptions",
            status="FOUND",
            answer_text=(
                "1. חריג להתאבדות: החריג חל רק אם ההתאבדות הייתה בתוך שנה מיום תחילת הביטוח.\n"
                "2. במקרה שמוטב גרם במתכוון למוות, חלקו ישולם למוטבים אחרים."
            ),
            evidence_text="מות המבוטח עקב התאבדות בתוך שנה",
        ),
    )
    validate_answers(batch, document)
    assert batch.answers[0].answer_text == "במקרה שמוטב גרם במתכוון למוות, חלקו ישולם למוטבים אחרים."
    real = _batch(
        QuestionAnswerItem(
            question_id="base.exceptions_to_exceptions",
            status="FOUND",
            answer_text="התאבדות מוחרגת בשנה הראשונה, אלא אם הפוליסה היא המשך לפוליסה קודמת.",
            evidence_text="פוליסה קודמת",
        ),
    )
    assert validate_answers(real, document) == {}


def test_tidy_answer_makes_same_wording_read_the_same():
    from core.questions.validation import tidy_answer

    # client review round 5: Ayalon 1326 / Harel 512 print the same definition
    assert tidy_answer("base.insured_event", "מקרה הביטוח הוא מצבו הרפואי של המבוטח.") == "מצבו הרפואי של המבוטח."
    assert (
        tidy_answer(
            "base.covered_scope",
            "השתלה אצל נותן שירות שבהסכם: כיסוי מלא להוצאות המפורטות בסעיף 4.1, שיפוי מוגבל להוצאות "
            "בסעיפים 4.2.2 עד 4.2.7, פיצוי כמפורט בסעיף 4.3, עד 1,000,000 ש\"ח.",
        )
        == "השתלה אצל נותן שירות שבהסכם: כיסוי מלא, שיפוי מוגבל, פיצוי, עד 1,000,000 ש\"ח."
    )
    assert tidy_answer("base.covered_scope", "כיסוי לניתוחים לפי סעיף 3 בפוליסה") == "כיסוי לניתוחים בפוליסה"
    assert (
        tidy_answer("base.insurance_amount_details", "עד 150,000 ש\"ח.\nצמוד למדד (מדד בסיס 13396, פברואר 2023).")
        == "עד 150,000 ש\"ח.\nהסכומים צמודים למדד."
    )
    # other questions keep section numbers
    assert tidy_answer("base.exclusions", "כמפורט בסעיף 4.1") == "כמפורט בסעיף 4.1"


def test_side_payments_of_a_reimbursement_appendix_are_extensions():
    from core.questions.schema import QuestionAnswerBatch, QuestionAnswerItem
    from core.questions.validation import validate_answers

    calc = (
        "שיפוי: החזר הוצאות בפועל עד התקרות.\n"
        "פיצוי חד-פעמי: 350,000 ש\"ח להשתלה ללא השתתפות המבטח.\n"
        "קצבה חודשית: 4,500 ש\"ח למועמד להשתלה."
    )
    batch = QuestionAnswerBatch(
        answers=[
            QuestionAnswerItem(question_id="base.benefit_calculation", status="FOUND", answer_text=calc, evidence_page=2),
            QuestionAnswerItem(question_id="base.extensions_exist", status="NOT_FOUND"),
        ],
        additional_findings=[],
    )
    notes = validate_answers(batch, "שיפוי 350,000 4,500 קצבה חודשית")
    ext = batch.answers[1]
    assert ext.status == "FOUND" and "base.extensions_exist" in notes
    assert ext.answer_text.splitlines() == calc.splitlines()[1:]
    # a lump-sum appendix (no reimbursement first) is left alone
    batch.answers[0].answer_text = "פיצוי חד-פעמי: 100% מסכום הביטוח.\nקצבה חודשית: 1,000 ש\"ח."
    batch.answers[1].status, batch.answers[1].answer_text = "NOT_FOUND", None
    validate_answers(batch, "100% 1,000")
    assert batch.answers[1].status == "NOT_FOUND"


def test_year_with_glued_footnote_mark_counts_as_mentioned():
    from core.fingerprint.parsers import numbers_mentioned

    assert "2004" in numbers_mentioned('מצב רפואי קודם), התשס"ד;22004-')


def test_benefit_calculation_mentioning_deductible_stays_found() -> None:
    # Round 5: a second _AMOUNT_QUESTIONS (for tidy_answer) shadowed the
    # deductible check's set and downgraded every calculation that subtracts
    # the deductible. Only the sum-insured questions get that check.
    document = "התגמול הוא שיפוי ההוצאות בפועל בניכוי השתתפות עצמית של 5,000 ₪ לכל מקרה ביטוח."
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.benefit_calculation",
            status="FOUND",
            answer_text="שיפוי ההוצאות בפועל, בניכוי השתתפות עצמית של 5,000 ₪ לכל מקרה ביטוח.",
            evidence_text=document,
        ),
        QuestionAnswerItem(
            question_id="base.insurance_amount_details",
            status="FOUND",
            answer_text="השתתפות עצמית של 5,000 ₪.",
            evidence_text=document,
        ),
    )
    validate_answers(batch, document)
    assert batch.answers[0].status == "FOUND"
    assert batch.answers[1].status == "AMBIGUOUS"


def test_exceptions_derived_from_except_clauses_in_exclusions() -> None:
    document = "הפלה, למעט הפלה הנדרשת מסיבה רפואית. התאבדות, למעט לאחר שנה. מלחמה."
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.exclusions",
            status="FOUND",
            answer_text=(
                "1. ניתוח מסיבות של הפלה, למעט הפלה הנדרשת מסיבה רפואית;\n"
                "2. התאבדות, למעט לאחר שנה;\n3. פעולת מלחמה."
            ),
            evidence_text=document,
        ),
        QuestionAnswerItem(question_id="base.exceptions_to_exceptions", status="NOT_FOUND"),
    )
    reasons = validate_answers(batch, document)
    exceptions = batch.answers[1]
    assert exceptions.status == "FOUND"
    assert exceptions.answer_text == "ניתוח מסיבות של הפלה, למעט הפלה הנדרשת מסיבה רפואית."
    assert "except" in reasons["base.exceptions_to_exceptions"]


def test_deductible_clause_dropped_from_sum_insured_answer() -> None:
    from core.questions.validation import tidy_answer

    text = "השתתפות עצמית של 5,000 ₪; טיפול מחליף ניתוח שלא בהסדר: עד הסכום באתר החברה; התייעצות עד 800 ₪."
    assert tidy_answer("base.insurance_amount_details", text) == (
        "טיפול מחליף ניתוח שלא בהסדר: עד הסכום באתר החברה; התייעצות עד 800 ₪."
    )
    only_deductible = "ההשתתפות העצמית היא 5,000 ₪."
    assert tidy_answer("base.insurance_amount_details", only_deductible) == only_deductible
    assert tidy_answer("base.deductible_exists", text) == text


def test_absence_answer_with_no_clause_to_quote_stays_found() -> None:
    # Harel 481 / Menorah 689: "אין השתתפות עצמית" was shown as "לא חד-משמעי"
    # because its evidence says the appendix does not mention one.
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.deductible_exists",
            status="FOUND",
            answer_text="אין השתתפות עצמית",
            evidence_text="אין אזכור להשתתפות עצמית בנספח",
        )
    )
    validate_answers(batch, _DOCUMENT)
    assert batch.answers[0].status == "FOUND"


def test_positive_answer_with_absence_evidence_is_still_checked() -> None:
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.deductible_exists",
            status="FOUND",
            answer_text="קיימת השתתפות עצמית של 5,000 ש\"ח למקרה",
            evidence_text="לא מוזכר במפורש אבל משתמע מסעיף ההחזרים בפוליסה",
        )
    )
    validate_answers(batch, _DOCUMENT)
    assert batch.answers[0].status == "AMBIGUOUS"


_DIRECT_189 = (
    "יתרת ההלוואה - סכום הכסף שיהיה המבוטח חייב למלווה בגין ההלוואה במועד קרות מקרה הביטוח, "
    "בהתאם ללוח הסילוקין. הפוליסה תסתיים במועד פרעון ההלוואה על ידי המבוטח או בחלוף 15 שנה "
    "מיום תחילת הביטוח, לפי המוקדם מביניהם. 12 חודשי פיגור."
)


def test_policy_term_is_not_an_age_limit() -> None:
    # Direct 189/01 (pilot 2026-12-21): the model wrote the term as the age limit twice.
    batch = _batch(
        QuestionAnswerItem(
            question_id="base.age_limitations",
            status="FOUND",
            answer_text="תקופת הביטוח מסתיימת במועד פרעון ההלוואה או בחלוף 15 שנה מיום תחילת הביטוח, לפי המוקדם",
            evidence_text="הפוליסה תסתיים במועד פרעון ההלוואה על ידי המבוטח או בחלוף 15 שנה",
        ),
        QuestionAnswerItem(
            question_id="base.age_limitations",
            status="FOUND",
            answer_text="הכיסוי מסתיים בתום שנת הביטוח שבה מלאו למבוטח 75 שנים, ולא יאוחר מ-15 שנה מיום תחילת הביטוח.",
            evidence_text="מלאו למבוטח 75 שנים",
        ),
    )
    validate_answers(batch, _DIRECT_189 + " 75")
    assert batch.answers[0].status == "NOT_FOUND"
    assert batch.answers[1].status == "FOUND"


def test_loan_balance_is_the_one_at_the_insured_event() -> None:
    batch = _batch(
        QuestionAnswerItem(
            question_id="mortgage.payout_basis",
            status="FOUND",
            answer_text="משולם למוטב הבלתי חוזר חלק יחסי מיתרת ההלוואה כפי שנקבעה ביום תחילת תקופת הביטוח, כולל 12 חודשי פיגור.",
            evidence_text="סכום הכסף שיהיה המבוטח חייב למלווה בגין ההלוואה במועד קרות מקרה הביטוח",
        )
    )
    validate_answers(batch, _DIRECT_189)
    assert batch.answers[0].answer_text == (
        "משולם למוטב הבלתי חוזר חלק יחסי מיתרת ההלוואה במועד קרות מקרה הביטוח, כולל 12 חודשי פיגור."
    )
    # A document that fixes the balance at the start keeps the wording.
    batch.answers[0].answer_text = "חלק יחסי מיתרת ההלוואה כפי שנקבעה ביום תחילת הביטוח."
    validate_answers(batch, "יתרת ההלוואה ביום תחילת הביטוח לפי לוח הסילוקין.")
    assert "כפי שנקבעה ביום תחילת" in batch.answers[0].answer_text


def test_nuclear_only_exclusion_is_not_a_war_exclusion() -> None:
    # Direct 216/02 (pilot 2026-12-21): "exclusions for accidents and war" over a nuclear-only list.
    document = "החריגים: קרינה מייננת, זיהום רדיואקטיבי, תהליכים גרעיניים, חומר גרעיני מלחמתי או פסולת גרעינית."
    answer = "קיימים חריגים לתאונות ופעולות מלחמה: קרינה מייננת, חומר גרעיני מלחמתי או פסולת גרעינית."
    batch = _batch(QuestionAnswerItem(
        question_id="base.accident_war_military_exclusions", status="FOUND",
        answer_text=answer, evidence_text="חומר גרעיני מלחמתי",
    ))
    validate_answers(batch, document)
    assert batch.answers[0].answer_text == (
        "אין חריג מלחמה בנספח. קיימים חריגים לתאונות: קרינה מייננת, חומר גרעיני מלחמתי או פסולת גרעינית."
    )
    # A document with a war exclusion keeps the answer.
    batch.answers[0].answer_text = answer
    validate_answers(batch, document + " פעולות מלחמה או איבה.")
    assert batch.answers[0].answer_text == answer


def test_answer_that_already_denies_a_war_exclusion_is_kept() -> None:
    answer = "אין פירוט בנספח לגבי חריגים למלחמה, איבה או שירות צבאי."
    batch = _batch(QuestionAnswerItem(
        question_id="base.accident_war_military_exclusions", status="FOUND", answer_text=answer, evidence_text="",
    ))
    validate_answers(batch, "אין תקופת אכשרה למקרה ביטוח הנובע באופן ישיר מתאונה.")
    assert batch.answers[0].answer_text == answer


def test_deductible_misread_as_a_refund_is_removed() -> None:
    """Harel 516 (audit 2026-12-21): the 5,000 the insured pays became "פיצוי: החזר"."""
    from core.questions.validation import drop_unsupported_claims

    doc = "בגין ביצוע ניתוח קיימת השתתפות עצמית בגובה 5,000 ₪ (צמוד), כמפורט בסעיף 4.5."
    answer = "שיפוי: הוצאות רפואיות עד התקרות; פיצוי: החזר השתתפות עצמית בגובה 5,000 ₪ צמוד למקרה ביטוח."
    assert drop_unsupported_claims("base.benefit_type", answer, doc) == "שיפוי: הוצאות רפואיות עד התקרות."
    real = doc + " המבטח ישפה את המבוטח בשל ההשתתפות העצמית ששילם בשב\"ן."
    assert drop_unsupported_claims("base.benefit_type", answer, real) == answer
    negated = "אין השתתפות עצמית, ולכן אין מקרים של ויתור או החזר השתתפות עצמית."
    assert drop_unsupported_claims("surgeries.deductible_waiver", negated, "ללא השתתפות עצמית 5,000") == negated


def test_refund_without_amount_is_removed_only_when_the_document_has_no_refund() -> None:
    """Harel 515 (audit 2026-12-21): a SHABAN product on the same disclosure page has a
    5,000 deductible; the answer invented an amount-less "החזר השתתפות עצמית"."""
    from core.questions.validation import drop_unsupported_claims

    doc = ("ביטוח ניתוחים משלים שב\"ן כולל השתתפות עצמית בגובה 5,000 ₪ (צמוד). "
           "כיסוי לניתוח בניכוי השתתפות עצמית למקרה ביטוח.")
    answer = "שיפוי: הוצאות ניתוח עד התקרות; פיצוי חד-פעמי: החזר השתתפות עצמית בגין ביטוח ניתוחים משלים שב\"ן."
    assert drop_unsupported_claims("base.benefit_type", answer, doc) == "שיפוי: הוצאות ניתוח עד התקרות."
    real = doc + " בניתוח שמומן בשב\"ן, תשלם החברה את ההשתתפות העצמית ששולמה."
    assert drop_unsupported_claims("base.benefit_type", answer, real) == answer


def test_template_change_sentence_kept_when_renewal_may_change_terms() -> None:
    """AIG Extra Care 13.1: "החידוש יכול שיהיה באותם תנאים או בתנאים שונים"."""
    from core.questions.validation import drop_unsupported_claims

    doc = "אחת לשנתיים תחודש הפוליסה מאליה. החידוש יכול שיהיה באותם תנאים או בתנאים שונים."
    answer = "מתחדשת אחת לשנתיים; המבטח רשאי לשנות את התנאים או דמי הביטוח בחידוש."
    assert drop_unsupported_claims("base.policy_term_renewal", answer, doc) == answer


def test_template_insurer_may_change_sentence_is_removed() -> None:
    from core.questions.validation import drop_unsupported_claims

    doc = "מתחדשת כל שנתיים כמפורט בסעיף 10 לתוכנית תנאים כלליים."
    answer = "תקופת הביטוח היא שנתיים; המבטח רשאי לשנות את התנאים או דמי הביטוח בחידוש."
    assert drop_unsupported_claims("base.policy_term_renewal", answer, doc) == "תקופת הביטוח היא שנתיים."
    joined = "מתחדשת כל שנתיים בהתאם לתנאים הכלליים, והמבטח רשאי לשנות את התנאים או דמי הביטוח בחידוש."
    assert drop_unsupported_claims("base.policy_term_renewal", joined, doc) == "מתחדשת כל שנתיים בהתאם לתנאים הכלליים."
    detailed = "החברה רשאית לשנות את הפרמיה בכפוף לאישור המפקח והודעה של 30 יום."
    assert drop_unsupported_claims("base.policy_term_renewal", detailed, doc) == detailed
    assert drop_unsupported_claims("base.policy_term_renewal", answer, doc + " החברה רשאית לשנות את דמי הביטוח.") == answer
    assert drop_unsupported_claims("base.limitations", answer, doc) == answer


def test_invented_congenital_exclusion_is_removed() -> None:
    from core.questions.validation import drop_unsupported_claims

    doc = "באירוע ביטוחי בגין מצב רפואי קודם וכן, במקרים המפורטים בסעיף 6 לתוכנית זו."
    q = "base.congenital_preexisting_exclusions"
    answer = "קיים חריג למצב רפואי קודם (כולל מחלות ומומים מלידה) המפורט בסעיף 6 לתוכנית."
    assert drop_unsupported_claims(q, answer, doc) == (
        "אין בנספח חריג למחלה או מום מלידה או למחלה תורשתית. קיים חריג למצב רפואי קודם המפורט בסעיף 6 לתוכנית.")
    assert drop_unsupported_claims(q, answer, doc + " מום מלידה מוחרג.") == answer
    denied = "אין חריג למום מלידה; קיים חריג מצב רפואי קודם."
    assert drop_unsupported_claims(q, denied, doc) == denied


def test_status_word_as_answer_text_is_not_shown() -> None:
    # Menorah 689 (audit 2026-12-22): status FOUND, answer text "NOT_FOUND."
    batch = _batch(
        QuestionAnswerItem(question_id="base.age_limitations", status="FOUND", answer_text="NOT_FOUND.", evidence_text=None)
    )
    reasons = validate_answers(batch, _DOCUMENT)
    assert batch.answers[0].status == "NOT_FOUND"
    assert batch.answers[0].answer_text is None
    assert "base.age_limitations" in reasons


def test_found_without_text_shows_the_quote_or_nothing() -> None:
    batch = _batch(
        QuestionAnswerItem(question_id="base.waiting_period_details", status="FOUND", answer_text=None,
                           evidence_text="תקופת המתנה: אין"),
        QuestionAnswerItem(question_id="base.qualifying_period_details", status="FOUND", answer_text="  ",
                           evidence_text=None),
    )
    validate_answers(batch, _DOCUMENT)
    assert batch.answers[0].answer_text == 'בנספח: "תקופת המתנה: אין"'
    assert batch.answers[1].status == "NOT_FOUND"


def test_real_answer_mentioning_status_word_is_kept() -> None:
    batch = _batch(
        QuestionAnswerItem(question_id="base.exclusions", status="FOUND",
                           answer_text="התאבדות תוך שנה מתחילת הביטוח.", evidence_text="התאבדות תוך שנה")
    )
    validate_answers(batch, "החברה פטורה אם נגרם מות המבוטח עקב התאבדות תוך שנה מיום תחילת הביטוח.")
    assert batch.answers[0].status == "FOUND"


# ---------- global guardrails (client, 2026-12-25: #7 Clal 2670, #40 Phoenix 9629) ----------
from core.questions.validation import (  # noqa: E402
    GENERAL_TERMS_NOTE,
    apply_global_guardrails,
    claims_deduction,
    defers_to_general_terms,
    document_deducts,
    renewal_only_after_cancellation,
)

_CLAL_2670 = ("ראה סעיף 'חריגים כלליים וחריג מצב רפואי קודם' לתנאים הכלליים. תשלומי הוראת קבע ינוכו בעשירי לכל חודש. "
              "2.2 פיצוי בגין מקרה סרטן מוקדם: בנוסף לאמור לעיל, יהיה המבוטח זכאי לפיצוי חד פעמי בשיעור של 15% מתגמולי הביטוח")


def test_general_terms_deferral_detected() -> None:
    assert defers_to_general_terms(_CLAL_2670)
    # a PDF that holds its own general exclusions (suicide, drugs, war ...) does not defer
    assert not defers_to_general_terms(_CLAL_2670 + " התאבדות, שימוש בסמים, פעולת מלחמה או איבה, קרינה רדיואקטיבית")


def test_congenital_none_becomes_general_terms_note() -> None:
    out = apply_global_guardrails("base.congenital_preexisting_exclusions",
                                  "קיים חריג מצב רפואי קודם כללי. אין חריג למחלה או מום מלידה או למחלה תורשתית מפורט בנספח.", _CLAL_2670)
    assert "אין חריג למחלה" not in out and GENERAL_TERMS_NOTE in out


def test_invented_deduction_dropped_but_negation_kept() -> None:
    assert not document_deducts(_CLAL_2670)  # the premium debit "ינוכו" is not a benefit deduction
    out = apply_global_guardrails("critical_illness.partial_offset",
                                  "15% עד 50,000 ₪, רק לפני מקרה ראשון, מנוכה מהפיצוי המלא.", _CLAL_2670)
    assert out == "15% עד 50,000 ₪, רק לפני מקרה ראשון."
    assert not claims_deduction("הפיצוי החלקי אינו מנוכה מהתשלום המלא")
    assert claims_deduction("הפיצוי החלקי מנוכה מהתשלום המלא")


def test_termination_events_are_not_exclusions() -> None:
    text = ("התאבדות בתוך שנה מיום חידוש הפוליסה; מות המבוטח בידי מוטב; אי תשלום פרמיה במועד; "
            "הסתרה בכוונת מרמה במילוי הצהרת הבריאות; ביטול הפוליסה; פירעון ההלוואה המבוטחת.")
    out = apply_global_guardrails("base.exclusions", text, "")
    assert "אי תשלום" not in out and "ביטול הפוליסה" not in out and "פירעון" not in out
    assert "התאבדות" in out and "בידי מוטב" in out and "מרמה" in out
    # nothing to drop: the text is left as it was (no stray full stop)
    same = "מות המבוטח במתכוון; התאבדות בתוך שנה מיום חידוש הפוליסה"
    assert apply_global_guardrails("base.exclusions", same, "") == same


def test_reinstatement_is_not_renewal() -> None:
    phoenix = "7. חידוש הפוליסה: בוטלה הפוליסה על ידי החברה רשאי המבוטח לדרוש את חידושה. מיום ביטול הפוליסה טרם חלפו שלושה חודשים"
    assert renewal_only_after_cancellation(phoenix)
    out = apply_global_guardrails("base.policy_term_renewal", "תקופת הביטוח בדף פרטי הביטוח; הפוליסה מתחדשת; המבטח רשאי לשנות.", phoenix)
    assert "הפוליסה מתחדשת" not in out and "לא חידוש אוטומטי" in out
    # a periodic renewal is a renewal, even with "ביטול" right after it (Clal 4154)
    clal = "תקופת הביטוח מתחדשת כל שנתיים. ראה סעיף 'שינוי דמי הביטוח ותנאים' וסעיף 'ביטול הביטוח'"
    assert not renewal_only_after_cancellation(clal)


# ---------- verdict guardrails (client, 2026-12-25: #4 Ayalon 1346, #17 Hachshara 532) ----------
from core.questions.validation import subject_to_general_terms  # noqa: E402

_AYALON_1346 = ("נספח זה כפוף לתנאים הכלליים של נספח 512 ובהתאם לתנאים, סייגים וחריגים המפורטים בתנאים הכלליים. "
                "8. חריגים: לא תשולם תגמולי ביטוח בגין מקרה ביטוח שנגרם עקב התאבדות או ניסיון התאבדות.")


def test_subject_to_general_terms_detected() -> None:
    assert subject_to_general_terms(_AYALON_1346)
    # a document that holds its own General Terms chapter is not flagged (AIG Bitachon TOC "פרק ד 5 תנאים כלליים")
    assert not subject_to_general_terms("פרק ד\n5\n תנאים כלליים\n" + _AYALON_1346)
    assert not subject_to_general_terms("8. חריגים: התאבדות, שימוש בסמים.")


def test_subject_to_general_terms_congenital_note() -> None:
    out = apply_global_guardrails("base.congenital_preexisting_exclusions",
                                  "אין חריג למחלה או מום מלידה בנספח", _AYALON_1346)
    assert "אין חריג" not in out
    assert out == "חריג מחלה מלידה / תורשתית: " + GENERAL_TERMS_NOTE + "."
    # a vague "no detail on the time limit" is not a denial of the exclusion and is kept
    keep = "אין פירוט על הגבלת זמן לחריג מצב רפואי קודם"
    assert keep in apply_global_guardrails("base.congenital_preexisting_exclusions", keep, _AYALON_1346)


# ---------- consultation cap wording (client, 2026-12-26, #21 Harel 462 §3.1) ----------
from core.questions.validation import consultation_cap, fix_consultation_cap  # noqa: E402

_HAREL_462 = "3.1 שלוש התייעצויות בכל שנת ביטוח ועד לסך של 1500 ₪ להתייעצות (לפי מדד 12354) אצל רופא שאין לגביו הסדר"


def test_consultation_cap_per_consultation() -> None:
    assert consultation_cap(_HAREL_462) == (3, 1500)
    assert fix_consultation_cap("קיימות תקרות: 1,500 ₪ להתייעצות בשנה; 30 ימי אשפוז", _HAREL_462) == \
        "קיימות תקרות: 3 התייעצויות בשנה, עד 1,500 ₪ להתייעצות; 30 ימי אשפוז"
    assert fix_consultation_cap("ולגבי התייעצויות - עד 1,500 ₪ בשנה.", _HAREL_462) == \
        "ולגבי התייעצויות - 3 התייעצויות בשנה, עד 1,500 ₪ להתייעצות."
    # correct wording, another amount, or no per-consultation cap in the document: unchanged
    ok = "תקרה של 1,500 ₪ להתייעצות (3 התייעצויות בשנה)"
    assert fix_consultation_cap(ok, _HAREL_462) == ok
    assert fix_consultation_cap("התייעצויות עד 2,000 ₪ בשנה", _HAREL_462) == "התייעצויות עד 2,000 ₪ בשנה"
    assert fix_consultation_cap("התייעצויות עד 1,500 ₪ בשנה", "התייעצויות עד 1,500 ₪ בשנה") == "התייעצויות עד 1,500 ₪ בשנה"
    assert "3 התייעצויות בשנה" in apply_global_guardrails("base.cap_exists", "תקרה של 1,500 ₪ להתייעצות בשנה.", _HAREL_462)


def test_cancellation_option_is_termination_not_exclusion() -> None:
    # client 2026-12-27 (#47): "אפשרות ביטול פוליסה" is procedural - a termination item, never an exclusion or an advantage.
    from core.questions.validation import TERMINATION_ITEM
    assert TERMINATION_ITEM.match("אפשרות ביטול הפוליסה על ידי המבוטח")
    assert TERMINATION_ITEM.match("זכות לביטול הפוליסה")
