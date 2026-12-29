"""Core-row comparison for the cancer category (client, 2026-12-29, batch 1) and critical illness (batch 2, same day).

Replaces the free clause-to-clause pair-card alignment for cancer appendices only: a fixed list of 22 core rows, each cell
written by hand from that appendix's own PDF (docs/cancer_core_2026-12-29.json: value + clause + page; "לא נמצא בנספח";
"מפנה לתנאים הכלליים (...)"). Nothing is generated or matched here: this only copies the file into the page's DATA.core, keyed
by category, so the page (review.html `coreFor` / `coreTable`) renders the cancer overview and cancer pair cards from it.
Batch 2 adds docs/ci_core_2026-12-29.json (critical illness, 24 rows) on the same model; each file is one category.

Usage: python scripts/cancer_core.py [page.html]   (also called at the end of export_review_data.py, both paths)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRCS = [ROOT / "docs" / "cancer_core_2026-12-29.json", ROOT / "docs" / "ci_core_2026-12-29.json"]
_DATA_LINE = re.compile(r"^const DATA = (\{.*\});\s*$", re.M)
_CITE = re.compile(r"\(((?:[^()]|\([^()]*\))*?)עמ' (\d+)(?:–\d+)?\)")


def load(path: Path) -> dict:
    src = json.loads(path.read_text(encoding="utf-8"))
    n = len(src["rows"])
    for i, cells in src["cells"].items():
        if len(cells) != n:
            raise SystemExit(f"d{i}: {len(cells)} cells, expected {n}")
        for k, c in enumerate(cells):
            text = " ".join(c["p"])
            kind = c.get("k", "val")
            if kind == "val" and not _CITE.search(text):
                raise SystemExit(f"d{i} row {k + 1}: a value with no clause / page citation")
            if kind == "gt" and not text.startswith("מפנה לתנאים הכלליים"):
                raise SystemExit(f"d{i} row {k + 1}: gt cell must start with 'מפנה לתנאים הכלליים'")
            if kind == "nf" and not text.startswith("לא נמצא בנספח"):
                raise SystemExit(f"d{i} row {k + 1}: nf cell must start with 'לא נמצא בנספח'")
            if ("n" in c) != ("b" in c) or ("n" in c and not src["rows"][k].get("num")):
                raise SystemExit(f"d{i} row {k + 1}: n / b only together and only on a numeric row")
    return src


def apply(data: dict) -> list:
    return [_apply_one(data, load(path)) for path in SRCS]


def _apply_one(data: dict, src: dict) -> dict:
    pg = {str(d["i"]): d.get("pg") for d in data["docs"]}
    for i, cells in src["cells"].items():
        for k, c in enumerate(cells):
            for m in _CITE.finditer(" ".join(c["p"])):
                for n in re.findall(r"עמ' (\d+)(?:–(\d+))?", m.group(0)):  # every cited page, ranges too
                    for x in filter(None, n):
                        if pg.get(i) and int(x) > pg[i]:
                            raise SystemExit(f"d{i} row {k + 1}: page {x} > {pg[i]} pages")
    data.setdefault("core", {})[src["cat"]] = {"rows": src["rows"], "cells": src["cells"]}
    return {"cat": src["cat"], "docs": len(src["cells"]), "rows": len(src["rows"])}


def main() -> None:
    page = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "frontend" / "public" / "review.html"
    html = page.read_text(encoding="utf-8")
    m = _DATA_LINE.search(html)
    data = json.loads(m.group(1))
    print("core rows:", apply(data))
    blob = json.dumps(data, ensure_ascii=False, separators=(", ", ": "))
    page.write_text(html[: m.start(1)] + blob + html[m.end(1):], encoding="utf-8", newline="")


if __name__ == "__main__":
    main()
