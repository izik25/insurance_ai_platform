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
    "מוחרגת מוחרגים מכוסה מכוסים מכוסות במסגרת בהתאם לתנאים תנאי תנאים הפוליסה".split())
NEG = {"לא", "אין", "אינו", "אינה", "אינם", "אינן", "למעט", "ללא", "פרט", "חריג", "חריגים", "מוחרג", "מוחרגים"}
# Words are compared after norm() (final letters as their plain forms): "בגין" is "בגינ" - spelled raw, the sets missed every word
# that ends in a final letter (QA 2026-12-27: "בגין" was a distinctive word of "פיצוי בגין מחלות קשות").
STOP, LABEL_WORDS, GENERIC, NEG = ({w.lower().translate(_FINAL) for w in x} for x in (STOP, LABEL_WORDS, GENERIC, NEG))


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


def distinctive(text: str) -> list[str]:
    """The words that say which line it is; all content words when every one is generic."""
    ws = content_words(text)
    d = [w for w in ws if not _generic(w)]
    return d or ws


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
        """The page of the first window of `win` words that holds every one of `words` (cover: none of them inside an
        exclusion section; no_neg: no negation word in the window or just before it)."""
        if not words:
            return None
        hits = sorted({(i, k) for k, w in enumerate(words) for i in self.positions(w)
                       if (page is None or self.page[i] == page) and not (cover and self.excl[i])})
        for a, (i0, _) in enumerate(hits):
            got = {k for i, k in hits[a:] if i < i0 + win}
            if len(got) == len(words):
                if no_neg and any(norm(t) in NEG for t in self.toks[max(0, i0 - 3):i0 + win]):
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
