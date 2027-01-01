# FIX_LABELS_PROMPT — שינוי שני נוסחי תצוגה בלבד

יישם ב-PolyData מעל הבילד החי של FIX_CROSS_PROMPT. זהו שינוי תצוגה בלבד. אין לשנות את `DATA` (כולל ערכי `s` ו-`p`), את `data/green_top.json` או את לוגיקת הירוק וההבדלים. **אין להעלות לפרודקשן / Vercel לפני בקרה חיצונית.**

## בדיקת נתונים לפני ואחרי
הרץ על הבילד לפני השינוי ואחריו. בשני המקרים `sha256(JSON.stringify(DATA) + ";")` חייב להיות בדיוק:
`ff5ab23cef2d0e8d30a450c575c5c8ffad48f714cb936d6f306e1e76b6d1f934`

```bash
node -e '
const fs=require("fs"),crypto=require("crypto");
const h=fs.readFileSync("dist/index.html","utf8");
const m=h.indexOf("const DATA = ");
const D=JSON.parse(h.slice(m+13,h.indexOf("\n",m)).replace(/;\s*$/,""));
const sha=crypto.createHash("sha256").update(JSON.stringify(D)+";").digest("hex");
console.log("DATA sha256:",sha);
if(sha!=="ff5ab23cef2d0e8d30a450c575c5c8ffad48f714cb936d6f306e1e76b6d1f934")throw new Error("DATA SHA MISMATCH");
'
sha256sum data/green_top.json
```

`data/green_top.json` נשאר עם sha256 `0d0e090c484dace86873de347cdbc106dbf877506560d73fa4ddd790fea38039`.

## 1. תגית חברה ללא נספח מקביל
החלף את הטקסטים הבאים במקור. התגית החדשה ניטרלית (אפורה), במקום `st-bad`, ומציגה את ההסבר בריחוף ובנגיעה. השינוי חל על `coreHeadCompact` (`.ch-co`), על `overview` ועל טקסט ה-QA ב-`resultCard`. השאר את סטטוס הנתונים `dropped` ללא שינוי.

### החלפה 1
לפני:
```text
el("span", { class: "chip st-bad", title: "המועמד הקרוב נדחה בהתאמה", text: "נדחה" })
```
אחרי:
```text
el("span", { class: "chip no-parallel", title: "לחברה זו אין נספח מקביל; מוצג הנספח הקרוב ביותר לצורך התמצאות", "aria-label": "אין מקביל · מוצג הקרוב ביותר. לחברה זו אין נספח מקביל; מוצג הנספח הקרוב ביותר לצורך התמצאות", tabindex: "0", role: "button", "aria-expanded": "false", text: "אין מקביל · מוצג הקרוב ביותר" })
```

### החלפה 2
לפני:
```text
el("span", { class: "chip st-bad", title: "המועמד הקרוב נדחה: הכיסוי שונה, אין נספח מקביל בחברה הזו", text: "נדחה" })
```
אחרי:
```text
el("span", { class: "chip no-parallel", title: "לחברה זו אין נספח מקביל; מוצג הנספח הקרוב ביותר לצורך התמצאות", "aria-label": "אין מקביל · מוצג הקרוב ביותר. לחברה זו אין נספח מקביל; מוצג הנספח הקרוב ביותר לצורך התמצאות", tabindex: "0", role: "button", "aria-expanded": "false", text: "אין מקביל · מוצג הקרוב ביותר" })
```

### החלפה 3
לפני:
```text
el("span", { class: "chip st-bad", text: "נדחה: הכיסוי שונה, אין נספח מקביל בחברה הזו" })
```
אחרי:
```text
el("span", { class: "chip no-parallel", title: "לחברה זו אין נספח מקביל; מוצג הנספח הקרוב ביותר לצורך התמצאות", "aria-label": "אין מקביל · מוצג הקרוב ביותר. לחברה זו אין נספח מקביל; מוצג הנספח הקרוב ביותר לצורך התמצאות", tabindex: "0", role: "button", "aria-expanded": "false", text: "אין מקביל · מוצג הקרוב ביותר" }), el("span", { class: "muted", text: " לחברה זו אין נספח מקביל; מוצג הנספח הקרוב ביותר לצורך התמצאות" })
```

### החלפה 4
לפני:
```text
dropped: ["המועמד הקרוב נדחה", "bad"]
```
אחרי:
```text
dropped: ["אין מקביל · מוצג הקרוב ביותר", "neutral"]
```

### החלפה 5
לפני:
```text
.b-dropped { background: var(--bad-soft); color: var(--bad); }
```
אחרי:
```text
.b-dropped { background: var(--sunk); color: var(--muted); }
```

### החלפה 6
לפני:
```text
`הצג נדחים ותמציות (${ncCount})`
```
אחרי:
```text
`הצג הקרובים ביותר ותמציות (${ncCount})`
```

### החלפה 7
לפני:
```text
מוצגים המועמדים שנדחו וגילויי הנאות / התמציות.
```
אחרי:
```text
מוצגים הנספחים הקרובים ביותר וגילויי הנאות / התמציות.
```

אם משתמשים בערך `neutral` של `ST`, הצג אותו בסגנון ניטרלי. בדוק שאר מסכי התצוגה כולל רשימת הנספחים, חלון בחירת חברות ומגירת המקור.

## 2. החלפת "לא נמצא בנספח" בזמן הרינדור בלבד
הערכים הפנימיים `CORE_NF_S`, `MX_NF`, `NF_LABELS` ו-`notFoundLabel` נשארים עם הנוסח המקורי לצורך לוגיקה. התצוגה בכל המקומות — תאים, טבלה עליונה, פרופיל, הבדלים, מטריצות, מגירת מקור, כותרות צפות ומקרא — מתחלפת ל-**הנספח לא מתייחס**, באפור ולעולם לא בירוק.
במקרא, ההסבר הופך ל:
**הנספח לא מתייחס = הנושא לא מוזכר בנספח; לא מניחים קיים/לא קיים**

הוסף את ה-CSS הבא לבילד:
```css
.chip.no-parallel { display: inline-flex; background: var(--sunk); color: var(--muted); border: 1px solid var(--line); white-space: normal; line-height: 1.25; max-width: 100%; box-sizing: border-box; border-radius: 10px; cursor: pointer; overflow-wrap: break-word; margin-block: 2px; }
.b-dropped { background: var(--sunk); color: var(--muted); }
.nf-display, .nf-display * { color: var(--muted) !important; }
td.nf, td.nf .cs { background-color: transparent; }
#no-parallel-pop { position: fixed; z-index: 10000; max-width: min(280px, calc(100vw - 24px)); box-sizing: border-box; padding: 8px 11px; border-radius: 8px; border: 1px solid var(--line); background: var(--surface); color: var(--ink); box-shadow: 0 4px 16px rgba(0,0,0,.18); font-size: .85rem; line-height: 1.4; direction: rtl; white-space: normal; }
```

הוסף את הסקריפט הבא בסוף העמוד, אחרי הסקריפט הראשי (או שלב אותו במקור באותו מיקום לוגי). הוא פועל אחרי בניית ההשוואה, ו-MutationObserver מטפל גם בתוכן שנפתח מאוחר יותר. הוספת הנוסח החדש ל-`NF_LABELS` מבטיחה שקריאה חוזרת מה-DOM עדיין מזהה אותו כ-nf.
```js
(function () {
  const OLD = "לא נמצא בנספח";
  const NEW = "הנספח לא מתייחס";
  const LABEL = "אין מקביל · מוצג הקרוב ביותר";
  const HELP = "לחברה זו אין נספח מקביל; מוצג הנספח הקרוב ביותר לצורך התמצאות";
  const OLD_LEGEND = '"לא נמצא בנספח" – הנושא אינו מופיע בנספח';
  const NEW_LEGEND = "הנספח לא מתייחס = הנושא לא מוזכר בנספח; לא מניחים קיים/לא קיים";
  const ATTRS = ["title", "aria-label"];

  function text(n) {
    const v = n.nodeValue;
    if (!v || !v.includes(OLD)) return;
    const p = n.parentElement;
    if (!p || p.closest("script, style, textarea")) return;
    if (v.includes(OLD_LEGEND)) {
      n.nodeValue = v.split(OLD_LEGEND).join(NEW_LEGEND);
      return;
    }
    if (v.trim() === OLD) {
      n.nodeValue = v.replace(OLD, NEW);
      p.classList.add("nf-display");
      return;
    }
    const parts = v.split(OLD), frag = document.createDocumentFragment();
    parts.forEach((part, i) => {
      if (i) {
        const s = document.createElement("span");
        s.className = "nf-display";
        s.textContent = NEW;
        frag.append(s);
      }
      if (part) frag.append(document.createTextNode(part));
    });
    p.replaceChild(frag, n);
  }

  function attrs(e) {
    for (const a of ATTRS) {
      const v = e.getAttribute(a);
      if (v && v.includes(OLD)) e.setAttribute(a, v.split(OLD_LEGEND).join(NEW_LEGEND).split(OLD).join(NEW));
    }
  }

  function render(root) {
    if (!root) return;
    if (root.nodeType === 3) { text(root); return; }
    if (root.nodeType !== 1 && root.nodeType !== 9) return;
    if (root.nodeType === 1) attrs(root);
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    const nodes = [];
    while (w.nextNode()) nodes.push(w.currentNode);
    for (const n of nodes) { if (n.nodeType === 3) text(n); else attrs(n); }
  }

  // Keep internal comparison logic able to recognize both representations.
  NF_LABELS.add(NEW);

  const original = showCompare;
  showCompare = function (...args) {
    const result = original.apply(this, args);
    render(document.body);
    closePop();
    return result;
  };

  let current = null;
  function closePop() {
    const p = document.getElementById("no-parallel-pop");
    if (p) p.remove();
    if (current) current.setAttribute("aria-expanded", "false");
    current = null;
  }
  document.addEventListener("click", e => {
    const chip = e.target.closest && e.target.closest(".chip.no-parallel");
    if (!chip) {
      if (!(e.target.closest && e.target.closest("#no-parallel-pop"))) closePop();
      return;
    }
    e.preventDefault();
    e.stopPropagation();
    if (current === chip) { closePop(); return; }
    closePop();
    const p = document.createElement("div");
    p.id = "no-parallel-pop";
    p.setAttribute("role", "tooltip");
    p.textContent = HELP;
    document.body.append(p);
    const r = chip.getBoundingClientRect();
    const width = p.offsetWidth, height = p.offsetHeight;
    const left = Math.max(12, Math.min(innerWidth - width - 12, r.left + r.width / 2 - width / 2));
    const top = r.bottom + height + 12 <= innerHeight ? r.bottom + 6 : Math.max(12, r.top - height - 6);
    p.style.left = left + "px";
    p.style.top = top + "px";
    current = chip;
    chip.setAttribute("aria-expanded", "true");
  }, true);
  document.addEventListener("keydown", e => {
    if (e.key === "Escape") { closePop(); return; }
    const chip = e.target.closest && e.target.closest(".chip.no-parallel");
    if (chip && (e.key === "Enter" || e.key === " ")) {
      e.preventDefault();
      e.stopPropagation();
      chip.click();
    }
  }, true);

  new MutationObserver(records => {
    for (const r of records) {
      if (r.type === "childList") r.addedNodes.forEach(render);
      else if (r.type === "characterData") text(r.target);
      else if (r.type === "attributes") attrs(r.target);
    }
  }).observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  render(document.body);
})();
```

## 3. עדכון כללי תצוגה ב-CLAUDE.md
עדכן את כללי התצוגה כך:
- כאשר לחברה אין נספח מקביל (`dropped`), מציגים תגית ניטרלית **אין מקביל · מוצג הקרוב ביותר**, עם הסבר בריחוף ובנגיעה: **לחברה זו אין נספח מקביל; מוצג הנספח הקרוב ביותר לצורך התמצאות**. אין להציג לסוכן את המילה "נדחה" ואין להשתמש באדום עבור מצב זה.
- כאשר נספח אינו מתייחס לנושא (nf), מציגים **הנספח לא מתייחס** באפור ולעולם לא בירוק. ערכי nf נשארים שמורים ב-`DATA` בנוסח המקורי `לא נמצא בנספח`; ההחלפה היא בזמן רינדור בלבד ואינה משנה את סיווג ההבדלים.
- עובדות חסרות אינן מעידות שהכיסוי קיים או אינו קיים.

## 4. אימות
1. ודא שה-sha של `DATA` ושל `data/green_top.json` זהה לערכים שלפני השינוי.
2. הרץ Playwright על כל 78 הנספחים ב-412px וב-1440px: 0 שגיאות JS; בדיוק **326** תאים ירוקים בראש ההשוואה עם אותם נימוקים (סרטן 116, ניתוחים 94, השתלות 59, מחלות קשות 51, משכנתא 6); 0 תאי nf ירוקים; אין טקסט גלוי "נדחה" או "לא נמצא בנספח", גם לאחר פתיחת מקורות.
3. בדוק את d22 מול איילון ב-412px ואת הלחיצה על התגית.
4. **עצור לאחר האימות. אין לבצע פריסה לפני אישור בקרה חיצונית.**
