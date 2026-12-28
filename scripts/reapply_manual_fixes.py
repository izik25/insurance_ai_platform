"""Re-apply PDF-verified hand fixes from a fixes record (e.g. docs/agent_audit_2026-12-20_fixes.json).

A re-judge restores old judge texts from the reply cache, so document_matches hand fixes are lost; run this after it.
QA rows are restored too (manual_fix answers survive answer_question_bank --force, but a fresh DB would not have them).
Fingerprint fixes ("field=value: why") are applied too - build_fingerprints.py recomputes every fingerprint from
the profile and would otherwise undo them (6 of the 78 page documents, checked 2026-12-20). The record's
"dropped" entries replace the same pairs in data/processed/review_dropped_verdicts.json (other entries are kept).
A QA row the DB lacks (a question added by hand, e.g. surgeries.shaban_deductible_refund, 2026-12-23) is inserted;
"documents" restores hand-fixed appendix titles and numbers (link texts, cut-off titles - client QA round 14).
A QA entry's optional "pages" sets raw_response.pages (the extra cited pages; [] removes them).
The record is rebuilt from the DB by scripts/regen_fixes_record.py.

Usage: .venv/Scripts/python.exe scripts/reapply_manual_fixes.py docs/agent_audit_2026-12-20_fixes.json [--dry-run]
           [--only=qa,fingerprints,matches,dropped,documents]
--only restores just those parts - the re-run order (docs/rerun_runbook.md) restores fingerprints BEFORE the judge
and matches/dropped only AFTER the judge's own output was scored with scripts/eval_gold_set.py.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import select  # noqa: E402

from core.database.models import Document, DocumentFingerprint, DocumentMatch, DocumentQuestionAnswer  # noqa: E402
from core.database.session import session_scope  # noqa: E402
from core.knowledge_base.registry import DEFAULT_VERSION  # noqa: E402

PARTS = {"qa", "fingerprints", "matches", "dropped", "documents"}


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        sys.exit(__doc__)
    dry = "--dry-run" in sys.argv
    parts = set(PARTS)
    for a in sys.argv[1:]:
        if a.startswith("--only="):
            parts = set(a.split("=", 1)[1].split(","))
            unknown = parts - PARTS
            if unknown:
                sys.exit(f"unknown --only part(s): {sorted(unknown)}")
    rec = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    rec = {k: (v if k not in PARTS or k in parts else []) for k, v in rec.items()}
    done = {"qa": 0, "qa_inserted": 0, "matches": 0, "matches_missing": 0, "fingerprints": 0, "fingerprints_missing": 0, "dropped": 0,
            "documents": 0, "documents_missing": 0}
    with session_scope() as s:
        for q in rec.get("qa", []):
            r = s.scalars(select(DocumentQuestionAnswer).where(
                DocumentQuestionAnswer.document_id == q["document_id"],
                DocumentQuestionAnswer.question_id == q["question_id"])).one_or_none()
            if r is None:
                r = DocumentQuestionAnswer(document_id=q["document_id"], question_id=q["question_id"],
                                           question_bank_version=DEFAULT_VERSION, question_scope=q.get("question_scope") or "category")
                s.add(r)
                done["qa_inserted"] += 1
                print("inserted QA row:", q["document_id"], q["question_id"])
            r.status, r.answer_text, r.evidence_text = q["status"], q["answer_text"], q["evidence_text"]
            if "evidence_page" in q:
                r.evidence_page = q["evidence_page"]
            raw = dict(r.raw_response or {}) if isinstance(r.raw_response, dict) else {}
            raw["manual_fix"] = q["why"]
            # more pages the answer cites (shown as extra page links; client 2026-12-28 grounding QA: an answer over two pages)
            if "pages" in q:
                if q["pages"]:
                    raw["pages"] = sorted({int(x) for x in q["pages"]})
                else:
                    raw.pop("pages", None)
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
        for f in rec.get("fingerprints", []):
            field, value, why = parse_fingerprint_fix(f["fix"])
            r = s.scalars(select(DocumentFingerprint).where(DocumentFingerprint.document_id == f["document_id"])).one_or_none()
            if r is None:
                done["fingerprints_missing"] += 1
                print("missing fingerprint:", f["document_id"])
                continue
            setattr(r, field, value)
            raw = dict(r.raw_features or {})
            raw["sanity_adjustments"] = [x for x in raw.get("sanity_adjustments") or [] if not x.startswith(f"manual fix {field}=")]
            raw["sanity_adjustments"].append(f"manual fix {field}={value}: {why}")
            r.raw_features = raw
            done["fingerprints"] += 1
        for d in rec.get("documents", []):
            r = s.get(Document, d["document_id"])
            if r is None:
                done["documents_missing"] += 1
                print("missing document:", d["document_id"])
                continue
            r.appendix_name = d["appendix_name"]
            if d.get("appendix_number") is not None:
                r.appendix_number = d["appendix_number"]
            done["documents"] += 1
        if dry:
            s.rollback()
    if rec.get("dropped"):
        side = Path(__file__).resolve().parents[1] / "data" / "processed" / "review_dropped_verdicts.json"
        rows = json.loads(side.read_text(encoding="utf-8")) if side.exists() else []
        fixed = {(d["document_id"], d["matched_document_id"]): d for d in rec["dropped"]}
        rows = [r for r in rows if (r["document_id"], r["matched_document_id"]) not in fixed] + list(fixed.values())
        done["dropped"] = len(fixed)
        if not dry:
            side.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(done, "(dry run, nothing saved)" if dry else "(saved)")


_FP_FIX = re.compile(r"^\s*([a-z_]+)=([^:]+):\s*(.*)$", re.S)
_FP_FIELDS = {"waiting_period_days", "qualifying_period_days", "survival_period_days", "min_entry_age",
              "max_entry_age", "termination_age", "benefit_amount_max", "maximum_benefit", "deductible_amount"}


def parse_fingerprint_fix(fix: str) -> tuple[str, int | float | None, str]:
    """"survival_period_days=7: why" -> ("survival_period_days", 7, "why")."""
    m = _FP_FIX.match(fix)
    if not m or m.group(1) not in _FP_FIELDS:
        raise ValueError(f"unreadable fingerprint fix: {fix!r}")
    raw = m.group(2).strip()
    value = None if raw == "None" else (float(raw) if "." in raw else int(raw))
    return m.group(1), value, m.group(3).strip()


if __name__ == "__main__":
    main()
