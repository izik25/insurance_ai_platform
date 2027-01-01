# FIX_CLIENT_VIEW_PROMPT — תצוגת לקוח כברירת מחדל

יישם ב-PolyData **אחרי FIX_LABELS_PROMPT**. ודא שקיימים בקוד `labels-display-js` ו-`labels-display-css`. החל את כל השינויים על קוד המקור שממנו נבנה `dist/index.html` ובנה מחדש. כל קטעי המקור להלן מתאימים לפלט של FIX_LABELS.

זהו שינוי תצוגה בלבד. אין לשנות את DATA, את data/green_top.json, את GREEN_TOP או את לוגיקת ההתאמה, הירוק וההבדלים. שמור על כל שינויי FIX_LABELS. **אין להעלות לפרודקשן / Vercel לפני בקרה חיצונית ואישור איציק.**

## ההתנהגות הנדרשת
- כברירת מחדל האתר נפתח בתצוגת לקוח (`body.mode-client`). המתג "מצב בדיקה (QA) / תצוגת לקוח" מוסתר לחלוטין ממשתמשים רגילים.
- רק `?k=…&qa=1` מציג את המתג ומתחיל במצב QA. במצב זה ניתן לעבור בין QA לתצוגת לקוח. הבחירה אינה נשמרת; פתיחת קישור רגיל מחזירה לתצוגת לקוח.
- `?mode=qa` הישן או בחירה ישנה ב-localStorage אינם מפעילים QA.
- אין לשנות את דרישת מפתח הגישה הקיים או את אימות השרת. `qa=1` הוא הגדרת תצוגה בלבד.
- בתצוגת לקוח מוסתרים תגיות וסטטוסים של QA, כרטיסי השופט וההתאמה, הערות הבודק, התגית "מסמך חלקי", והמקטע התחתון **"השוואה זוגית וסימוני QA לפי חברה (9)"**.
- לשמור גלויים: **"אין מקביל · מוצג הקרוב ביותר"** וההסבר שלו, תגיות מסלול, ציטוטי מקור, קישורי PDF ותנאים כלליים, מקרא, מטריצות ואזהרות על מידע חסר.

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

## שינויי קוד מדויקים
בצע את כל ההחלפות לפי הסדר. כל קטע "לפני" מופיע פעם אחת בדיוק אחרי FIX_LABELS. אם קטע אינו נמצא, עצור ובדוק במקום לנחש.

### החלפה 1
לפני:
```text
</style></head><body>
```
אחרי:
```text
</style>
<script id="client-view-init">
(function () {
  const qa = new URLSearchParams(location.search).get("qa") === "1";
  document.documentElement.classList.add(qa ? "qa-enabled" : "client-display");
})();
</script>
<style id="client-view-css">
html:not(.qa-enabled) #topbar { display: none !important; }
body.mode-client .qa-only,
html.client-display .qa-only,
body.mode-client .pairwise-box,
html.client-display .pairwise-box,
body.mode-client .judge,
html.client-display .judge,
body.mode-client .mark,
html.client-display .mark,
body.mode-client .chip.partial-chip,
html.client-display .chip.partial-chip { display: none !important; }
html:not(.client-display) .client-only { display: none !important; }
</style>
</head><body>
```

### החלפה 2
לפני:
```text
/* ---------- QA mode / client view (2026-12-24) ----------
   "מצב בדיקה (QA)": everything, as before. "תצוגת לקוח": no marks (נכון / חלקי / לא נכון), verifier notes or technical chips
   (CSS .qa-only), rejected candidates and disclosures hidden by default. ?mode=client|qa in the link sets it; the choice is kept. */
let MODE = (() => { const m = new URLSearchParams(location.search).get("mode"); if (m === "qa" || m === "client") { try { localStorage.setItem("review_mode", m); } catch {} return m; }
  try { return localStorage.getItem("review_mode") === "client" ? "client" : "qa"; } catch { return "qa"; } })();
const isQA = () => MODE !== "client";
```
אחרי:
```text
/* ---------- QA mode / client view ----------
   Default: client view. Only &qa=1 enables the toggle and starts in QA. The choice is not persisted.
   This is a display setting; the existing access-key check remains required in both modes. */
const QA_ENABLED = new URLSearchParams(location.search).get("qa") === "1";
let MODE = QA_ENABLED ? "qa" : "client";
const isQA = () => QA_ENABLED && MODE !== "client";
```

### החלפה 3
לפני:
```text
<span class="label" id="count-label">לבדיקה · 45 נספחים · 9 חברות × 5 קטגוריות</span>
```
אחרי:
```text
<span class="label" id="count-label"><span class="client-only">השוואת נספחים</span><span class="qa-only">לבדיקה</span></span>
```

### החלפה 4
לפני:
```text
document.getElementById("count-label").textContent = `לבדיקה · ${ORDER.length} נספחים · ${new Set(ORDER.map(d => d.coId)).size} חברות · ${new Set(ORDER.map(d => d.cat)).size} קטגוריות`;
```
אחרי:
```text
{
  const label = document.getElementById("count-label");
  const n = ORDER.length, companies = new Set(ORDER.map(d => d.coId)).size, categories = new Set(ORDER.map(d => d.cat)).size;
  label.querySelector(".client-only").textContent = "השוואת נספחים · " + n + " נספחים · " + companies + " חברות × " + categories + " קטגוריות";
  label.querySelector(".qa-only").textContent = "לבדיקה · " + n + " נספחים · " + companies + " חברות · " + categories + " קטגוריות";
}
```

### החלפה 5
לפני:
```text
<p class="muted">כל נספח ברשימה עבר את הסבב המלא: שאלות ותשובות, פרופיל, טביעת אצבע והתאמה. לחץ "השווה נספח", בחר חברות, ותקבל את הנספח המקביל בכל חברה יחד עם ההשוואה מול הנספח שבחרת.</p>
```
אחרי:
```text
<p class="muted"><span class="qa-only">כל נספח ברשימה עבר את הסבב המלא: שאלות ותשובות, פרופיל, טביעת אצבע והתאמה. לחץ "השווה נספח", בחר חברות, ותקבל את הנספח המקביל בכל חברה יחד עם ההשוואה מול הנספח שבחרת.</span><span class="client-only">לחץ "השווה נספח", בחר חברות, ותקבל את הנספח המקביל בכל חברה יחד עם ההשוואה מול הנספח שבחרת.</span></p>
```

### החלפה 6
לפני:
```text
const pw = el("details", { class: "pairwise-box" }
```
אחרי:
```text
const pw = el("details", { class: "pairwise-box qa-only" }
```

### החלפה 7
לפני:
```text
d.partial ? el("span", { class: "chip st-warn", title: d.partial, text: "מסמך חלקי" }) : null,
```
אחרי:
```text
d.partial ? el("span", { class: "chip st-warn partial-chip qa-only", title: d.partial, text: "מסמך חלקי" }) : null,
```

### החלפה 8
לפני:
```text
el("p", { class: "muted", style: "font-size:.88rem", text: coreFor(d) ? CORE_LEGACY_NOTE : SUMNOTE })
```
אחרי:
```text
el("div", { style: "display:contents" }, el("p", { class: "muted qa-only", style: "font-size:.88rem", text: coreFor(d) ? CORE_LEGACY_NOTE : SUMNOTE }), el("p", { class: "muted client-only", style: "font-size:.88rem", text: "הנוסח המחייב הוא תנאי הפוליסה." }))
```

### החלפה 9
לפני:
```text
? [el("p", { text: "הפרופיל האוטומטי הישן הוסר כי המסמך הוחלף בנוסח המלא. הנתונים נמצאים בטבלת הפרמטרים המרכזיים." })]
```
אחרי:
```text
? [el("p", { class: "qa-only", text: "הפרופיל האוטומטי הישן הוסר כי המסמך הוחלף בנוסח המלא. הנתונים נמצאים בטבלת הפרמטרים המרכזיים." }), el("p", { class: "client-only", text: "להצגת פרטי הנספח, לחץ על \"הצג את הנספח\" או חזור להשוואה." })]
```

### החלפה 10
לפני:
```text
const paintMode = () => { document.body.classList.toggle("mode-client", !isQA());
```
אחרי:
```text
const paintMode = () => { document.body.classList.toggle("mode-client", !isQA()); document.documentElement.classList.toggle("client-display", !isQA());
```

### החלפה 11
לפני:
```text
if (b.dataset.mode === MODE) return;
```
אחרי:
```text
if (!QA_ENABLED || !["qa", "client"].includes(b.dataset.mode) || b.dataset.mode === MODE) return;
```

### החלפה 12
לפני:
```text
MODE = b.dataset.mode; lsSet("review_mode", MODE); VIEW.showNC = null; paintMode(); rerender();
```
אחרי:
```text
MODE = b.dataset.mode; VIEW.showNC = null; paintMode(); rerender();
```

### החלפה 13
לפני:
```text
if (c) location.search = "?k=" + encodeURIComponent(c);
```
אחרי:
```text
if (c) location.search = "?k=" + encodeURIComponent(c) + (QA_ENABLED ? "&qa=1" : "");
```

### החלפה 14
לפני:
```text
document.getElementById("topbar").hidden = false;
```
אחרי:
```text
document.getElementById("topbar").hidden = !QA_ENABLED;
```

## עדכון כללי התצוגה ב-CLAUDE.md
החלף כל כלל קודם שקובע ש-QA הוא ברירת המחדל או שהבחירה נשמרת ב-localStorage. שמור על כללי FIX_LABELS והוסף:

> ברירת המחדל באתר היא תצוגת לקוח (body.mode-client), והמתג בין מצב בדיקה לתצוגת לקוח מוסתר. מצב QA זמין רק דרך &qa=1, וגם אז נדרש מפתח הגישה הקיים (?k=). עם qa=1 האתר נפתח ב-QA ומציג את המתג; הבחירה אינה נשמרת בין פתיחות של קישורים רגילים.
>
> בתצוגת לקוח אין להציג תגיות וסטטוסים של QA ("ממתין לבדיקה", "נמצא מקביל", "מסמך חלקי"), כרטיסי שופט והתאמה, סימונים והערות בודקים, או את המקטע "השוואה זוגית וסימוני QA לפי חברה". כותרת הרשימה היא "השוואת נספחים · N נספחים · X חברות × Y קטגוריות", וכל המספרים מחושבים מהרשימה בפועל. התגית "אין מקביל · מוצג הקרוב ביותר", מקורות הפוליסה ואזהרות על מידע חסר נשארים גלויים.

## אימות
1. ודא שה-sha של DATA ושל data/green_top.json זהה לערכים שלפני השינוי.
2. הרץ Playwright על כל 78 הנספחים ב-412px וב-1440px, גם בקישור הרגיל וגם עם &qa=1: 0 שגיאות JS; בכל אחד מארבעת השילובים בדיוק **326** תאים ירוקים בראש ההשוואה עם אותם נימוקים (סרטן 116, ניתוחים 94, השתלות 59, מחלות קשות 51, משכנתא 6); 0 תאי nf ירוקים.
3. בתצוגת לקוח פתח את כל המקטעים, ציטוטי המקור והפרופילים. ודא שאין תוכן QA גלוי, ושהתגית "אין מקביל · מוצג הקרוב ביותר" עדיין גלויה ומציגה את ההסבר בלחיצה. כותרת הרשימה: **השוואת נספחים · 48 נספחים · 9 חברות × 5 קטגוריות**.
4. בדוק החלפה הלוך וחזור עם &qa=1 וחזרה לקישור רגיל. בדוק שגם ללא מפתח וגם עם מפתח שגוי מוצג מסך כניסה, כולל עם &qa=1.
5. אם בדיקות רגרסיה קיימות נשענות על כך ש-QA הוא ברירת המחדל, עדכן את כתובת בדיקות QA ל-&qa=1, בלי לשנות את הציפיות לנתונים.
6. **עצור לאחר האימות. אין לבצע פריסה לפני בקרה חיצונית ואישור איציק.**
