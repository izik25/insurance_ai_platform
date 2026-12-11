"""Review round 5 (Ayalon 1326 vs Harel 512): the 'rest of the table' rows."""

from core.questions.answer_scope import (
    TRANSPLANT_LAW_LIMITATION,
    apply_scope_backstops,
    clean_age_limits,
    clean_exceptions,
    clean_termination,
    complete_condition_list,
)
from core.questions.schema import QuestionAnswerBatch, QuestionAnswerItem

ELIGIBILITY = (
    "טיפול מיוחד מחוץ לישראל: נדרשת חוות דעת של רופא מומחה, ושמתקיימים בו לפחות שניים מארבעת התנאים: "
    "(1) שירותי הרפואה בישראל אינם מספקים את הטיפול; (2) הטיפול חיוני להצלת חיי המבוטח; "
    "(3) זמן ההמתנה בישראל ארוך; (4) סיכויי ההצלחה בחו\"ל גבוהים משמעותית."
)


def _item(qid: str, text: str | None, status: str = "FOUND") -> QuestionAnswerItem:
    return QuestionAnswerItem(question_id=qid, status=status if text else "NOT_FOUND", answer_text=text)


def test_exclusions_given_as_termination_are_dropped() -> None:
    text = (
        "הכיסוי מסתיים במקרה מקרה הביטוח אירע לפני תחילת הביטוח, לאחר תום תקופת הביטוח או במהלך "
        "תקופת האכשרה; וכן עם הפסקת חברות המבוטח בשב\"ן ללא מעבר לפוליסת המשך תוך 60 יום."
    )
    assert clean_termination(text) == "הכיסוי מסתיים: עם הפסקת חברות המבוטח בשב\"ן ללא מעבר לפוליסת המשך תוך 60 יום."


def test_termination_that_is_only_exclusions_or_end_of_term_is_empty() -> None:
    assert clean_termination(
        "הכיסוי מסתיים במקרה שבו מקרה הביטוח אירע לפני תחילת הביטוח, לאחר תום תקופת הביטוח או במהלך תקופת האכשרה."
    ) == ""
    assert clean_termination("הכיסוי מסתיים בתום תקופת הביטוח, או במהלך תקופת האכשרה.") == ""


def test_premium_table_ages_are_not_age_limits() -> None:
    assert clean_age_limits("דמי הביטוח משתנים לפי גיל: עד גיל 20, 21-30, ... 66 ומעלה.") == ""
    assert clean_age_limits("מגבלת גיל אינה מפורטת בנספח זה.") == ""
    assert clean_age_limits("גיל הצטרפות מרבי 70 ומעלה אינו מתקבל.") != ""


def test_question_echo_is_not_an_exception() -> None:
    echo = (
        "החריגים כוללים מקרים מוחרגים, אך קיימים מקרים שבהם החריג אינו חל, כלומר מקרים שמוחרגים אבל "
        "בתנאי מסוים בכל זאת מכוסים."
    )
    assert clean_exceptions(echo) == ""
    assert clean_exceptions("טיפולים קוסמטיים מוחרגים, אך לא מוזכר מקרה שבו חריג זה אינו חל.") == ""


def test_real_exception_survives_and_echo_lead_is_cut() -> None:
    text = (
        "קיימים מקרים שבהם חריג מסוים אינו חל, כלומר מקרה שמוחרג אבל בתנאי מסוים בכל זאת מכוסה. "
        "למשל: חריג של מקרה ביטוח שארע במהלך תקופת אכשרה אינו חל אם מקרה הביטוח נגרם בשל תאונה."
    )
    assert clean_exceptions(text) == "חריג של מקרה ביטוח שארע במהלך תקופת אכשרה אינו חל אם מקרה הביטוח נגרם בשל תאונה."
    plain = "חריג ניתוח שאינו הכרחי רפואית – לא חל אם הסיבה הרפואית אושרה בידי רופא החברה."
    assert clean_exceptions(plain) == plain


def test_threshold_in_covered_events_gets_the_full_list() -> None:
    events = (
        "השתלה כפי שהוגדרה בסעיף 2.1 וטיפול מיוחד מחוץ לישראל כפי שהוגדר בסעיף 2.3 "
        "(טיפול רפואי מחוץ לישראל המחייב אישור רפואי ועמידה בשני תנאים לפחות מתוך ארבעה)."
    )
    new = complete_condition_list(events, ELIGIBILITY)
    assert "ועמידה בשניים לפחות מארבעת התנאים: (1) שירותי הרפואה" in new
    assert "(4) סיכויי ההצלחה" in new
    assert new.count("(") == new.count(")")
    referenced = "טיפול רפואי מחוץ לישראל המחייב עמידה בשניים לפחות מהתנאים המפורטים בסעיף 1.4."
    assert "(1) שירותי הרפואה" in complete_condition_list(referenced, ELIGIBILITY)


def test_threshold_keeps_the_documents_own_wording() -> None:
    # Menorah 704 says "two of the conditions" without "at least".
    own = ELIGIBILITY.replace("לפחות שניים מארבעת", "שניים מארבעת")
    new = complete_condition_list("טיפול מיוחד בשניים מתוך ארבעה תנאים מפורטים.", own)
    assert "בשניים מארבעת התנאים: (1)" in new and "לפחות" not in new


def test_batch_moves_transplant_law_and_derives_the_accident_exception() -> None:
    batch = QuestionAnswerBatch(answers=[
        _item("base.eligibility_conditions", ELIGIBILITY),
        _item("base.claim_requirements",
              "לפני מתן שיפוי או פיצוי למימון השתלה, יבחן המבטח אם ההשתלה בוצעה בהתאם להוראות חוק השתלת אברים."),
        _item("base.limitations", None),
        _item("base.exclusions", "מקרה ביטוח שאירע במהלך תקופת האכשרה; טיפולים נפשיים."),
        _item("base.qualifying_period_exists", "קיימת תקופת אכשרה של 90 ימים, למעט אם מקרה הביטוח נגרם בשל תאונה."),
        _item("base.exceptions_to_exceptions", None),
        _item("base.termination_conditions", "הכיסוי מסתיים בתום תקופת הביטוח או במהלך תקופת האכשרה."),
    ])
    reasons = apply_scope_backstops(batch)
    by_id = {a.question_id: a for a in batch.answers}
    assert by_id["base.limitations"].answer_text == TRANSPLANT_LAW_LIMITATION
    assert by_id["base.claim_requirements"].status == "NOT_FOUND"
    assert by_id["base.exceptions_to_exceptions"].answer_text == (
        "חריג מקרה ביטוח בתקופת האכשרה אינו חל על מקרה ביטוח שנגרם בשל תאונה."
    )
    assert by_id["base.termination_conditions"].status == "NOT_FOUND"
    assert set(reasons) >= {"base.limitations", "base.claim_requirements", "base.exceptions_to_exceptions"}


def test_insurer_participation_is_not_a_deductible() -> None:
    misread = QuestionAnswerItem(
        question_id="base.deductible_exists", status="FOUND", answer_text="אין השתתפות עצמית.",
        evidence_text="השתלה שבוצעה מחוץ לישראל, ללא השתתפות המבטח - פיצוי חד פעמי בסך 350,000 ש\"ח;",
    )
    explicit = QuestionAnswerItem(
        question_id="base.deductible_exists", status="FOUND", answer_text="אין השתתפות עצמית.",
        evidence_text="פוליסת ניתוחים ללא השתתפות עצמית",
    )
    batch = QuestionAnswerBatch(answers=[misread])
    assert "base.deductible_exists" in apply_scope_backstops(batch)
    assert batch.answers[0].status == "NOT_FOUND"
    batch = QuestionAnswerBatch(answers=[explicit])
    assert apply_scope_backstops(batch) == {}


def test_entry_age_from_the_premium_table_heading_is_kept() -> None:
    # Clal 4152 / Menorah 709: "סכומי הפרמיה עבור מבוטחים המצטרפים לפוליסה עד גיל 70".
    text = "הצטרפות לפוליסה עד גיל 70 (לפי טבלת דמי הביטוח)."
    assert clean_age_limits(text) == text
