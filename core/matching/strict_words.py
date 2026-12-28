"""Whole-word matching of a list line against an appendix's wording (client, 2026-12-27: "tighten 'נזכר בנוסח המלא'").

A line of the comparison ("טיפולים פסיכולוגיים", "חוות דעת פתולוגית שנייה") is named by an appendix only where its distinctive
words stand together as whole words:
  - whole words: a word with one Hebrew prefix (ו / ה / ב / ל / מ / ש / כ, or two of them) and one inflection suffix, never a word
    inside another - "פסיכולוגיים" is not in "נוירופסיכולוגיות" (the old 4-letter prefix stems "פסיכ" matched it, and "פסיכיאטרי");
  - together: every distinctive word inside one window of the PDF, or inside one sentence / point of the appendix's own answers -
    "טיפולים פסיכולוגיים" is not held by "פגיעה פסיכולוגית" plus a "טיפול" somewhere else; "חוות דעת פתולוגית שנייה" is not held by
    "חוות דעת רפואית שנייה" (the pathology word is missing);
  - distinctive: the line's content words without the benefit words every cover has (כיסוי, החזר, פיצוי, הוצאות, רפואי ...).
Used by scripts/export_review_data.py (d.ft / d.fm / d.fp / d.fo) and checked independently by scripts/qa_all_48.py (check 3).
"""

from __future__ import annotations

import re
from collections import defaultdict

_FINAL = str.maketrans("םןץףך", "מנצפכ")
TOKEN = re.compile(r"[\u05D0-\u05EA]+|[a-zA-Z]+|\d+")
_PREFIX = re.compile(r"^(?:ו|ה|ב|ל|מ|ש|כ|וה|וב|ול|ומ|וש|שה|שב|של|מה|לה|בה|כש|כה|וכ|ומה|ושה|שבה|שמה)")
_SUFFIX = ("יימ", "יות", "ימ", "ות", "ית", "יה", "י", "ה", "ת")  # final letters normalized first (ם -> מ)
STOP = set(
    "של את על או עם לא אין כל גם רק אם עד מן בין לפי כמו אשר למעט כולל ללא הוא היא זה זו יש קיים קיימת מקרה מקרי "
    "ביטוח הביטוח מבוטח המבוטח פוליסה הפוליסה נספח הנספח סעיף מכוסה מכוסים פיצוי תגמול סכום בגין "
    "עקב בשל לאחר אחרי לפני תוך מתוך יותר פחות שנה שנים חודש חודשים ימים יום גיל בסך the of and in or to for with by".split())
LABEL_WORDS = set("חריג חריגים החריג החריגים מוחרג מוחרגת מוחרגים מוחרגות סייג סייגים הסייג כיסוי כיסויים הכיסוי החרגה חריגי".split())
# Words every cover / exclusion line has: they never decide which line it is.
GENERIC = set(
    "כיסוי כיסויים החזר החזרים פיצוי פיצויים תשלום תשלומים הוצאות הוצאה שיפוי תגמול תגמולי תגמולים ביטוח מקרה מקרים רפואי "
    "רפואית רפואיים רפואיות שירות שירותי שירותים בישראל בארץ נוסף נוספת נוספים נוספות מלא מלאה חד פעמי פעמית תקרה מוחרג "
    "מוחרגת מוחרגים מכוסה מכוסים מכוסות במסגרת בהתאם לתנאים תנאי תנאים הפוליסה "
    # "גילוי Carcinoma in Situ בשד" is the CIS item, whatever verb the PDF uses (client, 2026-12-28, #33 Migdal 2150 vs Menorah 762)
    "גילוי אבחון אבחנה אבחנת "
    "".split())
# Qualifiers and status words do not decide the item while two other words do (client, 2026-12-28 round 2: "שכר מנתח בהסדר" is d35
# §3.1.2 "שכר מנתח", "שיקום שד לאחר כריתה כלול" is §5.3.1, "אירוע בתקופת אכשרה" is d20 §7.1 "מקרה הביטוח שאירע ... במהלך תקופת
# האכשרה"); "אירוע רפואי חמור" keeps "אירוע" (Phoenix 1541: "חמור" alone is no line).
SOFT = set("בהסדר שבהסדר בהסכם שבהסכם כלול כלולה כלולים כלולות אירוע אירועים".split())
NEG = {"לא", "אין", "אינו", "אינה", "אינם", "אינן", "למעט", "ללא", "פרט", "חריג", "חריגים", "מוחרג", "מוחרגים"}
# Words are compared after norm() (final letters as their plain forms): "בגין" is "בגינ" - spelled raw, the sets missed every word
# that ends in a final letter (QA 2026-12-27: "בגין" was a distinctive word of "פיצוי בגין מחלות קשות").
STOP, LABEL_WORDS, GENERIC, NEG = ({w.lower().translate(_FINAL) for w in x} for x in (STOP, LABEL_WORDS, GENERIC, NEG))


# Two-letter body words after a prefix: "בשד" is "שד", "הלב" is "לב" (#33: Menorah's "Carcinoma in Situ בשד" against Migdal 2150's "סרטן
# שד" p.1). Only these: any two-letter remainder would make "בית" a "ית".
_SHORT_BODY = {"שד", "לב", "יד", "גב", "פה", "אף", "כף"}


def norm(w: str) -> str:
    return w.lower().translate(_FINAL)


def stem(w: str) -> str:
    """The word without one inflection suffix, only when four letters or more are left ("שכרות" stays: it is not "שכר")."""
    w = norm(w)
    for suf in _SUFFIX:
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            return w[: -len(suf)]
    return w


def word_stems(tok: str) -> set[str]:
    t = norm(tok)
    out = {stem(t)}
    m = _PREFIX.match(t)
    if m and len(t) - m.end() >= 3:
        out.add(stem(t[m.end():]))
        if len(m.group(0)) > 1:
            out.add(stem(t[1:]))
    elif m and t[m.end():] in _SHORT_BODY:
        out.add(t[m.end():])
    return out


def compat(a: str, b: str) -> bool:
    """One word: equal stems, or (four letters or more) one starts the other and they differ by two letters at most."""
    if a == b:
        return True
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    return len(short) >= 4 and long_.startswith(short) and len(long_) - len(short) <= 2


def same_word(a: str, b: str) -> bool:
    return any(compat(x, y) for x in word_stems(a) for y in word_stems(b))


def content_words(text: str) -> list[str]:
    out = []
    for w in TOKEN.findall(text or ""):
        n = norm(w)
        if n in STOP or n in LABEL_WORDS or len(n) < 3 or n.isdigit():
            continue
        m = _PREFIX.match(n)
        if m and (n[m.end():] in STOP or n[m.end():] in LABEL_WORDS):
            continue
        out.append(n)
    return list(dict.fromkeys(out))


def _generic(w: str) -> bool:
    if w in {norm(g) for g in GENERIC}:
        return True
    m = _PREFIX.match(w)
    return bool(m) and w[m.end():] in {norm(g) for g in GENERIC}


def _soft(w: str) -> bool:
    soft = {norm(g) for g in SOFT}
    m = _PREFIX.match(w)
    return w in soft or bool(m) and w[m.end():] in soft


def distinctive(text: str) -> list[str]:
    """The words that say which line it is; all content words when every one is generic."""
    ws = content_words(text)
    d = [w for w in ws if not _generic(w)]
    if not d:
        return ws
    hard = [w for w in d if not _soft(w)]
    return hard if len(hard) >= 2 else d


class WordIndex:
    """Positions of every word stem of a text in reading order, with its page and whether it sits in an exclusion section."""

    def __init__(self, pages: list[str], excl_spans=None, skip_pages: set[int] | None = None):
        self.toks: list[str] = []
        self.page: list[int] = []
        self.excl: list[bool] = []
        common = {"של", "את", "על", "או", "לא", "כל", "עם", "הביטוח", "המבוטח"}
        for n, text in enumerate(pages, 1):
            ms = list(TOKEN.finditer(text))
            toks = [m.group(0) for m in ms]
            spans = excl_spans(text) if excl_spans else []
            rev = sum(t[::-1] in common for t in toks) > sum(t in common for t in toks)
            flags = [any(a <= m.start() < b for a, b in spans) for m in ms]
            if rev:  # a page still spelled backwards: read it forwards, exclusion sections unknown there
                toks, flags = [t[::-1] for t in reversed(toks)], [False] * len(toks)
            if skip_pages and n in skip_pages:
                continue
            self.toks += toks
            self.page += [n] * len(toks)
            self.excl += flags
        self.at: dict[str, list[int]] = defaultdict(list)
        self.by3: dict[str, set[str]] = defaultdict(set)
        for i, t in enumerate(self.toks):
            for s in word_stems(t):
                self.at[s].append(i)
                self.by3[s[:3]].add(s)

    def positions(self, word: str) -> list[int]:
        out: set[int] = set()
        for q in word_stems(word):
            for s in self.by3.get(q[:3], ()):
                if compat(q, s):
                    out.update(self.at[s])
        return sorted(out)

    def find(self, words: list[str], page: int | None = None, cover: bool = False, win: int = 14,
             no_neg: bool = False) -> int | None:
        """The page of the first window of `win` words (at least three per word: a six-word line in an OCR text with split words,
        Ayalon 1346 p.4 "ניתוח ... בגידול ממאיר בערמונית ... GLEASON SCORE", spans 16) that holds every one of `words` (cover: none
        of them inside an exclusion section; no_neg: no negation word among them or just before them - never one after the last
        word, Migdal 2150 p.2 "לויקמיה, לימפומה ומחלת הודג'קין. מקרה הביטוח ... אינו כולל", and never one before a list number,
        Ayalon's "CIN2 מוחרגים 5.3.3.1.3 ביצוע ניתוח")."""
        if not words:
            return None
        win = max(win, 3 * len(words))
        hits = sorted({(i, k) for k, w in enumerate(words) for i in self.positions(w)
                       if (page is None or self.page[i] == page) and not (cover and self.excl[i])})
        for a, (i0, _) in enumerate(hits):
            first: dict[int, int] = {}
            for i, k in hits[a:]:
                if i >= i0 + win:
                    break
                first.setdefault(k, i)
            if len(first) == len(words):
                if no_neg:
                    before = []
                    for t in reversed(self.toks[max(0, i0 - 3):i0]):
                        if t.isdigit():
                            break
                        before.append(t)
                    if any(norm(t) in NEG for t in [*before, *self.toks[i0:max(first.values()) + 1]]):
                        continue
                return self.page[i0]
        return None

    def share(self, words: list[str], cover: bool = False) -> float:
        """The share of `words` the text has anywhere (cover: outside the exclusion sections), as whole words."""
        if not words:
            return 0.0
        return sum(any(not (cover and self.excl[i]) for i in self.positions(w)) for w in words) / len(words)


_SEG = re.compile(r"[.;\n⁞]|(?<!\d),(?!\d)|\s+[-–]\s+")


def segments_hold(segments: list[str], words: list[str]) -> bool:
    """One sentence / clause / point of `segments` holds every one of `words` as whole words."""
    if not words:
        return False
    for seg in segments:
        for part in _SEG.split(seg or ""):
            toks = TOKEN.findall(part)
            if len(toks) < len(words):
                continue
            stems = set().union(*(word_stems(t) for t in toks)) if toks else set()
            if all(any(compat(a, b) for a in word_stems(w) for b in stems) for w in words):
                return True
    return False


# ---------- medical subjects (client, 2026-12-28, #33 Migdal 2150 / #3 Ayalon 1346) ----------
# A line names a disease / early-cancer item an appendix prints in another spelling or wording: "לויקמיה" / "לוקמיה" / "לאוקמיה",
# "CLL" / "C.L.L" / "לוקמיה לימפוציטית כרונית", "סרטן שד מקומי" / "CARCINOMA IN SITU של סרטן שד", CIN3 / "דיספלזיה קשה של צוואר הרחם".
# The appendix names the line's subject when its PDF prints it (a cover line: outside an exclusion section, no negation right before;
# an exclusion line: inside one) or one sentence of its own answers does. Never "לא מפורט בנספח" then (QA check 15).
_CIS = r"(?:carcinoma\s*in\s*situ|in\s*situ|(?<![a-z])cis(?![a-z])|מקומי\S*|טרום[\s-]*ממאיר\S*)"
SUBJECTS = {k: re.compile(v, re.I) for k, v in {
    "cll": r"(?<![a-z])c\.?\s?l\.?\s?l(?![a-z])|ל(?:ו|וי|יי|או|אוו|י)?קמי\S*\s+לימפוציטית\s+כרונית",
    "leukemia": r"(?<![\u05D0-\u05EA])[והבל]?ל(?:ו|וי|יי|או|אוו|י)קמי(?:ה|ות)(?!\s+לימפוציטית)|leuk(?:a)?emia",
    "lymphoma": r"(?<![\u05D0-\u05EA])[והבל]?לימפומ(?:ה|ות)|(?<![a-z-])(?<!cell )lymphoma",
    "tcell_skin": r"t[\s-]?cell\s+lymphoma",
    "hodgkin": r"הודג.?קין|hodgkin",
    "thyroid": r"תירואיד\S*|בלוטת\s+(?:ה)?תריס|thyroid",
    "mgus": r"(?<![a-z])mgus(?![a-z])|גמופתי\S*",
    "kaposi": r"קפושי|kaposi",
    "breast_cis": _CIS + r"[^.;:\n]{0,25}(?:סרטן\s+)?(?:ה|ב|של\s+)?שד(?![\u05D0-\u05EA])|(?<![\u05D0-\u05EA])(?:ה|ב)?שד[^.;:\n]{0,12}" + _CIS
                  + r"|סרטן\s+(?:ה)?שד\s*" + _CIS,
    "cervix_cis": r"(?:" + _CIS + r"|cin\s*-?\s*3|דיספלזיה\s+קשה)[^.;:\n]{0,40}צו(?:ו)?אר\s+(?:ה)?רחם|צו(?:ו)?אר\s+(?:ה)?רחם[^.;:\n]{0,40}(?:"
                  + _CIS + r"|cin\s*-?\s*3|דיספלזיה\s+קשה)",
    "early_cancer": r"סרטן\s+(?:ה)?מוקדם|early\s+cancer",
    "prostate_gleason": r"ערמונית[^.;\n]{0,90}gleason|gleason[^.;\n]{0,60}ערמונית",
}.items()}
_NEG_BEFORE = re.compile(r"(?:לא|אין|אינו|אינה|ללא|למעט|פרט\s+ל)\s+(?:\S+\s+){0,2}$")


def subject_keys(text: str) -> set[str]:
    """The medical subjects a line names (breast / cervix CIS only when it names them, never a bare "סרטן")."""
    t = re.sub(r"\s+", " ", text or "")
    return {k for k, rx in SUBJECTS.items() if rx.search(t)}


def subject_page(key: str, pages: list[str], excl_spans=None, cover: bool = False, excl: bool = False) -> int | None:
    """The first page whose text names the subject (cover: outside an exclusion section, no negation right before; excl: inside
    one). A page whose Hebrew comes out reversed is read forwards."""
    rx = SUBJECTS[key]
    common = {"של", "את", "על", "או", "לא", "כל", "עם", "הביטוח", "המבוטח"}
    for n, text in enumerate(pages, 1):
        toks = TOKEN.findall(text or "")
        rev = sum(t[::-1] in common for t in toks) > sum(t in common for t in toks)
        t = " ".join(w[::-1] for w in reversed((text or "").split())) if rev else (text or "")
        spans = excl_spans(t) if excl_spans and not rev else []
        # line breaks inside a phrase ("סרטן \n שדCARCINOMA IN SITU", Ayalon 529 p.4) - same length, so the spans still line up
        t = re.sub(r"[\r\n\t\f]", " ", t)
        for m in rx.finditer(t):
            inside = any(a <= m.start() < b for a, b in spans)
            if cover and (inside or _NEG_BEFORE.search(t[max(0, m.start() - 30):m.start()])):
                continue
            if excl and not inside:
                continue
            return n
    return None


def subject_held(key: str, segments: list[str]) -> bool:
    """One sentence / point of the appendix's own answers names the subject."""
    rx = SUBJECTS[key]
    return any(rx.search(re.sub(r"\s+", " ", part)) for seg in segments for part in _SEG.split(seg or "") if part.strip())


# Subjects an appendix only ever excludes: an exclusion line naming one is held by the PDF naming it anywhere (as the exclusion causes of
# scripts/export_review_data.py _BAD_CAUSES) - Migdal 2150 p.2 lists them under "מקרה הביטוח ... אינו כולל", which no heading marks.
SUBJECT_EXCL_ONLY = {"cll", "thyroid", "mgus", "kaposi", "tcell_skin"}


def line_subjects(text: str) -> set[str]:
    """The subjects a line must be held by: "סרטן מוקדם" is only the heading when the line names its items."""
    keys = subject_keys(text)
    return keys - {"early_cancer"} if len(keys) > 1 else keys


def subjects_page(text: str, pages: list[str], excl_spans, mode: str) -> int | None:
    """The page of the line's subjects when the PDF names every one of them (see subject_page), else None. mode: "cover" (a cover
    line), "excl" (an exclusion line) or "any" (a carve-out from an exclusion, "מקרים שבהם חריג לא חל")."""
    keys = line_subjects(text)
    if not keys:
        return None
    pgs = [subject_page(k, pages, excl_spans, cover=mode == "cover", excl=mode == "excl" and k not in SUBJECT_EXCL_ONLY) for k in sorted(keys)]
    if not all(pgs):
        return None
    return min(pgs, key=lambda n: (-pgs.count(n), n))  # the page that holds most of them (Ayalon 529: CIS / CIN3 p.4, not p.3)


# ---------- one sub-clause of the PDF (client, 2026-12-28 round 2) ----------
# A line is named when one numbered sub-clause / sentence of the PDF holds all its words, however far apart (Harel 512 §4.2.2: "הערכה
# רפואית או תפקודית לפני ביצוע השתלה או טיפול מיוחד מחוץ לישראל לרבות טיסות הלוך ושוב" - 16 words, past the 14-word window).
_ABROAD = re.compile(r'(?<![\u05D0-\u05EA])[ובלמ]?חו["״\']?\s?ל(?![\u05D0-\u05EA])|מחוץ\s+ל(?:ה)?(?:ישראל|ארץ|גבולות\s+(?:מדינת\s+)?ישראל)'
                    r'|בחוץ\s+לארץ|(?<![\u05D0-\u05EA])[ובל]?חוץ\s+לארץ')
_CLAUSE_CUT = re.compile(r";|(?<!\d)\.(?=\s|$)|\s\.?\d{1,2}(?:\.\d{1,2}){1,3}\.?(?=\s?[\u05D0-\u05EA])")


def abroad(text: str) -> str:
    """"בחו"ל" / "לחו"ל" / "מחוץ לישראל" as one word, "abroad"."""
    return _ABROAD.sub(" abroad ", text or "")


def clause_page(pages: list[str], words: list[str], excl_spans=None, mode: str = "cover", max_len: int = 70,
                min_words: int = 2) -> int | None:
    """The page of the first sub-clause (cut at ";", a sentence end or a clause number; at most max_len words) that holds every one of
    `words` as whole words - mode "cover": outside the exclusion sections and with no negation word in it; "excl": inside one; "any":
    anywhere (a carve-out sits in the exclusions chapter)."""
    if len(words) < min_words or not words:
        return None
    for n, text in enumerate(pages, 1):
        if not text:
            continue
        spans = excl_spans(text) if excl_spans else []
        parts = []
        if mode == "excl":
            parts = [text[a:b] for a, b in spans]
        elif mode == "any":
            parts = [text]
        else:
            last = 0
            for a, b in spans:
                parts.append(text[last:a])
                last = b
            parts.append(text[last:])
        for part in parts:
            for cl in _CLAUSE_CUT.split(abroad(re.sub(r"\s+", " ", part))):
                toks = TOKEN.findall(cl)
                if len(toks) < len(words) or len(toks) > max_len:
                    continue
                if mode == "cover" and any(norm(t) in NEG for t in toks):
                    continue
                stems = set().union(*(word_stems(t) for t in toks))
                if all(any(compat(a, b) for a in word_stems(w) for b in stems) for w in words):
                    return n
    return None
