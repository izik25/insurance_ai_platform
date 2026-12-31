// Profile-section gate (client, PROFILE_PROMPT.md 2026-12-31). Must exit 0 before any deploy.
//
//   node scripts/validate_profile.mjs [built.html] [--prev FILE | --prev-ref REF] [--pdf-dir DIR] [--chrome EXE] [--data-only]
//
// 1. Data: DATA.profile equals ./profile_data.json byte for byte: per category the cell counts (81 / 90 / 96 / 310 / 48 = 625), the
//    rows, and every cell's s, src, ref, gt_id and every q (same count, same order). gt_id exists in DATA.gt.files and only on a
//    src "gt" cell.
// 2. Nothing else changed: DATA without "profile" equals the previous build (default: git REF 3ac17a8, the last build before this
//    change, frontend/public/review.html).
// 3. DOM in headless Chrome (raw DevTools protocol) on d10, d31, d4, d2 at 412px and 1440px: no JS exceptions; tbody.core-profile-rows
//    right after tbody.core-main-rows, first row "תנאי הפוליסה" over every column; as many rows as the category's profile rows, as many
//    cells as the core rows; before a tap every cell shows s only (no .cp / .gt-block / link), never adv, every nf cell nf; a tap on an
//    app, a gt and an nf cell opens the sheet (412) / the inline row (1440) with every quote; gt cells show "מתוך התנאים הכלליים" and
//    link to pdf/gt/<gt_id>.pdf, app / nf cells to the appendix PDF; profile columns aligned to the heads; also in the pair-card
//    tables; "#profile-<i>" still opens showProfile; every PDF linked from the drawers is served.
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { execFileSync, spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const argv = process.argv.slice(2);
const opt = (name, dflt) => { const k = argv.indexOf(name); return k >= 0 ? argv[k + 1] : dflt; };
const flags = new Set(argv.filter(a => a.startsWith("--")));
const positional = argv.filter((a, k) => !a.startsWith("--") && !(k && ["--prev", "--prev-ref", "--pdf-dir", "--chrome"].includes(argv[k - 1])));
const PAGE = path.resolve(positional[0] || path.join(ROOT, "frontend", "public", "review.html"));
const PREV_REF = opt("--prev-ref", "3ac17a8");
const PDF_DIR = path.resolve(opt("--pdf-dir", path.join(ROOT, "..", "..", "polydata-review", "pdf")));
const CHROME = opt("--chrome", ["C:/Program Files/Google/Chrome/Application/chrome.exe", "/usr/bin/google-chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"].find(p => fs.existsSync(p)));

const EXPECTED = {
  "health.critical_illness.cancer": 81,
  "health.critical_illness.general": 90,
  "health.transplants": 96,
  "health.surgeries.israel": 310,
  "life.mortgage_life": 48,
};
const TOTAL = 625;
const errors = [];
const fail = m => errors.push(m);
const dataOf = html => { const m = html.indexOf("const DATA = "); if (m < 0) throw new Error("DATA not found in built HTML"); const end = html.indexOf("\n", m); return JSON.parse(html.slice(m + 13, end).replace(/;\s*$/, "")); };
let server = null;

// ---------------------------------------------------------------- 1. profile data
const html = fs.readFileSync(PAGE, "utf8");
const DATA = dataOf(html);
const SRC = JSON.parse(fs.readFileSync(path.join(process.cwd(), "profile_data.json"), "utf8"));
const P = DATA.profile;
let total = 0;
if (!P) fail("DATA.profile missing");
else {
  for (const c of Object.keys(P)) if (!(c in EXPECTED)) fail(`Unexpected profile category: ${c}`);
  for (const c of Object.keys(SRC)) if (!(c in EXPECTED)) fail(`profile_data.json has an unexpected category: ${c}`);
  for (const [cat, exp] of Object.entries(EXPECTED)) {
    const got = P[cat], src = SRC[cat];
    if (!got || !src) { fail(`Missing category: ${cat}`); continue; }
    if (JSON.stringify(got.rows) !== JSON.stringify(src.rows)) fail(`${cat}: rows differ from profile_data.json`);
    const gd = Object.keys(got.cells), sd = Object.keys(src.cells);
    if (JSON.stringify(gd) !== JSON.stringify(sd)) fail(`${cat}: docs ${gd} vs profile_data.json ${sd}`);
    let n = 0;
    for (const doc of sd) {
      const a = got.cells[doc] || [], b = src.cells[doc];
      if (a.length !== b.length || b.length !== src.rows.length) { fail(`${cat} d${doc}: ${a.length} cells vs ${b.length} (rows ${src.rows.length})`); continue; }
      for (let r = 0; r < b.length; r++) {
        const x = a[r], y = b[r], at = `${cat} d${doc} r${r + 1}`;
        for (const k of ["s", "src", "ref", "gt_id"]) if (x[k] !== y[k]) fail(`${at}: ${k} ${JSON.stringify(x[k])} vs ${JSON.stringify(y[k])}`);
        if (!Array.isArray(x.q) || x.q.length !== y.q.length || x.q.some((q, j) => q !== y.q[j])) fail(`${at}: q differs`);
        if (JSON.stringify(Object.keys(x).sort()) !== JSON.stringify(Object.keys(y).sort())) fail(`${at}: keys ${Object.keys(x)} vs ${Object.keys(y)}`);
        if (JSON.stringify(x) !== JSON.stringify(y)) fail(`${at}: cell differs`);
        if (x.src === "gt") { if (!x.gt_id || !DATA.gt?.files?.[x.gt_id]) fail(`${at}: gt_id ${JSON.stringify(x.gt_id)} not in DATA.gt.files`); }
        else if ("gt_id" in x) fail(`${at}: gt_id on a src "${x.src}" cell`);
        if (!["app", "gt", "nf"].includes(x.src)) fail(`${at}: src ${JSON.stringify(x.src)}`);
        if (typeof x.s !== "string" || !x.s.length) fail(`${at}: no s`);
        n++;
      }
    }
    if (n !== exp) fail(`Count mismatch for ${cat}: got ${n}, expected ${exp}`);
    if (DATA.core?.[cat] && JSON.stringify(Object.keys(DATA.core[cat].cells).sort()) !== JSON.stringify([...sd].sort())) fail(`${cat}: profile docs differ from the core docs`);
    total += n;
  }
  if (JSON.stringify(P) !== JSON.stringify(SRC)) fail("DATA.profile is not profile_data.json as-is");
}
if (total !== TOTAL) fail(`Total mismatch: got ${total}, expected ${TOTAL}`);
console.log(`[1] profile cells: ${total}/${TOTAL} match profile_data.json byte for byte (s, src, ref, gt_id, q, rows)` + (errors.length ? " — FAILURES" : ""));

// ---------------------------------------------------------------- 2. nothing else changed
// Later fixes the gate allows (docs/data_changes_2026-12-31.json): exactly these answer fields of DATA.docs may differ from the
// previous build; they are blanked on both sides before the comparison.
const maskLater = docs => { const ch = JSON.parse(fs.readFileSync(path.join(ROOT, "docs", "data_changes_2026-12-31.json"), "utf8")).paths;
  const out = JSON.parse(JSON.stringify(docs)); for (const [i, q, k] of ch) { const a = out[i]?.qa?.[q]; if (a) a[k] = "<later fix>"; } return out; };
{
  const prevHtml = opt("--prev") ? fs.readFileSync(opt("--prev"), "utf8")
    : execFileSync("git", ["show", `${PREV_REF}:frontend/public/review.html`], { cwd: ROOT, maxBuffer: 1 << 30, encoding: "utf8" });
  const prev = dataOf(prevHtml);
  const now = { ...DATA, docs: maskLater(DATA.docs) }; delete now.profile;
  // approved core short-value changes (docs/core_s_changes_*.json): exactly these cells are put back to their old value, each must hold
  // its new value now
  now.core = JSON.parse(JSON.stringify(DATA.core));
  for (const f of fs.readdirSync(path.join(ROOT, "docs")).filter(f => /^core_s_changes_.*\.json$/.test(f)))
    for (const [cat, doc, row, old, nw] of JSON.parse(fs.readFileSync(path.join(ROOT, "docs", f), "utf8")).changes) {
      const c = now.core[cat].cells[String(doc)][row];
      if (c.s !== nw) fail(`${f}: ${cat} d${doc} c${row} is not the approved new value`);
      c.s = old;
    }
  prev.docs = maskLater(prev.docs);
  const n0 = errors.length;
  if ("profile" in prev) fail("the previous build already has DATA.profile");
  const ka = Object.keys(now), kb = Object.keys(prev);
  if (JSON.stringify(ka) !== JSON.stringify(kb)) fail(`DATA keys ${ka} vs ${kb}`);
  for (const k of new Set([...ka, ...kb])) if (JSON.stringify(now[k]) !== JSON.stringify(prev[k])) fail(`DATA.${k} differs from the previous build`);
  console.log(`[2] DATA without profile vs ${opt("--prev") || PREV_REF}: ${errors.length === n0 ? "identical" : "DIFFERENT"} (${ka.length} keys)`);
}
if (flags.has("--data-only") || errors.length) finish();

// ---------------------------------------------------------------- 3. DOM in headless Chrome
server = http.createServer((req, res) => {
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
const chromeDir = fs.mkdtempSync(path.join(os.tmpdir(), "vp-chrome-"));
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
  await ev(`(${IN_PAGE})()`);
  return { ev, exc, close: () => send("Target.closeTarget", { targetId }) };
}

// helpers defined inside the page (window.__vp)
const IN_PAGE = String(() => {
  const frames = (n = 2) => new Promise(r => { const f = k => k ? requestAnimationFrame(() => f(k - 1)) : r(); f(n); });
  const norm = s => String(s).replace(/\s+/g, " ").trim();
  const NF = ["לא נמצא בנספח", "מפנה לתנאים כלליים שלא אותרו"];
  const docOf = i => docs.find(d => d.i === i);
  const offered = d => Object.keys(COS).filter(id => id !== d.coId && findOutcome(d, id));
  const visible = e => !!e && e.getClientRects().length > 0 && getComputedStyle(e).display !== "none" && getComputedStyle(e).visibility !== "hidden";
  const color = v => { const x = document.createElement("span"); x.style.color = v; document.body.append(x); const c = getComputedStyle(x).color; x.remove(); return c; };
  // one table: structure and the default render of its profile section
  function checkTable(t, tag, mob) {
    const bad = [], ctx = t._ctx, P = DATA.profile[ctx.ds[0].cat], pc = ctx.sec && ctx.sec.p;
    const main = t.querySelector(":scope > tbody.core-main-rows"), pb = t.querySelector(":scope > tbody.core-profile-rows");
    if (!pb) { bad.push(tag + ": no tbody.core-profile-rows"); return bad; }
    if (!main || pb.previousElementSibling !== main) bad.push(tag + ": profile rows are not right after core-main-rows");
    if (!pc || pc.ds !== ctx.ds) bad.push(tag + ": profile tap context");
    const heads = t.tHead.rows[0].cells, nCol = heads.length, mainCols = main.rows[0].cells.length;
    const sec = pb.rows[0];
    if (!sec.matches("tr.profile-sec") || sec.cells.length !== 1 || sec.cells[0].colSpan !== nCol || norm(sec.textContent) !== "תנאי הפוליסה") bad.push(tag + ": first profile row is not \"תנאי הפוליסה\" over every column");
    else {
      const st = getComputedStyle(sec.cells[0]), sp = getComputedStyle(sec.querySelector(".ps-t"));
      if (st.backgroundColor !== color("var(--ink)") || st.color !== color("var(--surface)")) bad.push(tag + ": section row colors " + st.backgroundColor + " / " + st.color);
      if (sp.position !== "sticky") bad.push(tag + ": section title not sticky");
    }
    const rows = [...pb.rows].slice(1);
    if (rows.length !== P.rows.length) bad.push(tag + ": " + rows.length + " profile rows for " + P.rows.length);
    if (mainCols !== nCol) bad.push(tag + ": core rows have " + mainCols + " cells for " + nCol + " heads");
    if (pb.querySelector(".cp, .gt-block, .src-inline-row, a, .adv, .basis")) bad.push(tag + ": source content / link / adv in the profile rows before a tap");
    if (/בסיס שונה/.test(pb.textContent)) bad.push(tag + ": \"בסיס שונה\" in the profile rows");
    rows.forEach((tr, r) => {
      if (tr.cells.length !== nCol) bad.push(tag + " p" + (r + 1) + ": " + tr.cells.length + " cells for " + nCol + " heads");
      const th = tr.cells[0], ic = th.querySelector(".row-all-icon"), bt = th.querySelector(".row-all-btn"), full = P.rows[r].l;
      if (!ic || !bt || ic.dataset.sec !== "p" || bt.dataset.sec !== "p") bad.push(tag + " p" + (r + 1) + ": row controls");
      else if (visible(ic) !== mob || visible(bt) === mob) bad.push(tag + " p" + (r + 1) + ": icon / button shown on the wrong width");
      const cut = [" (", " —", " – "].map(s => full.indexOf(s)).filter(x => x > 0), short = cut.length ? full.slice(0, Math.min(...cut)) : full;
      const want = mob ? (r + 1) + ". ⤢ " + short : (r + 1) + ". " + full + " הצג ציטוטים לכל השורה";
      if (norm(th.innerText) !== want) bad.push(tag + " p" + (r + 1) + ": row head " + JSON.stringify(norm(th.innerText)) + " want " + JSON.stringify(want));
      for (let k = 0; k < ctx.ds.length; k++) {
        const td = tr.cells[k + 1], d = ctx.ds[k], c = (P.cells[String(d.i)] || [])[r];
        if (k === 0 && !td.classList.contains("sel-col")) bad.push(tag + " p" + (r + 1) + ": first column not sel-col");
        if (!c) { if (td.textContent !== "—" || td.classList.contains("core-tap")) bad.push(tag + " p" + (r + 1) + " " + d.co + ": empty cell"); continue; }
        if (!td.matches("td.core-tap") || td.dataset.sec !== "p" || +td.dataset.r !== r || +td.dataset.k !== k) { bad.push(tag + " p" + (r + 1) + " " + d.co + ": not a profile tap cell"); continue; }
        const cs = td.querySelector(":scope > .cs");
        if (!cs || td.childNodes.length !== 1 || cs.textContent !== c.s) bad.push(tag + " p" + (r + 1) + " " + d.co + ": cell shows " + JSON.stringify(td.textContent) + " not s " + JSON.stringify(c.s));
        if (cs && getComputedStyle(cs).webkitLineClamp !== "3") bad.push(tag + " p" + (r + 1) + ": no 3-line clamp");
        const nf = c.src === "nf" || NF.includes(c.s);
        if (nf !== td.classList.contains("nf")) bad.push(tag + " p" + (r + 1) + " " + d.co + ": nf " + nf + " but class " + td.className);
        if (td.classList.contains("adv")) bad.push(tag + " p" + (r + 1) + " " + d.co + ": adv on a profile cell");
        for (const q of c.q) if (q !== c.s && !c.s.includes(q) && td.textContent.includes(q)) bad.push(tag + " p" + (r + 1) + ": quote text in the cell");
        if (!(td.getAttribute("role") === "button" && td.tabIndex === 0 && td.getAttribute("aria-expanded") === "false")) bad.push(tag + " p" + (r + 1) + ": tap cell attributes");
      }
      // aligned to the heads
      const off = [...tr.cells].map((x, k) => heads[k] ? Math.max(Math.abs(x.getBoundingClientRect().left - heads[k].getBoundingClientRect().left), Math.abs(x.getBoundingClientRect().width - heads[k].getBoundingClientRect().width)) : 99).filter(x => x > 1);
      if (off.length) bad.push(tag + " p" + (r + 1) + ": not aligned to the heads " + off.map(Math.round));
    });
    return bad;
  }
  // a drawer's content against the cell (box = the sheet, the inline row or one src-card)
  function checkBox(box, d, c, tag) {
    const bad = [], links = [];
    const sh = box.querySelector(".src-short");
    if (!sh || sh.textContent !== c.s) bad.push(tag + ": drawer short value " + JSON.stringify(sh && sh.textContent));
    const cps = [...box.querySelectorAll(".cp")];
    if (cps.length !== c.q.length || cps.some((x, j) => x.textContent !== c.q[j])) bad.push(tag + ": quotes " + cps.length + "/" + c.q.length + " not in order / not verbatim");
    const ref = box.querySelector(".src-ref"), wantRef = !!c.ref && !c.q.some(q => q.includes(c.ref));
    if (wantRef !== !!ref || (ref && ref.textContent !== "(" + c.ref + ")")) bad.push(tag + ": ref line " + JSON.stringify(ref && ref.textContent) + " want " + (wantRef ? c.ref : "none"));
    const gb = box.querySelector(".gt-block");
    if (c.src === "gt") {
      const f = DATA.gt.files[c.gt_id];
      if (!gb || norm(gb.querySelector(".gt-title")?.textContent) !== "מתוך התנאים הכלליים") bad.push(tag + ": no \"מתוך התנאים הכלליים\" block");
      else {
        if (cps.some(x => !gb.contains(x))) bad.push(tag + ": GT quote outside the block");
        const gl = gb.querySelector("a.gt-link");
        if (!gl || gl.getAttribute("href") !== f.pdf || gl.textContent !== "תנאים כלליים: " + f.title) bad.push(tag + ": GT file link");
        if (f.pdf !== "pdf/gt/" + c.gt_id + ".pdf") bad.push(tag + ": GT pdf path " + f.pdf);
        gb.querySelectorAll("a[href]").forEach(a => { const h = a.getAttribute("href"); if (h.split("#")[0] !== f.pdf) bad.push(tag + ": GT block link to " + h); });
        cps.forEach(x => x.querySelectorAll("a[href]").forEach(a => { if (a.title !== f.title + " – עמוד " + a.getAttribute("href").split("#page=")[1]) bad.push(tag + ": GT page link title " + a.title); }));
      }
    } else {
      if (gb) bad.push(tag + ": GT block on a src " + c.src + " cell");
      cps.forEach(x => x.querySelectorAll("a[href]").forEach(a => { const h = a.getAttribute("href"); if (h.split("#")[0] !== d.pdf) bad.push(tag + ": appendix quote link to " + h + " not " + d.pdf); }));
    }
    const pl = box.querySelector("a.profile-link");
    if (d.replacedPdf ? pl : (!pl || pl.getAttribute("href") !== "#profile-" + d.i)) bad.push(tag + ": profile link");
    if (pl && pl !== [...box.querySelectorAll("a")].pop()) bad.push(tag + ": profile link not at the bottom");
    box.querySelectorAll("a[href]").forEach(a => links.push(a.getAttribute("href")));
    return { bad, links };
  }
  window.__vp = { frames, norm, docOf, offered, visible, checkTable, checkBox };
});

async function checkDoc(pg, i, width) {
  const r = await pg.ev(`(async () => {
    const { frames, norm, docOf, offered, checkTable, checkBox } = window.__vp, mob = ${width} <= 600, bad = [], links = [], info = {};
    const T = "d${i} @${width}";
    const d = docOf(${i}); location.hash = ""; await frames(1); showCompare(d, offered(d)); await frames(3);
    // TOP2_PROMPT.md 2026-12-31: the full table is under the one button "הצג את כל ההשוואה"
    const fd = document.querySelector("#compare > details.all-compare"); if (fd) { fd.open = true; await frames(2); }
    const t = document.querySelector("#compare > details.all-compare > .ac-body > .core-scroll > table.core-cmp.full-cmp");
    if (!t) return { bad: [T + ": no core table"], links, info };
    bad.push(...checkTable(t, T, mob));
    const ctx = t._ctx.sec.p, P = DATA.profile[d.cat], pb = t.querySelector(":scope > tbody.core-profile-rows");
    info.cols = ctx.ds.length; info.rows = P.rows.length;
    const cellOf = td => P.cells[String(ctx.ds[+td.dataset.k].i)][+td.dataset.r];
    const taps = [...pb.querySelectorAll("td.core-tap")];
    const pick = src => taps.find(td => cellOf(td).src === src && cellOf(td).q.length);
    info.src = {}; for (const s of ["app", "gt", "nf"]) info.src[s] = taps.filter(td => cellOf(td).src === s).length;
    for (const s of ["app", "gt", "nf"]) {
      const td = pick(s);
      if (!td) { if (info.src[s]) bad.push(T + ": no " + s + " cell with a quote to tap"); continue; }
      info.tapped = [...(info.tapped || []), s];
      const r = +td.dataset.r, k = +td.dataset.k, dd = ctx.ds[k], c = cellOf(td), tag = T + " tap " + s + " p" + (r + 1) + " " + dd.co;
      td.click(); await frames(2);
      let box;
      if (mob) {
        const sh = document.querySelector("body > .src-backdrop > .src-sheet");
        if (!sh) { bad.push(tag + ": no bottom sheet"); continue; }
        if (norm(sh.querySelector(".src-sheet-head h3").textContent) !== P.rows[r].l) bad.push(tag + ": sheet title is not the full row name");
        if (!sh.querySelector(".src-sheet-head").textContent.includes(dd.co)) bad.push(tag + ": sheet without the company");
        box = sh;
      } else {
        const row = td.closest("tr").nextElementSibling;
        if (!row || !row.matches("tr.src-inline-row") || row.cells[0].colSpan !== ctx.ds.length + 1) { bad.push(tag + ": no inline row"); continue; }
        if (!row.textContent.includes(dd.co) || norm(row.querySelector("h3").textContent) !== P.rows[r].l) bad.push(tag + ": inline row head");
        box = row;
      }
      if (td.getAttribute("aria-expanded") !== "true") bad.push(tag + ": aria-expanded not set");
      const x = checkBox(box, dd, c, tag); bad.push(...x.bad); links.push(...x.links);
      if (mob) { closeSheet(); await frames(1); if (document.querySelector(".src-backdrop")) bad.push(tag + ": sheet does not close"); }
      else { td.click(); await frames(1); if (t.querySelector("tr.src-inline-row")) bad.push(tag + ": second tap does not close"); }
    }
    // the row button of every profile row: one card per column with a cell, each card checked
    const rows = [...pb.rows].slice(1);
    for (const [r, tr] of rows.entries()) {
      const btn = tr.cells[0].querySelector(mob ? ".row-all-icon" : ".row-all-btn");
      btn.click(); await frames(1);
      const box = mob ? document.querySelector(".src-sheet") : t.querySelector("tr.src-inline-row");
      if (!box) { bad.push(T + " p" + (r + 1) + ": row button opened nothing"); continue; }
      if (norm(box.querySelector("h3").textContent) !== P.rows[r].l) bad.push(T + " p" + (r + 1) + ": row drawer title");
      const cards = [...box.querySelectorAll(".src-card")], ds = ctx.ds.filter(x => P.cells[String(x.i)]);
      if (cards.length !== ds.length) bad.push(T + " p" + (r + 1) + ": row sources " + cards.length + " / " + ds.length);
      cards.forEach((cd, k) => { const x = checkBox(cd, ds[k], P.cells[String(ds[k].i)][r], T + " row p" + (r + 1) + " " + ds[k].co); bad.push(...x.bad); links.push(...x.links); });
      if (mob) closeSheet(); else btn.click();
      await frames(1);
    }
    // the core rows still open their own sources (not the profile's)
    const ctd = t.querySelector("tbody.core-main-rows td.core-tap");
    ctd.click(); await frames(2);
    const cbox = mob ? document.querySelector(".src-sheet") : t.querySelector("tr.src-inline-row");
    if (!cbox || norm(cbox.querySelector("h3").textContent) !== DATA.core[d.cat].rows[+ctd.dataset.r].l) bad.push(T + ": core cell tap broken");
    if (mob) closeSheet(); else ctd.click();
    await frames(1);
    // the pair cards (coreCard)
    const pw = document.querySelector("#compare details.pairwise-box"); if (pw) { pw.open = true; await frames(2); }
    const cts = pw ? [...pw.querySelectorAll("article.result table.core-cmp:not(.core-mx)")] : [];
    info.pairCards = cts.length;
    cts.forEach((ct, n) => bad.push(...checkTable(ct, T + " pair card " + (n + 1), mob)));
    if (cts[0]) {
      const td = [...cts[0].querySelectorAll("tbody.core-profile-rows td.core-tap")].find(x => x.dataset.k === "1");
      if (td) {
        td.click(); await frames(2);
        const cx = cts[0]._ctx.sec.p, dd = cx.ds[+td.dataset.k], c = DATA.profile[d.cat].cells[String(dd.i)][+td.dataset.r];
        const box = mob ? document.querySelector(".src-sheet") : td.closest("tr").nextElementSibling;
        if (!box || (!mob && !box.matches("tr.src-inline-row"))) bad.push(T + ": pair card profile tap opened nothing");
        else { const x = checkBox(box, dd, c, T + " pair card tap"); bad.push(...x.bad); links.push(...x.links); }
        if (mob) closeSheet(); else td.click();
        await frames(1);
      }
    }
    if (pw) pw.open = false;
    // #profile-<i> still opens showProfile
    location.hash = "#profile-" + d.i; await frames(3);
    const pv = document.getElementById("view-profile");
    if (pv.hidden || !pv.textContent.includes("פרופיל מלא וסעיפי הנספח") || !document.getElementById("view-compare").hidden) bad.push(T + ": #profile-" + d.i + " does not open showProfile");
    history.replaceState(null, "", location.pathname + location.search); routeProfile(); await frames(1);
    return { bad, links, info };
  })()`);
  r.bad.forEach(m => fail(m));
  return r;
}

const DOCS = process.env.VP_DOCS ? process.env.VP_DOCS.split(",").map(Number) : [10, 31, 4, 2];
const pdfLinks = new Set();
for (const width of [412, 1440]) {
  const pg = await openPage(width);
  const tapped = new Set();
  for (const i of DOCS) { const r = await checkDoc(pg, i, width); r.links.forEach(h => pdfLinks.add(h)); (r.info.tapped || []).forEach(s => tapped.add(s)); console.log(`[3] d${i} @${width}: ${JSON.stringify(r.info)}`); }
  for (const s of ["app", "gt", "nf"]) if (!process.env.VP_DOCS && !tapped.has(s)) fail(`@${width}: no ${s} cell was tapped`);
  if (pg.exc.length) pg.exc.forEach(e => fail(`JS exception @${width}: ${e}`));
  console.log(`[3] @${width}: ${pg.exc.length} JS exceptions`);
  await pg.close();
}
{
  // off vercel.app the page points d.pdf at the local API (review.html: "/api/documents/<id>/file"); the hosted copy serves pdf/dN.pdf
  const api = new Map(DATA.docs.map(d => ["/api/documents/" + encodeURIComponent(d.id) + "/file", d.pdf]));
  const unknown = [...pdfLinks].map(h => h.split("#")[0]).filter(h => h && !/\.pdf$/.test(h) && !api.has(h));
  unknown.forEach(h => fail(`drawer link to neither a PDF nor an appendix: ${h}`));
  const pdfs = new Set([...pdfLinks].map(h => h.split("#")[0]).map(h => api.get(h) || h).filter(h => /\.pdf$/.test(h)));
  let bad = 0;
  for (const h of pdfs) { const r = await fetch(new URL(h, BASE + "/"), { method: "HEAD" }); if (r.status !== 200) { bad++; fail(`PDF not served: ${h} (${r.status})`); } }
  const gtN = [...pdfs].filter(h => h.startsWith("pdf/gt/")).length, dN = [...pdfs].filter(h => /^pdf\/d\d+\.pdf$/.test(h)).length;
  if (!gtN || !dN) fail(`profile drawers link to ${gtN} General Terms and ${dN} appendix PDFs`);
  console.log(`[3] PDF links in the profile drawers: ${pdfs.size} files (${gtN} General Terms, ${dN} appendix), ${bad} not served`);
  if (process.env.VP_LINKS) console.log([...pdfs].join(" "));
}
await new Promise(r => { ws.onclose = r; ws.close(); setTimeout(r, 2000); }); chrome.kill();
finish();

function finish() {
  try { server?.close(); } catch {}
  if (errors.length) {
    console.error(`PROFILE VALIDATION FAILED (${errors.length}):\n` + errors.slice(0, 80).join("\n"));
    process.exit(1);
  }
  console.log(`PROFILE VALIDATION OK: ${TOTAL}/${TOTAL} profile cells match profile_data.json byte-for-byte; the rest of DATA unchanged; DOM checks pass at 412px and 1440px.`);
  process.exit(0);
}
