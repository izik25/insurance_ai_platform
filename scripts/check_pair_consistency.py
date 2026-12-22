"""Check every comparison pair on the review page against the two appendices' own answers.

Free - no PDF, no model call. See core/matching/pair_consistency.py for what each
check catches (page audit round 12, 2026-12-22).

    python scripts/check_pair_consistency.py frontend/public/review.html \
        --report data/processed/pair_consistency_report.json

Exit code 1 when anything is found (so it can gate a run - runbook section 7).
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.matching.pair_consistency import check_page  # noqa: E402


def load_page(path: str) -> dict:
    html = Path(path).read_text(encoding="utf-8")
    m = re.search(r"^const DATA = (\{.*\});\s*$", html, re.M)
    if not m:
        raise SystemExit(f"no DATA line in {path}")
    return json.loads(m.group(1))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("page")
    ap.add_argument("--report")
    ap.add_argument("--kind", action="append", help="only these kinds (number/polarity/same/missing)")
    a = ap.parse_args()
    data = load_page(a.page)
    docs = data["docs"]
    found = check_page(data)
    seen, uniq = set(), []
    for x in found:
        k = (x.kind, x.f, x.t, x.doc, x.where, x.claim)
        if k not in seen:
            seen.add(k)
            uniq.append(x)
    if a.kind:
        uniq = [x for x in uniq if x.kind in a.kind]

    def name(i):
        return f"{docs[i]['co']} {docs[i]['num']}" if i is not None else "-"

    for x in uniq:
        print(f"[{x.kind}] {name(x.f)} -> {name(x.t)} | {name(x.doc)} | {x.where} | {x.claim} | {x.detail}")
    print(dict(collections.Counter(x.kind for x in uniq)), "pairs:", len({(min(x.f, x.t), max(x.f, x.t)) for x in uniq}))
    if a.report:
        Path(a.report).write_text(json.dumps([x.as_dict() for x in uniq], ensure_ascii=False, indent=1), encoding="utf-8")
    return 1 if uniq else 0


if __name__ == "__main__":
    raise SystemExit(main())
