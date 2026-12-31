// Head-of-comparison gate (client, TOP_PROMPT.md 2026-12-31). Must exit 0 before any deploy.
//
//   node scripts/validate_top.mjs [built.html] [--prev-ref REF] [--pdf-dir DIR] [--chrome EXE] [--offline] [--allow-new-docs] [--data-only]
//
// 1. Data: DATA is byte for byte the reference (docs/data_reference_2026-12-31.json sha256), the build of git REF (default d42589c)
//    and the live build (https://polydata-review.vercel.app; --offline skips the live one). --allow-new-docs (an appendix added): the
//    existing data must still equal the reference build field by field (docs, core / profile cells and rows, gt, outcomes); only new
//    appendices may be added. The head mapping (TOP below, the client's §3) resolves on the verified row names of DATA.
// 2. DOM in headless Chrome, every doc of DATA.docs at 412px and 1440px, all companies chosen: the head of the comparison right after the
//    compact head holds only "פרמטרים מרכזיים" (mapping, labels, source rows, order; every cell = the full table's cell in text and
//    classes); then details.more-diffs and details.full-detail, both closed; the differences computed here from s (trim, exact) equal
//    the section's rows in order, none of the head; N in the summary; "זהה בכל הנספחים: N פרמטרים" inside the section; columns as in
//    the full table; opening / closing the section shows / hides its table (and its floating heads on a phone); a tap on a head cell
//    and a difference cell opens the same source as the full table's cell; no quote before a tap, no green on policy-terms rows or
//    nf cells; "לפרופיל המלא ולסעיפי הנספח" opens "פירוט מלא" at "תנאי הפוליסה" (no single-appendix page, no hash change);
//    "#profile-N" still opens the single-appendix page, the list links it as "פרופיל הנספח (נספח בודד)"; no JS errors.
// 3. One doc per category with fewer companies chosen: the differences are computed again.
// 4. The mapping and the rules are kept in the source (frontend/public/review.html TOP_ROWS) and in CLAUDE.md.
// 5. Reference counts with all companies (differences / same): d10 25/2, d31 17/12, d2 32/0, d4 28/1, d0 23/1.
import fs from "node:fs";
import crypto from "node:crypto";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { execFileSync, spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const argv = process.argv.slice(2);
const opt = (name, dflt) => { const k = argv.indexOf(name); return k >= 0 ? argv[k + 1] : dflt; };
const flags = new Set(argv.filter(a => a.startsWith("--")));
const positional = argv.filter((a, k) => !a.startsWith("--") && !(k && ["--prev-ref", "--pdf-dir", "--chrome"].includes(argv[k - 1])));
const PAGE = path.resolve(positional[0] || path.join(ROOT, "frontend", "public", "review.html"));
const PREV_REF = opt("--prev-ref", "d42589c");
const LIVE = "https://polydata-review.vercel.app/";
const PDF_DIR = path.resolve(opt("--pdf-dir", path.join(ROOT, "..", "..", "polydata-review", "pdf")));
const CHROME = opt("--chrome", ["C:/Program Files/Google/Chrome/Application/chrome.exe", "/usr/bin/google-chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"].find(p => fs.existsSync(p)));

// the client's mapping (TOP_PROMPT.md §3): group, label shown, source row, its verified name
const PAY = "תגמול", TERMS = "השתתפות, תקופות וחריגים";
const TOP = {
  "health.critical_illness.cancer": [
    [PAY, "סוג תגמול", "p0", "סוג התגמול"], [PAY, "סכום ביטוח", "c0", "סכום ביטוח למקרה ראשון"],
    [PAY, "סרטן מוקדם / CIS – מצבים מכוסים, % / תקרה", "c4", "סרטן מוקדם / CIS – מצבים מכוסים, % / תקרה"],
    [TERMS, "השתתפות עצמית", "c20", "השתתפות עצמית"], [TERMS, "תקופת אכשרה", "c1", "תקופת אכשרה למקרה ראשון"],
    [TERMS, "תקופת הישרדות", "c3", "תקופת הישרדות וסיבת המוות"], [TERMS, "מלחמה / טרור", "c17", "מלחמה / טרור"],
    [TERMS, "מצב רפואי קודם", "c16", "מצב רפואי קודם"], [TERMS, "חריגים כלליים נוספים", "c23", "חריגים כלליים נוספים"],
  ],
  "health.critical_illness.general": [
    [PAY, "סוג תגמול", "p0", "סוג התגמול"], [PAY, "סכום ביטוח", "c0", "סכום ביטוח למקרה ראשון ושיעור לפי קבוצה"],
    [PAY, "פיצוי חלקי / מחלות בדרגה מוקדמת — מצבים, % ותקרה", "c5", "פיצוי חלקי / מחלות בדרגה מוקדמת — מצבים, % ותקרה"],
    [TERMS, "תקופת אכשרה", "c1", "תקופת אכשרה (כללית / לסרטן / חריגים כגון תאונה)"],
    [TERMS, "תקופת הישרדות", "c3", "תקופת הישרדות, סיבת המוות ותשלום בפטירה"],
    [TERMS, "מצב רפואי קודם", "c15", "מצב רפואי קודם (אבחנה מתועדת לפני הצטרפות / תהליך בירור / חריג גילוי / משך)"],
    [TERMS, "מלחמה / טרור / מהומות", "c16", "מלחמה / טרור / מהומות (כולל תנאי השתתפות פעילה)"],
    [TERMS, "חריגים כלליים נוספים", "c21", "חריגים כלליים נוספים"],
  ],
  "health.surgeries.israel": [
    [null, "סוג הכיסוי", "c0", "סוג הכיסוי (מהשקל הראשון / משלים שב\"ן / עם השתתפות עצמית)"],
    [PAY, "סוג תגמול", "p0", "סוג התגמול"], [PAY, "ניתוח אצל נותן שירות בהסדר", "c5", "ניתוח אצל נותן שירות בהסדר"],
    [PAY, "שכר מנתח ושכר רופא מרדים", "c7", "שכר מנתח ושכר רופא מרדים"],
    [TERMS, "השתתפות עצמית", "c3", "השתתפות עצמית – סכום ועל אילו כיסויים חלה"], [TERMS, "תקופת אכשרה", "c16", "תקופת אכשרה וחריג תאונה"],
    [TERMS, "מלחמה, איבה ושירות ביטחוני", "c20", "מלחמה, איבה ושירות ביטחוני"],
    [TERMS, "חריגים ייחודיים ותחולת חריגי התנאים הכלליים", "c21", "חריגים ייחודיים ותחולת חריגי התנאים הכלליים"],
  ],
  "health.transplants": [
    [null, "גיאוגרפיה ומסגרת הכיסוי", "c0", "גיאוגרפיה ומסגרת הכיסוי (חו\"ל / ישראל / טיפולים מיוחדים)"],
    [PAY, "סוג תגמול", "p0", "סוג התגמול"], [PAY, "תקרת שיפוי — השתלה", "c4", "תקרת שיפוי — השתלה (איבר מאדם / מח עצם מתורם / לב מלאכותי)"],
    [TERMS, "תקופת אכשרה", "c23", "תקופת אכשרה וחריג תאונה"], [TERMS, "מצב רפואי קודם", "c28", "מצב רפואי קודם"],
  ],
  "life.mortgage_life": [
    [PAY, "סוג תגמול", "p0", "סוג התגמול"], [PAY, "חישוב סכום הביטוח ומעקב אחר יתרת ההלוואה", "c5", "חישוב סכום הביטוח ומעקב אחר יתרת ההלוואה"],
    [PAY, "תקרה סטטוטורית ושיעור כיסוי", "c6", "תקרה סטטוטורית ושיעור כיסוי"],
    [TERMS, "תקופת אכשרה", "c4", "תקופת אכשרה (ומקרה ביטוח במהלכה)"], [TERMS, "חריג התאבדות", "c14", "חריג התאבדות"],
  ],
};
const REF_COUNTS = { 10: [25, 2], 31: [17, 12], 2: [32, 0], 4: [28, 1], 0: [23, 1] };

const errors = [];
const fail = m => errors.push(m);
const dataText = html => { const m = html.indexOf("const DATA = "); if (m < 0) throw new Error("DATA not found"); return html.slice(m + 13, html.indexOf("\n", m)).replace(/;\s*$/, ""); };
const sha = t => crypto.createHash("sha256").update(t, "utf8").digest("hex");
let server = null;

// ---------------------------------------------------------------- 1. data
const html = fs.readFileSync(PAGE, "utf8");
const TEXT = dataText(html), DATA = JSON.parse(TEXT);
const REF = JSON.parse(fs.readFileSync(path.join(ROOT, "docs", "data_reference_2026-12-31.json"), "utf8"));
const prevText = dataText(execFileSync("git", ["show", `${PREV_REF}:frontend/public/review.html`], { cwd: ROOT, maxBuffer: 1 << 30, encoding: "utf8" }));
{
  const same = TEXT === prevText && sha(TEXT) === REF.sha256;
  if (!same && flags.has("--allow-new-docs")) {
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
      if (live !== TEXT && !flags.has("--allow-new-docs")) fail("DATA differs from the live build " + LIVE);
      console.log(`[1] live ${LIVE}: ${live === TEXT ? "identical" : "different"}`);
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
// 4. kept in the source and in the standing instructions
{
  const src = fs.readFileSync(path.join(ROOT, "frontend", "public", "review.html"), "utf8"), cl = fs.readFileSync(path.join(ROOT, "CLAUDE.md"), "utf8");
  if (!/const TOP_ROWS = \{/.test(src) || !/function topDiffs\(/.test(src) || !/function moreDiffs\(/.test(src)) fail("TOP_ROWS / topDiffs / moreDiffs missing from frontend/public/review.html");
  if (!/validate_top\.mjs/.test(cl) || !/TOP_PROMPT\.md/.test(cl)) fail("CLAUDE.md does not hold the TOP_PROMPT.md rules / validate_top.mjs");
  console.log(`[4] mapping in review.html (TOP_ROWS), rules in CLAUDE.md: ${errors.length ? "see failures" : "present"}`);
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
  const full = () => document.querySelector("#compare details.full-detail > .fd-body > .core-scroll > table.core-cmp");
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
    const sig = norm(box.textContent) + " | " + [...box.querySelectorAll("a[href]")].map(a => a.getAttribute("href")).join(" ");
    if (mob) closeSheet(); else td.click();
    await frames(1);
    return sig;
  }
  window.__vt = { frames, norm, NF, docOf, offered, labelOf, rowKey, full, fullRow, heads, expectDiffs, tapSig };
});

async function checkDoc(pg, i, width, subset = null) {
  const mob = width <= 600;
  return pg.ev(`(async () => {
    const { frames, norm, NF, docOf, offered, labelOf, rowKey, full, fullRow, heads, expectDiffs, tapSig } = window.__vt;
    const bad = [], mob = ${mob}, d = docOf(${i}), T = "d${i} @${width}" + (${JSON.stringify(subset)} ? " (subset)" : ""), info = {};
    if (!d) return { bad: [T + ": no doc"], info };
    location.hash = ""; await frames(1);
    const all = offered(d), cos = ${JSON.stringify(subset)} ? all.slice(0, ${subset || 0}) : all;
    showCompare(d, cos); await frames(3);
    const box = document.getElementById("compare"), sel = box.querySelector(":scope > article.sel-compact");
    const head = sel && sel.nextElementSibling, md = head && head.nextElementSibling, fd = md && md.nextElementSibling;
    if (!head || !head.matches("article.core-panel") || norm(head.querySelector("h2").textContent) !== "טבלת סיכום: הנספח שבחרת מול כל החברות") return { bad: [T + ": no head of the comparison right after the compact head"], info };
    if (!md || !md.matches("details.more-diffs") || md.open) bad.push(T + ": details.more-diffs missing or open");
    if (!fd || !fd.matches("details.full-detail") || fd.open || norm(fd.querySelector(":scope > summary").textContent) !== "פירוט מלא") bad.push(T + ": details.full-detail missing or open");
    const tt = [...head.querySelectorAll("table.core-cmp")];
    if (tt.length !== 1) return { bad: [...bad, T + ": " + tt.length + " tables in the head"], info };
    const t = tt[0], ft = full(), ds = t._ctx.ds;
    if (!ft) return { bad: [...bad, T + ": no full table"], info };
    const bodies = [...t.tBodies].map(b => b.className);
    if (bodies.filter(c => c !== "core-missing").join() !== "key-rows") bad.push(T + ": head bodies " + bodies);
    const kr = t.querySelector("tbody.key-rows");
    if (!kr.rows[0].matches("tr.key-sec") || norm(kr.rows[0].textContent) !== "פרמטרים מרכזיים") bad.push(T + ": no 'פרמטרים מרכזיים' section head");
    else { const th = kr.rows[0].cells[0], st = getComputedStyle(th); if (th.colSpan !== ds.length + 1 || st.textAlign !== "start" || getComputedStyle(th.querySelector(".ks-t")).position !== "sticky") bad.push(T + ": section head layout"); }
    // columns: the same heads and order in the head, the differences and the full table
    if (JSON.stringify(heads(t)) !== JSON.stringify(heads(ft))) bad.push(T + ": head columns differ from the full table");
    if (JSON.stringify(ft._ctx.ds.map(x => x.i)) !== JSON.stringify(ds.map(x => x.i))) bad.push(T + ": column docs differ from the full table");
    const miss = t.querySelector("tbody.core-missing"), fmiss = ft.querySelector("tbody.core-missing");
    if (!!miss !== !!fmiss || (miss && miss.textContent !== fmiss.textContent)) bad.push(T + ": 'אין מוצר מקביל' line differs from the full table");
    // the rows: groups, labels, source rows, order; every cell = the full table's
    const want = window.__TOP[d.cat], got = [];
    let group;
    for (const tr of [...kr.rows].slice(1)) {
      if (tr.matches("tr.key-group")) { group = norm(tr.textContent); got.push(["G", group]); continue; }
      got.push([labelOf(tr.cells[0]), rowKey(tr)]);
      if (tr.cells[0].querySelector(".rn")) bad.push(T + ": row number in the head");
      const fr = fullRow(ft, rowKey(tr));
      if (!fr) { bad.push(T + ": no full row " + rowKey(tr)); continue; }
      if (tr.cells.length !== fr.cells.length) bad.push(T + " " + rowKey(tr) + ": " + tr.cells.length + " cells vs " + fr.cells.length);
      for (let k = 1; k < tr.cells.length; k++) {
        const a = tr.cells[k], b = fr.cells[k];
        if (!b || a.className !== b.className || a.textContent !== b.textContent || a.dataset.sec !== b.dataset.sec || a.dataset.r !== b.dataset.r) bad.push(T + " " + rowKey(tr) + " col " + k + ": cell differs from the full table (" + a.className + " / " + (b && b.className) + ")");
      }
    }
    const exp = []; let g2;
    for (const [g, l, src] of want) { if (g && g !== g2) exp.push(["G", g]); g2 = g; exp.push([l, (src[0] === "p" ? "p" : "c") + src.slice(1)]); }
    if (JSON.stringify(got) !== JSON.stringify(exp)) bad.push(T + ": head rows " + JSON.stringify(got) + " want " + JSON.stringify(exp));
    // the differences
    const ex = expectDiffs(d, ds, ft);
    const sum = norm(md.querySelector(":scope > summary").textContent), mN = sum.match(/^הבדלים נוספים בין הנספחים \\((\\d+)\\)$/);
    const dt = md.querySelector("table.core-cmp"), drows = dt ? [...dt.querySelector("tbody.diff-rows").rows].filter(tr => !tr.matches("tr.same-row")) : [];
    const dk = drows.map(rowKey);
    info.diffs = dk.length; info.same = ex.same; info.cols = ds.length;
    if (!mN || Number(mN[1]) !== dk.length) bad.push(T + ": summary '" + sum + "' for " + dk.length + " rows");
    if (JSON.stringify(dk) !== JSON.stringify(ex.rows)) bad.push(T + ": difference rows " + JSON.stringify(dk) + " want " + JSON.stringify(ex.rows));
    const topKeys = new Set(want.map(m => (m[2][0] === "p" ? "p" : "c") + m[2].slice(1)));
    if (dk.some(k => topKeys.has(k))) bad.push(T + ": a head row among the differences");
    const sameTxt = "זהה בכל הנספחים: " + ex.same + " פרמטרים";
    const sameEl = md.querySelector("tr.same-row, p.md-same");
    if (!sameEl || norm(sameEl.textContent) !== sameTxt) bad.push(T + ": same line " + JSON.stringify(sameEl && norm(sameEl.textContent)) + " want " + JSON.stringify(sameTxt));
    if (!dk.length && !md.querySelector("p.md-none")) bad.push(T + ": no 'לא נמצאו הבדלים מהותיים'");
    if (dt) {
      if (JSON.stringify(heads(dt)) !== JSON.stringify(heads(ft))) bad.push(T + ": difference columns differ from the full table");
      drows.forEach(tr => {
        const k = rowKey(tr), fr = fullRow(ft, k), row = k[0] === "p" ? DATA.profile[d.cat].rows[+k.slice(1)] : DATA.core[d.cat].rows[+k.slice(1)];
        if (labelOf(tr.cells[0]) !== row.l || tr.cells[0].querySelector(".rn")) bad.push(T + " " + k + ": difference label");
        for (let c = 1; c < tr.cells.length; c++) { const a = tr.cells[c], b = fr.cells[c]; if (a.className !== b.className || a.textContent !== b.textContent) bad.push(T + " " + k + " col " + c + ": difference cell differs from the full table"); }
      });
    }
    // no source before a tap; no green on policy-terms rows or grey cells
    for (const tb of [kr, ...(dt ? [dt.querySelector("tbody.diff-rows")] : [])]) {
      if (tb.querySelector(".cp, .gt-block, .src-inline-row, td a")) bad.push(T + ": quote / link in " + tb.className + " before a tap");
      if (tb.querySelector("td.adv.nf, td.adv[data-sec=p]")) bad.push(T + ": green on a policy-terms row or a grey cell");
      tb.querySelectorAll("td.core-tap").forEach(td => { if (NF.includes(td.querySelector(".cs").textContent) && !td.classList.contains("nf")) bad.push(T + ": not-found cell not grey"); });
    }
    // open / close the differences: the table shows / hides, with its floating heads on a phone
    if (dt) {
      if (dt.checkVisibility()) bad.push(T + ": difference table visible while closed");
      md.open = true; await frames(2);
      if (!dt.checkVisibility()) bad.push(T + ": difference table hidden while open");
      if (mob) {
        scrollTo(0, Math.round(scrollY + dt.getBoundingClientRect().top) + 80); await frames(3);
        const f = [...document.querySelectorAll("body > .core-float-head")].find(x => !x.hidden);
        if (!f || f._src !== dt) bad.push(T + ": no floating heads over the open difference table");
      }
      // a tap in the differences opens the cell's own source
      const dtd = dt.querySelector("tbody.diff-rows td.core-tap");
      if (dtd) {
        const k = rowKey(dtd.closest("tr")), a = await tapSig(dt, dtd, mob);
        fd.open = true; await frames(2);
        const b = await tapSig(ft, fullRow(ft, k).cells[+dtd.dataset.k + 1], mob);
        fd.open = false; await frames(1);
        if (!a || a !== b) bad.push(T + ": difference tap source differs from the full table's (" + k + ")");
      }
      md.open = false; await frames(2);
      if (dt.checkVisibility()) bad.push(T + ": difference table visible after closing");
      if (mob && [...document.querySelectorAll("body > .core-float-head")].some(x => !x.hidden && x._src === dt)) bad.push(T + ": floating heads of the closed difference table");
      scrollTo(0, 0); await frames(2);
    }
    // a tap on a head cell (a core row and the policy-terms row) opens the same source as the full table
    for (const sec of ["", "p"]) {
      const td = [...kr.querySelectorAll("td.core-tap")].find(x => (x.dataset.sec || "") === sec);
      if (!td) continue;
      const k = rowKey(td.closest("tr")), a = await tapSig(t, td, mob);
      fd.open = true; await frames(2);
      const b = await tapSig(ft, fullRow(ft, k).cells[+td.dataset.k + 1], mob);
      fd.open = false; await frames(1);
      if (!a || a !== b) bad.push(T + ": head tap source differs from the full table's (" + k + ")");
    }
    if (${JSON.stringify(subset)}) return { bad, info };
    // "לפרופיל המלא ולסעיפי הנספח": opens "פירוט מלא" at "תנאי הפוליסה", not the single-appendix page, no hash change
    const pl = sel.querySelector("a.profile-link");
    if (pl) {
      const h0 = location.hash; pl.click(); await frames(3);
      const ps = ft.querySelector("tr.profile-sec"), r = ps && ps.getBoundingClientRect();
      if (!fd.open) bad.push(T + ": profile link did not open 'פירוט מלא'");
      if (location.hash !== h0 || !document.getElementById("view-profile").hidden || document.getElementById("view-compare").hidden) bad.push(T + ": profile link opened the single-appendix page");
      if (!r || r.bottom < 0 || r.top > innerHeight) bad.push(T + ": 'תנאי הפוליסה' not shown after the profile link");
      // the same from a source card
      fd.open = false; scrollTo(0, 0); await frames(2);
      const td = kr.querySelector("td.core-tap"); td.click(); await frames(2);
      const card = mob ? document.querySelector("body > .src-backdrop .src-sheet") : td.closest("tr").nextElementSibling, pl2 = card && card.querySelector("a.profile-link");
      if (pl2) { pl2.click(); await frames(3); if (!fd.open || location.hash !== h0 || document.querySelector(".src-backdrop")) bad.push(T + ": profile link of a source card"); }
      else if (!d.replacedPdf) bad.push(T + ": no profile link in the source card");
      if (!mob && t.querySelector("tr.src-inline-row")) td.click();
    } else if (!d.replacedPdf) bad.push(T + ": no profile link in the compact head");
    // #profile-N: still the single-appendix page
    location.hash = "#profile-" + d.i; await frames(3);
    if (document.getElementById("view-profile").hidden || !document.getElementById("view-compare").hidden) bad.push(T + ": #profile-" + d.i + " does not open the single-appendix page");
    history.replaceState(null, "", location.pathname + location.search); routeProfile(); await frames(1);
    return { bad, info };
  })()`);
}

const DOCS = process.env.VT_DOCS ? process.env.VT_DOCS.split(",").map(Number) : DATA.docs.map(d => d.i);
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
    if (REF_COUNTS[i] && (r.info.diffs !== REF_COUNTS[i][0] || r.info.same !== REF_COUNTS[i][1])) fail(`d${i} @${width}: ${r.info.diffs}/${r.info.same}, reference ${REF_COUNTS[i].join("/")}`);
    if (REF_COUNTS[i]) console.log(`[5] d${i} @${width}: differences ${r.info.diffs} / same ${r.info.same} (reference ${REF_COUNTS[i].join("/")})`);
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
  console.log(`TOP VALIDATION OK: DATA byte-for-byte the reference; head / differences / full detail checked on ${DOCS.length} documents at 412px and 1440px.`);
  process.exit(0);
}
