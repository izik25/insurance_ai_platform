"""CROSS_FIX_PROMPT.md (2026-12-30): apply the prompt's JSON block and the rebuilt d58 / d59 / d69 cells to the core files.

Inputs (both in docs/, both loaded by code - nothing typed by hand into the core files):
  cross_fix_2026-12-30.json          the JSON block at the end of CROSS_FIX_PROMPT.md, extracted verbatim by --extract
  cross_fix_rebuild_2026-12-30.txt   d58 / d59 / d69 rebuilt from their full-text PDFs (one paragraph per line, see _parse)
Order: rows (rename + 3 added rows) -> cells (whole-cell replacement) -> rebuilt docs (own PDF) -> rebuilt_cells (exact) ->
rebuilt_nb (the only n/b on those docs) -> core_idx (stored as "idx") -> ils_cells (ils: true). All indices are 0-based.
Run once: python scripts/apply_cross_fix_2026_12_30.py [--extract CROSS_FIX_PROMPT.md]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "docs" / "cross_fix_2026-12-30.json"
REBUILD = ROOT / "docs" / "cross_fix_rebuild_2026-12-30.txt"
FILES = {"health.surgeries.israel": ROOT / "docs" / "surg_core_2026-12-29.json",
         "health.transplants": ROOT / "docs" / "trans_core_2026-12-30.json"}
NF = "לא נמצא בנספח"


def extract(md: Path) -> None:
    blocks = re.findall(r"```json\s*\n(.*?)```", md.read_text(encoding="utf-8"), re.S)
    FIX.write_text(json.dumps(json.loads(blocks[-1]), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _parse(text: str) -> dict:
    """=== <cat> <doc> / R<n> (1-based row) / K nf|gt / P <paragraph> / MX / M<n> nf | M<n> <status> | <ref> | <c>"""
    out, cur, row = {}, None, None
    for line in text.splitlines():
        if not line.strip():
            continue
        if line.startswith("=== "):
            cat, doc = line[4:].split()
            cur = out.setdefault(cat, {}).setdefault(doc, {"cells": {}, "matrix": {}})
        elif re.fullmatch(r"R\d+", line):
            row = cur["cells"].setdefault(int(line[1:]) - 1, {"p": []})
        elif line.startswith("K "):
            row["k"] = line[2:].strip()
        elif line.startswith("P "):
            row["p"].append(line[2:])
        elif line == "MX":
            row = None
        elif re.match(r"M\d+ ", line):
            num, rest = line.split(" ", 1)
            if rest.strip() == "nf":
                cell = {"s": NF}
            else:
                s, ref, c = (x.strip() for x in rest.split(" | ", 2))
                cell = {"s": s, "c": c, "ref": ref}
            cur["matrix"][int(num[1:]) - 1] = cell
        else:
            raise SystemExit(f"cannot parse: {line[:60]}")
    return out


def main() -> None:
    if "--extract" in sys.argv:
        extract(Path(sys.argv[sys.argv.index("--extract") + 1]))
    fix = json.loads(FIX.read_text(encoding="utf-8"))
    rebuilt = _parse(REBUILD.read_text(encoding="utf-8"))
    srcs = {cat: json.loads(p.read_text(encoding="utf-8")) for cat, p in FILES.items()}

    if any("idx" in src for src in srcs.values()):
        raise SystemExit("already applied (the core files carry idx): run once, on the files before the fix")
    for cat, r in fix["rows"].items():
        rows = srcs[cat]["rows"]
        for i, label in r.get("rename", {}).items():
            rows[int(i)]["l"] = label
        rows.extend(r.get("add", []))

    for cat, docs in fix["cells"].items():
        cells = srcs[cat]["cells"]
        for d, by_row in docs.items():
            for i, cell in by_row.items():
                row = cells[d]
                while len(row) <= int(i):
                    row.append(None)
                row[int(i)] = cell

    for cat, docs in rebuilt.items():
        src = srcs[cat]
        n, nm = len(src["rows"]), len(src["matrix"]["rows"])
        for d, part in docs.items():
            given = fix["rebuilt_cells"][cat][d]
            row = [None] * n
            for i, cell in part["cells"].items():
                row[i] = {k: v for k, v in cell.items() if k != "k" or v != "val"}
            for i, cell in given.items():
                row[int(i)] = cell
            missing = [i + 1 for i, c in enumerate(row) if c is None]
            if missing:
                raise SystemExit(f"{cat} d{d}: rows {missing} neither rebuilt nor given")
            nb = fix["rebuilt_nb"][cat][d]
            for i, c in enumerate(row):
                if str(i) in given:
                    continue
                c.pop("n", None), c.pop("b", None)
                if str(i) in nb:
                    c.update(nb[str(i)])
            if len(part["matrix"]) != nm:
                raise SystemExit(f"{cat} d{d}: matrix {len(part['matrix'])} rows, expected {nm}")
            src["cells"][d] = row
            src["matrix"]["cells"][d] = [part["matrix"][i] for i in range(nm)]

    for cat, idx in fix["core_idx"].items():
        srcs[cat]["idx"] = idx

    for cat, docs in fix["ils_cells"].items():
        for d, rows in docs.items():
            for i in rows:
                srcs[cat]["cells"][d][i]["ils"] = True

    for cat, src in srcs.items():
        n = len(src["rows"])
        bad = {d: len(c) for d, c in src["cells"].items() if len(c) != n or None in c}
        if bad:
            raise SystemExit(f"{cat}: docs with a wrong cell count {bad}")
        FILES[cat].write_text(json.dumps(src, ensure_ascii=False, indent=1), encoding="utf-8")
        print(cat, "rows", n, "docs", len(src["cells"]))


if __name__ == "__main__":
    main()
