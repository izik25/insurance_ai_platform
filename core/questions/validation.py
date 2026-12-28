"""Rule-based check of question-bank answers against the document text the
model was given - pure code, no LLM.

A FOUND answer is downgraded to AMBIGUOUS when it cites a number that does
not appear anywhere in the document (confirmed live: a scanned Hachshara
appendix whose OCR read "0? יום" got a confident "90 יום" answer - a
plausible guess, but a guess), or when its evidence quote has too little
overlap with the document to be a real quote. A FOUND deductible answer
that only quotes a debt set-off or an "if any" mention (no amount) becomes
NOT_FOUND - that clause is not a deductible. A sentence speculating about
documents the model was not given ("ייתכן שבתנאים הכלליים...") is removed,
and an "is there X?" answer that is then only "none found" becomes
NOT_FOUND; a waiting-period answer that quotes a stay-alive clause is the
survival period, so the appendix has no waiting period (NOT_FOUND). The
reason is returned per question so callers can persist it alongside the
answer.
"""

from __future__ import annotations

import re

from core.fingerprint.parsers import normalize_number, numbers_mentioned
from core.questions.answer_scope import apply_scope_backstops
from core.questions.schema import QuestionAnswerBatch

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_WORD = re.compile(r"[א-ת]{2,}|\d+")
_HEBREW_PREFIXES = "והבכלמש"

# Numbers this small appear in nearly every document (list numbering,
# "1 בינואר") and carry no signal either way.
_MIN_CHECKED_NUMBER = 3
# A real quote may differ from noisy OCR in a few words (the model fixes
# obvious OCR typos); a fabricated one shares almost nothing with it.
_MIN_EVIDENCE_OVERLAP = 0.5
_MIN_EVIDENCE_WORDS = 4

# A quote saying the insured must stay alive for N days after the insured
# event is a survival period, whatever the answer calls it (confirmed live:
# Harel 541's "waiting period" answer quoted "שהמבוטח חי תקופה העולה על
# יום 14 לאחר קרות מקרה הביטוח" - the same clause as its survival answer).
STAYS_ALIVE = re.compile(
    r"לא נפטר|לא נפטרה|בחיים|חי בתום|חיה בתום|יישאר|תישאר"
    r"|(?:המבוטח|המבוטחת)\s+(?:חי|חיה|יהיה|תהיה)\s"
    r"|(?:חי|חיה)\s+(?:תקופה|במשך|לפחות)"
)
_DEDUCTIBLE_QUESTION = "base.deductible_exists"
# Clauses an answer has mistaken for a deductible (client review 2026-11):
# Harel 481's "החברה רשאית לנכות מסכום הביטוח ... כל חוב" is a debt set-off,
# Harel 466's "גובה ההשתתפות העצמית (אם קיימת)" is indexation boilerplate.
_NOT_A_DEDUCTIBLE = re.compile(r"לנכות|לקזז|קיזוז|כל חוב|ניכוי חוב|אם קיימת|אם קיים\b|אם ישנה|אם יש")
# A real deductible clause states its size.
_AMOUNT_OR_PERCENT = re.compile(r"\d[\d,.]*\s*(?:₪|ש\"ח|ש״ח|שקל|%|אחוז|ימים|יום)|(?:₪|ש\"ח|ש״ח)\s*\d")
_AMOUNT_QUESTIONS = {"base.insurance_amount_details", "base.insurance_amount_exists"}
_DEDUCTIBLE_WORD = re.compile(r"השתתפות(?:\s+ה?עצמית)?")
_NO_DEDUCTIBLE = re.compile(r"(?:ללא|אין|לא כולל|בלי)\s+השתתפות")
_PERIOD_DETAIL_QUESTIONS = {
    "base.waiting_period_details": re.compile(r"המתנה|המתנת"),
    "base.qualifying_period_details": re.compile(r"אכשרה"),
}
_WAITING_QUESTIONS = {"base.waiting_period_exists", "base.waiting_period_details"}
_WAITING_MARKER = _PERIOD_DETAIL_QUESTIONS["base.waiting_period_details"]

# "Is there X?" questions: the client wants "yes, this" or "no" (review
# round 2, 2026-11-30) - "not stated here, but the general terms that were
# not attached may have some" is neither.
_EXISTS_QUESTIONS = {
    "base.extensions_exist",
    "base.waiting_period_exists",
    "base.waiting_period_details",
    "base.qualifying_period_exists",
    "base.survival_period_exists",
    "base.deductible_exists",
    "base.cap_exists",
    "base.exceptions_to_exceptions",
    "critical_illness.partial_states_covered",
}
# A sentence that speculates about documents the model was not given.
_OUTSIDE_DOCUMENT_HEDGE = re.compile(
    r"[^.;\n]*(?:ייתכן|יתכן|אפשר ש|ככל הנראה)[^.;\n]*"
    r"(?:תנאים הכלליים|תנאים כלליים|התנאים הכלליים|שלא צורפ|במסמך אחר|במסמכים אחרים|בפוליסה המלאה)[^.;\n]*[.;]?"
)
# The model doubting its own terminology or guessing ("probably", "maybe"),
# not the document being unclear. Clauses end at ";" too: AIG's "...(סעיף 6)
# ...; דורש עיון בפוליסה הכללית." lost its real first clause otherwise.
_TERM_HEDGE = re.compile(
    r"[^.;\n]*(?:בלבול טרמינולוגי|ייתכן בלבול|כנראה|(?<![א-ת])אולי(?![א-ת])|לא ברור האם|דורש עיון|יש לעיין ב)[^.;\n]*[.;]?"
)
# "(שלא צורפו)" / "(שאינם מוצגים כאן)" after a reference to the general
# terms: true, but reads as "we could not check" (review round 2).
_NOT_ATTACHED_ASIDE = re.compile(
    r"\s*\([^()]*(?:לא צורפ|שאינם מוצגים|אינם מוצגים|אינו מפורט כאן|לא פורטו (?:במסמך|כאן)"
    r"|לא מנוסחים כאן|אינם מנוסחים כאן|לא מצוין כאן|נספח זה אינו מפרט|טעון בדיקה|יש לבדוק במפרט)[^()]*\)"
)
# In a yes/no row any "maybe it is covered" clause is a guess (Migdal 2360:
# "ייתכן שבמקרים מסוימים המקרה מכוסה"). "ייתכן שחרור" (a possible premium
# waiver the appendix itself describes) is a noun, not a guess.
_SPECULATION = re.compile(r"[^.;\n]*(?:ייתכן|יתכן) ש(?!חרור)[^.;\n]*[.;]?")
_NO_GUESS_QUESTIONS = _EXISTS_QUESTIONS | {"base.material_terms_not_in_schema"}
_PIPELINE_PLACEHOLDER = "[pipeline:"
# An answer text that is only a status word (Menorah 689, audit 2026-12-22: status FOUND,
# text "NOT_FOUND" - shown to the reader verbatim).
_STATUS_WORD_ONLY = re.compile(r"^\s*(?:NOT[_ ]?FOUND|FOUND|AMBIGUOUS|N/?A|NONE|NULL|לא נמצא)\s*[.:]?\s*$", re.I)
# A quote that only says "subject to the general terms" answers nothing.
_GENERAL_TERMS_ONLY = re.compile(r"כפוף לתנאים הכלליים|כפוף לתנאי הפוליסה|בהתאם לתנאים הכלליים")


_STATES_NONE = re.compile(r"^\s*(?:אין|לא\s+קיימ(?:ת|ים|ות)?)\s")
_NO_CLAUSE_EVIDENCE = re.compile(
    r"^\W*(?:אין\s+(?:כל\s+)?(?:אזכור|התייחסות|הוראה|סעיף)|לא\s+(?:מוזכר|הוזכר|נמצא|צוין|מופיע))"
)

def _clean_hedges(text: str) -> str:
    """The text without its hedges - unchanged (not even whitespace) when it has none."""
    if not any(p.search(text) for p in (_NOT_ATTACHED_ASIDE, _OUTSIDE_DOCUMENT_HEDGE, _TERM_HEDGE)):
        return text.strip()
    cleaned = _NOT_ATTACHED_ASIDE.sub("", text)
    cleaned = _TERM_HEDGE.sub("", _OUTSIDE_DOCUMENT_HEDGE.sub("", cleaned))
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"[ \t]+([.,;])", r"\1", cleaned)
    return cleaned.strip(" ,;\n")


# Migdal 2350/2360 (review round 2): "עד גיל 66 ... מגיל 66 הפרמיה קבועה" and
# a "66 ואילך" premium-table row became "coverage ends at 66". An age the
# document only mentions next to premium wording (often RTL-reversed in the
# extracted text) is a premium bracket, so the clause stating it is removed.
_AGE_QUESTIONS = {"base.age_limitations", "base.termination_conditions", "base.limitations"}
_AGE_IN_ANSWER = re.compile(r"גיל\s*(\d{2,3})(?!\d)|עד\s+(\d{2,3})\)")
_PREMIUM_CONTEXT = re.compile(r"פרמי|הימרפ|תעריף|ףירעת|עלות הביטוח|חוטיבה תולע|ואילך|ךליאו|וךליא")
_PREMIUM_WINDOW = 25


def _premium_only_age(age: str, document_text: str) -> bool:
    hits = list(re.finditer(rf"(?<!\d){age}(?!\d)", document_text))
    return bool(hits) and all(
        _PREMIUM_CONTEXT.search(document_text[max(0, m.start() - _PREMIUM_WINDOW) : m.end() + _PREMIUM_WINDOW])
        for m in hits
    )


def _drop_premium_ages(answer_text: str, document_text: str, ages_only: bool = False) -> str:
    """ages_only: the answer is about ages, so a leftover with no number at
    all (the tail of a removed sentence) is dropped too."""
    ages = {a or b for a, b in _AGE_IN_ANSWER.findall(answer_text)}
    removed = False
    for age in ages:
        if _premium_only_age(age, document_text):
            answer_text = re.sub(rf"[^.;\n]*(?<!\d){age}(?!\d)[^.;\n]*[.;]?", "", answer_text)
            removed = True
    answer_text = re.sub(r"[ \t]{2,}", " ", answer_text).strip(" ,;\n")
    if removed and ages_only and not re.search(r"\d", answer_text):
        return ""
    return answer_text


_NEGATIVE_ANSWER = re.compile(
    r"^\s*(?:לא\s+(?:צוינו|צוין|צויינו|נמצאו|נמצאה|נמצא|מפורטות|מפורטים|פורטו|קיימות|קיימת|קיים)|אין)(?![א-ת])"
)


def _strip_prefix(word: str) -> str:
    return word[1:] if len(word) > 3 and word[0] in _HEBREW_PREFIXES else word


def _words(text: str) -> set[str]:
    return {_strip_prefix(w) for w in _WORD.findall(text)}


# "ללא השתתפות עצמית" printed in the appendix (often in its title) is a
# definite answer - Hachshara 535 / Menorah 709 came back NOT_FOUND for it.
_EXPLICIT_NO_DEDUCTIBLE = re.compile(r"ללא\s+השתתפות\s+(?:ה)?עצמית|השתתפות\s+עצמית\s*[:.]?\s*אין(?![א-ת])")


def explicit_no_deductible(document_text: str) -> str | None:
    """The sentence where the appendix itself says there is no deductible."""
    match = _EXPLICIT_NO_DEDUCTIBLE.search(document_text or "")
    if not match:
        return None
    start = max(0, match.start() - 80)
    return " ".join(document_text[start : match.end() + 40].split())


# Direct 62/03 vs Harel 481 (client review round 3, 2026-12-02): a "suicide
# within the first year" exclusion was answered as a one-year qualifying
# period (on one side only, so it showed as a difference), and Harel's
# exclusion window ("only within a year") as an exception to the exclusion.
# Both are the exclusion itself, already in the exclusions answer.
_SUICIDE = re.compile(r"התאבד")
# "...unless the policy continues an earlier one" is a real exception.
_REAL_EXCEPTION = re.compile(r"אלא אם|רציפות|המשך ל?ביטוח|ביטוח קודם|פוליסה קודמת")
_SUICIDE_CLAUSE_QUESTIONS = {
    "base.qualifying_period_exists",
    "base.qualifying_period_details",
    "base.exceptions_to_exceptions",
}
_CLAUSE = re.compile(r"[^.;\n]+[.;]?")
_LIST_NUMBER_START = re.compile(r"^\s*(?:\d{1,2}[.)]|\(\d{1,2}\)|[-•*])\s*")


def drop_suicide_exclusion_clauses(question_id: str, answer_text: str) -> str:
    """The answer without clauses that only restate a suicide exclusion."""
    if question_id not in _SUICIDE_CLAUSE_QUESTIONS or not _SUICIDE.search(answer_text or ""):
        return answer_text
    lines = []
    for line in answer_text.split("\n"):
        kept = [
            c
            for c in _CLAUSE.findall(line)
            if not (_SUICIDE.search(c) and not _REAL_EXCEPTION.search(c))
        ]
        line = "".join(kept).strip()
        if re.search(r"[א-ת]{2,}", _LIST_NUMBER_START.sub("", line)):
            lines.append(line)
    # A lone "2. ..." left from a numbered list loses its number; a leftover
    # bare "כן," / "יש" is not an answer.
    if len(lines) == 1:
        lines = [_LIST_NUMBER_START.sub("", lines[0])]
    text = "\n".join(lines).strip(" ,;\n")
    return "" if re.fullmatch(r"(?:כן|יש|קיימת?)[\s,.:]*", text) else text


# Client review round 5 (Ayalon 1326 vs Harel 512, 2026-12-10): two appendices
# in the same uniform wording showed different texts. These trims make the
# same content read the same: the insured event without its "מקרה הביטוח
# הוא" lead-in; the coverage summary without section numbers (the client
# found them cumbersome, and RTL extraction can attach a number to the wrong
# clause - Ayalon's 4.1/4.2 came out swapped); an index-linkage note without
# the base index value.
_INSURED_EVENT_LEAD = re.compile(r"^\s*מקרה\s+ה?ביטוח\s+(?:הוא|הינו)\s*[:\-–]?\s*")
_SECTION_REF = re.compile(
    r"\s*(?:(?:לפי|על\s+פי|כאמור|כקבוע)\s+)?(?:(?:ל|עבור\s+)?ה?הוצאות\s+)?(?:ה?מפורטות\s+|כמפורט\s+)?"
    r"ב?סעי(?:פים|פי|ף)\s*(?:קטנים?\s*|קטן\s*)?\d+(?:\.\d+)*"
    r"(?:\s*(?:[-–]|עד|ו-?)\s*\d+(?:\.\d+)*)*"
)
_BASE_INDEX_CLAUSE = re.compile(r"[^.;\n]*מדד\s+ה?בסיס[^.;\n]*\d[^.;\n]*[.;]?")
_BASE_INDEX_QUESTIONS = {"base.insurance_amount_details", "base.cap_exists", "base.benefit_calculation"}


def tidy_answer(question_id: str, answer_text: str) -> str:
    """Wording trims that keep the content (see the comment above)."""
    text = answer_text
    if question_id == "base.insured_event":
        text = _INSURED_EVENT_LEAD.sub("", text)
    if question_id == "base.covered_scope":
        text = _SECTION_REF.sub("", text)
        text = re.sub(r"\s+([,.;:])", r"\1", text)
        text = re.sub(r",\s*,", ",", text)
    if question_id in _BASE_INDEX_QUESTIONS and _BASE_INDEX_CLAUSE.search(text):
        text = _BASE_INDEX_CLAUSE.sub(" הסכומים צמודים למדד.", text, count=1)
        text = _BASE_INDEX_CLAUSE.sub("", text)
        text = re.sub(r"(?:\s*הסכומים צמודים למדד\.){2,}", " הסכומים צמודים למדד.", text)
    if question_id in _AMOUNT_QUESTIONS:
        text = _drop_deductible_clauses(text)
    return "\n".join(re.sub(r"[ \t]{2,}", " ", line).strip() for line in text.split("\n")).strip()


# The deductible has its own question; in the sum-insured answers the model
# kept writing it as the sum insured ("קיים סכום ביטוח קבוע שהוא השתתפות
# עצמית 5,000 ₪" - six uniform "משלים שב\"ן עם השתתפות עצמית" surgery
# appendices, client review round 5). Clauses about it are dropped; if
# nothing else is left the answer stays as it was, for the downgrade below.
_AMOUNT_CLAUSE = re.compile(r"([^;\n]+)(;|\n|$)")


def _drop_deductible_clauses(text: str) -> str:
    if not _DEDUCTIBLE_WORD.search(text):
        return text
    parts = []
    for clause, separator in _AMOUNT_CLAUSE.findall(text):
        sentences = [s for s in re.split(r"(?<=\.)\s+", clause) if s.strip()]
        kept = [s for s in sentences if not _DEDUCTIBLE_WORD.search(s)]
        if kept:
            parts.append(" ".join(kept) + separator)
    kept_text = "".join(parts).strip().rstrip(";").strip()
    return kept_text if kept_text and _has_content(kept_text) else text


def _has_content(text: str) -> bool:
    return bool(re.search(r"[א-ת]{3,}", text))


# A reimbursement appendix that also pays a monthly allowance, a recovery
# benefit or a one-time sum in place of reimbursement has extensions. At
# temperature 0 the model answered "no extensions" for 5 of 12 uniform
# transplant appendices whose benefit_calculation listed exactly these
# payments, while it said "yes" for the other 7 with the same wording
# (client review round 5) - so the page showed a difference between
# identical appendices. Taken from benefit_calculation, which has the amounts.
_SIDE_PAYMENT_LINE = re.compile(r"^\s*(?:[-•*]\s*)?(?:פיצוי\s+חד[-\s]?פעמי|קצבה\s+חודשית|גמלת\s+החלמה|פיצוי\s+חודשי)")
_REIMBURSEMENT_LINE = re.compile(r"^\s*(?:[-•*]\s*)?שיפוי")


def extensions_from_side_payments(batch: QuestionAnswerBatch) -> str | None:
    """The extensions answer implied by benefit_calculation, or None."""
    by_id = {a.question_id: a for a in batch.answers}
    extensions = by_id.get("base.extensions_exist")
    calculation = by_id.get("base.benefit_calculation")
    if extensions is None or extensions.status != "NOT_FOUND" or calculation is None:
        return None
    if calculation.status != "FOUND" or not calculation.answer_text:
        return None
    lines = [line.strip() for line in calculation.answer_text.split("\n") if line.strip()]
    if not lines or not _REIMBURSEMENT_LINE.match(lines[0]):
        return None
    side = [line for line in lines[1:] if _SIDE_PAYMENT_LINE.match(line)]
    return "\n".join(side) if side else None


# Exclusions printed with their own exception ("abortion, except abortion
# needed for a medical reason"; "skin cancers, except melanoma deeper than
# 0.75 mm"). Even asked alone, the model sometimes answered
# exceptions_to_exceptions NOT_FOUND while its exclusions answer quoted the
# "except" clause (Migdal 25079, Hachshara cancer - client review round 5).
_EXCEPT_WORD = re.compile(r"(?<![א-ת])(?:למעט|אלא אם|פרט ל)")
_EXCLUSION_ITEM = re.compile(r"[^;\n]+")


def exceptions_from_exclusions(batch: QuestionAnswerBatch) -> str | None:
    """The exceptions-to-exclusions answer implied by the exclusions answer, or None."""
    by_id = {a.question_id: a for a in batch.answers}
    exceptions = by_id.get("base.exceptions_to_exceptions")
    exclusions = by_id.get("base.exclusions")
    if exceptions is None or exceptions.status != "NOT_FOUND" or exclusions is None:
        return None
    if exclusions.status != "FOUND" or not exclusions.answer_text:
        return None
    items = [
        _LIST_NUMBER_START.sub("", item).strip(" .")
        for item in _EXCLUSION_ITEM.findall(exclusions.answer_text)
    ]
    found = [item for item in items if _EXCEPT_WORD.search(item) and not _SUICIDE.search(item)]
    return "\n".join(f"{item}." for item in found) if found else None


_AGE_LIMIT_QUESTION = "base.age_limitations"
# The policy term ("15 years from the start", "until the loan is repaid")
# written as the age limit; only with no age wording at all (a corpus scan
# found this one case among 4,678 age answers).
_TERM_WORDING = re.compile(
    r"(?:שנה|שנים|חודשים) מ(?:יום|מועד) תחילת|פ(?:י)?רעון ה?הלוואה|"
    r"תקופת ה?ביטוח (?:היא|תסתיים|מסתיימת)|בחלוף \d+ שנ"
)
_AGE_WORDING = re.compile(r"גיל|מלא|הולדת|בגיר|קטין|ילד|\bבן\b|\bבת\b")
# "חלק יחסי מיתרת ההלוואה כפי שנקבעה ביום תחילת הביטוח" when the document
# defines the balance at the insured event.
_WAR_QUESTION = "base.accident_war_military_exclusions"
_WAR_WORD = re.compile(r"מלחמה(?!תי)|מלחמות")  # "חומר גרעיני מלחמתי" is about nuclear material
_NO_WAR = re.compile(r"(?:אין|לא)[^.;]{0,40}מלחמה(?!תי)")  # already says there is none
_HOSTILE_WORD = re.compile(r"איבה|טרור|לוחמה|פעולה צבאית|פעולות צבאיות|פעילות צבאית|מהומות|פלישה")
_WAR_PHRASE = re.compile(r"\s*ו?(?:ל?פעולות\s+|ל?חריגי?\s+)?מלחמה(?!תי)")
_BALANCE_AT_START = re.compile(r"(יתרת ה?הלוואה)\s+(?:כפי\s+)?ש?נקבעה\s+ב(?:יום|מועד)\s+תחילת\s+(?:תקופת\s+)?ה?ביטוח")
_BALANCE_AT_EVENT = re.compile(r"יתרת ה?הלוואה[\s\S]{0,300}?במועד\s+קרות\s+מקרה\s+ה?ביטוח")
# Harel 516 (audit 2026-12-21): "פיצוי: החזר השתתפות עצמית בגובה 5,000 ₪" - the 5,000 is the
# deductible the insured PAYS; the document refunds nothing.
_REFUND_OF_DEDUCTIBLE = re.compile(r"(?:פיצוי|החזר|שיפוי)\s*:?\s*(?:בגין\s+|של\s+|על\s+)?(?:ה)?(?:החזר\s+)?השתתפות\s+(?:ה)?עצמית")
_DOC_REFUNDS_DEDUCTIBLE = re.compile(
    r"(?:החזר|שיפוי|ישפה|יחזיר|תחזיר|תשפה|להחזיר|לשפות)[^.\n]{0,60}השתתפות\s+(?:ה)?עצמית"
    r"|השתתפות\s+(?:ה)?עצמית[^.\n]{0,30}(?:ששולמה|ששילם|שנשא|ששולם)")
# Any refund / reimbursement word near "השתתפות עצמית", either order (a wider net than
# _DOC_REFUNDS_DEDUCTIBLE): with none, even an amount-less "החזר השתתפות עצמית" is invented
# (Harel 515, audit 2026-12-21 - a SHABAN product on the same disclosure page has a deductible).
_DOC_REFUND_WORD_NEAR = re.compile(
    r"(?:החזר|שיפוי|ישפה|יחזיר|תחזיר|תשפה|להחזיר|לשפות|מימוש|מומשה)[^\n]{0,150}השתתפות\s+(?:ה)?עצמית"
    r"|השתתפות\s+(?:ה)?עצמית[^\n]{0,150}(?:החזר|שיפוי|ישפה|יחזיר|תחזיר|תשפה|להחזיר|לשפות|ששולמה|ששילם|שנשא)")
_NEGATED = re.compile(r"(?<![א-ת])(?:אין|לא|אינ[הו]|אינם|ללא)(?![א-ת])")
_DETAILED_CLAIM = re.compile(r"הודעה|אישור|המפקח|רשות|סעיף|\d+\s*(?:יום|ימים|חודש)")
_CONGENITAL_QUESTION = "base.congenital_preexisting_exclusions"
_DOC_DEDUCTIBLE_AMOUNT = re.compile(r"השתתפות\s+(?:ה)?עצמית[^.]{0,40}?(\d{1,3}(?:,\d{3})+|\d{3,})")
_CONGENITAL_WORD = re.compile(r"מלידה|מולד|תורשת")
_CONGENITAL_IN_DOC = re.compile(r"מלידה|מולד|תורשת|גנטי")
_CONGENITAL_DENIED = re.compile(r"(?:אין|לא|אינ[הו]|אינם)[^.;]{0,40}(?:מלידה|מולד|תורשת)")
# A congenital exclusion the PDF itself prints: the word within 80 characters of an exclusion word. "מום לב מולד" in a disease
# definition (Menorah 903) is no congenital exclusion - an appendix under the General Terms that only defines it is still unknown.
_CONGENITAL_EXCL_IN_DOC = re.compile(
    r"(?:חריג|מוחרג|סייג|לא\s+(?:יכסה|תכסה|ישולם|ישולמו|יחול|תחול)|אינו\s+(?:כולל|מכסה)|אינה\s+(?:כוללת|מכסה)|לא\s+יהיה\s+זכאי)"
    r"[^.;]{0,80}(?:מלידה|מולד|תורשת|גנטי)|(?:מלידה|מולד|תורשת|גנטי)[^.;]{0,80}(?:מוחרג|לא\s+(?:יכוסה|יכוסו|ישולם)|אינו\s+מכוסה)")
# "אין [בנספח] חריג ... למצב רפואי קודם" - never "אין פירוט על הגבלת זמן לחריג מצב רפואי קודם" (Migdal 2350: the exclusion is there).
_PREEXIST_DENIED = re.compile(
    r"(?:אין|לא|ללא)\s+(?:(?:ב)?(?:ה)?נספח\s+)?(?:קיים\s+|מוזכר\s+|אזכור\s+(?:ל)?)?(?:ה)?(?:חריג|סייג|החרגה)[^.;]{0,80}?מצב\s+(?:ה)?רפואי\s+(?:ה)?קודם")
_PREEXIST_IN_DOC = re.compile(r"מצב\s+(?:ה)?רפואי\s+(?:ה)?קודם|םדוק(?:ה)?\s+(?:י)?אופר(?:ה)?\s+בצמ")
_CONGENITAL_ASIDE = re.compile(r"\s*\((?:כולל|לרבות)[^)]*(?:מלידה|מולד|תורשת)[^)]*\)")
_NO_CONGENITAL = "אין בנספח חריג למחלה או מום מלידה או למחלה תורשתית. "
# Harel 516: "the insurer may change the terms or the premium at renewal" - not in the document
# (pattern 24 again, despite the prompt rule).
_RENEWAL_QUESTION = "base.policy_term_renewal"
_INSURER_MAY_CHANGE = re.compile(
    r"(?:המבטח|המבטחת|החברה|חברת הביטוח)\s+(?:רשאי|רשאית|זכאי|זכאית)\s+(?:[א-ת]+\s+){0,2}(?:לשנות|לעדכן)")
_INSURER_MAY_CHANGE_PART = re.compile(
    r"(?<![א-ת])ו?(?:המבטח|המבטחת|החברה|חברת הביטוח)\s+(?:רשאי|רשאית|זכאי|זכאית)\s+(?:[א-ת]+\s+){0,2}"
    r"(?:לשנות|לעדכן)[^.;\n]*[.;]?")
_DOC_MAY_CHANGE = re.compile(
    r"(?:רשאי|רשאית|זכאי|זכאית|זכות)[^.]{0,150}(?:לשנות|לעדכן|שינוי|עדכון|להתאים|ישתנ|ישונ)"
    r"|(?:לשנות|לעדכן|שינוי|עדכון|ישתנ|ישונ)[^.]{0,150}(?:רשאי|רשאית|זכאי|זכאית)"
    # AIG Extra Care 13.1 (audit 2026-12-21): "החידוש יכול שיהיה באותם תנאים או בתנאים שונים"
    r"|בתנאים\s+(?:שונים|אחרים)")
_BARE_NUMBER = re.compile(r"\s*(?:\d{1,2}[.)]|\(\d{1,2}\))\s*")


def _drop_clauses(text: str, bad) -> str:
    """`text` without the clauses `bad(clause)` flags (with a list number left bare before one)."""
    lines = []
    for line in text.split("\n"):
        kept = []
        for c in _CLAUSE.findall(line):
            if bad(c):
                if kept and _BARE_NUMBER.fullmatch(kept[-1]):
                    kept.pop()
                continue
            kept.append(c)
        line = "".join(kept).strip()
        if re.search(r"[א-ת]{2,}", _LIST_NUMBER_START.sub("", line)):
            lines.append(line)
    return "\n".join(lines).strip(" ,;:\n")


# ---------- global guardrails (client, 2026-12-25: #7 Clal 2670, #40 Phoenix 9629) ----------
# Shared by validate_answers (every future answer run) and scripts/export_review_data.py (the review page, over the PDF).
GENERAL_TERMS_NOTE = "כפוף לתנאים הכלליים (לא מפורט בנספח)"
# 1. An appendix that sends its exclusions to the general terms ("ראה סעיף 'חריגים כלליים וחריג מצב רפואי קודם' לתנאים
#    הכלליים", Clal 2670 p.1) while the general terms are not in the PDF: its general exclusions are unknown, never "none".
_DEFERS_TO_GENERAL = re.compile(
    r"(?:חריגים|חריג|החריגים)\s+(?:ה)?כלליים[^.\n]{0,80}?(?:ב|ל)?(?:ה)?תנאים\s+(?:ה)?כלליים"
    r"|(?:כפוף|בכפוף|כפופים|בהתאם|ראה)\s+(?:ל)?(?:ה)?חריגים\s+(?:ה)?כלליים")
# The general exclusions themselves: a PDF that names two or more of these holds its own list (the general terms are in it).
_GENERAL_EXCLUSION_TOPICS = (
    re.compile(r"התאבד"), re.compile(r"(?<![א-ת])[ובלה]?סמים(?![א-ת])|אלכוהול|שכרות"),
    re.compile(r"מלחמה(?!תי)|(?<![א-ת])[ובלה]?איבה(?![א-ת])|טרור"), re.compile(r"קרינה|רדיואקטיב|גרעיני"),
    re.compile(r"(?:פגיעה|חבלה|פציעה) (?:ה)?עצמית"))


def defers_to_general_terms(document_text: str) -> bool:
    """The appendix refers its (general) exclusions to the general terms, and the general terms are not in the document."""
    flat = re.sub(r"\s+", " ", document_text or "")
    if not (_DEFERS_TO_GENERAL.search(flat) or _DEFERS_TO_GENERAL.search(flat[::-1])) or replaces_general_exclusions(document_text):
        return False
    both = flat + " " + flat[::-1]
    return sum(bool(rx.search(both)) for rx in _GENERAL_EXCLUSION_TOPICS) <= 1


# 1c. An appendix with its own exclusions that is also subject to general terms it does not hold ("בכפוף לתנאים, לסייגים ולחריגים
#     המפורטים להלן ובתנאים הכלליים (נספח 512)", Ayalon 1346 p.1, client 2026-12-25 #4): an exclusion of the general kind
#     (pre-existing condition, war, riots, suicide, drugs ...) it does not list may sit in the general terms - unknown, never "none".
_INCORPORATES_GENERAL = re.compile(
    r"(?:סייגים|חריגים)[^.]{0,160}?תנאים[^.]{0,120}?(?<![א-ת])(?:ה)?כללי?ים(?![א-ת])"
    r"|(?<![א-ת])[בל]?(?:ה)?תנאים\s+(?:ה)?כללי?ים[^.]{0,80}?(?:סייגים|חריגים)")
# ...unless the PDF holds the general terms itself (AIG: "פרק ה' – תנאים כלליים", "חריגים כלליים בפוליסה"; Direct 92/01 p.7).
_HOLDS_GENERAL = re.compile(
    r"^\s*(?:\d{1,2}\s*[.)]?\s*)?(?:חריגים\s+כלליים(?:\s+בפוליסה)?|תנאים\s+כלליים(?:\s+(?:לביטוח\s+בריאו\s*ת|לפוליסה))?)"
    r"\s*(?:\.?\s*\d{1,2})?\s*\.?\s*$"
    r"|פרק\s+[א-ת]['׳‘’]?\s*[\d\s\-–]{0,10}תנאים\s+כלליים|תנאים\s+כלליים[^\n]{0,12}-\s*['׳‘’]פרק", re.M)


def _line_reversed(text: str) -> str:
    return "\n".join(" ".join(line.split()[::-1]) for line in (text or "").split("\n"))


# 1d. Client, 2026-12-27 (systemic QA, check 1): any reference to the General Terms - "תנאים כלליים", "כפוף לתנאים הכלליים",
#     "חריגים כלליים" - in an appendix that does not hold them makes its unprinted general exclusions unknown (Ayalon 529 "בהתאם
#     לתנאים הכלליים", Menorah 903 §7 "כל ההוראות בתנאים הכלליים ... יחולו", Clal 4055, Harel 481 ...), not only the "סייגים / חריגים
#     ... תנאים כלליים" wording of 1c.
_REFERS_GENERAL = re.compile(
    r"(?<![א-ת])(?:ב|ל|ו|וב|ול)?(?:ה)?תנאים\s+(?:ה)?כללי?ים(?![א-ת])|(?<![א-ת])(?:ה)?חריגים\s+(?:ה)?כלליים(?![א-ת])"
    r"|(?<![א-ת])(?:ה)?תנאי\s+(?:ה)?פוליסה\s+(?:ה)?כלליים")


# ...nor when it replaces the General Terms' exclusions with its own list (client, 2026-12-28, #31 Migdal 2360 d35 §5: "על תוכנית זו לא
#    יחולו החריגים המפורטים בתנאים הכלליים ובמקומם יבואו החריגים המפורטים להלן"): its own list is complete - an exclusion it does not print
#    is "✓ אין חריג כזה", never "כפוף לתנאים הכלליים".
_REPLACES_GENERAL = re.compile(r"לא\s+יחולו\s+(?:ה)?חריגים\s+(?:ה)?מפורטים\s+ב(?:ה)?תנאים\s+(?:ה)?כלליים|ובמקומם\s+יבואו\s+(?:ה)?חריגים")


def replaces_general_exclusions(document_text: str) -> bool:
    flat = re.sub(r"\s+", " ", document_text or "")
    return any(_REPLACES_GENERAL.search(t) for t in (flat, re.sub(r"\s+", " ", _line_reversed(document_text or "")), flat[::-1]))


def subject_to_general_terms(document_text: str) -> bool:
    """The appendix is subject to general terms (their exclusions included) that the document does not hold."""
    text = document_text or ""
    if _HOLDS_GENERAL.search(text) or _HOLDS_GENERAL.search(_line_reversed(text)) or replaces_general_exclusions(text):
        return False
    flat = re.sub(r"\s+", " ", text)
    variants = (flat, re.sub(r"\s+", " ", _line_reversed(text)), flat[::-1])
    return any(_INCORPORATES_GENERAL.search(t) or _REFERS_GENERAL.search(t) for t in variants)


# 1b. A deduction rule ("הפיצוי החלקי מנוכה מהתשלום המלא") the document never states (Clal 2670 §2.2 says "בנוסף").
DEDUCTION_CLAIM = re.compile(
    r"(?:מנוכה|מנוכים|מנוכות|ינוכה|ינוכו|יקוזז|יקוזזו|מקוזז|בניכוי)\s+(?:מ|מן\s+)?(?:ה)?(?:פיצוי|תשלום|תגמול|סכום|תגמולי)")
_DOC_DEDUCTS = re.compile(r"מנוכ|ינוכ|יקוזז|קיזוז|ייגרע|יופחת\s+מ|על\s+חשבון|בניכוי\s+(?!השתתפות|הוצאות|דמי|מס|ה?פרמי)")
_DEDUCTION_QUESTIONS = {
    "critical_illness.partial_states_covered", "critical_illness.partial_offset", "critical_illness.partial_payment_cap",
    "base.benefit_calculation", "base.extensions_exist", "base.covered_scope", "base.covered_events",
    "critical_illness.repeat_compensation", "critical_illness.second_event_conditions"}


# ...about a benefit, not a premium debit ("תשלומי הוראת קבע ינוכו בעשירי", Clal 2670 p.2) or a debt set-off.
_BENEFIT_NEAR = re.compile(r"פיצוי|תגמול|סכום\s+(?:ה)?ביטוח|(?:ה)?סכום\s+(?:ה)?מלא|(?:ה)?תשלום\s+(?:ה)?מלא|סרטן\s+מוקדם|חלקי|in\s*situ", re.I)
_PREMIUM_NEAR = re.compile(r"פרמי|הוראת\s+קבע|דמי\s+(?:ה)?ביטוח|כרטיס\s+אשראי")


def document_deducts(document_text: str) -> bool:
    """The document itself states a deduction / offset of a benefit (within 100 characters of a benefit word)."""
    flat = re.sub(r"\s+", " ", document_text or "")
    for text in (flat, flat[::-1]):
        for m in _DOC_DEDUCTS.finditer(text):
            around = text[max(0, m.start() - 100):m.end() + 100]
            if _BENEFIT_NEAR.search(around) and not _PREMIUM_NEAR.search(text[max(0, m.start() - 60):m.end() + 60]):
                return True
    return False


# 3. Cancellation / termination events are not exclusions (Phoenix 9629: non-payment, cancellation, loan payoff were listed
#    as exclusions and lined up against the other side's suicide exclusion).
TERMINATION_ITEM = re.compile(
    r"^\s*(?:\d{1,2}[.)]\s*)?(?:(?:אפשרות|זכות)\s+(?:ל)?)?(?:ה)?(?:אי[- ]תשלום|ביטול\s+(?:ה)?(?:פוליסה|ביטוח|חוזה|כיסוי)|(?:פירעון|פרעון)\s+(?:מלא\s+(?:של\s+)?)?(?:ה)?הלוואה"
    r"|סיום\s+(?:תוקף\s+)?(?:ה)?(?:פוליסה|ביטוח|כיסוי)|תום\s+תקופת\s+(?:ה)?ביטוח|הגעת\s+(?:ה)?מבוטח\s+לגיל|תשלום\s+מלוא\s+סכום)")
_EXCLUSION_QUESTION = "base.exclusions"
# 3b. "הפוליסה מתחדשת" when the only renewal the document has is reinstating a cancelled policy (Phoenix 9629 §7).
_RENEWS = re.compile(r"(?<![א-ת])(?:ה)?(?:פוליסה|ביטוח|כיסוי)\s+(?:מתחדשת|מתחדש)(?:\s+אוטומטית)?(?![^.;\n]{0,40}(?:ביטול|בוטל))[^.;\n]*[.;]?")
_DOC_RENEWAL = re.compile(r"מתחדש|יתחדש|תתחדש|חידוש|לחדש")
_CANCEL_NEAR = re.compile(r"בוטל|ביטול|נתבטל|שבוטלה")


# A periodic renewal ("תקופת הביטוח מתחדשת כל שנתיים. ראה ... סעיף 'ביטול'", Clal 4154) is a real renewal even with
# "ביטול" right after it.
_PERIODIC_RENEWAL = re.compile(r"(?:מתחדש|יתחדש|תתחדש)\S*\s+(?:מדי|כל|ל)\s*(?:שנה|שנתיים|\d+|תקופ)|(?:ה)?מתחדשות")


def renewal_only_after_cancellation(document_text: str) -> bool:
    flat = re.sub(r"\s+", " ", document_text or "")
    if _PERIODIC_RENEWAL.search(flat) or _PERIODIC_RENEWAL.search(flat[::-1]):
        return False
    hits = [m.start() for m in _DOC_RENEWAL.finditer(flat)]
    return bool(hits) and all(_CANCEL_NEAR.search(flat[max(0, i - 150):i + 150]) for i in hits)


def claims_deduction(segment: str) -> bool:
    """A positive deduction claim; "אינו מנוכה" / "לא ינוכה" (the document's "בנוסף") is not one."""
    for m in DEDUCTION_CLAIM.finditer(segment or ""):
        if not _NEGATED.search(segment[max(0, m.start() - 12):m.start()]):
            return True
    return False


_SEGMENT = re.compile(r"(?:[^,;.\n·]|,(?=\d{3})|\.(?=\d))+[,;.\n·]?")  # never inside a figure ("50,000", "0.75")


def drop_segments(text: str, bad) -> str:
    """`text` without the comma / clause segments `bad(segment)` flags ("15% עד 50,000 ₪, מנוכה מהפיצוי המלא" -> "15% עד 50,000 ₪")."""
    kept = [seg for seg in _SEGMENT.findall(text or "") if not bad(seg)]
    out = re.sub(r"\s{2,}", " ", "".join(kept)).strip(" ,;:·\n")
    return out + "." if out and (text or "").rstrip().endswith(".") and not out.endswith(".") else out


# A consultation cap is a count a year and an amount a consultation (client, 2026-12-26, #21: Harel 462 §3.1 "שלוש התייעצויות בכל
# שנת ביטוח ועד לסך של 1500 ₪ להתייעצות" was shown "1,500 ₪ להתייעצות בשנה" / "עד 1,500 ₪ בשנה").
_COUNT_WORD = {"אחת": 1, "שתי": 2, "שתיים": 2, "שלוש": 3, "ארבע": 4, "חמש": 5, "שש": 6}
_CONSULT_DOC = re.compile(
    r"(אחת|שתי|שתיים|שלוש|ארבע|חמש|שש|\d)\s+התייעצויות\s+(?:בכל\s+)?(?:שנת\s+(?:ה)?ביטוח|בשנה|לשנה)"
    r"[^.;]{0,30}?(\d{1,3}(?:,\d{3})+|\d{3,})\s*(?:₪|ש[\"״]ח)?[^.;]{0,25}?להתייעצות")
_CONSULT_PER_YEAR = re.compile(r"(עד\s+)?(\d{1,3}(?:,\d{3})+|\d{3,})\s*₪\s+(?:(?:ל|לכל\s+)התייעצות\s+)?(?:בשנה|לשנה)(?![^.;]{0,12}התייעצויות)")


def consultation_cap(document_text: str) -> tuple[int, int] | None:
    """(consultations a year, amount a consultation) when the document states a per-consultation cap."""
    m = _CONSULT_DOC.search(re.sub(r"\s+", " ", document_text or ""))
    if not m:
        return None
    n = int(m.group(1)) if m.group(1).isdigit() else _COUNT_WORD[m.group(1)]
    return n, int(m.group(2).replace(",", ""))


def fix_consultation_cap(text: str, document_text: str) -> str:
    """'1,500 ₪ (להתייעצות) בשנה' -> '3 התייעצויות בשנה, עד 1,500 ₪ להתייעצות' when the document caps each consultation."""
    if not text or "התייעצ" not in text or not _CONSULT_PER_YEAR.search(text):
        return text
    cap = consultation_cap(document_text)
    if not cap:
        return text
    n, amount = cap

    def sub(m: re.Match) -> str:
        if int(m.group(2).replace(",", "")) != amount:
            return m.group(0)
        return f"{n} התייעצויות בשנה, עד {amount:,} ₪ להתייעצות"
    return _CONSULT_PER_YEAR.sub(sub, text)


# 5b. Bullet boundaries, BCC vs SCC (client, 2026-12-27, systemic QA check 2; #7 Clal 2670, #29 Menorah 903, Direct 220/01,
#     Hachshara 178): "אלא אם כן התפשטו" is printed under Squamous Cell Carcinoma only - "Basal Cell Carcinoma מוחרג אלא אם התפשט"
#     moves SCC's carve-out onto BCC. Unless the document ties a spread condition to BCC itself, a BCC item loses it.
_BCC = re.compile(r"BCC|Basal\s*Cell|בזאלי|תאי\s+בסיס", re.I)
_SCC = re.compile(r"SCC|Squamous|קשקש", re.I)
_SPREAD = re.compile(r"\s*,?\s*(?:אלא\s+אם(?:\s+כן)?|למעט\s+(?:אם|כאשר)|אם\s+לא|אך\s+מכוסה\s+אם|מכוסה\s+אם)[^;.,⁞\n]*?התפשט\S*(?:\s+(?:ל|אל)\S+(?:\s+\S+){0,3})?|\s*,?\s*(?:אם|כאשר)\s+התפשט\S*(?:\s+(?:ל|אל)\S+(?:\s+\S+){0,3})?")
_SEG_BREAK = re.compile(r"[;⁞\n]|(?<=[.])\s|,(?=\s*(?:\d|[A-Za-z]{3,}|ו?(?:ה)?(?:SCC|BCC|מלנומ|Squam|Basal)))", re.I)


def document_ties_spread_to_bcc(document_text: str) -> bool:
    """The document prints a spread condition right after BCC (before SCC or the next numbered item)."""
    flat = re.sub(r"\s+", " ", document_text or "")
    for m in _BCC.finditer(flat):
        # up to SCC, the next numbered / lettered item (".1", ")א", "ב.", "3.2") or a ";" - a visual-order line (Clal 2909 / 2670,
        # AIG, Ayalon 1346: "Basal Cell Carcinoma- וHyperkeratosis .1 אלא אם כן התפשטוSquamous Cell") puts SCC's carve-out after BCC
        seg = re.split(r"Squamous|SCC|קשקש|\d+\.\d+|;|(?<!\S)(?:\.\d{1,2}|\d{1,2}\.|\.[א-ו]|[א-ו]\.|\)[א-ו]|\(?[א-ו]\))(?!\S)",
                       flat[m.end():m.end() + 120], maxsplit=1, flags=re.I)[0]
        if re.search(r"התפשט", seg):
            return True
    return False


# The two skin cancers named together under one carve-out (client, 2026-12-27, #22 Harel 466, #23 Harel 541, #38 Phoenix 5630):
# "Basal Cell Carcinoma ו-Squamous Cell Carcinoma אלא אם התפשטו", "Basal Cell Carcinoma/Squamous Cell Carcinoma ללא התפשטות",
# "Hyperkeratosis, Basal Cell Carcinoma, Squamous Cell Carcinoma מוחרגים אלא אם התפשטו" - every PDF prints BCC (with Hyperkeratosis)
# as its own item and the carve-out under SCC only. Split into two items: "Basal Cell Carcinoma (בכל מקרה); Squamous Cell ... אלא אם".
_BCC_NAME = r"(?:Basal\s*Cell(?:\s*Carcinoma)?|BCC|קרצינומה\s+של\s+תאי\s+בסיס|(?:סרטן|קרצינומה)\s+(?:ה)?בזאלי\S*)"
_SCC_NAME = r"(?:Squamous\s*Cell(?:\s*Carcinoma)?|SCC|קרצינומה\s+(?:ה)?קשקשית|(?:סרטן|קרצינומה)\s+(?:ה)?קשקשי\S*)"
_BCC_SCC_JOINED = re.compile(r"(" + _BCC_NAME + r")(\s*(?:\(BCC\))?\s*(?:,|/|ו-?|-|\+|או)?\s*(?:ו-?)?\s*)(" + _SCC_NAME + r"(?:\s*\(SCC\))?)", re.I)
BCC_SPLIT_NOTE = "(בכל מקרה)"


def split_joined_bcc_scc(text: str, document_text: str = "") -> str:
    """'BCC ו-SCC אלא אם התפשטו' -> 'BCC (בכל מקרה); SCC אלא אם התפשטו' unless the document ties the carve-out to BCC (see above)."""
    if not text or "התפשט" not in text or not _BCC.search(text) or document_ties_spread_to_bcc(document_text):
        return text

    def sub(m: re.Match) -> str:
        tail = text[m.end():m.end() + 80]
        if "התפשט" not in re.split(r"[;⁞\n]|(?<=[.])\s", tail, maxsplit=1)[0]:
            return m.group(0)
        return f"{m.group(1)} {BCC_SPLIT_NOTE}; {m.group(3)}"
    return _BCC_SCC_JOINED.sub(sub, text)


def fix_bcc_spread(text: str, document_text: str) -> str:
    """'Basal Cell Carcinoma מוחרג אלא אם התפשט' -> 'Basal Cell Carcinoma מוחרג' when the carve-out is SCC's (see 5b); two names
    joined under one carve-out are split (split_joined_bcc_scc)."""
    if not text or not _BCC.search(text) or "התפשט" not in text or document_ties_spread_to_bcc(document_text):
        return text
    text = split_joined_bcc_scc(text, document_text)
    out, pos = [], 0
    for m in list(_SEG_BREAK.finditer(text)) + [None]:
        end = m.start() if m else len(text)
        seg = text[pos:end]
        if _BCC.search(seg) and not _SCC.search(seg) and "התפשט" in seg:
            new = _SPREAD.sub("", seg).rstrip()
            seg = new + "." if seg.rstrip().endswith(".") and not new.endswith(".") else new
        out.append(seg + (text[m.start():m.end()] if m else ""))
        pos = m.end() if m else len(text)
    return "".join(out)


# 5c. No inferred "ללא הגבלת זמן" (client, 2026-12-27, #34 Migdal מזור מורחב): an appendix that sends its pre-existing condition
#     exclusion to the General Terms ("סעיף 20 ('חריג מצב רפואי קודם') המופיע בתנאים הכלליים ... חלים גם על תוכנית זו") states no
#     duration - "קיים חריג ללא הגבלת זמן" is inferred from silence. Also Menorah 707 / 708 ("כמפורט בסעיף 20 לתנאים הכלליים ...
#     חל ללא הגבלת זמן"), Hachshara 532 / Harel 512 (regulations). The duration reads "משך החריג אינו מפורט בנספח". An appendix
#     with its own clause and no general-terms reference (Phoenix 191 "מצב בריאות שהיה קיים בעת הוצאת הפוליסה") keeps its wording.
# also the bare "החריג אינו מוגבל לתקופה (בנספח) (אלא לפי התקנות / אלא חל כל עוד ...)" (Ayalon א"ל1, Clal 4154, Direct 200/01, Menorah 708)
_UNLIMITED = re.compile(r"\s*,?\s*(?:(?:ה)?חריג\s+(?=אינו|איננו))?(?:(?:אינו\s+מוגבל\s+(?:ל|ב)?(?:תקופה|זמן)\s+)?(?:אלא\s+)?(?:ה?חל\s+)?\(?\s*(?:ללא|בלי)\s+הגבל(?:ת|ה)\s+"
                        r"(?:ב)?זמן(?:\s+(?:מפורשת|בנוסח|בנספח))*\s*\)?"
                        r"|(?:אינו|איננו)\s+מוגבל\s+(?:ל|ב)?(?:תקופה|זמן)(?:\s+(?:מפורשת|בנוסח|בנספח))*"
                        r"(?:\s+אלא\s+(?:ה?חל\s+כל\s+עוד|לפי)[^.;⁞\n]*)?)")
_UNLIMITED_IN_DOC = re.compile(r"(?:ללא|בלי)\s+הגבל(?:ת|ה)\s+(?:ב)?זמן|ללא\s+הגבלת\s+תקופה")
_PREEXIST_SUBJ = re.compile(r"מצב(?:\s+ה?רפואי|\s+(?:ה)?בריאות)?\s+(?:ה)?(?:קודם|קיים)|שהיה\s+קיים\s+בעת|מצבו\s+הרפואי\s+הקודם")
_PREEXIST_REF = re.compile(r"תנאי(?:ם)?\s+(?:ה)?כלליים|תנאים\s+(?:ה)?כללים|תקנות|סעיף\s+20|חוזר\s+(?:ה)?מפקח")
UNLIMITED_NOTE = "משך החריג אינו מפורט בנספח"


def preexisting_duration_unstated(document_text: str) -> bool:
    """The PDF states no duration of its own for the pre-existing condition exclusion: it never says "ללא הגבלת זמן", and it names
    the exclusion only next to a General Terms / regulations reference (or not at all)."""
    flat = re.sub(r"\s+", " ", document_text or "")
    if _UNLIMITED_IN_DOC.search(flat) or _UNLIMITED_IN_DOC.search(flat[::-1]):
        return False
    for x in (flat, flat[::-1]):
        for m in _PREEXIST_SUBJ.finditer(x):
            # a continuity clause ("ללא חיתום מחדש או בחינה מחודשת של מצב רפואי קודם", Menorah 707 / 708 / 709) is no exclusion
            if re.search(r"(?:בחינה|בדיקה)\s+(?:מחודשת\s+)?(?:של\s+)?$|חיתום[^.]{0,40}$", x[max(0, m.start() - 60):m.start()]):
                continue
            w = x[max(0, m.start() - 250):m.end() + 250]
            if not (_PREEXIST_REF.search(w) or _PREEXIST_REF.search(w[::-1])):
                return False
    return True


def fix_unlimited_preexisting(text: str, document_text: str, about_preexisting: bool = False) -> str:
    """"חריג מצב רפואי קודם ללא הגבלת זמן" -> "חריג מצב רפואי קודם, משך החריג אינו מפורט בנספח" where the PDF states no duration
    (5c). about_preexisting: the whole text is on that subject (its question / topic); else only a clause that names it."""
    if not text or not _UNLIMITED.search(text) or not preexisting_duration_unstated(document_text):
        return text
    out, pos = [], 0
    for m in list(re.finditer(r"[.;⁞\n]", text)) + [None]:
        end = m.start() if m else len(text)
        seg = text[pos:end]
        if _UNLIMITED.search(seg) and (about_preexisting or _PREEXIST_SUBJ.search(seg)):
            def rep(u: re.Match, seg=seg) -> str:
                before = seg[:u.start()].strip(" ,(:")
                return UNLIMITED_NOTE if not before or before in ("החריג", "חריג") else ", " + UNLIMITED_NOTE
            new = _UNLIMITED.sub(rep, seg)
            new = re.sub(r"^\s*(?:ה)?חריג\s*(?=" + UNLIMITED_NOTE + ")", "", new)
            new = re.sub(r",?\s*החריג,\s*(?=" + UNLIMITED_NOTE + ")", ", ", new)  # "..., החריג ללא הגבלת זמן"
            new = re.sub(re.escape(UNLIMITED_NOTE) + r"(?=[^\s.,;:)])", UNLIMITED_NOTE + " ", new)
            seg = (" " if seg[:1] == " " and not new.startswith(" ") else "") + new
        out.append(seg + (text[m.start():m.end()] if m else ""))
        pos = m.end() if m else len(text)
    return "".join(out)


def inferred_denial(document_text: str):
    """1c: a predicate on one clause - "אין חריג מלידה / למצב רפואי קודם" where the PDF never prints that exclusion (it is in General
    Terms the PDF does not hold). pre_only=True asks only about the pre-existing subject."""
    flat = re.sub(r"\s+", " ", document_text or "")
    both = " ".join((flat, flat[::-1], re.sub(r"\s+", " ", _line_reversed(document_text))))
    cong, pre = not _CONGENITAL_EXCL_IN_DOC.search(both), not _PREEXIST_IN_DOC.search(both)

    def bad(c: str, pre_only: bool = False) -> bool:
        return bool((not pre_only and cong and _CONGENITAL_DENIED.search(c)) or pre and _PREEXIST_DENIED.search(c))
    return bad


# A deductible sent to the policy schedule (client, 2026-12-28, #11 Direct 92/01 p.1 "השתתפות עצמית: כמפורט בדף פרטי הביטוח"): its
# amount and even its existence are unknown - never "קיימת השתתפות עצמית", never a green "אין" opposite it (page `dedSched`).
SCHEDULE_REF = re.compile(r"(?:דף|בדף|לדף)\s+(?:ה)?פרטי\s+(?:ה)?(?:ביטוח|פוליסה)|(?:דף|בדף)\s+(?:ה)?רשימה|מפרט\s+(?:ה)?(?:ביטוח|פוליסה)")
_DED_FIGURE = re.compile(r"\d[\d,.]*\s*(?:₪|ש[\"״]ח|%|אחוז|שקל)|₪\s*\d")
_DED_NONE_START = re.compile(r"^\s*(?:✓\s*)?(?:אין|ללא|לא\s+קיימת|לא\s+קיים)\s+(?:ה)?השתתפות")
SCHEDULE_DEDUCTIBLE = "ההשתתפות העצמית כמפורט בדף פרטי הביטוח – הסכום לא מפורט בנספח"


def deductible_in_schedule(text: str | None) -> bool:
    """The deductible text only sends to the policy schedule: no amount or rate of its own, not a "none"."""
    t = text or ""
    return bool(SCHEDULE_REF.search(t)) and not _DED_FIGURE.search(t) and not _DED_NONE_START.search(t)


def fix_schedule_deductible(text: str | None) -> str | None:
    """"קיימת השתתפות עצמית כפי שמפורט בדף פרטי הביטוח" -> the neutral SCHEDULE_DEDUCTIBLE (idempotent)."""
    if not deductible_in_schedule(text) or (text or "").strip().rstrip(".") == SCHEDULE_DEDUCTIBLE:
        return text
    return SCHEDULE_DEDUCTIBLE + "."


# Survival vs qualifying / waiting period (client, 2026-12-28, #6 Clal 2909 d10 "תנאי זכאות" showed "אכשרה: 14 ימים"; #7 Clal 2670
# "המתנה לאחר גילוי: 14 ימים"): the days the insured must stay alive after the diagnosis ("לא נפטר במשך 14 יום") are the survival
# period (תקופת הישרדות), never the qualifying (אכשרה, 90 days there) or waiting (המתנה) period. A label belongs to the survival
# period when its day figure is the appendix's survival figure and none of its qualifying / waiting figures.
SURVIVAL_QUESTIONS = ("base.survival_period_details", "base.survival_period_exists", "critical_illness.death_within_survival")
QUALIFYING_QUESTIONS = ("base.qualifying_period_details", "base.qualifying_period_exists", "critical_illness.pre_existing_waiting",
                        "base.waiting_period_details", "base.waiting_period_exists")
_DAYS = re.compile(r"(\d+)\s*(?:-\s*)?(?:יום|ימים|יממות)(?![א-ת])")
# "אכשרה: 14 ימים", "תקופת האכשרה היא 14 יום", "המתנה של 14 ימים" - the period word labels the figure (nothing but a short connector
# between them: "לאחר תום תקופת האכשרה, ובתנאי שהמבוטח לא נפטר במשך 14 יום" is right and stays).
PERIOD_LABEL_DAYS = re.compile(r"(?P<w>(?:ה)?(?:אכשרה|המתנה))(?P<gap>\s*(?::|–|-|=)?\s*(?:(?:היא|הינה|הוא|של|בת|למשך|בן)\s+)?)"
                               r"(?P<n>\d+)(?=\s*(?:-\s*)?(?:יום|ימים|יממות)(?![א-ת]))")


def _days_of(answers: dict, questions) -> set[int]:
    out = set()
    for q in questions:
        a = answers.get(q)
        t = a[1] if isinstance(a, (list, tuple)) and len(a) > 1 else a
        out |= {int(x) for x in _DAYS.findall(t or "")} if isinstance(t, str) else set()
    return out


def survival_only_days(answers: dict) -> set[int]:
    """The appendix's survival-period day figures that are none of its qualifying / waiting figures (answers: question -> [status, text,
    ...] or question -> text)."""
    return _days_of(answers, SURVIVAL_QUESTIONS) - _days_of(answers, QUALIFYING_QUESTIONS)


def survival_label(label: str) -> str:
    """"אכשרה" -> "הישרדות", "המתנה לאחר גילוי" -> "הישרדות לאחר גילוי", "תקופת אכשרה" -> "תקופת הישרדות"."""
    return re.sub(r"(?:ה)?(?:אכשרה|המתנה)", lambda m: _survival_word(m.group(0)), label, count=1)


def _survival_word(w: str) -> str:
    """"אכשרה" / "המתנה" -> "הישרדות", with the article: "האכשרה" / "ההמתנה" -> "ההישרדות" ("המתנה" starts with its own ה)."""
    return ("ה" if w.startswith(("הא", "ההמ")) else "") + "הישרדות"


def fix_survival_label(text: str | None, days: set[int]) -> str | None:
    """Relabel a survival figure written as a qualifying / waiting period ("אכשרה: 14 ימים" -> "הישרדות: 14 ימים"); idempotent."""
    if not text or not days:
        return text

    def sub(m):
        if int(m.group("n")) not in days:
            return m.group(0)
        return _survival_word(m.group("w")) + m.group("gap") + m.group("n")
    return PERIOD_LABEL_DAYS.sub(sub, text)


def fix_survival_nums(nums: list | None, days: set[int]) -> list | None:
    """Short-form figures {l, v, u}: a day figure of the survival period labeled "אכשרה" / "המתנה" gets the survival label."""
    if not nums or not days:
        return nums
    out = []
    for n in nums:
        l, u = n.get("l") or "", n.get("u") or ""
        if re.search(r"אכשרה|המתנה", l) and re.search(r"יום|ימים|יממות", u) and n.get("v") in days and "הישרד" not in l:
            n = {**n, "l": survival_label(l)}
        out.append(n)
    return out


def apply_global_guardrails(question_id: str, answer_text: str, document_text: str) -> str:
    """The client's global guardrails (2026-12-25) on one answer: general terms, invented deductions, termination events
    listed as exclusions, reinstatement written as renewal. Returns the text (empty when nothing is left)."""
    text = answer_text or ""
    if not text:
        return text
    if question_id == _CONGENITAL_QUESTION and defers_to_general_terms(document_text) and not _CONGENITAL_IN_DOC.search(
            re.sub(r"\s+", " ", document_text or "")):
        if _CONGENITAL_WORD.search(text):
            text = _drop_clauses(_CONGENITAL_ASIDE.sub("", text), _CONGENITAL_WORD.search)
        note = f"חריג מחלה מלידה / תורשתית: {GENERAL_TERMS_NOTE}."
        if GENERAL_TERMS_NOTE not in text:
            text = f"{text} {note}".strip() if text else note
    elif question_id == _CONGENITAL_QUESTION and (_CONGENITAL_DENIED.search(text) or _PREEXIST_DENIED.search(text)) \
            and subject_to_general_terms(document_text):
        # Own exclusions, but subject to general terms it does not hold (1c): "אין חריג מלידה / למצב רפואי קודם" where the PDF
        # never names the subject is inferred from silence (Phoenix 5282: "אין בנספח חריג ... למצב רפואי קודם", §4.3 -> general terms).
        bad = inferred_denial(document_text)
        if any(bad(c) for line in text.split("\n") for c in _CLAUSE.findall(line)):
            subject = "חריג מצב רפואי קודם / מחלה מלידה" if bad(text, pre_only=True) else "חריג מחלה מלידה / תורשתית"
            text = _drop_clauses(_CONGENITAL_ASIDE.sub("", text), bad).rstrip(" ,;:")
            if text and text[-1] not in ".?!":
                text += "."
            note = f"{subject}: {GENERAL_TERMS_NOTE}."
            text = f"{text} {note}".strip() if text else note
    if question_id in _DEDUCTION_QUESTIONS and claims_deduction(text) and not document_deducts(document_text):
        text = drop_segments(text, claims_deduction)
    if question_id == _EXCLUSION_QUESTION:
        is_term = lambda c: bool(TERMINATION_ITEM.match(_LIST_NUMBER_START.sub("", c)))  # noqa: E731
        if any(is_term(c) for line in text.split("\n") for c in _CLAUSE.findall(line)):
            text = _drop_clauses(text, is_term)
            if text and text[-1] not in ".?!":
                text += "."
    if question_id == "base.deductible_exists":
        text = fix_schedule_deductible(text)
    text = fix_consultation_cap(text, document_text)
    text = fix_bcc_spread(text, document_text)
    text = fix_unlimited_preexisting(text, document_text, about_preexisting=question_id == _CONGENITAL_QUESTION)
    if question_id == _RENEWAL_QUESTION and _RENEWS.search(text) and renewal_only_after_cancellation(document_text):
        text = re.sub(r"[ \t]{2,}", " ", _RENEWS.sub("", text)).strip(" ,;:\n")
        if "ביטול" not in text:
            text = f"{text} חידוש רק לאחר ביטול (החזרה לתוקף), לא חידוש אוטומטי.".strip()
    return text


def drop_unsupported_claims(question_id: str, answer_text: str, document_text: str) -> str:
    """Remove three claims the model makes without the document saying them (audit 2026-12-21)."""
    text = answer_text or ""
    # whitespace-flattened, and reversed too: a clause may break across lines, and
    # a visual-order page reads backwards - both only make the rules more cautious.
    flat = re.sub(r"\s+", " ", document_text or "")
    doc = flat + " \n " + flat[::-1]
    if _REFUND_OF_DEDUCTIBLE.search(text) and not _DOC_REFUNDS_DEDUCTIBLE.search(doc):
        # only a "refund" of exactly the plan's own deductible amount: that is the
        # deductible misread, never a real refund (those have no fixed amount)
        deductibles = {m.group(1).replace(",", "") for m in _DOC_DEDUCTIBLE_AMOUNT.finditer(doc)}

        def misread(clause: str) -> bool:
            amounts = {n.replace(",", "") for n in _NUMBER.findall(clause)}
            if not _REFUND_OF_DEDUCTIBLE.search(clause) or _NEGATED.search(clause):
                return False
            return bool(amounts & deductibles) or not _DOC_REFUND_WORD_NEAR.search(doc)
        before = text
        text = _drop_clauses(text, misread)
        if text and text != before and text[-1] not in ".?!":
            text += "."
    if question_id == _RENEWAL_QUESTION and _INSURER_MAY_CHANGE.search(text) and not _DOC_MAY_CHANGE.search(doc):
        # the bare template sentence (it echoes the question); a clause with notice /
        # approval / section details is quoted from somewhere and stays
        def cut(m: re.Match) -> str:
            return m.group(0) if _DETAILED_CLAIM.search(m.group(0)) else ""
        text = re.sub(r"[ \t]{2,}", " ", _INSURER_MAY_CHANGE_PART.sub(cut, text)).strip(" ,;:\n")
        if text and text[-1] not in ".?!":
            text += "."
    if (
        question_id == _CONGENITAL_QUESTION
        and _CONGENITAL_WORD.search(text)
        and not _CONGENITAL_DENIED.search(text)
        and not _CONGENITAL_IN_DOC.search(doc)
        and not defers_to_general_terms(document_text)  # there: unknown, never "none" (global guardrails 2026-12-25)
        and not subject_to_general_terms(document_text)  # nor where general terms it lacks apply (Ayalon 1346, #4)
    ):
        text = _CONGENITAL_ASIDE.sub("", text)
        text = _drop_clauses(text, _CONGENITAL_WORD.search)
        text = _NO_CONGENITAL + text if text else _NO_CONGENITAL.strip()
    return apply_global_guardrails(question_id, text, document_text)


def validate_answers(batch: QuestionAnswerBatch, document_text: str) -> dict[str, str]:
    """Downgrades unsupported FOUND answers to AMBIGUOUS in place and returns
    {question_id: reason} for each one it changed."""
    doc_numbers = numbers_mentioned(document_text)
    doc_words = _words(document_text)
    reasons: dict[str, str] = {}

    for answer in batch.answers:
        evidence_text = answer.evidence_text or ""
        if answer.status in ("FOUND", "AMBIGUOUS") and _STATUS_WORD_ONLY.match(answer.answer_text or ""):
            answer.answer_text = None
            reasons[answer.question_id] = "the answer text was only a status word"
        if answer.status == "FOUND" and not (answer.answer_text or "").strip():
            # FOUND with nothing to show (Ayalon personal accidents 2023: waiting period details):
            # handled like an empty AMBIGUOUS - the quote, or NOT_FOUND.
            answer.status = "AMBIGUOUS"
        if (
            answer.status == "AMBIGUOUS"
            and not (answer.answer_text or "").strip()
            and not evidence_text.startswith(_PIPELINE_PLACEHOLDER)
        ):
            # An "unsure" with nothing to show (Clal 2670 claim requirements,
            # Direct 92/01 deductible): the reader gets the quote, or "none".
            if evidence_text.strip() and not _GENERAL_TERMS_ONLY.search(evidence_text):
                answer.answer_text = f'בנספח: "{evidence_text.strip()}"'
                reasons[answer.question_id] = "AMBIGUOUS without an answer: showing the quoted clause"
            else:
                answer.status = "NOT_FOUND"
                reasons[answer.question_id] = "changed AMBIGUOUS->NOT_FOUND: no answer and no quote"
                continue
        if answer.status in ("FOUND", "AMBIGUOUS") and answer.answer_text:
            cleaned = _clean_hedges(answer.answer_text)
            if answer.question_id in _NO_GUESS_QUESTIONS and _SPECULATION.search(cleaned):
                cleaned = re.sub(r"[ \t]{2,}", " ", _SPECULATION.sub("", cleaned)).strip(" ,;\n")
            if answer.question_id in _AGE_QUESTIONS:
                without_premium_ages = _drop_premium_ages(
                    cleaned, document_text, ages_only=answer.question_id == "base.age_limitations"
                )
                if without_premium_ages != cleaned:
                    cleaned = without_premium_ages
                    reasons[answer.question_id] = "removed an age the document only gives as a premium bracket"
            hedged = cleaned != answer.answer_text.strip()
            if hedged:
                answer.answer_text = cleaned or None
                reasons.setdefault(answer.question_id, "removed a hedge about documents/terms outside this appendix")
                if not cleaned:
                    answer.status = "NOT_FOUND"
                    if answer.question_id != _DEDUCTIBLE_QUESTION:
                        continue
            # A definite FOUND "אין השתתפות עצמית" stays as it is; only a
            # hedged or AMBIGUOUS "none found" becomes a plain NOT_FOUND.
            if (
                answer.question_id in _EXISTS_QUESTIONS
                and (hedged or answer.status == "AMBIGUOUS")
                and (not answer.answer_text or _NEGATIVE_ANSWER.search(answer.answer_text))
            ):
                answer.status = "NOT_FOUND"
                answer.answer_text = None
                reasons[answer.question_id] = "changed to NOT_FOUND: the answer says the appendix has none"
                if answer.question_id != _DEDUCTIBLE_QUESTION:  # it may still say "no deductible" explicitly
                    continue

        if (
            answer.question_id in _WAITING_QUESTIONS
            and answer.status in ("FOUND", "AMBIGUOUS")
            and STAYS_ALIVE.search(answer.evidence_text or "")
            and not _WAITING_MARKER.search(answer.evidence_text or "")
        ):
            # Direct Insurance 220/1 (review round 2): "waiting period" answered
            # AMBIGUOUS with an essay on its 14-day survival clause. A clause
            # requiring the insured to stay alive is the survival period, which
            # has its own question; this appendix has no waiting period.
            reasons[answer.question_id] = (
                f"changed {answer.status}->NOT_FOUND: the quoted clause requires the insured to stay "
                "alive - a survival period, not a waiting period"
            )
            answer.status = "NOT_FOUND"
            answer.answer_text = None
            continue

        if answer.status in ("FOUND", "AMBIGUOUS") and answer.answer_text:
            tidied = tidy_answer(answer.question_id, answer.answer_text)
            if tidied and tidied != answer.answer_text:
                answer.answer_text = tidied
                reasons.setdefault(answer.question_id, "trimmed wording (lead-in / section numbers / base index)")

        if (
            answer.question_id == _AGE_LIMIT_QUESTION
            and answer.status in ("FOUND", "AMBIGUOUS")
            and answer.answer_text
            and _TERM_WORDING.search(answer.answer_text)
            and not _AGE_WORDING.search(answer.answer_text)
        ):
            # Direct 189/01 (pilot 2026-12-21, twice despite a prompt rule): "ends
            # at loan repayment or after 15 years from the start" is the policy
            # term, not an age limit.
            reasons[answer.question_id] = f"changed {answer.status}->NOT_FOUND: the answer gives the policy term, not an age"
            answer.status = "NOT_FOUND"
            answer.answer_text = None
            continue

        if (
            answer.question_id == _WAR_QUESTION
            and answer.status in ("FOUND", "AMBIGUOUS")
            and answer.answer_text
            and _WAR_WORD.search(answer.answer_text)
            and not _NO_WAR.search(answer.answer_text)
            and not _WAR_WORD.search(document_text)
            and not _HOSTILE_WORD.search(document_text)
        ):
            # Direct 216/02 (pilot 2026-12-21, despite a prompt rule): a nuclear-only
            # exclusion ("חומר גרעיני מלחמתי") written as "exclusions for war".
            cleaned = re.sub(r"[ \t]{2,}", " ", _WAR_PHRASE.sub("", answer.answer_text)).strip()
            answer.answer_text = "אין חריג מלחמה בנספח. " + cleaned
            reasons[answer.question_id] = "the document has no war exclusion: removed 'war' from the answer"

        if answer.status in ("FOUND", "AMBIGUOUS") and answer.answer_text and _BALANCE_AT_START.search(answer.answer_text):
            if _BALANCE_AT_EVENT.search(document_text):
                # Direct 189/01: the loan balance is the one at the insured event
                # (definition 2); only the insured proportion is fixed at the start.
                answer.answer_text = _BALANCE_AT_START.sub(r"\1 במועד קרות מקרה הביטוח", answer.answer_text)
                reasons[answer.question_id] = "loan balance is the one at the insured event, as the document defines it"

        if answer.status in ("FOUND", "AMBIGUOUS") and answer.answer_text:
            fixed = drop_unsupported_claims(answer.question_id, answer.answer_text, document_text)
            if fixed != answer.answer_text:
                if fixed:
                    answer.answer_text = fixed
                    reasons[answer.question_id] = ("removed a claim the document does not make (deductible refund / congenital / insurer may change / "
                                                    "general terms / deduction / termination as exclusion / renewal)")
                else:
                    reasons[answer.question_id] = f"changed {answer.status}->NOT_FOUND: its only claim is not in the document"
                    answer.status = "NOT_FOUND"
                    answer.answer_text = None
                    continue

        if answer.status in ("FOUND", "AMBIGUOUS") and answer.answer_text:
            without_suicide = drop_suicide_exclusion_clauses(answer.question_id, answer.answer_text)
            if without_suicide != answer.answer_text:
                if without_suicide:
                    answer.answer_text = without_suicide
                    reasons[answer.question_id] = "removed a suicide exclusion - it is an exclusion, not this"
                else:
                    reasons[answer.question_id] = (
                        f"changed {answer.status}->NOT_FOUND: the answer only restates a suicide "
                        "exclusion, which is an exclusion, not this"
                    )
                    answer.status = "NOT_FOUND"
                    answer.answer_text = None
                    answer.evidence_text = None
                    answer.evidence_page = None
                    continue

        if answer.question_id == _DEDUCTIBLE_QUESTION and answer.status == "NOT_FOUND":
            quote = explicit_no_deductible(document_text)
            if quote:
                answer.status = "FOUND"
                answer.answer_text = "אין השתתפות עצמית (הנספח קובע זאת במפורש)."
                answer.evidence_text = quote
                reasons[answer.question_id] = "changed NOT_FOUND->FOUND: the appendix says there is no deductible"
        if answer.status != "FOUND":
            continue

        missing = [n for n in _answer_numbers(answer.answer_text or "", doc_numbers) if _is_checked(n)]
        if missing:
            reasons[answer.question_id] = (
                f"downgraded FOUND->AMBIGUOUS: number(s) {', '.join(missing)} not in document text"
            )
            answer.status = "AMBIGUOUS"
            continue

        evidence = answer.evidence_text or ""
        if answer.question_id == _DEDUCTIBLE_QUESTION:
            stated = f"{answer.answer_text or ''} {evidence}"
            if _NOT_A_DEDUCTIBLE.search(stated) and not _AMOUNT_OR_PERCENT.search(stated):
                reasons[answer.question_id] = (
                    "changed FOUND->NOT_FOUND: the quoted clause is a debt set-off or an "
                    "'if any' mention, not a deductible the appendix sets"
                )
                answer.status = "NOT_FOUND"
                continue

        amount_text = answer.answer_text or ""
        if (
            answer.question_id in _AMOUNT_QUESTIONS
            and _DEDUCTIBLE_WORD.search(amount_text)
            and not _NO_DEDUCTIBLE.search(amount_text)
        ):
            # Clal 4154 / AIG surgeries: "the 5,000 ₪ deductible is the sum insured".
            reasons[answer.question_id] = (
                "downgraded FOUND->AMBIGUOUS: the answer gives the deductible as the sum insured"
            )
            answer.status = "AMBIGUOUS"
            continue

        own_marker = _PERIOD_DETAIL_QUESTIONS.get(answer.question_id)
        if own_marker and STAYS_ALIVE.search(evidence) and not own_marker.search(evidence):
            reasons[answer.question_id] = (
                "downgraded FOUND->AMBIGUOUS: the quoted clause requires the insured to stay "
                "alive - a survival period, not this period"
            )
            answer.status = "AMBIGUOUS"
            continue

        # "אין השתתפות עצמית" with "אין אזכור להשתתפות עצמית בנספח" as its
        # evidence: the absence is the answer, there is no clause to quote
        # (Harel 481 / Menorah 689 showed "לא חד-משמעי" over "אין").
        if _STATES_NONE.match(answer.answer_text or "") and _NO_CLAUSE_EVIDENCE.match(evidence):
            continue

        evidence_words = _words(evidence)
        if len(evidence_words) >= _MIN_EVIDENCE_WORDS:
            overlap = len(evidence_words & doc_words) / len(evidence_words)
            if overlap < _MIN_EVIDENCE_OVERLAP:
                reasons[answer.question_id] = (
                    f"downgraded FOUND->AMBIGUOUS: evidence quote not found in document text "
                    f"(word overlap {overlap:.0%})"
                )
                answer.status = "AMBIGUOUS"

    derived = extensions_from_side_payments(batch)
    if derived:
        by_id = {a.question_id: a for a in batch.answers}
        extensions, calculation = by_id["base.extensions_exist"], by_id["base.benefit_calculation"]
        extensions.status = "FOUND"
        extensions.answer_text = derived
        extensions.evidence_text = calculation.evidence_text
        extensions.evidence_page = calculation.evidence_page
        extensions.evidence_section = calculation.evidence_section
        reasons["base.extensions_exist"] = (
            "changed NOT_FOUND->FOUND: benefit_calculation lists payments beside the reimbursement"
        )

    # Review round 5 (Ayalon 1326 vs Harel 512): exclusions answered as
    # termination conditions, premium-table ages as age limits, the
    # question echoed as exceptions-to-exceptions - see answer_scope.
    for qid, why in apply_scope_backstops(batch).items():
        reasons[qid] = why
        if qid == _DEDUCTIBLE_QUESTION and explicit_no_deductible(document_text):
            # The quote was the insurer's participation, but the appendix
            # does say "no deductible" elsewhere.
            deductible = next(a for a in batch.answers if a.question_id == qid)
            deductible.status = "FOUND"
            deductible.answer_text = "אין השתתפות עצמית (הנספח קובע זאת במפורש)."
            deductible.evidence_text = explicit_no_deductible(document_text)

    derived = exceptions_from_exclusions(batch)
    if derived:
        by_id = {a.question_id: a for a in batch.answers}
        exceptions, exclusions = by_id["base.exceptions_to_exceptions"], by_id["base.exclusions"]
        exceptions.status = "FOUND"
        exceptions.answer_text = derived
        exceptions.evidence_text = exclusions.evidence_text
        exceptions.evidence_page = exclusions.evidence_page
        exceptions.evidence_section = exclusions.evidence_section
        reasons["base.exceptions_to_exceptions"] = (
            "changed NOT_FOUND->FOUND: the exclusions answer quotes an 'except' clause"
        )

    return reasons


# The answer's own list numbering ("1) ... 9) ... 10)", "(4)", a line
# starting "11.") is not a figure from the document - it made 9 of the
# 2026-11-30 review answers "unsure" for nothing.
_LIST_MARKER = re.compile(
    r"(?m)(?:(?<=^)|(?<=[\s;:,(]))\(?\d{1,2}\)(?=\s)|(?:^|(?<=;)|(?<=;\s)|(?<=[.:]\s))\s*[-–]?\s*\d{1,2}\.(?=\s)"
)
# A comma is a thousands separator only before exactly three digits:
# "CIN1,2,3" is three numbers, not 123.
_ANSWER_NUMBER = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
# "150 אלף ₪" / "5 מיליון ₪" stand for 150,000 / 5,000,000 in the document.
_SCALED = re.compile(r"(\d+(?:\.\d+)?)\s*(אלף|מיליון)")
_SCALE = {"אלף": 1_000, "מיליון": 1_000_000}


def _answer_numbers(answer_text: str, doc_numbers: set[str]) -> list[str]:
    """Numbers the answer states that the document does not support."""
    text = _LIST_MARKER.sub(" ", answer_text)
    missing = []
    for match in _SCALED.finditer(text):
        value = normalize_number(str(round(float(match.group(1)) * _SCALE[match.group(2)])))
        if value not in doc_numbers and normalize_number(match.group(1)) not in doc_numbers:
            missing.append(value)
    text = _SCALED.sub(" ", text)
    missing += [n for n in (normalize_number(m) for m in _ANSWER_NUMBER.findall(text)) if n not in doc_numbers]
    return missing


def _is_checked(number: str) -> bool:
    try:
        return float(number) >= _MIN_CHECKED_NUMBER
    except ValueError:
        return False
