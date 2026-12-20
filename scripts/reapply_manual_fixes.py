"""Re-apply PDF-verified hand fixes from a fixes record (e.g. docs/agent_audit_2026-12-20_fixes.json).

A re-judge restores old judge texts from the reply cache, so document_matches hand fixes are lost; run this after it.
QA rows are restored too (manual_fix answers survive answer_question_bank --force, but a fresh DB would not have them).
Fingerprint and dropped-verdict fixes are only listed: apply them by hand (see the record's note).

Usage: .venv/Scripts/python.exe scripts/reapply_manual_fixes.py docs/agent_audit_2026-12-20_fixes.json [--dry-run]
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import select  # noqa: E402

from core.database.models import DocumentMatch, DocumentQuestionAnswer  # noqa: E402
from core.database.session import session_scope  # noqa: E402


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        sys.exit(__doc__)
    dry = "--dry-run" in sys.argv
    rec = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    done = {"qa": 0, "qa_missing": 0, "matches": 0, "matches_missing": 0}
    with session_scope() as s:
        for q in rec.get("qa", []):
            r = s.scalars(select(DocumentQuestionAnswer).where(
                DocumentQuestionAnswer.document_id == q["document_id"],
                DocumentQuestionAnswer.question_id == q["question_id"])).one_or_none()
            if r is None:
                done["qa_missing"] += 1
                print("missing QA row:", q["document_id"], q["question_id"])
                continue
            r.status, r.answer_text, r.evidence_text = q["status"], q["answer_text"], q["evidence_text"]
            raw = dict(r.raw_response or {}) if isinstance(r.raw_response, dict) else {}
            raw["manual_fix"] = q["why"]
            r.raw_response = raw
            done["qa"] += 1
        for m in rec.get("matches", []):
            r = s.scalars(select(DocumentMatch).where(
                DocumentMatch.document_id == m["document_id"],
                DocumentMatch.matched_document_id == m["matched_document_id"])).one_or_none()
            if r is None:
                done["matches_missing"] += 1
                print("missing match row:", m["document_id"], "->", m["matched_document_id"])
                continue
            r.auditor_reasoning, r.material_differences = m["auditor_reasoning"], m["material_differences"]
            sb = dict(r.score_breakdown or {})
            sb["manual_fix"] = m["why"]
            r.score_breakdown = sb
            done["matches"] += 1
        if dry:
            s.rollback()
    print(done, "(dry run, nothing saved)" if dry else "(saved)")
    for f in rec.get("fingerprints", []):
        print("apply by hand - fingerprint:", f["document_id"], f["fix"])
    if rec.get("dropped"):
        print(f"apply by hand - {len(rec['dropped'])} dropped-verdict entries: compare with data/processed/review_dropped_verdicts.json")


if __name__ == "__main__":
    main()
