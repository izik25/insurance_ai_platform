"""Apply approved core-cell changes to the build sources (client, FIX_SAMPLE_PROMPT.md / FIX_ALL_PROMPT.md 2026-12-31).

    python scripts/apply_core_s_changes.py docs/core_s_changes_2026-12-31.json            # [cat, doc, row, old s, new s, source]
    python scripts/apply_core_s_changes.py --patch docs/core_fix_all_2026-12-31.json       # the client's patch: {cat, id, ci, s?, k: null?, n?, b?}
    python scripts/apply_core_s_changes.py --patch docs/core_fix_ref_2026-12-31.json       # TOP3_PROMPT.md: the same, plus ils

Change list: the current s must equal old exactly (else nothing is written); a value already equal to new is left (re-running is safe).
Patch: s goes to short_final.json; "k": null removes k, n / b are set, in the category's source file (SRCS of scripts/cancer_core.py). A
cell that gains n / b is written {.., s, n, b} (s before n / b, the key order of the client's patch; scripts/cancer_core.py then sets the
same s from short_final.json in place). Before writing, the page's DATA must be the patch's starting state (sha256 of
JSON.stringify(DATA) + ";", "before_sha256_stringify" or one of "start_sha256_accepted"); every cell's state before the patch is saved
in the patch file ("before", for the validators). Then rebuild the page with scripts/cancer_core.py.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHORT = ROOT / "short_final.json"
PAGE = ROOT / "frontend" / "public" / "review.html"
sys.path.insert(0, str(ROOT / "scripts"))
from cancer_core import SRCS  # noqa: E402


_JS_SHA = ("const fs=require('fs'),c=require('crypto');const h=fs.readFileSync(process.argv[1],'utf8'),m=h.indexOf('const DATA = ');"
           "const D=JSON.parse(h.slice(m+13,h.indexOf('\\n',m)).replace(/;\\s*$/,''));"
           "process.stdout.write(c.createHash('sha256').update(JSON.stringify(D)+';','utf8').digest('hex'))")


def _js_sha(page: Path = PAGE) -> str:
    """sha256(JSON.stringify(DATA) + ";") computed by Node itself (the client's definition; Python's json differs on numbers)."""
    return subprocess.run(["node", "-e", _JS_SHA, str(page)], capture_output=True, text=True, check=True).stdout.strip()


def _page_data() -> dict:
    html = PAGE.read_text(encoding="utf-8")
    m = re.search(r"^const DATA = (\{.*\});\s*$", html, re.M)
    return json.loads(m.group(1))


def _changes(path: Path) -> None:
    changes = json.loads(path.read_text(encoding="utf-8"))["changes"]
    data = json.loads(SHORT.read_text(encoding="utf-8"))
    done = 0
    for cat, doc, row, old, new, _src in changes:
        cur = data[cat][str(doc)][row]
        if cur == new:
            continue
        if cur != old:
            raise SystemExit(f"{cat} d{doc} c{row}: current {cur!r} is not the approved old value {old!r}; nothing written")
        data[cat][str(doc)][row] = new
        done += 1
    SHORT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="")
    print(f"{done} of {len(changes)} values changed in short_final.json")


class _Source:
    """One category source file: rewritten whole when it round-trips with indent=1, else edited one cell line at a time."""

    def __init__(self, path: Path):
        self.path, self.raw = path, path.read_text(encoding="utf-8")
        self.nl = "\r\n" if "\r\n" in self.raw else "\n"
        self.text = self.raw.replace("\r\n", "\n")
        self.data = json.loads(self.text)
        self.whole = json.dumps(self.data, ensure_ascii=False, indent=1) == self.text
        self.lines = None if self.whole else self.text.split("\n")

    def cell(self, doc: str, ci: int) -> dict:
        return self.data["cells"][doc][ci]

    def set_cell(self, doc: str, ci: int, new: dict) -> None:
        old = self.data["cells"][doc][ci]
        self.data["cells"][doc][ci] = new
        if self.whole:
            return
        # the cell's own line: the ci-th object line after "<doc>": [ inside "cells"
        start = next(k for k, ln in enumerate(self.lines) if ln.strip() == '"cells": {')
        head = next(k for k in range(start, len(self.lines)) if self.lines[k].strip() == f'"{doc}": [')
        objs = [k for k in range(head + 1, len(self.lines)) if self.lines[k].lstrip().startswith("{")][: ci + 1]
        k = objs[ci]
        ln = self.lines[k]
        body, comma = (ln.rstrip()[:-1], ",") if ln.rstrip().endswith(",") else (ln.rstrip(), "")
        if json.loads(body) != old:
            raise SystemExit(f"{self.path.name} d{doc} c{ci}: the line found is not the cell")
        self.lines[k] = ln[: len(ln) - len(ln.lstrip())] + json.dumps(new, ensure_ascii=False) + comma

    def write(self) -> None:
        out = json.dumps(self.data, ensure_ascii=False, indent=1) if self.whole else "\n".join(self.lines)
        if json.loads(out) != self.data:
            raise SystemExit(f"{self.path.name}: written text does not parse back to the data")
        self.path.write_text(out.replace("\n", self.nl), encoding="utf-8", newline="")


def _patch(path: Path) -> None:
    spec = json.loads(path.read_text(encoding="utf-8"))
    data = _page_data()
    start = _js_sha()
    if start not in [spec["before_sha256_stringify"], *spec.get("start_sha256_accepted", [])] and "before" not in spec:
        raise SystemExit(f"DATA sha256 {start} is not the patch's starting state; nothing written")
    short = json.loads(SHORT.read_text(encoding="utf-8"))
    srcs = {}
    for f in SRCS:
        s = _Source(f)
        srcs[s.data["cat"]] = s
    before = []
    for it in spec["patch"]:
        cat, doc, ci = it["cat"], str(it["id"]), it["ci"]
        page_cell = data["core"][cat]["cells"][doc][ci]
        before.append({"fields": {k: page_cell[k] for k in ("s", "k", "n", "b", "ils") if k in page_cell}, "keys": list(page_cell)})
        src = srcs[cat]
        cell = dict(src.cell(doc, ci))
        if "s" in it:
            short[cat][doc][ci] = it["s"]
        new = {k: v for k, v in cell.items() if not (k == "k" and it.get("k", 0) is None)}
        if ("n" in it or "b" in it) and not ("n" in cell or "b" in cell):
            new["s"] = it.get("s", page_cell["s"])  # the key order of the client's patch: s before n / b
        if "n" in it:
            new["n"] = it["n"]
        if "b" in it:
            new["b"] = it["b"]
        if "ils" in it:
            new["ils"] = it["ils"]
        if new != cell:
            src.set_cell(doc, ci, new)
    if "before" not in spec:
        spec["before"] = before
        path.write_text(json.dumps(spec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    for s in srcs.values():
        s.write()
    SHORT.write_text(json.dumps(short, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="")
    print(f"{len(spec['patch'])} patch items written to short_final.json and the core sources (start sha256 {start[:16]}…)")


def main() -> None:
    if sys.argv[1] == "--patch":
        _patch(Path(sys.argv[2]))
    else:
        _changes(Path(sys.argv[1]))


if __name__ == "__main__":
    main()
