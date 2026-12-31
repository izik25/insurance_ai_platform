"""Apply an approved list of core short-value changes to short_final.json (client, FIX_SAMPLE_PROMPT.md 2026-12-31).

    python scripts/apply_core_s_changes.py docs/core_s_changes_2026-12-31.json

Every change is [cat, doc, row (0-based), old s, new s, source]. The current value must equal old exactly (else nothing is written);
a value already equal to new is left as it is (re-running is safe). Then rebuild the page with scripts/cancer_core.py.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHORT = ROOT / "short_final.json"


def main() -> None:
    changes = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["changes"]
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


if __name__ == "__main__":
    main()
