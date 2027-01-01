// TOP3 gate (client, TOP3_PROMPT.md 2026-12-31 §6), updated by FIX_MORTGAGE_PROMPT.md 2026-12-31 §5 and FIX_CROSS_PROMPT.md 2026-12-31 §5 (state after all three; check [3]). Must exit 0 before the build goes to the client's external review gate; no deploy
// before that gate approves.
//
//   node scripts/validate_top3.mjs [built.html] [--pdf-dir DIR] [--chrome EXE] [--pairs-width W]
//
// 0. Files: data/green_top.json sha256 0d0e090c… (TOP3 ef0d8304… + FIX_MORTGAGE + FIX_CROSS patches), data/data_changes_ref.json sha256
//    c373e8a3…, data/data_changes_mortgage.json sha256 2dc571af… and data/data_changes_x.json sha256 b86025d3… (as extracted from the
//    prompts); DATA sha256(JSON.stringify(DATA)+";") = ff5ab23c…; the 20 + 11 + 2 changes hold their "after" values in DATA;
//    the page's GREEN_TOP = {version, data_sha256, pairs} of green_top.json, apart from DATA.
// 1. Headless Chrome, every doc of DATA.docs (78, d.ref included) at 412px and 1440px, all companies chosen:
//    0 JS errors (exceptions and console.error); the columns = partner_set of green_top.json; the green cells of "פרמטרים מרכזיים"
//    = entries exactly (326: cancer 116, CI 51, surgeries 94, transplants 59, mortgage 6), each with data-why = the entry's reason,
//    no green nf cell; #selected-card: label, title, cat-pill, name and one button "שנה חברות להשוואה" (opens the chooser),
//    0 <a>, 0 <details>; the bar's #change hidden; one .top-legend (12×12 square #e6f6ec / #2f855a, the exact text) outside any
//    <details>; in #compare exactly one <details> outside details.all-compare: itself, closed, summary.all-compare-btn
//    "הצג את כל ההשוואה"; a tap on a green cell shows .src-why "✓ עדיף למבוטח: …" first, then PDF links.
// 3. FIX_MORTGAGE §5 / FIX_CROSS §5: every doc shows its category's head rows (tbody.key-rows: cancer 13, CI 11, surgeries 14,
//    transplants 10, mortgage 11); the SUBTYPES list is read from FIX_CROSS_PROMPT.md §3.1 itself (11 entries): each tagged doc shows its
//    label as .sub-pill in the card and its column heads, .subtype-note only when the entry has a note (15 docs; the 27 plain surgery
//    tiers pill only). Before FIX_CROSS: the 7 sub-route docs (SUBTYPES of the page) show
//    .sub-pill "מוגבלות מקצרת חיים" in #selected-card right after .cat-pill and in every thead th of their columns (head, differences,
//    full table), one .subtype-note under .top-legend outside any <details> with the exact text; no other doc / column has them;
//    a sub-route doc's columns are all of its sub-route and a plain doc's columns none (subtype matching); "תיקון 19" nowhere in the
//    mortgage data or the rendered view.
// 2. Every doc with every single company and with the first two companies (at --pairs-width, default 1440): the head's green =
//    the expectation computed here from GREEN_TOP.pairs and DATA (parallel green on w "b"; selected green when w "a" against every
//    non-nf parallel shown; never nf); the named case surgeries c3 "ללא השתתפות עצמית לעומת 5,000 ₪" shown on a 2-column view.
import fs from "node:fs";
import crypto from "node:crypto";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const argv = process.argv.slice(2);
const opt = (name, dflt) => { const k = argv.indexOf(name); return k >= 0 ? argv[k + 1] : dflt; };
const positional = argv.filter((a, k) => !a.startsWith("--") && !(k && ["--pdf-dir", "--chrome", "--pairs-width", "--docs", "--query"].includes(argv[k - 1])));
const PAGE = path.resolve(positional[0] || path.join(ROOT, "frontend", "public", "review.html"));
const PDF_DIR = path.resolve(opt("--pdf-dir", path.join(ROOT, "..", "..", "polydata-review", "pdf")));
const CHROME = opt("--chrome", ["C:/Program Files/Google/Chrome/Application/chrome.exe", "/usr/bin/google-chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"].find(p => fs.existsSync(p)));
const PAIRS_W = Number(opt("--pairs-width", "1440"));
const QUERY = opt("--query", "k=test&qa=1");  // FIX_CLIENT_VIEW_PROMPT: "k=test" = the client view (default link), "&qa=1" = QA
const SHA_GREEN = "0d0e090c484dace86873de347cdbc106dbf877506560d73fa4ddd790fea38039";
const SHA_X = "b86025d3f8be6affe7aa96925dabfaf9eeeef12906eb0a46860620bf9dbc87f2";
const SHA_MORT = "2dc571af9c1d93db0d2f75cea0e04211a77a2026c668a044d063e39c5726916a";
const SUB_DOCS = [9, 14, 44, 73, 74, 76, 77];  // the mortgage sub-route: the only one that limits the parallels
// FIX_CROSS_PROMPT.md §3.1: the SUBTYPES list as the client wrote it (read from the prompt, not from the page)
const SUBTYPES_WANT = (() => {
  const p = fs.readFileSync(path.join(ROOT, "FIX_CROSS_PROMPT.md"), "utf8").replace(/\r\n/g, "\n");
  const m = p.match(/```js\nconst SUBTYPES = (\[[\s\S]*?\n\]);\n```/);
  return m ? JSON.parse(m[1]) : null;
})();
const subOf = d => (SUBTYPES_WANT || []).find(s => s.cat === d.cat && s.docs.includes(d.i)) || null;
const KEY_ROWS = {  // FIX_MORTGAGE §3.1 + FIX_CROSS §3.2
  "health.critical_illness.cancer": ["p0", "c0", "c4", "c13", "c6", "c10", "c20", "c1", "c3", "c17", "c16", "c9", "c23"],
  "health.critical_illness.general": ["p0", "c0", "c5", "c7", "c12", "c1", "c3", "c15", "c16", "c11", "c21"],
  "health.surgeries.israel": ["c0", "p0", "c5", "c6", "c7", "c9", "c10", "c11", "c12", "c3", "c16", "c19", "c20", "c21"],
  "health.transplants": ["c0", "p0", "c4", "c5", "c8", "c22", "c21", "c12", "c23", "c28"],
  "life.mortgage_life": ["c0", "p0", "c5", "c6", "c7", "c8", "c10", "c4", "c14", "c19", "c20"],
};
const TOTAL_GREEN = 326;
const SHA_CHANGES = "c373e8a361fb8c4577262ae84f653add17677a18cd747da50112ef59e418e2c6";
const SHA_DATA = "ff5ab23cef2d0e8d30a450c575c5c8ffad48f714cb936d6f306e1e76b6d1f934";
const WANT_COUNTS = { "health.critical_illness.cancer": 116, "health.surgeries.israel": 94, "health.transplants": 59, "health.critical_illness.general": 51, "life.mortgage_life": 6 };
const LEGEND = "ירוק = עדיף למבוטח (לחיצה מציגה למה)";

const errors = [];
const fail = m => { errors.push(m); };
const sha = s => crypto.createHash("sha256").update(s).digest("hex");
let server, chrome;
function finish() {
  try { server?.close(); } catch {}
  try { chrome?.kill(); } catch {}
  if (errors.length) { console.log(`\n${errors.length} failure(s):`); errors.slice(0, 200).forEach(e => console.log("  - " + e)); console.log("TOP3 VALIDATION FAILED"); process.exit(1); }
  console.log("TOP3 VALIDATION OK"); process.exit(0);
}

// ---------------------------------------------------------------- 0. files and data
const greenRaw = fs.readFileSync(path.join(ROOT, "data", "green_top.json"), "utf8");
const changesRaw = fs.readFileSync(path.join(ROOT, "data", "data_changes_ref.json"), "utf8");
if (sha(greenRaw) !== SHA_GREEN) fail("data/green_top.json sha256 " + sha(greenRaw));
if (sha(changesRaw) !== SHA_CHANGES) fail("data/data_changes_ref.json sha256 " + sha(changesRaw));
const mortRaw = fs.readFileSync(path.join(ROOT, "data", "data_changes_mortgage.json"), "utf8");
if (sha(mortRaw) !== SHA_MORT) fail("data/data_changes_mortgage.json sha256 " + sha(mortRaw));
const xRaw = fs.readFileSync(path.join(ROOT, "data", "data_changes_x.json"), "utf8");
if (sha(xRaw) !== SHA_X) fail("data/data_changes_x.json sha256 " + sha(xRaw));
const G = JSON.parse(greenRaw), CH = JSON.parse(changesRaw), MCH = JSON.parse(mortRaw), XCH = JSON.parse(xRaw);
if (XCH.changes.length !== 2 || XCH.total_changes !== 2) fail("data_changes_x.json: " + XCH.changes.length + " changes");
if (!SUBTYPES_WANT || SUBTYPES_WANT.length !== 11) fail("FIX_CROSS_PROMPT.md §3.1 SUBTYPES not read");
if (MCH.changes.length !== 11 || MCH.total_changes !== 11) fail("data_changes_mortgage.json: " + MCH.changes.length + " changes");
const html = fs.readFileSync(PAGE, "utf8");
const dm = html.match(/^const DATA = (\{.*\});[ \t]*$/m), gm = html.match(/^const GREEN_TOP = (\{.*\});[ \t]*$/m);
if (!dm) { fail("no DATA line in " + PAGE); finish(); }
const DATA = JSON.parse(dm[1]);
const dSha = sha(JSON.stringify(DATA) + ";");
if (dSha !== SHA_DATA) fail("DATA sha256 " + dSha + " want " + SHA_DATA);
for (const ch of [...CH.changes, ...MCH.changes, ...XCH.changes]) {
  const c = DATA.core[ch.cat].cells[String(ch.docIdx)][ch.rowIdx];
  for (const [f, v] of Object.entries(ch.after)) if (v === null ? f in c : JSON.stringify(c[f]) !== JSON.stringify(v)) fail(`change ${ch.doc} ${ch.row} ${f}: ${JSON.stringify(c[f])}`);
}
if (!gm) fail("no GREEN_TOP line in the page");
else {
  const gt = JSON.parse(gm[1]);
  if (JSON.stringify(Object.keys(gt)) !== JSON.stringify(["version", "data_sha256", "pairs"])) fail("GREEN_TOP keys " + Object.keys(gt));
  if (gt.version !== G.version || gt.data_sha256 !== G.data_sha256 || JSON.stringify(gt.pairs) !== JSON.stringify(G.pairs)) fail("GREEN_TOP differs from data/green_top.json");
}
if (/\bgreen_top\b|GREEN_TOP/.test(dm[1])) fail("GREEN_TOP inside DATA");
if (G.entries.length !== TOTAL_GREEN || G.total_green_cells !== TOTAL_GREEN) fail("green_top.json entries " + G.entries.length + " / total " + G.total_green_cells);
if (JSON.stringify(G.counts_by_cat) !== JSON.stringify(Object.fromEntries(Object.keys(G.counts_by_cat).map(c => [c, WANT_COUNTS[c]])))) fail("green_top.json counts_by_cat " + JSON.stringify(G.counts_by_cat));
const MORT_JSON = JSON.stringify([DATA.core["life.mortgage_life"], DATA.profile && DATA.profile["life.mortgage_life"], DATA.docs.filter(d => d.cat === "life.mortgage_life")]);
if (MORT_JSON.includes("תיקון 19")) fail("'תיקון 19' in the mortgage data");
console.log(`[0] green_top.json ${G.version}: ${G.entries.length} entries, ${Object.keys(G.pairs).length} pairs; DATA sha256 ${dSha.slice(0, 12)}…; ${CH.changes.length} + ${MCH.changes.length} + ${XCH.changes.length} changes present; 'תיקון 19' in mortgage data: ${MORT_JSON.includes("תיקון 19") ? "yes" : "no"}`);
if (errors.length) finish();

// the expectation: nf cells from DATA, the default greens from entries, a subset's greens from pairs
const NF = ["לא נמצא בנספח", "מפנה לתנאים כלליים שלא אותרו"];
const isNf = (cat, i, key) => {
  const r = Number(key.slice(1));
  if (key[0] === "p") { const c = DATA.profile[cat] && DATA.profile[cat].cells[String(i)] && DATA.profile[cat].cells[String(i)][r]; return !c || c.src === "nf" || NF.includes(c.s); }
  const c = DATA.core[cat].cells[String(i)] && DATA.core[cat].cells[String(i)][r];
  return !c || NF.includes(c.s) || ((c.k === "nf" || c.k === "gt") && !(c.g && c.g.length));
};
function expectGreen(cat, ids, keys) {
  const out = new Map();
  for (const key of keys) {
    let cmp = 0, wins = 0, why = null;
    for (const j of ids.slice(1)) {
      const e = G.pairs[`${cat}|${key}|${ids[0]}|${j}`], nf = isNf(cat, j, key);
      if (!nf) cmp++;
      if (!e) continue;
      if (e.w === "b" && !nf) out.set(`${key}|${j}`, e.r);
      if (e.w === "a") { if (why == null) why = e.r; if (!nf) wins++; }
    }
    if (why != null && cmp > 0 && wins === cmp && !isNf(cat, ids[0], key)) out.set(`${key}|${ids[0]}`, why);
  }
  return out;
}
const entryMap = new Map(G.entries.map(e => [`${e.cat}|${e.row}|${e.doc}|${e.col_doc}`, e]));
const setOf = new Map(); G.entries.forEach(e => setOf.set(e.doc, e.partner_set));

// ---------------------------------------------------------------- headless Chrome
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
const chromeDir = fs.mkdtempSync(path.join(os.tmpdir(), "vt3-chrome-"));
chrome = spawn(CHROME, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${chromeDir}`, "--no-first-run", "--no-default-browser-check", "--disable-gpu", "--hide-scrollbars", "about:blank"], { stdio: "ignore" });
const sleep = ms => new Promise(r => setTimeout(r, ms));
const portFile = path.join(chromeDir, "DevToolsActivePort");
for (let k = 0; k < 200 && !fs.existsSync(portFile); k++) await sleep(100);
const [port, wsPath] = fs.readFileSync(portFile, "utf8").trim().split(/\r?\n/);
const ws = new WebSocket(`ws://127.0.0.1:${port}${wsPath}`);
await new Promise((ok, ko) => { ws.onopen = ok; ws.onerror = ko; });
let seq = 0; const pending = new Map(), listeners = [];
ws.onmessage = ev => { const m = JSON.parse(ev.data);
  if (m.id && pending.has(m.id)) { const { ok, ko } = pending.get(m.id); pending.delete(m.id); m.error ? ko(new Error(m.error.message)) : ok(m.result); }
  else if (m.method) listeners.forEach(f => f(m)); };
const send = (method, params = {}, sessionId) => new Promise((ok, ko) => { const id = ++seq; pending.set(id, { ok, ko }); ws.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) })); });

async function openPage(width) {
  const { targetId } = await send("Target.createTarget", { url: "about:blank" });
  const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
  const exc = [];
  listeners.push(m => {
    if (m.sessionId !== sessionId) return;
    if (m.method === "Runtime.exceptionThrown") exc.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text);
    if (m.method === "Runtime.consoleAPICalled" && m.params.type === "error") exc.push("console.error: " + m.params.args.map(a => a.value ?? a.description).join(" "));
  });
  await send("Runtime.enable", {}, sessionId);
  await send("Page.enable", {}, sessionId);
  await send("Emulation.setDeviceMetricsOverride", { width, height: width <= 600 ? 915 : 900, deviceScaleFactor: 1, mobile: width <= 600 }, sessionId);
  await send("Page.navigate", { url: `${BASE}/?${QUERY}` }, sessionId);
  const ev = async expr => { const r = await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true }, sessionId);
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text); return r.result.value; };
  for (let k = 0; k < 300; k++) { if (await ev("typeof DATA !== 'undefined' && typeof showCompare === 'function' && document.readyState === 'complete'").catch(() => false)) break; await sleep(100); }
  await ev(`(${IN_PAGE})()`);
  return { ev, exc, close: () => send("Target.closeTarget", { targetId }) };
}

const IN_PAGE = String(() => {
  const frames = (n = 2) => new Promise(r => { const f = k => k ? requestAnimationFrame(() => f(k - 1)) : r(); f(n); });
  const norm = s => String(s).replace(/\s+/g, " ").trim();
  const docOf = i => docs.find(d => d.i === i);
  const offered = d => Object.keys(COS).filter(id => id !== d.coId && findOutcome(d, id));
  // render one doc with the companies cos (null = all offered) and read the head: columns, green cells, card, legend, details
  async function render(i, cos, full) {
    const d = docOf(i), bad = [], T = `d${i}`;
    if (!d) return { bad: [T + ": no doc"] };
    location.hash = ""; await frames(1);
    const list = cos || offered(d);
    showCompare(d, list); await frames(3);
    const box = document.getElementById("compare"), head = box.querySelector(":scope > article.core-panel");
    const t = head && head.querySelector("table.core-cmp");
    if (!t) return { bad: [T + ": no head table"] };
    const ds = t._ctx.ds.map(x => x.i), green = {}, nfGreen = [];
    t.querySelectorAll("tbody.key-rows tr[data-top]").forEach(tr => {
      [...tr.querySelectorAll(":scope > td")].forEach((td, k) => {
        if (!td.classList.contains("adv")) return;
        if (td.classList.contains("nf")) nfGreen.push(tr.dataset.top + "|" + ds[k]);
        green[tr.dataset.top + "|" + ds[k]] = td.dataset.why || null;
      });
    });
    const keys = [...t.querySelectorAll("tbody.key-rows tr[data-top]")].map(tr => tr.dataset.top);
    const out = { bad, ds, green, nfGreen, keys, cat: d.cat };
    if (!full) return out;
    // the selected card
    const card = document.getElementById("selected-card");
    if (!card || card !== box.firstElementChild) bad.push(T + ": #selected-card is not the first element of the compare view");
    else {
      const btns = [...card.querySelectorAll("button")], a = card.querySelectorAll("a").length, det = card.querySelectorAll("details").length;
      if (btns.length !== 1 || norm(btns[0].textContent) !== "שנה חברות להשוואה") bad.push(T + ": card buttons " + JSON.stringify(btns.map(b => norm(b.textContent))));
      if (a || det) bad.push(T + `: card has ${a} <a> / ${det} <details>`);
      const lab = card.querySelector(".label"), h2 = card.querySelector("h2"), pill = card.querySelector(".cat-pill"), nm = card.querySelector(".sel-name"), sub = card.querySelector(".sub-pill");
      if (!lab || norm(lab.textContent) !== "הנספח שבחרת") bad.push(T + ": card label");
      const wantTitle = (d.no ? `#${d.no} • ` : "") + d.co + " • " + (d.num ? "נספח " + d.num : d.name);
      if (!h2 || norm(h2.textContent) !== norm(wantTitle)) bad.push(T + ": card title " + JSON.stringify(h2 && h2.textContent) + " want " + JSON.stringify(wantTitle));
      if (!pill || norm(pill.textContent) !== norm(d.catHe)) bad.push(T + ": card category pill");
      if (!nm || norm(nm.textContent) !== norm(d.name)) bad.push(T + ": card name");
      const rest = norm(card.textContent).replace(norm(lab ? lab.textContent : ""), "").replace(norm(h2 ? h2.textContent : ""), "").replace(norm(pill ? pill.textContent : ""), "")
        .replace(norm(nm ? nm.textContent : ""), "").replace(norm(sub ? sub.textContent : ""), "").replace("שנה חברות להשוואה", "").trim();
      if (rest) bad.push(T + ": card has more text: " + JSON.stringify(rest.slice(0, 80)));
      if (btns.length === 1) {
        btns[0].click(); await frames(1);
        const dlg = document.getElementById("dlg");
        if (!dlg || !dlg.open) bad.push(T + ": 'שנה חברות להשוואה' does not open the company chooser");
        else dlg.close();
        await frames(1);
      }
    }
    const bar = document.getElementById("change");
    if (bar && bar.offsetParent !== null) bad.push(T + ": the bar's #change is still shown");
    // the legend line
    const lg = [...box.querySelectorAll(".top-legend")];
    if (lg.length !== 1 || !head.contains(lg[0])) bad.push(T + ": " + lg.length + " .top-legend in the head");
    else {
      if (norm(lg[0].textContent) !== "ירוק = עדיף למבוטח (לחיצה מציגה למה)") bad.push(T + ": legend text " + JSON.stringify(norm(lg[0].textContent)));
      if (lg[0].closest("details")) bad.push(T + ": legend inside <details>");
      const sq = lg[0].querySelector(".tl-sq"), cs = sq && getComputedStyle(sq);
      if (!cs || cs.width !== "12px" || cs.height !== "12px" || cs.backgroundColor !== "rgb(230, 246, 236)" || cs.borderTopColor !== "rgb(47, 133, 90)") bad.push(T + ": legend square " + (cs ? [cs.width, cs.height, cs.backgroundColor, cs.borderTopColor].join(" ") : "missing"));
    }
    if (head.querySelector("details")) bad.push(T + ": <details> in the head panel");
    // exactly one <details> outside details.all-compare: itself, closed, its summary the button
    const outside = [...box.querySelectorAll("details")].filter(x => !x.parentElement.closest("details.all-compare"));
    const ac = box.querySelector(":scope > details.all-compare");
    if (outside.length !== 1 || outside[0] !== ac) bad.push(T + ": " + outside.length + " <details> outside details.all-compare");
    if (ac) {
      const s = ac.querySelector(":scope > summary");
      if (ac.open) bad.push(T + ": details.all-compare open by default");
      if (!s || !s.matches(".all-compare-btn") || norm(s.textContent) !== "הצג את כל ההשוואה") bad.push(T + ": summary " + (s ? s.className + " " + JSON.stringify(norm(s.textContent)) : "missing"));
      const body = ac.querySelector(":scope > .ac-body");
      if (!body || !body.querySelector("tbody.diff-rows") || !body.querySelector("table.full-cmp") || !body.querySelector(".docs-meta") || !body.querySelector("details.pairwise-box")) bad.push(T + ": all-compare lacks differences / full table / docs-meta / pair cards");
      if (!body || !body.querySelector("details.core-legend")) bad.push(T + ": the full legend is not inside all-compare");
    }
    // a tap on every green cell: .src-why first, then the value and PDF links; a non-green cell: no .src-why
    const mob = matchMedia("(max-width: 600px)").matches || innerWidth <= 600;
    const taps = [...t.querySelectorAll("tbody.key-rows tr[data-top] td.adv")];
    const plain = t.querySelector("tbody.key-rows tr[data-top] td:not(.adv)");
    for (const td of [...taps, ...(plain ? [plain] : [])]) {
      td.click(); await frames(2);
      const sheet = mob ? document.querySelector("body > .src-backdrop .src-sheet") : td.closest("tr").nextElementSibling;
      const where = `${T} ${td.closest("tr").dataset.top}:${td.dataset.k}`;
      if (!sheet || (!mob && !sheet.matches("tr.src-inline-row"))) { bad.push(where + ": a tap opens no source"); continue; }
      const why = sheet.querySelector(".src-why"), green = td.classList.contains("adv");
      if (green) {
        /* at the top of the source: after its head (row name, company), before the value, the quotes and every link */
        const before = x => !!(why && x && (why.compareDocumentPosition(x) & Node.DOCUMENT_POSITION_FOLLOWING));
        const first = why && [...sheet.querySelectorAll(".src-short, a[href], blockquote, .cp, .src-q")].every(before);
        if (!why || norm(why.textContent) !== norm("✓ עדיף למבוטח: " + td.dataset.why) || !first) bad.push(where + ": .src-why " + JSON.stringify(why && norm(why.textContent)) + (first ? "" : " (not first)"));
        if (!why || !why.nextElementSibling || !why.nextElementSibling.matches(".src-short")) bad.push(where + ": the value does not follow .src-why");
        if (![...sheet.querySelectorAll("a[href]")].some(a => /\.pdf(\/file)?#page=\d+$/.test(a.getAttribute("href")) && before(a))) bad.push(where + ": no PDF link under .src-why " + JSON.stringify([...sheet.querySelectorAll("a[href]")].map(a => a.getAttribute("href"))) + " " + JSON.stringify(norm(sheet.textContent).slice(0, 160)));
      } else if (why) bad.push(where + ": .src-why on a cell that is not green");
      if (mob) closeSheet(); else td.click();
      await frames(1);
    }
    out.taps = taps.length;
    // FIX_MORTGAGE §3.2: the sub-route tags
    const subs = [...card.querySelectorAll(".sub-pill")];
    out.sub = { card: subs.map(x => norm(x.textContent)), afterCat: subs.length === 1 && subs[0].previousElementSibling === card.querySelector(".cat-pill"),
      notes: [...box.querySelectorAll(".subtype-note")].map(x => ({ t: norm(x.textContent), inDet: !!x.closest("details"), afterLegend: !!(x.previousElementSibling && x.previousElementSibling.matches(".core-hint") && x.previousElementSibling.querySelector(".top-legend")), shown: x.offsetParent !== null })),
      heads: [...box.querySelectorAll("table")].filter(tb => tb._ctx && tb.querySelector("thead")).map(tb => { const cols = tb._ctx.ds.map(x => x.i), ths = [...tb.querySelector("thead tr").children].slice(1);
        return cols.map((c, k) => [c, ths[k] ? [...ths[k].querySelectorAll(".sub-pill")].map(x => norm(x.textContent)) : null]); }),
      tiqun: norm(box.textContent).includes("תיקון 19") || norm(card.textContent).includes("תיקון 19") };
    return out;
  }
  // the head table of two given appendices, built by the page's own topTable (the pair the chooser may not offer)
  function direct(a, b) {
    const da = docOf(a), db = docOf(b), t = topTable(DATA.core[da.cat], [da, db], [coreHeadCompact(da, true), coreHeadCompact(db, false)], []), green = {};
    t.querySelectorAll("tbody.key-rows tr[data-top]").forEach(tr => [...tr.querySelectorAll(":scope > td")].forEach((td, k) => { if (td.classList.contains("adv")) green[tr.dataset.top + "|" + [a, b][k]] = td.dataset.why || null; }));
    return { green, keys: [...t.querySelectorAll("tbody.key-rows tr[data-top]")].map(tr => tr.dataset.top), cat: da.cat };
  }
  window.__v3 = { render, direct, offered: i => offered(docOf(i)) };
});

/* one tab at a time: requestAnimationFrame does not run in a background tab */
const excAll = {};
const ONLY = opt("--docs", null), ids = DATA.docs.map(d => d.i).filter(i => !ONLY || ONLY.split(",").map(Number).includes(i));
const t0 = Date.now(), progress = m => { if (argv.includes("--progress")) console.log(`  … ${m} (${Math.round((Date.now() - t0) / 1000)}s)`); };
const counts = {}, mortDocs = {}, subDocs = {}, subCols = {}, keyDocs = {}, noteDocs = {}, pillOnly = {};
let refDocs = 0, tapsN = 0;
// ---------------------------------------------------------------- 1. every doc, default sets, both widths
for (const w of [412, 1440]) {
  const pg = await openPage(w), seen = new Set(); counts[w] = {};
  for (const i of ids) {
    const d = DATA.docs.find(x => x.i === i);
    if (w === 412 && d.ref) refDocs++;
    progress(`d${i} @${w}`);
    const r = await pg.ev(`window.__v3.render(${i}, null, true)`);
    r.bad.forEach(fail);
    if (!r.ds) continue;
    tapsN += r.taps || 0;
    const want = setOf.get(i);
    if (want && JSON.stringify(r.ds) !== JSON.stringify(want)) fail(`d${i} @${w}: columns ${r.ds} want partner_set ${want}`);
    r.nfGreen.forEach(x => fail(`d${i} @${w}: green nf cell ${x}`));
    if (r.cat === "life.mortgage_life") mortDocs[w] = (mortDocs[w] || 0) + 1;
    if (JSON.stringify(r.keys) !== JSON.stringify(KEY_ROWS[r.cat])) fail(`d${i} @${w}: key rows ${r.keys} want ${KEY_ROWS[r.cat]}`);
    else { keyDocs[w] = keyDocs[w] || {}; keyDocs[w][r.cat] = (keyDocs[w][r.cat] || 0) + 1; }
    if (r.sub) {
      const isSub = SUB_DOCS.includes(i), st = subOf(DATA.docs.find(x => x.i === i));
      if (isSub) subDocs[w] = (subDocs[w] || 0) + 1;
      if (st && st.note) noteDocs[w] = (noteDocs[w] || 0) + 1; else if (st) pillOnly[w] = (pillOnly[w] || 0) + 1;
      if (JSON.stringify(r.sub.card) !== JSON.stringify(st ? [st.label] : []) || (st && !r.sub.afterCat)) fail(`d${i} @${w}: card .sub-pill ${JSON.stringify(r.sub.card)} after .cat-pill ${r.sub.afterCat}`);
      const nt = r.sub.notes;
      if (st && st.note ? !(nt.length === 1 && nt[0].t === st.note && !nt[0].inDet && nt[0].afterLegend && nt[0].shown) : nt.length) fail(`d${i} @${w}: .subtype-note ${JSON.stringify(nt)}`);
      for (const cols of r.sub.heads) for (const [c, pills] of cols) {
        const sc = subOf(DATA.docs.find(x => x.i === c)), want = sc ? [sc.label] : [];
        if (JSON.stringify(pills) !== JSON.stringify(want)) fail(`d${i} @${w}: column d${c} head .sub-pill ${JSON.stringify(pills)}`);
        if (r.cat === "life.mortgage_life" && SUB_DOCS.includes(c) !== isSub) fail(`d${i} @${w}: column d${c} is of another sub-route (subtype matching)`);
      }
      subCols[w] = (subCols[w] || 0) + r.sub.heads.reduce((n, cols) => n + cols.filter(([, pills]) => pills && pills.length).length, 0);
      if (r.sub.tiqun && r.cat === "life.mortgage_life") fail(`d${i} @${w}: 'תיקון 19' in the view`);
    }
    for (const [k, why] of Object.entries(r.green)) {
      const [row, col] = k.split("|"), key = `${r.cat}|${row}|${i}|${col}`, e = entryMap.get(key);
      seen.add(key); counts[w][r.cat] = (counts[w][r.cat] || 0) + 1;
      if (!e) fail(`d${i} @${w}: green ${row} col d${col} not in entries`);
      else if (why !== e.reason) fail(`d${i} @${w}: ${row} col d${col} data-why ${JSON.stringify(why)} want ${JSON.stringify(e.reason)}`);
    }
  }
  for (const [k, e] of entryMap) if (ids.includes(e.doc) && !seen.has(k)) fail(`@${w}: entry ${k} not green on the page`);
  const total = Object.values(counts[w]).reduce((a, b) => a + b, 0);
  if (!ONLY) for (const [c, n] of Object.entries(WANT_COUNTS)) if ((counts[w][c] || 0) !== n) fail(`@${w}: ${c} ${counts[w][c] || 0} green, want ${n}`);
  if (!ONLY && total !== TOTAL_GREEN) fail(`@${w}: ${total} green cells, want ${TOTAL_GREEN}`);
  if (!ONLY && (mortDocs[w] !== 16 || subDocs[w] !== 7)) fail(`@${w}: ${mortDocs[w]} mortgage docs / ${subDocs[w]} sub-route docs rendered, want 16 / 7`);
  if (!ONLY && (noteDocs[w] !== 15 || pillOnly[w] !== 27)) fail(`@${w}: ${noteDocs[w]} docs with .subtype-note / ${pillOnly[w]} pill only, want 15 / 27`);
  if (!ONLY) for (const c of Object.keys(KEY_ROWS)) if ((keyDocs[w] && keyDocs[w][c] || 0) !== DATA.docs.filter(d => d.cat === c).length) fail(`@${w}: ${c} key rows right on ${keyDocs[w] && keyDocs[w][c] || 0} docs`);
  console.log(`[3] @${w}: key rows right on ${Object.entries(keyDocs[w] || {}).map(([c, n]) => c.split(".").pop() + " " + n + "×" + KEY_ROWS[c].length).join(", ")}; ${mortDocs[w] || 0} mortgage docs, ${subDocs[w] || 0} of its sub-route; tagged docs: ${noteDocs[w] || 0} pill + note, ${pillOnly[w] || 0} pill only; .sub-pill on ${subCols[w] || 0} column heads`);
  console.log(`[1] @${w}: ${ids.length} docs (${refDocs} d.ref), ${total} green (${Object.entries(counts[w]).map(([c, n]) => c.split(".").pop() + " " + n).join(", ")}), JS errors ${pg.exc.length}`);
  excAll[w] = pg.exc; await pg.close();
}
console.log(`[1] taps on green cells checked: ${tapsN}`);

// ---------------------------------------------------------------- 2. company subsets: one and two companies, every doc
let views = 0, subGreen = 0, named = 0; const c3views = [];
{
  const pg = await openPage(PAIRS_W);
  for (const i of ids) {
    const all = await pg.ev(`window.__v3.offered(${i})`);
    const subsets = [...all.map(c => [c]), ...(all.length > 2 ? [all.slice(0, 2)] : [])];
    for (const cos of subsets) {
      const r = await pg.ev(`window.__v3.render(${i}, ${JSON.stringify(cos)}, false)`);
      r.bad.forEach(fail);
      if (!r.ds) continue;
      views++;
      const want = expectGreen(r.cat, r.ds, r.keys), got = new Map(Object.entries(r.green));
      r.nfGreen.forEach(x => fail(`d${i} [${cos}]: green nf cell ${x}`));
      for (const [k, why] of want) if (got.get(k) !== why) fail(`d${i} [${cos}]: ${k} want green ${JSON.stringify(why)} got ${JSON.stringify(got.get(k))}`);
      for (const k of got.keys()) if (!want.has(k)) fail(`d${i} [${cos}]: ${k} green, not per GREEN_TOP.pairs`);
      subGreen += got.size;
      if ([1, 13, 20, 31, 35].includes(i) && r.ds.length === 2) c3views.push(`d${i}+d${r.ds[1]}`);
      if (r.cat === "health.surgeries.israel" && r.ds.length === 2 && [...got].some(([k, why]) => k.startsWith("c3|") && why === "ללא השתתפות עצמית לעומת 5,000 ₪")) named++;
    }
  }
  /* the named case: every pair of green_top.json with this reason, as a 2-column head table; the company chooser offers none of them
     (findOutcome pairs the 5,000 ₪ deductible appendices d1 / d13 with same-tier parallels only), so it is reported, not failed */
  const C3 = "ללא השתתפות עצמית לעומת 5,000 ₪", c3pairs = Object.keys(G.pairs).filter(k => k.startsWith("health.surgeries.israel|c3|") && G.pairs[k].r === C3);
  // every directed pair of green_top.json as a 2-column head table [a, b]: its green = the expectation (the c3 case among them)
  let c3ok = 0; const direct = {};
  const two = [...new Set(Object.keys(G.pairs).map(k => { const [, , a, b] = k.split("|"); return a + "|" + b; }))];
  for (const ab of two) {
    const [a, b] = ab.split("|"), r = await pg.ev(`window.__v3.direct(${a}, ${b})`), want = expectGreen(r.cat, [+a, +b], r.keys), got = new Map(Object.entries(r.green));
    if (!(want.size === got.size && [...want].every(([x, y]) => got.get(x) === y))) fail(`direct d${a}+d${b}: green ${JSON.stringify([...got])} want ${JSON.stringify([...want])}`);
    direct[ab] = got;
  }
  for (const k of c3pairs) { const [, , a, b] = k.split("|"); if (direct[a + "|" + b] && direct[a + "|" + b].get(`c3|${G.pairs[k].w === "a" ? a : b}`) === C3) c3ok++; }
  console.log(`[2] ${two.length} two-column head tables of the pairs in green_top.json: green per GREEN_TOP.pairs`);
  if (c3ok !== c3pairs.length) fail(`c3 "${C3}": ${c3ok} / ${c3pairs.length} two-column head tables show it`);
  console.log(`[2] c3 "${C3}": ${c3ok} / ${c3pairs.length} pairs green on a 2-column head table (topTable); on a chooser view: ${named ? named + " views" : "none offered (2-column views of d1/d13/d20/d31/d35: " + c3views.join(" ") + ")"}`);
  excAll["subsets"] = pg.exc; await pg.close();
  console.log(`[2] @${PAIRS_W}: ${views} subset views (1 and 2 companies), ${subGreen} green cells, all per GREEN_TOP.pairs; c3 "ללא השתתפות עצמית לעומת 5,000 ₪" on ${named} two-column views`);
}
for (const [w, exc] of Object.entries(excAll)) exc.forEach(e => fail(`JS error @${w}: ${String(e).split("\n")[0]}`));
await new Promise(r => { ws.onclose = r; ws.close(); setTimeout(r, 2000); });
finish();
