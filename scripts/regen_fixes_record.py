"""Rebuild the hand-fixes record (docs/agent_audit_2026-12-20_fixes.json) from the DB, for scripts/reapply_manual_fixes.py.

Collected: every QA row with a raw_response.manual_fix note and every match row with a score_breakdown.manual_fix note
from the audits since 2026-12-20; every fingerprint "manual fix field=value: why" adjustment; the dropped-verdicts side
file; and the documents whose title / appendix number was fixed by hand (listed in the record's own "documents",
kept, and updated from the DB). Match fixes the record already holds but the DB no longer has (a later re-judge
replaced them) move to "matches_superseded_by_rejudge" - reference only.

Usage: .venv/Scripts/python.exe scripts/regen_fixes_record.py [record.json] [--add-documents=id,id,...]
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sqlalchemy import select  # noqa: E402

from core.database.models import Document, DocumentFingerprint, DocumentMatch, DocumentQuestionAnswer  # noqa: E402
from core.database.session import session_scope  # noqa: E402

DEFAULT = ROOT / "docs" / "agent_audit_2026-12-20_fixes.json"
AUDIT_NOTE = re.compile(r"^2026-12-(2\d|3[01])")  # the audits from 2026-12-20 on
FP_FIX = re.compile(r"^manual fix ([a-z_]+=[^:]+:.*)$", re.S)
NOTE = ("Hand fixes of the page audits since 2026-12-20 (PDF-verified), rebuilt by scripts/regen_fixes_record.py. QA rows "
        "(raw_response.manual_fix) survive answer_question_bank --force. 'matches' = match rows hand-fixed AFTER the paid re-judge of "
        "2026-12-20 (new questions): re-apply them with scripts/reapply_manual_fixes.py after any later re-judge. "
        "'matches_superseded_by_rejudge' = the morning's match fixes, written against the old judge text: reference only (re-applying "
        "them would drop the new-question differences). 'dropped' = the full current review_dropped_verdicts.json. 'documents' = "
        "appendix titles / numbers fixed by hand (client QA round 14).")


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = Path(args[0]) if args else DEFAULT
    add_docs = next((a.split("=", 1)[1].split(",") for a in sys.argv[1:] if a.startswith("--add-documents=")), [])
    old = json.loads(out.read_text(encoding="utf-8"))
    qa, ms, fps, docs = [], [], {}, []
    for f in old.get("fingerprints", []):
        fps[(f["document_id"], f["fix"].split("=", 1)[0])] = f
    with session_scope() as s:
        for r in s.scalars(select(DocumentQuestionAnswer)):
            note = ((r.raw_response or {}).get("manual_fix") or "") if isinstance(r.raw_response, dict) else ""
            if AUDIT_NOTE.match(note):
                qa.append({"document_id": r.document_id, "question_id": r.question_id, "question_scope": r.question_scope,
                           "status": r.status, "answer_text": r.answer_text, "evidence_text": r.evidence_text,
                           "evidence_page": r.evidence_page, "why": note})
        for r in s.scalars(select(DocumentMatch)):
            note = (r.score_breakdown or {}).get("manual_fix") or ""
            if AUDIT_NOTE.match(note):
                ms.append({"document_id": r.document_id, "matched_document_id": r.matched_document_id,
                           "auditor_reasoning": r.auditor_reasoning, "material_differences": r.material_differences, "why": note})
        for r in s.scalars(select(DocumentFingerprint)):
            for adj in (r.raw_features or {}).get("sanity_adjustments") or []:
                m = FP_FIX.match(adj)
                if m:
                    fps[(r.document_id, m.group(1).split("=", 1)[0])] = {"document_id": r.document_id, "fix": m.group(1)}
        for doc_id in [d["document_id"] for d in old.get("documents", [])] + add_docs:
            if any(d["document_id"] == doc_id for d in docs):
                continue
            r = s.get(Document, doc_id)
            if r is None:
                print("missing document:", doc_id)
                continue
            prev = next((d for d in old.get("documents", []) if d["document_id"] == doc_id), {})
            docs.append({"document_id": doc_id, "appendix_name": r.appendix_name, "appendix_number": list(r.appendix_number or []),
                         "why": prev.get("why", "")})
    dropped = json.loads((ROOT / "data" / "processed" / "review_dropped_verdicts.json").read_text(encoding="utf-8"))
    qa.sort(key=lambda x: (x["document_id"], x["question_id"]))
    ms.sort(key=lambda x: (x["document_id"], x["matched_document_id"]))
    cur = {(m["document_id"], m["matched_document_id"]) for m in ms}
    sup, seen = [], set()
    for m in old.get("matches", []) + old.get("matches_superseded_by_rejudge", []):
        k = (m["document_id"], m["matched_document_id"])
        if k not in cur and k not in seen:
            seen.add(k)
            sup.append(m)
    new = {"note": NOTE, "qa": qa, "matches": ms, "matches_superseded_by_rejudge": sup,
           "fingerprints": sorted(fps.values(), key=lambda f: (f["document_id"], f["fix"])), "dropped": dropped, "documents": docs}
    out.write_text(json.dumps(new, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    oldq = {(x["document_id"], x["question_id"]) for x in old.get("qa", [])}
    newq = {(x["document_id"], x["question_id"]) for x in qa}
    print("qa", len(old.get("qa", [])), "->", len(qa), "| matches", len(old.get("matches", [])), "->", len(ms),
          "| fingerprints", len(old.get("fingerprints", [])), "->", len(fps), "| documents", len(old.get("documents", [])), "->", len(docs),
          "| dropped", len(dropped))
    print("old qa no longer in the DB:", oldq - newq or "none")


if __name__ == "__main__":
    main()
