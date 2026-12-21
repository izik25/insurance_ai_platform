"""Rule-based Hebrew parsers for periods, monetary amounts, and percentages -
pure code, no LLM, no network. This is the "Rule-Based Validation... periods
... amounts" requirement (req 22): turning free text like "90 יום מתחילת
הביטוח" or "₪500,000" into a trustworthy number belongs here, not to an LLM
guess made while building the Canonical Coverage Profile.

Deliberately conservative: every function returns None rather than guessing
when the text doesn't match a recognized pattern. A missing normalized
value must never be silently invented (same principle as the FOUND/
NOT_FOUND/NOT_APPLICABLE/AMBIGUOUS question-bank statuses).

Patterns are calibrated against real strings pulled from the Phase 2 pilot
corpus (data/processed/taxonomy_analysis/period_amount_samples.txt), not
hand-guessed - see e.g. multi-condition periods ("90 יום למקרה ביטוח
ראשון; 365 ימים למקרה ביטוח נוסף"), week/hour units ("6 שבועות", "96
שעות"), and Migdal's "יחידות סכום ביטוח" (insurance-amount *units*, not a
directly convertible currency figure - deliberately excluded, see
parse_amount).
"""

from __future__ import annotations

import re

# Order matters: a plural/longer form that a shorter form is a PREFIX of
# must come first in the alternation, since regex alternation picks the
# first alternative that matches at a given position, not the longest
# (e.g. "חודש" is a prefix of "חודשים" - if "חודש" came first, matching
# "5 חודשים" would only ever capture "חודש").
PERIOD_UNIT_TO_DAYS = {
    "שנתיים": 730,
    "שנים": 365,
    "שנה": 365,
    "שבועות": 7,
    "שבוע": 7,
    "חודשים": 30,
    "חודש": 30,
    "ימים": 1,
    "יום": 1,
}
# The unit may carry the definite article ("90 הימים הראשונים", "14 הימים
# הסמוכים" - Phoenix 191 / Direct 220/01 came out as no period at all).
_PERIOD_PATTERN = re.compile(
    # "2.5 שנים" (Phoenix 9629, round 2) was read as 5 years: decimals count.
    r"(?<![\d.])(\d+(?:\.\d+)?)\s*ה?(שנתיים|שנים|שנה|שבועות|שבוע|חודשים|חודש|ימים|יום|שעות|שעה)"
)
# "שנתיים וחצי" / "שנה וחצי" - counted in months like the "(30 חודשים)" the
# same clauses usually spell out (Ayalon 1120 came out as 730 days).
_HALF_YEAR_PATTERN = re.compile(r"(?<![א-ת])(שנתיים|שנה|(\d+)\s*שנים)\s+וחצי")
# Any unit word and any number, for the last-resort fallback below.
_ANY_UNIT = re.compile(r"(?<![א-ת])ה?(שנים|שנה|שבועות|שבוע|חודשים|חודש|ימים|יום)(?![א-ת])")
_ANY_NUMBER = re.compile(r"(?<![\d.,])(\d{1,3})(?![\d.,]*\d)")

# Spelled-out numbers ("שלושה חודשים", "שנים עשר חודשים") - confirmed live:
# Menorah appendix 108's waiting period is written "שלושה חודשים" and came
# out of the v1 parser as no number at all. Compound forms first, for the
# same prefix reason as PERIOD_UNIT_TO_DAYS above ("שנים עשר" vs "שנים").
HEBREW_NUMBER_WORDS = {
    "שנים עשר": 12, "שניים עשר": 12, "שתים עשרה": 12, "שתיים עשרה": 12,
    "אחד עשר": 11, "אחת עשרה": 11,
    "אחד": 1, "אחת": 1, "שניים": 2, "שתיים": 2, "שני": 2, "שתי": 2,
    "שלושה": 3, "שלוש": 3, "ארבעה": 4, "ארבע": 4, "חמישה": 5, "חמש": 5,
    "שישה": 6, "שש": 6, "שבעה": 7, "שבע": 7, "שמונה": 8, "תשעה": 9, "תשע": 9,
    "עשרה": 10, "עשר": 10, "עשרים": 20, "שלושים": 30, "שישים": 60, "תשעים": 90,
}
_WORD_PERIOD_PATTERN = re.compile(
    r"(?<![א-ת])("
    + "|".join(sorted((re.escape(w) for w in HEBREW_NUMBER_WORDS), key=len, reverse=True))
    + r")\s+(שנים|שנה|שבועות|שבוע|חודשים|חודש|ימים|יום|שעות|שעה)"
)
# Dual forms are a number+unit in one word ("חודשיים" = two months).
_DUAL_PERIOD_PATTERN = re.compile(r"(?<![א-ת])(שנתיים|חודשיים|שבועיים|יומיים)(?![א-ת])")
DUAL_TO_DAYS = {"שנתיים": 730, "חודשיים": 60, "שבועיים": 14, "יומיים": 2}
# "<years> ו<months> חודשים" in one period ("שנתיים ושישה חודשים",
# "שנתיים ו-6 חודשים" = 30 months, Migdal/AIG mortgage). Without it the dual
# "שנתיים" alone (730) or the trailing "6 חודשים" (180) would be read.
_YEARS_AND_MONTHS_PATTERN = re.compile(
    r"(?<![א-ת])(שנתיים|שנה|(\d+)\s*שנים)\s+ו-?\s*(\d+|"
    + "|".join(sorted((re.escape(w) for w in HEBREW_NUMBER_WORDS), key=len, reverse=True))
    + r")\s+(?:חודשים|חודש)"
)


def _years_and_months_days(match: re.Match) -> int:
    years = 2 if match.group(1) == "שנתיים" else 1 if match.group(1) == "שנה" else int(match.group(2))
    raw = match.group(3)
    months = int(raw) if raw.isdigit() else HEBREW_NUMBER_WORDS[raw]
    return (years * 12 + months) * 30
# "<unit> [one word] <number>" - unit (optionally with ה-), at most one word,
# then the number; the number must not itself start a new number+unit.
_REVERSED_PERIOD_PATTERN = re.compile(
    r"(?<![א-ת])ה?(שנים|שנה|שבועות|שבוע|חודשים|חודש|ימים|יום)(?:\s+[א-ת]+)?\s+(\d+)"
    r"(?!\d)(?!\s*(?:שנים|שנה|שבועות|שבוע|חודשים|חודש|ימים|יום|שעות|שעה|%|₪))"
)


def parse_period_to_days(text: str | None) -> int | None:
    """Extracts the FIRST number+unit period mention and converts to days.

    Real policy text often lists several periods for different sub-cases
    in one string (e.g. "90 יום למקרה ביטוח ראשון; 365 ימים למקרה ביטוח
    נוסף; 5 שנים ממועד ההחלמה המלאה מסרטן") - the first one is
    consistently the general/base case in the corpus sampled, so it's used
    as the pragmatic default. This is a v1 simplification, not a full
    parse of every conditional sub-period; multi-condition periods remain
    fully available as free text via *_period_raw alongside this value.

    Digits, spelled-out numbers ("שלושה חודשים") and dual forms
    ("חודשיים") are all recognized; whichever appears first in the text
    wins. A zero/OCR-damaged number ("00 יום" - a real scanned Harel
    appendix) returns None rather than a 0-day period.
    """
    if not text:
        return None
    candidates: list[tuple[int, int | None]] = []

    match = _HALF_YEAR_PATTERN.search(text)
    if match:
        years = 2 if match.group(1) == "שנתיים" else 1 if match.group(1) == "שנה" else int(match.group(2))
        candidates.append((match.start(), (years * 12 + 6) * 30))

    match = _YEARS_AND_MONTHS_PATTERN.search(text)
    if match:
        candidates.append((match.start(), _years_and_months_days(match)))

    # "למבוטח שגילו 65 שנים", "עד שמלאו 65 שנים" are ages, not periods: no
    # waiting/qualifying/survival period runs 40+ years (5 docs had 23725
    # days, agent audit 2026-12-20). Skip them and keep looking.
    match = next(
        (m for m in _PERIOD_PATTERN.finditer(text)
         if not (m.group(2) in ("שנים", "שנה") and float(m.group(1)) >= 40)),
        None,
    )
    if match:
        number = float(match.group(1))
        unit = match.group(2)
        if number == 0:
            days = None
        elif unit in ("שעה", "שעות"):
            days = max(1, round(number / 24))
        elif not number.is_integer() and unit in ("שנים", "שנה"):
            # counted in months like "שנתיים וחצי": 2.5 years -> 30 months -> 900 days
            days = round(number * 12) * 30
        else:
            days = round(number * PERIOD_UNIT_TO_DAYS[unit])
        candidates.append((match.start(), days))

    match = _WORD_PERIOD_PATTERN.search(text)
    if match:
        number = HEBREW_NUMBER_WORDS[match.group(1)]
        unit = match.group(2)
        if unit in ("שעה", "שעות"):
            days = max(1, round(number / 24))
        else:
            days = number * PERIOD_UNIT_TO_DAYS[unit]
        candidates.append((match.start(), days))

    match = _DUAL_PERIOD_PATTERN.search(text)
    if match:
        candidates.append((match.start(), DUAL_TO_DAYS[match.group(1)]))

    if not candidates:
        # RTL reading order can put the number after its unit (Phoenix 5630:
        # "הימים הראשונים 90 תקופת האכשרה..." for "90 הימים הראשונים").
        # Only a fallback - the normal order always wins when present.
        match = _REVERSED_PERIOD_PATTERN.search(text)
        if match and 0 < int(match.group(2)) < 1000:
            days = int(match.group(2)) * PERIOD_UNIT_TO_DAYS[match.group(1)]
            if days < 40 * 365:
                return days
        # Last resort for scrambled RTL text whose number landed far from its
        # unit (Direct 92/01: "תקופת אכשרה ימים אלא אם מפורט אחרת ... הביטוח90"):
        # only when the text holds exactly one number and one kind of unit,
        # so there is nothing to pair up wrongly.
        units = {PERIOD_UNIT_TO_DAYS[m.group(1)] for m in _ANY_UNIT.finditer(text)}
        # Never guess when the lone number may be something else: an age
        # ("מתחת לגיל 65, וחצי שנה" is not 65 years) or a section/decimal
        # ("כפי שנקבע בסעיף 2.3" is not 2 years). "85," (number then a comma)
        # used to crash int() here and with it a full fingerprint rebuild.
        tokens = [n.rstrip(",") for n in _ANY_NUMBER.findall(text)]
        if "גיל" in text or any("." in n for n in tokens):
            return None
        numbers = {int(n.replace(",", "")) for n in tokens if n}
        if len(units) == 1 and len(numbers) == 1 and 0 < next(iter(numbers)) < 1000:
            days = next(iter(numbers)) * next(iter(units))
            return days if days < 40 * 365 else None
        return None
    # A "N וחצי" match starts at the same place as the plain unit inside it
    # and must win over it.
    first = min(c[0] for c in candidates)
    at_first = [c for c in candidates if c[0] == first]
    return max(at_first, key=lambda c: c[1] or 0)[1]


# "יחידות סכום ביטוח" (insurance-amount UNITS) is Migdal's indexed-unit
# system - the shekel value of one unit lives elsewhere in the policy, not
# in this string, so a bare "600 יחידות..." must NOT be parsed as ₪600.
_UNIT_INDICATOR = re.compile(r"יחיד")

_ILS_PATTERN = re.compile(
    r"(?:₪\s*([\d,]+(?:\.\d+)?))|(?:([\d,]+(?:\.\d+)?)\s*(?:₪|ש[\"'״]?ח|שקלים|שקל|ש\.ח))"
)
_USD_PATTERN = re.compile(r"(?:\$\s*([\d,]+(?:\.\d+)?))|(?:([\d,]+(?:\.\d+)?)\s*(?:\$|דולר))")

_PERCENT_PATTERN = re.compile(r"(\d+(?:\.\d+)?)\s*%")


def parse_amount(text: str | None) -> tuple[float, str] | None:
    """Returns (value, currency) for the first recognized ILS/USD amount in
    `text`, or None if nothing parses (including deliberately for
    unit-based amounts - see _UNIT_INDICATOR)."""
    if not text:
        return None
    if _UNIT_INDICATOR.search(text):
        return None

    match = _ILS_PATTERN.search(text)
    if match:
        raw = match.group(1) or match.group(2)
        try:
            return float(raw.replace(",", "")), "ILS"
        except ValueError:
            return None

    match = _USD_PATTERN.search(text)
    if match:
        raw = match.group(1) or match.group(2)
        try:
            return float(raw.replace(",", "")), "USD"
        except ValueError:
            return None

    return None


def parse_percentage(text: str | None) -> float | None:
    if not text:
        return None
    match = _PERCENT_PATTERN.search(text)
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


_ANY_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_NUMBER_WITH_UNIT = re.compile(r"(\d[\d,]*)\s*(שנתיים|שנים|שנה|שבועות|שבוע|חודשים|חודש|ימים|יום)")
_WORD_WITH_UNIT = re.compile(
    r"(?<![א-ת])("
    + "|".join(sorted((re.escape(w) for w in HEBREW_NUMBER_WORDS), key=len, reverse=True))
    + r")\s+(שנים|שנה|שבועות|שבוע|חודשים|חודש|ימים|יום)"
)


def normalize_number(raw: str) -> str:
    value = raw.replace(",", "")
    if "." in value:
        value = value.rstrip("0").rstrip(".")
    return value


_GLUED_YEAR = re.compile(r"(?<!\d)\d(?:19|20)\d\d(?!\d)")


def numbers_mentioned(text: str) -> set[str]:
    """Every number mentioned in `text`, plus the day-counts its periods
    convert to (so "3 חודשים" also supports "90 יום") and the values of
    spelled-out numbers ("שלושה חודשים") - normalized via normalize_number.
    Used to check one text's numbers against another's."""
    numbers = {normalize_number(m) for m in _ANY_NUMBER.findall(text)}
    # A footnote mark glued to a year ("התשס"ד-2004" printed with footnote 2
    # reads "22004"): the year is still in the text (Harel 512, review round 5).
    numbers |= {m[-4:] for m in _GLUED_YEAR.findall(text)}
    for raw, unit in _NUMBER_WITH_UNIT.findall(text):
        value = int(raw.replace(",", ""))
        numbers.add(str(value * PERIOD_UNIT_TO_DAYS.get(unit, 1)))
    for word, unit in _WORD_WITH_UNIT.findall(text):
        value = HEBREW_NUMBER_WORDS[word]
        numbers.add(str(value))
        numbers.add(str(value * PERIOD_UNIT_TO_DAYS.get(unit, 1)))
    for dual, days in DUAL_TO_DAYS.items():
        if dual in text:
            numbers.add(str(days))
    # "שנתיים וחצי" supports the same 900 days parse_period_to_days gives it.
    for match in _HALF_YEAR_PATTERN.finditer(text):
        years = 2 if match.group(1) == "שנתיים" else 1 if match.group(1) == "שנה" else int(match.group(2))
        numbers.add(str((years * 12 + 6) * 30))
    for match in _YEARS_AND_MONTHS_PATTERN.finditer(text):
        numbers.add(str(_years_and_months_days(match)))
    return numbers
