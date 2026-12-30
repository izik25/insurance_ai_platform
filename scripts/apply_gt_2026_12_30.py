"""GT_PROMPT.md (client, 2026-12-30): the General Terms (תנאים כלליים) in the core-row tables.

Input: docs/gt_2026-12-30.json - the JSON block at the end of GT_PROMPT.md, extracted verbatim by code (--extract), never typed.
  gt         12 General Terms files: title, edition, url, pg, sha256, pdf (served at /pdf/gt/<id>.pdf), t = topic -> quotes
  docs       d.i -> {gt} (the file that applies), {gt, note} (a point mismatch) or {missing} (no matching file found)
  add_rows   cat -> rows appended to DATA.core[cat].rows (cancer: row 24, "חריגים כלליים נוספים")
  cells      cat -> doc -> row (0-based) -> cell: merged into the existing cell - p replaced, k and g set as given, k removed
             when not given; n, b and ils kept. A cell of a new row is created from the given object.
This script changes the core source files (docs/*_core_*.json) once; scripts/cancer_core.py copies docs/gt_2026-12-30.json into
DATA.gt on every build. Run once: python scripts/apply_gt_2026_12_30.py [--extract GT_PROMPT.md]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GT = ROOT / "docs" / "gt_2026-12-30.json"
FILES = {"health.critical_illness.cancer": ROOT / "docs" / "cancer_core_2026-12-29.json",
         "health.critical_illness.general": ROOT / "docs" / "ci_core_2026-12-29.json",
         "health.surgeries.israel": ROOT / "docs" / "surg_core_2026-12-29.json",
         "health.transplants": ROOT / "docs" / "trans_core_2026-12-30.json"}
KEEP = ("n", "b", "ils")
# each core file keeps its own layout (indent unit, one line per cell / row, trailing newline): only the changed cells show in git
STYLE = {"health.critical_illness.cancer": (2, True), "health.critical_illness.general": (1, True),
         "health.surgeries.israel": (1, False), "health.transplants": (1, False)}


def _leaf(v) -> bool:
    return not isinstance(v, (dict, list)) or isinstance(v, list) and all(not isinstance(x, (dict, list)) for x in v)


def _dump(v, u: int, ind: int = 0) -> str:
    """json with the inner leaf objects / lists on one line (the hand-written core files' layout)."""
    sp = " " * ind
    if ind and (isinstance(v, dict) and all(_leaf(x) for x in v.values()) or isinstance(v, list) and _leaf(v)):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, dict):
        return "{\n" + ",\n".join(f"{sp}{' ' * u}{json.dumps(k, ensure_ascii=False)}: {_dump(x, u, ind + u)}"
                                   for k, x in v.items()) + "\n" + sp + "}"
    if isinstance(v, list):
        return "[\n" + ",\n".join(f"{sp}{' ' * u}{_dump(x, u, ind + u)}" for x in v) + "\n" + sp + "]" if v else "[]"
    return json.dumps(v, ensure_ascii=False)


def write(cat: str, src: dict) -> None:
    u, compact = STYLE[cat]
    text = _dump(src, u) + "\n" if compact else json.dumps(src, ensure_ascii=False, indent=1)
    FILES[cat].write_text(text, encoding="utf-8")


def extract(md: Path) -> None:
    blocks = re.findall(r"```json\s*\n(.*?)```", md.read_text(encoding="utf-8"), re.S)
    GT.write_text(json.dumps(json.loads(blocks[-1]), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main() -> None:
    if "--extract" in sys.argv:
        extract(Path(sys.argv[sys.argv.index("--extract") + 1]))
    fix = json.loads(GT.read_text(encoding="utf-8"))
    srcs = {cat: json.loads(p.read_text(encoding="utf-8")) for cat, p in FILES.items()}
    if any(c.get("g") for src in srcs.values() for cells in src["cells"].values() for c in cells):
        raise SystemExit("already applied (the core files carry g): run once, on the files before the fix")

    n_cells = sum(len(rows) for docs in fix["cells"].values() for rows in docs.values())
    n_quotes = sum(len(q) for f in fix["gt"].values() for q in f["t"].values())
    if (len(fix["gt"]), n_cells, n_quotes) != (12, 216, 266):
        raise SystemExit(f"expected 12 files / 216 cells / 266 quotes, got {len(fix['gt'])} / {n_cells} / {n_quotes}")

    old_n = {cat: len(src["rows"]) for cat, src in srcs.items()}
    for cat, rows in fix["add_rows"].items():
        srcs[cat]["rows"].extend(rows)

    for cat, docs in fix["cells"].items():
        src = srcs[cat]
        for d, by_row in docs.items():
            row = src["cells"][d]
            for i, cell in sorted(by_row.items(), key=lambda x: int(x[0])):
                i = int(i)
                if i >= old_n[cat]:  # a cell of a new row: created from the given object
                    if i != len(row):
                        raise SystemExit(f"{cat} d{d}: new row {i + 1} out of order")
                    row.append(dict(cell))
                    continue
                old = row[i]
                new = {k: old[k] for k in KEEP if k in old}
                new["p"] = cell["p"]
                for k in ("k", "g"):
                    if k in cell:
                        new[k] = cell[k]
                row[i] = {k: new[k] for k in ("p", "k", "g", "n", "b", "ils") if k in new}

    for cat, src in srcs.items():
        n = len(src["rows"])
        bad = {d: len(c) for d, c in src["cells"].items() if len(c) != n}
        if bad:
            raise SystemExit(f"{cat}: docs with a wrong cell count {bad}")
        write(cat, src)
        print(cat, "rows", n, "docs", len(src["cells"]))


if __name__ == "__main__":
    main()
