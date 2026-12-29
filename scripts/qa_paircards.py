"""Pair-card consistency gate (client, 2026-12-29): the alignment / row-generation layer of every rendered card.

Extraction and profiles hold against the PDFs; the remaining errors come from how two appendices are lined up. This script renders
every listed appendix against all its companies (48 overviews) and against each company alone (363 pair cards) - the views
scripts/qa_all_48.py renders - and checks every cell:

  A1  "לא מפורט בנספח" / "חסר במסמך" / "כפוף לתנאים הכלליים" only when the column's appendix holds none of the line's topics
      (core/matching/topics.py) - not in its own profile (short points, answers), not in its PDF. A GT note fails only on an
      exclusion the PDF itself prints.
  A2  a figure labeled "אכשרה מקרה ראשון" / "אכשרה" is the appendix's FIRST waiting period, never its second-event / recurrence /
      survival period (#38 Phoenix 5630 d42: 90 days §5.1; 60 months is §5.2 for a second event).
  A3  no green on a reduction / limitation ("מגיל 70 מסכום הביטוח המופחת", d42 §4.1.2).
  A4  the items on one line are about the same topic (no prostate-surgery benefit opposite "מקרה ביטוח ראשון סרטן").
  A5  no claim in a card, a summary ("הסיכום המלא") or a cell that the column's PDF does not support (a renewal "המבטח רשאי לשנות
      תנאים או דמי ביטוח", "ללא חיתום", a deduction the PDF never states).
  A6  a cited page holds the cell's clause: its clause numbers, its ₪ / % figures and its wording, when the PDF prints them.
  K   the client's named cases (each must hold, listed apart so a regression shows by name).

Usage: python scripts/qa_paircards.py [page.html] [--pdf-dir DIR] [--from-dump FILE] [--dump FILE] [--json FILE] [--all] [--only A1,A4]
Prints cells checked, failures per check and the appendices touched. Exit 1 on any failure.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import qa_all_48 as Q  # noqa: E402
from core.matching import topics as T  # noqa: E402

NOT_DET = re.compile(r"^\??\s*(?:לא מפורט בנספח|לא ניתן להשוות\s*[–-]\s*חסר במסמך|חסר במסמך)")
GT_ONLY = re.compile(r"^\??\s*כפוף לתנאים הכלליים \(לא מפורט בנספח\)\s*$")
STATUS = re.compile(r"^(?:✓|✗|נזכר|כלול|—|לא מפורט|לפי התנאים|כפוף|חסר במסמך|לא ניתן|זהה|\? לא ידוע|לא נמצא|לא הושווה|בנספח|$)")
LIST_ROW = re.compile(r"מה מכוסה|אירועים|הרחב|סרטן מוקדם|מקרים שבהם|חריג|סייג")
BAD_ROW = re.compile(r"חריג|סייג")
SURV_ROW = re.compile(r"הישרד")


def _pages(docs, i, pdf_dir):
    pdf = Q.pdf_of(docs, i, pdf_dir)
    return (pdf.body if pdf else None), pdf


def _spans():
    from export_review_data import exclusion_spans  # noqa: PLC0415
    return exclusion_spans


def _no(v):
    return v["no"]


def _cells(v):
    for row in v["rows"]:
        if "g" in row:
            continue
        for k, c in row["cells"].items():
            if k == "span":
                continue
            yield row, k, c


# ---------------------------------------------------------------- A1
def checkA1(r, docs, pdf_dir, stats):
    spans = _spans()
    out, seen = [], {}
    for v in r["views"]:
        for row, k, c in _cells(v):
            if row["kind"] == "tail":
                continue
            t = c["t"]
            gt = bool(GT_ONLY.match(t))
            if not (NOT_DET.match(t) or gt):
                continue
            i = v["colDoc"].get(k)
            if i is None:
                continue
            bad = bool(BAD_ROW.search(row["label"])) and "מקרים שבהם" not in row["label"]
            if row["kind"] == "sub" and LIST_ROW.search(row["label"]):
                line = " ; ".join(x["t"] for kk, x in row["cells"].items() if kk not in ("span", k) and not STATUS.match(x["t"]))
            else:
                line = row["label"]
            need = T.line_need(line)
            stats["A1"] += 1
            if not need:
                continue
            key = (i, frozenset(need), gt, bad)
            if key not in seen:
                pages, _ = _pages(docs, i, pdf_dir)
                seen[key] = T.holder(need, docs[i], pages, spans, bad, gt_note=gt)
            h = seen[key]
            if h:
                where = f"own profile: \"{h['own'][:60]}\"" if "own" in h else f"PDF p.{h['page']}: \"{h['clause'][:60]}\""
                out.append((_no(v), f"{Q.view_name(v, docs)} \"{row['label']}\" {Q.colname(v, k, docs)}: \"{t[:30]}\" for \"{line[:60]}\" "
                                    f"[{','.join(sorted(need))}] - {where}"))
    return out


# ---------------------------------------------------------------- A2
_UNIT = {"ימים": 1, "יום": 1, "ימי": 1, "שבועות": 7, "חודשים": 30.4, "חודש": 30.4, "שנים": 365, "שנה": 365, "שנות": 365}
_SECOND = re.compile(r"שני|שנייה|נוסף|נוספת|חוזר|חוזרת|הישנות|בין\s+מקרים|מקרה\s+קודם|קודם|לאחר\s+(?:ה)?החלמה|הפרש")
FIRST_LABEL = re.compile(r"אכשרה\s*(?:ל)?(?:מקרה\s+(?:(?:ה)?ביטוח\s+)?)?(?:ה)?ראשו(?:ן|נה)\s*:?\s*(?:של\s+)?(\d[\d,]*)\s*(ימים|יום|חודשים|חודש|שנים|שנה)"
                         r"|אכשרה\s+(?:של\s+)?(\d[\d,]*)\s*(ימים|יום|חודשים|חודש|שנים|שנה)\s+(?:ל|ב)?(?:מקרה\s+(?:ה)?ביטוח\s+)?(?:ה)?ראשו(?:ן|נה)")
BARE_LABEL = re.compile(r"(?<![א-ת])אכשרה\s*:\s*(\d[\d,]*)\s*(ימים|יום|חודשים|חודש|שנים|שנה)")
PDF_QUAL = re.compile(r"(?:תקופת\s+(?:ה)?אכשרה|אכשרה)[^.;]{0,70}?(\d[\d,]*)\s*(?:-\s*)?(ימים|יום|חודשים|חודש|שנים|שנה)")


def _days(n, u):
    return round(float(str(n).replace(",", "")) * _UNIT.get(u, 1))


def first_periods(d, pdf) -> tuple[set[int], set[int]]:
    """(first-event waiting figures, second-event / recurrence / survival figures) of one appendix, in days."""
    first, second = set(), set()
    for q in ("base.qualifying_period_details", "base.waiting_period_details"):
        for n in ((d.get("qs") or {}).get(q) or {}).get("nums") or []:
            if not isinstance(n.get("v"), (int, float)) or (n.get("u") or "") not in _UNIT:
                continue
            (second if _SECOND.search(n.get("l") or "") else first).add(_days(n["v"], n["u"]))
    for q in ("critical_illness.repeat_compensation", "critical_illness.second_event_conditions", "base.events_limit",
              "base.survival_period_details", "base.survival_period_exists"):
        for n in ((d.get("qs") or {}).get(q) or {}).get("nums") or []:
            if isinstance(n.get("v"), (int, float)) and (n.get("u") or "") in _UNIT:
                second.add(_days(n["v"], n["u"]))
    if pdf is not None:
        for m in PDF_QUAL.finditer(pdf.flat):
            ctx = pdf.flat[max(0, m.start() - 60):m.end() + 10]
            (second if _SECOND.search(ctx) else first).add(_days(m.group(1), m.group(2)))
    return first, second


def a2_hits(text: str, first: set[int], second: set[int]) -> list[str]:
    out = []
    t = (text or "").replace("⁞", " ")
    for m in FIRST_LABEL.finditer(t):
        n, u = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        if _days(n, u) not in first and first:
            out.append(m.group(0))
    for m in BARE_LABEL.finditer(t):
        x = _days(m.group(1), m.group(2))
        if x in second and x not in first:
            out.append(m.group(0))
    return out


def checkA2(r, docs, pdf_dir, stats):
    out = []
    per = {i: first_periods(d, Q.pdf_of(docs, i, pdf_dir)) for i, d in enumerate(docs)}
    for i, d in enumerate(docs):
        f, s = per[i]
        for q, sh in (d.get("qs") or {}).items():
            for n in sh.get("nums") or []:
                stats["A2"] += 1
                lab = n.get("l") or ""
                if "אכשרה" in lab and not _SECOND.search(lab) and (n.get("u") or "") in _UNIT and f:
                    x = _days(n["v"], n["u"])
                    if x not in f and (re.search(r"ראשו", lab) or x in s):
                        out.append((i, f"{Q._name(d)} {q} chip \"{lab}: {n['v']} {n['u']}\" - first-event waiting is {sorted(f)} days"))
            for p in sh.get("pts") or []:
                for h in a2_hits(p, f, s):
                    out.append((i, f"{Q._name(d)} {q} point \"{h}\" - first-event waiting is {sorted(f)} days"))
        for q, a in (d.get("qa") or {}).items():
            if a and a[1]:
                for h in a2_hits(a[1], f, s):
                    out.append((i, f"{Q._name(d)} {q} answer \"{h}\" - first-event waiting is {sorted(f)} days"))
    for o in Q.PAIRS:
        for x in o.get("diffs") or []:
            for side, sk, i in (("document_a", "as", o["f"]), ("document_b", "bs", o["t"])):
                f, s = per[i]
                stats["A2"] += 1
                for h in a2_hits(x.get(side) or "", f, s):
                    out.append((i, f"{Q._name(docs[i])} pair \"{x.get('topic')}\": \"{h}\""))
                for n in (x.get(sk) or {}).get("nums") or []:
                    lab = n.get("l") or ""
                    if "אכשרה" in lab and re.search("ראשו", lab) and (n.get("u") or "") in _UNIT and f and _days(n["v"], n["u"]) not in f:
                        out.append((i, f"{Q._name(docs[i])} pair \"{x.get('topic')}\" chip \"{lab}: {n['v']} {n['u']}\""))
        for p in o.get("sp") or []:
            for side, i in (("a", o["f"]), ("b", o["t"])):
                f, s = per[i]
                for h in a2_hits(p.get(side) or "", f, s):
                    out.append((i, f"{Q._name(docs[i])} pair point \"{p.get('t')}\": \"{h}\""))
    for v in r["views"]:
        for row, k, c in _cells(v):
            i = v["colDoc"].get(k)
            if i is None:
                continue
            stats["A2"] += 1
            f, s = per[i]
            for h in a2_hits(c["t"], f, s):
                out.append((_no(v), f"{Q.view_name(v, docs)} \"{row['label']}\" {Q.colname(v, k, docs)}: \"{h}\" - first-event waiting is "
                                    f"{sorted(f)} days"))
    return out


# ---------------------------------------------------------------- A3
REDUCTION = re.compile(r"מסכום\s+(?:ה)?ביטוח\s+(?:ה)?מופחת|(?:הפחת|יפחת|יופחת|מופחת)\S*\s+(?:\S+\s+){0,4}(?:גיל|בגיל|מגיל|ל-?\d+%|ב-?\d+%)"
                       r"|(?:מגיל|בגיל)\s+\d+\s+(?:\S+\s+){0,5}(?:מופחת|הפחת|יפחת|יופחת)|הפחתה\s+(?:ל|ב)-?\d+%")


NEGATED = re.compile(r"(?:(?<![א-ת])אין|ללא|(?<![א-ת])לא|אינו|אינה)\s+(?:\S+\s+){0,2}$")


def checkA3(r, docs, pdf_dir, stats):
    out = []
    for v in r["views"]:
        for row, k, c in _cells(v):
            if SURV_ROW.search(row["label"]):
                continue
            greens = list(c["plus"]) + ([c["t"]] if c["adv"] else [])
            if not greens:
                continue
            stats["A3"] += 1
            for g in greens:
                m = next((m for seg in g.split("⁞") if not seg.strip().endswith(":")
                          for m in [REDUCTION.search(seg)] if m and not NEGATED.search(seg[:m.start()])), None)
                if m:
                    out.append((_no(v), f"{Q.view_name(v, docs)} \"{row['label']}\" {Q.colname(v, k, docs)}: green on a reduction \"{m.group(0)}\""))
                    break
    return out


# ---------------------------------------------------------------- A4
def checkA4(r, docs, pdf_dir, stats):
    out = []
    for v in r["views"]:
        for row in v["rows"]:
            if "g" in row or row["kind"] != "sub" or not LIST_ROW.search(row["label"]):
                continue
            items = [(k, c["t"]) for k, c in row["cells"].items() if k != "span" and not STATUS.match(c["t"])]
            stats["A4"] += 1
            bad = next(((a, b) for x, (ka, a) in enumerate(items) for kb, b in items[x + 1:] if T.disjoint(a, b)), None)
            if bad:
                a, b = bad
                out.append((_no(v), f"{Q.view_name(v, docs)} \"{row['label']}\": \"{a[:50]}\" [{','.join(sorted(T.specific(T.topics(a))))}] opposite "
                                    f"\"{b[:50]}\" [{','.join(sorted(T.specific(T.topics(b))))}]"))
    return out


# ---------------------------------------------------------------- A5
# claim -> what the column's PDF must print for it
CLAIMS = [
    ("may_change", re.compile(r"(?:המבטח|המבטחת|החברה|חברת הביטוח)\s+(?:\S+\s+){0,1}(?:רשאי|רשאית|זכאי|זכאית)\s+(?:\S+\s+){0,2}(?:לשנות|לעדכן)"),
     re.compile(r"(?:המבטח|המבטחת|החברה|המבטחים)\S*\s+(?:\S+\s+){0,3}(?:רשאי|רשאית|זכאי|זכאית|תהיה\s+רשאית)\s+(?:\S+\s+){0,5}(?:לשנות|לעדכן)"
                r"|(?:רשאי|רשאית)\s+(?:\S+\s+){0,5}(?:לשנות|לעדכן)|בתנאים\s+(?:שונים|אחרים)|(?:לשנות|לעדכן|שינוי|עדכון)\s+(?:\S+\s+){0,2}(?:את\s+)?(?:ה)?(?:תנאי|דמי|פרמי)"
                r"|(?:תנאי|דמי|פרמי)\S*\s+(?:\S+\s+){0,3}(?:ישתנו|יעודכנו|ישונו)")),
    ("no_underwriting", re.compile(r"ללא\s+חיתום|בלי\s+חיתום|אין\s+חיתום"), re.compile(r"חיתום")),
]


def _supported(rx, pdf) -> bool:
    return bool(pdf is not None and (rx.search(pdf.flat) or rx.search(pdf.flat[::-1])))


def checkA5(r, docs, pdf_dir, stats):
    from export_review_data import _claim_owner, co_name, _BOTH  # noqa: PLC0415
    out = []
    pdfs = {i: Q.pdf_of(docs, i, pdf_dir) for i in range(len(docs))}

    def claims(text):
        return [(n, m.group(0)) for n, rx, _ in CLAIMS for m in [rx.search(text or "")] if m]

    sup = {(n, i): _supported(srx, pdfs[i]) for n, _, srx in CLAIMS for i in range(len(docs))}
    for i, d in enumerate(docs):
        for q, sh in (d.get("qs") or {}).items():
            for p in sh.get("pts") or []:
                stats["A5"] += 1
                for n, x in claims(p):
                    if not sup[(n, i)]:
                        out.append((i, f"{Q._name(d)} {q} point \"{p[:70]}\" - \"{x}\" not in its PDF"))
        for q, a in (d.get("qa") or {}).items():
            if a and a[1]:
                stats["A5"] += 1
                for n, x in claims(a[1]):
                    if not sup[(n, i)]:
                        out.append((i, f"{Q._name(d)} {q} answer - \"{x}\" not in its PDF"))
    for o in Q.PAIRS:
        A, B = o["f"], o["t"]
        for x in o.get("diffs") or []:
            for side, i in (("document_a", A), ("document_b", B)):
                stats["A5"] += 1
                for n, y in claims(x.get(side)):
                    if not sup[(n, i)]:
                        out.append((i, f"{Q._name(docs[i])} pair \"{x.get('topic')}\" - \"{y}\" not in its PDF"))
        for p in o.get("sp") or []:
            for side, i in (("a", A), ("b", B)):
                txt = p.get(side) if p.get(side) != "=" else p.get("a")
                for n, y in claims(txt):
                    if not sup[(n, i)]:
                        out.append((i, f"{Q._name(docs[i])} pair point \"{p.get('t')}\" - \"{y}\" not in its PDF"))
        names = {"S": co_name(docs[A]), "O": co_name(docs[B]), "both": _BOTH}
        for t in [o.get("r") or ""] + list((o.get("rs") or {}).get("pts") or []):
            stats["A5"] += 1
            for sent in re.split(r"(?<=[.;\n])", t):
                for n, rx, _ in CLAIMS:
                    for m in rx.finditer(sent):
                        own = _claim_owner(sent, m.start(), names)
                        who = [A] if own == "S" else [B] if own == "O" else [A, B]
                        for i in who:
                            if not sup[(n, i)]:
                                out.append((i, f"{Q._name(docs[i])} summary vs {Q._name(docs[B if i == A else A])}: \"{sent.strip()[:80]}\" - "
                                               f"\"{m.group(0)}\" not in its PDF"))
    for v in r["views"]:
        for row, k, c in _cells(v):
            i = v["colDoc"].get(k)
            if i is None:
                continue
            stats["A5"] += 1
            for n, y in claims(c["t"].replace("⁞", " ")):
                if not sup[(n, i)]:
                    out.append((_no(v), f"{Q.view_name(v, docs)} \"{row['label']}\" {Q.colname(v, k, docs)}: \"{y}\" not in its PDF"))
    return out


# ---------------------------------------------------------------- A6
CLAUSE_NO = re.compile(r"(?:סעיף|סעיפים|§)\s*(\d{1,2}(?:\.\d{1,2}){1,4})")
MONEY = re.compile(r"(\d{1,3}(?:,\d{3})+|\d{4,})\s*₪")


def _num_on(page_text: str, n: str) -> bool:
    from core.matching.paircard_layer import num_on  # noqa: PLC0415  (digits next to ₪ / ש"ח, either side)
    return num_on(page_text, n)


def _clause_on(page_text: str, no: str) -> bool:
    parts = no.split(".")
    fwd = r"\s*\.\s*".join(parts)
    rev = r"\s*\.\s*".join(reversed(parts))
    return bool(re.search(r"(?<![\d.])" + fwd + r"(?![\d])", page_text) or re.search(r"(?<![\d.])" + rev + r"(?![\d])", page_text))


def checkA6(r, docs, pdf_dir, stats):
    out = []
    for v in r["views"]:
        for row, k, c in _cells(v):
            i = v["colDoc"].get(k)
            if i is None or not c["pages"]:
                continue
            pdf = Q.pdf_of(docs, i, pdf_dir)
            if pdf is None:
                continue
            cited = {pp[1] for h in c["pages"] if (pp := Q.page_of(h))}  # a cell's links are its own column's PDF
            if not cited:
                continue
            stats["A6"] += 1
            t = c["t"].replace("⁞", " ")
            why = None
            for no in CLAUSE_NO.findall(t):
                anywhere = [n for n, pt in enumerate(pdf.pages, 1) if _clause_on(pt, no)]
                if anywhere and not any(n in cited for n in anywhere):
                    why = f"clause {no} is on p.{anywhere[:3]}, cited p.{sorted(cited)}"
                    break
            if not why:
                for mny in MONEY.findall(t):
                    anywhere = [n for n, pt in enumerate(pdf.pages, 1) if _num_on(pt, mny)]
                    if anywhere and not any(n in cited for n in anywhere):
                        why = f"{mny} ₪ is on p.{anywhere[:3]}, cited p.{sorted(cited)}"
                        break
            if not why:
                # the wording: the cited pages hold at least one piece of it, when the PDF holds any piece of it somewhere
                from core.matching.strict_words import distinctive  # noqa: PLC0415
                where = []
                for seg in [s for s in c["t"].split("⁞") if len(s.strip()) > 8 and not s.strip().endswith(":")]:
                    dw = distinctive(re.sub(r"[:\d,%₪]+", " ", seg))
                    if len(dw) < 2:
                        continue
                    on = {n for n in range(1, pdf.n + 1) if pdf.idx.find(dw[:4], page=n, win=30) is not None}
                    if on:
                        where.append((seg.strip(), on))
                if where and not any(on & cited for _, on in where):
                    why = f"no piece of the cell is on the cited p.{sorted(cited)} (\"{where[0][0][:50]}\" is on p.{sorted(where[0][1])[:3]})"
            if why:
                out.append((_no(v), f"{Q.view_name(v, docs)} \"{row['label']}\" {Q.colname(v, k, docs)}: {why}"))
    return out


# ---------------------------------------------------------------- K: the client's named cases
def known_cases(r, docs, pdf_dir, res) -> list[tuple[str, int]]:
    """(name, failures) of each named case, from the generic failures plus a few literal checks."""
    def count(check, *pats):
        return sum(all(re.search(p, m) for p in pats) for _, m in res.get(check, []))

    def name(i):
        return re.escape(f"{docs[i]['co']} {docs[i]['num']}")
    out = [
        ("#11 Direct 92/01 d15: consultations before / after surgery (§3 p.5) never 'לא מפורט'", count("A1", name(15), r"consult")),
        ("#11 Direct 92/01 d15: fertility exclusion (§8.2.5) / implants (p.2) never 'לא מפורט'", count("A1", name(15), r"fertility|implant")),
        ("#28 Menorah 762 d32: melanoma <1 mitosis (§1.1.1.2)", count("A1", name(32), r"melanoma")),
        ("#28 Menorah 762 d32: breast CIS covered without surgery (§1.3 / §2.2.1)", count("A1", name(32), r"breast_cis|cervix")),
        ("#28 Menorah 762 d32: early-cancer benefits paid IN ADDITION (§2.2.3)", count("A1", name(32), r"partial_offset")),
        ("#28 Menorah 762 d32: policy in force at the insured event (intro p.1)", count("A1", name(32), r"in_force")),
        ("#31 Migdal 2360 d35: surgeon / anesthetist fee (§3.1.2-3.1.3)", count("A1", name(35), r"surgeon_fee|anesthetist")),
        ("#16 d20: qualifying-period event (§7.1)", count("A1", name(20), r"qualifying")),
        ("#24 d28: pre-transplant assessment / flights (§4.2.2-4.2.3)", count("A1", name(28), r"pre_transplant|flights")),
        ("#33 Migdal 2150 d37: leukemia / lymphoma / CIS / CLL / thyroid (p.1-2)", count("A1", name(37), r"leukemia|cll|thyroid|early_cancer|breast_cis")),
        ("Ayalon d7: early cancer (§5.3.3.1)", count("A1", name(7), r"early_cancer|breast_cis")),
        ("Clal d11: early cancer (§2.2)", count("A1", name(11), r"early_cancer|breast_cis")),
        ("#38 Phoenix 5630 d42: 'אכשרה מקרה ראשון: 60 חודשים' (first event is 90 days §5.1)", count("A2", re.escape(f"{docs[42]['co']} {docs[42]['num'][:24]}") + "|" + name(42), r"60")),
        ("d42 §4.1.2: no green on 'מגיל 70 מסכום הביטוח המופחת'", count("A3", r"מופחת|הפחת")),
        ("Menorah prostate surgery never opposite Phoenix 'מקרה ביטוח ראשון'", count("A4", r"prostate", r"first_event")),
        ("#28 d32: no 'המבטח רשאי לשנות תנאים או דמי ביטוח בחידוש' (renewal §1.7 p.2)", count("A5", r"מנורה 762|Menorah 762|" + name(32))),
    ]
    # literal: #28 renewal cites p.2 (not p.3); "תקרות" cites p.3 for the 10,000 ₪ cap (§2.5.3.1); #11 "סכום ביטוח" p.2 only with the note
    bad_ren = bad_cap = bad_sum = 0
    for v in r["views"]:
        for row, k, c in _cells(v):
            i = v["colDoc"].get(k)
            pages = {Q.page_of(h)[1] for h in c["pages"] if Q.page_of(h)}
            if i == 32 and row["label"].startswith("תקופת הנספח") and pages and 2 not in pages:
                bad_ren += 1
            if i == 32 and row["label"] == "תקרות" and "10,000" in c["t"] and pages and 3 not in pages:
                bad_cap += 1
            if i == 15 and row["label"] == "סכום ביטוח" and 2 in pages and not re.search(r"15,000[^⁞]{0,80}20,000|20,000[^⁞]{0,80}15,000|סתירה|בתמצית|אי.התאמה", c["t"]):
                bad_sum += 1
    out += [("#28 d32 renewal cites p.2 (not p.3)", bad_ren), ("#28 d32 'תקרות' 10,000 ₪ cites p.3 (§2.5.3.1)", bad_cap),
            ("#11 d15 'סכום ביטוח' cites p.2 only as the 15,000 / 20,000 ₪ discrepancy note", bad_sum)]
    return out


CHECKS = [
    ("A1", "'לא מפורט בנספח' / 'חסר במסמך' only when the appendix's own profile and PDF hold none of the line's topics", checkA1),
    ("A2", "'אכשרה (מקרה ראשון)' is the first-event waiting period, never the second-event / recurrence / survival one", checkA2),
    ("A3", "no green on a reduction / limitation (age reduction of the sum)", checkA3),
    ("A4", "items on one line are about the same topic", checkA4),
    ("A5", "no unsupported claim in cards, summaries or cells (insurer may change terms, no underwriting)", checkA5),
    ("A6", "a cited page holds the cell's clause number, ₪ figure and wording", checkA6),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("page", nargs="?", type=Path, default=Q.DEFAULT_PAGE)
    ap.add_argument("--pdf-dir", type=Path, default=Q.DEFAULT_PDFS)
    ap.add_argument("--dump", type=Path)
    ap.add_argument("--from-dump", type=Path)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--only")
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    html = args.page.read_text(encoding="utf-8")
    data = json.loads(re.search(r"^const DATA = (.*);$", html, re.M).group(1))
    docs = data["docs"]
    Q.LINES = data.get("lines")
    Q.PAIRS = data.get("outcomes") or []
    if args.from_dump:
        r = json.loads(args.from_dump.read_text(encoding="utf-8"))
    else:
        r = Q.render(html)
        if args.dump:
            args.dump.write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
    only = set(args.only.split(",")) if args.only else None
    stats = defaultdict(int)
    res = {n: list(dict.fromkeys(f(r, docs, args.pdf_dir, stats))) for n, _, f in CHECKS if not only or n in only}
    n_cells = sum(1 for v in r["views"] for _ in _cells(v))
    singles = sum(len(v["cos"]) == 1 for v in r["views"])
    print(f"{len(r['order'])} appendices, {len(r['views'])} views ({len(r['views']) - singles} overviews + {singles} pair cards), "
          f"{n_cells} rendered cells, {len(Q.PAIRS)} pair records, {len(r['errors'])} JS errors")
    no_of = {i: no for no, i in r["order"]}
    total, report, touched = 0, {}, set()
    for n, title, _ in CHECKS:
        if n not in res:
            continue
        fails = res[n]
        apps = sorted({no if isinstance(no, int) and m.startswith("#") else no_of.get(no, -1) for no, m in fails} - {-1})
        touched |= set(apps)
        report[n] = {"title": title, "checked": stats[n], "failures": len(fails), "appendices": apps, "messages": [m for _, m in fails]}
        total += len(fails)
        print(f"{'FAIL' if fails else 'ok  '} {n} {title}: {stats[n]} checked, {len(fails)} failures in {len(apps)} appendices"
              + (f" ({' '.join(f'#{a}' for a in apps[:25])}{' ...' if len(apps) > 25 else ''})" if apps else ""))
        for _, m in (fails if args.all else fails[:12]):
            print("        " + m)
    kc = known_cases(r, docs, args.pdf_dir, res) if not only else []
    print("named cases:")
    for name, k in kc:
        print(f"  {'FAIL' if k else 'ok  '} {name}: {k}")
    report["known"] = dict(kc)
    if args.json:
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    bad = total + sum(k for _, k in kc) + len(r["errors"])
    print("PAIR CARDS PASS" if not bad else f"{total} failures, {sum(k for _, k in kc)} named-case failures, {len(r['errors'])} JS errors")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
