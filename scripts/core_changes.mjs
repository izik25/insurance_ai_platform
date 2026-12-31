// Approved changes of DATA.core cells (client, FIX_SAMPLE_PROMPT.md / FIX_ALL_PROMPT.md 2026-12-31), shared by the "no other change"
// gates (validate_top.mjs [1], validate_profile.mjs [2], validate_display.mjs [2]).
//
// Two file kinds in docs/, applied in this order (date, then kind):
//   core_s_changes_<date>.json  {changes: [[cat, doc, row, old s, new s, source], ...]}
//   core_fix_all_<date>.json    {patch: [{cat, id, ci, s?, k: null?, n?, b?}], before: [{fields: {s, k?, n?, b?}, keys: [...]}]}
//   core_fix_ref_<date>.json    the same patch format, plus ils (TOP3_PROMPT.md 2026-12-31: 20 reference-appendix cells, d45 / d48–d77)
//   core_fix_mortgage_<date>.json  the same patch format (FIX_MORTGAGE_PROMPT.md 2026-12-31: 11 life.mortgage_life cells, s only)
//   core_fix_cross_<date>.json     the same patch format (FIX_CROSS_PROMPT.md 2026-12-31: 2 life.mortgage_life cells, s only)
// revertApproved(data) puts every approved cell back to its state before the change (newest first, the key order too) after checking
// that it now holds exactly the approved new state; with them put back, DATA must equal the previous build byte for byte.
import fs from "node:fs";
import path from "node:path";

const KIND = f => (f.startsWith("core_s_changes_") ? 0 : f.startsWith("core_fix_all_") ? 1 : f.startsWith("core_fix_ref_") ? 2 : f.startsWith("core_fix_mortgage_") ? 3 : 4);
export function approvedFiles(root) {
  return fs.readdirSync(path.join(root, "docs"))
    .filter(f => /^core_(s_changes|fix_all|fix_ref|fix_mortgage|fix_cross)_\d{4}-\d{2}-\d{2}\.json$/.test(f))
    .sort((a, b) => a.slice(-15).localeCompare(b.slice(-15)) || KIND(a) - KIND(b));
}

export function approvedCount(root) {
  return approvedFiles(root).reduce((n, f) => { const j = JSON.parse(fs.readFileSync(path.join(root, "docs", f), "utf8")); return n + (j.changes || j.patch).length; }, 0);
}

// files: put back only these (default all approved files), newest first
export function revertApproved(data, root, fail, label = "DATA", files = approvedFiles(root)) {
  const out = JSON.parse(JSON.stringify(data));
  for (const f of [...files].reverse()) {
    const j = JSON.parse(fs.readFileSync(path.join(root, "docs", f), "utf8"));
    if (j.changes) {
      for (const [cat, doc, row, old, nw] of j.changes) {
        const c = out.core?.[cat]?.cells?.[String(doc)]?.[row];
        if (!c) { fail(`${f}: ${cat} d${doc} c${row} not in ${label}`); continue; }
        if (c.s !== nw) fail(`${f}: ${cat} d${doc} c${row} in ${label} is ${JSON.stringify(c.s)}, not the approved new value`);
        c.s = old;
      }
      continue;
    }
    if (!j.before || j.before.length !== j.patch.length) { fail(`${f}: no 'before' state for every patch item`); continue; }
    j.patch.forEach((it, k) => {
      const cells = out.core?.[it.cat]?.cells?.[String(it.id)], c = cells && cells[it.ci];
      if (!c) { fail(`${f}: ${it.cat} d${it.id} c${it.ci} not in ${label}`); return; }
      const T = `${f}: ${it.cat} d${it.id} c${it.ci} in ${label}`;
      if ("s" in it && c.s !== it.s) fail(`${T}: s is not the approved new value`);
      if (it.k === null && "k" in c) fail(`${T}: k was to be removed`);
      if ("n" in it && c.n !== it.n) fail(`${T}: n is not the approved new value`);
      if ("b" in it && c.b !== it.b) fail(`${T}: b is not the approved new value`);
      if ("ils" in it && c.ils !== it.ils) fail(`${T}: ils is not the approved new value`);
      const { fields, keys } = j.before[k], back = {};
      for (const key of keys) back[key] = key in fields ? fields[key] : c[key];
      for (const key of Object.keys(c)) if (!(key in back) && !["s", "k", "n", "b", "ils"].includes(key)) fail(`${T}: field ${key} is not in its state before the patch`);
      cells[it.ci] = back;
    });
  }
  return out;
}

// The live build may be an earlier approved state (deployed before the newest approved files): DATA with the newest n files put back,
// n = 0 .. all, compared as JSON.stringify of both (the page text is written by Python). Returns n, or -1 when none equals the live DATA.
export function liveApprovedState(data, liveText, root) {
  const files = approvedFiles(root), want = JSON.stringify(JSON.parse(liveText));
  for (let n = 0; n <= files.length; n++) {
    let bad = false;
    const back = revertApproved(data, root, () => { bad = true; }, "DATA", files.slice(files.length - n));
    if (!bad && JSON.stringify(back) === want) return n;
  }
  return -1;
}
