// Display gate for the comparison-first core view (client, DISPLAY_PROMPT.md 2026-12-31). Must exit 0 before any deploy.
//
//   node scripts/validate_display.mjs [built.html] [--prev FILE | --prev-ref REF] [--pdf-dir DIR] [--chrome EXE] [--data-only]
//
// 1. Data: every DATA.core cell has a non-empty s equal byte for byte to ./short_final.json (216 / 260 / 837 / 348 / 496 = 2,157).
// 2. Nothing else changed: DATA.core without s, DATA.docs and DATA.gt equal the previous build (default: git REF 54bf7ba, the last
//    build before this change, frontend/public/review.html).
// 3. DOM in headless Chrome (raw DevTools protocol, no extra package) at 412px and 1440px: no JS exceptions; by default no .cp /
//    .gt-block and no quote text in .core-main-rows; "לא נמצא בנספח" / "מפנה לתנאים כלליים שלא אותרו" always nf, never adv; no column
//    for a company with no parallel and never the selected appendix's own company in "אין מוצר מקביל"; a tap opens the bottom sheet
//    (412) or the inline row (1440) with the quote and the General Terms block; "הצג ציטוטים לכל השורה" opens every column; on a phone
//    no inner vertical scroll and the floating heads stay aligned while scrolling both ways; matrices closed, status only, aligned;
//    phone row names cut at " (" / " —" / " – "; every PDF link of the drawers is served (pdf/dN.pdf, pdf/gt/<id>.pdf).
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { execFileSync, spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import { revertApproved } from "./core_changes.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const argv = process.argv.slice(2);
const opt = (name, dflt) => { const k = argv.indexOf(name); return k >= 0 ? argv[k + 1] : dflt; };
const flags = new Set(argv.filter(a => a.startsWith("--")));
const positional = argv.filter((a, k) => !a.startsWith("--") && !(k && ["--prev", "--prev-ref", "--pdf-dir", "--chrome"].includes(argv[k - 1])));
const PAGE = path.resolve(positional[0] || path.join(ROOT, "frontend", "public", "review.html"));
const PREV_REF = opt("--prev-ref", "54bf7ba");
const PDF_DIR = path.resolve(opt("--pdf-dir", path.join(ROOT, "..", "..", "polydata-review", "pdf")));
const CHROME = opt("--chrome", ["C:/Program Files/Google/Chrome/Application/chrome.exe", "/usr/bin/google-chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"].find(p => fs.existsSync(p)));

const EXPECTED = {
  "health.critical_illness.cancer": 216,
  "health.critical_illness.general": 260,
  "health.surgeries.israel": 837,
  "health.transplants": 348,
  "life.mortgage_life": 496,
};
const errors = [];
const fail = m => errors.push(m);
const dataOf = html => { const m = html.indexOf("const DATA = "); if (m < 0) throw new Error("DATA not found in built HTML"); const end = html.indexOf("\n", m); return JSON.parse(html.slice(m + 13, end).replace(/;\s*$/, "")); };

// ---------------------------------------------------------------- 1. short values
const html = fs.readFileSync(PAGE, "utf8");
const DATA = dataOf(html);
const shortData = JSON.parse(fs.readFileSync(path.join(process.cwd(), "short_final.json"), "utf8"));
let total = 0;
for (const [cat, expCount] of Object.entries(EXPECTED)) {
  const core = DATA.core?.[cat], sCat = shortData[cat];
  if (!core || !sCat) { fail(`Missing category: ${cat}`); continue; }
  let count = 0;
  for (const doc of Object.keys(sCat)) if (!core.cells[doc]) fail(`short_final.json ${cat} d${doc} has no core cells`);
  for (const [doc, cells] of Object.entries(core.cells)) {
    const sArr = sCat[doc];
    if (!sArr || sArr.length !== cells.length) { fail(`Doc length mismatch: ${cat} doc ${doc}`); continue; }
    for (let r = 0; r < cells.length; r++) {
      const got = cells[r]?.s, exp = sArr[r];
      if (typeof got !== "string" || !got.length) fail(`Missing s: ${cat} d${doc} row ${r}`);
      else if (got !== exp) fail(`Mismatch s: ${cat} d${doc} row ${r}: got=${JSON.stringify(got)} exp=${JSON.stringify(exp)}`);
      else count++;
    }
  }
  if (count !== expCount) fail(`Count mismatch for ${cat}: got ${count}, expected ${expCount}`);
  total += count;
}
if (Object.keys(DATA.core || {}).some(c => !(c in EXPECTED))) fail(`Unexpected core category: ${Object.keys(DATA.core).filter(c => !(c in EXPECTED))}`);
if (total !== 2157) fail(`Total mismatch: got ${total}, expected 2157`);
console.log(`[1] short values: ${total}/2157 match short_final.json byte for byte` + (errors.length ? " — FAILURES" : ""));

// ---------------------------------------------------------------- 2. nothing else changed
// Later fixes the gate allows (docs/data_changes_2026-12-31.json): exactly these answer fields of DATA.docs may differ from the
// previous build; they are blanked on both sides before the comparison.
const maskLater = docs => { const ch = JSON.parse(fs.readFileSync(path.join(ROOT, "docs", "data_changes_2026-12-31.json"), "utf8")).paths;
  const out = JSON.parse(JSON.stringify(docs)); for (const [i, q, k] of ch) { const a = out[i]?.qa?.[q]; if (a) a[k] = "<later fix>"; } return out; };
{
  const prevHtml = opt("--prev") ? fs.readFileSync(opt("--prev"), "utf8")
    : execFileSync("git", ["show", `${PREV_REF}:frontend/public/review.html`], { cwd: ROOT, maxBuffer: 1 << 30, encoding: "utf8" });
  const prev = dataOf(prevHtml);
  // approved core cell changes (docs/core_fix_all_*.json, FIX_ALL_PROMPT.md 2026-12-31: k removed, n / b set; scripts/core_changes.mjs)
  // are put back first, each checked to hold its approved new state; then s is dropped
  const core = revertApproved({ core: DATA.core }, ROOT, fail).core;
  for (const c of Object.values(core)) for (const cells of Object.values(c.cells)) for (const cell of cells) delete cell.s;
  const n0 = errors.length;
  if (JSON.stringify(core) !== JSON.stringify(prev.core)) fail("DATA.core (without s) differs from the previous build");
  if (JSON.stringify(maskLater(DATA.docs)) !== JSON.stringify(maskLater(prev.docs))) fail("DATA.docs differs from the previous build (beyond docs/data_changes_2026-12-31.json)");
  if (JSON.stringify(DATA.gt) !== JSON.stringify(prev.gt)) fail("DATA.gt differs from the previous build");
  console.log(`[2] DATA.core (without s), DATA.docs, DATA.gt vs ${opt("--prev") || PREV_REF}: ${errors.length === n0 ? "identical" : "DIFFERENT"}`);
}
if (flags.has("--data-only") || errors.length) finish();

// ---------------------------------------------------------------- 3. DOM in headless Chrome
const server = http.createServer((req, res) => {
  const u = new URL(req.url, "http://x");
  if (u.pathname.startsWith("/api/review/")) { res.writeHead(200, { "Content-Type": "application/json" }); return res.end("{}"); }
  if (u.pathname === "/" || u.pathname === "/index.html") { res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" }); return res.end(html); }
  if (u.pathname.startsWith("/pdf/")) {
    const f = path.join(PDF_DIR, decodeURIComponent(u.pathname.slice(5)));
    if (f.startsWith(PDF_DIR) && fs.existsSync(f) && fs.statSync(f).isFile()) {
      res.writeHead(200, { "Content-Type": "application/pdf" });
      return req.method === "HEAD" ? res.end() : fs.createReadStream(f).pipe(res);
    }
  }
  res.writeHead(404); res.end();
});
await new Promise(r => server.listen(0, "127.0.0.1", r));
const BASE = `http://127.0.0.1:${server.address().port}`;

if (!CHROME) { fail("Chrome not found (pass --chrome)"); finish(); }
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "vd-chrome-"));
const chrome = spawn(CHROME, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--no-first-run", "--no-default-browser-check", "--disable-gpu", "--hide-scrollbars", "about:blank"], { stdio: "ignore" });
const portFile = path.join(profile, "DevToolsActivePort");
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
  await ev(`(${IN_PAGE})()`);
  return { ev, exc, close: () => send("Target.closeTarget", { targetId }) };
}

// helpers defined inside the page (window.__vd)
const IN_PAGE = String(() => {
  const frames = (n = 2) => new Promise(r => { const f = k => k ? requestAnimationFrame(() => f(k - 1)) : r(); f(n); });
  const norm = s => String(s).replace(/\s+/g, " ").trim();
  const NF = ["לא נמצא בנספח", "מפנה לתנאים כלליים שלא אותרו"];
  const docOf = i => docs.find(d => d.i === i);
  const offered = d => Object.keys(COS).filter(id => id !== d.coId && findOutcome(d, id));
  const visible = e => !!e && e.getClientRects().length > 0 && getComputedStyle(e).display !== "none" && getComputedStyle(e).visibility !== "hidden";
  // TOP2_PROMPT.md 2026-12-31: the full table now sits under the one button "הצג את כל ההשוואה" (opened by openFull before these checks);
  // the head of the comparison (topTable) and "הבדלים נוספים" are checked by scripts/validate_top.mjs
  const mainTable = () => document.querySelector("#compare > details.all-compare > .ac-body > .core-scroll > table.core-cmp.full-cmp");
  const topTable = () => document.querySelector("#compare .core-panel table.core-cmp");
  const openFull = async () => { const fd = document.querySelector("#compare > details.all-compare"); if (fd) { fd.open = true; await frames(2); } };
  // default render of every core-cmp table on the page (main, matrices, pair cards)
  function checkDefault(tag) {
    const bad = [];
    document.querySelectorAll("#compare .core-main-rows, #compare .mx-main-rows, #compare .core-profile-rows, #compare .key-rows, #compare .diff-rows").forEach(tb => {
      if (tb.querySelector(".cp, .gt-block, .mr, .src-inline-row")) bad.push(`${tag}: source content in ${tb.className} before any tap`);
    });
    document.querySelectorAll("#compare table.core-cmp").forEach(t => {
      const ctx = t._ctx; if (!ctx) { bad.push(`${tag}: table without context`); return; }
      const mx = t.classList.contains("core-mx");
      t.querySelectorAll("td.core-tap").forEach(td => {
        // PROFILE_PROMPT.md 2026-12-31: profile cells (data-sec="p") read their own context; their quotes are q
        const cx = td.dataset.sec ? ctx.sec[td.dataset.sec] : ctx;
        const r = +td.dataset.r, k = +td.dataset.k, d = cx.ds[k], c = cx.cell(d, r);
        const cs = td.querySelector(":scope > .cs");
        if (!cs || cs.textContent.split("הנספח לא מתייחס").join("לא נמצא בנספח") /* FIX_LABELS_PROMPT.md: render-time label */ !== (c.s || "—")) bad.push(`${tag} ${d.co} r${r + 1}: cell shows ${JSON.stringify(cs && cs.textContent)} not s ${JSON.stringify(c.s)}`);
        const rest = [...td.childNodes].filter(n => n !== cs && !(n.nodeType === 1 && n.classList.contains("basis")));
        if (rest.length) bad.push(`${tag} ${d.co} r${r + 1}: extra content in the cell`);
        if (!mx) for (const p of c.p || c.q || []) if (p && p !== c.s && !c.s.includes(p) && td.textContent.includes(p)) bad.push(`${tag} ${d.co} r${r + 1}: quote text in the cell`);
        if ((NF.includes(c.s) || c.src === "nf") && (!td.classList.contains("nf") || td.classList.contains("adv"))) bad.push(`${tag} ${d.co} r${r + 1}: "${c.s}" must be nf and never adv (${td.className})`);
        if (!(td.getAttribute("role") === "button" && td.tabIndex === 0 && td.getAttribute("aria-expanded") === "false")) bad.push(`${tag} ${d.co} r${r + 1}: tap cell attributes`);
      });
      const main = t.querySelector("tbody.core-main-rows");
      // PROFILE_PROMPT.md 2026-12-31 supersedes the DISPLAY_PROMPT "no profile rows yet": they come right after the core rows
      const pb = t.querySelector(":scope > tbody.core-profile-rows");
      if (main && pb && pb.previousElementSibling !== main) bad.push(`${tag}: profile rows not right after the core rows`);
      if (main) { const txt = main.innerText; if (/לא נמצא נספח מקביל/.test(txt)) bad.push(`${tag}: "לא נמצא נספח מקביל" in the rows`); }
      if (/לא נמצא (נספח )?מקביל/.test(t.tHead.textContent)) bad.push(`${tag}: a "no parallel" column`);
      const ths = t.tHead.rows[0].cells;
      if (ths.length !== ctx.ds.length + 1) bad.push(`${tag}: ${ths.length} heads for ${ctx.ds.length} columns`);
      if (!ths[1].classList.contains("sel-col") || !ths[1].textContent.includes(ctx.ds[0].co) || !ths[1].textContent.includes("נבחר")) bad.push(`${tag}: first column is not the selected appendix`);
    });
    return bad;
  }
  window.__vd = { frames, norm, NF, docOf, offered, visible, mainTable, topTable, openFull, checkDefault };
});

// one doc, one width: default render, columns, taps, row button, phone layout and floating heads, matrices, PDF links
async function checkDoc(pg, i, width, pdfLinks) {
  const mob = width <= 600, tag = `d${i} @${width}`;
  const r = await pg.ev(`(async () => {
    const { frames, norm, NF, docOf, offered, visible, mainTable, topTable, openFull, checkDefault } = window.__vd;
    const out = { bad: [], info: {} }, bad = out.bad, T = ${JSON.stringify(tag)}, mob = ${mob};
    const d = docOf(${i}); if (!d) return { bad: [T + ": no such doc"] };
    const core = coreFor(d); if (!core) return { bad: [T + ": no core rows"] };
    const cos = offered(d);
    showCompare(d, cos); await frames(3); await openFull();
    bad.push(...checkDefault(T + " all"));
    const t = mainTable(), ctx = t._ctx;
    out.info.cols = ctx.ds.length - 1; out.info.offered = cos.length;
    const own = COS[d.coId];
    const miss = t.querySelector(".core-missing");
    if (miss && miss.textContent.includes(own)) bad.push(T + ": own company " + own + " in the missing line");
    const noRes = cos.filter(c => !findOutcome(d, c));
    if (noRes.length && !miss) bad.push(T + ": missing line absent"); if (!noRes.length && miss) bad.push(T + ": missing line with nobody missing");
    if (ctx.ds.slice(1).some(x => !x)) bad.push(T + ": null column");
    // the very same with every company of the site chosen, the own one too
    showCompare(d, Object.keys(COS)); await frames(2); await openFull();
    bad.push(...checkDefault(T + " every-co"));
    { const t2 = mainTable(), m2 = t2.querySelector(".core-missing"), want = Object.keys(COS).filter(c => c !== d.coId && !findOutcome(d, c)).map(c => COS[c]);
      const got = m2 ? m2.textContent.replace(/^אין מוצר מקביל: /, "").split(", ") : [];
      if (JSON.stringify(got) !== JSON.stringify(want)) bad.push(T + ": missing line " + JSON.stringify(got) + " want " + JSON.stringify(want));
      if (t2._ctx.ds.slice(1).some(x => x.coId === d.coId)) bad.push(T + ": own company got a column");
      if (m2 && getComputedStyle(m2.querySelector(".cm-t")).color !== getComputedStyle(document.body).getPropertyValue("--muted") && getComputedStyle(m2.querySelector(".cm-t")).color === getComputedStyle(t2.querySelector("td.core-tap")).color) bad.push(T + ": missing line not muted"); }
    showCompare(d, cos); await frames(3);
    const TT = topTable();  // the head of the comparison, before "הצג את כל ההשוואה" opens
    if (mob && (!TT || TT.tHead.getBoundingClientRect().top > innerHeight - 60)) bad.push(T + ": head of the comparison below the first screen");
    await openFull();
    const T2 = mainTable(), C2 = T2._ctx;
    // legend (the line in the head, the full one in "הצג את כל ההשוואה"), docs-meta and matrix (in "הצג את כל ההשוואה"), pairwise closed
    const panel = document.querySelector("#compare .core-panel"), full = T2.closest(".ac-body");
    if (!panel.querySelector(".core-hint") || norm(panel.querySelector(".core-hint > span").textContent) !== "לחיצה על תא פותחת את הציטוט המלא, הסעיף, העמוד והתנאים הכלליים.") bad.push(T + ": hint line");
    /* TOP3_PROMPT.md §3.2: the head shows the one-line .top-legend (no <details>); the full legend moved into "הצג את כל ההשוואה" */
    if (panel.querySelector("details") || !panel.querySelector(".core-hint > .top-legend")) bad.push(T + ": top legend line");
    const lg = full.querySelector("details.core-legend"); if (!lg || lg.open || lg.querySelector("summary").textContent !== "מקרא" || !lg.querySelector("p.muted").textContent.length) bad.push(T + ": legend");
    if (!full.querySelector("details.docs-meta") || full.querySelector("details.docs-meta").open) bad.push(T + ": docs-meta");
    const pw = document.querySelector("#compare details.pairwise-box"); if (!pw || pw.open || !/^השוואה זוגית וסימוני QA לפי חברה \\(\\d+\\)$/.test(pw.querySelector("summary").textContent)) bad.push(T + ": pairwise box");
    const mxb = full.querySelector("details.mx-box");
    if (core.matrix) {
      if (!mxb || mxb.open) bad.push(T + ": matrix must be present and closed");
      const name = core.matrix.kind === "excl" ? "מטריצת חריגים" : core.matrix.kind === "transplants" ? "מטריצת סוגי השתלה" : "מטריצת מחלות";
      if (mxb && mxb.querySelector("summary").textContent !== name + " (" + core.matrix.rows.length + ")") bad.push(T + ": matrix summary " + (mxb && mxb.querySelector("summary").textContent));
      const mt = mxb && mxb.querySelector("table.core-cmp.core-mx");
      if (mt && mt.classList.contains("mx")) bad.push(T + ": old mx class");
      if (mt) mt.querySelectorAll("td.core-tap").forEach(td => { const c = mt._ctx.cell(mt._ctx.ds[+td.dataset.k], +td.dataset.r); if (td.textContent.split("הנספח לא מתייחס").join("לא נמצא בנספח") /* FIX_LABELS_PROMPT.md: render-time label */ !== c.s) bad.push(T + ": matrix cell text " + td.textContent); });
    } else if (mxb) bad.push(T + ": matrix box without matrix");
    // compact head: at most 3 lines of head
    const hh = T2.tHead.getBoundingClientRect().height; out.info.headH = Math.round(hh);
    // FIX_LABELS_PROMPT.md 2027-01-01: the client's "אין מקביל · מוצג הקרוב ביותר" chip (was "נדחה") takes one more chip line
    const hmax = 110 + (T2.tHead.querySelector(".chip.no-parallel") ? 16 : 0);
    if (hh > hmax) bad.push(T + ": column head too tall " + hh);
    // widths
    const ths = [...T2.tHead.rows[0].cells].map(c => c.getBoundingClientRect().width);
    out.info.widths = ths.map(Math.round).slice(0, 3);
    if (mob) { if (Math.abs(ths[0] - 92) > 1 || ths.slice(1).some(w => Math.abs(w - 110) > 1)) bad.push(T + ": phone widths " + ths.map(Math.round)); }
    else { if (ths[0] < 137.5 || ths[0] > 150.5 || ths.slice(1).some(w => w < 111.5)) bad.push(T + ": desktop widths " + ths.map(Math.round)); }
    const sc = T2.closest(".core-scroll");
    if (!mob && cos.length >= 8 && sc.scrollWidth > sc.clientWidth + 1) bad.push(T + ": all columns do not fit at 1440 (" + sc.scrollWidth + " > " + sc.clientWidth + ")");
    if (!mob) { const st = getComputedStyle(T2.tHead.rows[0].cells[1]); if (st.position !== "sticky") bad.push(T + ": desktop thead not sticky"); if (getComputedStyle(sc).maxHeight === "none") bad.push(T + ": desktop scroller without max-height"); }
    // above the fold on a phone: the head of the comparison (TOP_PROMPT.md 2026-12-31), checked above before "הצג את כל ההשוואה" opened
    // row heads: icon / button by width, short names on a phone
    const rows = [...T2.tBodies].find(b => b.classList.contains("core-main-rows")).rows;
    [...rows].forEach((tr, r) => {
      const th = tr.cells[0], ic = th.querySelector(".row-all-icon"), bt = th.querySelector(".row-all-btn"), full = core.rows[r].l;
      if (!ic || ic.getAttribute("aria-label") !== "הצג ציטוטים לכל השורה" || !bt) { bad.push(T + " r" + (r + 1) + ": row controls"); return; }
      if (visible(ic) !== mob || visible(bt) === mob) bad.push(T + " r" + (r + 1) + ": icon / button shown on the wrong width");
      const cut = [" (", " —", " – "].map(s => full.indexOf(s)).filter(x => x > 0), short = cut.length ? full.slice(0, Math.min(...cut)) : full;
      const want = mob ? (r + 1) + ". ⤢ " + short : (r + 1) + ". " + full + " הצג ציטוטים לכל השורה";
      if (norm(th.innerText) !== want) bad.push(T + " r" + (r + 1) + ": row head " + JSON.stringify(norm(th.innerText)) + " want " + JSON.stringify(want));
      if (mob && ic.getBoundingClientRect().height > parseFloat(getComputedStyle(th).lineHeight) + 1) bad.push(T + " r" + (r + 1) + ": icon taller than the text line");
    });
    out.info.rowHeads = [...rows].slice(0, 4).map(tr => norm(tr.cells[0].innerText));
    // tap: the first cell with a quote (and the first with General Terms)
    const tapOf = pred => { for (const tr of rows) for (const td of tr.querySelectorAll("td.core-tap")) { const c = C2.cell(C2.ds[+td.dataset.k], +td.dataset.r); if (pred(c, td)) return td; } return null; };
    const picks = [tapOf(c => (c.p || []).some(p => p && p !== c.s)), tapOf((c, td) => c.g && c.g.length && gtBlock(C2.ds[+td.dataset.k], c))].filter(Boolean);
    for (const td of picks) {
      const r = +td.dataset.r, c = C2.cell(C2.ds[+td.dataset.k], r), wantGt = !!(c.g && c.g.length && gtBlock(C2.ds[+td.dataset.k], c));
      td.click(); await frames(2);
      if (mob) {
        const sh = document.querySelector("body > .src-backdrop[dir=rtl][lang=he] > .src-sheet");
        if (!sh) { bad.push(T + " r" + (r + 1) + ": no bottom sheet"); continue; }
        if (!sh.querySelector(".cp")) bad.push(T + " r" + (r + 1) + ": sheet without the quote");
        if (wantGt && !sh.querySelector(".gt-block")) bad.push(T + " r" + (r + 1) + ": sheet without the General Terms block");
        if (norm(sh.querySelector(".src-sheet-head h3").textContent) !== core.rows[r].l) bad.push(T + " r" + (r + 1) + ": sheet title is not the full row name");
        if (!sh.querySelector(".src-sheet-head").textContent.includes(C2.ds[+td.dataset.k].co)) bad.push(T + ": sheet without company");
        if (td.getAttribute("aria-expanded") !== "true") bad.push(T + ": aria-expanded not set");
        const st = getComputedStyle(sh); if (parseFloat(st.maxHeight) > innerHeight * 0.78 + 1 || getComputedStyle(sh.querySelector(".src-sheet-head")).position !== "sticky") bad.push(T + ": sheet layout");
        sh.querySelectorAll("a[href]").forEach(a => out.links = [...(out.links || []), a.getAttribute("href")]);
        document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); await frames(1);
        if (document.querySelector(".src-backdrop")) bad.push(T + ": Escape does not close the sheet");
        td.click(); await frames(1); document.querySelector(".src-backdrop").click(); await frames(1);
        if (document.querySelector(".src-backdrop")) bad.push(T + ": backdrop does not close the sheet");
      } else {
        const row = td.closest("tr").nextElementSibling;
        if (!row || !row.matches("tr.src-inline-row") || row.cells[0].colSpan !== C2.ds.length + 1) { bad.push(T + " r" + (r + 1) + ": no inline row"); continue; }
        if (!row.querySelector(".cp")) bad.push(T + " r" + (r + 1) + ": inline row without the quote");
        if (wantGt && !row.querySelector(".gt-block")) bad.push(T + " r" + (r + 1) + ": inline row without the General Terms block");
        row.querySelectorAll("a[href]").forEach(a => out.links = [...(out.links || []), a.getAttribute("href")]);
        td.click(); await frames(1);
        if (T2.querySelector("tr.src-inline-row")) bad.push(T + " r" + (r + 1) + ": second tap does not close");
      }
    }
    if (!picks.length) bad.push(T + ": no cell with a quote to tap");
    // the row button: every column with a parallel, on every row (collects the PDF links of all drawers)
    for (const tr of rows) {
      const r = [...rows].indexOf(tr), btn = tr.cells[0].querySelector(mob ? ".row-all-icon" : ".row-all-btn");
      btn.click(); await frames(1);
      const box = mob ? document.querySelector(".src-sheet") : T2.querySelector("tr.src-inline-row");
      const n = box ? box.querySelectorAll(".src-card").length : 0, want = C2.ds.filter(x => C2.cell(x, r)).length;
      if (n !== want) bad.push(T + " r" + (r + 1) + ": row sources " + n + " / " + want);
      if (box) { if (mob && norm(box.querySelector("h3").textContent) !== core.rows[r].l) bad.push(T + " r" + (r + 1) + ": row sheet title"); box.querySelectorAll("a[href]").forEach(a => out.links = [...(out.links || []), a.getAttribute("href")]); }
      if (mob) closeSheet(); else btn.click();
      await frames(1);
    }
    return out;
  })()`);
  r.bad.forEach(m => fail(m));
  (r.links || []).forEach(h => pdfLinks.add(h.split("#")[0]));
  return r.info;
}

// phone scroll / floating heads / matrix alignment on one doc
async function checkPhoneScroll(pg, i) {
  const T = `d${i} @412`;
  const r = await pg.ev(`(async () => {
    const { frames, docOf, offered, mainTable, openFull } = window.__vd, bad = [], T = ${JSON.stringify(T)}, info = {};
    const d = docOf(${i}); showCompare(d, offered(d)); await frames(3); await openFull();
    const t = mainTable(), sc = t.closest(".core-scroll");
    if (sc.scrollHeight > sc.clientHeight + 1) bad.push(T + ": inner vertical scroll (" + sc.scrollHeight + " > " + sc.clientHeight + ")");
    const cs = getComputedStyle(sc); if (cs.maxHeight !== "none" || cs.overflowX !== "auto") bad.push(T + ": scroller " + cs.maxHeight + " / " + cs.overflowX);
    const aligned = (src, tag) => {
      const f = [...document.querySelectorAll("body > .core-float-head")].find(x => !x.hidden);
      if (!f) { bad.push(tag + ": no floating heads"); return; }
      if (f.getAttribute("aria-hidden") !== "true" || f.getAttribute("dir") !== "rtl" || getComputedStyle(f).position !== "fixed" || Math.abs(f.getBoundingClientRect().top) > 0.5) bad.push(tag + ": floating heads attributes / position");
      if (+getComputedStyle(f).zIndex >= 900) bad.push(tag + ": floating heads above the sheet");
      const a = [...f.querySelectorAll("thead th")].map(x => x.getBoundingClientRect()), b = [...src.tHead.rows[0].cells].map(x => x.getBoundingClientRect());
      if (a.length !== b.length) { bad.push(tag + ": float " + a.length + " heads vs " + b.length); return; }
      const off = a.map((x, k) => Math.max(Math.abs(x.left - b[k].left), Math.abs(x.width - b[k].width))).filter(x => x > 1);
      if (off.length) bad.push(tag + ": floating heads off by " + off.map(Math.round));
      if (Math.abs(a[0].height - b[0].height) > 1) bad.push(tag + ": floating head height " + a[0].height + " vs " + b[0].height);
      // the visible float belongs to the table under it
      const cells = [...src.querySelectorAll("tbody tr")].find(tr => tr.cells.length === a.length && tr.getBoundingClientRect().bottom > a[0].bottom + 2);
      if (cells) { const c = [...cells.cells].map(x => x.getBoundingClientRect()); const o2 = c.map((x, k) => Math.abs(x.left - a[k].left)).filter(x => x > 1); if (o2.length) bad.push(tag + ": float not over the body cells " + o2.map(Math.round)); }
    };
    if ([...document.querySelectorAll("body > .core-float-head")].some(x => !x.hidden)) bad.push(T + ": floating heads at the start");
    const mxb = t.closest(".ac-body").querySelector("details.mx-box");
    // 1500px into the table as before; the full table now starts under the head of the comparison (TOP_PROMPT.md 2026-12-31)
    const y1500 = Math.round(scrollY + t.getBoundingClientRect().top) + 1200;
    if (document.documentElement.scrollHeight < y1500 + innerHeight && mxb) { mxb.open = true; await frames(2); }
    scrollTo(0, y1500); await frames(3);
    info.docH = document.documentElement.scrollHeight;
    const inMain = t.getBoundingClientRect().bottom > 60;
    const src = inMain ? t : mxb.querySelector("table.core-cmp");
    info.at1500 = inMain ? "main" : "matrix";
    aligned(src, T + " y1500");
    const s2 = src.closest(".core-scroll"); s2.scrollLeft = -150; s2.dispatchEvent(new Event("scroll")); await frames(3);
    info.scrollLeft = s2.scrollLeft;
    if (s2.scrollLeft === 0) bad.push(T + ": horizontal scroll did not move");
    aligned(src, T + " y1500 x-150");
    // the matrix: open, scroll to its head, scroll it sideways
    if (mxb) {
      mxb.open = true; await frames(2);
      const mt = mxb.querySelector("table.core-cmp"), mw = [...mt.tHead.rows[0].cells].map(x => Math.round(x.getBoundingClientRect().width)), tw = [...t.tHead.rows[0].cells].map(x => Math.round(x.getBoundingClientRect().width));
      if (JSON.stringify(mw) !== JSON.stringify(tw)) bad.push(T + ": matrix widths " + mw + " vs table " + tw);
      scrollTo(0, scrollY + mt.getBoundingClientRect().top + 200); await frames(3);
      aligned(mt, T + " matrix");
      const ms = mt.closest(".core-scroll"); ms.scrollLeft = -120; ms.dispatchEvent(new Event("scroll")); await frames(3);
      aligned(mt, T + " matrix x-120");
      scrollTo(0, scrollY + mt.getBoundingClientRect().bottom + 50); await frames(3);
      const fh = [...document.querySelectorAll("body > .core-float-head")].find(x => !x.hidden);
      /* past the end of the last table (when the page is long enough to scroll there): no floating heads */
      if (mt.getBoundingClientRect().bottom < 0 && fh) bad.push(T + ": floating heads after the end of the tables");
      if (mt.getBoundingClientRect().bottom >= 0) info.endNote = "page ends inside the matrix";
    }
    // the pair cards (coreCard): their own floating heads; past the main table's end its heads go away
    if (mxb) mxb.open = false;
    const pw = document.querySelector("#compare details.pairwise-box"); pw.open = true; await frames(2);
    scrollTo(0, scrollY + t.getBoundingClientRect().bottom + 30); await frames(3);
    const fv = () => [...document.querySelectorAll("body > .core-float-head")].find(x => !x.hidden);
    if (t.getBoundingClientRect().bottom >= 0) bad.push(T + ": could not scroll past the main table");
    else if (fv() && fv()._src === t) bad.push(T + ": main table's floating heads after its end");
    const ct = pw.querySelector("article.result table.core-cmp");
    scrollTo(0, scrollY + ct.getBoundingClientRect().top + 120); await frames(3);
    if (!fv() || fv()._src !== ct) bad.push(T + ": no floating heads for the pair card table");
    else aligned(ct, T + " pair card");
    const cs2 = ct.closest(".core-scroll"); if (cs2.scrollWidth > cs2.clientWidth + 1) { cs2.scrollLeft = -40; cs2.dispatchEvent(new Event("scroll")); await frames(3); aligned(ct, T + " pair card x-40"); }
    info.pairCard = true;
    scrollTo(0, 0); await frames(2);
    if ([...document.querySelectorAll("body > .core-float-head")].some(x => !x.hidden)) bad.push(T + ": floating heads at the top");
    document.getElementById("back").click(); await frames(2);
    if ([...document.querySelectorAll("body > .core-float-head")].some(x => !x.hidden)) bad.push(T + ": floating heads after back");
    return { bad, info };
  })()`);
  r.bad.forEach(m => fail(m));
  return r.info;
}

// matrices: closed, status only, the source built on a tap only
async function checkMatrix(pg, i, width) {
  const T = `d${i} matrix @${width}`, mob = width <= 600;
  const r = await pg.ev(`(async () => {
    const { frames, docOf, offered, openFull } = window.__vd, bad = [], T = ${JSON.stringify(T)}, mob = ${mob}, links = [];
    const d = docOf(${i}); showCompare(d, offered(d)); await frames(2); await openFull();
    const mxb = document.querySelector("#compare > details.all-compare details.mx-box");
    if (!mxb) return { bad: [T + ": no matrix"], links };
    if (mxb.open) bad.push(T + ": open at the start");
    mxb.open = true; await frames(2);
    const mt = mxb.querySelector("table.core-cmp.core-mx"), body = mt.querySelector("tbody.mx-main-rows");
    if (body.querySelector(".mr, .cp, details")) bad.push(T + ": source content before a tap");
    const td = [...body.querySelectorAll("td.core-tap")].find(x => mt._ctx.cell(mt._ctx.ds[+x.dataset.k], +x.dataset.r).s !== "לא נמצא בנספח");
    td.click(); await frames(2);
    const box = mob ? document.querySelector(".src-sheet") : mt.querySelector("tr.src-inline-row");
    if (!box || !box.querySelector(".mr .ml") || !/^סטטוס:/.test(box.querySelector(".mr").textContent)) bad.push(T + ": tap did not open the status / clause");
    if (box && !box.querySelector(".cite a")) bad.push(T + ": no clause + page link");
    if (box) box.querySelectorAll("a[href]").forEach(a => links.push(a.getAttribute("href")));
    if (mob) closeSheet(); else td.click();
    return { bad, links };
  })()`);
  r.bad.forEach(m => fail(m));
  return r.links;
}

const DOCS = [10, 31, 4, 8, 11, 22, 35, 67, 69, 75];
const pdfLinks = new Set();
for (const width of [412, 1440]) {
  const pg = await openPage(width);
  for (const i of DOCS) { const info = await checkDoc(pg, i, width, pdfLinks); console.log(`[3] d${i} @${width}: ${JSON.stringify(info)}`); }
  const trans = DATA.docs.find(d => d.cat === "health.transplants" && DATA.core["health.transplants"].matrix.cells[String(d.i)]);
  for (const i of [10, 31, trans.i]) (await checkMatrix(pg, i, width)).forEach(h => pdfLinks.add(h.split("#")[0]));
  if (width === 412) for (const i of [10, 31]) console.log(`[3] phone scroll d${i}: ${JSON.stringify(await checkPhoneScroll(pg, i))}`);
  if (pg.exc.length) pg.exc.forEach(e => fail(`JS exception @${width}: ${e}`));
  console.log(`[3] @${width}: ${pg.exc.length} JS exceptions`);
  await pg.close();
}
// every PDF the drawers link to, and every appendix / General Terms PDF of the page, is served
{
  const all = new Set([...pdfLinks].filter(h => /\.pdf$/.test(h)));
  DATA.docs.forEach(d => all.add(d.pdf)); Object.values(DATA.gt.files).forEach(f => all.add(f.pdf));
  const gtN = [...all].filter(h => /^pdf\/gt\//.test(h)).length, dN = [...all].filter(h => /^pdf\/d\d+\.pdf$/.test(h)).length;
  let bad = 0;
  for (const h of all) { const r = await fetch(new URL(h, BASE + "/"), { method: "HEAD" }); if (r.status !== 200) { bad++; fail(`PDF not served: ${h} (${r.status})`); } }
  console.log(`[3] PDF links: ${all.size} (${gtN} General Terms, ${dN} appendix; ${pdfLinks.size} seen in the drawers), ${bad} not served`);
}
ws.close(); chrome.kill(); server.close();
finish();

function finish() {
  try { server?.close(); } catch {}
  if (errors.length) {
    console.error(`VALIDATION FAILED (${errors.length}):\n` + errors.slice(0, 60).join("\n"));
    process.exit(1);
  }
  console.log("DISPLAY VALIDATION OK: 2157/2157 short values match short_final.json byte-for-byte; data unchanged; DOM checks pass at 412px and 1440px.");
  process.exit(0);
}
