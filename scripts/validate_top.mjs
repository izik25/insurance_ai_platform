// Head-of-comparison gate (client, TOP_PROMPT.md 2026-12-31, updated by TOP2_PROMPT.md 2026-12-31). Must exit 0 before any deploy.
//
//   node scripts/validate_top.mjs [built.html] [--prev-ref REF] [--pdf-dir DIR] [--chrome EXE] [--offline] [--allow-new-docs] [--data-only]
//
// 1. Data: DATA is byte for byte the reference (docs/data_reference_2026-12-31.json sha256), the build of git REF (default 9bfc6b1, the
//    build live before TOP2_PROMPT.md) and the live build (https://polydata-review.vercel.app; --offline skips it), DATA.docs and its QA
//    fields included. --allow-new-docs (an appendix added): the existing data must still equal the build of REF field by field (docs,
//    core / profile cells and rows, gt, outcomes); only new appendices may be added. The head mapping (TOP below, the client's TOP2 §2)
//    resolves on the verified row names of DATA, and the page's TOP_ROWS is that mapping entry for entry.
// 2. DOM in headless Chrome, every doc of DATA.docs at 412px and 1440px, all companies chosen: the head of the comparison right after the
//    compact head ("טבלת סיכום: הנספח שבחרת מול כל החברות", only "פרמטרים מרכזיים": keys, labels, order; every cell = the full
//    table's cell in text and classes); under it exactly one collapsed element of the compare view, "הצג את כל ההשוואה", closed (no
//    more-diffs, no "פירוט מלא"); a full-width, centred, ~40px button, the same text when open; inside it in order the differences
//    table (its section head row "הבדלים נוספים בין הנספחים (N)" in the look of "פרמטרים מרכזיים"), the full table with "תנאי
//    הפוליסה", docs-meta, the matrix where the category has one, the pair cards; the difference rows = the set computed here from s
//    (trim, exact), in order, none of the head, N right, "זהה בכל הנספחים: N פרמטרים" last; columns and "אין מוצר מקביל" as in the
//    full table; open shows / close hides it all with its floating heads; a tap on a head cell and a difference cell opens the same
//    source as the full table's cell; no quote before a tap, no green on policy-terms rows or nf cells; "לפרופיל המלא ולסעיפי הנספח"
//    (compact head and source card) opens it at "תנאי הפוליסה" (no single-appendix page, no hash change); a re-render keeps it open,
//    a new entry starts closed; the list's "פרופיל הנספח (נספח בודד)" and #profile-N open the single-appendix page; at 412px the
//    head starts on the first screen and the floating heads stay at the top over the columns, also after a horizontal scroll (head
//    table, differences, full table); no JS errors.
// 3. One doc per category with two companies chosen: the differences and counts are computed again.
// 4. CLAUDE.md section 4 holds the three paragraphs of TOP2 §4 word for word; docs/CATEGORIES.md "ראש ההשוואה — פרמטרים מרכזיים" holds
//    the lists of TOP2 §2 (the same as TOP) and its closing paragraph word for word; the page holds TOP_ROWS / topDiffs / diffTable.
// TOP3_PROMPT.md 2026-12-31: the head's green comes from GREEN_TOP (scripts/validate_top3.mjs), so head cells equal the full table's
//    but for .adv and a dropped basis note; the full legend sits in the open area after the differences; the selected card holds no
//    link (the profile link is checked from a source card); a tap's source is compared without the .src-why banner.
// 5. Reference counts with all companies (differences / same): d0 21/1, d10 24/2, d31 15/10, d2 28/0, d4 28/1 (22/1 since FIX_MORTGAGE_PROMPT.md:
//    6 rows moved from the differences into the 11-row mortgage head). Since FIX_CROSS_PROMPT.md: d0 19/1, d10 22/2, d31 14/9, d2 27/0
//    (7 rows moved into the cancer 13 / CI 11 / surgeries 14 / transplants 10 heads).
import fs from "node:fs";
import crypto from "node:crypto";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { execFileSync, spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import { approvedCount, approvedFiles, liveApprovedState, revertApproved } from "./core_changes.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const argv = process.argv.slice(2);
const opt = (name, dflt) => { const k = argv.indexOf(name); return k >= 0 ? argv[k + 1] : dflt; };
const flags = new Set(argv.filter(a => a.startsWith("--")));
const positional = argv.filter((a, k) => !a.startsWith("--") && !(k && ["--prev-ref", "--pdf-dir", "--chrome"].includes(argv[k - 1])));
const PAGE = path.resolve(positional[0] || path.join(ROOT, "frontend", "public", "review.html"));
const PREV_REF = opt("--prev-ref", "9bfc6b1");
const LIVE = "https://polydata-review.vercel.app/";
const PDF_DIR = path.resolve(opt("--pdf-dir", path.join(ROOT, "..", "..", "polydata-review", "pdf")));
const CHROME = opt("--chrome", ["C:/Program Files/Google/Chrome/Application/chrome.exe", "/usr/bin/google-chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"].find(p => fs.existsSync(p)));

// the client's mapping (TOP2_PROMPT.md §2, replacing TOP_PROMPT.md §3): group, label shown, source row, its verified name
const PAY = "תגמול", TERMS = "השתתפות, תקופות וחריגים";
const TOP = {
  "health.critical_illness.cancer": [ // סרטן, 13 (FIX_CROSS_PROMPT.md 2026-12-31 §3.2: + c6, c9)
    [PAY, "סוג תגמול", "p0", "סוג התגמול"],
    [PAY, "סכום ביטוח", "c0", "סכום ביטוח למקרה ראשון"],
    [PAY, "סרטן מוקדם / CIS – מצבים מכוסים, % / תקרה", "c4", "סרטן מוקדם / CIS – מצבים מכוסים, % / תקרה"],
    [PAY, "ניתוח ערמונית / פיצוי בגין ניתוח", "c13", "ניתוח ערמונית / פיצוי בגין ניתוח"],
    [PAY, "מקרה סרטן נוסף / חוזר", "c6", "מקרה סרטן נוסף / חוזר"],
    [PAY, "הפחתת סכום ביטוח לפי גיל", "c10", "הפחתת סכום ביטוח לפי גיל"],
    [TERMS, "השתתפות עצמית", "c20", "השתתפות עצמית"],
    [TERMS, "תקופת אכשרה", "c1", "תקופת אכשרה למקרה ראשון"],
    [TERMS, "תקופת הישרדות", "c3", "תקופת הישרדות וסיבת המוות"],
    [TERMS, "מלחמה / טרור", "c17", "מלחמה / טרור"],
    [TERMS, "מצב רפואי קודם", "c16", "מצב רפואי קודם"],
    [TERMS, "גיל סיום הכיסוי", "c9", "גיל סיום הכיסוי"],
    [TERMS, "חריגים כלליים נוספים", "c23", "חריגים כלליים נוספים"],
  ],
  "health.critical_illness.general": [ // מחלות קשות, 11 (FIX_CROSS_PROMPT.md §3.2: + c7, c11)
    [PAY, "סוג תגמול", "p0", "סוג התגמול"],
    [PAY, "סכום ביטוח", "c0", "סכום ביטוח למקרה ראשון ושיעור לפי קבוצה"],
    [PAY, "פיצוי חלקי / מחלות בדרגה מוקדמת — מצבים, % ותקרה", "c5", "פיצוי חלקי / מחלות בדרגה מוקדמת — מצבים, % ותקרה"],
    [PAY, "מקרה ביטוח נוסף", "c7", "מקרה ביטוח נוסף (מקבוצה אחרת או מאותה קבוצה)"],
    [PAY, "הפחתת סכום ביטוח לפי גיל", "c12", "הפחתת סכום ביטוח לפי גיל"],
    [TERMS, "תקופת אכשרה", "c1", "תקופת אכשרה (כללית / לסרטן / חריגים כגון תאונה)"],
    [TERMS, "תקופת הישרדות", "c3", "תקופת הישרדות, סיבת המוות ותשלום בפטירה"],
    [TERMS, "מצב רפואי קודם", "c15", "מצב רפואי קודם (אבחנה מתועדת לפני הצטרפות / תהליך בירור / חריג גילוי / משך)"],
    [TERMS, "מלחמה / טרור / מהומות", "c16", "מלחמה / טרור / מהומות (כולל תנאי השתתפות פעילה)"],
    [TERMS, "גיל סיום הכיסוי", "c11", "גיל סיום הכיסוי"],
    [TERMS, "חריגים כלליים נוספים", "c21", "חריגים כלליים נוספים"],
  ],
  "health.surgeries.israel": [ // ניתוחים, 14 (FIX_CROSS_PROMPT.md §3.2: + c10, c19)
    [null, "סוג הכיסוי", "c0", "סוג הכיסוי (מהשקל הראשון / משלים שב\"ן / עם השתתפות עצמית)"],
    [PAY, "סוג תגמול", "p0", "סוג התגמול"],
    [PAY, "ניתוח אצל נותן שירות בהסדר", "c5", "ניתוח אצל נותן שירות בהסדר"],
    [PAY, "ניתוח אצל נותן שירות שלא בהסדר", "c6", "ניתוח אצל נותן שירות שלא בהסדר"],
    [PAY, "שכר מנתח ושכר רופא מרדים", "c7", "שכר מנתח ושכר רופא מרדים"],
    [PAY, "שתל / אביזר – כיסוי, תקרה ואביזר שאינו בכיסוי השב\"ן", "c9", "שתל / אביזר – כיסוי, תקרה ואביזר שאינו בכיסוי השב\"ן"],
    [PAY, "טיפול מחליף ניתוח", "c10", "טיפול מחליף ניתוח"],
    [PAY, "התייעצויות – מספר ותקרה", "c11", "התייעצויות – מספר ותקרה"],
    [PAY, "ימי אשפוז מרביים", "c12", "ימי אשפוז מרביים"],
    [TERMS, "השתתפות עצמית", "c3", "השתתפות עצמית – סכום ועל אילו כיסויים חלה"],
    [TERMS, "תקופת אכשרה", "c16", "תקופת אכשרה וחריג תאונה"],
    [TERMS, "מצב רפואי קודם", "c19", "מצב רפואי קודם"],
    [TERMS, "מלחמה, איבה ושירות ביטחוני", "c20", "מלחמה, איבה ושירות ביטחוני"],
    [TERMS, "חריגים ייחודיים ותחולת חריגי התנאים הכלליים", "c21", "חריגים ייחודיים ותחולת חריגי התנאים הכלליים"],
  ],
  "health.transplants": [ // השתלות, 10 (FIX_CROSS_PROMPT.md §3.2: + c5)
    [null, "גיאוגרפיה ומסגרת הכיסוי", "c0", "גיאוגרפיה ומסגרת הכיסוי (חו\"ל / ישראל / טיפולים מיוחדים)"],
    [PAY, "סוג תגמול", "p0", "סוג התגמול"],
    [PAY, "תקרת שיפוי — השתלה", "c4", "תקרת שיפוי — השתלה (איבר מאדם / מח עצם מתורם / לב מלאכותי)"],
    [PAY, "היקף התקרה (למקרה / לתקופה)", "c5", "היקף התקרה — למקרה ביטוח מול לכל תקופת הביטוח (והשתלה חוזרת)"],
    [PAY, "תקרת שיפוי — טיפול מיוחד מחוץ לישראל", "c8", "תקרת שיפוי — טיפול מיוחד מחוץ לישראל (שלא בהסכם ובהסכם)"],
    [PAY, "פיצוי חד-פעמי להשתלה ללא השתתפות המבטח", "c22", "פיצוי חד-פעמי להשתלה ללא השתתפות המבטח"],
    [PAY, "גמלת החלמה חודשית לאחר השתלה בחו\"ל", "c21", "גמלת החלמה חודשית לאחר השתלה בחו\"ל"],
    [PAY, "הוצאות שהייה בחו\"ל (תקרה יומית ומגבלת ימים)", "c12", "הוצאות שהייה בחו\"ל (תקרה יומית ומגבלת ימים)"],
    [TERMS, "תקופת אכשרה", "c23", "תקופת אכשרה וחריג תאונה"],
    [TERMS, "מצב רפואי קודם", "c28", "מצב רפואי קודם"],
  ],
  "life.mortgage_life": [ // חיים למשכנתא, 11 (FIX_MORTGAGE_PROMPT.md 2026-12-31 §3.1)
    [null, "קהל יעד ומסלול", "c0", "קהל יעד, מסלול ותנאי זכאות"],
    [PAY, "סוג תגמול", "p0", "סוג התגמול"],
    [PAY, "חישוב סכום הביטוח ומעקב אחר יתרת ההלוואה", "c5", "חישוב סכום הביטוח ומעקב אחר יתרת ההלוואה"],
    [PAY, "תקרה סטטוטורית ושיעור כיסוי", "c6", "תקרה סטטוטורית ושיעור כיסוי"],
    [PAY, "פיגורים בהלוואה ועמלת פירעון מוקדם", "c7", "כיסוי פיגורים בהלוואה ועמלת פירעון מוקדם"],
    [PAY, "תשלום עודף מעבר ליתרת ההלוואה", "c8", "תשלום עודף (הפרש) מעבר ליתרת ההלוואה"],
    [PAY, "שני מבוטחים ומוות בו-זמני", "c10", "שני מבוטחים — פטירת אחד ומוות בו-זמני"],
    [TERMS, "תקופת אכשרה", "c4", "תקופת אכשרה (ומקרה ביטוח במהלכה)"],
    [TERMS, "חריג התאבדות", "c14", "חריג התאבדות"],
    [TERMS, "תקופת הביטוח וגילאים", "c19", "גילאי כניסה, תום ביטוח ותקופת הביטוח"],
    [TERMS, "מבנה הפרמיה וערכי פדיון", "c20", "מבנה הפרמיה, פיגור בפרמיה והיעדר ערכי פדיון וסילוק"],
  ],
};
const CAT_HE = {"health.critical_illness.cancer": "סרטן", "health.critical_illness.general": "מחלות קשות", "health.surgeries.israel": "ניתוחים", "health.transplants": "השתלות", "life.mortgage_life": "חיים למשכנתא"};
// TOP2_PROMPT.md §4: the three paragraphs of CLAUDE.md section 4 and the closing paragraph of docs/CATEGORIES.md, word for word
const CLAUDE_4 = ["1. **ראש ההשוואה**: מיד בפתיחה, מתחת לכותרת הקומפקטית, מופיעה `טבלת סיכום: הנספח שבחרת מול כל החברות` ובה `פרמטרים מרכזיים` בלבד. הרשימה, לפי `docs/CATEGORIES.md`, פותחת בסוג התגמול ובכל הסכומים העיקריים (סכומי ביטוח, תקרות, סכומים ליום, השתתפות עצמית כשרלוונטי), ואחריהם תקופות וחריגים. הנספח הנבחר בעמודה הראשונה, ושאר החברות לצידו. מוצגים ערכים קצרים ומספרים, בלי ציטוטים.", "2. **כל השאר תחת כפתור אחד, `הצג את כל ההשוואה`**, סגור כברירת מחדל: `הבדלים נוספים בין הנספחים (N)` (עם `זהה בכל הנספחים: N פרמטרים`), טבלת הליבה המלאה, `תנאי הפוליסה`, המטריצות וההשוואה הזוגית. אין שני מקטעים מקופלים נפרדים.", "3. **הכל השוואתי**: כל טבלה, כולל המטריצות ושורות הפרופיל, מציגה את כל החברות זו לצד זו באותן עמודות. הקישור `לפרופיל המלא ולסעיפי הנספח` בתצוגת ההשוואה פותח את `הצג את כל ההשוואה` בשורות `תנאי הפוליסה`, ולא עמוד של נספח בודד. עמוד הנספח הבודד נגיש מרשימת הנספחים בקישור `פרופיל הנספח (נספח בודד)`."];
const CATEGORIES_P = "מתחת לראש ההשוואה כפתור אחד, `הצג את כל ההשוואה`, סגור כברירת מחדל. בתוכו, ראשון, `הבדלים נוספים בין הנספחים (N)`: כל שורות הליבה והפרופיל שאינן בראש ההשוואה ושערכי ה-`s` שלהן בעמודות המוצגות אינם זהים אחרי trim. הסדר: שורות ליבה עם יתרון (`adv`), שאר שורות הליבה השונות לפי סדרן, שורות הפרופיל השונות לפי סדרן. בסוף: `זהה בכל הנספחים: N פרמטרים`. אחריו הטבלה המלאה, `תנאי הפוליסה`, המטריצות וההשוואה הזוגית.";
const REF_COUNTS = { 0: [19, 1], 10: [22, 2], 31: [14, 9], 2: [27, 0], 4: [22, 1] };  // TOP2_PROMPT.md §6.5; d4 28/1 -> 22/1: FIX_MORTGAGE_PROMPT.md §3.1 (head 5 -> 11 rows, +c0 c7 c8 c10 c19 c20);
// FIX_CROSS_PROMPT.md §3.2 (rows moved into the head): d0 21/1 -> 19/1 (+c6 c9), d10 24/2 -> 22/2 (+c7 c11), d31 15/10 -> 14/9 (+c10 c19), d2 28/0 -> 27/0 (+c5)

const errors = [];
const fail = m => errors.push(m);
const dataText = html => { const m = html.indexOf("const DATA = "); if (m < 0) throw new Error("DATA not found"); return html.slice(m + 13, html.indexOf("\n", m)).replace(/;\s*$/, ""); };
const sha = t => crypto.createHash("sha256").update(t, "utf8").digest("hex");
let server = null, DOCS_N = 0;

// ---------------------------------------------------------------- 1. data
const html = fs.readFileSync(PAGE, "utf8");
const TEXT = dataText(html), DATA = JSON.parse(TEXT);
// Approved changes of core cells (docs/core_s_changes_*.json, FIX_SAMPLE_PROMPT.md; docs/core_fix_all_*.json, FIX_ALL_PROMPT.md, 2026-12-31):
// exactly these cells may differ from the reference, each from its old to its approved new state; with them put back (scripts/core_changes.mjs),
// DATA must be the reference byte for byte.
const N_CHANGES = approvedCount(ROOT);
const revertS = (data, label) => revertApproved(data, ROOT, fail, label);
const REF = JSON.parse(fs.readFileSync(path.join(ROOT, "docs", "data_reference_2026-12-31.json"), "utf8"));
const prevText = dataText(execFileSync("git", ["show", `${PREV_REF}:frontend/public/review.html`], { cwd: ROOT, maxBuffer: 1 << 30, encoding: "utf8" }));
{
  const same = TEXT === prevText && sha(TEXT) === REF.sha256;
  if (!same && N_CHANGES && !flags.has("--allow-new-docs")) {
    // only the approved s cells differ: the previous build holds every old value, DATA every new value, the rest is the reference
    const prev = JSON.parse(prevText), n0 = errors.length;
    if (sha(prevText) !== REF.sha256) fail(`the build of ${PREV_REF} is not the reference (${REF.sha256})`);
    if (JSON.stringify(revertS(DATA, "DATA")) !== JSON.stringify(prev)) fail(`DATA differs from ${PREV_REF} beyond the approved cell changes (${N_CHANGES} cells)`);
    console.log(`[1] DATA sha256 ${sha(TEXT).slice(0, 16)}…: ${N_CHANGES} approved cell changes (docs/core_s_changes_*.json, docs/core_fix_all_*.json); with them put back, DATA vs ${PREV_REF} / reference ${REF.sha256.slice(0, 8)}: ${errors.length === n0 ? "identical" : "DIFFERENT"}`);
  } else if (!same && flags.has("--allow-new-docs")) {
    // an appendix was added: every existing field must be as in the reference build
    const prev = JSON.parse(prevText), n0 = errors.length;
    if (sha(prevText) !== REF.sha256) fail(`the build of ${PREV_REF} is not the reference (${REF.sha256})`);
    const byId = new Map(DATA.docs.map(d => [d.id, d]));
    prev.docs.forEach(d => { if (JSON.stringify(byId.get(d.id)) !== JSON.stringify(d)) fail(`existing appendix changed: ${d.co} ${d.num} (${d.id})`); });
    for (const k of ["core", "profile"]) for (const [cat, c] of Object.entries(prev[k] || {})) {
      const n = (DATA[k] || {})[cat]; if (!n) { fail(`DATA.${k}.${cat} removed`); continue; }
      if (JSON.stringify(n.rows) !== JSON.stringify(c.rows)) fail(`DATA.${k}.${cat}.rows changed`);
      for (const [doc, cells] of Object.entries(c.cells)) if (JSON.stringify(n.cells[doc]) !== JSON.stringify(cells)) fail(`DATA.${k}.${cat} cells of d${doc} changed`);
      if (c.matrix && JSON.stringify({ ...n.matrix, cells: undefined }) !== JSON.stringify({ ...c.matrix, cells: undefined })) fail(`DATA.${k}.${cat}.matrix rows changed`);
      if (c.matrix) for (const [doc, cells] of Object.entries(c.matrix.cells)) if (JSON.stringify(n.matrix.cells[doc]) !== JSON.stringify(cells)) fail(`DATA.${k}.${cat} matrix of d${doc} changed`);
    }
    if (JSON.stringify(DATA.gt.files) !== JSON.stringify(prev.gt.files)) fail("DATA.gt.files changed");
    const ok = new Map(DATA.outcomes.map(o => [`${o.f}|${o.t}`, o]));
    prev.outcomes.forEach(o => { if (JSON.stringify(ok.get(`${o.f}|${o.t}`)) !== JSON.stringify(o)) fail(`outcome ${o.f} -> ${o.t} changed`); });
    console.log(`[1] new appendices: ${DATA.docs.length - prev.docs.length}; existing data vs ${PREV_REF}: ${errors.length === n0 ? "unchanged" : "CHANGED"}`);
  } else {
    if (TEXT !== prevText) fail(`DATA differs from the build of ${PREV_REF}`);
    if (sha(TEXT) !== REF.sha256) fail(`DATA sha256 ${sha(TEXT)} is not the reference ${REF.sha256}`);
    console.log(`[1] DATA ${Buffer.byteLength(TEXT)} bytes, sha256 ${sha(TEXT).slice(0, 16)}…: ${TEXT === prevText ? "identical to " + PREV_REF : "DIFFERENT from " + PREV_REF}, ${sha(TEXT) === REF.sha256 ? "= reference" : "≠ reference"}`);
  }
  if (!flags.has("--offline")) {
    try {
      const r = await fetch(`${LIVE}?nocache=${Date.now()}`), live = dataText(Buffer.from(await r.arrayBuffer()).toString("utf8"));
      // the live build is this build, or (before this deploy) an earlier approved state: DATA with the newest approved files put back
      // (all of them = the reference the approved changes start from)
      const nBack = live === TEXT ? 0 : liveApprovedState(DATA, live, ROOT), liveOk = nBack >= 0;
      if (!liveOk && !flags.has("--allow-new-docs")) fail("DATA differs from the live build " + LIVE);
      console.log(`[1] live ${LIVE}: ${live === TEXT ? "identical" : liveOk ? `an earlier approved state (not deployed yet: ${approvedFiles(ROOT).slice(-nBack).join(", ")})` : "different"}`);
    } catch (e) { fail(`live build not read (${e.message}); --offline to skip`); }
  }
}
// the mapping against the verified rows (a missing or renamed row fails, nothing is guessed)
for (const [cat, rows] of Object.entries(TOP)) {
  for (const [, l, src, name] of rows) {
    const k = Number(src.slice(1)), list = src[0] === "p" ? DATA.profile?.[cat]?.rows : DATA.core?.[cat]?.rows;
    const got = list && list[k] ? list[k].l : null;
    if (got !== name) fail(`mapping ${cat} "${l}": row ${src} is ${JSON.stringify(got)}, expected ${JSON.stringify(name)}`);
  }
}
for (const cat of Object.keys(DATA.core || {})) if (!TOP[cat]) fail(`category ${cat} has core rows but no approved head mapping`);
// 4. kept in the source and in the standing instructions (TOP2_PROMPT.md §4)
{
  const n0 = errors.length;
  const src = fs.readFileSync(path.join(ROOT, "frontend", "public", "review.html"), "utf8"), cl = fs.readFileSync(path.join(ROOT, "CLAUDE.md"), "utf8");
  if (!/const TOP_ROWS = \{/.test(src) || !/function topDiffs\(/.test(src) || !/function diffTable\(/.test(src)) fail("TOP_ROWS / topDiffs / diffTable missing from frontend/public/review.html");
  const s4 = cl.match(/^## 4\. תצוגה[^\n]*\n([\s\S]*?)(?=^## )/m);
  if (!s4) fail("CLAUDE.md has no section '## 4. תצוגה'");
  else CLAUDE_4.forEach((p, k) => { if (!s4[1].includes(p)) fail(`CLAUDE.md section 4: paragraph ${k + 1} is not word for word TOP2_PROMPT.md §4`); });
  if (/details\.more-diffs|details\.full-detail/.test(cl)) fail("CLAUDE.md still describes details.more-diffs / details.full-detail");
  if (!/validate_top\.mjs/.test(cl)) fail("CLAUDE.md does not name scripts/validate_top.mjs");
  const cf = path.join(ROOT, "docs", "CATEGORIES.md"), ct = fs.existsSync(cf) ? fs.readFileSync(cf, "utf8") : null;
  const sec = ct && ct.match(/^## ראש ההשוואה — פרמטרים מרכזיים\n([\s\S]*?)(?=^## |(?![\s\S]))/m);
  if (!sec) fail("docs/CATEGORIES.md has no section 'ראש ההשוואה — פרמטרים מרכזיים'");
  else {
    if (!sec[1].includes(CATEGORIES_P)) fail("docs/CATEGORIES.md: the paragraph under the head is not word for word TOP2_PROMPT.md §4");
    for (const [cat, rows] of Object.entries(TOP)) {
      const h = sec[1].match(new RegExp("^### " + CAT_HE[cat] + " \\(`" + cat.replace(/\./g, "\\.") + "`\\)[^\\n]*\\n([\\s\\S]*?)(?=^### |(?![\\s\\S]))", "m"));
      if (!h) { fail(`docs/CATEGORIES.md: no list for ${cat}`); continue; }
      const got = h[1].split("\n").filter(x => /^\| /.test(x) && !/^\| קבוצה /.test(x)).map(x => x.slice(2, -2).split(" | "));
      const want = rows.map(([g, l, r, n]) => [g || "—", l, r, n]);
      if (JSON.stringify(got) !== JSON.stringify(want)) fail(`docs/CATEGORIES.md: the list of ${cat} differs from TOP2_PROMPT.md §2`);
    }
  }
  console.log(`[4] mapping in review.html (TOP_ROWS), CLAUDE.md section 4, docs/CATEGORIES.md: ${errors.length === n0 ? "present, word for word" : "see failures"}`);
}
if (flags.has("--data-only") || errors.length) finish();

// ---------------------------------------------------------------- 2. DOM in headless Chrome
server = http.createServer((req, res) => {
  const u = new URL(req.url, "http://x");
  if (u.pathname.startsWith("/api/review/")) { res.writeHead(200, { "Content-Type": "application/json" }); return res.end("{}"); }
  if (u.pathname === "/" || u.pathname === "/index.html") { res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" }); return res.end(html); }
  if (u.pathname.startsWith("/pdf/")) {
    const f = path.join(PDF_DIR, decodeURIComponent(u.pathname.slice(5)));
    if (f.startsWith(PDF_DIR) && fs.existsSync(f) && fs.statSync(f).isFile()) { res.writeHead(200, { "Content-Type": "application/pdf" }); return req.method === "HEAD" ? res.end() : fs.createReadStream(f).pipe(res); }
  }
  res.writeHead(404); res.end();
});
await new Promise(r => server.listen(0, "127.0.0.1", r));
const BASE = `http://127.0.0.1:${server.address().port}`;
if (!CHROME) { fail("Chrome not found (pass --chrome)"); finish(); }
const chromeDir = fs.mkdtempSync(path.join(os.tmpdir(), "vt-chrome-"));
const chrome = spawn(CHROME, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${chromeDir}`, "--no-first-run", "--no-default-browser-check", "--disable-gpu", "--hide-scrollbars", "about:blank"], { stdio: "ignore" });
const portFile = path.join(chromeDir, "DevToolsActivePort");
for (let k = 0; k < 200 && !fs.existsSync(portFile); k++) await sleep(100);
const [port, wsPath] = fs.readFileSync(portFile, "utf8").trim().split(/\r?\n/);
const ws = new WebSocket(`ws://127.0.0.1:${port}${wsPath}`);
await new Promise((ok, ko) => { ws.onopen = ok; ws.onerror = ko; });
let seq = 0; const pending = new Map(); const listeners = [];
ws.onmessage = ev => { const m = JSON.parse(ev.data);
  if (m.id && pending.has(m.id)) { const { ok, ko } = pending.get(m.id); pending.delete(m.id); m.error ? ko(new Error(m.error.message)) : ok(m.result); }
  else if (m.method) listeners.forEach(f => f(m)); };
const send = (method, params = {}, sessionId) => new Promise((ok, ko) => { const id = ++seq; pending.set(id, { ok, ko }); ws.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) })); });
function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

async function openPage(width) {
  const { targetId } = await send("Target.createTarget", { url: "about:blank" });
  const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
  const exc = [];
  listeners.push(m => { if (m.sessionId === sessionId && m.method === "Runtime.exceptionThrown") exc.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text); });
  await send("Runtime.enable", {}, sessionId);
  await send("Page.enable", {}, sessionId);
  await send("Emulation.setDeviceMetricsOverride", { width, height: width <= 600 ? 915 : 900, deviceScaleFactor: 1, mobile: width <= 600 }, sessionId);
  await send("Page.navigate", { url: `${BASE}/?k=test&mode=qa` }, sessionId);
  const ev = async (expr) => { const r = await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true }, sessionId);
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text); return r.result.value; };
  for (let k = 0; k < 300; k++) { if (await ev("typeof DATA !== 'undefined' && typeof showCompare === 'function' && document.readyState === 'complete'").catch(() => false)) break; await sleep(100); }
  await ev(`window.__TOP = ${JSON.stringify(TOP)}; (${IN_PAGE})()`);
  return { ev, exc, close: () => send("Target.closeTarget", { targetId }) };
}

// helpers inside the page (window.__vt)
const IN_PAGE = String(() => {
  const frames = (n = 2) => new Promise(r => { const f = k => k ? requestAnimationFrame(() => f(k - 1)) : r(); f(n); });
  const norm = s => String(s).replace(/\s+/g, " ").trim();
  const NF = ["לא נמצא בנספח", "מפנה לתנאים כלליים שלא אותרו"];
  const docOf = i => docs.find(d => d.i === i);
  const offered = d => Object.keys(COS).filter(id => id !== d.coId && findOutcome(d, id));
  const labelOf = th => { const x = th.querySelector(".rl, .rl-full"); return x ? x.textContent : null; };
  const rowKey = tr => { const b = tr.cells[0].querySelector(".row-all-btn"); return b ? (b.dataset.sec ? "p" : "c") + b.dataset.row : null; };
  const full = () => document.querySelector("#compare > details.all-compare > .ac-body > .core-scroll > table.core-cmp.full-cmp");
  const fullRow = (t, key) => key[0] === "p" ? t.querySelector("tbody.core-profile-rows").rows[Number(key.slice(1)) + 1] : t.querySelector("tbody.core-main-rows").rows[Number(key.slice(1))];
  const heads = t => [...t.tHead.rows[0].cells].map(c => norm(c.textContent));
  const sOf = (d, key) => { const c = key[0] === "p" ? profileCellOf(d, Number(key.slice(1))) : coreCellOf(d, Number(key.slice(1))); return c ? String(c.s).trim() : null; };
  // the differences, computed here from DATA (s, trim, exact); the green of a core row read from the full table's cells
  function expectDiffs(d, ds, ft) {
    const top = new Set(window.__TOP[d.cat].map(m => (m[2][0] === "p" ? "p" : "c") + m[2].slice(1)));
    const keys = [...DATA.core[d.cat].rows.map((_, r) => "c" + r), ...(DATA.profile[d.cat] ? DATA.profile[d.cat].rows.map((_, r) => "p" + r) : [])].filter(k => !top.has(k));
    const dif = keys.filter(k => { const v = ds.map(x => sOf(x, k)); return ds.length > 1 && v.some(x => x !== v[0]); });
    const adv = k => !!fullRow(ft, k).querySelector("td.adv");
    const core = dif.filter(k => k[0] === "c"), prof = dif.filter(k => k[0] === "p");
    return { rows: [...core.filter(adv), ...core.filter(k => !adv(k)), ...prof], same: keys.length - dif.length };
  }
  // the source a tap opens: the sheet body (phone) or the inline row (desktop), as text and links
  async function tapSig(t, td, mob) {
    td.click(); await frames(2);
    let box = mob ? document.querySelector("body > .src-backdrop .src-sheet") : td.closest("tr").nextElementSibling;
    if (!box || (!mob && !box.matches("tr.src-inline-row"))) return null;
    const cl = box.cloneNode(true); cl.querySelectorAll(".src-why").forEach(x => x.remove()); /* TOP3 §3.4: the reason banner of a green head cell */
    const sig = norm(cl.textContent) + " | " + [...box.querySelectorAll("a[href]")].map(a => a.getAttribute("href")).join(" ");
    if (mob) closeSheet(); else td.click();
    await frames(1);
    return sig;
  }
  // phone: scrolled into table x, its floating heads are visible at the top of the screen, each head over its column, also after a
  // horizontal scroll of the table (null when aligned, else the failure)
  async function floatAligned(x, T) {
    const sc = x.closest(".core-scroll");
    const check = async (what) => {
      await frames(3); updateFloats(); await frames(1);
      const f = [...document.querySelectorAll("body > .core-float-head")].find(z => !z.hidden);
      if (!f || f._src !== x) return T + ": no floating heads over " + what;
      const fr = f.getBoundingClientRect();
      if (Math.abs(fr.top) > 1) return T + ": floating heads not at the top of the screen (" + Math.round(fr.top) + "px) " + what;
      const a = [...f.querySelectorAll("thead th")].map(c => c.getBoundingClientRect()), b = [...x.tHead.rows[0].cells].map(c => c.getBoundingClientRect());
      if (a.length !== b.length || a.some((r, k) => Math.abs(r.left - b[k].left) > 1.5 || Math.abs(r.width - b[k].width) > 1.5)) return T + ": floating heads not over the columns " + what;
      return null;
    };
    scrollTo(0, Math.round(scrollY + x.getBoundingClientRect().top) + Math.min(240, x.offsetHeight / 2)); 
    let m = await check("(" + (x.classList.contains("full-cmp") ? "full table" : x.querySelector("tbody.key-rows") ? "head table" : "differences") + ")");
    if (m) return m;
    if (sc.scrollWidth > sc.clientWidth + 2) { sc.scrollLeft = -Math.round((sc.scrollWidth - sc.clientWidth) / 2); sc.dispatchEvent(new Event("scroll")); m = await check("after a horizontal scroll"); sc.scrollLeft = 0; sc.dispatchEvent(new Event("scroll")); }
    return m;
  }
  window.__vt = { frames, norm, NF, docOf, offered, labelOf, rowKey, full, fullRow, heads, expectDiffs, tapSig, floatAligned };
});

async function checkDoc(pg, i, width, subset = null) {
  const mob = width <= 600;
  return pg.ev(`(async () => {
    const { frames, norm, NF, docOf, offered, labelOf, rowKey, full, fullRow, heads, expectDiffs, tapSig, floatAligned } = window.__vt;
    const bad = [], mob = ${mob}, d = docOf(${i}), T = "d${i} @${width}" + (${JSON.stringify(subset)} ? " (subset)" : ""), info = {};
    if (!d) return { bad: [T + ": no doc"], info };
    location.hash = ""; await frames(1);
    const all = offered(d), cos = ${JSON.stringify(subset)} ? all.slice(0, ${subset || 0}) : all;
    showCompare(d, cos); await frames(3);
    const box = document.getElementById("compare"), sel = box.querySelector(":scope > article.sel-compact");
    const head = sel && sel.nextElementSibling, ac = head && head.nextElementSibling;
    if (!head || !head.matches("article.core-panel") || norm(head.querySelector("h2").textContent) !== "טבלת סיכום: הנספח שבחרת מול כל החברות") return { bad: [T + ": no head of the comparison right after the compact head"], info };
    // exactly one collapsed element at the level of the compare view: "הצג את כל ההשוואה", closed; no more-diffs / "פירוט מלא"
    const tops = [...box.querySelectorAll(":scope > details")];
    if (tops.length !== 1 || tops[0] !== ac || !ac.matches("details.all-compare")) bad.push(T + ": " + tops.length + " collapsed sections at the compare level (want only details.all-compare right after the head)");
    if (!ac || !ac.matches("details")) return { bad, info };
    const summ = ac.querySelector(":scope > summary");
    if (ac.open) bad.push(T + ": 'הצג את כל ההשוואה' open by default");
    if (!summ || norm(summ.textContent) !== "הצג את כל ההשוואה") bad.push(T + ": button text " + JSON.stringify(summ && norm(summ.textContent)));
    if (box.querySelector("details.more-diffs, details.full-detail") || [...box.querySelectorAll("summary")].some(x => norm(x.textContent) === "פירוט מלא")) bad.push(T + ": a separate more-diffs / 'פירוט מלא' section is still there");
    const tt = [...head.querySelectorAll("table.core-cmp")];
    if (tt.length !== 1) return { bad: [...bad, T + ": " + tt.length + " tables in the head"], info };
    const t = tt[0], ft = full(), ds = t._ctx.ds;
    if (!ft) return { bad: [...bad, T + ": no full table inside 'הצג את כל ההשוואה'"], info };
    // inside the open area, in order: the differences table, the full table (with "תנאי הפוליסה"), docs-meta, the matrix, the pair cards
    const body = ac.querySelector(":scope > .ac-body"), kids = body ? [...body.children] : [];
    const dt = kids[0] && kids[0].querySelector(":scope > table.core-cmp");
    const order = kids.map(k => k.matches(".core-scroll") ? (k.querySelector(":scope > table.full-cmp") ? "full" : k.querySelector("tbody.diff-rows") ? "diff" : "?") : k.matches(".docs-meta") ? "meta" : k.matches("details.mx-box") ? "matrix" : k.matches("details.core-legend") ? "legend" : k.matches("details.pairwise-box") ? "pairs" : k.tagName);
    const wantOrder = ["diff", "legend", "full", "meta", ...(DATA.core[d.cat].matrix ? ["matrix"] : []), "pairs"];
    if (JSON.stringify(order) !== JSON.stringify(wantOrder)) bad.push(T + ": open area holds " + JSON.stringify(order) + " want " + JSON.stringify(wantOrder));
    if (DATA.profile[d.cat] && !ft.querySelector("tbody.core-profile-rows tr.profile-sec")) bad.push(T + ": no 'תנאי הפוליסה' in the full table");
    const bodies = [...t.tBodies].map(b => b.className);
    if (bodies.filter(c => c !== "core-missing").join() !== "key-rows") bad.push(T + ": head bodies " + bodies);
    const kr = t.querySelector("tbody.key-rows");
    const secOk = (th, span) => th.colSpan === ds.length + 1 && getComputedStyle(th).textAlign === "start" && getComputedStyle(span).position === "sticky";
    if (!kr.rows[0].matches("tr.key-sec") || norm(kr.rows[0].textContent) !== "פרמטרים מרכזיים") bad.push(T + ": no 'פרמטרים מרכזיים' section head");
    else if (!secOk(kr.rows[0].cells[0], kr.rows[0].querySelector(".ks-t"))) bad.push(T + ": section head layout");
    // columns: the same heads and order in the head, the differences and the full table; the same "אין מוצר מקביל" line
    if (JSON.stringify(heads(t)) !== JSON.stringify(heads(ft))) bad.push(T + ": head columns differ from the full table");
    if (JSON.stringify(ft._ctx.ds.map(x => x.i)) !== JSON.stringify(ds.map(x => x.i))) bad.push(T + ": column docs differ from the full table");
    const miss = t.querySelector("tbody.core-missing"), fmiss = ft.querySelector("tbody.core-missing");
    if (!!miss !== !!fmiss || (miss && miss.textContent !== fmiss.textContent)) bad.push(T + ": 'אין מוצר מקביל' line differs from the full table");
    // the head rows: groups, labels, source rows, order; every cell = the full table's
    const want = window.__TOP[d.cat], got = [];
    for (const tr of [...kr.rows].slice(1)) {
      if (tr.matches("tr.key-group")) { got.push(["G", norm(tr.textContent)]); continue; }
      got.push([labelOf(tr.cells[0]), rowKey(tr)]);
      if (tr.cells[0].querySelector(".rn")) bad.push(T + ": row number in the head");
      const fr = fullRow(ft, rowKey(tr));
      if (!fr) { bad.push(T + ": no full row " + rowKey(tr)); continue; }
      if (tr.cells.length !== fr.cells.length) bad.push(T + " " + rowKey(tr) + ": " + tr.cells.length + " cells vs " + fr.cells.length);
      for (let k = 1; k < tr.cells.length; k++) {
        const a = tr.cells[k], b = fr.cells[k];
        /* TOP3 §3.3: the head's green is GREEN_TOP's (checked by validate_top3.mjs) and a decided cell drops its basis note */
        const cls = x => x.className.split(" ").filter(c => c && c !== "adv").join(" "), nb = b && b.cloneNode(true); if (nb) nb.querySelectorAll("span.basis").forEach(x => x.remove());
        if (!b || cls(a) !== cls(b) || (a.textContent !== b.textContent && a.textContent !== nb.textContent) || a.dataset.sec !== b.dataset.sec || a.dataset.r !== b.dataset.r) bad.push(T + " " + rowKey(tr) + " col " + k + ": cell differs from the full table (" + a.className + " / " + (b && b.className) + ")");
      }
    }
    const exp = []; let g2;
    for (const [g, l, src] of want) { if (g && g !== g2) exp.push(["G", g]); g2 = g; exp.push([l, (src[0] === "p" ? "p" : "c") + src.slice(1)]); }
    if (JSON.stringify(got) !== JSON.stringify(exp)) bad.push(T + ": head rows " + JSON.stringify(got) + " want " + JSON.stringify(exp));
    // the differences: computed here, the section head row "הבדלים נוספים בין הנספחים (N)" in the look of "פרמטרים מרכזיים"
    const ex = expectDiffs(d, ds, ft);
    if (!dt) return { bad: [...bad, T + ": no differences table first in the open area"], info };
    const db = dt.querySelector("tbody.diff-rows"), dsec = db.rows[0];
    const drows = [...db.rows].filter(tr => !tr.matches("tr.diff-sec, tr.same-row, tr.diff-none")), dk = drows.map(rowKey);
    info.diffs = dk.length; info.same = ex.same; info.cols = ds.length; info.dsIds = ds.map(x => x.i);
    const mN = dsec && norm(dsec.textContent).match(/^הבדלים נוספים בין הנספחים \\((\\d+)\\)$/);
    if (!dsec.matches("tr.diff-sec") || !mN || Number(mN[1]) !== ex.rows.length || Number(mN[1]) !== dk.length) bad.push(T + ": section head '" + (dsec && norm(dsec.textContent)) + "' for " + dk.length + " rows (computed " + ex.rows.length + ")");
    else {
      const th = dsec.cells[0], kth = kr.rows[0].cells[0];
      if (!secOk(th, dsec.querySelector(".ds-t")) || getComputedStyle(th).backgroundColor !== getComputedStyle(kth).backgroundColor || getComputedStyle(th).color !== getComputedStyle(kth).color) bad.push(T + ": differences section head not in the look of 'פרמטרים מרכזיים'");
    }
    if (JSON.stringify(dk) !== JSON.stringify(ex.rows)) bad.push(T + ": difference rows " + JSON.stringify(dk) + " want " + JSON.stringify(ex.rows));
    const topKeys = new Set(want.map(m => (m[2][0] === "p" ? "p" : "c") + m[2].slice(1)));
    if (dk.some(k => topKeys.has(k))) bad.push(T + ": a head row among the differences");
    const sameTxt = "זהה בכל הנספחים: " + ex.same + " פרמטרים", last = db.rows[db.rows.length - 1];
    if (!last.matches("tr.same-row") || norm(last.textContent) !== sameTxt) bad.push(T + ": same line " + JSON.stringify(norm(last.textContent)) + " want " + JSON.stringify(sameTxt));
    if (!dk.length && !db.querySelector("tr.diff-none")) bad.push(T + ": no 'לא נמצאו הבדלים מהותיים'");
    if (JSON.stringify(heads(dt)) !== JSON.stringify(heads(ft))) bad.push(T + ": difference columns differ from the full table");
    drows.forEach(tr => {
      const k = rowKey(tr), fr = fullRow(ft, k), row = k[0] === "p" ? DATA.profile[d.cat].rows[+k.slice(1)] : DATA.core[d.cat].rows[+k.slice(1)];
      if (labelOf(tr.cells[0]) !== row.l || tr.cells[0].querySelector(".rn")) bad.push(T + " " + k + ": difference label");
      for (let c = 1; c < tr.cells.length; c++) { const a = tr.cells[c], b = fr.cells[c]; if (a.className !== b.className || a.textContent !== b.textContent) bad.push(T + " " + k + " col " + c + ": difference cell differs from the full table"); }
    });
    // no source before a tap; no green on policy-terms rows or grey cells
    for (const tb of [kr, db]) {
      if (tb.querySelector(".cp, .gt-block, .src-inline-row, td a")) bad.push(T + ": quote / link in " + tb.className + " before a tap");
      if (tb.querySelector("td.adv.nf, td.adv[data-sec=p]")) bad.push(T + ": green on a policy-terms row or a grey cell");
      tb.querySelectorAll("td.core-tap").forEach(td => { if (NF.includes(td.querySelector(".cs").textContent.split("הנספח לא מתייחס").join("לא נמצא בנספח") /* FIX_LABELS_PROMPT.md: render-time label */) && !td.classList.contains("nf")) bad.push(T + ": not-found cell not grey"); });
    }
    // the button: full width, centred, about 40px, no marker; the same text when open
    const sr = summ.getBoundingClientRect(), ar = ac.getBoundingClientRect(), ss = getComputedStyle(summ);
    if (sr.height < 38 || sr.height > 48 || Math.abs(sr.width - ar.width) > 1 || ss.textAlign !== "center" || ss.justifyContent !== "center" || ss.display === "list-item") bad.push(T + ": button layout (" + Math.round(sr.height) + "px, " + ss.display + ", " + ss.textAlign + ")");
    // closed: nothing inside it shows; open: all shows; closed again: hidden, with its floating heads
    const insideVis = () => [dt, ft].map(x => x.checkVisibility());
    if (insideVis().some(Boolean)) bad.push(T + ": a table of the closed area is visible");
    ac.open = true; await frames(2);
    if (!insideVis().every(Boolean)) bad.push(T + ": the open area does not show its tables");
    if (norm(summ.textContent) !== "הצג את כל ההשוואה") bad.push(T + ": button text changes when open");
    if (mob && !${JSON.stringify(subset)}) for (const x of [dt, ft]) { const m = await floatAligned(x, T); if (m) bad.push(m); }
    // a tap in the differences opens the cell's own source
    const dtd = db.querySelector("td.core-tap");
    if (dtd) {
      const k = rowKey(dtd.closest("tr")), a = await tapSig(dt, dtd, mob), b = await tapSig(ft, fullRow(ft, k).cells[+dtd.dataset.k + 1], mob);
      if (!a || a !== b) bad.push(T + ": difference tap source differs from the full table's (" + k + ")");
    }
    // a tap on a head cell (a core row and the policy-terms row) opens the same source as the full table
    for (const sec of ["", "p"]) {
      const td = [...kr.querySelectorAll("td.core-tap")].find(x => (x.dataset.sec || "") === sec);
      if (!td) continue;
      const k = rowKey(td.closest("tr")), a = await tapSig(t, td, mob), b = await tapSig(ft, fullRow(ft, k).cells[+td.dataset.k + 1], mob);
      if (!a || a !== b) bad.push(T + ": head tap source differs from the full table's (" + k + ")");
    }
    scrollTo(0, Math.round(scrollY + dt.getBoundingClientRect().top) + 60); await frames(3);
    ac.open = false; await frames(3);
    if (insideVis().some(Boolean)) bad.push(T + ": a table still visible after closing");
    if ([...document.querySelectorAll("body > .core-float-head")].some(x => !x.hidden && (x._src === dt || x._src === ft))) bad.push(T + ": floating heads of the closed area");
    scrollTo(0, 0); await frames(2);
    if (${JSON.stringify(subset)}) return { bad, info };
    // the phone: the head of the comparison starts on the first screen; its floating heads stay on top and on the columns
    if (mob) {
      const hr = head.getBoundingClientRect(), kt = kr.rows[0].getBoundingClientRect();
      if (hr.top >= innerHeight || kt.top >= innerHeight) bad.push(T + ": the head of the comparison does not start on the first screen (" + Math.round(kt.top) + "px)");
      // (with the area open, so that the page scrolls past the head table's own column heads)
      ac.open = true; await frames(2);
      const m = await floatAligned(t, T); if (m) bad.push(m);
      ac.open = false; scrollTo(0, 0); await frames(2);
    }
    // "לפרופיל המלא ולסעיפי הנספח": opens "הצג את כל ההשוואה" at "תנאי הפוליסה", not the single-appendix page, no hash change
    /* TOP3_PROMPT.md §3.1: no link in the selected card; the link stays in the source cards */
    if (sel.querySelector("a")) bad.push(T + ": a link in the selected card (TOP3 §3.1)");
    {
      const h0 = location.hash;
      // from a source card
      ac.open = false; scrollTo(0, 0); await frames(2);
      const td = kr.querySelector("td.core-tap"); td.click(); await frames(2);
      const card = mob ? document.querySelector("body > .src-backdrop .src-sheet") : td.closest("tr").nextElementSibling, pl2 = card && card.querySelector("a.profile-link");
      if (pl2) { pl2.click(); await frames(3); if (!ac.open || location.hash !== h0 || document.querySelector(".src-backdrop")) bad.push(T + ": profile link of a source card");
        const ps = ft.querySelector("tr.profile-sec"), r = ps && ps.getBoundingClientRect();
        if (!d.replacedPdf && (!r || r.bottom < 0 || r.top > innerHeight)) bad.push(T + ": 'תנאי הפוליסה' not shown after the profile link"); }
      else if (!d.replacedPdf) bad.push(T + ": no profile link in the source card");
      if (!mob && t.querySelector("tr.src-inline-row")) td.click();
      // a re-render of the same view (QA / client mode) keeps the state; a new entry starts closed
      ac.open = true; showCompare(d, cos, { keep: true }); await frames(3);
      const ac2 = document.querySelector("#compare > details.all-compare");
      if (!ac2 || !ac2.open) bad.push(T + ": a re-render of the same view closed 'הצג את כל ההשוואה'");
      showCompare(d, cos); await frames(2);
      if (document.querySelector("#compare > details.all-compare").open) bad.push(T + ": a new entry did not start closed");
    }
    // the list's "פרופיל הנספח (נספח בודד)" opens the single-appendix page; #profile-N still does
    const la = document.querySelector('#list a.profile-single[href="#profile-' + d.i + '"]');
    if (la) {
      la.click(); await frames(3);
      if (document.getElementById("view-profile").hidden || !document.getElementById("view-compare").hidden) bad.push(T + ": the list's single-appendix link does not open the single-appendix page");
      history.replaceState(null, "", location.pathname + location.search); routeProfile(); await frames(1);
    }
    location.hash = "#profile-" + d.i; await frames(3);
    if (document.getElementById("view-profile").hidden || !document.getElementById("view-compare").hidden) bad.push(T + ": #profile-" + d.i + " does not open the single-appendix page");
    history.replaceState(null, "", location.pathname + location.search); routeProfile(); await frames(1);
    return { bad, info };
  })()`);
}

// differences / same of one doc for given columns, from s alone (trim, exact; the head rows excluded), on a given DATA
const BASE_DATA = N_CHANGES ? revertS(DATA, "DATA (counts)") : DATA;
function countDiffs(data, i, dsIds) {
  const d = data.docs.find(x => x.i === i), top = new Set(TOP[d.cat].map(m => (m[2][0] === "p" ? "p" : "c") + m[2].slice(1)));
  const keys = [...data.core[d.cat].rows.map((_, r) => "c" + r), ...(data.profile[d.cat] ? data.profile[d.cat].rows.map((_, r) => "p" + r) : [])].filter(k => !top.has(k));
  const sOf = (j, k) => { const cs = (k[0] === "p" ? data.profile : data.core)[d.cat].cells[String(j)]; const c = cs && cs[+k.slice(1)]; return c ? String(c.s).trim() : null; };
  const dif = keys.filter(k => { const v = dsIds.map(j => sOf(j, k)); return dsIds.length > 1 && v.some(x => x !== v[0]); }).length;
  return [dif, keys.length - dif];
}
const DOCS = process.env.VT_DOCS ? process.env.VT_DOCS.split(",").map(Number) : DATA.docs.map(d => d.i);
DOCS_N = DOCS.length;
for (const width of [412, 1440]) {
  const pg = await openPage(width);
  // the list (ORDER: the appendices it lists): the single-appendix link, with its label, except a replaced PDF
  const lst = await pg.ev(`(() => { const out = []; if (document.querySelectorAll("#list a.profile-single").length !== ORDER.filter(d => !d.replacedPdf).length) out.push("list: " + document.querySelectorAll("#list a.profile-single").length + " single-appendix links"); for (const d of ORDER) { const a = document.querySelector('#list a.profile-single[href="#profile-' + d.i + '"]');
    if (d.replacedPdf ? a : !a || a.textContent !== "פרופיל הנספח (נספח בודד)") out.push("d" + d.i + ": list link"); } return out; })()`);
  lst.forEach(m => fail(`@${width} ${m}`));
  // the page's one mapping (TOP_ROWS) is the client's mapping above, entry for entry, and every entry resolves (ok)
  const pm = await pg.ev(`JSON.stringify(Object.fromEntries(Object.keys(TOP_ROWS).map(c => [c, topRowsOf(c).map((m, k) => [m.g, m.l, TOP_ROWS[c][k].r, m.name, m.ok])])))`);
  const want = JSON.stringify(Object.fromEntries(Object.entries(TOP).map(([c, rows]) => [c, rows.map(m => [...m, true])])));
  if (pm !== want) fail(`@${width} TOP_ROWS in the page differs from the client's mapping: ${pm.slice(0, 400)}`);
  let n = 0;
  for (const i of DOCS) {
    const r = await checkDoc(pg, i, width);
    r.bad.forEach(m => fail(m)); n++;
    if (REF_COUNTS[i]) {
      // the client's reference counts hold on the reference data (the approved s changes put back), and the page's counts are the
      // same rule computed here on this DATA for the same columns
      const base = countDiffs(N_CHANGES ? BASE_DATA : DATA, i, r.info.dsIds), now = countDiffs(DATA, i, r.info.dsIds);
      if (base[0] !== REF_COUNTS[i][0] || base[1] !== REF_COUNTS[i][1]) fail(`d${i} @${width}: ${base.join("/")} on the reference data, reference ${REF_COUNTS[i].join("/")}`);
      if (r.info.diffs !== now[0] || r.info.same !== now[1]) fail(`d${i} @${width}: page ${r.info.diffs}/${r.info.same}, computed ${now.join("/")}`);
      console.log(`[5] d${i} @${width}: differences ${r.info.diffs} / same ${r.info.same}` + (N_CHANGES ? ` (reference data ${base.join("/")} = reference ${REF_COUNTS[i].join("/")})` : ` (reference ${REF_COUNTS[i].join("/")})`));
    }
  }
  console.log(`[2] @${width}: ${n} documents checked, list links checked`);
  // 3. fewer companies: computed again
  for (const cat of Object.keys(TOP)) {
    const d = DATA.docs.find(x => x.cat === cat && (!process.env.VT_DOCS || DOCS.includes(x.i)));
    if (!d) continue;
    const a = await checkDoc(pg, d.i, width, 2);
    a.bad.forEach(m => fail(m));
    console.log(`[3] d${d.i} @${width} two companies: ${a.info.cols} columns, differences ${a.info.diffs} / same ${a.info.same}`);
  }
  if (pg.exc.length) pg.exc.forEach(e => fail(`JS exception @${width}: ${e}`));
  console.log(`[2] @${width}: ${pg.exc.length} JS exceptions`);
  await pg.close();
}
await new Promise(r => { ws.onclose = r; ws.close(); setTimeout(r, 2000); }); chrome.kill();
finish();

function finish() {
  try { server?.close(); } catch {}
  if (errors.length) {
    console.error(`TOP VALIDATION FAILED (${errors.length}):\n` + errors.slice(0, 80).join("\n"));
    process.exit(1);
  }
  console.log(flags.has("--data-only") ? "TOP VALIDATION OK (data, mapping and rules only; no DOM checks)" : `TOP VALIDATION OK: DATA byte-for-byte the reference${N_CHANGES ? ` (with the ${N_CHANGES} approved cell changes put back)` : ""}; head / "הצג את כל ההשוואה" checked on ${DOCS_N} documents at 412px and 1440px.`);
  process.exit(0);
}
