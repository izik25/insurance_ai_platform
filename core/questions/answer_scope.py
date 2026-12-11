"""Answers that hold content from another question's section.

Client review round 5 (Ayalon 1326 vs Harel 512, 2026-12-10/11): "the rest of
the table is cumbersome and inaccurate". Two uniform-wording appendices showed
different rows because the model filled a question with what another section
says, differently on each side:

* termination_conditions listed the exclusion "an insured event before the
  start / after the end / during the qualifying period" and other exclusions
  (war, pre-existing condition...) - 23 of the 78 review appendices;
* age_limitations was read off the premium table ("מגיל 20 ועד גיל 66
  ומעלה", "age for the premium is set by...") - 18 appendices;
* exceptions_to_exceptions restated the exclusions, or echoed the question
  itself ("cases that are excluded but under a condition are still covered"),
  with no "except" in it;
* limitations held boilerplate ("subject to the general terms", "limited to
  the sums in sections 3.1-3.4") and the eligibility threshold again;
* the organ-transplant-law clause sat under limitations for Harel and under
  claim requirements for Ayalon;
* covered_events said "two of four conditions" without the four.

Each rule drops or moves only what belongs elsewhere; nothing is invented. A
question left with nothing becomes NOT_FOUND, which the page shows as "none".
"""

from __future__ import annotations

import re

from core.questions.schema import QuestionAnswerBatch, QuestionAnswerItem

# A period between digits ("סעיף 1.4", "2.5%") does not end a clause.
_SENTENCE = re.compile(r"(?:[^.;\n]|(?<=\d)\.(?=\d))+[.;]?")


def _pieces(text: str) -> list[str]:
    """Clauses: split at ; . and new lines, and at ", או" / ", ו" / ", אך"
    before another clause (the model joins several items with commas)."""
    out: list[str] = []
    for sentence in _SENTENCE.findall(text or ""):
        out.extend(
            re.split(
                r",\s*(?:או\s+|אך\s+|ו(?=(?:ב|ל|עם|אם)\S))|,\s*(?=(?:ב|ל)?(?:מקרה|מקרים|תום|מועד|סיום|ביטול|הפסקת|פטירת|מות)\b)",
                sentence,
            )
        )
    out = [re.sub(r"^(?:וכן|ו?בנוסף|או)\s+", "", p.strip(" ,;.\n")) for p in out if p and p.strip(" ,;.\n")]
    # "בנוסף" / "וכן" left alone by a split is not a clause.
    return [p for p in out if len(re.findall(r"[א-ת]{2,}", p)) >= 2 or re.search(r"\d", p)]


def _has_words(text: str) -> bool:
    return bool(re.search(r"[א-ת]{3,}", text or ""))


def _set_not_found(answer: QuestionAnswerItem) -> None:
    answer.status = "NOT_FOUND"
    answer.answer_text = None
    answer.evidence_text = None
    answer.evidence_page = None
    answer.evidence_section = None


# --- termination_conditions -------------------------------------------------

_TERMINATION_LEAD = re.compile(
    r"^\s*(?:תנאי\s+)?(?:הכיסוי(?:\s+הביטוחי)?\s+(?:מסתיים|יסתיים|יפוג|פוקע)|סיום\s+הכיסוי(?:\s+הוא)?)"
    r"(?:\s+(?:במקרים(?:\s+הבאים)?|כוללים))?\s*:?\s*"
)
_NOT_TERMINATION = re.compile(
    r"לפני\s+(?:יום\s+)?תחילת\s+ה?ביטוח|(?:במהלך|בתקופת|בתוך|בתום|סיום|במועד\s+סיום)\s+(?:תקופת\s+)?ה?אכשרה|"
    r"מקרה\s+ה?ביטוח\s+(?:ש)?(?:אירע|ארע|קרה)?\s*(?:לאחר|לפני)|קרות\s+מקרה\s+ה?ביטוח\s+לאחר|חריג|מלחמ|איבה|גרעיני|מצב\s+רפואי\s+קודם|ניסיוני|"
    r"מחקר|אסתטי|קוסמטי|שהייה\s+רוב|שוהה\s+רוב|רפואה\s+משלימה|נפשי|היריון|הריון|פוריות|עיקור|"
    r"אינו\s+מכוסה|אינו\s+חל|לא\s+מכוסה|^ו?לאחר\s+תום|ועוד$|^ועוד"
)
# Every policy ends at the end of its term or on cancellation; on their own
# these say nothing about this appendix.
_TRIVIAL_END = re.compile(
    r"^(?:ב|עם\s+)?(?:תום|סיום)\s+(?:תקופת\s+)?ה?ביטוח$|^(?:ב)?ביטול\s+ה?(?:ביטוח|פוליסה|תכנית)$|"
    r"^סיום\s+(?:ה)?פוליסה(?:\s+בתוקף)?$"
)


def clean_termination(text: str) -> str:
    lead = _TERMINATION_LEAD.match(text or "")
    body = text[lead.end():] if lead else text
    pieces = _pieces(body)
    kept = [p for p in pieces if not _NOT_TERMINATION.search(p)]
    if len(kept) == len(pieces):
        return text  # a plain "ends at the end of the term" stands (round 2)
    if not kept or all(_TRIVIAL_END.match(p) for p in kept):
        return ""
    prefix = "הכיסוי מסתיים: " if lead and not kept[0].startswith("הכיסוי") else ""
    return prefix + "; ".join(kept) + "."


# --- age_limitations --------------------------------------------------------

_NOT_AN_AGE_LIMIT = re.compile(
    # a premium-waiver rider's ages ("שחרור מתשלום פרמיות עד גיל 67") are its limits
    r"(?<!מתשלום )(?<!מתשלומי )(?:דמי\s+(?:ה)?ביטוח|פרמי)|מחיר|טבלת|תעריף|66\s+ומעלה|חישוב|גיל(?:ו)?\s+הביטוחי|לפי\s+יום\s+הולדת|"
    r"אין\s+(?:ציון|הגדרה|פירוט|מגבל)|לא\s+(?:צוין|מצוין|מוזכר|מופיע|הוגדר)|אינ(?:ה|ו|ן)\s+(?:מפורט|מצוינ|מוגדר|מופיע)"
)


# "עד 65, ומגיל 66 ומעלה המחיר שונה": the 65 is the premium bracket too.
_PREMIUM_BRACKET_AGE = re.compile(r"(?<!\d)6[56](?!\d)")


_ENTRY_AGE = re.compile(r"(?:הצטרפות|המצטרפים|מצטרפים|גיל\s+(?:ה)?כניסה)[^.;\d]{0,25}עד\s+גיל\s+\d{2}(?!\s*ומעלה)")


def clean_age_limits(text: str) -> str:
    pieces = _pieces(text)
    bracket = bool(re.search(r"66\s+ומעלה", text or ""))

    def is_limit(piece: str) -> bool:
        if _ENTRY_AGE.search(piece):
            return True  # "המצטרפים לפוליסה עד גיל 70" heads the premium table but is the entry limit
        return not _NOT_AN_AGE_LIMIT.search(piece) and not (bracket and _PREMIUM_BRACKET_AGE.search(piece))

    kept = []
    for p in pieces:
        if is_limit(p):
            kept.append(p)
        else:
            # "עד גיל 67 (לאחר מכן אין כיסוי), והגדרת הגיל לחישובי הפרמיה":
            # keep the comma part that is a real limit.
            kept.extend(
                part for part in (re.sub(r"^ו(?=[א-ת])", "", x.strip()) for x in re.split(r",\s*", p))
                if re.search(r"\d", part) and len(re.findall(r"[א-ת]{2,}", part)) >= 2 and is_limit(part)
            )
    if all(is_limit(p) for p in pieces):
        return text
    return "; ".join(kept) + "." if kept and any(re.search(r"\d", p) for p in kept) else ""


# --- exceptions_to_exceptions -----------------------------------------------

_EXCEPT_MARK = re.compile(
    r"(?<![א-ת])(?:למעט|אלא\s+אם|פרט\s+ל)|(?:אינו|אינה|לא)\s+(?:חל|חלה|יחול|תחול)\s+(?:אם|על|כאשר|במקרה)|"
    r"מכוס(?:ה|ים|ות)?\s+(?:למרות|בכל\s+זאת)|יכוס(?:ה|ו)\b"
)
_QUESTION_ECHO = re.compile(
    r"מקר(?:ה|ים)\s+(?:שבהם|שבו)\s+(?:ה)?חריג(?:\s+מסוים)?\s+(?:אינו|לא)\s+חל|מקר(?:ה|ים)\s+שמוחרג(?:ים)?\s+(?:אבל|אך)|"
    r"בתנאי\s+מסוים\s+בכל\s+זאת|החריגים\s+כוללים\s+מקרים|חריגים\s+בפוליסה\s+כוללים|נספח\s+זה\s+מחריג"
)
_SAYS_NONE = re.compile(
    r"לא\s+(?:מוזכר|מופיע|צוין|נמצא)(?:\s+במפורש)?\s+(?:מקרה|חריג)|לכן,?\s+התשובה|אין\s+(?:מקרה|חריג)\s+(?:כזה|שבו)|אך\s+לא\s+מו"
)


def clean_exceptions(text: str) -> str:
    if _SAYS_NONE.search(text or ""):
        return ""
    # Dropped whole only when it echoes the question and has no "except"
    # clause of its own; any other text is left to the reader.
    if _QUESTION_ECHO.search(text or "") and not _EXCEPT_MARK.search(_QUESTION_ECHO.sub("", text or "")):
        return ""
    sentences = [s.strip() for s in re.split(r"(?<=[^\d\s]\.)\s+|\n", text or "") if s.strip()]
    kept = [s for s in sentences if not (_QUESTION_ECHO.search(s) and not _EXCEPT_MARK.search(_QUESTION_ECHO.sub("", s)))]
    if len(kept) == len(sentences):
        return text
    joined = "\n".join(kept).strip()
    joined = re.sub(r"^\s*(?:למשל|לדוגמה|לדוגמא)\s*[:,]\s*", "", joined)
    return joined if _EXCEPT_MARK.search(joined) else ""


_ACCIDENT_EXCEPTION = re.compile(r"(?<![א-ת])(?:למעט|אלא\s+אם)[^.;\n]{0,40}תאונה")


def exception_from_qualifying_accident(batch: QuestionAnswerBatch) -> str | None:
    """Uniform health policies: the exclusion "an insured event during the
    qualifying period" does not apply to an accident (the qualifying-period
    clause says "למעט אם מקרה הביטוח נגרם בשל תאונה"). The model gave this
    for one of the eight uniform transplant appendices only."""
    by_id = {a.question_id: a for a in batch.answers}
    exceptions, exclusions = by_id.get("base.exceptions_to_exceptions"), by_id.get("base.exclusions")
    if exceptions is None or exceptions.status != "NOT_FOUND" or exclusions is None:
        return None
    if exclusions.status != "FOUND" or not re.search(r"אכשרה", exclusions.answer_text or ""):
        return None
    for qid in ("base.qualifying_period_details", "base.qualifying_period_exists"):
        q = by_id.get(qid)
        if q is not None and q.status == "FOUND" and _ACCIDENT_EXCEPTION.search(q.answer_text or ""):
            return "חריג מקרה ביטוח בתקופת האכשרה אינו חל על מקרה ביטוח שנגרם בשל תאונה."
    return None


# --- limitations / claim requirements ---------------------------------------

_BOILERPLATE_LIMITATION = re.compile(
    r"כפוף\s+ל(?:תנאים\s+הכלליים|תנאי\s+הפוליסה|הצהרות|בחינת\s+המבטח)|מוגבל\s+לסכומים|"
    r"לסכומים\s+המפורטים\s+בסעיפים|סכום\s+הכיסוי\s+המרבי[^;\n]{0,40}מוגבל"
)
_THRESHOLD = re.compile(r"(?:לפחות\s+)?(?:שניים|שלושה)\s+(?:לפחות\s+)?מ(?:תוך\s+)?(?:ה)?\S*\s*(?:ה)?תנאים")
_TRANSPLANT_LAW = re.compile(r"חוק\s+השתלת\s+אי?ברים")
TRANSPLANT_LAW_LIMITATION = (
    'השיפוי או הפיצוי למימון השתלה מותנים בכך שההשתלה בוצעה בהתאם להוראות חוק השתלת איברים, התשס"ח-2008.'
)


def clean_limitations(text: str, eligibility: str) -> str:
    pieces = [p.strip(" ,;.") for p in re.split(r"[;\n]", text or "") if p.strip(" ,;.")]
    kept = []
    for p in pieces:
        if _BOILERPLATE_LIMITATION.search(p):
            continue
        if _THRESHOLD.search(p) and _THRESHOLD.search(eligibility or ""):
            continue  # the eligibility threshold, shown under eligibility
        if _TRANSPLANT_LAW.search(p):
            p = TRANSPLANT_LAW_LIMITATION.rstrip(".")
        if p not in kept:
            kept.append(p)
    if kept == pieces:
        return text
    return "; ".join(kept) + "." if kept else ""


# --- covered_events: the threshold without the conditions -------------------

_CONDITION_LIST = re.compile(r"(?:לפחות\s+)?(?:שניים|שלושה)\s+(?:לפחות\s+)?מ\S+\s+(?:ה)?תנאים\s*:?\s*\(1\)[^\n]*")
_THRESHOLD_TO_END = re.compile(
    r"(?:לפחות\s+)?(?:שניים|שני\s+תנאים|שלושה)\s+(?:לפחות\s+)?"
    r"(?:מ(?:תוך\s+)?(?:[א-ת]+\s+)?(?:ה)?תנאים|מתוך\s+(?:ה)?ארבעה)[^\n]*"
)


def complete_condition_list(covered_events: str, eligibility: str) -> str:
    """The threshold in covered_events ("two of the conditions in section
    1.4", or a paraphrase of them) becomes the eligibility answer's numbered
    list, so both appendices show the same full conditions (round 5)."""
    listed = _CONDITION_LIST.search(eligibility or "")
    if not listed or "(1)" in (covered_events or ""):
        return covered_events
    conditions = re.sub(r"^לפחות\s+(שניים|שלושה)\s+", r"\1 לפחות ", listed.group(0).strip())
    new = _THRESHOLD_TO_END.sub(lambda _: conditions, covered_events, count=1)
    if new.count("(") > new.count(")"):
        new = new.rstrip(" .;") + ")."
    return new


# --- deductible: "without the insurer's participation" ----------------------

# Six of the eight uniform transplant appendices came back "אין השתתפות
# עצמית" quoting "השתלה ... ללא השתתפות המבטח - פיצוי חד פעמי": a transplant
# the insurer did not fund, which says nothing about a deductible.
_INSURER_PARTICIPATION = re.compile(r"השתתפות\s+(?:ה)?(?:מבטח|מבטחת|חברה)(?![א-ת])")
_OWN_PARTICIPATION = re.compile(r"השתתפות\s+(?:ה)?עצמית")


def is_insurer_participation_misread(answer: QuestionAnswerItem) -> bool:
    evidence = answer.evidence_text or ""
    return bool(
        answer.status in ("FOUND", "AMBIGUOUS")
        and re.match(r"\s*(?:אין|ללא|לא\s+קיימת)", answer.answer_text or "")
        and _INSURER_PARTICIPATION.search(evidence)
        and not _OWN_PARTICIPATION.search(evidence)
    )


def apply_scope_backstops(batch: QuestionAnswerBatch) -> dict[str, str]:
    """Applies the rules above in place; returns {question_id: reason} for
    each answer changed."""
    by_id = {a.question_id: a for a in batch.answers}
    reasons: dict[str, str] = {}

    def live(qid: str) -> QuestionAnswerItem | None:
        a = by_id.get(qid)
        return a if a is not None and a.status in ("FOUND", "AMBIGUOUS") and a.answer_text else None

    for qid, clean, why in (
        ("base.termination_conditions", clean_termination, "dropped exclusions given as termination conditions"),
        ("base.age_limitations", clean_age_limits, "dropped premium-table ages / 'not stated' notes"),
        ("base.exceptions_to_exceptions", clean_exceptions, "no 'except' clause - a restatement of the exclusions or of the question"),
    ):
        a = live(qid)
        if a is None:
            continue
        new = clean(a.answer_text)
        if new != a.answer_text:
            reasons[qid] = why
            if _has_words(new):
                a.answer_text = new
            else:
                _set_not_found(a)

    claims, limitations = live("base.claim_requirements"), by_id.get("base.limitations")
    if claims is not None and _TRANSPLANT_LAW.search(claims.answer_text) and limitations is not None:
        rest = [p for p in re.split(r"[;\n]", claims.answer_text) if p.strip(" ,;.") and not _TRANSPLANT_LAW.search(p)]
        if limitations.status not in ("FOUND", "AMBIGUOUS") or not limitations.answer_text:
            limitations.status, limitations.answer_text = "FOUND", TRANSPLANT_LAW_LIMITATION
            limitations.evidence_text, limitations.evidence_page = claims.evidence_text, claims.evidence_page
        elif not _TRANSPLANT_LAW.search(limitations.answer_text):
            limitations.answer_text = limitations.answer_text.rstrip(" .;") + "; " + TRANSPLANT_LAW_LIMITATION
        reasons["base.limitations"] = "the organ-transplant-law condition is a limitation (was under claim requirements)"
        reasons["base.claim_requirements"] = "moved the organ-transplant-law condition to limitations"
        if rest and _has_words(" ".join(rest)):
            claims.answer_text = "; ".join(p.strip(" ,;.") for p in rest) + "."
        else:
            _set_not_found(claims)

    eligibility = (live("base.eligibility_conditions") or QuestionAnswerItem(question_id="", status="")).answer_text or ""
    a = live("base.limitations")
    if a is not None:
        new = clean_limitations(a.answer_text, eligibility)
        if new != a.answer_text:
            reasons["base.limitations"] = "dropped boilerplate / the eligibility threshold; one wording for the transplant-law condition"
            if _has_words(new):
                a.answer_text = new
            else:
                _set_not_found(a)

    a = live("base.covered_events")
    if a is not None and eligibility:
        new = complete_condition_list(a.answer_text, eligibility)
        if new != a.answer_text:
            a.answer_text = new
            reasons["base.covered_events"] = "listed every condition of the threshold (from eligibility), not 'two of four'"

    a = by_id.get("base.deductible_exists")
    if a is not None and is_insurer_participation_misread(a):
        _set_not_found(a)
        reasons["base.deductible_exists"] = (
            "changed to NOT_FOUND: the quote is 'without the insurer's participation', not a deductible"
        )

    derived = exception_from_qualifying_accident(batch)
    if derived:
        exceptions, qualifying = by_id["base.exceptions_to_exceptions"], (
            live("base.qualifying_period_details") or live("base.qualifying_period_exists")
        )
        exceptions.status, exceptions.answer_text = "FOUND", derived
        if qualifying is not None:
            exceptions.evidence_text, exceptions.evidence_page = qualifying.evidence_text, qualifying.evidence_page
        reasons["base.exceptions_to_exceptions"] = "the qualifying-period exclusion does not apply to an accident"
    return reasons
