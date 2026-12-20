"""Refresh data/processed/review_dropped_verdicts.json from a match_documents_v2 --audit-file.

The review page shows a pair the judge dropped ("נדחה כי...") only through this side file; the
re-judge does not write it. Run after the re-judge, BEFORE reapply_manual_fixes.py --only=dropped
(which then puts the hand-fixed entries back over the refreshed ones):

  python scripts/refresh_dropped_verdicts.py data/processed/match_audit_rerun.json \
      --page-ids docs/review_page_ids_2026-12-20.txt [--dry-run]

In the audit file a judge-dropped pair is "saved": false. By default only the pairs already in the
side file are refreshed (new judge text, status "dropped"); pairs the new judge saved are removed
(the page shows the saved row instead). --add-new also adds every other dropped pair of two page
documents (169 on 2026-12-20 - the side file deliberately holds only the audited appendices' 23).
Free: no model calls.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIDE = ROOT / "data" / "processed" / "review_dropped_verdicts.json"
KEYS = ("document_id", "matched_document_id", "company_id", "status", "final_score", "auditor_verdict",
        "auditor_reasoning", "material_differences", "judge", "judge_model")


def refresh(side: list[dict], audit: list[dict], page_ids: set[str], add_new: bool = False) -> tuple[list[dict], dict[str, int]]:
    on_page = [o for o in audit if o["document_id"] in page_ids and o["matched_document_id"] in page_ids]
    existing = {(r["document_id"], r["matched_document_id"]) for r in side}
    dropped = {(o["document_id"], o["matched_document_id"]): o for o in on_page
               if not o.get("saved") and (add_new or (o["document_id"], o["matched_document_id"]) in existing)}
    saved = {(o["document_id"], o["matched_document_id"]) for o in on_page if o.get("saved")}
    kept = [r for r in side if (r["document_id"], r["matched_document_id"]) not in dropped
            and (r["document_id"], r["matched_document_id"]) not in saved]
    new = [{**{k: o.get(k) for k in KEYS}, "status": "dropped"} for o in dropped.values()]
    stats = {"before": len(side), "written_from_audit": len(new),
             "removed_now_saved": sum(1 for r in side if (r["document_id"], r["matched_document_id"]) in saved),
             "after": len(kept) + len(new)}
    return kept + new, stats


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("audit", type=Path)
    ap.add_argument("--page-ids", type=Path, required=True, help="one document id per line")
    ap.add_argument("--add-new", action="store_true", help="also add dropped page pairs not yet in the side file")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    page_ids = {line.strip() for line in args.page_ids.read_text(encoding="utf-8").splitlines() if line.strip()}
    side = json.loads(SIDE.read_text(encoding="utf-8")) if SIDE.exists() else []
    rows, stats = refresh(side, json.loads(args.audit.read_text(encoding="utf-8")), page_ids, args.add_new)
    print(stats, "(dry run, nothing saved)" if args.dry_run else "(saved)")
    if not args.dry_run:
        SIDE.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
