"""Score the pipeline's OWN output against the PDF-verified gold checks.

Hand fixes hide model errors: a protected QA row keeps its hand-fixed answer
and reapply_manual_fixes.py overwrites the judge's rows. To learn whether a
code/prompt change really fixed a pattern, score what the model produced:

  QA      --qa-source model   protected rows -> raw_response["latest_model_answer"]
                              (written by answer_question_bank.py --force), others -> answer_text
          --qa-source db      what is saved now (hand fixes included) - sanity check of the gold file
  judge   --matches AUDIT.json   the --audit-file of match_documents_v2.py, BEFORE reapply
          --matches db           saved rows + data/processed/review_dropped_verdicts.json

Usage:
  python scripts/eval_gold_set.py docs/gold_checks_2026-12-20.json --qa-source db --matches db
  python scripts/eval_gold_set.py docs/gold_checks_2026-12-20.json --qa-source model --matches data/processed/match_audit_rerun.json

Exit code 1 when any check fails (missing data is reported, not failed).
Free: reads the DB and files only, no model calls.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

from core.database.models import DocumentMatch, DocumentQuestionAnswer  # noqa: E402
from core.database.session import session_scope  # noqa: E402

DROPPED = ROOT / "data" / "processed" / "review_dropped_verdicts.json"
FIXES = ROOT / "docs" / "agent_audit_2026-12-20_fixes.json"


def hand_fixed_pairs() -> set[tuple[str, str]]:
    """Pairs whose rows were PDF-checked by hand - a bad row there means the gold check or the fix is wrong."""
    if not FIXES.exists():
        return set()
    rec = json.loads(FIXES.read_text(encoding="utf-8"))
    return {(m["document_id"], m["matched_document_id"]) for m in rec.get("matches", []) + rec.get("dropped", [])}


def qa_text(row: DocumentQuestionAnswer, source: str, since: str | None) -> tuple[str | None, str]:
    """(answer text or None, where it came from)."""
    raw = row.raw_response or {}
    if source == "model" and raw.get("manual_fix"):
        latest = raw.get("latest_model_answer")
        if not latest:
            return None, "hand-fixed row with no fresh model answer (run answer_question_bank --force first)"
        if since and (latest.get("answered_at") or "") < since:
            return None, f"shadow model answer is older than --since {since}"
        return latest.get("answer_text") or "", "latest_model_answer"
    if source == "model" and since and row.created_date and row.created_date.isoformat() < since:
        return None, f"answer row is older than --since {since} (not re-answered)"
    return row.answer_text or "", "answer_text"


def check_qa(session, checks: list[dict], source: str, since: str | None = None) -> list[tuple[str, dict, str]]:
    results = []
    for c in checks:
        row = session.scalars(
            select(DocumentQuestionAnswer).where(
                DocumentQuestionAnswer.document_id == c["doc"],
                DocumentQuestionAnswer.question_id == c["question_id"],
            )
        ).first()
        if row is None:
            results.append(("MISSING", c, "no answer row (new question not answered yet?)"))
            continue
        text, origin = qa_text(row, source, since)
        if text is None:
            results.append(("MISSING", c, origin))
            continue
        problems = [f"missing /{p}/" for p in c["must"] if not re.search(p, text, re.M)]
        problems += [f"has /{p}/" for p in c["must_not"] if re.search(p, text, re.M)]
        results.append(("FAIL" if problems else "PASS", c, "; ".join(problems) + (f" | {origin}: {text[:220]}" if problems else "")))
    return results


def load_rows(matches: str) -> dict[tuple[str, str], list[dict]]:
    rows: dict[tuple[str, str], list[dict]] = {}
    if matches == "db":
        with session_scope() as s:
            for r in s.scalars(select(DocumentMatch)):
                rows[(r.document_id, r.matched_document_id)] = list(r.material_differences or [])
        if DROPPED.exists():
            for d in json.loads(DROPPED.read_text(encoding="utf-8")):
                rows.setdefault((d["document_id"], d["matched_document_id"]), list(d.get("material_differences") or []))
    else:
        for o in json.loads(Path(matches).read_text(encoding="utf-8")):
            rows[(o["document_id"], o["matched_document_id"])] = list(o.get("material_differences") or [])
    return rows


def check_matches(rows: dict, checks: list[dict]) -> list[tuple[str, dict, str]]:
    fixed = hand_fixed_pairs()
    results = []
    for c in checks:
        pairs = [k for k in rows if c["doc"] in k and (c["partner"] == "*" or c["partner"] in k)]
        if not pairs:
            results.append(("MISSING", c, "no compared pair"))
            continue
        hits = []
        for k in pairs:
            for d in rows[k]:
                side = d.get("document_a", "") if k[0] == c["doc"] else d.get("document_b", "")
                whole = f'{d.get("topic", "")} {d.get("document_a", "")} {d.get("document_b", "")}'
                if c["row_regex"] and not re.search(c["row_regex"], whole):
                    continue
                if c["side_regex"] and not re.search(c["side_regex"], side, re.M):
                    continue
                other = k[1] if k[0] == c["doc"] else k[0]
                mark = "[HAND-FIXED PAIR] " if k in fixed else ""
                hits.append(f'{mark}{other.split("/")[-1][:30]} | {d.get("topic", "")} | {side[:160]}')
        if c["kind"] == "no_row":
            ok = not hits
            hits.sort(key=lambda h: not h.startswith("[HAND"))
            detail = "" if ok else f"{len(hits)} bad row(s) in {len(pairs)} pair(s): " + " || ".join(hits[:3])
        else:
            ok = bool(hits)
            detail = "" if ok else "the expected difference row is missing"
        results.append(("PASS" if ok else "FAIL", c, detail))
    return results


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("gold", type=Path)
    ap.add_argument("--qa-source", choices=["model", "db"], default="model")
    ap.add_argument("--matches", default=None, help="'db' or the path of a match_documents_v2 --audit-file")
    ap.add_argument("--since", default=None, help="ISO date/time of the re-run: older model answers count as MISSING, not scored")
    ap.add_argument("--json-out", type=Path, default=None)
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    gold = json.loads(args.gold.read_text(encoding="utf-8"))
    with session_scope() as s:
        results = [("qa", *r) for r in check_qa(s, gold["qa"], args.qa_source, args.since)]
    if args.matches:
        results += [("match", *r) for r in check_matches(load_rows(args.matches), gold["matches"])]

    counts: dict[str, int] = {}
    for kind, status, c, detail in results:
        counts[status] = counts.get(status, 0) + 1
        where = c.get("question_id") or f'vs {c.get("partner_name")}'
        line = f"[{status:7}] {kind:5} {c['name']} | {where} | pattern {c['pattern']}"
        print(line + (f"\n          {detail}" if detail and status != "PASS" else ""))
    print("\nTOTAL:", counts, f"(QA source={args.qa_source}, matches={args.matches or 'not checked'})")
    if args.json_out:
        args.json_out.write_text(json.dumps(
            [{"kind": k, "status": st, "name": c["name"], "pattern": c["pattern"], "detail": d} for k, st, c, d in results],
            ensure_ascii=False, indent=1), encoding="utf-8")
    return 1 if counts.get("FAIL") else 0


if __name__ == "__main__":
    raise SystemExit(main())
