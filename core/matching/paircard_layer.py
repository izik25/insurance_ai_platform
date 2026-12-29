"""Pair-card layer fixes by construction (client, 2026-12-29; gate: scripts/qa_paircards.py A2 / A5 / A6).

Applied by scripts/export_review_data.py `apply_text_guardrails` to every appendix's answers, short forms, both sides of every pair
and every pair summary - the texts the cards are built from:

  A2  first_waiting / fix_first_waiting_*: a figure labeled "אכשרה מקרה ראשון" (or a bare "אכשרה" that is the appendix's second-event
      / recurrence figure) is the appendix's first waiting period from its own "פרטי תקופת האכשרה" (#38 Phoenix 5630 d42: 90 days
      §5.1, the 60 months of §5.2 are the second event's).
  A5  drop_unsupported: a claim the appendix's PDF does not make goes - "המבטח רשאי לשנות תנאים או דמי ביטוח" (#28 Menorah 762 §1.7
      renews every two years under the General Terms, it gives the insurer no right to change), "ללא / בלי / אין חיתום".
  A6  citation_pages: an answer's cited pages hold its clause numbers and its ₪ figures (#28 "תקרות" 10,000 ₪ §2.5.3.1 p.3).
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------- A2
UNIT_DAYS = {"ימים": 1, "יום": 1, "ימי": 1, "שבועות": 7, "שבוע": 7, "חודשים": 30.4, "חודש": 30.4, "שנים": 365, "שנה": 365, "שנות": 365}
SECOND = re.compile(r"שני|שנייה|נוסף|נוספת|חוזר|חוזרת|הישנות|בין\s+מקרים|קודם|לאחר\s+(?:ה)?החלמה|הפרש")
_U = r"(ימים|יום|חודשים|חודש|שנים|שנה)"
FIRST_LABEL = re.compile(r"(אכשרה\s*(?:ל)?(?:מקרה\s+(?:(?:ה)?ביטוח\s+)?)?(?:ה)?ראשו(?:ן|נה)\s*:?\s*(?:של\s+)?)(\d[\d,]*)\s*" + _U +
                         r"|(אכשרה\s+(?:של\s+)?)(\d[\d,]*)\s*" + _U + r"(\s+(?:ל|ב)?(?:מקרה\s+(?:ה)?ביטוח\s+)?(?:ה)?ראשו(?:ן|נה))")
BARE_LABEL = re.compile(r"((?<![א-ת])אכשרה)(\s*:\s*)(\d[\d,]*)\s*" + _U)
_FIRST_CHIP = re.compile(r"ראשו")


def days(v, u) -> int:
    return round(float(str(v).replace(",", "")) * UNIT_DAYS.get(u, 1))


def first_waiting(d: dict) -> tuple[float, str] | None:
    """The appendix's own first-event waiting period (value, unit), from its qualifying / waiting details chips: the one figure
    labeled אכשרה / המתנה that is no second-event / recurrence figure. None when there is none or more than one."""
    out = []
    for q in ("base.qualifying_period_details",):
        for n in ((d.get("qs") or {}).get(q) or {}).get("nums") or []:
            lab = n.get("l") or ""
            if re.search(r"אכשרה|המתנה", lab) and not SECOND.search(lab) and (n.get("u") or "") in UNIT_DAYS \
                    and isinstance(n.get("v"), (int, float)):
                out.append((n["v"], n["u"]))
    ds = {days(v, u) for v, u in out}
    return out[0] if len(ds) == 1 else None


def second_days(d: dict) -> set[int]:
    """Day values of the appendix's second-event / recurrence / survival figures."""
    out = set()
    for q, sh in (d.get("qs") or {}).items():
        for n in sh.get("nums") or []:
            lab = n.get("l") or ""
            if (n.get("u") or "") in UNIT_DAYS and isinstance(n.get("v"), (int, float)) and (SECOND.search(lab) or "הישרד" in lab):
                out.add(days(n["v"], n["u"]))
    return out


def _fmt(v) -> str:
    return f"{v:,.0f}" if float(v).is_integer() else str(v)


def fix_first_waiting_text(t: str | None, first, second: set[int]) -> str | None:
    if not t or not first:
        return t
    fv, fu = first

    def one(m: re.Match) -> str:
        if m.group(2):
            return m.group(0) if days(m.group(2), m.group(3)) == days(fv, fu) else f"{m.group(1)}{_fmt(fv)} {fu}"
        return m.group(0) if days(m.group(5), m.group(6)) == days(fv, fu) else f"{m.group(4)}{_fmt(fv)} {fu}{m.group(7)}"
    t = FIRST_LABEL.sub(one, t)

    def bare(m: re.Match) -> str:
        x = days(m.group(3), m.group(4))
        return f"{m.group(1)} מקרה שני{m.group(2)}{m.group(3)} {m.group(4)}" if x in second and x != days(fv, fu) else m.group(0)
    return BARE_LABEL.sub(bare, t)


def fix_first_waiting_nums(nums: list[dict] | None, first, second: set[int]) -> list[dict] | None:
    if not nums or not first:
        return nums
    fv, fu = first
    out = []
    for n in nums:
        lab = n.get("l") or ""
        if "אכשרה" in lab and not SECOND.search(lab) and (n.get("u") or "") in UNIT_DAYS and isinstance(n.get("v"), (int, float)):
            x = days(n["v"], n["u"])
            if x != days(fv, fu):
                if _FIRST_CHIP.search(lab):
                    n = {**n, "v": fv, "u": fu}
                elif x in second:
                    n = {**n, "l": f"{lab} מקרה שני"}
        out.append(n)
    # the corrected chip may now repeat another one
    seen, uniq = set(), []
    for n in out:
        k = (n.get("l"), n.get("v"), n.get("u"))
        if k not in seen:
            seen.add(k)
            uniq.append(n)
    return uniq


# ---------------------------------------------------------------- A5
CLAIMS = [
    ("may_change",
     re.compile(r"(?:(?<![א-ת])ו?)?(?:המבטח|המבטחת|החברה|חברת הביטוח)\s+(?:\S+\s+){0,1}(?:רשאי|רשאית|זכאי|זכאית)\s+(?:\S+\s+){0,2}(?:לשנות|לעדכן)"),
     re.compile(r"(?:המבטח|המבטחת|החברה|המבטחים)\S*\s+(?:\S+\s+){0,3}(?:רשאי|רשאית|זכאי|זכאית|תהיה\s+רשאית)\s+(?:\S+\s+){0,5}(?:לשנות|לעדכן)"
                r"|(?:רשאי|רשאית)\s+(?:\S+\s+){0,5}(?:לשנות|לעדכן)|בתנאים\s+(?:שונים|אחרים)|(?:לשנות|לעדכן|שינוי|עדכון)\s+(?:\S+\s+){0,2}(?:את\s+)?(?:ה)?(?:תנאי|דמי|פרמי)"
                r"|(?:תנאי|דמי|פרמי)\S*\s+(?:\S+\s+){0,3}(?:ישתנו|יעודכנו|ישונו)")),
    ("no_underwriting", re.compile(r"(?:ללא|בלי|אין)\s+(?:צורך\s+ב)?חיתום(?:\s+(?:מיוחד|רפואי|נוסף))?"), re.compile(r"חיתום")),
]
_CUT = re.compile(r"(?<=[.;])\s+|\n")


def supported(name: str, doc_text: str) -> bool:
    rx = next(s for n, _, s in CLAIMS if n == name)
    return bool(rx.search(doc_text) or rx.search(doc_text[::-1]))


def unsupported(doc_text: str) -> list[tuple[str, re.Pattern]]:
    return [(n, c) for n, c, _ in CLAIMS if not supported(n, doc_text)]


def drop_unsupported(t: str | None, bad: list[tuple[str, re.Pattern]], point: bool = False) -> str | None:
    """The text without the claims in `bad`: a "may change" sentence / sub-clause goes whole; "ללא חיתום" goes as a phrase.
    point: a short point; None when nothing is left of it."""
    if not t or not bad:
        return t
    if not any(rx.search(t) for _, rx in bad):
        return t  # nothing to drop: a one-word point ("התאבדות") or a "—" stays as it is
    out = t
    for name, rx in bad:
        if not rx.search(out):
            continue
        if name == "may_change":
            if point:
                m = rx.search(out)
                head = re.split(r"\s*[,;]\s*|\s+ו(?=(?:המבטח|החברה))", out[:m.start()])[0].strip(" ,;")
                return head if len(head.split()) >= 2 else None
            parts = re.split(r"(?<=[.;])", out)
            keep = []
            for p in parts:
                if rx.search(p):
                    # only the clause that says it: "..., והמבטח רשאי לשנות ..." keeps what comes before
                    m = rx.search(p)
                    head = re.split(r"[,;]\s*(?=[^,;]*$)", p[:m.start()])[0] if "," in p[:m.start()] else ""
                    head = head.strip(" ,;")
                    if len(head.split()) >= 3:
                        keep.append(" " + head + ".")
                    continue
                keep.append(p)
            out = "".join(keep).strip()
        else:
            out = re.sub(r"\s*[,;]?\s*" + rx.pattern, "", out).strip(" ,;")
    out = re.sub(r"\s{2,}", " ", out).strip()
    if point and len(out.split()) < 2:
        return None
    return out or None


# ---------------------------------------------------------------- A6
CLAUSE_NO = re.compile(r"(?:סעיף|סעיפים|§)\s*(\d{1,2}(?:\.\d{1,2}){1,4})")
MONEY = re.compile(r"(\d{1,3}(?:,\d{3})+|\d{4,})\s*₪")


def num_on(page_text: str, n: str) -> bool:
    """The PDF page prints this ₪ amount: the digits (any thousands separators) next to ₪ / ש"ח, either side (visual order) -
    "ul/10,000" of a lymphocyte count is no 10,000 ₪ (Menorah 762 p.1)."""
    d = n.replace(",", "")
    groups = []
    while d:
        groups.insert(0, d[-3:])
        d = d[:-3]
    num = r"(?<![\d,.])" + r",?\s?".join(groups) + r"(?![\d,]\d)"
    cur = r"(?:₪|ש[\"״”]ח|שקל|שח)"
    return bool(re.search(num + r"\s*" + cur, page_text) or re.search(cur + r"\s*" + num, page_text))


def clause_on(page_text: str, no: str) -> bool:
    parts = no.split(".")
    fwd, rev = r"\s*\.\s*".join(parts), r"\s*\.\s*".join(reversed(parts))
    return bool(re.search(r"(?<![\d.])" + fwd + r"(?![\d])", page_text) or re.search(r"(?<![\d.])" + rev + r"(?![\d])", page_text))


def citation_pages(text: str, cited: list[int], pages: list[str], skip: set[int]) -> list[int]:
    """Pages to add to `cited` so that every clause number and ₪ figure of `text` the PDF prints is on a cited page (the first
    page outside `skip` - TOC / disclosure summary - that holds it, else the first that does)."""
    add = []
    have = set(cited)
    for kind, rx in (("clause", CLAUSE_NO), ("money", MONEY)):
        for x in rx.findall(text or ""):
            test = clause_on if kind == "clause" else num_on
            on = [n for n, t in enumerate(pages, 1) if t and test(t, x)]
            if not on or have & set(on):
                continue
            pick = next((n for n in on if n not in skip), on[0])
            add.append(pick)
            have.add(pick)
    return add


def piece_pages(pieces: list[str], cited: list[int], idx, n_pages: int, skip: set[int]) -> list[int]:
    """When no cited page holds any piece of the answer (its short points, its sentences) that the PDF holds somewhere, the page
    that holds the most pieces (outside `skip` when it can). idx: core.matching.strict_words.WordIndex of the PDF."""
    from core.matching.strict_words import distinctive  # noqa: PLC0415
    where = []
    for seg in pieces:
        dw = distinctive(re.sub(r"[:\d,%₪]+", " ", seg))
        if len(dw) < 2:
            continue
        on = {n for n in range(1, n_pages + 1) if idx.find(dw[:4], page=n, win=30) is not None}
        if on:
            where.append(on)
    if not where or any(on & set(cited) for on in where):
        return []
    score = {}
    for on in where:
        for n in on:
            score[n] = score.get(n, 0) + 1
    best = sorted(score, key=lambda n: (n in skip, -score[n], n))
    return best[:1]
