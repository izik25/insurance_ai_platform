"""Core-row comparison for the cancer category (client, 2026-12-29, batch 1) and critical illness (batch 2, same day).

Replaces the free clause-to-clause pair-card alignment for cancer appendices only: a fixed list of 22 core rows, each cell
written by hand from that appendix's own PDF (docs/cancer_core_2026-12-29.json: value + clause + page; "לא נמצא בנספח";
"מפנה לתנאים הכלליים (...)"). Nothing is generated or matched here: this only copies the file into the page's DATA.core, keyed
by category, so the page (review.html `coreFor` / `coreTable`) renders the cancer overview and cancer pair cards from it.
Batch 2 adds docs/ci_core_2026-12-29.json (critical illness, 24 rows) on the same model; each file is one category.
Batch 3 (PROMPT.md, same day): the critical-illness file also carries "matrix" - the disease matrix (59 canonical rows + any
extra), one cell per disease per appendix: status (one of the 4 allowed words), group, rate/cap, key condition, exclusion,
clause + PDF page. It is copied to DATA.core[cat].matrix and shown, collapsed, under the core table. No colours, no ranking.
SURGERIES_PROMPT.md (same day) adds docs/surg_core_2026-12-29.json (ניתוחים בישראל, 24 rows, 31 appendices) with an exclusions
matrix ("kind": "excl", 18 rows): status (מוחרג / מוחרג למעט חריגים / מכוסה כחריג להחרגה / לא נמצא בנספח / מפנה לתנאים הכלליים),
the clause text verbatim ("c", parts joined by " || ") and clause + page ("ref"). A not-found cell may carry a short note in "c".
TRANSPLANTS_PROMPT.md (2026-12-30) adds docs/trans_core_2026-12-30.json (השתלות, 29 rows, 12 appendices) with a transplant-type
matrix ("kind": "transplants", 14 rows): status (מכוסה / מכוסה בתנאים / מוחרג / לא נמצא בנספח; on a disclosure-only appendix
with "(גילוי נאות בלבד)"), "c" and "ref" as in the exclusions matrix. No colours.
MORTGAGE_PROMPT.md (2026-12-30) adds docs/mort_core_2026-12-30.json (ביטוח חיים למשכנתא, 31 text rows, 16 appendices): no
numeric rows, no n/b, no matrix; the page shows CORE_NOTE_MORT (no green) for this category.
CROSS_FIX_PROMPT.md (2026-12-30): a source may carry "idx" (doc -> publication month YYYY-MM of its base index, or null), copied to
DATA.core[cat].idx; a cell may carry "ils": true (its n is a fixed ILS sum). A summary-only paragraph cites
"(מופיע בתמצית/גילוי נאות בלבד, עמ' N — לא בגוף הנספח)". Docs whose PDF was replaced by the full text (review_doc_tags.json
"replaced_pdf") get their name / pg / replacedPdf here too, and every apply ends with scripts/validate_core.py (fails the build).
GT_PROMPT.md (2026-12-30): docs/gt_2026-12-30.json (the General Terms files and which appendix they apply to) is copied to
DATA.gt = {files: {id: {title, edition, pdf, pg, t}}, docs: {d.i: {gt | note | missing}}}; a cell's "g" (topics of t) carries the
General Terms quotes the page shows under "מתוך התנאים הכלליים" (its p stays the appendix's own text, possibly empty).
DISPLAY_PROMPT.md (2026-12-31): short_final.json (repo root, the client's 2,157 verified short values, {cat: {doc: [s per row]}}) gives
every core cell its "s", copied byte for byte; the page shows s by default and the p / g quotes on a tap. Nothing else changes, and a
missing or extra value stops the build.
PROFILE_PROMPT.md (2026-12-31): profile_data.json (repo root, sha256 0411496c...3dfa, {cat: {rows: [{key, l}], cells: {doc: [{s, src, q,
ref, gt_id?}]}}}, 625 cells) is copied as given to DATA.profile - the "תנאי הפוליסה" rows of the core table. Nothing in it is changed;
its categories and docs must be those of DATA.core, one cell per row, and every gt_id a DATA.gt file (else the build stops).

Usage: python scripts/cancer_core.py [page.html]   (also called at the end of export_review_data.py, both paths)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRCS = [ROOT / "docs" / "cancer_core_2026-12-29.json", ROOT / "docs" / "ci_core_2026-12-29.json",
        ROOT / "docs" / "surg_core_2026-12-29.json", ROOT / "docs" / "trans_core_2026-12-30.json",
        ROOT / "docs" / "mort_core_2026-12-30.json"]
GT_SRC = ROOT / "docs" / "gt_2026-12-30.json"
SHORT_SRC = ROOT / "short_final.json"  # DISPLAY_PROMPT.md 2026-12-31, sha256 59a36c38...e488
PROFILE_SRC = ROOT / "profile_data.json"  # PROFILE_PROMPT.md 2026-12-31, sha256 0411496c...3dfa
_GT_FIELDS = ("title", "edition", "pdf", "pg", "t")
_DATA_LINE = re.compile(r"^const DATA = (\{.*\});\s*$", re.M)
_GREEN_LINE = re.compile(r"^const GREEN_TOP = \{.*\};[ \t]*$", re.M)
GREEN_SRC = ROOT / "data" / "green_top.json"  # TOP3_PROMPT.md 2026-12-31 (ef0d8304...cda77) + FIX_MORTGAGE_PROMPT.md (b477073c...79cb) + FIX_CROSS_PROMPT.md 2026-12-31, sha256 0d0e090c...8039
_CITE = re.compile(r"\(((?:[^()]|\([^()]*\))*?)עמ' (\d+)(?:–\d+)?(?: — [^()]*)?\)")
_STATUS = ("מכוסה", "מכוסה בתוך הגדרה אחרת", "פיצוי חלקי", "לא נמצא בנספח")
# surgeries exclusions matrix (SURGERIES_PROMPT.md, 2026-12-29): matrix "kind": "excl"
_EXCL_STATUS = ("מוחרג", "מוחרג למעט חריגים", "מכוסה כחריג להחרגה", "לא נמצא בנספח", "מפנה לתנאים הכלליים")
# transplants matrix (TRANSPLANTS_PROMPT.md, 2026-12-30): matrix "kind": "transplants"
_TRANS_STATUS = ("מכוסה", "מכוסה בתנאים", "מוחרג", "לא נמצא בנספח", "מכוסה (גילוי נאות בלבד)", "מכוסה בתנאים (גילוי נאות בלבד)",
                 "מוחרג (גילוי נאות בלבד)")
_PAGE = re.compile(r"עמ' (\d+)(?:–(\d+))?")


def load(path: Path) -> dict:
    src = json.loads(path.read_text(encoding="utf-8"))
    n = len(src["rows"])
    for i, cells in src["cells"].items():
        if len(cells) != n:
            raise SystemExit(f"d{i}: {len(cells)} cells, expected {n}")
        for k, c in enumerate(cells):
            text = " ".join(c["p"])
            kind = c.get("k", "val")
            if kind == "val" and not c.get("g") and not _CITE.search(text):
                raise SystemExit(f"d{i} row {k + 1}: a value with no clause / page citation")
            if kind == "gt" and not text.startswith("מפנה לתנאים הכלליים"):
                raise SystemExit(f"d{i} row {k + 1}: gt cell must start with 'מפנה לתנאים הכלליים'")
            if kind == "nf" and not text.startswith("לא נמצא בנספח"):
                raise SystemExit(f"d{i} row {k + 1}: nf cell must start with 'לא נמצא בנספח'")
            if ("n" in c) != ("b" in c) or ("n" in c and not src["rows"][k].get("num")):
                raise SystemExit(f"d{i} row {k + 1}: n / b only together and only on a numeric row")
            if c.get("ils") and "n" not in c:
                raise SystemExit(f"d{i} row {k + 1}: ils only on a cell with n")
    if "matrix" in src:
        _check_matrix(src["matrix"], set(src["cells"]))
    return src


def _check_matrix(mx: dict, docs: set) -> None:
    n = len(mx["rows"])
    if set(mx["cells"]) != docs:
        raise SystemExit(f"matrix docs {sorted(mx['cells'])} != core docs {sorted(docs)}")
    for i, cells in mx["cells"].items():
        if len(cells) != n:
            raise SystemExit(f"matrix d{i}: {len(cells)} cells, expected {n}")
        if mx.get("kind") in ("excl", "transplants"):
            _check_excl(i, cells, _TRANS_STATUS if mx["kind"] == "transplants" else _EXCL_STATUS)
            continue
        for k, c in enumerate(cells):
            s = c.get("s")
            if s not in _STATUS:
                raise SystemExit(f"matrix d{i} row {k + 1}: status {s!r}")
            if s == "לא נמצא בנספח":
                if set(c) != {"s"}:
                    raise SystemExit(f"matrix d{i} row {k + 1}: a not-found cell shows only its status")
                continue
            if not c.get("g") or not c.get("c") or not _PAGE.search(c.get("ref", "")):
                raise SystemExit(f"matrix d{i} row {k + 1}: group, key condition and clause + page are required")
            if (s == "מכוסה בתוך הגדרה אחרת") != bool(c.get("w")):
                raise SystemExit(f"matrix d{i} row {k + 1}: 'w' (containing definition) only and always on in-other")
            if c.get("w") and not _CITE.search(c["w"]):
                raise SystemExit(f"matrix d{i} row {k + 1}: containing definition needs its own citation")
            if s == "פיצוי חלקי" and not c.get("r"):
                raise SystemExit(f"matrix d{i} row {k + 1}: partial payment needs its rate / cap")
            if c.get("r") and not _CITE.search(c["r"]):
                raise SystemExit(f"matrix d{i} row {k + 1}: rate / cap needs its own clause")
            if set(c) - {"s", "g", "w", "r", "c", "x", "ref"}:
                raise SystemExit(f"matrix d{i} row {k + 1}: unknown field")


def _check_excl(i: str, cells: list, allowed: tuple = _EXCL_STATUS) -> None:
    for k, c in enumerate(cells):
        s = c.get("s")
        if s not in allowed:
            raise SystemExit(f"matrix d{i} row {k + 1}: status {s!r}")
        if set(c) - {"s", "c", "ref"}:
            raise SystemExit(f"matrix d{i} row {k + 1}: unknown field")
        if s == "לא נמצא בנספח":
            if "ref" in c:
                raise SystemExit(f"matrix d{i} row {k + 1}: a not-found cell has no clause")
            continue
        if not c.get("c") or not _PAGE.search(c.get("ref", "")):
            raise SystemExit(f"matrix d{i} row {k + 1}: clause text and clause + page are required")


def apply(data: dict) -> list:
    _replaced(data)
    out = [_apply_one(data, load(path)) for path in SRCS]
    _short(data)
    _gt(data)
    _profile(data)
    from validate_core import check  # noqa: PLC0415 - same scripts/ folder
    check(data)
    return out


def _gt(data: dict) -> None:
    """DATA.gt from docs/gt_2026-12-30.json (GT_PROMPT.md): files with title / edition / pdf / pg / t only, and docs as given."""
    src = json.loads(GT_SRC.read_text(encoding="utf-8"))
    data["gt"] = {"files": {k: {f: v[f] for f in _GT_FIELDS} for k, v in src["gt"].items()}, "docs": src["docs"]}


def _profile(data: dict) -> None:
    """DATA.profile = profile_data.json exactly (PROFILE_PROMPT.md 2026-12-31): same categories and docs as DATA.core."""
    src = json.loads(PROFILE_SRC.read_text(encoding="utf-8"))
    if not set(src) <= set(data["core"]):
        raise SystemExit(f"profile_data.json categories {sorted(src)} not in core {sorted(data['core'])}")
    for cat, prof in src.items():
        if set(prof["cells"]) != set(data["core"][cat]["cells"]):
            raise SystemExit(f"profile_data.json {cat}: docs {sorted(prof['cells'], key=int)} != core {sorted(data['core'][cat]['cells'], key=int)}")
        for i, cells in prof["cells"].items():
            if len(cells) != len(prof["rows"]):
                raise SystemExit(f"profile_data.json {cat} d{i}: {len(cells)} cells, {len(prof['rows'])} rows")
    data["profile"] = src


def _short(data: dict) -> None:
    """Each core cell's s = short_final.json[cat][doc][row] exactly (DISPLAY_PROMPT.md 2026-12-31); one value per cell, none left over."""
    src = json.loads(SHORT_SRC.read_text(encoding="utf-8"))
    if set(src) != set(data["core"]):
        raise SystemExit(f"short_final.json categories {sorted(src)} != core {sorted(data['core'])}")
    for cat, core in data["core"].items():
        if set(src[cat]) != set(core["cells"]):
            raise SystemExit(f"short_final.json {cat}: docs {sorted(src[cat], key=int)} != core {sorted(core['cells'], key=int)}")
        for i, cells in core["cells"].items():
            vals = src[cat][i]
            if len(vals) != len(cells):
                raise SystemExit(f"short_final.json {cat} d{i}: {len(vals)} values, {len(cells)} cells")
            for k, (c, s) in enumerate(zip(cells, vals)):
                if not isinstance(s, str) or not s:
                    raise SystemExit(f"short_final.json {cat} d{i} row {k + 1}: empty value")
                c["s"] = s


def _replaced(data: dict) -> None:
    """Docs whose disclosure-only PDF was replaced by the full policy text (CROSS_FIX_PROMPT.md 2026-12-30): name / pg from
    docs/review_doc_tags.json "replaced_pdf", d.replacedPdf, no d.partial - the same values export_review_data.rebuild sets."""
    tags = json.loads((ROOT / "docs" / "review_doc_tags.json").read_text(encoding="utf-8"))
    rep = tags.get("replaced_pdf", {})
    for d in data["docs"]:
        if d["id"] in rep:
            d["name"], d["pg"], d["replacedPdf"] = rep[d["id"]]["name"], rep[d["id"]]["pg"], True
            if d["id"] not in tags.get("partial", {}):
                d.pop("partial", None)


def _apply_one(data: dict, src: dict) -> dict:
    pg = {str(d["i"]): d.get("pg") for d in data["docs"]}
    for i, cells in src["cells"].items():
        for k, c in enumerate(cells):
            for m in _CITE.finditer(" ".join(c["p"])):
                for n in re.findall(r"עמ' (\d+)(?:–(\d+))?", m.group(0)):  # every cited page, ranges too
                    for x in filter(None, n):
                        if pg.get(i) and int(x) > pg[i]:
                            raise SystemExit(f"d{i} row {k + 1}: page {x} > {pg[i]} pages")
    core = {"rows": src["rows"], "cells": src["cells"]}
    if "idx" in src:
        core["idx"] = src["idx"]
    out = {"cat": src["cat"], "docs": len(src["cells"]), "rows": len(src["rows"])}
    if "matrix" in src:
        for i, cells in src["matrix"]["cells"].items():
            for k, c in enumerate(cells):
                for f in ("ref", "w", "r"):
                    for a, b in _PAGE.findall(c.get(f, "")):
                        for x in filter(None, (a, b)):
                            if pg.get(i) and int(x) > pg[i]:
                                raise SystemExit(f"matrix d{i} row {k + 1}: page {x} > {pg[i]} pages")
        core["matrix"] = src["matrix"]
        out["matrix_rows"] = len(src["matrix"]["rows"])
    data.setdefault("core", {})[src["cat"]] = core
    return out


def main() -> None:
    page = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "frontend" / "public" / "review.html"
    html = page.read_text(encoding="utf-8")
    m = _DATA_LINE.search(html)
    data = json.loads(m.group(1))
    print("core rows:", apply(data))
    blob = json.dumps(data, ensure_ascii=False, separators=(", ", ": "))
    html = html[: m.start(1)] + blob + html[m.end(1):]
    page.write_text(_green_top(html), encoding="utf-8", newline="")


def _green_top(html: str) -> str:
    """TOP3_PROMPT.md 2026-12-31 §2–3: the green of the head rows ("פרמטרים מרכזיים") is data only, data/green_top.json as given (the
    client's audited file). The page holds it as its own line after DATA, never inside DATA (DATA's sha256 stays the client's):
    const GREEN_TOP = {version, data_sha256, pairs}; pairs["cat|row|selected doc|parallel doc"] = {w: "a" | "b", r: reason}."""
    g = json.loads(GREEN_SRC.read_text(encoding="utf-8"))
    line = "const GREEN_TOP = " + json.dumps({"version": g["version"], "data_sha256": g["data_sha256"], "pairs": g["pairs"]},
                                             ensure_ascii=False, separators=(", ", ": ")) + ";"
    old = _GREEN_LINE.search(html)
    if old:
        return html[: old.start()] + line + html[old.end():]
    m = _DATA_LINE.search(html)
    return html[: m.end()] + "\n" + line + html[m.end():]


if __name__ == "__main__":
    main()
