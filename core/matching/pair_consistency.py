"""Free consistency checks of a comparison pair against the two appendices' own answers.

Page audit round 12 (2026-12-22, Phoenix 191 / Direct 216/02 / Migdal 2150): the
answers of each appendix were mostly right, but the comparison texts written by
the judge (difference rows, reasoning, summary points) contradicted them:

* a number the appendix never states - "אכשרה איילון 7 ימים" while Ayalon 1346's
  own answer says 90 days;
* a polarity flip - "אין גיל סיום ב-AIG" while AIG's own answer ends at 75;
  a summary row giving Direct 216/02 a war exclusion its own answer says it lacks;
* "=" (same in both) for a cover one side excludes - Direct 216/02 "covers"
  therapeutic catheterization like Migdal 2146, while its own answer excludes it;
* a material fact that differs between the two answers but never reaches the
  pair - Clal 2670 ends at 85 while Migdal 2150 has no end age, Clal 2670 halves
  the sum at 70 while Direct 220/01 never reduces it, and the pairs said nothing;
  Phoenix 191's road / work-accident exclusion appears in 4 of its 9 pairs and is
  missing from the other 5;
* a fact given to one side only that the other side has too - "Migdal halves at
  70" against Phoenix 5630, which halves at 70 as well.

Every check here compares texts that are already on the page - no PDF, no model
call. A finding is a lead: an answer may be the wrong side, and a pair may state
a PDF fact the answers omit. Read the finding against both answers (and the PDF
when they disagree) before changing anything.

Input is the review page DATA blob (scripts/export_review_data.py): docs with
`qa` {question_id: [status, answer, quote, page]} and `fpFull`, outcomes with
`f`, `t`, `r`, `diffs`, `rs`, `sp`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------- numbers

_NUM = re.compile(r"(?<![\d.,/])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(?![\d,]*\d)(?!\.\d)")
_SECTION_BEFORE = re.compile(r"(?:סעיף|סעיפים|פרק|נספח|תקנה|מס['׳]?|תכנית|תוכנית|לתנאים|קבוצה|דרגה|CIN|T)\s*-?\s*$")
_UNIT_AFTER = (
    ("pct", re.compile(r"^\s*(?:%|אחוז)")),
    ("money", re.compile(r"^\s*(?:₪|ש[\"״'׳]?ח(?![א-ת])|שקל)")),
    ("day", re.compile(r"^\s*(?:יום|ימים|ימי)(?![א-ת])")),
    ("month", re.compile(r"^\s*(?:חודש|חודשים|חודשי)(?![א-ת])")),
    ("year", re.compile(r"^\s*(?:שנה|שנים|שנות|שנת)(?![א-ת])")),
)
_AGE_BEFORE = re.compile(r"(?:גיל|לגיל|מגיל|בגיל|הגיל|עד גיל|ה)\s*-?\s*$")
_WORD_PERIODS = (
    (re.compile(r"חצי שנה"), 182.5),
    (re.compile(r"(?<![א-ת])[לבומש]?שנתיים|שתי שנ(?:ים|ות)"), 730.0),
    (re.compile(r"(?<![א-ת])(?:תוך|בתוך|במשך|לאחר|אחרי|למשך|של|עד|מעל) שנה(?![א-ת])"), 365.0),
    (re.compile(r"שלוש שנים"), 1095.0),
    (re.compile(r"חמש שנים|חמש שנות"), 1825.0),
    (re.compile(r"שישה חודשים|ששה חודשים"), 182.5),
    (re.compile(r"שלושה חודשים"), 91.0),
)
_ORDINALS = {"השני": 2, "השלישי": 3, "הרביעי": 4, "החמישי": 5, "השישי": 6, "השביעי": 7, "השמיני": 8,
             "התשיעי": 9, "העשירי": 10}
# "מהיום הרביעי" = from the 4th day (the short forms write it as "4 ימים").
_ORDINAL_DAY = re.compile(r"(?:יום|הלילה|לילה|היום) (" + "|".join(_ORDINALS) + r")(?![א-ת])")
_DAYS = {"day": 1.0, "month": 30.4, "year": 365.0}
# Units shown in the page's short forms (`nums` of as/bs/rs).
_NUM_UNITS = {"ימים": "day", "יום": "day", "חודשים": "month", "חודש": "month", "שנים": "year", "שנה": "year",
              "₪": "money", "%": "pct", "גיל": "age", "שעות": None, "פעמים": None, "": None}


@dataclass(frozen=True)
class Fact:
    kind: str      # period | money | pct | age
    value: float   # days for a period
    shown: str
    pos: int = field(default=-1, compare=False)


def _f(n: str) -> float:
    return float(n.replace(",", ""))


def text_facts(text: str) -> list[Fact]:
    """Number + unit facts in a page text. Section numbers and bare counts are skipped."""
    out: list[Fact] = []
    t = text or ""
    for m in _NUM.finditer(t):
        before, after = t[max(0, m.start() - 14): m.start()], t[m.end(): m.end() + 10]
        if _SECTION_BEFORE.search(before) or re.match(r"[./]\d", after):
            continue
        v = _f(m.group(1))
        unit = next((k for k, rx in _UNIT_AFTER if rx.match(after.lstrip(" -"))), None)
        p = m.start()
        if unit in _DAYS:
            out.append(Fact("period", v * _DAYS[unit], m.group(0) + " " + unit, p))
        elif unit in ("money", "pct"):
            out.append(Fact(unit, v, m.group(0), p))
        elif _AGE_BEFORE.search(before) and 0 < v <= 120:
            out.append(Fact("age", v, m.group(0), p))
        elif re.search(r"₪\s*$", before):
            out.append(Fact("money", v, m.group(0), p))
    for rx, days in _WORD_PERIODS:
        for m in rx.finditer(t):
            out.append(Fact("period", days, m.group(0), m.start()))
    for m in _ORDINAL_DAY.finditer(t):
        out.append(Fact("period", float(_ORDINALS[m.group(1)]), m.group(0), m.start()))
    return out


def nums_facts(nums: list[dict] | None) -> list[Fact]:
    out: list[Fact] = []
    for n in nums or []:
        try:
            v = float(n.get("v"))
        except (TypeError, ValueError):
            continue
        unit = _NUM_UNITS.get((n.get("u") or "").strip(), None)
        if unit in _DAYS:
            out.append(Fact("period", v * _DAYS[unit], f"{n.get('l')}={n.get('v')}{n.get('u')}"))
        elif unit in ("money", "pct", "age"):
            out.append(Fact(unit, v, f"{n.get('l')}={n.get('v')}{n.get('u')}"))
    return out


def _same(a: Fact, b: Fact) -> bool:
    if a.kind != b.kind:
        # "גיל 75" in one text, "75 שנים" (age written as years) in the other.
        if {a.kind, b.kind} == {"age", "period"}:
            age, per = (a, b) if a.kind == "age" else (b, a)
            return abs(per.value / 365.0 - age.value) < 0.01
        return False
    if a.kind == "period":
        return abs(a.value - b.value) <= max(2.0, 0.03 * max(a.value, b.value))
    return abs(a.value - b.value) < 1e-6


# ---------------------------------------------------------------- doc knowledge

_FP_PERIODS = ("waiting_period_days", "qualifying_period_days", "survival_period_days")
_FP_MONEY = ("benefit_amount_min", "benefit_amount_max", "maximum_benefit", "deductible_amount")
_FP_AGES = ("min_entry_age", "max_entry_age", "termination_age")


def doc_text(doc: dict) -> str:
    """All of an appendix's own answer texts (FOUND / AMBIGUOUS) and its raw fingerprint fields."""
    parts = [a[1] for a in (doc.get("qa") or {}).values() if a and a[1]]
    fp = doc.get("fpFull") or {}
    for k in ("qualifying_period_raw", "waiting_period_raw", "survival_period_raw", "age_raw"):
        if fp.get(k):
            parts.append(str(fp[k]))
    return "\n".join(parts)


def doc_facts(doc: dict) -> list[Fact]:
    t = doc_text(doc)
    out = text_facts(t)
    # A figure the answer states without a unit ("סכום הביטוח: 920,041") still counts.
    for m in _NUM.finditer(t):
        v = _f(m.group(1))
        out += [Fact("money", v, "bare"), Fact("pct", v, "bare"), Fact("age", v, "bare")]
    out.append(Fact("pct", 100.0, "full sum"))
    fp = doc.get("fpFull") or {}
    for k in _FP_PERIODS:
        if fp.get(k):
            out.append(Fact("period", float(fp[k]), k))
    for k in _FP_MONEY:
        if fp.get(k):
            out.append(Fact("money", float(fp[k]), k))
    for k in _FP_AGES:
        if fp.get(k):
            out.append(Fact("age", float(fp[k]), k))
    if fp.get("benefit_percentage"):
        out.append(Fact("pct", float(fp["benefit_percentage"]), "benefit_percentage"))
    return out


def _has(facts: list[Fact], f: Fact) -> bool:
    return any(_same(f, g) for g in facts)


# Company name stems as the judge writes them ("בהפניקס", "אצל ביטוח ישיר", "ב-AIG").
_STEMS = {
    "AIG": ("AIG",), "איילון": ("איילון",), "כלל": ("כלל",), "ביטוח ישיר": ("ישיר",), "הכשרה": ("הכשרה", "כשרה"),
    "הראל": ("הראל",), "מנורה": ("מנורה",), "מגדל": ("מגדל",), "הפניקס": ("הפניקס", "פניקס"),
}


def _stem_re(co: str) -> re.Pattern:
    stems = _STEMS.get(co, (co,))
    # "כלל" is also a word ("כלל החריגים", "לא ... בכלל"): a company only as a word on its own
    # and not "בכלל" right after a negation.
    if co == "כלל":
        return re.compile(r"(?<![א-ת])(?:ב|ו|ל|ש|וב|שב|ה)?-?כלל(?![א-ת])(?! ה[א-ת])")
    return re.compile("|".join(re.escape(s) for s in stems))


# ---------------------------------------------------------------- topics (polarity / missing difference)

_NEG = (r"(?:^|\s|-)[וש]?(?:אין|ללא|לא|אינו|אינה|אינם|אינן|בלי)(?![א-ת])")
# "the topic does not apply" stated after the keyword: "חריגים לתאונות דרכים ... לא מוזכרים"
_NEG_AFTER = r"(?:לא מוזכר|לא מפורט|לא צוינ|לא נקבע|לא קיימ|לא נדרש|אינה נדרשת|אינו נדרש|אינם מוזכרים|לא חל)"
# Negations of something else in the same clause: "15%, ללא תקרה, רק ל-CIS", "לא מנוכה מהפיצוי".
_NOT_THE_TOPIC = (r"(?:ללא|אין|בלי|לא|לא צוין|לא צוינה) (?:ניכוי|תקרה|הגבלה|חיתום|השתתפות|תלות|קשר|הצהרת|צורך|תשלום פרמיה)"
                  r"|(?:לא|אינו|אינה) (?:מנוכה|ינוכה|יופחת|מופחת|יקוזז|מסתיים|מסתיימת|פוקע)")
_LIST_DENIAL = re.compile(r"\s*ו?(?:אין|ללא|לא קיים|לא נמצא)\s+(?:חריג|החרגה)(?![א-ת])[^,;:]*(?:,[^,;:]*)*$")
_EXCEPT = re.compile(r"\s(?:למעט|פרט ל|מלבד|חוץ מ|אלא אם)")


def said(text: str, rx: str, exclusion: bool = False) -> bool | None:
    """What a text says about a topic: True (has it), False (has not), None (does not say).

    Decided by the first clause naming the topic; text in parentheses and after
    "למעט" is an exception, not the statement ("10 ימים (למעט סרטן - אין תקופת
    הישרדות)" says the survival period exists). For an exclusion topic "לא מכוסה" /
    "מוחרג" means the exclusion exists.
    """
    t = re.sub(r"\([^)]*\)", " ", text or "")
    # "חריגי מלחמה...: כפוף לתנאים הכלליים (לא מפורט בנספח)" (global guardrails 2026-12-25): the general terms are not in the
    # PDF - the text does not say whether the exclusion exists.
    for sentence in re.split(r"[;.\n]\s*", text or ""):
        if re.search(rx, sentence) and re.search(r"כפוף לתנאים ה?כלליים", sentence):
            return None
    t = _EXCEPT.split(t)[0]
    for clause in re.split(r"[;.\n]\s*|\s[–-]\s|:\s", t):
        if re.match(r"\s*(?:ב|ל)?(?:סרטן|מחלת)", clause):
            continue
        m = re.search(rx, clause)
        if not m:
            continue
        excluded = re.search(r"מוחרג|לא מכוס|אינו מכוס|אינה מכוס|אינם מכוס|לא ישולם", clause) \
            and not re.search(r"אין (?:חריג|החרגה)|לא (?:קיים|מוזכר|נמצא)[א-ת]* (?:חריג|החרגה)", clause)
        if excluded:
            # an exclusion topic: the exclusion exists; a cover topic ("לא מכוסה - צנתור כלילי מוחרג
            # במפורש", Clal 2909, round 12): the cover does not
            return bool(exclusion)
        # A leading "אין חריג" denies every item of its list (2026-12-31, AIG Extra Care d3: "אין חריג לנשק גרעיני או לקרינה,
        # לתאונת דרכים או לתאונת עבודה" - no road-accident exclusion).
        if _LIST_DENIAL.match(clause[: m.start()]):
            return False
        # Only the list item holding the keyword: "שימוש בסמים לא רפואיים, ..., שירות צבאי" is not negated.
        before = re.sub(_NOT_THE_TOPIC, " ", clause[: m.start()].rsplit(",", 1)[-1])
        if re.search(_NEG, before) or re.search(_NEG_AFTER, clause[m.end():]):
            return False
        return True
    return None


@dataclass
class Topic:
    name: str
    rx: str                        # the topic in a pair text / answer
    own: callable                  # doc -> True / False / None (unknown)
    value: callable | None = None  # doc -> comparable value when both have it
    cats: tuple = ()               # categories (prefix) where a missing difference is checked
    exclusion: bool = False
    row_rx: str | None = None      # a pair row is about the topic only if its title matches (None = rx)
    row_skip: str = r"קטין|קטינ|ילד|מוות|נפטר|פטירה|פוליסת המשך|הריון|לידה"  # titles about a side issue
    one_sided: bool = False        # check rows that give the topic to one side only

    def row(self, title: str) -> bool:
        return bool(re.search(self.row_rx or self.rx, title)) and not re.search(self.row_skip, title)


def _ans(doc: dict, *qids: str) -> str:
    qa = doc.get("qa") or {}
    return " ".join((qa.get(q) or [None, ""])[1] or "" for q in qids)


def _status(doc: dict, qid: str) -> str | None:
    a = (doc.get("qa") or {}).get(qid)
    return a[0] if a else None


def _end_age(doc: dict):
    v = (doc.get("fpFull") or {}).get("termination_age")
    if not v:
        return None
    # A minors-only end age (Phoenix 191: "קטין ... 18") is not the cover's end.
    if float(v) <= 21:
        return None
    return float(v)


def _has_end_age(doc: dict):
    if _end_age(doc):
        return True
    t = _ans(doc, "base.age_limitations", "base.termination_conditions")
    if re.search(r"(?:אין|לא נקבע|ללא|לא מוזכר)[א-ת]* גיל (?:סיום|מקסימלי לסיום)", t):
        return False
    return None


_RED = r"(?:מופחת|יופחת|יופחתו|יקטנו|מוקטן|יוקטן|מצטמצם|יפחת|הפחתה|הפחתת|ירד|יורד)"


def _age_reduction(doc: dict):
    t = _ans(doc, "base.age_limitations", "base.insurance_amount_details", "base.benefit_calculation")
    for c in re.split(r"[;.\n]", t):
        if re.search(_RED, c) and re.search(r"גיל\s*\d{2}|מגיל", c):
            s = said(c, _RED)
            if s is not None:
                return s
    # the age question was answered and names no reduction: there is none (Direct 220/01 "ends at 75", round 12)
    return False if _status(doc, "base.age_limitations") == "FOUND" else None


def _reduction_value(doc: dict):
    t = _ans(doc, "base.age_limitations", "base.insurance_amount_details", "base.benefit_calculation")
    for c in re.split(r"[;.\n]", t):
        if re.search(_RED, c) and said(c, _RED):
            m = re.search(r"(?:מגיל|בגיל|החל מגיל|לאחר גיל|מעל גיל|גיל ביטוחי|הגיע לגיל)\s*(\d{2})", c)
            if m:
                return float(m.group(1))
    return None


def _excl(rx: str):
    def own(doc: dict):
        t = _ans(doc, "base.accident_war_military_exclusions")
        if not t:
            return None
        s = said(t, rx, exclusion=True)
        if s is None:
            s = said(_ans(doc, "base.exclusions"), rx, exclusion=True)
        if s is None and _status(doc, "base.accident_war_military_exclusions") == "FOUND":
            return False
        return s
    return own


def _survival(doc: dict):
    if (doc.get("fpFull") or {}).get("survival_period_days"):
        return True
    if _status(doc, "base.survival_period_exists") == "NOT_FOUND":
        return False
    s = said(_ans(doc, "base.survival_period_exists", "base.survival_period_details"), r"תקופת (?:ה)?הישרדות|הישרדות")
    return s


def _days(field_: str):
    def v(doc: dict):
        x = (doc.get("fpFull") or {}).get(field_)
        return float(x) if x else None
    return v


def _early(doc: dict):
    st = _status(doc, "critical_illness.partial_states_covered")
    if st is None:
        return None
    t = _ans(doc, "critical_illness.partial_states_covered")
    if st != "FOUND" or re.match(r"\s*(?:אין|לא)(?![א-ת])", t):
        return False
    return True


def _recurrence(doc: dict):
    st = _status(doc, "critical_illness.repeat_compensation")
    if st is None:
        return None
    t = _ans(doc, "critical_illness.repeat_compensation")
    if st != "FOUND" or re.match(r"\s*(?:אין|לא)(?![א-ת])", t):
        return False
    return True


def _catheter(doc: dict):
    ex = said(_ans(doc, "base.exclusions", "critical_illness.excluded_states"), r"צנתור", exclusion=True)
    if ex:
        return False
    cov = said(_ans(doc, "base.covered_events", "base.covered_scope", "base.insured_event"), r"צנתור")
    return cov


_WAR = r"(?<!גרעיני )מלחמ|(?:פעילות|פעולה|פעולות|שירות|אופי) (?:בעלת אופי )?צבא|(?:פעולת|פעולות|מעשה|מעשי) איבה|צה\"ל|כוחות (?:ה)?ביטחון|זרועות הביטחון|מערכות הביטחון"
_MAY_CHANGE = r"(?:רשאי|רשאית|יכול|יכולה)[^.;]{0,25}(?:לשנות|לשנותם|לעדכן)|לשנות (?:את )?(?:ה)?תנאים|בתנאים (?:ובפרמיות )?(?:ש)?(?:ה)?מבטח (?:קובע|יקבע)|בתנאים שייקבעו"
_SURV = r"תקופת (?:ה)?הישרדות|(?<![א-ת])הישרדות"
_QUAL = r"תקופת (?:ה)?אכשרה"
TOPICS: tuple[Topic, ...] = (
    Topic("גיל סיום", r"גיל (?:ה)?סיום|מסתיים בגיל|סיום הכיסוי בגיל|סיום בגיל|עד גיל [5-9]\d", _has_end_age, _end_age,
          ("health.critical_illness", "health.transplants", "health.surgeries", "life"), row_rx=r"גיל (?:ה)?סיום|סיום הכיסוי"),
    Topic("הפחתת סכום לפי גיל", _RED + r"[^.;]{0,40}(?:גיל|50%|מחצית)|(?:גיל|מגיל)\s*\d{2}[^.;]{0,30}" + _RED,
          _age_reduction, _reduction_value, ("health.critical_illness",), row_rx=r"הפחת|מופחת|מחצית", one_sided=True),
    # War / hostile acts / military activity as one topic: "גרעיני מלחמתי" (nuclear material) is not it.
    Topic("חריג מלחמה / צבא", _WAR, _excl(_WAR), None, ("health", "life"), exclusion=True,
          row_rx=r"מלחמ|צבא|איבה|^חריגים(?: כלליים)?$"),
    Topic("חריג תאונת דרכים", r"תאונ(?:ת|ות) (?:דרכים|עבודה)", _excl(r"תאונ(?:ת|ות) (?:דרכים|עבודה)"), None,
          ("health.transplants", "health.critical_illness", "health.surgeries"), exclusion=True, row_rx=r"תאונ|^חריגים(?: כלליים)?$"),
    Topic("תקופת הישרדות", _SURV, _survival, _days("survival_period_days"), ("health.critical_illness",),
          row_rx=r"^(?:תקופת )?(?:ה)?הישרדות"),
    Topic("תקופת אכשרה", _QUAL, lambda d: True if _days("qualifying_period_days")(d) else None,
          _days("qualifying_period_days"), ("health.critical_illness", "health.transplants", "life"),
          row_rx=r"^תקופת (?:ה)?אכשרה(?: למקרה (?:ביטוח )?ראשון)?$"),
    Topic("סרטן מוקדם", r"סרטן מוקדם|מצבים מוקדמים|מצב מוקדם|in situ|CIS", _early, None, ("health.critical_illness",),
          row_rx=r"מוקדם|CIS|in situ"),
    Topic("מקרה שני / הישנות", r"הישנות|מקרה (?:ביטוח )?(?:שני|נוסף)|סרטן (?:שני|נוסף|חוזר)", _recurrence, None,
          ("health.critical_illness.cancer",), row_rx=r"הישנות|(?:מקרה|סרטן) (?:ביטוח )?(?:שני|נוסף|חוזר)"),
    Topic("צנתור", r"צנתור", _catheter, None, (), row_rx=r"צנתור"),
)


# ---------------------------------------------------------------- findings

@dataclass
class Finding:
    kind: str          # fingerprint | number | polarity | same | one_sided | missing
    f: int
    t: int
    doc: int | None    # the appendix the claim is about
    where: str         # diff:<topic> | sp:<topic> | reasoning | rs
    claim: str
    detail: str = ""
    key: tuple = field(default=(), repr=False)

    def as_dict(self) -> dict:
        return {"kind": self.kind, "f": self.f, "t": self.t, "doc": self.doc, "where": self.where,
                "claim": self.claim, "detail": self.detail}


def _side_texts(o: dict):
    """(doc index, row title, text, nums) for every text of the pair that speaks for one side."""
    f, t = o["f"], o["t"]
    for d in o.get("diffs") or []:
        yield f, "diff:" + d.get("topic", ""), d.get("document_a") or "", (d.get("as") or {}).get("nums")
        yield t, "diff:" + d.get("topic", ""), d.get("document_b") or "", (d.get("bs") or {}).get("nums")
    for p in o.get("sp") or []:
        a, b = p.get("a") or "", p.get("b") or ""
        yield f, "sp:" + p.get("t", ""), a, None
        yield t, "sp:" + p.get("t", ""), (a if b == "=" else b), None


def _row_pairs(o: dict):
    """(side, other side, row title, side text, other side text) for every row of the pair, both ways."""
    f, t = o["f"], o["t"]
    rows = [("diff:" + d.get("topic", ""), d.get("document_a") or "", d.get("document_b") or "") for d in o.get("diffs") or []]
    rows += [("sp:" + p.get("t", ""), p.get("a") or "", p.get("b") or "") for p in o.get("sp") or [] if p.get("b") != "="]
    for where, a, b in rows:
        yield f, t, where, a, b
        yield t, f, where, b, a


def _negated_near(text: str, pos: int) -> bool:
    """"לא נקבעה הפחתה של סכום הביטוח לאחר גיל 70" quotes the other side's figure: skip it."""
    seg = re.split(r"[.;,]", text[max(0, pos - 70): pos])[-1]
    return bool(re.search(_NEG, seg))


def _attributed(text: str, stems: dict[int, re.Pattern]):
    """(doc, fact, sentence) for each period / age in a reasoning text that one company's name claims.

    Hebrew puts the figure both ways: "בכלל יש תקופת הישרדות של 14 יום" (name, then
    figure) and "14 יום במנורה, 10 ימים בהראל" (figure, then "ב" + name). A name
    right after the figure wins; otherwise the last name before it in the sentence.
    """
    for sent in re.split(r"(?<=[.;])\s+", text or ""):
        marks = sorted((m.start(), m.end(), i) for i, rx in stems.items() for m in rx.finditer(sent))
        if not marks:
            continue
        parens = [(m.start(), m.end()) for m in re.finditer(r"\([^)]*\)", sent)]
        for fact in text_facts(sent):
            # A name inside parentheses speaks only for the figures inside the same parentheses.
            box = [p for p in parens if p[0] <= fact.pos < p[1]]
            marks_f = [(a, b, i) for (a, b, i) in marks
                       if not any(p[0] <= a < p[1] for p in parens) or any(p[0] <= a < p[1] for p in box)]
            if fact.kind not in ("period", "age") or fact.pos < 0:
                continue
            # A name later in the same comma-free stretch: "14 יום במנורה", "14 ימים נדרשת רק באיילון".
            stop = re.search(r"[,;.)]|לעומת|ו?בעוד|ואילו|(?:^|\s)ו?(?:לא|אין)(?![א-ת])", sent[fact.pos:])
            end = fact.pos + (stop.start() if stop else len(sent))
            same_box = [(a, b, i) for (a, b, i) in marks_f
                        if any(p[0] <= a < p[1] for p in box) == bool(box)]
            follows = [i for (a, b, i) in same_box if fact.pos < a <= end
                       and re.search(r"(?:\sב-?|\sאצל\s|\sל-?|^ב-?)$", sent[max(fact.pos, a - 6):a] or "") is not None]
            if follows:
                yield follows[0], fact, sent
                continue
            before = [i for (a, b, i) in marks_f if b <= fact.pos]
            if before:
                yield before[-1], fact, sent


def pair_text(o: dict) -> str:
    return " ".join([o.get("r") or ""]
                    + [f"{d.get('topic','')} {d.get('document_a','')} {d.get('document_b','')}" for d in o.get("diffs") or []]
                    + [f"{p.get('t','')} {p.get('a','')} {p.get('b','')}" for p in o.get("sp") or []]
                    + [str(p) for p in ((o.get("rs") or {}).get("pts") or [])])


def check_fingerprint(doc: dict) -> list[Finding]:
    """Fingerprint figures (shown on the page as chips and fed to the judge) that the answers never state.

    Ayalon 1346: qualifying_period_days=7 while its answer says 90 (the judge then wrote
    "אכשרה 7 ימים" into pairs); Phoenix 191: termination_age=18, the minors' end age,
    shown as the cover's end age.
    """
    out: list[Finding] = []
    fp = doc.get("fpFull") or {}
    facts = text_facts("\n".join(a[1] for a in (doc.get("qa") or {}).values() if a and a[1]))
    i = doc.get("i")
    for k in _FP_PERIODS:
        if fp.get(k) and not _has(facts, Fact("period", float(fp[k]), k)):
            out.append(Finding("fingerprint", i, i, i, "fp:" + k, f"{k}={fp[k]}", "not in the answers"))
    if fp.get("termination_age"):
        v = float(fp["termination_age"])
        ages = facts + [Fact("age", _f(m.group(1)), "bare") for m in _NUM.finditer(_ans(doc, "base.age_limitations", "base.termination_conditions", "base.eligibility_conditions"))]
        if not _has(ages, Fact("age", v, "termination_age")):
            out.append(Finding("fingerprint", i, i, i, "fp:termination_age", f"termination_age={fp['termination_age']}", "not in the answers"))
        elif v <= 21:
            out.append(Finding("fingerprint", i, i, i, "fp:termination_age", f"termination_age={fp['termination_age']}",
                               "a minors' end age shown as the cover's end age"))
    return out


def check_pair(o: dict, docs: list[dict]) -> list[Finding]:
    f, t = o["f"], o["t"]
    A, B = docs[f], docs[t]
    out: list[Finding] = []
    own = {f: doc_facts(A), t: doc_facts(B)}

    # 1. numbers a side's text gives it that its own answers never state
    for i, where, text, nums in _side_texts(o):
        other = t if i == f else f
        facts = [x for x in text_facts(text) if not (x.kind in ("age", "period") and _negated_near(text, x.pos))]
        for fact in facts + nums_facts(nums):
            if _has(own[i], fact):
                continue
            note = "in the other appendix's answers" if _has(own[other], fact) else "in neither appendix's answers"
            if fact.kind in ("money", "pct", "age") and note.startswith("in the other"):
                continue  # "עד 30,000 ₪" / "אם הצטרף עד גיל 18" may well be both; checked from the other side
            out.append(Finding("number", f, t, i, where, fact.shown, note + ": " + text[:160]))
    if A["co"] != B["co"]:
        stems = {f: _stem_re(A["co"]), t: _stem_re(B["co"])}
        for i, fact, sent in _attributed(o.get("r") or "", stems):
            if not _has(own[i], fact) and not _negated_near(sent, fact.pos):
                out.append(Finding("number", f, t, i, "reasoning", fact.shown, sent[:220]))
        for n in (o.get("rs") or {}).get("nums") or []:
            named = [i for i in (f, t) if stems[i].search(n.get("l") or "")]
            if len(named) == 1:
                for fact in nums_facts([n]):
                    if fact.kind in ("period", "age") and not _has(own[named[0]], fact):
                        out.append(Finding("number", f, t, named[0], "rs", fact.shown))

    # 2. polarity: a row about the topic says "has" / "has not" against the side's own answer
    for i, where, text, _ in _side_texts(o):
        title = where.split(":", 1)[1]
        for tp in TOPICS:
            if not tp.row(title):
                continue
            mine = tp.own(docs[i])
            s = said(text, tp.rx, tp.exclusion)
            if mine is None or s is None or s == mine:
                continue
            out.append(Finding("polarity", f, t, i, where,
                               f"{tp.name}: the pair says {'yes' if s else 'no'}, the answer says {'yes' if mine else 'no'}", text[:160]))
    # 2b. "the insurer may change the terms" written for a side whose own answers never say so
    #     (Hachshara 532 / Migdal 2350 vs Phoenix 191, round 12; pattern 24 of the 12-21 audit).
    for i, where, text, _ in _side_texts(o):
        if re.search(_MAY_CHANGE, text) and not said(text, _MAY_CHANGE) is False:
            own_t = _ans(docs[i], "base.policy_term_renewal", "base.termination_conditions",
                         "base.material_terms_not_in_schema", "base.limitations")
            if not re.search(_MAY_CHANGE + r"|רשאי|רשאית|שינוי (?:ה)?תנאים|שינוי דמי", own_t):
                out.append(Finding("polarity", f, t, i, where, "the insurer may change terms: not in the side's own answers", text[:160]))
    # 3. "=" in a summary row for a topic the two answers differ on
    for p in o.get("sp") or []:
        if (p.get("b") or "") != "=":
            continue
        for tp in TOPICS:
            if not tp.row(p.get("t") or ""):
                continue
            ha, hb = tp.own(A), tp.own(B)
            if ha is not None and hb is not None and ha != hb:
                out.append(Finding("same", f, t, None, "sp:" + p.get("t", ""), f"{tp.name}: '=' but {A['co']} {ha}, {B['co']} {hb}"))
            elif tp.value and ha and hb:
                va, vb = tp.value(A), tp.value(B)
                if va is not None and vb is not None and va != vb:
                    out.append(Finding("same", f, t, None, "sp:" + p.get("t", ""), f"{tp.name}: '=' but {va} / {vb}"))

    # 4. one-sided: a row gives a topic to one side only, but the other side's own answers have it too
    #    (Migdal 2150 vs Phoenix 5630: "Migdal halves the sum at 70" while Phoenix halves at 70 as well).
    for x, y, where, tx, ty in _row_pairs(o):
        for tp in TOPICS:
            if not tp.one_sided or not re.search(tp.rx, tx) or re.search(tp.rx, ty):
                continue
            if not said(tx, tp.rx, tp.exclusion) or tp.own(docs[x]) is not True or tp.own(docs[y]) is not True:
                continue
            if tp.value:
                vx, vy = tp.value(docs[x]), tp.value(docs[y])
                if vx is None or vy is None or vx != vy:
                    continue
            out.append(Finding("one_sided", f, t, y, where,
                               f"{tp.name}: shown for {docs[x]['co']} only, {docs[y]['co']} has it too", ty[:160]))

    # 5. a material fact that differs between the two answers and is nowhere in the pair
    if o.get("st") != "dropped":
        txt = pair_text(o)
        cat = A.get("cat") or ""
        for tp in TOPICS:
            if not tp.cats or not any(cat.startswith(c) for c in tp.cats):
                continue
            ha, hb = tp.own(A), tp.own(B)
            differ = None
            if ha is not None and hb is not None and ha != hb:
                differ = f"{A['co']}: {ha}, {B['co']}: {hb}"
            elif tp.value and ha and hb:
                va, vb = tp.value(A), tp.value(B)
                if va is not None and vb is not None and va != vb:
                    differ = f"{A['co']}: {va:g}, {B['co']}: {vb:g}"
            if differ and not re.search(tp.rx, txt):
                out.append(Finding("missing", f, t, None, "pair", tp.name, differ))
    return out


def check_page(data: dict) -> list[Finding]:
    docs = data["docs"]
    for k, d in enumerate(docs):
        d.setdefault("i", k)
    out: list[Finding] = []
    for d in docs:
        out.extend(check_fingerprint(d))
    for o in data["outcomes"]:
        out.extend(check_pair(o, docs))
    return out
