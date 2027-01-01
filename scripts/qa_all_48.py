"""Systemic QA gate of the client review page: every listed appendix (#1-#48), every rendered comparison, against its PDF.

Client, 2026-12-27: stop patching appendix by appendix. This script renders the page in Chromium (the review API stubbed), opens
every listed appendix against all its companies and against each company alone - the views the client opens - and checks the
rendered cells and the page data against each column's own PDF (text layer of the files in --pdf-dir). It fails with the appendix
number, the row and the reason on any of ten systemic defect classes:

  1  general terms: an appendix whose PDF refers to the General Terms ("תנאים כלליים" / "כפוף לתנאים הכלליים" / "חריגים כלליים")
     that it does not hold never shows "אין חריג למחלה / מום מלידה / תורשתית" nor "✓ אין חריג כזה" on a standard general
     exclusion it does not print (suicide, drugs / alcohol, riots, war / terror, radiation / nuclear); that row reads
     "כפוף לתנאים הכלליים (לא מפורט בנספח)", neutral.
  2  BCC vs SCC: no text says Basal Cell Carcinoma is excluded "אלא אם כן התפשט" when the PDF ties the carve-out to SCC only.
  3  "נזכר / כלול בנוסח המלא": every mention shown is backed by the cited page - the line's own words as whole words (Hebrew
     prefixes only: "פסיכולוגיים" is not inside "נוירופסיכולוגיות"), and a cover mention never only inside an exclusions section.
  4  no "✗ אין" on the category's core cover (a critical-illness diagnosis, the mortgage death / loan payoff) or on a cover line
     whose words the column's own PDF prints in a cover clause.
  5  no green "אין השתתפות עצמית" against a parallel whose deductible is only on an ancillary service (second opinion, screening,
     pathology, case management, consultation).
  6  surgeries: each appendix's tier tag agrees with its PDF ("סוג הביטוח" / SHABAN exhaustion duty), and every parallel shown in
     the all-companies view has the same tier, else the same family, when the company has one.
  7  green guardrails: no empty green cell; no green on the same figures / equal durations (12 חודשים = שנה אחת); no green on a
     cap / maximum or a restriction; no green on a procedural clause; no green "✓ אין חריג כזה" when another parallel shown has
     the same "✓ אין" (the selected appendix alone holds the exclusion: a lack shared by several is no column's advantage).
  8  summary vs profile: "סיכום ההשוואה: נקודה מול נקודה" keeps every period figure of "פרמטרים מרכזיים" for the same column (a
     90-day qualifying period is never dropped for 365 / 180), and the "תקרות" row never shows a partial-payout rate as a cap.
  9  citations: every cited page (data and rendered links) is inside its PDF and never a Table of Contents page.
 10  disease lists: an appendix's own extracted disease list holds every numbered disease of its PDF's list (count and names),
     and no listed disease name is absent from its PDF (a garbled name).

Usage: python scripts/qa_all_48.py [page.html] [--pdf-dir DIR] [--dump FILE] [--from-dump FILE] [--only 1,4,...] [--all]
Prints a per-check count of failing appendices and every failure (first 25 per check unless --all). Exit 1 on any failure or
JS error.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

DEFAULT_PAGE = ROOT / "frontend" / "public" / "review.html"
DEFAULT_PDFS = ROOT.parent.parent / "polydata-review" / "pdf"

# ---------------------------------------------------------------- rendering: every listed appendix, all companies and each alone
JS_DUMP = r"""
(singles) => {
  const clean = n => { const c = n.cloneNode(true); c.querySelectorAll(".pg, details, .qa-only").forEach(x => x.remove());
    c.querySelectorAll("div, li, p, br, .chip, b, strong").forEach(x => x.after(" ⁞ ")); return c.textContent.replace(/\s+/g, " ").replace(/(\s*⁞\s*)+/g, " ⁞ ").replace(/^\s*⁞\s*|\s*⁞\s*$/g, "").trim()
    .split("הנספח לא מתייחס").join("לא נמצא בנספח"); };  /* FIX_LABELS_PROMPT.md 2027-01-01: render-time label, DATA keeps "לא נמצא בנספח" */
  const views = [], errors = [];
  const dump = (d, cs) => {
    try { showCompare(d, cs); } catch (e) { errors.push(`#${d.no} ${cs.join(",")}: ${e.message}`); return; }
    const box = document.getElementById("compare");
    const ov = box.querySelectorAll("article.panel")[1]; if (!ov) return;
    const t = ov.querySelector("table.sum"); if (!t) return;
    const colDoc = { 1: d.i }; cs.forEach((c, k) => { const r = findOutcome(d, c); colDoc[k + 2] = r ? r.cand.i : null; });
    const colSt = { 1: "sel" }; cs.forEach((c, k) => { const r = findOutcome(d, c); colSt[k + 2] = r ? r.o.st : null; });
    const rows = []; let sec = "", label = "", spanned = {};
    [...t.rows].slice(1).forEach(tr => {
      if (tr.classList.contains("grp")) { const g = tr.textContent.trim(); if (tr.classList.contains("sec") || tr.classList.contains("acc")) sec = g; rows.push({ g }); return; }
      const th = tr.querySelector("th[scope=row]"); if (th) label = th.textContent.trim();
      const kind = tr.classList.contains("tail") ? "tail" : tr.classList.contains("sub") ? "sub" : "main";
      if (kind !== "sub" && kind !== "tail" || th) spanned = {};
      const cells = {};
      [...tr.cells].filter(c => c.tagName === "TD").forEach(td => {
        const col = Number(td.dataset.col);
        const x = { t: clean(td), adv: td.classList.contains("adv"), diff: td.classList.contains("diff"),
          plus: [...td.querySelectorAll(".plus")].map(clean), minus: [...td.querySelectorAll(".minus")].map(clean),
          lead: [...td.querySelectorAll(".lead")].map(clean), same: !!td.querySelector(".mk-same"), x: !!td.querySelector(".mk-x, .mk-diff"),
          ment: td.dataset.ment || "", span: td.colSpan > 1, rs: td.rowSpan || 1,
          pages: [...td.querySelectorAll("a.pg")].map(a => a.getAttribute("href")), chips: [...td.querySelectorAll(".chip")].map(c => c.textContent.trim()) };
        cells[td.colSpan > 1 ? "span" : col] = x;
        if (x.rs > 1) spanned[col] = 1;
      });
      rows.push({ sec, label, kind, cls: tr.className, cells, spanned: Object.keys(spanned).map(Number) });
    });
    const links = [...box.querySelectorAll("a.pg")].map(a => a.getAttribute("href"));
    views.push({ no: d.no, i: d.i, cos: cs, colDoc, colSt, rows, links });
  };
  for (const d of ORDER) {
    const cs = sortCos(d, Object.keys(COS).filter(c => c !== d.coId && findOutcome(d, c)));
    if (!cs.length) continue;
    dump(d, cs);
    if (singles) cs.forEach(c => dump(d, [c]));
  }
  return { views, errors, order: ORDER.map(d => [d.no, d.i]), tags: docs.map(d => ({ i: d.i, tier: d.tier || null, gt: !!d.gt, gtr: !!d.gtr, partial: !!d.partial })) };
}
"""


def render(html: str, singles: bool = True) -> dict:
    from playwright.sync_api import sync_playwright

    from check_review_regressions import open_page

    with sync_playwright() as p:
        browser, page, errors = open_page(p, html)
        out = page.evaluate(JS_DUMP, singles)
        out["errors"] += errors
        browser.close()
    return out


# ---------------------------------------------------------------- PDF text, words and sections
# Words: core.matching.strict_words (whole words, one prefix, one suffix); page text: core.pdf_processing.page_text_cache.
from core.matching.strict_words import (  # noqa: E402
    LABEL_WORDS as _LABEL_WORDS,
    NEG as _NEG,
    STOP as _STOP,
    TOKEN as _TOK,
    compat,
    content_words,
    norm,
    stem,
    word_stems,
)
from core.pdf_processing.page_text_cache import page_texts  # noqa: E402


class Pdf:
    """One PDF: its pages, tokens in reading order (each also spelled backwards on a page whose Hebrew comes out reversed),
    and the exclusion sections."""

    def __init__(self, path: Path):
        from export_review_data import exclusion_spans  # noqa: PLC0415
        from core.matching.strict_words import WordIndex  # noqa: PLC0415
        from core.questions.evidence_page import toc_pages  # noqa: PLC0415
        self.pages = page_texts(path)
        self.n = len(self.pages)
        self.flat = re.sub(r"\s+", " ", "\n".join(self.pages))
        self.both = self.flat + " \n " + self.flat[::-1]
        # The words in reading order (a page spelled backwards read forwards), each with its page and whether it sits in an
        # exclusion section of its page (export_review_data.exclusion_spans) - the export's own index; TOC pages hold nothing.
        toc = toc_pages(self.pages)
        idx = WordIndex(["" if n in toc else t for n, t in enumerate(self.pages, 1)], exclusion_spans)
        self.toks, self.page, self.excl = idx.toks, idx.page, idx.excl
        self.idx, self.body = idx, ["" if n in toc else t for n, t in enumerate(self.pages, 1)]
        self.at, self.by3 = idx.at, idx.by3

    def positions(self, word: str) -> list[int]:
        """Where the PDF has this word (any of its stems, compat())."""
        out = set()
        for q in word_stems(word):
            for s in self.by3.get(q[:3], ()):
                if compat(q, s):
                    out.update(self.at[s])
        return sorted(out)

    def find(self, text: str, page: int | None = None, cover: bool = False, win: int = 10, need_all: bool = False,
             no_neg: bool = False) -> int | None:
        """The page where the content words of `text` sit together (all of up to three words, three in four of more) as whole
        words; cover: none of them inside an exclusion section; no_neg: no negation word right before."""
        ws = content_words(text)
        if not ws:
            return None
        ws = list(dict.fromkeys(ws))
        need = len(ws) if need_all or len(ws) <= 3 else -(-len(ws) * 3 // 4)
        win = max(win, 3 * need)  # as strict_words.WordIndex.find: three tokens per word at least (2026-12-28)
        hits = sorted({(i, k) for k, w in enumerate(ws) for i in self.positions(w)
                       if (page is None or self.page[i] == page) and not (cover and self.excl[i])})
        for a, (i0, _) in enumerate(hits):
            got = {k for i, k in hits[a:] if i < i0 + win}
            if len(got) >= need:
                if no_neg and any(norm(t) in _NEG for t in self.toks[max(0, i0 - 3):i0 + win]):
                    continue
                return self.page[i0]
        return None


    def window_pages(self, words: list[str], cover: bool = False, win: int = 14) -> set[int]:
        """Every page a window holding all `words` touches - a clause may run across a page break (AIG surgeries p.5-6)."""
        ws = list(dict.fromkeys(words))
        win = max(win, 3 * len(ws))
        hits = sorted({(i, k) for k, w in enumerate(ws) for i in self.positions(w) if not (cover and self.excl[i])})
        out = set()
        for a, (i0, _) in enumerate(hits):
            inside = [(i, k) for i, k in hits[a:] if i < i0 + win]
            if len({k for _, k in inside}) == len(ws):
                out |= {self.page[i] for i, _ in inside}
        return out


_PDFS: dict[int, Pdf | None] = {}
LINES: list[str] | None = None  # DATA.lines: the texts of the d.ft / d.fm keys
PAIRS: list[dict] = []  # DATA.outcomes


def pdf_of(docs, i: int, pdf_dir: Path) -> Pdf | None:
    # CROSS_FIX_PROMPT.md 2026-12-30: a doc whose disclosure PDF was replaced by the full text (d.replacedPdf) no longer shows its old
    # automatic answers (profile / summary hidden); they were extracted from the old PDF, so they are not grounded against the new one.
    if docs[i].get("replacedPdf"):
        return None
    if i not in _PDFS:
        path = pdf_dir / Path(docs[i]["pdf"]).name
        _PDFS[i] = Pdf(path) if path.exists() else None
    return _PDFS[i]


# ---------------------------------------------------------------- view helpers
MARK = re.compile(r"^(✓|✗|נזכר|כלול|בנספח|—|לא מפורט|לפי התנאים|כפוף|חסר במסמך|זהה|\? לא ידוע|$)")
DAYS = {"ימים": 1, "יום": 1, "שבועות": 7, "שבוע": 7, "חודשים": 365 / 12, "חודש": 365 / 12, "שנים": 365, "שנה": 365}


def figs(t: str, kinds: str = "dpm") -> set[str]:
    s = str(t).replace("שנה אחת", "1 שנה").replace("חודש אחד", "1 חודש").replace("חצי שנה", "6 חודשים")
    s = re.sub(r"(?<![\d\u05D0-\u05EA])(?:ל|ב)?שנה(?![\u05D0-\u05EA])", "1 שנה", s) if not re.search(r"\d\s*שנה", s) else s
    out = set()
    for m in re.finditer(r"(\d[\d,]*(?:\.\d+)?)\s*(ימים|יום|שבועות|שבוע|חודשים|חודש|שנים|שנה|%|₪)", s):
        v = float(m.group(1).replace(",", ""))
        u = m.group(2)
        if u in DAYS and "d" in kinds:
            out.add(f"{round(v * DAYS[u])}d")
        elif u == "%" and "p" in kinds:
            out.add(f"{v:g}%")
        elif u == "₪" and "m" in kinds:
            out.add(f"{v:g}₪")
    return out


def fig_val(f: str) -> tuple[str, float]:
    return f[-1], float(f[:-1])


def same_figs(a: set[str], b: set[str]) -> bool:
    """Equal figure sets, durations within 2% (12 חודשים = שנה אחת = 365 days, 6 חודשים = 180 days)."""
    if len(a) != len(b):
        return False
    return all(any(fig_val(x)[0] == fig_val(y)[0] and abs(fig_val(x)[1] - fig_val(y)[1]) <= 0.02 * max(fig_val(x)[1], fig_val(y)[1], 1) + 1e-9
                   for y in b) for x in a)


def fig_in(x: str, b: set[str]) -> bool:
    return any(same_figs({x}, {y}) for y in b)


def subject(row: dict, col: int | None = None) -> str:
    """The line's own words: the cells that print a point (not a mark), other than `col`."""
    ts = [c["t"] for k, c in row["cells"].items() if k != "span" and int(k) != col and not MARK.match(c["t"])]
    return ts[0] if ts else ""


def page_of(href: str) -> tuple[str, int] | None:
    m = re.match(r"^(.*)#page=(\d+)$", href or "")
    return (m.group(1), int(m.group(2))) if m else None


def view_name(v: dict, docs) -> str:
    return f"#{v['no']} ({'all' if len(v['cos']) > 1 else docs[v['colDoc']['2']]['co'] if v['colDoc'].get('2') is not None else v['cos'][0]})"


def colname(v, k, docs) -> str:
    i = v["colDoc"].get(str(k))
    return f"{docs[i]['co']} {docs[i]['num']}" if i is not None else f"col {k}"


GEN_SUBJECTS = {
    "suicide": r"התאבד|פגיעה עצמית|חבלה עצמית|איבוד (?:ל)?דעת",
    "drugs": r"(?<![א-ת])[ובלה]?סמים|אלכוהול|שכרות|משקאות משכרים",
    "riots": r"(?<![א-ת])[ובל]?(?:מהומות|פרעות)|התפרעות|פעילות אלימה|מעשה פלילי|השתתפות פעילה",
    "war": r"מלחמה(?!תי)|(?<![א-ת])[ובלה]?איבה(?![א-ת])|טרור|פעולות? מלחמתי",
    "radiation": r"קרינה|רדיואקטיב|גרעיני|ביקוע|היתוך",
}
_GT_REF = re.compile(r"תנאים\s+(?:ה)?כלליים|תנאי(?:ם)?\s+(?:ה)?כלליים|חריגים\s+(?:ה)?כלליים|כפוף\s+לתנאים\s+(?:ה)?כלליים|תנאים\s+(?:ה)?כללים")
_CONGENITAL_DOC = re.compile(r"מלידה|מולד|תורשת|גנטי")
_CONGENITAL_NONE = re.compile(r"אין[^.;⁞]{0,40}(?:מלידה|מולד|תורשת)|לא\s+(?:קיים|נמצא)[^.;⁞]{0,30}(?:מלידה|מולד|תורשת)")


def refers_to_general_terms(pdf: Pdf) -> bool:
    from core.questions.validation import _HOLDS_GENERAL, _line_reversed, replaces_general_exclusions  # noqa: PLC0415
    text = "\n".join(pdf.pages)
    if _HOLDS_GENERAL.search(text) or _HOLDS_GENERAL.search(_line_reversed(text)):
        return False
    # its own exclusions replace the General Terms' ("לא יחולו החריגים המפורטים בתנאים הכלליים ובמקומם יבואו", #31 d35 §5): an
    # exclusion it does not print is absent, a "✓ אין חריג כזה" is the PDF's own word (2026-12-28)
    if replaces_general_exclusions(text):
        return False
    return bool(_GT_REF.search(pdf.both))


# ---------------------------------------------------------------- the ten checks
def check1(r, docs, pdf_dir) -> list[tuple[int, str]]:
    out = []
    listed = {i for _, i in r["order"]}
    ref = {}
    for i, d in enumerate(docs):
        pdf = pdf_of(docs, i, pdf_dir)
        ref[i] = bool(pdf and refers_to_general_terms(pdf))
        if not ref[i]:
            continue
        a = d["qa"].get("base.congenital_preexisting_exclusions") or [None, ""]
        pts = ((d.get("qs") or {}).get("base.congenital_preexisting_exclusions") or {}).get("pts") or []
        for t in [a[1] or "", *pts]:
            if _CONGENITAL_NONE.search(t):
                out.append((i, f"{d['co']} {d['num']}: \"{_CONGENITAL_NONE.search(t).group(0)}\" though its PDF refers to the general terms - must be \"כפוף לתנאים הכלליים (לא מפורט בנספח)\""))
                break
    for v in r["views"]:
        for row in v["rows"]:
            if "g" in row or not re.search(r"חריג|סייג|מלידה|תורשת", row["label"]):
                continue
            subj = subject(row)
            topic = next((k for k, rx in GEN_SUBJECTS.items() if re.search(rx, subj)), None)
            for k, c in row["cells"].items():
                if k == "span":
                    continue
                i = v["colDoc"].get(k)
                if i is None or not ref.get(i):
                    continue
                pdf = pdf_of(docs, i, pdf_dir)
                if row["kind"] == "sub" and topic and c["t"].startswith("✓ אין") and not re.search(GEN_SUBJECTS[topic], pdf.both):
                    out.append((v["no"], f"{view_name(v, docs)} \"{row['label']}\" {colname(v, k, docs)}: \"{c['t']}\" on \"{subj[:40]}\" ({topic}) - PDF refers to the general terms"))
                if row["kind"] == "main" and re.search(r"מלידה|תורשת", row["label"]) and _CONGENITAL_NONE.search(c["t"]):
                    out.append((v["no"], f"{view_name(v, docs)} \"{row['label']}\" {colname(v, k, docs)}: \"{_CONGENITAL_NONE.search(c['t']).group(0)}\" - PDF refers to the general terms"))
                if c["adv"] and re.search(r"^(✓ )?(אין|ללא|לא קיים)", c["t"]) and (topic or re.search(r"מלידה|תורשת", row["label"])):
                    out.append((v["no"], f"{view_name(v, docs)} \"{row['label']}\" {colname(v, k, docs)}: green \"{c['t'][:40]}\" on a general exclusion - PDF refers to the general terms"))
    return out


_BCC = re.compile(r"BCC|Basal(?:\s*Cell)?(?:\s*Carcinoma)?|בזאלי|תאי בסיס", re.I)
_SPREAD = re.compile(r"אלא אם|למעט אם|אם התפשט|שהתפשט|התפשטו|התפשט")


def check2(r, docs, pdf_dir) -> list[tuple[int, str]]:
    """BCC never carries the "unless spread" carve-out, unless the PDF ties it to BCC itself."""
    out = []

    def bcc_spread(t: str) -> str | None:
        """An item that puts a spread carve-out on BCC: BCC alone with it, or BCC and SCC named together under it ("Basal Cell
        Carcinoma ו-Squamous Cell Carcinoma אלא אם התפשטו", "BCC/SCC ללא התפשטות", "Hyperkeratosis, BCC, SCC מוחרגים אלא אם התפשטו")."""
        for item in re.split(r"[;⁞\n]|,\s*(?=[A-Za-zא-ת]{2,}[^,]{0,30}(?:Carcinoma|SCC|BCC|מלנומה|קרצינומה))|\.\s", t or ""):
            b = _BCC.search(item)
            if not b or not _SPREAD.search(item[b.end():]):
                continue
            if re.search(r"מוחרג(?:ת|ים|ות)?\s+(?:תמיד|בכל מקרה)|תמיד מוחרג|בכל מקרה", item[b.start():b.end() + 30]):
                continue
            sc = re.search(r"SCC|Squamous|קשקש", item[b.end():], re.I)
            if not sc:
                return item.strip()
            # SCC after BCC: joined (only a joiner between the names) -> the carve-out covers both
            between = item[b.end():b.end() + sc.start()]
            if re.fullmatch(r"\s*(?:Cell)?\s*(?:Carcinoma)?\s*(?:\(BCC\))?\s*(?:,|/|ו-?|-|\+|או)?\s*(?:ו-?)?\s*", between, re.I):
                return item.strip()
        return None

    def pdf_ties_bcc(pdf: Pdf) -> bool:
        from core.questions.validation import document_ties_spread_to_bcc  # noqa: PLC0415
        return document_ties_spread_to_bcc("\n".join(pdf.pages))

    for i, d in enumerate(docs):
        if not d["cat"].startswith("health.critical_illness"):
            continue
        pdf = pdf_of(docs, i, pdf_dir)
        if pdf and pdf_ties_bcc(pdf):
            continue
        texts = [(q, a[1]) for q, a in d["qa"].items() if a[1]]
        texts += [(q + " (quote)", a[2]) for q, a in d["qa"].items() if len(a) > 2 and a[2]]
        texts += [(q + " (short)", p) for q, sh in (d.get("qs") or {}).items() for p in (sh.get("pts") or [])]
        for q, t in texts:
            hit = bcc_spread(t)
            if hit:
                out.append((i, f"{d['co']} {d['num']} {q}: \"{hit[:90]}\" - the PDF's \"אלא אם כן התפשטו\" is SCC only"))
    # the pairs' texts: differences, their short forms, summary points
    for o in PAIRS:
        for side, i in (("a", o["f"]), ("b", o["t"])):
            if not docs[i]["cat"].startswith("health.critical_illness"):
                continue
            pdf = pdf_of(docs, i, pdf_dir)
            if pdf and pdf_ties_bcc(pdf):
                continue
            ts = [x.get("document_" + side) for x in o.get("diffs") or []]
            ts += [p for x in o.get("diffs") or [] for p in ((x.get(side + "s") or {}).get("pts") or [])]
            ts += [pt.get(side) for pt in o.get("sp") or []]
            for t in ts:
                hit = bcc_spread(t or "")
                if hit:
                    out.append((i, f"{docs[i]['co']} {docs[i]['num']} pair {o['f']}-{o['t']}: \"{hit[:90]}\" - BCC with the SCC carve-out"))
    for v in r["views"]:
        for row in v["rows"]:
            if "g" in row:
                continue
            for k, c in row["cells"].items():
                hit = bcc_spread(c["t"])
                i = v["colDoc"].get(k) if k != "span" else v["i"]
                if hit and i is not None and docs[i]["cat"].startswith("health.critical_illness"):
                    pdf = pdf_of(docs, i, pdf_dir)
                    if not (pdf and pdf_ties_bcc(pdf)):
                        out.append((v["no"], f"{view_name(v, docs)} \"{row['label']}\" {colname(v, k, docs)}: \"{hit[:80]}\" (BCC with the SCC carve-out)"))
    return out


_COVER_LABEL = re.compile(r"מה מכוסה|אירועים|הרחב|כיסוי|סרטן מוקדם|מקרים שבהם")


def _supported(pdf: Pdf, subj: str, page: int | None, cover: bool, bad: bool, surg: bool, own: list[str] | None = None,
               carve: bool = False) -> bool:
    """The column names the line: its distinctive words (core.matching.strict_words.distinctive) as whole words inside one window
    of its PDF (page), or inside one sentence / point of its own answers (own); or by a documented concept - an exclusion cause
    (_BAD_CAUSES: "שירות בגוף ביטחוני" = "פעילות בעלת אופי צבאי"), a surgery's "כל ההוצאות הרפואיות", the synonym words
    (_synonyms: bariatric, suicide, recurrent cancer, dementia), a bundle's item, Gleason / CIS terms (CLAUDE.md guardrails 6, 10, 12)."""
    from core.matching.strict_words import distinctive, segments_hold  # noqa: PLC0415
    from export_review_data import (_ALL_EXPENSES, _BUNDLE, _DEDUCT_TAIL, _EXCEPT_TAIL, _EXPENSE_ITEM, _PARTS, _causes,  # noqa: PLC0415
                                    _synonyms)
    look = _DEDUCT_TAIL.sub("", subj) or subj
    looks = {look, _synonyms(look, point=True)}
    if bad:
        looks.add(_EXCEPT_TAIL.sub("", look))
        looks |= {x for x in _PARTS.split(_EXCEPT_TAIL.sub("", look)) if len(distinctive(x)) >= 2}
    m = _BUNDLE.match(look)
    if m:
        looks |= {x for x in _PARTS.split(m.group(1)) if len(distinctive(x)) >= 2}
    for t in looks:
        dw = distinctive(t)
        if dw and (pdf.find(" ".join(dw), page=page, cover=cover, win=24 if bad else 14, need_all=True) is not None
                   or page is not None and page in pdf.window_pages(dw, cover=cover, win=24 if bad else 14)):
            return True
        if own is not None and dw and segments_hold(own, dw):
            return True
    flat = " ".join(pdf.toks if page is None else [t for t, p in zip(pdf.toks, pdf.page) if p == page])
    syn = _synonyms(flat)
    if bad and set(_causes(" ".join(_TOK.findall(look.lower())))) & set(_causes(syn)):
        return True
    if surg and _EXPENSE_ITEM.search(look) and _ALL_EXPENSES.search(flat):
        return True
    for c in ("recurcancer", "התאבדות", "בריאטרי", "דמנציה"):
        if c in _synonyms(look, point=True) and c in syn:
            return True
    if re.search(r"gleason|in\s*situ|cis(?![a-z])", look, re.I) and re.search(r"gleason|in\s*situ|(?<![a-z])cis(?![a-z])|גליסון", flat, re.I):
        return True
    # a cover line "<head>: items" is mentioned by its head concept (export head_concept, CLAUDE.md rule 18 / check 21)
    if not bad:
        from export_review_data import head_concept  # noqa: PLC0415
        hw = head_concept(subj)
        if hw and (pdf.idx.find(hw, cover=True, win=14, no_neg=True) == page if page is not None else
                   pdf.idx.find(hw, cover=True, win=14, no_neg=True) is not None):
            return True
    # a generic exclusion holds its members; one sub-clause of the cited page holds the line (export line_status, CLAUDE.md rule 19)
    from core.matching.strict_words import abroad, clause_page  # noqa: PLC0415
    from export_review_data import _TRANSPLANT_ITEM, excl_family, exclusion_spans  # noqa: PLC0415
    body = pdf.body if page is None else [t if n == page else "" for n, t in enumerate(pdf.body, 1)]
    if bad and not carve and (excl_family(subj, [t for t in body if t]) or own is not None and excl_family(subj, own)):
        return True
    subs = [abroad(look)] + ([_TRANSPLANT_ITEM.sub(w, abroad(look)) for w in ("השתלה", "השתלת")] if bad and _TRANSPLANT_ITEM.search(look) else [])
    from export_review_data import bare_transplant  # noqa: PLC0415
    if bad and bare_transplant(look) and (clause_page(body, ["השתלת", "איברים"], exclusion_spans, "any")
                                          or any(clause_page(body, [w], exclusion_spans, "excl", min_words=1) for w in ("השתלה", "השתלת"))):
        return True
    for t in subs:
        dw = distinctive(t)
        if clause_page(body, dw, exclusion_spans, "any" if carve else "excl" if bad else "cover", min_words=1 if dw in (["השתלה"], ["השתלת"]) else 2):
            return True
    return _subjects_held(pdf, subj, page, bad and not carve, own, carve)


def _subjects_held(pdf: Pdf, line: str, page: int | None, bad: bool, own: list[str] | None = None, carve: bool = False) -> bool:
    """Medical subjects (core.matching.strict_words.SUBJECTS, client 2026-12-28): every subject the line names is on the page (a cover
    outside an exclusion section, an exclusion inside one or, for an exclusion-only disease, anywhere), or in its own answers."""
    from core.matching.strict_words import line_subjects, subject_held, subjects_page  # noqa: PLC0415
    from export_review_data import exclusion_spans  # noqa: PLC0415
    keys = line_subjects(line)
    if not keys:
        return False
    # every subject in the PDF; a cited page is the one that holds most of them (Direct 220/01: CLL p.2, MGUS p.3 -> p.2)
    pg = subjects_page(line, pdf.body, exclusion_spans, "any" if carve else "excl" if bad else "cover")
    if pg and (page is None or pg == page):
        return True
    return own is not None and all(subject_held(k, own) for k in keys)


def check3(r, docs, pdf_dir) -> list[tuple[int, str]]:
    """Every "נזכר / כלול בנוסח המלא" is backed by the column itself (_supported): the cited page of its PDF, else (no page) its PDF or
    one sentence of its own answers. "טיפולים פסיכולוגיים" is never held by "נוירופסיכולוגיות" or by "פגיעה פסיכולוגית" plus a "טיפול"
    elsewhere; "חוות דעת פתולוגית שנייה" never by a second opinion without the pathology word; a cover never by an exclusions section."""
    from export_review_data import _own_segments  # noqa: PLC0415
    out, seen = [], set()
    for v in r["views"]:
        for row in v["rows"]:
            if "g" in row or row["kind"] != "sub":
                continue
            for k, c in row["cells"].items():
                if k == "span" or not re.match(r"^(כלול / )?נזכר בנוסח המלא", c["t"]):
                    continue
                i = v["colDoc"].get(k)
                if i is None:
                    continue
                subj = subject(row, int(k))
                key = (i, row["label"], subj)
                if key in seen or not subj:
                    continue
                seen.add(key)
                pdf = pdf_of(docs, i, pdf_dir)
                if not pdf:
                    continue
                bad = bool(re.search(r"חריג|סייג", row["label"]))
                surg = docs[i]["cat"].startswith("health.surgeries")
                cover = not bad and not re.search(r"מקרים שבהם", row["label"])
                own = _own_segments(docs[i], "bad" if bad else "good")
                pgs = [p[1] for p in map(page_of, c["pages"]) if p]
                where = f"{view_name(v, docs)} \"{row['label']}\" {colname(v, k, docs)}"
                # A parallel's mention is of the selected appendix's line (column 1) when that column prints it; the selected column's
                # own mention may be of any parallel's wording of the line.
                c1 = row["cells"].get("1")
                subjs = ([c1["t"]] if k != "1" and c1 and not MARK.match(c1["t"]) else
                         [c2["t"] for k2, c2 in row["cells"].items() if k2 not in ("span", k) and not MARK.match(c2["t"])])
                if pgs:
                    carve = bool(re.search(r"מקרים שבהם", row["label"]))
                    if not any(_supported(pdf, x, pgs[0], cover and c["t"].startswith("כלול"), bad, surg, None, carve) for x in subjs):
                        out.append((v["no"], f"{where}: \"{c['t'][:24]}\" p.{pgs[0]} for \"{subj[:50]}\" - page {pgs[0]} does not hold it"
                                             + (" in a cover clause" if cover and c["t"].startswith("כלול") else "")))
                elif not any(_supported(pdf, x, None, False, bad, surg, own, bool(re.search(r"מקרים שבהם", row["label"]))) for x in subjs):
                    out.append((v["no"], f"{where}: \"{c['t'][:24]}\" for \"{subj[:50]}\" - neither its PDF nor one sentence of its answers holds it"))
    return out


CORE = {
    # also the lump sum for it (round 2, 2026-12-28: Phoenix 1541 "✗ אין" on "פיצוי חד פעמי בגין מחלה קשה או אירוע חמור")
    "health.critical_illness.general": re.compile(r"^(?:גילוי |אבחון )?(?:מחלה קשה|מחלות קשות)$|(?<!\S)(?:[בלו]?ה?)?מחל(?:ה|ות)\s+(?:ה)?קש(?:ה|ות)(?!\S)"),
    "health.critical_illness.cancer": re.compile(r"^(?:גילוי |אבחון )?(?:מחלת )?סרטן$|גילוי (?:מחלת )?סרטן|אבחון (?:מחלת )?סרטן"),
    "life.mortgage_life": re.compile(r"^(?:ה)?(?:פירעון|פרעון|סילוק|החזר)\s+(?:יתרת\s+)?(?:ה)?(?:הלוואה|הלוואת|משכנתא)(?!.*(?:עמלת|פיגור|ריבית|הפרש|עודף))"
                                     r"|^(?:ביטוח חיים|ביטוח פטירה)(?: למקרה (?:מוות|פטירה))?$|^(?:מוות|פטירה|מות המבוטח)(?: מכל סיבה)?$|^(?:תשלום |פיצוי )?(?:ב|ל)?מקרה (?:מוות|פטירה)(?: מכל סיבה)?$"),
}


def check4(r, docs, pdf_dir) -> list[tuple[int, str]]:
    out, seen = [], set()
    for v in r["views"]:
        for row in v["rows"]:
            if "g" in row or row["kind"] != "sub" or not re.search(r"מה מכוסה|אירועים|הרחב|סרטן מוקדם", row["label"]):
                continue
            for k, c in row["cells"].items():
                if k == "span" or not c["t"].startswith("✗ אין"):
                    continue
                i = v["colDoc"].get(k)
                if i is None:
                    continue
                subj = subject(row, int(k))
                if not subj:
                    continue
                where = f"{view_name(v, docs)} \"{row['label']}\" {colname(v, k, docs)}"
                core = CORE.get(docs[i]["cat"])
                if core and core.search(subj) and not re.search(r"נוסף|שני|חוזר|ילד|תאונ|מוקדם|in situ|מקומי|טרום", subj, re.I):
                    out.append((v["no"], f"{where}: \"✗ אין\" on the core cover \"{subj[:50]}\""))
                    continue
                key = (i, subj)
                if key in seen:
                    continue
                seen.add(key)
                pdf = pdf_of(docs, i, pdf_dir)
                if pdf and len(content_words(subj)) >= 2 and re.search(r"מה מכוסה|אירועים", row["label"]):
                    pg = pdf.find(subj, cover=True, win=8, need_all=True, no_neg=True)
                    if pg is not None:
                        out.append((v["no"], f"{where}: \"✗ אין\" on \"{subj[:50]}\" - its PDF prints it in a cover clause, p.{pg}"))
    return out


_ANCILLARY = re.compile(r"חוות דעת|פתולוג|בדיק(?:ות|ה) סקר|סקר|ליווי|ניהול מקרה|התייעצ|פסיכולוג|חקר רפואי|טיפול(?:ים)? פסיכו|מפגש|רפואה משלימה|ייעוץ|אבחון מהיר|בדיקות"
                        r"|תרופ(?:ות|ה)\s+(?:ש)?(?:אינ(?:ן|ה)|לא|מחוץ)\s*(?:כלול\S*\s+)?(?:ב|ל)?(?:ה)?סל|למרשם")
_DED_NONE = re.compile(r"^(?:✓ )?(?:אין|ללא|לא קיימת|לא קיים|0 ₪)")


_ANC_ONLY = re.compile(r"(?:ב|ל)?כיסויים\s+(?:ה)?נוספים\s+בלבד|(?<![א-ת])רק\s+(?:ב|ל)(?:חוות|בדיק|שירות|טיפול|ליווי|התייעצ|ייעוץ|כיסויים)")


def ancillary_doc(d: dict) -> bool:
    """The appendix's own deductible answer puts the deductible only on ancillary services (independent of the export's d.dedAnc)."""
    a = d["qa"].get("base.deductible_exists") or [None, ""]
    t = a[1] or ""
    if not t or re.match(r"\s*(?:לא\s+קיימת|אין|ללא)\s+השתתפות", t) or d["cat"].startswith("health.surgeries"):
        return False
    if _ANC_ONLY.search(t):
        return True
    # a date is no segment: "400 ₪ לביצוע בדיקות סקר (לפי המדד הידוע ב-15.12.2018)" (#33 Migdal 2150 §5 p.4)
    segs = [x for x in re.split(r"[;\n]\s*|(?<!\d)\.(?!\d)\s*|,\s*(?=\D)", t) if re.search(r"\d", x)]
    segs = [x for x in segs if not re.match(r"\s*(?:למעט|אין|ללא|לא\s)", x)]
    return bool(segs) and all(_ANCILLARY.search(x) for x in segs)


def check5(r, docs, pdf_dir) -> list[tuple[int, str]]:
    """Client, 2026-12-27: whenever a deductible row compares "אין" with a deductible on an ancillary / optional service only, NEITHER
    cell is green (no green frame, no green / red point, no lead figure)."""
    out = []
    anc_docs = {i for i, d in enumerate(docs) if ancillary_doc(d)}
    for i in anc_docs:
        if not docs[i].get("dedAnc"):
            out.append((i, f"{docs[i]['co']} {docs[i]['num']}: deductible only on ancillary services but no d.dedAnc"))
    for v in r["views"]:
        shown = {int(k): i for k, i in v["colDoc"].items() if i is not None}
        for row in v["rows"]:
            if "g" in row or not re.search(r"השתתפות", row["label"]) or re.search(r"החזר|שב.ן", row["label"]):
                continue
            cells = {k: c for k, c in row["cells"].items() if k != "span"}
            anc = [k for k, c in cells.items() if shown.get(int(k)) in anc_docs or _ANC_ONLY.search(c["t"])
                   or (not _DED_NONE.search(c["t"]) and not MARK.match(c["t"])
                       and (items := [x for x in re.split(r"\s*⁞\s*|;\s*", c["t"]) if re.search(r"\d|השתתפות", x)])
                       and all(_ANCILLARY.search(x) or re.search(r"^תקרה", x) for x in items))]
            anc += [k for k, i in shown.items() if i in anc_docs and str(k) not in anc]
            if not anc:
                continue
            for k, c in cells.items():
                if c["adv"] or c["plus"] or c["lead"] or c["minus"]:
                    out.append((v["no"], f"{view_name(v, docs)} \"{row['label']}\" {colname(v, k, docs)}: green / marked \"{c['t'][:30]}\" on a deductible row "
                                         f"with an ancillary-only deductible ({', '.join(colname(v, x, docs) for x in anc[:2])})"))
    return out


def check6(r, docs, pdf_dir) -> list[tuple[int, str]]:
    from check_review_regressions import tier_fields  # noqa: PLC0415
    out = [(-1, x) for x in tier_fields({"docs": docs}, pdf_dir)]
    fam = lambda t: (t or "").split(" עם ")[0]  # noqa: E731
    for i, d in enumerate(docs):
        if not d["cat"].startswith("health.surgeries"):
            continue
        t = d.get("tier") or ""
        if not t:
            out.append((i, f"{d['co']} {d['num']}: surgery appendix without a tier tag"))
            continue
        pdf = pdf_of(docs, i, pdf_dir)
        if pdf:
            shaban = r'(?:שב["״”]?ן|שירותי בריאות נוספים|תכנית (?:ה)?שירותים הנוספים|תוכנית (?:ה)?שירותים הנוספים)'
            duty = re.search(r'(?:חובת|לאחר|טרם|לפני|בכפוף ל|מותנה ב)\s*(?:ה)?(?:מיצוי|מימוש|פניה|פנייה|הגשת)[^.]{0,80}' + shaban
                             + r'|מעבר\s+ל(?:ה)?(?:זכאות|זכויות|כיסוי|השתתפות|מה ש)[^.]{0,60}' + shaban + r'|משלים\s+' + shaban
                             + r'|מחייב\s+פני(?:י)?ה\s+לקופ', pdf.both)
            if t.startswith("משלים") and not duty:
                out.append((i, f"{d['co']} {d['num']}: tier [{t}] but its PDF states no duty to use the HMO plan (שב\"ן) first"))
    for v in r["views"]:
        if len(v["cos"]) < 2:
            continue
        d = docs[v["i"]]
        if not d["cat"].startswith("health.surgeries") or not d.get("tier"):
            continue
        for k, i in v["colDoc"].items():
            if k == "1" or i is None or v["colSt"].get(k) == "dropped":
                continue
            c = docs[i]
            same_co = [x for x in docs if x["coId"] == c["coId"] and x["cat"] == d["cat"] and not x.get("ref")]
            if c.get("tier") == d["tier"]:
                continue
            if any(x.get("tier") == d["tier"] for x in same_co):
                out.append((v["no"], f"{view_name(v, docs)}: {c['co']} {c['num']} [{c.get('tier')}] shown though {c['co']} has a [{d['tier']}] appendix"))
            elif fam(c.get("tier")) != fam(d["tier"]) and any(fam(x.get("tier")) == fam(d["tier"]) for x in same_co):
                out.append((v["no"], f"{view_name(v, docs)}: {c['co']} {c['num']} [{c.get('tier')}] shown though {c['co']} has a same-family appendix"))
    return out


_CAP_LABEL = re.compile(r"תקר|מקסימ|מרבי|מירבי")
_RESTRICT = re.compile(r"(?<![א-ת])רק (?:אחרי|לאחר|אם|כאשר|במקרה)|ובלבד ש|בתנאי ש|מוגבל(?:ת)? ל")
_PROC = re.compile(r"מסמכ|הודעה על (?:קרות )?מקרה|הודעה למבטח|סודיות|חובת (?:ה)?גילוי|ויתור על סודיות|בהתאם לתנאים,? (?:ל)?סייגים|הנחיות (?:ה)?צבא|ביטול (?:ה)?פוליסה|אפשרות (?:ל)?ביטול|כלל(?:י)? (?:ה)?ספירה|הגשת (?:ה)?תביעה|טופס|זכות (?:ל)?ביטול")


def check7(r, docs, pdf_dir) -> list[tuple[int, str]]:
    out = []
    for v in r["views"]:
        for row in v["rows"]:
            if "g" in row:
                continue
            cells = {k: c for k, c in row["cells"].items() if k != "span"}
            where = f"{view_name(v, docs)} \"{row['label']}\""
            for k, c in cells.items():
                if not c["adv"]:
                    continue
                t = c["t"]
                if not t or re.fullmatch(r"[—\-\s]*", t):
                    out.append((v["no"], f"{where} {colname(v, k, docs)}: empty green cell"))
                    continue
                if _CAP_LABEL.search(row["label"]):
                    out.append((v["no"], f"{where} {colname(v, k, docs)}: green on a cap / maximum"))
                if _RESTRICT.search(t) and row["kind"] == "sub" and not t.startswith("✓"):
                    out.append((v["no"], f"{where} {colname(v, k, docs)}: green on a restriction \"{t[:50]}\""))
                if _PROC.search(t if row["kind"] == "sub" else row["label"]) and not t.startswith("✓"):
                    out.append((v["no"], f"{where} {colname(v, k, docs)}: green on a procedural clause \"{t[:50]}\""))
                if row["kind"] == "sub" and t.startswith("✓ אין"):
                    twins = [k2 for k2, c2 in cells.items() if k2 not in (k, "1") and c2["t"] == t]
                    if twins:
                        out.append((v["no"], f"{where} {colname(v, k, docs)}: green \"{t}\" on \"{subject(row)[:40]}\" shared by {', '.join(colname(v, x, docs) for x in twins)}"))
                f0 = figs(t)
                if f0 and row["kind"] != "sub":
                    for k2, c2 in cells.items():
                        # a parallel's green is against the selected appendix; the selected one's against every parallel
                        if k2 != k and (k == "1" or k2 == "1") and not MARK.match(c2["t"]) and same_figs(figs(c2["t"]), f0):
                            out.append((v["no"], f"{where} {colname(v, k, docs)}: green on the same figures as {colname(v, k2, docs)} ({', '.join(sorted(f0))})"))
                            break
                if row["kind"] == "sub" and not t.startswith("✓"):
                    for k2, c2 in cells.items():
                        # against the selected appendix only: two parallels both holding a cover column 1 lacks are both better
                        if k2 != k and (k == "1" or k2 == "1") and re.sub(r"\W+", "", c2["t"]) == re.sub(r"\W+", "", t):
                            out.append((v["no"], f"{where} {colname(v, k, docs)}: green on a line {colname(v, k2, docs)} has in the same words"))
                            break
    return out


_NOT_BASE = re.compile(r"שני|שלישי|נוסף|נוספ|בין|אחרי|לאחר|חוזר|סרטן|קבוצה|\(לא|ילד|הריון|לידה|תאונה|מחלה קשה|מקרה ה?ביטוח (?:ה)?(?:שני|נוסף)")


def base_period(t: str) -> set[str]:
    """The base period(s) of a core period cell: its items that are not about a second event / a disease group / a child."""
    out = set()
    for item in re.split(r"\s*⁞\s*", t or ""):
        if not _NOT_BASE.search(item.split(":")[0] if ":" in item else item):
            out |= figs(item, "d")
    return out


_PERIOD_ROW = {"תקופת אכשרה": r"אכשר", "תקופת המתנה": r"המתנ", "תקופת הישרדות": r"הישרד"}


def check8(r, docs, pdf_dir) -> list[tuple[int, str]]:
    out = []
    for v in r["views"]:
        core = {row["label"]: row for row in v["rows"] if "g" not in row and row["sec"] == "פרמטרים מרכזיים"}
        pts = [row for row in v["rows"] if "g" not in row and row["sec"] == "סיכום ההשוואה: נקודה מול נקודה"]
        for lab, rx in _PERIOD_ROW.items():
            crow = core.get(lab)
            if not crow:
                continue
            for prow in pts:
                if not re.search(rx, prow["label"]):
                    continue
                for k, pc in prow["cells"].items():
                    cc = crow["cells"].get(k)
                    if k == "span" or not cc or MARK.match(cc["t"]):
                        continue
                    fc, fp = base_period(cc["t"]), figs(pc["t"], "d")
                    if pc["t"] == "זהה":
                        base = crow["cells"].get("1")
                        bf = base_period(base["t"]) if base else set()
                        if bf and fc and not same_figs(bf, fc):
                            out.append((v["no"], f"{view_name(v, docs)} \"{prow['label']}\" {colname(v, k, docs)}: \"זהה\" though {lab} is {', '.join(sorted(fc))} vs {', '.join(sorted(bf))}"))
                        continue
                    miss = {x for x in fc if not fig_in(x, fp)}
                    if fp and miss:
                        out.append((v["no"], f"{view_name(v, docs)} \"{prow['label']}\" {colname(v, k, docs)}: point shows {', '.join(sorted(fp))} but drops the base {', '.join(sorted(miss))} of \"{lab}\" ({cc['t'][:60]})"))
        crow = core.get("תקרות")
        if crow:
            for k, c in crow["cells"].items():
                for item in re.split(r"\s*⁞\s*|(?<=[.;])\s+", c["t"]):
                    if partial_rate(item) and re.search(r"סרטן|מוקדם|פיצוי חלקי|שיעור|מסכום הביטוח|צנתור|מפרק|סכרת|סוכרת|מצב", item):
                        out.append((v["no"], f"{view_name(v, docs)} \"תקרות\" {colname(v, k, docs)}: partial-payout rate \"{item[:50]}\" shown as a cap"))
    return out


def partial_rate(item: str) -> bool:
    """A rate of the sum insured paid on a lesser event: a % not after עד / של / תקרה, not 100%."""
    for m in re.finditer(r"(?<![\d.])(\d+(?:\.\d+)?)\s*%", item):
        if m.group(1) == "100" or re.search(r"(?:עד|של|תקרה|תקרת|לתקרה)\s*$", item[:m.start()]):
            continue
        return True
    return False


def check9(r, docs, pdf_dir) -> list[tuple[int, str]]:
    from core.questions.evidence_page import toc_pages  # noqa: PLC0415
    out = []
    toc = {}
    lines = LINES
    for i, d in enumerate(docs):
        if d.get("replacedPdf"):  # the full-text PDF is there and d.pg is its page count; its old answers are hidden (see pdf_of)
            path = pdf_dir / Path(d["pdf"]).name
            if not path.exists():
                out.append((i, f"{d['co']} {d['num']}: PDF {d['pdf']} missing"))
            elif d.get("pg") != Pdf(path).n:
                out.append((i, f"{d['co']} {d['num']}: d.pg {d.get('pg')} but the PDF has {Pdf(path).n} pages"))
            continue
        pdf = pdf_of(docs, i, pdf_dir)
        if not pdf:
            out.append((i, f"{d['co']} {d['num']}: PDF {d['pdf']} missing"))
            continue
        toc[i] = toc_pages(pdf.pages)
        if d.get("pg") and d["pg"] != pdf.n:
            out.append((i, f"{d['co']} {d['num']}: d.pg {d['pg']} but the PDF has {pdf.n} pages"))
        for q, a in d["qa"].items():
            for pg in [a[3], *(a[4] if len(a) > 4 and isinstance(a[4], list) else [])]:
                if not isinstance(pg, int) or a[0] not in ("FOUND", "AMBIGUOUS"):
                    continue
                if pg < 1 or pg > pdf.n:
                    out.append((i, f"{d['co']} {d['num']} {q}: cites page {pg} of {pdf.n}"))
                elif pg in toc[i]:
                    out.append((i, f"{d['co']} {d['num']} {q}: cites page {pg}, a Table of Contents page"))
        for key in ("ft", "fm"):
            for q, m in (d.get(key) or {}).items():
                for p, pg in m.items():
                    p = lines[int(p)] if lines else p
                    if pg and (pg > pdf.n or pg in toc[i]):
                        out.append((i, f"{d['co']} {d['num']} {key} {q} \"{p[:30]}\": page {pg} {'TOC' if pg in toc[i] else 'out of range'}"))
        # "מה מכוסה" / "סוג תגמול" cite the policy clause, not a disclosure summary, when the appendix's own clause answers cite one
        from core.questions.evidence_page import disclosure_pages, off_disclosure_page  # noqa: PLC0415
        from export_review_data import _CLAUSE_CITED  # noqa: PLC0415
        disc = disclosure_pages(pdf.pages)
        for q, anchors_q in _CLAUSE_CITED.items():
            a = d["qa"].get(q)
            if not a or a[0] not in ("FOUND", "AMBIGUOUS") or a[3] not in disc or d.get("partial"):
                continue
            anchors = [(d["qa"].get(x) or [None] * 4)[3] for x in anchors_q if (d["qa"].get(x) or ["NOT_FOUND"])[0] in ("FOUND", "AMBIGUOUS")]
            alt = off_disclosure_page(anchors, pdf.pages)
            if alt:
                out.append((i, f"{d['co']} {d['num']} {q}: cites p.{a[3]}, a disclosure summary (גילוי נאות) - the policy clause is p.{alt}"))
        # ...nor the term questions (deductible, qualifying / waiting / survival period): their own clause page (client, 2026-12-28, #33)
        from core.questions.evidence_page import TERM_QUESTIONS, clause_page  # noqa: PLC0415
        for q in TERM_QUESTIONS:
            a = d["qa"].get(q)
            if not a or a[0] not in ("FOUND", "AMBIGUOUS") or a[3] not in disc or d.get("partial"):
                continue
            alt = clause_page(q, a[1], pdf.pages)
            if alt:
                out.append((i, f"{d['co']} {d['num']} {q}: cites p.{a[3]}, a disclosure summary (גילוי נאות) - the policy clause is p.{alt}"))
    by_pdf = {d["pdf"]: i for i, d in enumerate(docs)}
    for v in r["views"]:
        for href in set(v["links"]):
            p = page_of(href)
            if not p or p[0] not in by_pdf:
                continue
            i = by_pdf[p[0]]
            n = _PDFS[i].n if _PDFS.get(i) else None
            if n and p[1] > n:
                out.append((v["no"], f"{view_name(v, docs)}: link {href} past the PDF ({n} pages)"))
            elif p[1] in toc.get(i, set()):
                out.append((v["no"], f"{view_name(v, docs)}: link {href} on a Table of Contents page"))
    return out


DISEASES = {
    "סרטן": r"(?<![א-ת])[ובלה]?סרטן|גידול ממאיר",
    "אוטם שריר הלב": r"אוטם[^.]{0,20}(?:שריר )?(?:ה)?לב|התקף לב",
    "שבץ מוחי": r"שבץ|אירוע מוחי",
    "ניתוח מעקפים": r"מעקפ",
    "ניתוח מסתמי לב": r"מסתמ",
    "ניתוח אבי העורקים": r"אבי העורקים|אאורטה",
    "אי ספיקת כליות": r"(?:אי[- ])?ספיקת כליות|כשל כלייתי",
    "השתלת איברים": r"השתלת (?:איבר|איברים|לב|כבד|ריאה|כליה)",
    "השתלת מח עצם": r"מח(?: |-)?(?:ה)?עצם|מוח עצמות|מח עצמות",
    "טרשת נפוצה": r"טרשת נפוצה",
    "פרקינסון": r"פרקינסון",
    "תשישות נפש": r"תשישות (?:ה)?נפש|אלצהיימר|דמנציה",
    "ALS": r"ALS|טרשת אמיוטרופית|ניוון שרירים(?:\s+מסוג)?\s+ALS|ניוון שרירים(?!\s+(?:על\s*פי|עלפי|מסוג)?\s*(?:LIMB|BECKER|DUCHENNE))",
    "ניוון שרירים Limb Girdle / Becker Duchenne": r"(?i:LIMB\s*GIRDLE|BECKER|DUCHENNE|דושן|בקר\s+דושן)",
    "שיתוק": r"שיתוק|פרפלגיה|קוודריפלגיה|המיפלגיה",
    "עיוורון": r"עיוורון|עוורון",
    "חירשות": r"חירשות|חרשות|אובדן שמיעה",
    "אובדן דיבור": r"(?:אובדן|איבוד) (?:כושר )?(?:ה)?דיבור|אילמות",
    "כוויות קשות": r"כוויות",
    "תרדמת": r"תרדמת|קומה(?![א-ת])",
    "איבוד גפיים": r"(?:איבוד|אובדן|קטיעת) (?:של )?(?:שתי )?גפיים",
    "מחלת כבד סופנית": r"(?:מחלת|אי[- ]ספיקת) כבד",
    "מחלת ריאות": r"(?:מחלת|אי[- ]ספיקת) ריאות|ריאות חסימתית",
    "אנמיה אפלסטית": r"אנמיה אפלסטית",
    "דלקת קרום המוח": r"קרום (?:ה)?מוח|מנינגיטיס",
    "דלקת מוח": r"דלקת (?:ה)?מוח(?! עצם)|אנצפליטיס",
    "גידול שפיר במוח": r"גידול שפיר",
    "קרדיומיופטיה": r"קרדיומיופטיה",
    "יתר לחץ דם ריאתי": r"לחץ דם ריאתי",
    "פוליו": r"פוליו|שיתוק ילדים",
    "צפדת": r"צפדת|טטנוס",
    "זאבת": r"זאבת|לופוס",
    "סוכרת נעורים": r"סוכרת נעורים|סכרת נעורים|סוכרת מסוג 1",
    "עמילואידוזיס": r"עמילואידוזיס",
    "פגיעה מוחית": r"פגיעה מוחית|חבלת ראש",
    "צנתור": r"צנתור",
    "מפרצת": r"מפרצת",
    "HIV": r"HIV|איידס(?! )",
}
_LIST_QS = ("critical_illness.full_event_list", "base.covered_events", "base.covered_scope", "base.insured_event")
# A disease the PDF lists under a partial payment (#19 Hachshara 178 §2.1.4 "מפרצת מוחית", 20% up to 50,000 ₪) is listed there.
_LIST_QS += ("critical_illness.partial_states_covered", "critical_illness.partial_payment_cap", "base.extensions_exist")


_ITEM_LINE = re.compile(r"^\s*(?:\(?[א-י\d]{1,2}(?:\.\d{1,2}){0,3}[.)]?\s+|[•●▪\-–]\s*)(.{3,90})$")


def numbered_diseases(pdf: Pdf) -> dict[str, int]:
    """The lexicon diseases that open a numbered / bulleted line of the PDF outside its exclusion sections, with their page."""
    from export_review_data import exclusion_spans  # noqa: PLC0415
    found: dict[str, int] = {}
    for n, text in enumerate(pdf.pages, 1):
        spans = exclusion_spans(text)
        off = 0
        for line in text.split("\n"):
            st = off
            off += len(line) + 1
            m = _ITEM_LINE.match(line)
            if not m or any(a <= st < b for a, b in spans):
                continue
            head = " ".join(m.group(1).split()[:4])
            for k, rx in DISEASES.items():
                if k not in found and re.match(r"^(?:ה)?(?:מחלת\s+)?(?:" + rx + ")", head):
                    found[k] = n
    return found


def check10(r, docs, pdf_dir) -> list[tuple[int, str]]:
    out = []
    for i, d in enumerate(docs):
        if d["cat"] != "health.critical_illness.general" or d.get("ref"):
            continue
        pdf = pdf_of(docs, i, pdf_dir)
        if not pdf:
            continue
        own = " ".join([(d["qa"].get(q) or [None, ""])[1] or "" for q in _LIST_QS]
                       + [p for q in _LIST_QS for p in (((d.get("qs") or {}).get(q) or {}).get("pts") or [])])
        listed = numbered_diseases(pdf)
        missing = [f"{k} (p.{pg})" for k, pg in listed.items() if not re.search(DISEASES[k], own)]
        if missing and not d.get("partial"):
            out.append((i, f"{d['co']} {d['num']}: its PDF lists {len(listed)} lexicon diseases; the extracted list drops {', '.join(missing)}"))
        # the covered-events summary ("אירועים מכוסים") matches the full list: every lexicon disease of the full list is in it too
        full_q = ((d.get("qs") or {}).get("critical_illness.full_event_list") or {}).get("pts") or []
        cov_q = ((d.get("qs") or {}).get("base.covered_events") or {}).get("pts") or []
        if len(full_q) >= 8 and len(cov_q) >= 8:
            cov_t = " ".join(cov_q)
            lost = [k for k, rx in DISEASES.items() if re.search(rx, " ".join(full_q)) and not re.search(rx, cov_t)]
            if lost:
                out.append((i, f"{d['co']} {d['num']}: \"אירועים מכוסים\" summary drops {', '.join(lost)} of its full disease list"))
        items = [p for q in ("critical_illness.full_event_list", "base.covered_events") for p in (((d.get("qs") or {}).get(q) or {}).get("pts") or [])]
        for p in items:
            ws = [w for w in content_words(re.sub(r"\([^)]*\)", "", p)) if len(w) >= 4 and not re.match(r"[a-z]", w)]
            if ws and not any(pdf.positions(w) for w in ws):
                out.append((i, f"{d['co']} {d['num']}: listed disease \"{p[:50]}\" - no word of it in its PDF (garbled?)"))
    return out


# ---------------------------------------------------------------- checks 11-14 (client, 2026-12-27, #29 / #34)
def _excl_families():
    from export_review_data import EXCL_FAMILIES  # noqa: PLC0415
    return {k: re.compile(v) for k, v in EXCL_FAMILIES.items()}


def _pdf_excl_text(pdf: Pdf) -> str:
    from export_review_data import exclusion_section_text  # noqa: PLC0415
    t = exclusion_section_text(pdf.pages)
    return t + " " + t[::-1]


def check11(r, docs, pdf_dir) -> list[tuple[int, str]]:
    """No "✓ אין חריג כזה" opposite an exclusion whose family (suicide, drugs, nuclear / unconventional weapons, war, crime, military) the
    column's own PDF prints in its exclusions - #29 Direct 216/02 §11.4.3 p.15 "חומר גרעיני מלחמתי" against Menorah 903's "נשק לא
    קונבנציונלי"."""
    fam, out, seen = _excl_families(), [], set()
    for v in r["views"]:
        for row in v["rows"]:
            if "g" in row or row["kind"] != "sub" or not re.search(r"חריג|סייג", row["label"]):
                continue
            for k, c in row["cells"].items():
                if k == "span" or not c["t"].startswith("✓ אין"):
                    continue
                i = v["colDoc"].get(k)
                subj = subject(row, int(k))
                if i is None or not subj or (v["no"], i, subj) in seen:
                    continue
                seen.add((v["no"], i, subj))
                pdf = pdf_of(docs, i, pdf_dir)
                if not pdf:
                    continue
                ex = _pdf_excl_text(pdf)
                hit = [f for f, rx in fam.items() if rx.search(subj) and rx.search(ex)]
                if hit:
                    m = fam[hit[0]].search(ex)
                    out.append((v["no"], f"{view_name(v, docs)} \"{row['label']}\" {colname(v, k, docs)}: \"✓ אין חריג כזה\" on \"{subj[:50]}\" - its PDF excludes "
                                         f"{hit[0]} (\"{ex[max(0, m.start() - 20):m.end() + 25].strip()}\")"))
    return out


_UNLIM = re.compile(r"(?:ללא|בלי)\s+הגבל(?:ת|ה)\s+(?:ב)?זמן|אינו\s+מוגבל\s+(?:ל|ב)?(?:תקופה|זמן)")
_PRE = re.compile(r"מצב(?:\s+ה?רפואי|\s+(?:ה)?בריאות)?\s+(?:ה)?(?:קודם|קיים)|preexist|congenital|מלידה")


def check12(r, docs, pdf_dir) -> list[tuple[int, str]]:
    """Never "ללא הגבלת זמן" for a pre-existing condition exclusion of an appendix whose PDF states no duration of its own (it defers to the
    General Terms / regulations) - #34 Migdal 2146 "קיים חריג ללא הגבלת זמן" (§5: "סעיף 20 ... המופיע בתנאים הכלליים")."""
    from core.questions.validation import preexisting_duration_unstated  # noqa: PLC0415
    out, unstated = [], {}

    def bad(i: int) -> bool:
        if i not in unstated:
            pdf = pdf_of(docs, i, pdf_dir)
            unstated[i] = bool(pdf and preexisting_duration_unstated("\n".join(pdf.pages)))
        return unstated[i]

    def claim(t: str, about: bool) -> bool:
        return any(_UNLIM.search(seg) and (about or _PRE.search(seg)) for seg in re.split(r"[.;⁞\n]", t or ""))

    for i, d in enumerate(docs):
        q = "base.congenital_preexisting_exclusions"
        ts = [(d["qa"].get(q) or [None, ""])[1] or ""] + list(((d.get("qs") or {}).get(q) or {}).get("pts") or [])
        if any(claim(t, True) for t in ts) and bad(i):
            out.append((i, f"{d['co']} {d['num']}: pre-existing condition \"ללא הגבלת זמן\" - its PDF states no duration (General Terms)"))
    for o in PAIRS:
        for side, i in (("a", o["f"]), ("b", o["t"])):
            ts = [(x.get("document_" + side), _PRE.search(x.get("topic") or "")) for x in o.get("diffs") or []]
            ts += [(p, _PRE.search(x.get("topic") or "")) for x in o.get("diffs") or [] for p in ((x.get(side + "s") or {}).get("pts") or [])]
            ts += [(pt.get(side), _PRE.search(pt.get("t") or "")) for pt in o.get("sp") or []]
            if any(claim(t, bool(about)) for t, about in ts) and bad(i):
                out.append((i, f"{docs[i]['co']} {docs[i]['num']} pair {o['f']}-{o['t']}: pre-existing \"ללא הגבלת זמן\" - its PDF states no duration"))
        for t in [o.get("r") or "", *((o.get("rs") or {}).get("pts") or [])]:
            for seg in re.split(r"[.;⁞\n]", t):
                if claim(seg, False):
                    who = [i for i in (o["f"], o["t"]) if docs[i]["co"] in seg] or [o["f"], o["t"]]
                    if all(bad(i) for i in who):
                        out.append((who[0], f"pair {o['f']}-{o['t']} summary: \"{seg.strip()[:70]}\" - no duration in the PDF"))
    for v in r["views"]:
        for row in v["rows"]:
            if "g" in row or not re.search(r"מצב רפואי קודם|מלידה", row["label"]):
                continue
            for k, c in row["cells"].items():
                i = v["colDoc"].get(k) if k != "span" else None
                if i is not None and claim(c["t"], True) and bad(i):
                    out.append((v["no"], f"{view_name(v, docs)} \"{row['label']}\" {colname(v, k, docs)}: \"{c['t'][:60]}\" - its PDF states no duration"))
    return out


_ALIGN_FILLER = re.compile(r"^[והבלמש]?(?:מסוי(?:י)?מ(?:ים|ות|ת)?|מוחרג(?:ים|ות|ת)?|חריג(?:ים)?|סייג(?:ים)?|מכוס(?:ה|ים|ות)|אחר(?:ים|ות|ת)?|נוספ(?:ים|ות)"
                           r"|שונ(?:ים|ות)|כגון|וכו|מקרים|מצבים|עקב|בשל|כתוצאה|הנובע(?:ים|ות)?|כלשהו|כלשהי|מקרה|ביטוח|המבוטח|פוליסה|נספח|נספחים|פירוט|מפורט)$")
# The page's one-key spellings (review.html SYN, CONCEPT): two items on one line share a topic by one of these too.
_TOPIC_KEYS = [r"מוות|מות|פטיר|נפטר", r"התאבד|עצמית|דעת", r"תאונ", r"סמים|סם|שכרות|אלכוהול|משכר", r"מלחמ|צבא|איבה|טרור|חבלנ|ביטח|בטחו|משטר",
               r"פליל|פשע|עביר", r"סוכרת|סכרת", r"גרעינ|קרינה|רדיואקטיב|ביקוע|היתוך|קונבנציונ", r"פרעות|מהומ|התפרע|מרד|מהפכה|התקוממ",
               r"in.?situ|\bcis\b|\bcin\d?\b|טרום|מוקדם|מקומי|צוואר ה?רחם", r"שב.ן|קופ(?:ת|ות) חולים", r"הסדר|ספק|נותן שירות", r"תקר|מחירון", r"מרמה|הונאה", r"טיס|טייס|תעופ|צניח|רחיפ|דאיי", r"ספורט|אתגרי|תחביב", r"הריון|לידה|פוריות|עקרות",
               r"קוסמטי|אסתטי|יופי", r"HIV|איידס|AIDS|הרפס"]


def _topic_words(t: str) -> list[str]:
    return [w for w in content_words(t) if not _ALIGN_FILLER.match(w)]


def _share_topic(a: str, b: str) -> bool:
    A, B = _topic_words(a), _topic_words(b)
    if not A or not B:
        return True
    if any(compat(x, y) for w in A for x in word_stems(w) for v in B for y in word_stems(v)):
        return True
    return any(re.search(k, a, re.I) and re.search(k, b, re.I) for k in _TOPIC_KEYS)


def check13(r, docs, pdf_dir) -> list[tuple[int, str]]:
    """Two exclusion items on one line share a topic word (not a qualifier: "מסוימות", "מוחרגות", "אחרים"), or one of the page's one-key
    spellings (suicide, drugs, war ...): #34 Migdal 2146 "טיסות מסוימות" sat opposite Ayalon's "מחלות עור מסוימות מוחרגות"."""
    out, seen = [], set()
    for v in r["views"]:
        for row in v["rows"]:
            if "g" in row or row["kind"] != "sub" or not re.search(r"חריג|סייג", row["label"]):
                continue
            pts = {k: c["t"] for k, c in row["cells"].items() if k != "span" and not MARK.match(c["t"])
                   and not re.match(r"^(?:מתוך|לא נמצא|לא הושווה|אין חריג|אין התייחסות)", c["t"])}
            # the page lines up each parallel with the selected appendix's item (column 1)
            if "1" not in pts:
                continue
            x = pts["1"]
            for k, y in pts.items():
                if k == "1" or (x, y) in seen or _share_topic(x, y):
                    continue
                seen.add((x, y))
                out.append((v["no"], f"{view_name(v, docs)} \"{row['label']}\": \"{x[:40]}\" ({colname(v, '1', docs)}) aligned with \"{y[:40]}\" "
                                     f"({colname(v, k, docs)}) - no shared topic"))
    return out


def check14(r, docs, pdf_dir) -> list[tuple[int, str]]:
    """An appendix's extracted exclusions name every major exclusion family its PDF prints in its own exclusions (#34 Migdal 2146 §5.9
    p.14 "ניסיון התאבדות" was missing)."""
    from export_review_data import EXCL_QUESTIONS  # noqa: PLC0415
    fam, out = _excl_families(), []
    for i, d in enumerate(docs):
        a = d["qa"].get("base.exclusions")
        if not a or a[0] not in ("FOUND", "AMBIGUOUS") or not a[1]:
            continue
        pdf = pdf_of(docs, i, pdf_dir)
        if not pdf:
            continue
        ex = _pdf_excl_text(pdf) + " " + re.sub(r"\s+", " ", a[2] or "")
        own = " ".join([(d["qa"].get(q) or [0, ""])[1] or "" for q in EXCL_QUESTIONS]
                       + [p for q in EXCL_QUESTIONS for p in (((d.get("qs") or {}).get(q) or {}).get("pts") or [])])
        pts = " ".join(((d.get("qs") or {}).get("base.exclusions") or {}).get("pts") or [])
        for f, rx in fam.items():
            if rx.search(ex) and not rx.search(own):
                out.append((i, f"{d['co']} {d['num']}: its PDF excludes {f} (\"{rx.search(ex).group(0)}\") but no exclusion answer names it"))
            elif rx.search(ex) and pts and rx.search(a[1]) and not rx.search(pts) and not any(
                    rx.search(" ".join(((d.get("qs") or {}).get(q) or {}).get("pts") or [])) for q in EXCL_QUESTIONS):
                out.append((i, f"{d['co']} {d['num']}: {f} is in the exclusions answer but in none of the short points"))
    return out


_LIST_ROW = re.compile(r"מה מכוסה|אירועים|הרחב|סרטן מוקדם|מקרים שבהם|חריג|סייג")


def check15(r, docs, pdf_dir) -> list[tuple[int, str]]:
    """"לא מפורט בנספח" only where the appendix really does not name the line (client, 2026-12-28, #33 Migdal 2150 / #3 Ayalon 529): never
    when its PDF holds the line's words together (a cover in a cover clause), names every medical subject of it in another spelling
    or wording (leukemia / lymphoma / Hodgkin in the cancer definition, "CARCINOMA IN SITU של סרטן שד", CIN3, "C.L.L", thyroid), or
    one sentence of its own summary / profile does."""
    from core.matching.strict_words import distinctive, segments_hold  # noqa: PLC0415
    from core.questions.validation import claims_deduction  # noqa: PLC0415
    from export_review_data import (_DEDUCT_TAIL, _EXCEPT_TAIL, _FINAL, _LAYER_ITEM, _ONE_WORD_MIN, _concept, _own_segments,  # noqa: PLC0415
                                    _synonyms)
    out, seen = [], set()
    for v in r["views"]:
        for row in v["rows"]:
            if "g" in row or row["kind"] != "sub" or not _LIST_ROW.search(row["label"]):
                continue
            for k, c in row["cells"].items():
                if k == "span" or not re.match(r"^\??\s*לא מפורט בנספח", c["t"]):
                    continue
                i = v["colDoc"].get(k)
                line = subject(row, int(k))
                if i is None or not line or (i, line) in seen:
                    continue
                seen.add((i, line))
                carve = bool(re.search(r"מקרים שבהם", row["label"]))  # base.exceptions_to_exceptions: a cover list, searched anywhere
                bad = bool(re.search(r"חריג|סייג", row["label"])) and not carve
                d = docs[i]
                if not bad and not d.get("deducts", True) and claims_deduction(line):
                    continue  # a deduction the PDF never states stays neutral (#3 Migdal 2150)
                if _LAYER_ITEM.search(line):
                    continue  # a line that names the SHABAN layer is no item: neutral by rule 9 (export line_status)
                pdf = pdf_of(docs, i, pdf_dir)
                if not pdf:
                    continue
                own = _own_segments(d, "bad" if bad else "good")
                look = (_EXCEPT_TAIL.sub("", line) if bad else _DEDUCT_TAIL.sub("", line)) or line
                strict = not bad and not carve and not re.search(r"מה מכוסה", row["label"])  # export strict_list
                why = None
                for t in dict.fromkeys((look, _synonyms(look, point=True))):
                    dw = distinctive(t)
                    if strict and len(dw) == 1 and len(dw[0]) < _ONE_WORD_MIN and not _concept(dw[0].translate(_FINAL)):
                        continue
                    if dw and pdf.idx.find(dw, cover=not bad and not carve, win=24 if bad else 14, no_neg=not bad and not carve) is not None:
                        why = "its PDF holds the line's words together"
                    elif dw and segments_hold(own, dw):
                        why = "one sentence of its own answers holds the line"
                    if why:
                        break
                # one sub-clause of the PDF, "בחו"ל" = "מחוץ לישראל", an excluded "השתלת איברים" = "השתלה" (client, 2026-12-28 round 2:
                # d35 §3.1.2 "שכר מנתח", Harel 512 §4.2.2, Ayalon 1330 §5.4)
                if not why:
                    from core.matching.strict_words import abroad, clause_page  # noqa: PLC0415
                    from export_review_data import _TRANSPLANT_ITEM, exclusion_spans  # noqa: PLC0415
                    subs = [abroad(look)] + ([_TRANSPLANT_ITEM.sub(w, abroad(look)) for w in ("השתלה", "השתלת")] if bad and _TRANSPLANT_ITEM.search(look) else [])
                    from export_review_data import bare_transplant  # noqa: PLC0415
                    if bad and bare_transplant(look) and (clause_page(pdf.body, ["השתלת", "איברים"], exclusion_spans, "any") or any(
                            clause_page(pdf.body, [w], exclusion_spans, "excl", min_words=1) for w in ("השתלה", "השתלת"))):
                        why = "its PDF names the transplant exclusion"
                    for t in ([] if why else subs):
                        dw = distinctive(t)
                        if clause_page(pdf.body, dw, exclusion_spans, "excl" if bad else "any" if carve else "cover",
                                       min_words=1 if dw in (["השתלה"], ["השתלת"]) else 2):
                            why = "one sub-clause of its PDF holds the line"
                            break
                if not why and _subjects_held(pdf, line, None, bad, own, carve):
                    why = "it names every medical subject of the line"
                if why:
                    out.append((v["no"], f"{view_name(v, docs)} \"{row['label']}\" {colname(v, k, docs)}: \"לא מפורט בנספח\" for \"{line[:60]}\" - {why}"))
    return out


# ---------------------------------------------------------------- checks 16-23: PDF grounding (client, 2026-12-28, #31 d35.pdf blind audit)
import qa_grounding as G  # noqa: E402

_SRC: dict[int, "G.Source | None"] = {}


def src_of(docs, i: int, pdf_dir: Path) -> "G.Source | None":
    if i not in _SRC:
        pdf = pdf_of(docs, i, pdf_dir)
        _SRC[i] = G.Source(pdf, pdf_dir / Path(docs[i]["pdf"]).name) if pdf else None
    return _SRC[i]


def _name(d) -> str:
    return f"{d['co']} {d['num'][:24]}"


def check16(r, docs, pdf_dir) -> list[tuple[int, str]]:
    """Every exclusion / coverage point keeps its core words in its PDF (either reading): no "ניתוחים לדיסק" in a PDF without "דיסק"."""
    out = []
    for i, d in enumerate(docs):
        src = src_of(docs, i, pdf_dir)
        if not src:
            continue
        for q, item in G.answer_items(d, G.EXCL_QS + G.COVER_QS):
            miss = G.ungrounded(src, item)
            if miss:
                out.append((i, f"{_name(d)} {q}: \"{item[:70]}\" - {', '.join(miss)} nowhere in its PDF"))
    return out


def check17(r, docs, pdf_dir) -> list[tuple[int, str]]:
    """Every numbered clause of the PDF's exclusions chapter is named by the appendix's exclusion / carve-out answers."""
    out = []
    for i, d in enumerate(docs):
        src = src_of(docs, i, pdf_dir)
        if not src:
            continue
        for c in G.missing_clauses(d, src):
            out.append((i, f"{_name(d)}: exclusion §{c['no']} p.{c['page']} \"{c['text'][:80]}\" is in no exclusion answer"))
    return out


def check18(r, docs, pdf_dir) -> list[tuple[int, str]]:
    """No exclusion point that its PDF prints only as a covered carve-out (למעט / ואולם / יכוסה) of an exclusion clause."""
    out = []
    for i, d in enumerate(docs):
        src = src_of(docs, i, pdf_dir)
        if not src:
            continue
        for q, item in G.sentence_items(d, G.EXCL_QS):
            c = G.carve_out_only(d, src, item)
            if c:
                out.append((i, f"{_name(d)} {q}: \"{item[:60]}\" listed as an exclusion - §{c['no']} p.{c['page']} covers it as an exception"))
    return out


def check19(r, docs, pdf_dir) -> list[tuple[int, str]]:
    """No "not covered / only in the network" for a service the PDF pays outside the network."""
    out = []
    for i, d in enumerate(docs):
        src = src_of(docs, i, pdf_dir)
        if not src:
            continue
        for q, seg, k, pg, sent in G.wrong_not_covered(d, src):
            out.append((i, f"{_name(d)} {q}: \"{seg[:70]}\" - p.{pg} pays {k} outside the network (\"{sent[:70]}\")"))
    return out


def check20(r, docs, pdf_dir) -> list[tuple[int, str]]:
    """No "✓ אין חריג כזה" (any category, surgeries included) when the column's PDF or its extracted exclusions hold that exclusion -
    synonyms included ("לאחר תום / סיום הביטוח", "השתלת איברים" = "השתלה")."""
    out, seen = [], set()
    for v in r["views"]:
        for row in v["rows"]:
            if "g" in row or row["kind"] != "sub" or not re.search(r"חריג|סייג", row["label"]) or re.search(r"מקרים שבהם", row["label"]):
                continue
            for k, c in row["cells"].items():
                if k == "span" or not c["t"].startswith("✓ אין"):
                    continue
                i = v["colDoc"].get(k)
                line = subject(row, int(k))
                if i is None or not line or (i, line) in seen:
                    continue
                seen.add((i, line))
                src = src_of(docs, i, pdf_dir)
                why = src and G.line_excluded(src, docs[i], line)
                if why:
                    out.append((v["no"], f"{view_name(v, docs)} \"{row['label']}\" {colname(v, k, docs)}: \"{c['t']}\" on \"{line[:50]}\" - {why}"))
    return out


_GT_CELL = re.compile(r"^כפוף לתנאים הכלליים")
_HEAD_LINE = re.compile(r"^\s*(?:כיסוי|פיצוי|תגמול)?\s*([^:]{4,40}):\s*\S")


def check21(r, docs, pdf_dir) -> list[tuple[int, str]]:
    """No "לא מפורט בנספח" / "כפוף לתנאים הכלליים (לא מפורט בנספח)" where the appendix does state the point: a GT note in a column
    whose PDF replaces the General Terms' exclusions with its own ("לא יחולו החריגים המפורטים בתנאים הכלליים ובמקומם יבואו", #31 d35
    §5); a "לא מפורט" on a cover line "<head>: <items>" whose head the column covers (#33 vs Clal 2670 early cancer, d11 §2.2: 15% up to
    50,000 ₪)."""
    from core.questions.validation import replaces_general_exclusions  # noqa: PLC0415
    from export_review_data import head_concept  # noqa: PLC0415
    out, seen = [], set()
    for v in r["views"]:
        for row in v["rows"]:
            if "g" in row:
                continue
            for k, c in row["cells"].items():
                if k == "span":
                    continue
                i = v["colDoc"].get(k)
                if i is None:
                    continue
                pdf = pdf_of(docs, i, pdf_dir)
                if not pdf:
                    continue
                if _GT_CELL.match(c["t"]) and re.search(r"חריג|סייג", row["label"]) and replaces_general_exclusions("\n".join(pdf.pages)):
                    if (i, "gt") not in seen:
                        seen.add((i, "gt"))
                        out.append((v["no"], f"{view_name(v, docs)} \"{row['label']}\" {colname(v, k, docs)}: \"{c['t'][:40]}\" - its PDF replaces the General Terms' exclusions with its own list"))
                    continue
                if row["kind"] != "sub" or not re.match(r"^\??\s*לא מפורט בנספח", c["t"]) or re.search(r"חריג|סייג", row["label"]):
                    continue
                line = subject(row, int(k))
                dw = head_concept(line or "")
                if not dw or (i, line) in seen:
                    continue
                seen.add((i, line))
                pg = pdf.idx.find(dw, cover=True, win=14, no_neg=True)
                if pg is not None:
                    out.append((v["no"], f"{view_name(v, docs)} \"{row['label']}\" {colname(v, k, docs)}: \"לא מפורט בנספח\" for \"{line[:60]}\" - its PDF covers \"{' '.join(dw)}\" (p.{pg})"))
    return out


_SPECIFIC = _ANCILLARY


def check22(r, docs, pdf_dir) -> list[tuple[int, str]]:
    """No green on either side of a deductible row when one column's deductible is on one specific service only (#46 AIG Medicare /
    #39: 300 ₪ per prescription of drugs outside the basket; screening, second opinion ... as in check 5)."""
    out = []

    def specific(d) -> bool:
        a = d["qa"].get("base.deductible_exists") or [None, ""]
        t = a[1] or ""
        if not t or re.match(r"\s*(?:לא\s+קיימת|אין|ללא)\s+השתתפות", t) or d["cat"].startswith("health.surgeries"):
            return False
        segs = [x for x in re.split(r"[;\n]\s*|(?<!\d)\.(?!\d)\s*", t) if re.search(r"\d", x) and not re.match(r"\s*(?:אין|ללא|לא)\s", x)]
        return bool(segs) and all(_SPECIFIC.search(x) or re.match(r"\s*למעט", x) for x in segs)

    spec = {i for i, d in enumerate(docs) if specific(d)}
    for i in spec:
        if not docs[i].get("dedAnc"):
            out.append((i, f"{_name(docs[i])}: deductible on one specific service only, no d.dedAnc"))
    for v in r["views"]:
        shown = {int(k): i for k, i in v["colDoc"].items() if i is not None}
        if not spec & set(shown.values()):
            continue
        for row in v["rows"]:
            if "g" in row or not re.search(r"השתתפות", row["label"]) or re.search(r"החזר|שב.ן", row["label"]):
                continue
            for k, c in row["cells"].items():
                if k != "span" and (c["adv"] or c["plus"] or c["lead"] or c["minus"]):
                    out.append((v["no"], f"{view_name(v, docs)} \"{row['label']}\" {colname(v, k, docs)}: green / marked \"{c['t'][:30]}\" opposite a deductible on one specific service"))
    return out


def check23(r, docs, pdf_dir) -> list[tuple[int, str]]:
    """Every exclusion / cover / term answer's cited pages hold its content (#31 §5.3 / §5.9 on p.4, cited p.3)."""
    out = []
    for i, d in enumerate(docs):
        src = src_of(docs, i, pdf_dir)
        if not src:
            continue
        for q, cited, off in G.citation_misses(d, src):
            out.append((i, f"{_name(d)} {q}: cites p.{','.join(map(str, cited))} but " + "; ".join(f"\"{x[:40]}\" is on p.{','.join(map(str, sorted(p)))}" for x, p in off[:3])))
    return out


_POLICY_HEAD = re.compile(r"(?:^|\s)\.?\s*\d{1,2}\s*\.?\s*(?:חבות\s+(?:ה)?(?:חברה|מבטח\S*)|חריגים\s+כלליים|סייגים\s+לחבות|חריגים\s+לחבות"
                          r"|הגדרות\s+ופרשנות|תחולת\s+פרק)")


def check24(r, docs, pdf_dir) -> list[tuple[int, str]]:
    """A disclosure / summary tag (d.partial, "גילוי נאות / תמצית") only on a PDF without the full policy terms (client, 2026-12-28, #11
    Direct 92/01 d15: p.1-3 are the summary, p.4-9 the policy with §3 cover table and §8 exclusions - yet tagged, so its exclusions
    read "לא ניתן להשוות – חסר במסמך"): no numbered exclusions chapter, no numbered policy chapter outside the summary pages."""
    from core.questions.evidence_page import disclosure_pages, toc_pages  # noqa: PLC0415
    out = []
    for i, d in enumerate(docs):
        if not d.get("partial"):
            continue
        src = src_of(docs, i, pdf_dir)
        if not src:
            continue
        pages = list(src.pages)
        skip = disclosure_pages(pages) | toc_pages(pages)
        clauses = [c for c in G.exclusion_clauses(src) if c.get("page") not in skip]
        heads = [n for n, t in enumerate(pages, 1) if n not in skip and _POLICY_HEAD.search(re.sub(r"\s+", " ", t))]
        if len(clauses) >= 3 or heads:
            out.append((i, f"{_name(d)}: tagged partial ('{d['partial'][:40]}') but its PDF holds the policy terms - "
                           + (f"{len(clauses)} numbered exclusion clauses p.{sorted({c['page'] for c in clauses})}" if len(clauses) >= 3 else "")
                           + (f" policy chapters p.{heads}" if heads else "")))
    return out


def check25(r, docs, pdf_dir) -> list[tuple[int, str]]:
    """A deductible sent to the policy schedule ("כמפורט בדף פרטי הביטוח", no amount) is unknown (client, 2026-12-28, #11 Direct 92/01):
    never "קיימת השתתפות עצמית" / a "כן" in its answer, short form or pair sides, and never a green / marked cell on a deductible row
    opposite it (overview and pair cards)."""
    from core.questions.validation import SCHEDULE_DEDUCTIBLE, deductible_in_schedule  # noqa: PLC0415
    out = []
    claims = re.compile(r"(?:קיימת|קיים|יש)\s+(?:ה)?השתתפות|^(?:✓\s*)?כן(?!\S)")
    sched = set()
    for i, d in enumerate(docs):
        a = d["qa"].get("base.deductible_exists") or [None, ""]
        if not deductible_in_schedule(a[1]):
            continue
        sched.add(i)
        if not d.get("dedSched"):
            out.append((i, f"{_name(d)}: deductible sent to the schedule but no d.dedSched"))
        if (a[1] or "").strip().rstrip(".") != SCHEDULE_DEDUCTIBLE:
            out.append((i, f"{_name(d)}: deductible answer \"{a[1][:60]}\" - not the neutral schedule wording"))
        sh = (d.get("qs") or {}).get("base.deductible_exists") or {}
        if sh.get("has") is not None or any(claims.search(x) for x in sh.get("pts") or []):
            out.append((i, f"{_name(d)}: deductible short form {sh} infers a deductible"))
    for o in PAIRS:
        for x in o.get("diffs") or []:
            if not re.search(r"השתתפות", x.get("topic") or "") or re.search(r"החזר|שב.ן|ויתור", x.get("topic") or ""):
                continue
            for side, sh_k, i in (("document_a", "as", o["f"]), ("document_b", "bs", o["t"])):
                t, sh = x.get(side) or "", x.get(sh_k) or {}
                if deductible_in_schedule(t) and (claims.search(t) or sh.get("has") is not None):
                    out.append((i, f"{_name(docs[i])} pair -> {_name(docs[o['t'] if i == o['f'] else o['f']])} \"{x['topic']}\": "
                                   f"\"{t[:60]}\" infers a deductible"))
    for v in r["views"]:
        shown = {int(k): i for k, i in v["colDoc"].items() if i is not None}
        for row in v["rows"]:
            if "g" in row or not re.search(r"השתתפות", row["label"]) or re.search(r"החזר|שב.ן|ויתור", row["label"]):
                continue
            cells = {k: c for k, c in row["cells"].items() if k != "span"}
            unk = [k for k, c in cells.items() if shown.get(int(k)) in sched or deductible_in_schedule(c["t"])]
            if not unk:
                continue
            for k, c in cells.items():
                if c["adv"] or c["plus"] or c["lead"] or c["minus"]:
                    out.append((v["no"], f"{view_name(v, docs)} \"{row['label']}\" {colname(v, k, docs)}: green / marked \"{c['t'][:30]}\" "
                                         f"opposite a deductible sent to the policy schedule ({colname(v, unk[0], docs)})"))
                if k in unk and claims.search(c["t"]):
                    out.append((v["no"], f"{view_name(v, docs)} \"{row['label']}\" {colname(v, k, docs)}: \"{c['t'][:40]}\" infers a deductible"))
    # the pair's full summary (o.r, "הסיכום המלא") and its short points (o.rs) never say the schedule appendix has one (#11 vs Clal 4055 /
    # Hachshara 536: "בביטוח ישיר קיימת השתתפות עצמית"); a claim is the company's named nearest before it
    from export_review_data import DED_CLAIM, _BOTH, _claim_owner, co_name  # noqa: PLC0415
    for o in PAIRS:
        S, O = (o["f"], o["t"]) if o["f"] in sched else (o["t"], o["f"]) if o["t"] in sched else (None, None)
        if S is None or O in sched:
            continue
        names = {"S": co_name(docs[S]), "O": co_name(docs[O]), "both": _BOTH}
        for where, texts in (("summary", [o.get("r") or ""]), ("summary point", (o.get("rs") or {}).get("pts") or [])):
            for t in texts:
                for sent in re.split(r"(?<=[.;\n])", t):
                    bad = [m.group(0) for m in DED_CLAIM.finditer(sent) if "החזר" not in sent[max(0, m.start() - 12):m.start()]
                           and _claim_owner(sent, m.start(), names) in ("S", "both")]
                    bad += [m.group(0) for m in re.finditer(names["S"].pattern + r"\s+(?:יש|קיימת)(?=\s*[,;.]|\s*$)", sent)]
                    if bad:
                        out.append((S, f"{_name(docs[S])} pair -> {_name(docs[O])} {where}: \"{bad[0]}\" infers a deductible sent to the "
                                       f"policy schedule (\"{sent.strip()[:80]}\")"))
    return out


def check26(r, docs, pdf_dir) -> list[tuple[int, str]]:
    """Survival vs qualifying / waiting period (client, 2026-12-28, #6 Clal 2909 d10 "תנאי זכאות" read "אכשרה: 14 ימים"; the 14 days are the
    survival period, the qualifying period is 90 days): no answer, short point, figure chip, pair side or rendered cell labels a day figure
    "אכשרה" / "המתנה" when it is the column's survival figure (its survival answers or its PDF: "לא נפטר במשך 14 יום", "הישרדות") and
    none of its qualifying / waiting figures."""
    from core.questions.validation import PERIOD_LABEL_DAYS, QUALIFYING_QUESTIONS, _days_of, survival_only_days  # noqa: PLC0415
    surv_pdf = re.compile(r"(?:לא\s+(?:נפטר|יפטר|ימות)\S*|הישרדות)[^.;]{0,40}?(\d+)\s*(?:-\s*)?(?:יום|ימים|יממות)"
                          r"|(\d+)\s*(?:יום|ימים)[^.;]{0,30}?(?:לאחר|מיום|ממועד)\s+(?:ה)?(?:גילוי|אבחנ|האבחון|קרות)")
    qual_pdf = re.compile(r"(?:אכשרה|המתנה)[^.;]{0,40}?(\d+)\s*(?:יום|ימים)|(\d+)\s*(?:יום|ימים)[^.;]{0,6}?(?:אכשרה|המתנה)")
    bad_days = {}
    for i, d in enumerate(docs):
        days = set(survival_only_days(d["qa"]))  # from its own answers
        pdf = pdf_of(docs, i, pdf_dir)
        if pdf is not None:  # and from its PDF: a survival figure that is no qualifying / waiting figure of the PDF or the answers
            sv = {int(a or b) for a, b in surv_pdf.findall(pdf.flat)}
            qv = {int(a or b) for a, b in qual_pdf.findall(pdf.flat)} | _days_of(d["qa"], QUALIFYING_QUESTIONS)
            days |= {x for x in sv - qv if x <= 60}
        bad_days[i] = days

    def labeled(t: str, days: set[int]) -> str | None:
        m = next((m for m in PERIOD_LABEL_DAYS.finditer(t or "") if int(m.group("n")) in days), None)
        return m.group(0) if m else None

    def chip(n: dict, days: set[int]) -> bool:
        return bool(re.search(r"אכשרה|המתנה", n.get("l") or "") and "הישרד" not in (n.get("l") or "")
                    and re.search(r"יום|ימים|יממות", n.get("u") or "") and n.get("v") in days)
    out = []
    for i, d in enumerate(docs):
        days = bad_days[i]
        if not days:
            continue
        for q, a in d["qa"].items():
            if (x := labeled(a[1] or "", days)):
                out.append((i, f"{_name(d)} {q}: \"{x}\" - a survival figure labeled as a qualifying / waiting period"))
        for q, sh in (d.get("qs") or {}).items():
            for n in sh.get("nums") or []:
                if chip(n, days):
                    out.append((i, f"{_name(d)} {q} short form: \"{n.get('l')}: {n.get('v')} {n.get('u')}\" is the survival period (הישרדות)"))
            for x in sh.get("pts") or []:
                if (y := labeled(x, days)):
                    out.append((i, f"{_name(d)} {q} short point: \"{y}\" is the survival period"))
    for o in PAIRS:
        for x in o.get("diffs") or []:
            for side, sk, i in (("document_a", "as", o["f"]), ("document_b", "bs", o["t"])):
                days = bad_days[i]
                if not days:
                    continue
                if (y := labeled(x.get(side) or "", days)) or any(chip(n, days) for n in (x.get(sk) or {}).get("nums") or []):
                    out.append((i, f"{_name(docs[i])} pair \"{x.get('topic')}\": \"{y or 'figure chip'}\" is the survival period"))
        for p in o.get("sp") or []:
            for side, i in (("a", o["f"]), ("b", o["t"])):
                if bad_days[i] and (y := labeled(p.get(side) or "", bad_days[i])):
                    out.append((i, f"{_name(docs[i])} pair point \"{p.get('t')}\": \"{y}\" is the survival period"))
    for v in r["views"]:
        for row in v["rows"]:
            if "g" in row:
                continue
            for k, c in row["cells"].items():
                i = v["colDoc"].get(k) if k != "span" else None
                if i is None or not bad_days.get(i):
                    continue
                if (y := labeled(c["t"].replace("⁞", " "), bad_days[i])):
                    out.append((v["no"], f"{view_name(v, docs)} \"{row['label']}\" {colname(v, k, docs)}: \"{y}\" - survival shown as "
                                         f"qualifying / waiting"))
    return out


def check27(r, docs, pdf_dir) -> list[tuple[int, str]]:
    """The partial-document notice ("לא ניתן להשוות – חסר במסמך (גילוי נאות / תמצית)", "חסר במסמך") only in the column of a partial
    document (client, 2026-12-28, #11 Direct 92/01 vs Harel 515, #8, #43): never across a full policy's own column, never one cell
    spanning a full policy and a partial competitor."""
    out = []
    tags = {t["i"]: t["partial"] for t in r.get("tags") or []}
    for v in r["views"]:
        shown = {k: i for k, i in v["colDoc"].items() if i is not None}
        some = any(tags.get(i) for i in shown.values())
        allp = all(tags.get(i) for i in shown.values())
        for row in v["rows"]:
            if "g" in row:
                continue
            for k, c in row["cells"].items():
                if "חסר במסמך" not in c["t"]:
                    continue
                if k == "span":
                    if some and not allp:
                        out.append((v["no"], f"{view_name(v, docs)} \"{row['label']}\": the partial notice spans every column, full policies too"))
                    continue
                i = v["colDoc"].get(k)
                if i is not None and not tags.get(i):
                    out.append((v["no"], f"{view_name(v, docs)} \"{row['label']}\" {colname(v, k, docs)}: partial notice on a full policy"))
    return out


CHECKS = [
    (1,"general terms: no inferred 'אין חריג' / green '✓ אין' on a general exclusion", check1),
    (2, "BCC never carries the SCC 'אלא אם כן התפשטו' carve-out", check2),
    (3, "'נזכר / כלול בנוסח המלא' backed by the cited page (whole words, cover context)", check3),
    (4, "no '✗ אין' on core cover or on a cover the column's PDF prints", check4),
    (5, "no green on either side of a deductible row with an ancillary-only deductible", check5),
    (6, "surgeries: tier tag vs PDF, parallels of the same tier / family", check6),
    (7, "green guardrails (empty, same figures, cap, restriction, procedural, shared '✓ אין')", check7),
    (8, "point-vs-point keeps the core period figures; no partial-payout rate as a cap", check8),
    (9, "citations inside the PDF, never a TOC page, cover / benefit / term clauses never on a disclosure summary", check9),
    (10, "critical-illness disease lists complete (and the covered-events summary), no garbled names", check10),
    (11, "no '✓ אין חריג כזה' when the column's PDF excludes that family (nuclear / unconventional weapons ...)", check11),
    (12, "no inferred 'ללא הגבלת זמן' for a pre-existing exclusion that defers to the General Terms", check12),
    (13, "exclusion items on one line share a topic (no 'מסוימות'-only alignment)", check13),
    (14, "extracted exclusions name every major exclusion family the PDF prints", check14),
    (15, "no 'לא מפורט בנספח' when the appendix's PDF or own answers name the line (subjects in any spelling)", check15),
    (16, "PDF grounding: no exclusion / coverage point whose core words are not in its PDF (hallucination)", check16),
    (17, "PDF grounding: every numbered clause of the PDF's exclusions chapter is extracted", check17),
    (18, "PDF grounding: no covered carve-out (למעט / ואולם / יכוסה) listed as an exclusion", check18),
    (19, "PDF grounding: no 'not covered' outside the network when the PDF pays there", check19),
    (20, "no '✓ אין חריג כזה' when the column's PDF / extracted exclusions hold it (synonyms, all categories)", check20),
    (21, "no false 'לא מפורט בנספח' / GT note (PDF replaces the GT exclusions; a covered head concept)", check21),
    (22, "no green on a deductible row opposite a deductible on one specific service (drugs outside the basket)", check22),
    (23, "PDF grounding: cited pages hold the answer (no off-by-one / disclosure-only citation)", check23),
    (24, "a 'גילוי נאות / תמצית' (partial) tag only on a PDF without the full policy terms and exclusions", check24),
    (25, "a deductible 'כמפורט בדף פרטי הביטוח' is unknown: never inferred (answers, pair sides, pair summaries), never a green 'אין' opposite it", check25),
    (26, "a survival period (הישרדות, 7 / 10 / 14 / 30 days) is never labeled 'אכשרה' / 'המתנה'", check26),
    (27, "the partial-document notice only in a partial document's own column", check27),
]


def run_checks(r, docs, pdf_dir, only=None) -> dict[int, list[tuple[int, str]]]:
    return {n: f(r, docs, pdf_dir) for n, _, f in CHECKS if not only or n in only}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("page", nargs="?", type=Path, default=DEFAULT_PAGE)
    ap.add_argument("--pdf-dir", type=Path, default=DEFAULT_PDFS)
    ap.add_argument("--dump", type=Path, help="write the rendered views here")
    ap.add_argument("--from-dump", type=Path, help="check a dump written earlier instead of rendering")
    ap.add_argument("--only", help="comma-separated check numbers")
    ap.add_argument("--all", action="store_true", help="print every failure")
    ap.add_argument("--json", type=Path, help="write the failures (check -> appendix -> messages) here")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    html = args.page.read_text(encoding="utf-8")
    data = json.loads(re.search(r"^const DATA = (.*);$", html, re.M).group(1))
    docs = data["docs"]
    global LINES, PAIRS
    LINES = data.get("lines")
    PAIRS = data.get("outcomes") or []
    if args.from_dump:
        r = json.loads(args.from_dump.read_text(encoding="utf-8"))
    else:
        r = render(html)
        if args.dump:
            args.dump.write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
    only = {int(x) for x in args.only.split(",")} if args.only else None
    no_of = {i: no for no, i in r["order"]}
    res = run_checks(r, docs, args.pdf_dir, only)
    n_listed = len(r["order"])
    print(f"{n_listed} appendices, {len(r['views'])} views (all companies + each company alone), {len(r['errors'])} JS errors")
    for e in r["errors"][:20]:
        print("   JS:", e)
    total = 0
    report = {}
    for n, title, _ in CHECKS:
        if n not in res:
            continue
        fails = list(dict.fromkeys(res[n]))
        # a failure keyed by a document index (no == -1 or a data row) counts against the appendix that lists it, else "data"
        apps = sorted({f"#{no}" if isinstance(no, int) and no > 0 and k == "v" else (f"#{no_of[no]}" if no in no_of else "data")
                       for no, k in ((x[0], "v" if " (" in x[1][:12] and x[1].startswith("#") else "d") for x in fails)})
        report[n] = {"title": title, "appendices": apps, "failures": [m for _, m in fails]}
        total += len(fails)
        print(f"{'FAIL' if fails else 'ok  '} {n:>2} {title}: {len(fails)} failures in {len(apps)} appendices" + (f" ({' '.join(apps[:20])}{' ...' if len(apps) > 20 else ''})" if apps else ""))
        for _, m in (fails if args.all else fails[:25]):
            print("        " + m)
    if args.json:
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    bad = total + len(r["errors"])
    print("ALL 48 PASS" if not bad else f"{total} failures, {len(r['errors'])} JS errors")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
