"""Build gate for the core-row tables (DATA.core), CROSS_FIX_PROMPT.md 2026-12-30, rules in docs/core_rules.md.

Fails (SystemExit) when, in any core category:
  1. a doc's cells are not one per row, or a matrix column is not one per matrix row;
  2. a page doc of the category has no cells (or cells belong to a doc that is not in the category);
  3. a cell's b is not in the approved list for its row (docs/core_b_approved.json; a new b is added there by hand only when
     no existing basis fits - rule 9);
  4. an ils cell's doc has no key in core.idx, or an idx is neither null nor YYYY-MM;
  5. an "עמ' N" reference (a range end too) is outside 1..d.pg - in cells and in the matrix (ref / w / r / c);
  6. (GT_PROMPT.md 2026-12-30, DATA.gt) a cell has g but its doc has no gt, a doc's gt is not in DATA.gt.files, or a g topic is
     missing or empty in that file's t; a cell has an empty p and no g, or g together with k "nf" / "gt"; an "עמ' N" in a General
     Terms quote is outside 1..pg of its file; or a General Terms PDF is missing in the site output (SITE / its pdf path);
  7. (DISPLAY_PROMPT.md 2026-12-31) a cell has no non-empty short value s (from short_final.json; the page shows it by default);
  8. (PROFILE_PROMPT.md 2026-12-31, DATA.profile from profile_data.json) a profile category is not a core category, its docs are not
     the core docs, a doc's cells are not one per row, a cell has no non-empty s, a src other than app / gt / nf, no quote list q,
     a gt_id outside a src "gt" cell, a src "gt" cell without a gt_id, or a gt_id that is not in DATA.gt.files.
Called by scripts/cancer_core.py after every apply (both export paths). Standalone: python scripts/validate_core.py [page.html]
--init writes the approved list from the current values (done once, 2026-12-30, after the fix).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APPROVED = ROOT / "docs" / "core_b_approved.json"
_DATA_LINE = re.compile(r"^const DATA = (\{.*\});\s*$", re.M)
_PAGE = re.compile(r"עמ' (\d+)(?:\s*[–-]\s*(\d+))?")
_IDX = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
SITE = ROOT.parent.parent / "polydata-review"  # the deployed site folder: index.html, pdf/dN.pdf, pdf/gt/<id>.pdf


def _bs(data: dict) -> dict:
    out: dict = {}
    for cat, core in data["core"].items():
        for cells in core["cells"].values():
            for k, c in enumerate(cells):
                if c.get("b") is not None:
                    out.setdefault(cat, {}).setdefault(str(k), set()).add(c["b"])
    return {cat: {k: sorted(v) for k, v in sorted(rows.items(), key=lambda x: int(x[0]))} for cat, rows in out.items()}


def validate(data: dict) -> list[str]:
    errs: list[str] = []
    approved = json.loads(APPROVED.read_text(encoding="utf-8"))["approved"]
    docs = {str(d["i"]): d for d in data["docs"]}
    gt = data.get("gt") or {"files": {}, "docs": {}}
    errs += _gt_files(gt)
    for cat, core in data.get("core", {}).items():
        n = len(core["rows"])
        want = {i for i, d in docs.items() if d.get("cat") == cat}
        have = set(core["cells"])
        for i in sorted(want - have, key=int):
            errs.append(f"{cat}: d{i} has no core cells")
        for i in sorted(have - want, key=int):
            errs.append(f"{cat}: cells for d{i}, which is not a {cat} doc")
        idx = core.get("idx", {})
        for i, v in idx.items():
            if v is not None and not (isinstance(v, str) and _IDX.fullmatch(v)):
                errs.append(f"{cat}: idx d{i} = {v!r}, not null / YYYY-MM")
        ok_b = approved.get(cat, {})
        for i, cells in core["cells"].items():
            pg = (docs.get(i) or {}).get("pg")
            if len(cells) != n:
                errs.append(f"{cat} d{i}: {len(cells)} cells, {n} rows")
            for k, c in enumerate(cells):
                if c.get("b") is not None and c["b"] not in ok_b.get(str(k), []):
                    errs.append(f"{cat} d{i} row {k + 1}: b {c['b']!r} not in the approved list")
                if c.get("ils") and i not in idx:
                    errs.append(f"{cat} d{i} row {k + 1}: ils cell, but d{i} has no key in core.idx")
                errs += _pages(f"{cat} d{i} row {k + 1}", " ".join(c.get("p", [])), pg)
                errs += _gt_cell(f"{cat} d{i} row {k + 1}", c, gt, i)
                if not isinstance(c.get("s"), str) or not c["s"]:
                    errs.append(f"{cat} d{i} row {k + 1}: no short value s")
        mx = core.get("matrix")
        if mx:
            nm = len(mx["rows"])
            for i, cells in mx["cells"].items():
                pg = (docs.get(i) or {}).get("pg")
                if len(cells) != nm:
                    errs.append(f"{cat} matrix d{i}: {len(cells)} cells, {nm} rows")
                for k, c in enumerate(cells):
                    text = " ".join(str(c.get(f, "")) for f in ("ref", "w", "r", "c"))
                    errs += _pages(f"{cat} matrix d{i} row {k + 1}", text, pg)
    errs += _profile(data.get("profile"), data.get("core", {}), gt)
    return errs


def _profile(prof, core: dict, gt: dict) -> list[str]:
    if prof is None:
        return []
    out = []
    for cat, pc in prof.items():
        if cat not in core:
            out.append(f"profile {cat}: not a core category")
            continue
        if set(pc["cells"]) != set(core[cat]["cells"]):
            out.append(f"profile {cat}: docs differ from the core docs")
        n = len(pc["rows"])
        for i, cells in pc["cells"].items():
            if len(cells) != n:
                out.append(f"profile {cat} d{i}: {len(cells)} cells, {n} rows")
            for k, c in enumerate(cells):
                w = f"profile {cat} d{i} row {k + 1}"
                if not isinstance(c.get("s"), str) or not c["s"]:
                    out.append(f"{w}: no short value s")
                if c.get("src") not in ("app", "gt", "nf"):
                    out.append(f"{w}: src {c.get('src')!r}")
                if not isinstance(c.get("q"), list) or not c["q"]:
                    out.append(f"{w}: no quotes q")
                if "gt_id" in c and c.get("src") != "gt":
                    out.append(f"{w}: gt_id on a src {c.get('src')!r} cell")
                if c.get("src") == "gt" and c.get("gt_id") not in gt["files"]:
                    out.append(f"{w}: gt_id {c.get('gt_id')!r} is not in DATA.gt.files")
    return out


def _gt_files(gt: dict) -> list[str]:
    out = []
    for gid, f in gt["files"].items():
        for topic, quotes in f.get("t", {}).items():
            for q in quotes:
                out += _pages(f"gt {gid} {topic}", q, f.get("pg"))
        if not (SITE / f.get("pdf", "")).is_file():
            out.append(f"gt {gid}: PDF {f.get('pdf')} missing in {SITE}")
    for i, d in gt["docs"].items():
        if "gt" in d and d["gt"] not in gt["files"]:
            out.append(f"gt docs d{i}: {d['gt']!r} is not in DATA.gt.files")
    return out


def _gt_cell(where: str, c: dict, gt: dict, i: str) -> list[str]:
    g = c.get("g")
    if not any(x.strip() for x in c.get("p", [])) and not g:
        return [f"{where}: empty p and no g"]
    if not g:
        return []
    out = []
    if c.get("k") in ("nf", "gt"):
        out.append(f"{where}: g together with k {c['k']!r}")
    fid = (gt["docs"].get(i) or {}).get("gt")
    f = gt["files"].get(fid) if fid else None
    if not fid:
        out.append(f"{where}: g, but d{i} has no gt in DATA.gt.docs")
    elif f is None:
        out.append(f"{where}: gt {fid!r} is not in DATA.gt.files")
    else:
        out += [f"{where}: topic {t!r} missing or empty in gt {fid}" for t in g if not f.get("t", {}).get(t)]
    return out


def _pages(where: str, text: str, pg) -> list[str]:
    out = []
    for a, b in _PAGE.findall(text):
        for x in filter(None, (a, b)):
            if not pg or not 1 <= int(x) <= pg:
                out.append(f"{where}: page {x} outside 1..{pg}")
    return out


def check(data: dict) -> None:
    errs = validate(data)
    if errs:
        raise SystemExit("validate_core: " + str(len(errs)) + " error(s)\n  " + "\n  ".join(errs[:60]))


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    page = Path(args[0]) if args else ROOT / "frontend" / "public" / "review.html"
    data = json.loads(_DATA_LINE.search(page.read_text(encoding="utf-8")).group(1))
    if "--init" in sys.argv:
        APPROVED.write_text(json.dumps({
            "_about": "Approved b (basis) values per core row (0-based row index), CROSS_FIX_PROMPT.md 2026-12-30 rule 9: initialised from"
                      " the values after the cross fix; a new b goes in here only when no existing basis fits. Checked by"
                      " scripts/validate_core.py.",
            "approved": _bs(data)}, ensure_ascii=False, indent=1), encoding="utf-8")
        print("approved list written:", APPROVED)
    check(data)
    print("validate_core: OK", {cat: len(c["cells"]) for cat, c in data["core"].items()})


if __name__ == "__main__":
    main()
