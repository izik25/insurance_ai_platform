"""#11 Direct 92/01 (d15) pair cards from its policy terms (client blind audit, 2026-12-28).

The judge read d15 as a disclosure summary: its pair sides say consultations are "לא מוזכר / לא מכוסה" though §3 p.5 (and the p.2
table) pays one consultation before and one after the surgery with the agreement surgeon in full, and its death payment (§5 p.7,
80,000 ₪) lacks the condition that the insured was over 21 at death. This rewrites d15's side of every pair (both directions), the
summary sentences that repeat the error, and carries the short forms (review_condensed.json) and the side-by-side summary points
(review_summary_points.json) to the new texts' keys. The deductible "כמפורט בדף פרטי הביטוח" is neutralized by the export's own
guardrail (validation.fix_schedule_deductible), here too so the stored text says the same. Idempotent; no OpenAI cost.

  $PY scripts/build_d15_pair_fixes.py [--dry-run]
  $PY scripts/reapply_manual_fixes.py docs/d15_pair_fixes_2026-12-28.json --only=matches
"""
from __future__ import annotations

import copy
import json
from types import SimpleNamespace
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from sqlalchemy import or_, select  # noqa: E402

from core.database.models import DocumentMatch  # noqa: E402
from core.database.session import session_scope  # noqa: E402
from core.questions.validation import SCHEDULE_DEDUCTIBLE, deductible_in_schedule, fix_schedule_deductible  # noqa: E402
from export_review_data import _CONDENSED_FILE, _DROPPED_FILE, _POINTS_FILE, _sha  # noqa: E402
from split_review_summaries import key_of  # noqa: E402

D15 = "directinsurance:directinsurance/health/6372.pdf"
OUT = ROOT / "docs" / "d15_pair_fixes_2026-12-28.json"
TAG = "d15 pair fixes 2026-12-28 (#11 blind audit: §3 consultations, §5 age over 21, schedule deductible)"

CONSULT = "מכוסה: התייעצות אחת לפני הניתוח ואחת אחריו עם מנתח ההסכם שמבצע אותו – מלוא העלות לפי ההסכם (סעיף 3, עמ' 5)."
CONSULT_SH = {"has": True, "pts": ["התייעצות אחת לפני הניתוח ואחת אחריו", "עם מנתח ההסכם שמבצע את הניתוח", "מלוא העלות לפי ההסכם"]}
CONSULT_NOAGR = ("התייעצות מכוסה עם מנתח ההסכם שמבצע את הניתוח – אחת לפני ואחת אחריו, מלוא העלות לפי ההסכם (סעיף 3, עמ' 5); "
                 "התייעצות אצל רופא שלא בהסכם אינה מפורטת בנספח.")
CONSULT_NOAGR_SH = {"pts": ["התייעצות עם מנתח ההסכם: אחת לפני ואחת אחרי, מלוא העלות", "רופא שלא בהסכם: לא מפורט בנספח"]}
CONSULT_TESTS = ("התייעצות אחת לפני הניתוח ואחת אחריו עם מנתח ההסכם שמבצע אותו – מלוא העלות לפי ההסכם (סעיף 3, עמ' 5); בדיקות "
                 "תקופתיות אינן מפורטות בנספח.")
CONSULT_TESTS_SH = {"pts": ["התייעצות אחת לפני ואחת אחרי עם מנתח ההסכם, מלוא העלות", "בדיקות תקופתיות: לא מפורט בנספח"]}
CONSULT_PT = "התייעצות אחת לפני ואחת אחרי הניתוח עם מנתח ההסכם, מלוא העלות"
AGE = "בתנאי שגיל המבוטח במועד פטירתו עלה על 21"
AGE_PT = "גיל המבוטח במועד פטירתו מעל 21"

_CONSULT = re.compile(r"התייע|ייעוץ")
_LACKS = re.compile(r"לא\s+(?:מוזכר|הוזכר|מכוס|צוי|צוינ|נמצא|מפורט)|^\s*אין(?!\s+השתתפות)|אין\s+(?:כיסוי|מגבלה)")
_NON_AGREEMENT = re.compile(r"ללא\s+הסכם|שלא\s+בהסכם|ללא\s+הסדר|שלא\s+בהסדר")
DEATH_LABEL = "פיצוי מוות (גיל מעל 21)"
_DEATH_SUM = re.compile(r"80,000\s*(?:₪|ש[\"״]ח)")
_DED = re.compile(r"השתתפות")
_DED_NOT = re.compile(r"החזר|שב.ן|ויתור")

# The judge's summary sentences that repeat the error, each with its correction (one before and one after with the agreement surgeon).
_D15_CONS = "בביטוח ישיר אחת לפני ואחת אחרי הניתוח עם מנתח ההסכם"
SENTENCES = [
    ("כמו התייעצויות (ב-AIG) או", f"כמו התייעצויות (בשניהם; {_D15_CONS}) או"),
    ("אך רק אצל הכשרה יש כיסוי להתייעצויות עם רופא מומחה (עד שלוש בשנה).",
     f"ובשניהם יש כיסוי להתייעצויות (בהכשרה עד שלוש בשנה עם רופא מומחה, {_D15_CONS})."),
    ("אין השתתפות עצמית, ויש כיסוי להתייעצויות;", f"אין השתתפות עצמית, ויש כיסוי לשלוש התייעצויות בשנה ({_D15_CONS});"),
    ("(מוות עקב ניתוח בישיר, התייעצות בהכשרה)", "(מוות עקב ניתוח בישיר)"),
    ("בעוד בהכשרה יש כיסוי ל-3 התייעצויות בשנה;", f"בעוד בהכשרה יש כיסוי ל-3 התייעצויות בשנה ({_D15_CONS});"),
    ("ואילו אצל הראל יש כיסוי להתייעצות אגב ניתוח (עד 3 בשנה) שאינו מוזכר אצל ביטוח ישיר.",
     f"ואילו אצל הראל יש כיסוי להתייעצות אגב ניתוח עד 3 בשנה ({_D15_CONS})."),
    ('אצל מנורה יש בנוסף החזר השתתפות עצמית בניתוח שבוצע במסגרת שב"ן והתייעצויות עם רופא מומחה.',
     'אצל מנורה יש בנוסף החזר השתתפות עצמית בניתוח שבוצע במסגרת שב"ן; בהתייעצויות – במנורה עם רופא מומחה, ' + _D15_CONS + "."),
    ("בעוד שבהפניקס יש כיסוי מובנה להתייעצויות עם רופא מומחה (עד 3 בשנה), ואין השתתפות עצמית כלל.",
     f"בעוד שבהפניקס יש כיסוי מובנה להתייעצויות עם רופא מומחה (עד 3 בשנה; {_D15_CONS}), ואין בה השתתפות עצמית (בביטוח ישיר "
     "ההשתתפות העצמית כמפורט בדף פרטי הביטוח)."),
    ("בישיר לא צוין הגבלה כמותית", "בישיר אחת לפני ואחת אחרי הניתוח עם מנתח ההסכם, במלוא העלות לפי ההסכם"),
    ("בישיר לא צוין תקרה או מגבלה כמותית להתייעצות;", "בישיר התייעצות אחת לפני ואחת אחרי הניתוח עם מנתח ההסכם, במלוא העלות לפי ההסכם;"),
    ("בפניקס יש כיסוי להתייעצות עם רופא מומחה עד 3 פעמים בשנה, שאינו מוזכר אצל ביטוח ישיר,",
     f"בפניקס יש כיסוי להתייעצות עם רופא מומחה עד 3 פעמים בשנה ({_D15_CONS}),"),
    ("בהפניקס יש כיסוי להתייעצות עם רופא מומחה לפני ואחרי הניתוח ובדיקות תקופתיות, ובישיר לא צוין.",
     "בשניהם יש כיסוי להתייעצות לפני הניתוח ואחריו (בביטוח ישיר עם מנתח ההסכם שמבצע אותו); בהפניקס יש גם בדיקות תקופתיות, "
     "שאינן מפורטות בביטוח ישיר."),
]


def fix_reasoning(r: str | None) -> str | None:
    if not r:
        return r
    for old, new in SENTENCES:
        if old in r and new not in r:
            r = r.replace(old, new)
    return r


def fix_side(topic: str, text: str, other: str) -> tuple[str, dict | None]:
    """d15's side of one difference -> (new text, its short form or None to keep the old one)."""
    t = text or ""
    if _DED.search(topic) and not _DED_NOT.search(topic) and deductible_in_schedule(t):
        return fix_schedule_deductible(t), {"pts": [SCHEDULE_DEDUCTIBLE]}
    if _CONSULT.search(topic) and (_LACKS.search(t) or not t.strip()) and t not in (CONSULT, CONSULT_NOAGR, CONSULT_TESTS):
        if re.search(r"בדיקות\s+תקופתיות", topic + " " + other):
            return CONSULT_TESTS, CONSULT_TESTS_SH
        if _NON_AGREEMENT.search(topic):
            return CONSULT_NOAGR, CONSULT_NOAGR_SH
        if not _CONSULT.search(t) and t.strip() and not _LACKS.search(t):
            return t, None
        return CONSULT, CONSULT_SH
    if _CONSULT.search(t) and _LACKS.search(t) and not _CONSULT.search(topic) and "התייעצות אחת לפני" not in t:
        # a bundle topic ("כיסויים נוספים") whose d15 side says consultations are missing
        return re.sub(r"[^.;]*התייע[^.;]*", "התייעצות אחת לפני הניתוח ואחת אחריו עם מנתח ההסכם – מלוא העלות", t, count=1), None
    if _DEATH_SUM.search(t) and "21" not in t:
        return _DEATH_SUM.sub(lambda m: f"{m.group(0)} ({AGE})", t, count=1), None
    return t, None


def fix_points(pts: list[str]) -> list[str]:
    out = []
    for p in pts:
        if _CONSULT.search(p) and _LACKS.search(p):
            p = CONSULT_PT
        elif _DEATH_SUM.search(p) and "21" not in p:
            p = _DEATH_SUM.sub(lambda m: f"{m.group(0)} ({AGE_PT})", p, count=1)
        out.append(p)
    return out


def fix_sp(sp, d15_is_a: bool):
    """The side-by-side summary points ([{t, a, b}], "=" when the same): d15's side of each, the same rules."""
    sp = copy.deepcopy(sp)
    k = "a" if d15_is_a else "b"
    for p in sp if isinstance(sp, list) else sp.get("pts") or []:
        v = p.get(k)
        if not v or v == "=":
            continue
        if _CONSULT.search(p.get("t", "") + " " + v) and _LACKS.search(v):
            p[k] = CONSULT_PT
        elif _DEATH_SUM.search(v) and "21" not in v:
            p[k] = _DEATH_SUM.sub(lambda m: f"{m.group(0)} ({AGE_PT})", v, count=1)
    return sp


def main() -> None:
    dry = "--dry-run" in sys.argv
    cond = json.loads(_CONDENSED_FILE.read_text(encoding="utf-8"))
    ok = cond["ok"]
    points = json.loads(_POINTS_FILE.read_text(encoding="utf-8"))
    pok = points["ok"]
    html = (ROOT / "frontend" / "public" / "review.html").read_text(encoding="utf-8")
    data = json.loads(re.search(r"^const DATA = (.*);$", html, re.M).group(1))
    docs, cos = data["docs"], data["companies"]
    by_id = {d["id"]: d for d in docs}
    rec = {"note": f"{TAG}. Built by scripts/build_d15_pair_fixes.py.", "matches": []}
    n_side = n_r = n_sp = 0
    # the judge's dropped verdicts are shown too (closest rejected candidate, data/processed/review_dropped_verdicts.json: Ayalon
    # א"ל1 vs d15), so their d15 sides are fixed in that file
    dropped = json.loads(_DROPPED_FILE.read_text(encoding="utf-8")) if _DROPPED_FILE.exists() else []
    drop_rows = [SimpleNamespace(**r, _rec=r) for r in dropped if D15 in (r.get("document_id"), r.get("matched_document_id"))]
    n_drop = 0
    with session_scope() as s:
        rows = s.scalars(select(DocumentMatch).where(or_(DocumentMatch.document_id == D15, DocumentMatch.matched_document_id == D15))).all()
        for m in [*rows, *drop_rows]:
            if m.document_id not in by_id or m.matched_document_id not in by_id:
                continue
            a, b = by_id[m.document_id], by_id[m.matched_document_id]
            a_co, b_co = cos.get(a["coId"], a["coId"]), cos.get(b["coId"], b["coId"])
            if a_co == b_co:
                a_co, b_co = f"{a_co} (נספח {a.get('num') or a['name']})", f"{b_co} (נספח {b.get('num') or b['name']})"
            d15_is_a = m.document_id == D15
            side, other_side, sh_side = ("document_a", "document_b", "as") if d15_is_a else ("document_b", "document_a", "bs")
            old_r, old_diffs = m.auditor_reasoning, m.material_differences or []
            new_diffs = copy.deepcopy(old_diffs)
            for x in new_diffs:
                t0 = x.get(side) or ""
                t1, sh = fix_side(x.get("topic") or "", t0, x.get(other_side) or "")
                if t1 != t0:
                    n_side += 1
                    x[side] = t1
                    old_sh = ok.get(_sha(t0))
                    if sh is None and old_sh:
                        sh = {**old_sh, "pts": fix_points(old_sh.get("pts") or [])}
                    if sh and sh.get("nums") and _DEATH_SUM.search(t1):  # the death figure keeps its age condition
                        sh = {**sh, "nums": [{**n, "l": DEATH_LABEL if n.get("l") == "פיצוי מוות" else n.get("l")} for n in sh["nums"]]}
                    if sh is not None:
                        ok[_sha(t1)] = sh
            new_r = fix_reasoning(old_r)
            if new_r != old_r:
                n_r += 1
                if old_r and _sha(old_r) in ok:
                    rs = copy.deepcopy(ok[_sha(old_r)])
                    if isinstance(rs.get("pts"), list):
                        rs["pts"] = fix_points(rs["pts"])
                    ok[_sha(new_r)] = rs
            if new_diffs == old_diffs and new_r == old_r:
                continue
            old_key = key_of({"r": old_r, "diffs": old_diffs}, a_co, b_co)
            new_key = key_of({"r": new_r, "diffs": new_diffs}, a_co, b_co)
            if old_key in pok and new_key not in pok:
                pok[new_key] = fix_sp(pok[old_key], d15_is_a)
                n_sp += 1
            if hasattr(m, "_rec"):
                m._rec["auditor_reasoning"], m._rec["material_differences"] = new_r, new_diffs
                n_drop += 1
                continue
            rec["matches"].append({"document_id": m.document_id, "matched_document_id": m.matched_document_id,
                                   "auditor_reasoning": new_r, "material_differences": new_diffs, "why": TAG})
    print(f"{len(rec['matches'])} pairs + {n_drop} dropped verdicts, {n_side} sides, {n_r} summaries, {n_sp} summary-point sets re-keyed")
    if not dry:
        if rec["matches"] or not OUT.exists():  # a re-run after the DB took the fixes keeps the record of them
            OUT.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        _CONDENSED_FILE.write_text(json.dumps(cond, ensure_ascii=False), encoding="utf-8")
        _POINTS_FILE.write_text(json.dumps(points, ensure_ascii=False), encoding="utf-8")
        if n_drop:
            _DROPPED_FILE.write_text(json.dumps(dropped, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
