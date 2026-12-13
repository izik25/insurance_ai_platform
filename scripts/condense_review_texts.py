"""Condense the review page's long texts into numbers, yes/no and short points.

Client, 2026-12-13: the comparison was "like reading the appendix itself".
Every answer shown on the page (and every judge summary / long difference
side) gets a short form next to it:

  has  - true/false: the thing exists or not (for "is there ...?" questions)
  nums - [{l: label, v: number, u: unit}]: every figure the text gives
  pts  - short telegraphic points for what cannot be a number or yes/no

Nothing in the database changes: the short forms are a side file keyed by a
hash of the source text, and the page keeps the full wording one click away.
A short form is kept only if it passes checks that it adds and loses nothing:
every number it shows appears in the source, every number in the source
appears in it (section references aside), and its yes/no agrees with an
answer that opens with "אין"/"לא"/"כן"/"יש". Otherwise the page shows the
original text, as before.

Usage: python scripts/condense_review_texts.py PAGE.html [--limit N] [--dry]
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from openai import AsyncOpenAI  # noqa: E402

from core.config.settings import get_settings  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "data" / "processed" / "review_condensed.json"
_DATA_LINE = re.compile(r"^const DATA = (\{.*\});\s*$", re.M)
MODEL = "gpt-4.1"
UNITS = ("₪", "$", "€", "%", "ימים", "חודשים", "שנים", "גיל", "פעמים", "טיפולים", "ניתוחים", "לילות", "שעות", "ק\"מ", "מ\"מ", "")

PROMPT = """אתה מתמצת טקסטים מנספחי ביטוח לטבלת השוואה בין חברות. המטרה: שהקורא יראה מספרים, כן/לא ונקודות קצרות - לא פסקאות.
לכל פריט קלט (מפתח -> שאלה + טקסט) החזר אובייקט JSON:
{"has": true/false/null, "nums": [{"l": "תווית קצרה", "v": מספר, "u": "יחידה"}], "pts": ["נקודה קצרה", ...]}

כללים מחייבים:
1. אסור להוסיף שום מידע שאינו בטקסט, ואסור לשנות מספר. אסור להשמיט מידע מהותי: כל תנאי, חריג, סכום, תקופה ותקרה שבטקסט חייבים להופיע (כמספר או כנקודה).
2. nums: כל מספר שהטקסט נותן (סכום, אחוז, ימים, חודשים, שנים, גיל, מספר פעמים) - כמספר במקום טקסט. v מספר בלבד (בלי פסיקים), בדיוק כפי שכתוב; אל תמיר יחידות (3 חודשים נשאר 3 חודשים, לא 90 ימים). "מיליון" -> 1000000. u אחת מ: """ + ", ".join(u for u in UNITS if u) + """, או "" למספר בלי יחידה (BMI, ציון). l = למה המספר שייך, 1-5 מילים (למשל "ניתוח בחו״ל", "תקרה לטיפול", "אכשרה"). אם מספר שייך לתת-כיסוי מסוים - ציין אותו ב-l.
3. has: רק כשהשאלה היא "האם יש/קיים ..." או שהתשובה היא למעשה כן/לא. true = קיים, false = אין. אחרת null. "אין X למעט Y" -> has=false ו-Y כנקודה או מספר.
4. pts: מה שלא נכנס למספר או לכן/לא - נקודות קצרות, 2-10 מילים כל אחת, בלי מילות קישור מיותרות, בלי לחזור על מה שכבר ב-nums. רשימות (חריגים, תנאי תביעה, מסמכים) - נקודה לכל פריט, כולם, בלי "וכו'". אין צורך בנקודות אם nums/has אומרים הכול.
5. הפניות לסעיפים ("סעיף 2.3") אפשר להשמיט. מילים כמו "המבוטח", "בהתאם לתנאי הפוליסה" - להשמיט כשאינן מוסיפות.
6. עברית בלבד בתוויות ובנקודות.
החזר אובייקט JSON אחד: {"<מפתח>": {...}, ...} עם כל המפתחות שקיבלת."""

# Hebrew number words the model may turn into digits ("שלושה חודשים" -> 3).
_WORDS = {
    1: ("אחד", "אחת", "שנה", "חודש", "יום", "פעם"), 2: ("שניים", "שתיים", "שני", "שתי", "שנתיים", "חודשיים", "יומיים", "פעמיים"),
    3: ("שלוש",), 4: ("ארבע",), 5: ("חמש",), 6: ("שש",), 7: ("שבע",), 8: ("שמונה",), 9: ("תשע",), 10: ("עשר",),
    11: ("אחת עשרה", "אחד עשר"), 12: ("שתים עשרה", "שנים עשר"), 20: ("עשרים",), 30: ("שלושים",), 40: ("ארבעים",),
    50: ("חמישים", "מחצית"), 60: ("שישים",), 90: ("תשעים",), 100: ("מאה",), 1000: ("אלף",),
}
_WORDS[0.5] = ("חצי", "מחצית")
for _n, _w in {1: "ראשון", 2: "שני", 3: "שליש", 4: "רביע", 5: "חמיש", 6: "שיש", 7: "שביע", 8: "שמיני", 9: "תשיע", 10: "עשירי"}.items():
    _WORDS[_n] = _WORDS.get(_n, ()) + (_w,)
_LIST_MARK = re.compile(r"(?:^|(?<=\n)|(?<=;\s)|(?<=:\s)|(?<=\.\s))\s*\(?\d{1,2}(?:[.)]|\.\d{1,2}(?:\.\d{1,2})*)(?=\s)|\(\d{1,2}\)")
_SECTION_REF = re.compile(r"(?:סעיף|סעיפים|פרק|פרקים|עמוד|עמודים|תקנה|ס['׳]ק)\s*\d+(?:\.\d+)*(?:\s*(?:,|-|–|ו-?)\s*\d+(?:\.\d+)*(?![\d.])(?!\s*%))*")
_NUM = re.compile(r"\d+(?:[.,]\d+)*")
# A law's year ("התשס\"ח-2008"), "as of July 2018" or a date is not a figure the comparison needs.
_YEAR_OR_DATE = re.compile(r"\b\d{1,2}[./]\d{1,2}[./]\d{2,4}\b|\b(?:19[5-9]\d|20[0-3]\d)\b")


def sha(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def _ns(v) -> str:
    """A number as the source would write it: 1000000 not 1e+06, 2.5 not 2.50."""
    f = float(v)
    return str(int(f)) if f.is_integer() else f"{f:.6f}".rstrip("0").rstrip(".")


def _norm(tok: str) -> str:
    """'1,000,000' -> '1000000'; '2.5' stays; trailing '.0' dropped."""
    t = tok.replace(",", "")
    return _ns(t) if re.fullmatch(r"\d+(?:\.\d+)?", t) else t


def source_numbers(text: str, keep_refs: bool = False) -> set[str]:
    """keep_refs: every number written in the text (what a short form may show);
    else only the figures it must show (no list markers, clause numbers, years)."""
    t = text if keep_refs else _LIST_MARK.sub(" ", text)
    t = t if keep_refs else _YEAR_OR_DATE.sub(" ", _SECTION_REF.sub(" ", t))
    out = set()
    for m in _NUM.finditer(t):
        tok = m.group(0)
        if tok.count(".") > 1:  # "2.3.1" - a clause number
            continue
        out.add(_norm(tok))
    return out


def _value_in_source(v: float, text: str, nums: set[str]) -> bool:
    s = _ns(v)
    if s in nums:
        return True
    for mult, word in ((1_000_000, "מיליון"), (1000, "אלף")):
        if word in text and v % mult == 0 and _ns(v / mult) in nums:
            return True
        if word in text and v == mult:
            return True
    f = float(s)
    key = int(f) if f.is_integer() else f
    return any(w in text for w in _WORDS.get(key, ()))


_NO = re.compile(r"^\s*(?:אין|לא)\s")
_YES = re.compile(r"^\s*(?:כן|יש)[\s,.:]")


def check(text: str, short: dict) -> str | None:
    """None when the short form is faithful, else the reason it is rejected."""
    if not isinstance(short, dict):
        return "not an object"
    nums_in = source_numbers(text, keep_refs=True)
    shown: set[str] = set()
    # A figure the model labelled but left without a value ("סכום ביטוח: בדף פרטי הביטוח") becomes a point.
    if isinstance(short.get("nums"), list):
        bare = [n for n in short["nums"] if isinstance(n, dict) and n.get("v") is None and n.get("l")]
        short["nums"] = [n for n in short["nums"] if n not in bare]
        short["pts"] = [n["l"] for n in bare] + list(short.get("pts") or [])
    for n in short.get("nums") or []:
        v = n.get("v") if isinstance(n, dict) else None
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            return f"bad number {n!r}"
        if not _value_in_source(v, text, nums_in):
            return f"number {v} not in source"
        u = n.get("u") or ""
        n["u"] = u = {"יום": "ימים", "חודש": "חודשים", "שנה": "שנים", "שבוע": "שבועות"}.get(u, u)
        if not isinstance(u, str) or len(u) > 12 or re.search(r"\d", u):
            return f"bad unit {u!r}"
        for tok in _NUM.findall(str(n.get("l") or "")):
            if _norm(tok) not in nums_in:
                return f"label number {tok} not in source"
            shown.add(_norm(tok))
        shown.add(_ns(v))
        for mult in (1_000_000, 1000):
            if v % mult == 0:
                shown.add(_ns(v / mult))
    pts = short.get("pts") or []
    if not isinstance(pts, list) or not all(isinstance(p, str) and p.strip() for p in pts):
        return "bad points"
    for p in pts:
        for tok in _NUM.findall(p):
            if _norm(tok) not in nums_in and tok not in text:
                return f"point number {tok} not in source"
            shown.add(_norm(tok))
    missing = source_numbers(text) - shown
    if missing:
        return f"source numbers dropped: {sorted(missing)}"
    has = short.get("has")
    if has not in (True, False, None):
        return "bad has"
    if _NO.match(text) and has is True:
        return "has=true on a negative answer"
    if _YES.match(text) and has is False:
        return "has=false on a positive answer"
    if has is None and not short.get("nums") and not pts:
        return "empty"
    out_len = sum(len(p) for p in pts) + 12 * len(short.get("nums") or [])
    if len(text) > 120 and out_len > len(text):
        return "not shorter"
    return None


def collect(data: dict) -> dict[str, dict]:
    """sha -> {text, q}: every answer, every judge summary, every long difference side."""
    items: dict[str, dict] = {}
    for d in data["docs"]:
        for qid, a in d["qa"].items():
            if a[0] in ("FOUND", "AMBIGUOUS") and a[1]:
                items.setdefault(sha(a[1]), {"text": a[1], "q": data["q"].get(qid, qid)})
    for o in data["outcomes"]:
        if o.get("r"):
            items.setdefault(sha(o["r"]), {"text": o["r"], "q": "סיכום השוואה בין שני נספחים: מה זהה ומה שונה"})
        for x in o.get("diffs") or []:
            for k in ("document_a", "document_b"):
                t = x.get(k) or ""
                if len(t) > 90:
                    items.setdefault(sha(t), {"text": t, "q": f"הבדל בנושא: {x.get('topic') or ''}"})
    return items


async def run(items: dict[str, dict], cache: dict, limit: int | None, dry: bool) -> None:
    todo = [k for k in items if k not in cache.get("ok", {}) and k not in cache.get("bad", {})]
    if limit:
        todo = todo[:limit]
    print(f"{len(items)} texts, {len(todo)} to condense")
    if dry or not todo:
        return
    client = AsyncOpenAI(api_key=get_settings().openai_api_key, timeout=120, max_retries=1)
    sem = asyncio.Semaphore(6)
    batches, cur, size = [], [], 0
    for k in todo:
        cur.append(k); size += len(items[k]["text"])
        if size > 3500 or len(cur) >= 12:
            batches.append(cur); cur, size = [], 0
    if cur:
        batches.append(cur)
    usage = [0, 0]

    async def one(keys: list[str], attempt: int = 0) -> None:
        payload = {f"k{i}": {"שאלה": items[k]["q"], "טקסט": items[k]["text"]} for i, k in enumerate(keys)}
        # The retry runs outside the semaphore: retrying while holding a slot deadlocked once every slot retried.
        async with sem:
            try:
                r = await client.chat.completions.create(
                    model=MODEL, temperature=0, response_format={"type": "json_object"},
                    messages=[{"role": "system", "content": PROMPT}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
                )
                err = None
            except Exception as e:  # noqa: BLE001
                err = e
        if err is not None:
            print(f"batch of {len(keys)} failed (attempt {attempt + 1}): {type(err).__name__}: {str(err)[:200]}", flush=True)
            if attempt < 2:
                await asyncio.sleep(5 * (attempt + 1))
                return await one(keys, attempt + 1)
            return
        usage[0] += r.usage.prompt_tokens; usage[1] += r.usage.completion_tokens
        try:
            out = json.loads(r.choices[0].message.content)
        except json.JSONDecodeError:
            out = {}
        for i, k in enumerate(keys):
            short = out.get(f"k{i}")
            why = check(items[k]["text"], short)
            if why:
                cache.setdefault("bad", {})[k] = {"why": why, "short": short, "text": items[k]["text"]}
            else:
                cache.setdefault("ok", {})[k] = {kk: short[kk] for kk in ("has", "nums", "pts") if short.get(kk) not in (None, [], "")}

    await asyncio.gather(*(one(b) for b in batches))
    print(f"tokens in {usage[0]:,} out {usage[1]:,} (~${usage[0] * 2e-6 + usage[1] * 8e-6:.2f})")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("page", type=Path)
    p.add_argument("--limit", type=int)
    p.add_argument("--dry", action="store_true")
    p.add_argument("--retry-bad", action="store_true", help="send the rejected texts again")
    args = p.parse_args()
    data = json.loads(_DATA_LINE.search(args.page.read_text(encoding="utf-8")).group(1))
    cache = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"ok": {}, "bad": {}}
    if args.retry_bad:
        cache["bad"] = {}
    items = collect(data)
    asyncio.run(run(items, cache, args.limit, args.dry))
    if not args.dry:
        OUT.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    ok = sum(k in cache["ok"] for k in items); bad = sum(k in cache["bad"] for k in items)
    print(f"condensed {ok}/{len(items)}, rejected {bad} (page shows the full text for those)")


if __name__ == "__main__":
    main()
