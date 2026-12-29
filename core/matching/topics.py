"""Topic taxonomy of comparison lines (client, 2026-12-29: "fix the pair-card alignment layer once, for all 48").

A list line of a pair card ("התייעצות עם רופא מומחה אגב ניתוח", "טיפולי פוריות מוחרגים") is about one or more TOPICS - a cover type,
an exclusion type, a condition or a period type. Words alone do not say whether two wordings are the same line ("התייעצות טרום
ניתוחית עם מנתח הסכם" and "התייעצות עם רופא מומחה" share one word), nor whether an appendix that does not repeat a competitor's
words says nothing about it (d15 §3 p.5 covers consultations, d15 §8.2.5 excludes "פריון ו/או עקרות"). The topic does:

  - "לא מפורט בנספח" / "חסר במסמך" only when the appendix's own profile and PDF hold none of the line's topics (A1). When they do,
    the cell shows the appendix's own point or clause on that topic (export `topic_status`, page status "clause").
  - two items share a line only when their topics meet (A4: Menorah's prostate-surgery benefit is never opposite Phoenix's
    "מקרה ביטוח ראשון סרטן"); page `itemSim`, QA `scripts/qa_paircards.py` check A4.

One source for Python and the page: `TOPICS` is exported into the page data (`DATA.topics`) by scripts/export_review_data.py, so the
regexes use only syntax JavaScript reads the same way (no possessive / atomic groups, fixed-width look-behind only).
"""
from __future__ import annotations

import re

# id, kind ("cover" | "excl" | "cond"), pattern. "cond" topics are conditions and periods: they hold on either kind of line.
TOPICS: list[tuple[str, str, str]] = [
    # ------------------------------------------------------------------ cover: surgeries / health services
    ("consult", "cover", r"התייעצ|ייעוץ\s+(?:עם\s+)?(?:רופא|מנתח|מומחה)|יעוץ\s+(?:עם\s+)?(?:רופא|מנתח|מומחה)"),
    ("second_opinion", "cover", r"חוו?ת\s+(?:ה)?דעת\s+(?:\S+\s+){0,2}(?:שני|נוספ)|חוות\s+דעת\s+פתולוג"),
    ("surgeon_fee", "cover", r"שכר\s+(?:ה)?מנתח|שכר\s+(?:ה)?רופא\s+(?:ה)?מנתח"),
    ("anesthetist", "cover", r"מרדים|הרדמה"),
    ("operating_room", "cover", r"חדר\s+(?:ה)?ניתוח"),
    ("implant", "cover", r"תותב|(?<![א-ת])(?:ה|ו|ב|ל)?שתל(?:ים)?(?![א-ת])|איבר\s+מושתל|מושתל(?:ים)?\s+(?:בגופו|במבוטח)"),
    ("private_nurse", "cover", r"אח(?:\s*/\s*|ות\s+|\s+)פרטי"),
    ("replacement", "cover", r"(?:טיפול|טיפולים)\s+(?:ה)?מחליפ|תחליפ(?:י)?\s+ניתוח"),
    ("surgery_abroad", "cover", r"ניתוח\S*\s+(?:\S+\s+){0,3}(?:בחו[\"״']?ל|מחוץ\s+לישראל)"),
    ("transplant", "cover", r"השתל(?:ה|ת|ות)(?![א-ת])"),
    ("pre_transplant", "cover", r"(?:בדיק|הערכ|הכנ)\S*\s+(?:\S+\s+){0,3}(?:טרום|לפני)\s+(?:ה)?השתל|טרום\s*[-־]?\s*השתל"),
    ("flights", "cover", r"טיס(?:ה|ות)\s+(?:\S+\s+){0,2}(?:ל|מ)?(?:ה)?(?:השתל|טיפול|ניתוח|מבוטח|מלווה|חו)|כרטיס(?:י)?\s+טיס|הטס(?:ה|ת)|הוצאות\s+(?:ה)?(?:נסיע|טיס|דרך)"),
    ("companion", "cover", r"(?<![א-ת])(?:ל|ה|ו)?מלווה(?![א-ת])|(?<![א-ת])(?:ה|ו)?מלוו(?:ים)?(?![א-ת])"),
    ("psych", "cover", r"פסיכולוג|פסיכותרפ|תמיכה\s+נפשית|ליווי\s+נפשי"),
    ("rehab", "cover", r"שיקום"),
    ("screening", "cover", r"(?:בדיק\S*|מכוני?)\s+(?:ה)?סקר|(?<![א-ת])סקר(?:ים)?(?![א-ת])"),
    ("death", "cover", r"(?:פטירת|מות|מוות)\s+(?:ה)?מבוטח|(?<![א-ת])(?:ב|ל|ו)?(?:מוות|מות)(?![א-ת])"),
    ("disability", "cover", r"נכות|אובדן\s+כושר"),
    ("ambulance", "cover", r"אמבולנס|הטסה\s+רפואית|פינוי\s+(?:ב)?(?:אמבולנס|אווירי)"),
    ("special_treatment_abroad", "cover", r"טיפול\S*\s+(?:רפואי\s+)?(?:מיוחד\s+)?(?:\S+\s+){0,2}בחו[\"״']?ל"),
    ("drugs_basket", "cover", r"(?:תרופ\S*)\s+(?:\S+\s+){0,3}(?:סל|מחוץ\s+לסל)"),
    ("hospital_daily", "cover", r"(?:פיצוי|תגמול)\s+(?:\S+\s+){0,2}(?:יומי|ליום)\s+(?:\S+\s+){0,2}אשפוז|(?:יום|ימי)\s+אשפוז"),
    # ------------------------------------------------------------------ cover: critical illness / cancer
    ("first_event", "cover", r"מקרה\s+(?:ה)?ביטוח\s+(?:ה)?ראשון|(?:סרטן|מחלה|אירוע)\s+(?:ה)?ראשו(?:ן|נה)"),
    ("second_event", "cover", r"מקרה\s+(?:ה)?ביטוח\s+(?:ה)?(?:שני|נוסף|חוזר)|(?:סרטן|מחלה|מחלת\s+סרטן|גידול\s+ממאיר)\s+(?:ה)?(?:שני|שנייה|נוסף|נוספת|חוזר|חוזרת)|הישנות|מקרים\s+נוספים|מקרי\s+ביטוח\s+נוספים"),
    ("early_cancer", "cover", r"סרטן\s+(?:ה)?מוקדם|מצבים\s+מוקדמים|in[\s-]*situ|(?<![A-Za-z])CIS(?![A-Za-z])|טרום[\s-]*(?:ה)?ממאיר|טרום[\s-]*סרטני|סרטן\s+(?:ה)?מקומי"),
    ("breast_cis", "cover", r"(?:in[\s-]*situ|(?<![A-Za-z])CIS(?![A-Za-z])|מקומי)[^.;]{0,25}(?:ב)?שד(?![א-ת])|(?<![א-ת])(?:ב|ה)?שד(?![א-ת])[^.;]{0,25}(?:in[\s-]*situ|(?<![A-Za-z])CIS(?![A-Za-z])|מקומי)|סרטן\s+(?:ה)?שד\s+(?:ה)?מקומי"),
    ("cervix", "cover", r"(?:in[\s-]*situ|(?<![A-Za-z])CIS(?![A-Za-z])|מקומי|דיספלזי|סרטן|טרום)[^.;]{0,30}צוואר\s+(?:ה)?רחם|צוואר\s+(?:ה)?רחם[^.;]{0,30}(?:in[\s-]*situ|(?<![A-Za-z])CIS(?![A-Za-z])|מקומי|דיספלזי)|(?<![A-Za-z])CIN\s*[123]?(?![A-Za-z])"),
    ("prostate", "cover", r"ערמונית|gleason"),
    ("partial_offset", "cover", r"(?:מנוכה|ינוכה|ינוכו|יקוזז|יופחת|מקוזז)\S*\s+(?:\S+\s+){0,3}(?:מ)?(?:ה)?(?:פיצוי|סכום|תגמול)|בנוסף\s+(?:ו)?(?:מבלי|ללא|בלי)\s+לגרוע|(?:ישולם|משולם|ישולמו|משולמים)\s+(?:\S+\s+){0,3}בנוסף|בנוסף\s+לפיצוי"),
    # ------------------------------------------------------------------ excl: cancer definitions
    ("melanoma", "excl", r"מלנומה|melanoma"),
    ("bcc", "excl", r"basal|(?<![A-Za-z])BCC(?![A-Za-z])"),
    ("scc", "excl", r"squamous|(?<![A-Za-z])SCC(?![A-Za-z])"),
    ("hyperkeratosis", "excl", r"hyperkeratosis|היפרקרטוזיס"),
    ("leukemia", "excl", r"לויקמי|לוקמי|leukemia|לימפומה|lymphoma|הודג'?קין|hodgkin"),
    ("cll", "excl", r"(?<![A-Za-z])C\.?\s?L\.?\s?L(?![A-Za-z])|לימפוציטית\s+כרונית"),
    ("thyroid", "excl", r"תירואיד|תירואיד|תריס|בלוטת\s+(?:ה)?(?:תריס|תירואיד)|thyroid"),
    ("polyps", "excl", r"פוליפ"),
    ("mgus", "excl", r"MGUS|גמופתי"),
    ("tcell_skin", "excl", r"T[\s-]*cell"),
    ("aids", "excl", r"איידס|(?<![A-Za-z])AIDS(?![A-Za-z])|(?<![A-Za-z])HIV(?![A-Za-z])|כשל\s+(?:ה)?חיסוני|קפוזי|kaposi"),
    # ------------------------------------------------------------------ excl: general exclusions
    ("fertility", "excl", r"פוריות|פריון|עקרות|עיקור|הפרי(?:ה|ות)\s+(?:חוץ|מלאכותי)|(?<![A-Za-z])IVF(?![A-Za-z])"),
    ("pregnancy", "excl", r"הריון|היריון|(?<![א-ת])(?:ה|ו|ב|ל)?לידה(?![א-ת])|הפל(?:ה|ות)(?![א-ת])"),
    ("hostility", "excl", r"(?<![א-ת])(?:ו|ה|ב|ל|מ)?איבה(?![א-ת])|טרור|פיגוע|רקע\s+לאומני"),
    ("war", "excl", r"מלחמ"),
    ("military", "excl", r"צבא|צה[\"״']?ל|כוחות\s+(?:ה)?ביטחון|ביטחוני|משטרתי"),
    ("suicide", "excl", r"התאבד|פגיעה\s+עצמית|חבלה\s+עצמית|איבוד\s+(?:ל)?(?:ה)?דעת|סיכון\s+עצמי"),
    ("drugs", "excl", r"סמים|אלכוהול|שכרות|(?<![א-ת])(?:ב|ו)?סם(?![א-ת])"),
    ("nuclear", "excl", r"גרעינ|קרינה|רדיואקטיב|ביקוע|היתוך|נשק\s+(?:לא\s+קונבנציונלי|ביולוגי|כימי)"),
    ("crime", "excl", r"פלילי|עבירה"),
    ("riots", "excl", r"מהומות|פרעות|(?<![א-ת])(?:ו|ב)?מרד(?![א-ת])|מהפכה"),
    ("cosmetic", "excl", r"קוסמטי|אסתטי|ניתוחי\s+יופי"),
    ("bariatric", "excl", r"בריאטר|קיצור\s+(?:ה)?קיבה|(?<![A-Za-z])BMI(?![A-Za-z])"),
    ("dental", "excl", r"שיניים|דנטל"),
    ("experimental", "excl", r"ניסיוני"),
    ("sports", "excl", r"ספורט|צניחה|רחיפה|דאייה|גלישה\s+אווירית|טיפוס\s+(?:ה)?ר"),
    ("aviation", "excl", r"טיס(?:ה|ות)?\s+(?:\S+\s+){0,3}(?:שלא\s+כנוסע|כטייס|לא\s+כנוסע|בכלי\s+טיס)|כטייס|כלי\s+טיס"),
    ("preexisting", "excl", r"מצב\s+(?:ה)?(?:רפואי\s+)?(?:ה)?(?:קודם|קיים)|מחל(?:ה|ות)\s+(?:קודמת|קודמות|קיימת)"),
    ("congenital", "excl", r"מלידה|מולד|תורשת|גנטי"),
    ("before_start", "excl", r"לפני\s+(?:\S+\s+){0,2}(?:תחילת|מועד\s+תחילת)\s+(?:ה)?(?:ביטוח|כיסוי|תקופת)"),
    ("after_end", "excl", r"(?:לאחר|אחרי)\s+(?:ה)?(?:תום|סיום|סוף)\s+(?:תקופת\s+)?(?:ה)?(?:ביטוח|כיסוי|פוליסה)"),
    # ------------------------------------------------------------------ cond: conditions and periods (both kinds of line)
    ("qualifying", "cond", r"אכשרה"),
    ("waiting", "cond", r"המתנה"),
    ("survival", "cond", r"הישרדות|לא\s+(?:נפטר|יפטר|ימות)|(?<![א-ת])נפטר\s+(?:ה)?מבוטח\s+(?:\S+\s+){0,2}(?:תוך|במשך)"),
    ("in_force", "cond", r"(?:פוליסה|תכנית|תוכנית|ביטוח|כיסוי|נספח)\S*\s+(?:\S+\s+){0,4}בתוקף|בתוקף\s+(?:\S+\s+){0,4}(?:בעת|במועד)\s+(?:\S+\s+){0,1}(?:ה)?מקרה"),
    ("diagnosis_proof", "cond", r"אבחנה\s+(?:\S+\s+){0,3}(?:חד[\s-]?משמעית|מתועדת)|(?:חד[\s-]?משמעית|מתועדת)\s+(?:\S+\s+){0,2}(?:של\s+)?רופא"),
    ("insurer_exam", "cond", r"(?:בדיקה|בדיקת|לבדיקה)\s+(?:\S+\s+){0,3}(?:מטעם|מטעמו|מטעמה)|רופא\s+(?:\S+\s+){0,1}מטעם\s+(?:ה)?(?:מבטח|חברה)"),
    ("imaging_clear", "cond", r"הדמיה|הדמיות"),
    ("age_reduction", "cond", r"(?:הפחת|יפחת|מופחת|יופחת)\S*\s+(?:\S+\s+){0,5}(?:גיל|בגיל|מגיל)|(?:מגיל|בגיל|מעל\s+גיל)\s+\d+\s+(?:\S+\s+){0,5}(?:מופחת|הפחת|יפחת|יופחת)"),
    ("renewal", "cond", r"חידוש|מתחדש|התחדשות"),
    ("end_age", "cond", r"גיל\s+(?:ה)?(?:סיום|תום|יציאה)|(?:מסתיים|יסתיים|תסתיים)\s+(?:\S+\s+){0,3}(?:בגיל|בהגיע)"),
    ("deductible", "cond", r"השתתפות\s+(?:ה)?עצמית"),
    ("may_change", "cond", r"רשאי(?:ת)?\s+(?:\S+\s+){0,2}לשנות|בתנאים\s+(?:שונים|אחרים)|שינוי\s+(?:ה)?(?:תנאים|פרמיה|דמי\s+(?:ה)?ביטוח)"),
    ("network", "cond", r"(?:נותן|נותני|ספק|ספקי)\s+(?:\S+\s+){0,1}(?:שירות|שירותים)\s+(?:\S+\s+){0,1}(?:ב)?הסדר|(?:רופא|מנתח|מוסד)\s+(?:\S+\s+){0,1}(?:ש)?(?:ב)?(?:הסדר|הסכם)"),
]

COMPILED: list[tuple[str, str, re.Pattern]] = [(t, k, re.compile(p, re.I)) for t, k, p in TOPICS]
KIND = {t: k for t, k, _ in TOPICS}

# Topics too broad to decide that two wordings are one line, but that an appendix holds (A1) only with a more specific one beside
# them: the network and "renewal" ride on many lines. They count for A1, not for the A4 disjointness test.
SOFT_TOPICS = {"network", "deductible", "renewal", "qualifying", "waiting", "survival", "in_force", "diagnosis_proof", "companion",
               "age_reduction", "end_age", "may_change", "insurer_exam", "imaging_clear"}
# Topics a line of this kind may carry: a cover line is never "about" a general exclusion family and vice versa.
_LINE_KINDS = {"good": ("cover", "cond", "excl"), "bad": ("excl", "cond", "cover")}


def topics(text: str, kind: str | None = None) -> set[str]:
    """Every topic the text names. kind "good" / "bad": the line's kind (all topics are kept: a cover list can name a cancer type,
    an exclusion list a cover)."""
    t = text or ""
    return {tid for tid, k, rx in COMPILED if rx.search(t)}


def specific(ts: set[str]) -> set[str]:
    """The topics that say which line it is (not a condition riding on many lines)."""
    return {t for t in ts if t not in SOFT_TOPICS}


# One family of topics: an exclusion of war is the same line as hostile acts ("מלחמה, פעולות איבה" is one clause in every PDF);
# "סרטן מוקדם / CIS" holds the local cancers of the breast, cervix and prostate. Skin cancers are no family: a BCC line never
# holds SCC or Hyperkeratosis (guardrail 19).
FAMILIES = [{"war", "hostility"}, {"early_cancer", "breast_cis", "cervix"}]


def _closure(ts: set[str]) -> set[str]:
    out = set(ts)
    for f in FAMILIES:
        if ts & f:
            out |= f
    return out


def disjoint(a: str, b: str) -> bool:
    """Two item wordings are about different things: each names a specific topic and no topic (or topic family) is shared."""
    ta, tb = topics(a), topics(b)
    sa, sb = specific(ta), specific(tb)
    return bool(sa and sb and not (_closure(ta) & _closure(tb)))


# ------------------------------------------------------------------ the topic in an appendix's own text
_NEG_BEFORE = re.compile(r"(?:(?<![א-ת])לא|אין|אינו|אינה|אינם|ללא|למעט|פרט\s+ל|מלבד)\s+(?:\S+\s+){0,2}$")
_EXCL_MARK = re.compile(r"(?:לא\s+(?:יכוסה|יכוסו|תכסה|ישולם|ישולמו|יחול|תשלם|יהיה\s+זכאי)|אינו\s+כולל|אינה\s+כוללת|אינם\s+כוללים|"
                        r"אינה\s+מכסה|אינו\s+מכסה|מוחרג|חריג|החרג|סייג|לא\s+תהיה\s+אחראית|פטורה)")
_CUT = re.compile(r";|(?<!\d)\.(?=\s|$)|\n\s*\d{1,2}(?:\.\d{1,2}){1,4}\s*\.?\s|(?<=\s)\d{1,2}(?:\.\d{1,2}){1,4}\.(?=\s)")


def clause_around(text: str, start: int, end: int, max_len: int = 130) -> str:
    """The sub-clause of `text` holding [start, end): cut at ";", a sentence end or a clause number, at most max_len characters."""
    a = 0
    for m in _CUT.finditer(text, 0, start):
        a = m.end()
    m = _CUT.search(text, end)
    b = m.start() if m else len(text)
    s = re.sub(r"\s+", " ", text[a:b]).strip(" .;:,–-")
    if len(s) > max_len:
        mid = (start - a + end - a) // 2
        lo = max(0, mid - max_len // 2)
        s = ("…" if lo else "") + s[lo:lo + max_len].strip() + ("…" if lo + max_len < len(s) else "")
    return s


_SPANS: dict[str, list] = {}
_FOUND: dict[tuple, tuple[int, str] | None] = {}


def _spans_of(text: str, excl_spans) -> list:
    if text not in _SPANS:  # keyed by the page text itself (str hashes are cached)
        _SPANS[text] = excl_spans(text) if excl_spans else []
    return _SPANS[text]


def find_in_pages(topic: str, pages: list[str], excl_spans, mode: str) -> tuple[int, str] | None:
    key = (topic, mode, hash(tuple(pages)), excl_spans is None)
    if key not in _FOUND:
        _FOUND[key] = _find_in_pages(topic, pages, excl_spans, mode)
    return _FOUND[key]


def _find_in_pages(topic: str, pages: list[str], excl_spans, mode: str) -> tuple[int, str] | None:
    """(page, clause) of the first place the PDF names `topic`: mode "cover" outside exclusion sections with no negation right before
    and no exclusion wording in its own sub-clause; "excl" inside an exclusion section or in a sub-clause that excludes; "any"."""
    rx = next(r for t, _, r in COMPILED if t == topic)
    for n, text in enumerate(pages, 1):
        if not text:
            continue
        spans = None
        for m in rx.finditer(text):
            if spans is None:
                spans = _spans_of(text, excl_spans)
            inside = any(a <= m.start() < b for a, b in spans)
            cl = clause_around(text, m.start(), m.end())
            if mode == "cover":
                if inside or _NEG_BEFORE.search(text[max(0, m.start() - 40):m.start()]) or _EXCL_MARK.search(cl):
                    continue
            elif mode == "excl":
                if not (inside or _EXCL_MARK.search(cl)):
                    continue
            return n, cl
    return None


def find_all_in_pages(need: set[str], pages: list[str], excl_spans, mode: str) -> tuple[int, str] | None:
    """(page, clause) where the PDF names every topic of `need`: one sub-clause holding them all, else each topic somewhere (the
    clause of the first)."""
    found = [find_in_pages(t, pages, excl_spans, mode) for t in sorted(need)]
    if not all(found):
        return None
    rxs = [r for t, _, r in COMPILED if t in need]
    for n, _ in found:
        text = pages[n - 1]
        for m in rxs[0].finditer(text):
            cl = clause_around(text, m.start(), m.end())
            if all(r.search(cl) for r in rxs):
                return n, cl
    return found[0]


_FINAL_START = re.compile(r"(?<![א-ת])[םןץףך][א-ת]")
_COMMON_SHORT = set("ו ה ב ל של את על או עם כל גם אם עד מן לא זה זו כי הם הן בו לו בה לה אך רק יש עת דמי פה".split())
_MIXED = re.compile(r"[א-ת]\d|\d[א-ת]{2}")


# A PDF line read in visual order (client spot check 2026-12-29, d42 "AIDS .ה – ... )כולל(", d32 "הביטוח :חריגים ... סעיפי ם"): a closing
# bracket before any opening one, a space before a stop / comma with the word glued after it, a dot inside a word, a final letter
# standing alone (not the end of an abbreviation such as שב"ן), a list letter after its number ("6-ב"), a space inside brackets, a
# Hebrew word glued to a Latin one ("שלCarcinoma").
_VISUAL = re.compile(r"^[^()]*\)|\S\s[,:;.][א-תA-Za-z\d(]|\s,\s|[א-ת]\.[א-ת]|(?<![א-ת\"'״׳“”])[םןץףך](?![א-ת])|\d-[א-ת](?![א-ת])"
                     r"|\(\s|\s\)|[א-ת]\(|[א-ת][A-Za-z]|[A-Za-z][א-ת]|,\d+[א-ת]|\||(?<=[א-ת]\s)[א-ת](?=[\s,.;]|$)")


def garbled(text: str) -> bool:
    """A PDF snippet that reads backwards or is OCR noise ("למוות האסור בססיף זח ת תא", "טזופ5"): not shown as the clause."""
    he = re.findall(r"[א-ת]+", text or "")
    if len(he) < 3:
        return True
    short = sum(len(w) <= 2 and w not in _COMMON_SHORT for w in he) / len(he)
    return bool(_FINAL_START.search(text) or len(_MIXED.findall(text)) >= 2 or short > 0.2 or _VISUAL.search(text))


def own_point(topic: str, points: list[str]) -> str | None:
    """The appendix's own short point that names `topic` (its profile's wording), if any."""
    rx = next(r for t, _, r in COMPILED if t == topic)
    return next((p for p in points if rx.search(p)), None)


def topics_js() -> list[list[str]]:
    """[[id, kind, pattern], ...] for the page (DATA.topics)."""
    return [[t, k, p] for t, k, p in TOPICS]


# ------------------------------------------------------------------ A1: the topics an appendix must hold before "לא מפורט בנספח"
_NO_FALLBACK = {"network", "companion"}


def line_need(text: str) -> set[str]:
    """The topics a line is about: its specific topics, else its condition / period topics (the network and a companion never alone)."""
    ts = topics(text)
    sp = specific(ts)
    return sp or (ts - _NO_FALLBACK)


NON_ANSWER = re.compile(r"לא\s+מפורט|לא\s+פורט|אינו\s+מפורט|לא\s+נמצא|לא\s+מוזכר|לא\s+צוי[ןנ]|אין\s+(?:פירוט|התייחסות|אזכור|מידע)|"
                        r"כפוף\s+לתנאים\s+(?:ה)?כלליים|לפי\s+(?:ה)?תנאים\s+(?:ה)?כלליים|חסר\s+במסמך")


def usable_own(t: str) -> bool:
    """An own point / sentence that states something (not "לא מפורט בנספח", "כפוף לתנאים הכלליים", "לא נמצא במסמך")."""
    return bool(t) and not NON_ANSWER.search(t)


def own_texts(d: dict) -> tuple[list[str], list[str]]:
    """The appendix's own profile: its short points (every question) and the sentences of its answers - statements only."""
    pts = [p for sh in (d.get("qs") or {}).values() for p in (sh.get("pts") or []) if usable_own(p)]
    sents = [s.strip() for a in (d.get("qa") or {}).values() if a and a[1] and a[0] in ("FOUND", "AMBIGUOUS")
             for s in re.split(r"(?<=[.;])\s+|\n", a[1]) if 6 < len(s.strip()) <= 160 and usable_own(s)]
    return pts, sents


def holder(need: set[str], d: dict, pages: list[str] | None, excl_spans, bad: bool, gt_note: bool = False) -> dict | None:
    """Where the appendix holds every topic of `need`: {"own": its point} or {"page": n, "clause": text}; None when it does not.
    gt_note: the cell says "כפוף לתנאים הכלליים" - only an exclusion the PDF itself prints counts (its own exclusions section)."""
    if not need:
        return None
    pts, sents = own_texts(d)
    if not gt_note:
        for pool in (pts, sents):
            hit = next((p for p in pool if all(own_point(t, [p]) for t in need)), None)
            if hit:
                return {"own": hit}
        # each topic in its own point / sentence (a line that names two topics the appendix holds apart)
        got = [own_point(t, pts) or own_point(t, sents) for t in need]
        if all(got):
            return {"own": "; ".join(dict.fromkeys(got))}
    if not pages:
        return None
    modes = ("excl",) if gt_note else (("excl",) if bad else ("cover", "excl"))
    for mode in modes:
        h = find_all_in_pages(need, pages, excl_spans, mode)
        if h:
            return {"page": h[0], "clause": h[1]}
    return None
