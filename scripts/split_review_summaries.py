"""Split every judge summary on the review page into side-by-side points.

Client, 2026-12-13: the summary table's top rows (verdict, event, payment,
summary) were one cell across both columns, so the parallel appendix's column
looked empty and only "מנגנון תשלום זהה" was written. Wanted instead: the
selected appendix's column states the thing ("פיצוי חד-פעמי"), the parallel's
column says "זהה" - or "שונה" and what it has instead.

For each outcome (a judged pair A -> B) the model turns the summary and the
material differences into points:

  {"t": topic, "a": what A has (short), "b": "=" when B has the same, else what B has}

The first two points are always the insured event and the payment mechanism.
A point is kept only if every number in it appears in the source texts.
Nothing in the database changes: a side file keyed by a hash of the inputs,
attached to the page by export_review_data.py as o.sp.

Usage: python scripts/split_review_summaries.py PAGE.html [--limit N] [--dry]
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from openai import AsyncOpenAI  # noqa: E402

from condense_review_texts import _NUM, _norm, _value_in_source, source_numbers  # noqa: E402
from core.config.settings import get_settings  # noqa: E402

OUT = ROOT / "data" / "processed" / "review_summary_points.json"
_DATA_LINE = re.compile(r"^const DATA = (\{.*\});\s*$", re.M)
MODEL = "gpt-4.1"
EVENT, PAY = "אירוע מבוטח", "מנגנון תשלום"

PROMPT = """אתה מכין טבלת השוואה בין שני נספחי ביטוח, נספח A ונספח B. הקורא רואה שתי עמודות: בעמודה של A כתוב מה יש בנספח A, ובעמודה של B כתוב "זהה" או מה שונה.
תקבל: שמות החברות של A ושל B, סיכום השוואה שכתב בודק, ורשימת הבדלים מהותיים (נושא, מה ב-A, מה ב-B).
שים לב: בסיכום החברות מוזכרות בשמן - התאם כל עובדה לצד הנכון לפי שם החברה.

החזר JSON: {"pts": [{"t": "נושא", "a": "מה יש ב-A", "b": "=" או "מה יש ב-B"}, ...]}

כללים מחייבים:
1. הנקודה הראשונה: t="אירוע מבוטח" - מה מזכה בתגמול ב-A (2-8 מילים, למשל "גילוי סרטן ראשון").
   הנקודה השנייה: t="מנגנון תשלום" - איך משולם התגמול ב-A (למשל "פיצוי חד-פעמי בסכום הביטוח", "שיפוי הוצאות", "תשלום חודשי").
2. אחריהן 2-6 נקודות - העיקר מהסיכום ומההבדלים: מה שזהה בשניהם ומה ששונה (תקופות, גילים, סכומים, כיסויים נוספים, חריגים בולטים). בלי לחזור על נקודה.
3. b="=" כשב-B אותו דבר בדיוק (גם אם הניסוח שונה). אחרת b = מה יש ב-B, באותו סגנון קצר. כשרק לצד אחד יש משהו - בצד השני "אין" או "לא מוזכר" (לפי מה שהטקסט אומר).
4. a ו-b: 2-12 מילים, טלגרפי, מספרים בספרות. אסור להוסיף מידע שאינו בקלט, ואסור לשנות מספר.
5. t: 1-3 מילים. העדף מהרשימה: אירוע מבוטח, מנגנון תשלום, סכום הביטוח, תקופת אכשרה, תקופת המתנה, תקופת הישרדות, גיל כניסה, גיל סיום הכיסוי, השתתפות עצמית, תקרת תגמול, מספר תביעות, כיסויים נוספים, חריגים, הגדרת המחלה, ספק / נותן שירות, החזר / שיפוי. אחרת נושא קצר משלך.
6. עברית בלבד."""


def sha(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def source_of(o: dict) -> str:
    """All the text a pair's points may draw on."""
    parts = [o.get("r") or ""]
    for x in o.get("diffs") or []:
        parts += [x.get("topic") or "", x.get("document_a") or "", x.get("document_b") or ""]
    return "\n".join(parts)


def key_of(o: dict, a_co: str, b_co: str) -> str:
    """Only the judge's own texts: the short forms attached beside them (as/bs) must not change the key."""
    diffs = [[x.get("topic"), x.get("document_a"), x.get("document_b")] for x in o.get("diffs") or []]
    return sha(json.dumps([a_co, b_co, o.get("r") or "", diffs], ensure_ascii=False))


def check(src: str, out) -> str | None:
    if not isinstance(out, dict) or not isinstance(out.get("pts"), list):
        return "no pts"
    pts = out["pts"]
    if len(pts) < 2:
        return "too few points"
    nums = source_numbers(src, keep_refs=True)
    for p in pts:
        if not isinstance(p, dict) or not all(isinstance(p.get(k), str) and p[k].strip() for k in ("t", "a", "b")):
            return f"bad point {p!r}"
        for k in ("a", "b"):
            for tok in _NUM.findall(p[k]):
                n = _norm(tok)
                written = n in nums or tok in src  # or as a word: "שלוש התייעצויות" -> 3
                if not written and not (re.fullmatch(r"\d+(?:\.\d+)?", n) and _value_in_source(float(n), src, nums)):
                    return f"number {tok} not in source"
        if len(p["a"]) > 180 or len(p["b"]) > 180:
            return "point too long"
    if pts[0]["t"] != EVENT or pts[1]["t"] != PAY:
        return "event/payment points missing"
    return None


async def run(items: dict[str, dict], cache: dict, limit: int | None, dry: bool) -> None:
    todo = [k for k in items if k not in cache.get("ok", {}) and k not in cache.get("bad", {})]
    if limit:
        todo = todo[:limit]
    print(f"{len(items)} pairs, {len(todo)} to split")
    if dry or not todo:
        return
    client = AsyncOpenAI(api_key=get_settings().openai_api_key, timeout=120, max_retries=1)
    sem = asyncio.Semaphore(8)
    usage = [0, 0]

    async def one(k: str, attempt: int = 0) -> None:
        it = items[k]
        async with sem:
            try:
                r = await client.chat.completions.create(
                    model=MODEL, temperature=0, response_format={"type": "json_object"},
                    messages=[{"role": "system", "content": PROMPT},
                              {"role": "user", "content": json.dumps(it["payload"], ensure_ascii=False)}],
                )
                err = None
            except Exception as e:  # noqa: BLE001
                err = e
        if err is not None:
            print(f"failed (attempt {attempt + 1}): {type(err).__name__}: {str(err)[:200]}", flush=True)
            if attempt < 2:
                await asyncio.sleep(5 * (attempt + 1))
                return await one(k, attempt + 1)
            return
        usage[0] += r.usage.prompt_tokens; usage[1] += r.usage.completion_tokens
        try:
            out = json.loads(r.choices[0].message.content)
        except json.JSONDecodeError:
            out = None
        why = check(it["src"], out)
        if why:
            cache.setdefault("bad", {})[k] = {"why": why, "out": out}
        else:
            cache.setdefault("ok", {})[k] = [{kk: p[kk].strip() for kk in ("t", "a", "b")} for p in out["pts"]]

    await asyncio.gather(*(one(k) for k in todo))
    print(f"tokens in {usage[0]:,} out {usage[1]:,} (~${usage[0] * 2e-6 + usage[1] * 8e-6:.2f})")


def _pair(data: dict, o: dict) -> tuple[str, str] | None:
    """The two company labels the prompt names A and B (with the appendix when both are the same company)."""
    if not o.get("r"):
        return None
    docs, cos = data["docs"], data["companies"]
    a, b = docs[o["f"]], docs[o["t"]]
    a_co, b_co = cos.get(a["coId"], a["coId"]), cos.get(b["coId"], b["coId"])
    if a_co == b_co:
        a_co, b_co = f"{a_co} (נספח {a.get('num') or a['name']})", f"{b_co} (נספח {b.get('num') or b['name']})"
    return a_co, b_co


def collect_key(data: dict, o: dict) -> str | None:
    """The side-file key of an outcome (None when it has no summary) - used by export_review_data.py."""
    pr = _pair(data, o)
    return key_of(o, *pr) if pr else None


def collect(data: dict) -> dict[str, dict]:
    items = {}
    for o in data["outcomes"]:
        pr = _pair(data, o)
        if not pr:
            continue
        a_co, b_co = pr
        payload = {"A": a_co, "B": b_co, "סיכום": o["r"],
                   "הבדלים": [{"נושא": x.get("topic"), "A": x.get("document_a"), "B": x.get("document_b")} for x in o.get("diffs") or []]}
        items.setdefault(key_of(o, a_co, b_co), {"payload": payload, "src": source_of(o)})
    return items


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("page", type=Path)
    p.add_argument("--limit", type=int)
    p.add_argument("--dry", action="store_true")
    p.add_argument("--retry-bad", action="store_true")
    args = p.parse_args()
    data = json.loads(_DATA_LINE.search(args.page.read_text(encoding="utf-8")).group(1))
    cache = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"ok": {}, "bad": {}}
    if args.retry_bad:
        cache["bad"] = {}
    items = collect(data)
    asyncio.run(run(items, cache, args.limit, args.dry))
    if not args.dry:
        OUT.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    ok = sum(k in cache["ok"] for k in items); bad = sum(k in cache.get("bad", {}) for k in items)
    print(f"split {ok}/{len(items)}, rejected {bad}")
    for k in list(cache.get("bad", {}))[:5]:
        print("  bad:", cache["bad"][k]["why"])


if __name__ == "__main__":
    main()
