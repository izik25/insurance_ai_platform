"""Regression checks of the client review page (review.html) - client QA round 14, 2026-12-23.

Loads the page in Chromium (the review API stubbed), renders every listed appendix against every company, and checks:

  1. PDFs: every DATA.docs[].pdf answers 200 application/pdf (--site: the hosted page; else the files in --pdf-dir),
     and every cited page is inside its PDF (page count from the PDF itself, and the page's own d.pg).
  2. No green on an equal waiting / qualifying / survival period (the numbers on screen decide, not a hidden value).
  3. Menorah 708 has no deductible; Clal 4253's refund of the HMO-plan deductible is its own row, not a deductible.
  4. Surgeries / transplants: the parallel picked has the same coverage tier whenever the company has one.
  5. Both directions of every pair give each row the same result (same / different), and the same wording per side.
  6. Topic -> row: "הגדרת ניתוח" never under "הגדרת המחלה", the HMO-plan deductible refund never under "השתתפות עצמית",
     a second opinion never under "מקרה ביטוח נוסף", consultation caps never under "תקרות".
  7. A rejected candidate is marked "אין מקביל · מוצג הקרוב ביותר" in its column header (was "נדחה" before FIX_LABELS_PROMPT.md 2027-01-01).
  8. A disclosure / summary that lacks the cap or exclusions answers - or whose answer says the document does not hold them
     (client QA round 2) - never shows "לא נמצאו הבדלים מהותיים"; "לא נבדק מול חברה זו" is shown nowhere.
 10. Client QA round 2 (2026-12-23): no blank cell under a mark in the summary table; no green on a row whose selected
     appendix shows "? לא ידוע"; a pair's payment row never "זהה" when the two appendices' own benefit types are
     monthly vs lump sum; "זהה" under the material differences only where the pair's own points say the same.
 11. Final QA (2026-12-23): a disclosure / summary column never shows "✓ אין ..." / "✗ אין" in a list row; the client's own
     items stay fixed (Ayalon מימונית tier label, #1 / #11 split rows, #44 "לא הושווה", Ayalon 1346 vs Menorah 903 payment);
     final fixes 2026-12-24: #11 has no "פיצויים חד-פעמיים" row and no death payment in its hospitalization row, and no
     uniform transplant policy shows "✗ אין" in "מה מכוסה" against AIG's transplant disclosure; Menorah 128's cover items
     never sit opposite an unrelated Migdal / Phoenix item.
 13. Global guardrails (2026-12-24): a list point a column's own PDF holds is never "✓ אין חריג כזה" / "✗ אין" there (#23 Harel
     541 riots / pre-existing, Ayalon 529 and Direct 220/01 drugs / suicide / nuclear, Clal 2670 breast CIS); Direct 220/01's
     "חומר גרעיני מלחמתי" is never a war exclusion; no green / red on a line all columns share (#32 Migdal); Harel 541's 15%
     early cancer is never green against 20%; Migdal 2350's qualifying period cites page 4.
 12. Clause-by-clause PDF audit (2026-12-24): a "מה מכוסה" item a parallel's PDF lists word for word is never "✗ אין" / green
     (#27 Menorah 709: surgeon fee, consumables, implants, tests in Ayalon 1329 / Clal 4055 / Direct 202/01 / Migdal / Phoenix 6784);
     the top "חריגים" row of #27 shows all its exclusions; Direct 62/03's loan-balance limit is the lender's share only, not a cap;
     no surgery appendix calls a consultation "פיצוי" (every PDF reimburses it up to a cap); Direct 216/02's diabetes cap cites page 3.
 18. Global guardrails (2026-12-27, client #47 AIG Extra Care): no citation on a Table of Contents page; a restriction line ("רק
     אחרי ...") is never green; an "אין" a compared parallel shares (no age reduction) is never green; the cancellation option is never
     green; synonyms (איבוד לדעת = התאבדות, סרטן חוזר = סרטן שני, לאחר תום תקופת הביטוח, lupus) are check 14 subjects; and every #47 item
     (48 diseases, citations p.10 / p.18, 180-day spacing, lupus / suicide / after-end / recurrent cancer / catheterization lines).
 14. Normalized full-text matching (2026-12-25), every appendix against all companies and against each one alone: no list line
     shows "✓ אין ..." / "✗ אין" in a column whose own PDF names the line's subject (independent patterns over the PDF text -
     breast CIS, Gleason, angiography, suicide / self-harm, terror, riots, nuclear fission / fusion, radiation ...; #23 Harel 541 vs
     Direct 220/01 / Menorah 762, Migdal 2150, Phoenix 5630, Harel 466, Hachshara 178, Direct 92/01, surgery angiography); the
     selected appendix is never green / "+" on a cover line a column names in its wording, nor its whole list cell green while a
     parallel shown has the same cover (#23 Harel 541 15% beside Direct 220/01 15%); "כלול" never on a mention-only match (d.fm);
     the "חריגים" row of "נקודה מול נקודה" shows the whole exclusions list (#27 Menorah 709: 11); no empty cell.
  9. Every cited page holds its quote: no citation that core.questions.evidence_page.moved_page would move to
     another page (text layer of the PDFs in --pdf-dir; a scanned page never counts against a citation).

Usage: python scripts/check_review_regressions.py [page.html] [--pdf-dir DIR | --site URL]
Exit 1 on any failure.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

import fitz
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core.questions.evidence_page import fact_page, moved_page, toc_pages  # noqa: E402
DEFAULT_PAGE = ROOT / "frontend" / "public" / "review.html"
DEFAULT_PDFS = ROOT.parent.parent / "polydata-review" / "pdf"

JS_ROWS = r"""
() => {
  const bad = [];
  const must = [
    ["הגדרת ניתוח", "הגדרת ניתוח"], ['הגדרת "ניתוח"', "הגדרת ניתוח"],
    ['החזר השתתפות עצמית ששולמה בשב"ן', 'החזר השתתפות עצמית ששולמה בשב"ן'], ['שיפוי השתתפות עצמית שב"ן', 'החזר השתתפות עצמית ששולמה בשב"ן'],
    ["חוות דעת שניה", "חוות דעת רפואית שנייה / פתולוגית"], ["תקרת החזר להתייעצות", "התייעצויות"], ["תקרת שיפוי להתייעצות עם רופא מומחה", "התייעצויות"],
    /* final QA 2026-12-23: #1 and #11 split rows */
    ["פיצוי חודשי/חד-פעמי", "פיצוי חודשי בהשתלה"], ["פיצוי חודשי/חד-פעמי במקרים מיוחדים (הרחבות)", "פיצוי חודשי בהשתלה"],
    ["פיצוי מוות", "פיצוי מוות"], ["פיצוי מוות מניתוח", "פיצוי מוות"], ["פיצוי בגין מוות עקב ניתוח", "פיצוי מוות"], ["פיצוי חד-פעמי למוות עקב ניתוח", "פיצוי מוות"],
    ["פיצוי ניתוח אלקטיבי", "פיצוי ניתוח אלקטיבי"], ["פיצוי ניתוח אלקטיבי ואשפוז", "פיצוי ניתוח אלקטיבי"], ["פיצוי ניתוח ללא מעורבות", "פיצוי ניתוח אלקטיבי"],
    ["פיצוי אשפוז", "פיצוי אשפוז / ימי החלמה"], ["ימי החלמה", "פיצוי אשפוז / ימי החלמה"], ["פיצוי יומי", "פיצוי אשפוז / ימי החלמה"], ["פיצוי יומי אשפוז/החלמה", "פיצוי אשפוז / ימי החלמה"],
  ];
  must.forEach(([t, r]) => { if (rowOf(t) !== r) bad.push(`"${t}" -> "${rowOf(t)}", expected "${r}"`); });
  const forbid = [[/הגדרת (ה)?["״]?ניתוח/, "הגדרת המחלה"], [/(החזר|שיפוי|פיצוי)[^,]*השתתפות ה?עצמית/, "השתתפות עצמית"],
                  [/חוות ד?עת/, "מקרה ביטוח נוסף"], [/התייע/, "תקרות"], [/ילד/, "פיצוי אשפוז / ימי החלמה"], [/פטירה/, "פיצוי מוות"]];
  outcomes.forEach(o => [...(o.sp || []).map(p => p.t), ...(o.diffs || []).map(x => x.topic)].forEach(t => {
    forbid.forEach(([re, row]) => { if (re.test(t) && rowOf(t) === row) bad.push(`${o.f}->${o.t} "${t}" under "${row}"`); });
  }));
  return bad;
}
"""

JS_AUDIT = r"""
() => {
  /* PDF audit 2026-12-24 (client): each item rendered as the client sees it. */
  const bad = [];
  const d27 = ORDER.find(d => d.no === 27);
  const cos = sortCos(d27, Object.keys(COS).filter(c => c !== d27.coId && findOutcome(d27, c)));
  showCompare(d27, cos);
  /* SURGERIES_PROMPT.md (2026-12-29): a category in DATA.core (surgeries since then) shows the hand-written core table, not the
     summary table; its cells are checked when docs/surg_core_2026-12-29.json loads (scripts/cancer_core.py). */
  const t = coreFor(d27) ? null : document.querySelector("#compare table.sum");
  if (t) {
  const heads = [...t.querySelector("tr").children].map(h => h.dataset.co || "");
  const ITEMS = /שכר מנתח|ציוד מתכלה|שתלים|בדיקות כחלק/;
  let on = false;
  t.querySelectorAll("tr").forEach(tr => {
    const th = tr.querySelector("th[scope=row]"); if (th) on = th.textContent === "מה מכוסה" && tr.classList.contains("sec-full");
    if (!on || !tr.classList.contains("sub")) return;
    const tds = [...tr.querySelectorAll("td")], own = tds[0] && tds[0].textContent;
    if (!ITEMS.test(own || "")) return;
    tds.forEach((td, k) => { if (k && ["ayalon", "clal", "directinsurance", "migdal", "phoenix"].includes(heads[k + 1]) && /✗ אין/.test(td.textContent)) bad.push(`#27 "${own}": "✗ אין" under ${COS[heads[k + 1]]}`); });
    if (tds[0].querySelector(".plus")) bad.push(`#27 "${own}": green "יש רק כאן"`);
  });
  const ex = [...t.querySelectorAll("tr.in-core")].find(tr => tr.querySelector("th[scope=row]")?.textContent === "חריגים");
  const n = ex ? ex.querySelectorAll("td.c0 li").length : 0;
  if (n < ((d27.qs || {})["base.exclusions"] || { pts: [] }).pts.length) bad.push(`#27 top "חריגים": ${n} exclusions shown`);
  }
  const d62 = docs.find(d => d.coId === "directinsurance" && d.num === "62/03"), cap = d62.qs["base.cap_exists"] || {};
  if (cap.has !== false || !(cap.pts || []).some(p => /למלווה בלבד/.test(p))) bad.push(`Direct 62/03 cap: ${JSON.stringify(cap)}`);
  docs.filter(d => d.cat.startsWith("health.surgeries")).forEach(d => ["base.benefit_type", "surgeries.reimbursement_or_indemnity", "base.benefit_calculation"].forEach(q => {
    const a = d.qa[q], sh = (d.qs || {})[q] || {};
    const txt = [a && a[1], ...(sh.pts || []), ...(sh.nums || []).map(x => x.l)].join(" | ");
    if (/פיצוי[^.;|]{0,40}התייעצ|התייעצ[^.;|]{0,25}פיצוי/.test(txt)) bad.push(`${d.co} ${d.num} ${q}: consultation as פיצוי`);
  }));
  const d216 = docs.find(d => d.coId === "directinsurance" && d.num === "216/02");
  if (d216.qa["base.cap_exists"][3] !== 3) bad.push(`Direct 216/02 diabetes cap cites page ${d216.qa["base.cap_exists"][3]}`);
  return bad;
}
"""

JS_SYMMETRY = r"""
() => {
  const st = (v, p) => p.t === "אירוע מבוטח" && v.ev ? (v.ev === "same" ? "same" : "diff") : p.t === "מנגנון תשלום" && v.pay ? (v.pay === "same" ? "same" : "diff") : p.b === "=" ? "same" : "diff";
  const rows = v => { const m = {}; (v.sp || []).forEach(p => { const r = rowOf(p.t); const s = st(v, p); m[r] = m[r] === "diff" || s === "diff" ? "diff" : "same"; }); return m; };
  const side = (v, b) => { const m = {}; (v.sp || []).forEach(p => { const r = rowOf(p.t); (m[r] = m[r] || []).push(b ? (p.b === "=" ? p.a : p.b) : p.a); }); return m; };
  const pairs = new Set(); outcomes.forEach(o => { if (outOf(o.t, o.f)) pairs.add(Math.min(o.f, o.t) + "|" + Math.max(o.f, o.t)); });
  const bad = [];
  pairs.forEach(k => {
    const [x, y] = k.split("|").map(Number); const a = pairView(x, y), b = pairView(y, x);
    const ra = rows(a), rb = rows(b);
    for (const r of new Set([...Object.keys(ra), ...Object.keys(rb)])) if (ra[r] !== rb[r]) bad.push(`${x}<->${y} "${r}": ${ra[r]} / ${rb[r]}`);
    const ta = side(a, true), tb = side(b, false);
    for (const r of Object.keys(ta)) if (JSON.stringify(ta[r]) !== JSON.stringify(tb[r])) bad.push(`${x}<->${y} "${r}": wording differs by direction`);
    const da = (a.diffs || []).map(d => rowOf(d.topic)).sort().join("|"), db = (b.diffs || []).map(d => rowOf(d.topic)).sort().join("|");
    if (da !== db) bad.push(`${x}<->${y}: material-difference rows differ by direction`);
  });
  return { pairs: pairs.size, bad };
}
"""

JS_TIERS = r"""
() => {
  const bad = [];
  ORDER.filter(d => d.tier).forEach(d => Object.keys(COS).filter(c => c !== d.coId).forEach(c => {
    const pool = outcomes.filter(o => (o.f === d.i && docs[o.t].coId === c) || (o.t === d.i && docs[o.f].coId === c)).map(o => o.f === d.i ? o.t : o.f);
    const fam = t => String(t || "").replace(/\s+עם השתתפות עצמית$/, "");
    const want = pool.some(t => docs[t].tier === d.tier) ? (t => t === d.tier) : pool.some(t => fam(docs[t].tier) === fam(d.tier)) ? (t => fam(t) === fam(d.tier)) : null;
    if (!want) return;
    const r = findOutcome(d, c);
    if (!r || !want(r.cand.tier)) bad.push(`#${d.no} ${d.co} ${d.num} [${d.tier}] -> ${COS[c]}: picked ${r ? r.cand.num + " [" + (r.cand.tier || "-") + "]" : "none"}`);
  }));
  return bad;
}
"""

JS_FINAL = r"""
() => {
  /* Final QA (2026-12-23): the client's own items, each rendered as the client saw it. */
  const bad = [];
  const byNo = n => ORDER.find(d => d.no === n);
  const rowsOf = (d, cos) => { showCompare(d, cos); const ov = document.getElementById("compare").querySelectorAll("article.panel")[1];
    return [...ov.querySelectorAll("table.sum tr")].filter(tr => tr.querySelector("th[scope=row]")).map(tr => ({ l: tr.querySelector("th").textContent, tds: [...tr.querySelectorAll("td")] })); };
  /* The page orders the columns itself (comparison UX 2026-12-24: full policies, disclosures, rejected): read them in its order. */
  const all = d => sortCos(d, Object.keys(COS).filter(c => c !== d.coId && findOutcome(d, c)));
  /* #1 Ayalon מימונית: no "שקל ראשון" label, no separate "פיצוי חודשי/חד-פעמי" row */
  const d1 = docs.find(d => d.id === "ayalon:ayalon/health/307-1.pdf"); const r1 = rowsOf(d1, all(d1));
  if (coreFor(d1)) {  /* surgeries core table (2026-12-29): row 1 is the coverage type, quoted from the PDF title */
    const t1 = coreCellOf(d1, 0).p.join(" ");
    if (t1.includes("שקל ראשון") || t1.includes("שב\"ן")) bad.push(`#${d1.no} Ayalon מימונית core row 1 shows "${t1}"`);
  } else {
  const tier = r1.find(r => r.l === "מסלול / שכבת הכיסוי");
  if (!tier || tier.tds[0].textContent.includes("שקל ראשון")) bad.push(`#${d1.no} Ayalon מימונית tier shows "${tier && tier.tds[0].textContent}"`);
  }
  if (r1.some(r => /^פיצוי חודשי\s*\/\s*חד/.test(r.l))) bad.push(`#${d1.no}: separate "פיצוי חודשי/חד-פעמי" row`);
  /* #11 Direct 92/01: death / elective / hospital-recovery rows are one row each */
  const d11 = docs.find(d => d.coId === "directinsurance" && d.num === "92/01"); const r11 = rowsOf(d11, all(d11));
  const split = r11.map(r => r.l).filter(l => /^(פיצוי מוות.|פיצוי בגין מוות|פיצוי ניתוח אלקטיבי.|פיצוי ניתוח ללא|פיצוי אשפוז$|פיצוי יומי|ימי החלמה)/.test(l));
  if (split.length) bad.push(`#${d11.no}: split rows ${[...new Set(split)].join(" / ")}`);
  /* Final fixes 2026-12-24: no "פיצויים חד-פעמיים" row repeating the three, no death payment in the hospitalization row */
  if (r11.some(r => r.l === "פיצויים חד-פעמיים")) bad.push(`#${d11.no}: "פיצויים חד-פעמיים" row repeats death / elective / hospital`);
  r11.filter(r => r.l === "פיצוי אשפוז / ימי החלמה").forEach(r => r.tds.forEach((td, k) => { if (/מוות/.test(td.textContent)) bad.push(`#${d11.no} col ${k}: "פיצוי מוות" in the hospitalization row`); }));
  /* #2 Ayalon 1326 vs AIG's transplant disclosure (and every uniform transplant policy against it): no "✗ אין" in "מה מכוסה" -
     the uniform policies list the expenses AIG lists, and a disclosure's missing item is "חסר במסמך" */
  const uniform = docs.filter(d => d.cat === "health.transplants" && d.coId !== "aig" && /שכר הצוות הרפואי/.test((d.qa["base.covered_scope"] || [])[1] || ""));
  if (uniform.length < 8) bad.push(`only ${uniform.length} uniform transplant policies list the covered expenses (8 expected)`);
  uniform.filter(d => d.no && findOutcome(d, "aig")).forEach(d => {
    showCompare(d, ["aig"]); const ov = document.getElementById("compare").querySelectorAll("article.panel")[1]; let on = false, n = 0;
    ov.querySelectorAll("table.sum tr").forEach(tr => { const th = tr.querySelector("th"); if (th) on = th.textContent === "מה מכוסה"; if (on) tr.querySelectorAll("td.ln").forEach(td => { if (/✗ אין/.test(td.textContent)) n++; }); });
    if (n) bad.push(`#${d.no} ${d.co} ${d.num} vs AIG: ${n} "✗ אין" in "מה מכוסה"`); });
  /* Final fixes 2026-12-24: Menorah 128 vs Migdal / Phoenix - none of Menorah's cover items ("השתלות איברים בחו"ל" ...) sits
     opposite an unrelated item ("הוצאות שהייה בחו"ל", "טיפולים רפואיים קשורים", "אשפוז בחו"ל לפני ואחרי השתלה") */
  const m128 = docs.find(d => d.coId === "menorah" && d.num === "128");
  ["migdal", "phoenix"].forEach(c => { if (!findOutcome(m128, c)) { bad.push(`Menorah 128: no ${COS[c]} parallel`); return; }
    showCompare(m128, [c]); const ov = document.getElementById("compare").querySelectorAll("article.panel")[1]; let on = false;
    ov.querySelectorAll("table.sum tr").forEach(tr => { const th = tr.querySelector("th"); if (th) on = th.textContent === "מה מכוסה"; if (!on) return;
      const tds = [...tr.querySelectorAll("td.ln")]; if (tds.length === 2 && tds.every(td => td.querySelector(".pt")))
        bad.push(`#${m128.no} Menorah 128 vs ${COS[c]}: "${tds[0].textContent.trim()}" opposite "${tds[1].textContent.trim()}"`); }); });
  /* #44 AIG בטחון לחיים: Clal / Direct are not "לא הושווה" on the monthly payout row */
  const d44 = docs.find(d => d.num === "AIG-BITACHON-LACHAIM"), cos44 = all(d44), r44 = rowsOf(d44, cos44);
  r44.filter(r => r.l === "פיצוי חודשי, אשפוז וניתוח").forEach(r => ["clal", "directinsurance"].forEach(c => {
    const td = r.tds[cos44.indexOf(c) + 1]; if (td && td.textContent.trim() === "לא הושווה") bad.push(`#${d44.no} -> ${COS[c]}: "פיצוי חודשי, אשפוז וניתוח" still "לא הושווה"`); }));
  /* #4 Ayalon 1346 vs Menorah 903: the payment row is a difference */
  const d4 = docs.find(d => d.coId === "ayalon" && d.num === "1346"), m903 = docs.find(d => d.coId === "menorah" && d.num === "903");
  if (!payConflict(d4, m903)) bad.push(`Ayalon 1346 vs Menorah 903: payment not a difference (${payLabel(d4)} / ${payLabel(m903)})`);
  return bad;
}
"""

JS_RENDER = r"""
() => {
  const DAYS = { "ימים": 1, "יום": 1, "שבועות": 7, "שבוע": 7, "חודשים": 30, "חודש": 30, "שנים": 365, "שנה": 365 };
  const daysOf = td => { const c = td.cloneNode(true); c.querySelectorAll(".pg, details").forEach(x => x.remove());
    const v = new Set(); for (const m of c.textContent.matchAll(/(\d[\d,]*)\s*(ימים|יום|שבועות|שבוע|חודשים|חודש|שנים|שנה)/g)) v.add(Number(m[1].replace(/,/g, "")) * DAYS[m[2]]);
    if (/(^|[^\d])(יום אחד|חודש אחד|שנה אחת)/.test(c.textContent)) {}
    return [...v].sort((a, b) => a - b).join(","); };
  const out = { equalGreen: [], notChecked: [], partialNoDiff: [], dropHeads: [], dropMissing: [], pageLinks: [], round2: [], final: [], errors: [] };
  const cos = d => sortCos(d, Object.keys(COS).filter(c => c !== d.coId && findOutcome(d, c)));
  for (const d of ORDER) {
    const cs = cos(d); if (!cs.length) continue;
    try { showCompare(d, cs); } catch (e) { out.errors.push(`#${d.no}: ${e.message}`); continue; }
    const box = document.getElementById("compare");
    if (box.textContent.includes("לא נבדק מול חברה זו")) out.notChecked.push(`#${d.no}`);
    /* 2: periods - a green / lead cell whose days equal the selected column's days */
    box.querySelectorAll("table.sum tr").forEach(tr => {
      const th = tr.querySelector("th"); if (!th || !/^תקופת (אכשרה|המתנה|הישרדות)$/.test(th.textContent)) return;
      const tds = [...tr.querySelectorAll("td")]; if (tds.length < 2) return;
      const base = daysOf(tds[0]);
      tds.forEach((td, k) => { if (!k) return; const v = daysOf(td);
        if (base && v === base && (td.classList.contains("adv") || td.querySelector(".lead") || tds[0].classList.contains("adv")))
          out.equalGreen.push(`#${d.no} ${th.textContent} col ${k}: ${v} days both, marked green`); });
    });
    /* 7: rejected candidates carry "אין מקביל · מוצג הקרוב ביותר" in the summary header (FIX_LABELS_PROMPT.md 2027-01-01; was "נדחה") */
    const results = cs.map(c => ({ c, r: findOutcome(d, c) }));
    if (coreFor(d)) {  /* core table (2026-12-29): each rejected parallel's column head carries the "אין מקביל · מוצג הקרוב ביותר" chip */
      const heads = [...box.querySelectorAll("table.core:not(.mx)")].map(t => [...t.rows[0].cells].slice(2));
      results.forEach(({ c, r }) => { if (r && r.o.st === "dropped") { out.dropHeads.push(1);
        if (!heads.some(hs => hs.some(h => h.textContent.includes(r.cand.co) && h.textContent.includes(r.cand.name) && h.textContent.includes("אין מקביל · מוצג הקרוב ביותר")))) out.dropMissing.push(`#${d.no} -> ${COS[c]}`); } });
    } else {
    const ths = [...box.querySelectorAll("article.panel table.sum tr:first-child th")].slice(2);
    results.forEach(({ c, r }, k) => { if (r && r.o.st === "dropped") { out.dropHeads.push(1); if (!ths[k] || !ths[k].textContent.includes("אין מקביל · מוצג הקרוב ביותר")) out.dropMissing.push(`#${d.no} -> ${COS[c]}`); } });
    }
    /* 8: a partial document lacking cap / exclusions never "no material differences" - the page's own label (not the judge's
       summary text, which may say so) in the summary table, and in the card of each pair that holds such a document */
    const noDiff = root => [...root.querySelectorAll("span.muted")].some(s => s.textContent.startsWith("לא נמצאו הבדלים מהותיים"));
    const ov = box.querySelectorAll("article.panel")[1];
    if ([d, ...results.map(x => x.r && x.r.cand)].some(x => lacksCore(x)) && ov && noDiff(ov)) out.partialNoDiff.push(`#${d.no} summary table`);
    const cards = [...box.querySelectorAll("article.result")];
    results.forEach(({ c, r }, k) => { if (r && (lacksCore(d) || lacksCore(r.cand)) && cards[k] && noDiff(cards[k])) out.partialNoDiff.push(`#${d.no} -> ${COS[c]}`); });
    /* 10: client QA round 2 - the summary table of this appendix against every company */
    if (ov) {
      const sameSt = (r, p) => rowOf(p.t) === "מנגנון תשלום" && payConflict(d, r.cand) ? false : p.t === "אירוע מבוטח" && r.ev ? r.ev === "same" : p.t === "מנגנון תשלום" && r.pay ? r.pay === "same" : p.b === "=";
      let inDiff = false;
      ov.querySelectorAll("table.sum tr").forEach(tr => {
        if (tr.classList.contains("grp")) { inDiff = tr.textContent === "הבדלים מהותיים"; return; }
        const th = tr.querySelector("th"), tds = [...tr.querySelectorAll("td")]; if (!th || tds.length < 2) return;
        const label = th.textContent;
        tds.forEach((td, k) => {
          const c = td.cloneNode(true); c.querySelectorAll("details, .mk-x").forEach(x => x.remove());
          if ((td.classList.contains("adv") || td.querySelector(".mk-x")) && !c.textContent.trim()) out.round2.push(`#${d.no} "${label}" col ${k}: blank cell under a mark`);
        });
        if ([...tds[0].querySelectorAll(".chip")].some(x => x.textContent === "? לא ידוע") && tds.some(td => td.classList.contains("adv")))
          out.round2.push(`#${d.no} "${label}": green on a row the selected appendix shows as "? לא ידוע"`);
        results.forEach(({ c, r }, k) => {
          const td = tds[k + 1]; if (!r || !td || !td.querySelector(".mk-same")) return;
          if (label === "מנגנון תשלום" && payConflict(d, r.cand)) out.round2.push(`#${d.no} -> ${COS[c]}: payment "זהה" though ${payLabel(d)} vs ${payLabel(r.cand)}`);
          if (inDiff) {
            const ps = (r.sp || []).filter(p => rowOf(p.t) === label);
            const ok = ps.length ? ps.every(p => sameSt(r, p)) : label === "אירוע מבוטח" && r.ev === "same";
            if (!ok) out.round2.push(`#${d.no} -> ${COS[c]} "${label}": "זהה" under the material differences, not same in the pair's points`);
          }
        });
      });
    }
    /* 11: final QA (2026-12-23) - a disclosure / summary column never shows "✓ אין ..." / "✗ אין" in a list laid out line by line
       (#2 vs AIG's transplant disclosure: "✓ אין חריג כזה" 11 times). Columns from the header (partial chip); a list's first line
       holds every column, later lines only the itemized ones (the others span the rows). */
    box.querySelectorAll("table.sum").forEach(tbl => {
      const heads = [...tbl.querySelectorAll("tr:first-child th")].slice(1).map(th => !!th.querySelector(".chip.st-warn") && th.textContent.includes("גילוי נאות / תמצית"));
      let spanned = new Set();
      [...tbl.querySelectorAll("tr")].slice(1).forEach(tr => {
        if (tr.classList.contains("grp")) return;
        const tds = [...tr.querySelectorAll("td")];
        const first = !tr.classList.contains("sub") && !tr.classList.contains("tail") || tr.querySelector("th");
        if (first) spanned = new Set(tds.map((td, k) => td.hasAttribute("rowspan") ? k : -1).filter(k => k >= 0));
        const cols = first ? tds.map((_, k) => k) : heads.map((_, k) => k).filter(k => !spanned.has(k));
        tds.forEach((td, j) => { const k = cols[j]; if (k == null || !heads[k] || !td.classList.contains("ln")) return;
          if (td.querySelector(".mk-same, .mk-diff")) out.final.push(`#${d.no}: partial column ${k} shows "${td.textContent.trim()}" in a list row`); });
      });
    });
    /* 1: page links/buttons inside their PDF (the selected appendix's own summary and each card's table) */
    box.querySelectorAll("a.pg").forEach(a => { const m = a.getAttribute("href").match(/^(.*)#page=(\d+)$/); const doc = docs.find(x => x.pdf === m[1]);
      if (doc && doc.pg && Number(m[2]) > doc.pg) out.pageLinks.push(`#${d.no}: ${doc.co} ${doc.num} page ${m[2]} > ${doc.pg}`); });
  }
  out.dropHeads = out.dropHeads.length;
  return out;
}
"""

JS_GUARD = r"""
() => {
  /* Global comparison guardrails (client, 2026-12-24) - every compare view, every list line. */
  const bad = [];
  const num = (d, c) => c === "sel" ? d : (findOutcome(d, c) || {}).cand;
  const isD = (x, co, n) => x && x.coId === co && x.num === n;
  const RULES = [
    /* 1. never "✓ אין חריג כזה" where the PDF has the exclusion (#23 Harel 541 §8.1 / §8.8, Ayalon 529 §7.1-7.3, Direct 220/01 §7.2.1-7.2.3) */
    { co: "harel", n: "541", row: /^חריג/, key: /פרעות|מהומות|מרד|מהפכה|מצב רפואי קודם|מחלה קודמת/, mark: /^✓ אין/ },
    { co: "ayalon", n: "529", row: /^חריג/, key: /סמים|התאבד|גרעיני|ביקוע|היתוך|רדיואקטיבי/, mark: /^✓ אין/ },
    /* (Direct 220/01 has no weapons exclusion - only nuclear radiation / material: "✓" opposite "נשק לא קונבנציונלי" is right) */
    { co: "directinsurance", n: "220/01", row: /^חריג/, key: /סמים|התאבד|גרעיני|ביקוע|היתוך|רדיואקטיבי/, not: /נשק/, mark: /^✓ אין/ },
    /* ... nor "✗ אין" on a cover it has (Clal 2670 breast CIS §2.2.1, 15% up to 50,000 ₪) */
    { co: "clal", n: "2670", row: /סרטן מוקדם|אירועים מכוסים|הרחבות/, key: /in situ.*(שד|השד)|(שד|השד).*in situ/i, mark: /^✗ אין/ },
    /* 2. "חומר גרעיני מלחמתי" is not a war exclusion: Direct 220/01 never "נזכר" opposite "פעולה מלחמתית / משטרתית" */
    { co: "directinsurance", n: "220/01", row: /^חריג/, key: /פעולה מלחמתית|בפעולה מלחמתית|פעולה משטרתית/, mark: /^(נזכר|כלול)/ },
  ];
  for (const d of ORDER) {
    const cs = sortCos(d, Object.keys(COS).filter(c => c !== d.coId && findOutcome(d, c))); if (!cs.length) continue;
    showCompare(d, cs);
    const ov = document.getElementById("compare").querySelectorAll("article.panel")[1]; if (!ov) continue;
    const heads = ["sel", ...cs], left = heads.map(() => 0); let label = "";
    [...ov.querySelectorAll("table.sum tr")].slice(1).forEach(tr => {
      const th = tr.querySelector("th"); if (th) label = th.textContent;
      const tds = [...tr.querySelectorAll("td")], row = []; let col = 0;
      tds.forEach(c => { while (col < heads.length && left[col] > 0) col++; const rs = Number(c.getAttribute("rowspan") || 1); if (rs > 1) left[col] = rs;
        const t = c.cloneNode(true); t.querySelectorAll("details").forEach(x => x.remove()); row.push({ td: c, k: col, t: t.textContent.replace(/\s+/g, " ").trim() }); col++; });
      left.forEach((v, k) => { if (v > 0) left[k] = v - 1; });
      if (!tr.classList.contains("sub")) return;
      const key = row.map(x => x.t).filter(t => !/^(✓|✗|נזכר|כלול|—|לא מפורט|לפי התנאים|חסר במסמך)/.test(t)).join(" | ");
      RULES.forEach(R => { if (!R.row.test(label) || !R.key.test(key) || R.not && R.not.test(key)) return;
        row.forEach(x => { if (isD(num(d, heads[x.k]), R.co, R.n) && R.mark.test(x.t)) bad.push(`#${d.no} "${label}" ${COS[R.co]} ${R.n}: "${x.t.slice(0, 30)}" opposite "${key.slice(0, 60)}"`); }); });
      /* 3. no green on a line every column shows in the same words (#32 Migdal "השתלה רק לפי חוק השתלת איברים") */
      if (row.length === heads.length && row.every(x => x.t === row[0].t) && row.some(x => x.td.classList.contains("adv") || x.td.querySelector(".plus, .minus")))
        bad.push(`#${d.no} "${label}": green / red on a line all columns share ("${row[0].t.slice(0, 50)}")`);
    });
    /* 3. the selected appendix is never green on early cancer when a parallel pays a higher rate (#23 Harel 541 15% vs Ayalon / Migdal 20%) */
    if (d.coId === "harel" && d.num === "541") ov.querySelectorAll("tr").forEach(tr => {
      const th = tr.querySelector("th[scope=row]"); if (!th || !/סרטן מוקדם/.test(th.textContent) || tr.classList.contains("sub")) return;
      const c0 = tr.querySelector("td.c0"); if (c0 && c0.classList.contains("adv")) bad.push(`#${d.no} "${th.textContent}": Harel 541 (15%) green against 20%`);
    });
  }
  /* 4. Migdal 2350 transplants: the 90-day qualifying period cites §4 on page 4 */
  const m = docs.find(x => x.coId === "migdal" && x.cat === "health.transplants");
  const q = m.qa["base.qualifying_period_details"]; if (!q || q[3] !== 4) bad.push(`Migdal ${m.num} qualifying period cites page ${q && q[3]}, expected 4`);
  return bad;
}
"""


# Check 14: a line's subject (pattern over the line's own texts) and the same subject in a PDF's text (pattern over the page text,
# also read in reverse word order for PDFs whose Hebrew comes out reversed). Written apart from the matcher in
# export_review_data.py, with word edges: "הפרעות" (disturbances) is not "פרעות", "בלתי הפיכה" (irreversible) is not a coup,
# "צילום רנטגן" (a test) is not X-ray radiation.
SUBJECTS = {
    "riots": (r"פרעות|מהומות|התפרעות", r"(?<![א-ת])[ובלמ]?(פרעות|מהומות|התפרעות|התפרעויות)(?![א-ת])"),
    "revolt": (r"מהפכה|מרד(?![א-ת])", r"(?<![א-ת])[ובלמ]?(מהפכה|מרד|התקוממות)(?![א-ת])"),
    "sabotage": (r"(מעשה|מעשי|פעולת|פעולות|פעילות) חבלה|חבלני", r"(מעשה|מעשי|פעולת|פעולות|פעילות) ?חבלה|חבלני"),
    "terror": (r"טרור|איבה", r"(?<![א-ת])[ובלהמ]?(טרור|איבה)(?![א-ת])"),
    "fission": (r"ביקוע", r"ביקוע"),
    "fusion": (r"היתוך", r"היתוך"),
    "radioactive": (r"רדיואקטיב", r"רדיואקטיב"),
    "xray": (r"רנטגן", r"(קרינת|קרני) ה?רנטגן"),
    "ionizing": (r"קרינה מיי?ננת", r"קרינה ה?מיי?ננת"),
    "nuclear_waste": (r"פסולת גרעינית", r"פסולת ה?גרעינית"),
    "nonconv": (r"(לא|בלתי) קונבנציונ", r"(לא|בלתי) קונבנציונ"),
    # client #47 (2026-12-27): "איבוד לדעת" / "איבוד דעת" = suicide (AIG Extra Care §5 p.14 vs Hachshara 178, Harel 466 §8.5, Phoenix 5282
    # §4.3.5); "סרטן חוזר" = "סרטן שני" = "גידול ממאיר נוסף" (Hachshara 178 §1.4); "לאחר תום תקופת הביטוח" (Harel 466 §8.10); lupus
    "suicide": (r"התאבד|א(י)?בוד (ל)?(ה)?דעת", r"התאבד|(?<![א-ת])[ובלהמ]?א(י)?בוד (ל)?(ה)?דעת"),
    "recur_cancer": (r"סרטן (ה)?(חוזר|שני)|גידול (ה)?ממאיר (ה)?(נוסף|חוזר|שני)|הישנות (ה)?סרטן",
                     r"סרטן (ה)?(חוזר|שני)(?![א-ת])|גידול (ה)?ממאיר (ה)?(נוסף|חוזר|שני)|הישנות (של )?(ה)?(סרטן|מחלת)"),
    "after_end": (r"(ל)?אחר(י)? תום תקופת (ה)?ביטוח", r"(?<![א-ת])[ו]?(ל)?אחר(י)? תום תקופת (ה)?ביטוח"),
    "lupus": (r"זאבת|לופוס", r"זאבת|לופוס|(?i:lupus)"),
    "selfharm": (r"פגיעה עצמית|חבלה עצמית|פציעה עצמית|חבלה במתכוון|פגיעה מכוונת",
                 r"פגיעה עצמית|חבלה עצמית|פציעה עצמית|חבלה במתכוון|פגיעה מכוונת|עצמית במתכוון|עצמית מכוונת"),
    "gleason": (r"(?i)gleason|גליסון", r"(?i)gleason|גליסון"),
    "breast_cis": (r"(?i)(in situ|cis\b|situ).*שד|שד.*(in situ|cis\b|situ)",
                   r"(?is)(in ?situ|\bcis\b|citu|situ)[^.]{0,60}(?<![א-ת])[הבו]?שד|(?<![א-ת])[הבו]?שד(?![א-ת])[^.]{0,60}(in ?situ|\bcis\b|citu|situ)"),
    "angiography": (r"אנגיוגרפ", r"אנגיוגרפ"),
    "recovery_days": (r"ימי החלמה", r"ימי החלמה|ימי הבראה"),
    "surgery_death": (r"(מוות|פטירה|נפטר).*ניתוח",
                      r"(מוות|פטירה|נפטר|מותו)[^.]{0,40}ניתוח|ניתוח[^.]{0,40}(מוות|פטירה|נפטר|מותו)"),
    # client #21 (2026-12-26): "קיצור קיבה" = "ניתוח בריאטרי" / BMI (Direct 200/01 §7.3.2, Migdal 2356 §8.3.2, Phoenix 6786 §6.3);
    # "שירות בגוף ביטחוני או משטרתי" = "פעילות (ישירה) בעלת אופי צבאי" (Ayalon 1331 §6.7, Clal 4154 §6.2.1, AIG §10.7) - never the
    # administrative "בעת שירות צבאי" notice
    "bariatric": (r"(?i)קיצור (ה)?קיבה|בריאטרי|\bbmi\b", r"(?i)בריאטרי|קיצור ה?קיבה|(?<![a-z])bmi(?![a-z])"),
    "security_body": (r"גוף (ביטחוני|בטחוני)|(ביטחוני|בטחוני) או משטרתי|אופי צבאי",
                      r"אופי צבאי|גוף (ביטחוני|בטחוני)|(ביטחוני|בטחוני) או משטרתי|(פעילות|פעולה|פעולות) (ישירה )?צבאי"),
}


def pdf_subjects(data: dict, pdf_dir: Path | None) -> list[dict]:
    """Per document: {subject: first page} of the SUBJECTS its PDF text names."""
    out = []
    for d in data["docs"]:
        path = pdf_dir / d["pdf"].split("/")[-1] if pdf_dir else None
        found: dict[str, int] = {}
        if path and path.exists():
            pages = [re.sub(r"\s+", " ", re.sub(r"[\u0591-\u05C7]", "", p.get_text())) for p in fitz.open(path)]
            # A page whose Hebrew comes out spelled backwards is read backwards - and only such a page ("הביאו" backwards is
            # "ואיבה", Menorah 689 p.6 / Migdal 541108103 p.7).
            common = {"של", "את", "על", "או", "לא", "כל", "עם", "אם", "הביטוח", "המבוטח", "ביטוח", "פוליסה", "הפוליסה", "סעיף", "לפי"}
            for n, text in enumerate(pages):
                ws = re.findall(r"[א-ת]+", text)
                if sum(w[::-1] in common for w in ws) > sum(w in common for w in ws):
                    pages[n] = " ".join(w[::-1] for w in reversed(text.split(" ")))
            for k, (_, rx) in SUBJECTS.items():
                for n, text in enumerate(pages, 1):
                    if re.search(rx, text):
                        found[k] = n
                        break
        out.append(found)
    return out


JS_FULLTEXT = r"""
([SUBJ, pdfs]) => {
  const bad = { none: [], green: [], wholeGreen: [], kalul: [], pts: [], empty: [] };
  const R = Object.entries(SUBJ).map(([k, [l]]) => [k, new RegExp(l.replace("(?i)", ""), l.startsWith("(?i)") ? "i" : "")]);
  const MENT = /^(נזכר|כלול)/;
  for (const d of ORDER) {
    const all = sortCos(d, Object.keys(COS).filter(c => c !== d.coId && findOutcome(d, c))); if (!all.length) continue;
    for (const cs of [all, ...all.map(c => [c])]) {
      showCompare(d, cs);
      const ov = document.getElementById("compare").querySelectorAll("article.panel")[1]; if (!ov) continue;
      const view = cs === all ? "all" : COS[cs[0]];
      const heads = ["sel", ...cs], left = heads.map(() => 0); let label = "", group = null;
      [...ov.querySelectorAll("table.sum tr")].slice(1).forEach(tr => {
        if (tr.classList.contains("grp")) return;
        const th = tr.querySelector("th[scope=row]"); if (th) { label = th.textContent; group = TOPICS.find(x => x.l === label); }
        const tds = [...tr.querySelectorAll("td")], row = []; let col = 0;
        tds.forEach(c => { while (col < heads.length && left[col] > 0) col++; const rs = Number(c.getAttribute("rowspan") || 1); if (rs > 1) left[col] = rs;
          const t = c.cloneNode(true); t.querySelectorAll("details").forEach(x => x.remove()); row.push({ td: c, k: col, t: t.textContent.replace(/\s+/g, " ").trim() }); col++; });
        left.forEach((v, k) => { if (v > 0) left[k] = v - 1; });
        tds.forEach(c => { if (!c.textContent.trim() && !c.querySelector("details, a, button")) bad.empty.push(`#${d.no} (${view}) "${label}"`); });
        if (cs === all && !tr.classList.contains("sub") && tr.classList.contains("in-pts") && label === "חריגים") {
          const need = ((d.qs || {})["base.exclusions"] || { pts: [] }).pts.length, n = tr.querySelectorAll("td.c0 li").length;
          if (n < need) bad.pts.push(`#${d.no} "נקודה מול נקודה" חריגים: ${n} of ${need} exclusions`);
        }
        if (!tr.classList.contains("sub")) return;
        const key = row.filter(x => !/^(✓|✗|נזכר|כלול|—|לא מפורט|לפי התנאים|חסר במסמך)/.test(x.t)).map(x => x.t).join(" | ");
        const ks = R.filter(([k, re]) => re.test(key)).map(([k]) => k);
        row.forEach(x => {
          if (!/^(✓ אין|✗ אין)/.test(x.t) || !ks.length) return;
          const doc = x.k ? (findOutcome(d, heads[x.k]) || {}).cand : d; if (!doc) return;
          const hit = ks.filter(k => pdfs[docs.indexOf(doc)][k] != null);
          if (hit.length) bad.none.push(`#${d.no} (${view}) "${label}" ${doc.co} ${doc.num}: "${x.t}" opposite "${key.slice(0, 70)}" - its PDF p.${pdfs[docs.indexOf(doc)][hit[0]]} (${hit[0]})`);
        });
        const good = group && group.adv && group.adv.list === "good";
        if (good && row.some(x => MENT.test(x.t))) {
          const c0 = row.find(x => x.k === 0);
          if (c0 && (c0.td.classList.contains("adv") || c0.td.querySelector(".plus"))) bad.green.push(`#${d.no} (${view}) "${label}": green on "${c0.t.slice(0, 50)}" though a column names it`);
        }
        /* "כלול" only from a cover-clause match: never where the column's d.fm alone holds the line */
        row.forEach(x => { if (/^כלול/.test(x.t) && x.td.dataset.ment === "fm") bad.kalul.push(`#${d.no} (${view}) "${label}" col ${x.k}: "כלול" on a mention-only match`); });
      });
      /* whole list cell of the selected appendix green while a shown parallel has the same cover (yes / no) */
      ov.querySelectorAll("tr.tail").forEach(tr => { const c0 = tr.querySelector("td.c0"); if (!c0 || !c0.classList.contains("adv")) return;
        let th = tr; while (th && !th.querySelector("th[scope=row]")) th = th.previousElementSibling;
        const tp = th && TOPICS.find(x => x.l === th.querySelector("th[scope=row]").textContent); if (!tp || !tp.adv || !tp.adv.has || tp.adv.list !== "good") return;
        const has = x => { const sh = ((x.qs || {})[tp.q[0]] || {}); return sh.has; };
        if (has(d) === true && cs.some(c => { const r = findOutcome(d, c); return r && has(r.cand) === true; }) && c0.title === "יתרון מול הנספחים המקבילים")
          bad.wholeGreen.push(`#${d.no} (${view}) "${tp.l}": whole cell green beside a parallel with the same cover`); });
    }
  }
  return bad;
}
"""


# Check 15: the client's global guardrails of 2026-12-25 (#7 Clal 2670, #40 Phoenix 9629) - every compare view with all companies,
# plus the two appendices' own items. Written apart from the page's own rules (its own regexes), so a page change that drops a
# rule fails here.
JS_GUARD25 = r"""
() => {
  const bad = [];
  const GT = "כפוף לתנאים הכלליים (לא מפורט בנספח)";
  const TERM = /^(?:\d{1,2}[.)]\s*)?(?:ו|ה)?(?:אי[- ]תשלום|ביטול(?:\s+(?:ה)?(?:פוליסה|ביטוח))?$|ביטול\s+(?:ה)?(?:פוליסה|ביטוח|חוזה)|(?:פירעון|פרעון)\s+(?:ה)?הלוואה)/;
  const DEDUCT = /(?<!(?:אינו|לא|אינה|ללא|אין)\s{1,3})(?:מנוכה|מנוכים|ינוכה|ינוכו|יקוזז|בניכוי)\s+(?:מ|מן\s+)?(?:ה)?(?:פיצוי|תשלום|תגמול|סכום)/;
  const DAYS_OF = { "ימים": 1, "יום": 1, "חודשים": 365 / 12, "חודש": 365 / 12, "שנים": 365, "שנה": 365 };
  const figs = t => { const out = new Set(); const s = String(t).replace(/שנה אחת/g, "1 שנה").replace(/חודש אחד/g, "1 חודש");
    for (const m of s.matchAll(/(\d[\d,]*(?:\.\d+)?)\s*(ימים|יום|חודשים|חודש|שנים|שנה|%|₪)/g)) { const v = Number(m[1].replace(/,/g, ""));
      out.add(DAYS_OF[m[2]] ? `${Math.round(v * DAYS_OF[m[2]] / 5) * 5}d` : `${v}${m[2]}`); } return [...out].sort().join("|"); };
  const clean = td => { const c = td.cloneNode(true); c.querySelectorAll(".pg, details, .qa-only").forEach(x => x.remove()); return c.textContent.replace(/\s+/g, " ").trim(); };
  /* data: termination events / invented deductions / "no congenital exclusion" on a general-terms appendix */
  docs.forEach(d => {
    const ex = ((d.qs || {})["base.exclusions"] || {}).pts || [];
    ex.filter(p => TERM.test(p)).forEach(p => bad.push(`${d.co} ${d.num}: termination event "${p}" listed as an exclusion`));
    if (d.deducts === false) Object.entries(d.qa).forEach(([q, a]) => { if (a[1] && /partial|benefit_calculation|extensions|covered/.test(q) && DEDUCT.test(a[1])) bad.push(`${d.co} ${d.num} ${q}: deduction the PDF never states`); });
    if (d.gt) { const c = d.qa["base.congenital_preexisting_exclusions"]; if (c && /אין[^.]{0,40}(מלידה|מולד|תורשת)/.test(c[1] || "")) bad.push(`${d.co} ${d.num}: "אין חריג מלידה" on an appendix that defers to the general terms`); }
    [["qualifying_period_days", "base.qualifying_period_details", "qualifying_period_raw"], ["waiting_period_days", "base.waiting_period_details", "waiting_period_raw"], ["survival_period_days", "base.survival_period_details", "survival_period_raw"]].forEach(([f, q, raw]) => {
      const v = PERIOD(d, f, [q], raw), t = (d.qa[q] && d.qa[q][1]) || d.fpFull[raw] || "";
      if (v && /ימים$/.test(v) && !/(\d\s*)(ימים|יום)/.test(t) && /\d\s*(חודש|שנ)/.test(t)) bad.push(`${d.co} ${d.num}: ${f} shown as "${v}" - the appendix says "${t.slice(0, 50)}"`); });
  });
  DATA.outcomes.forEach(o => {
    const A = docs[o.f], B = docs[o.t];
    (o.diffs || []).forEach(x => [["document_a", A], ["document_b", B]].forEach(([k, d]) => { const t = x[k] || "";
      if (/חריג|סייג/.test(x.topic || "") && t.split(/[,;]\s*/).some(s => TERM.test(s.replace(/^[^:]*:\s*/, "").trim()) && /^(ו)?(אי תשלום|ביטול|פירעון)/.test(s.replace(/^[^:]*:\s*/, "").trim()))) bad.push(`${A.co} ${A.num} -> ${B.co} ${B.num} "${x.topic}": termination event in the exclusions`);
      if (d.deducts === false && DEDUCT.test(t)) bad.push(`${A.co} ${A.num} -> ${B.co} ${B.num} "${x.topic}": deduction the PDF never states`); }));
  });
  /* render: no empty / tail / cap / tie green, general-terms side never "✓ אין", identical figures never green */
  for (const d of ORDER) {
    const cs = sortCos(d, Object.keys(COS).filter(c => c !== d.coId && findOutcome(d, c))); if (!cs.length) continue;
    showCompare(d, cs);
    const ov = document.getElementById("compare").querySelectorAll("article.panel")[1]; if (!ov) continue;
    const heads = ["sel", ...cs], left = heads.map(() => 0); let label = "";
    const docOf = k => k ? (findOutcome(d, heads[k]) || {}).cand : d;
    [...ov.querySelectorAll("table.sum tr")].slice(1).forEach(tr => {
      if (tr.classList.contains("grp")) return;
      const th = tr.querySelector("th[scope=row]"); if (th) label = th.textContent;
      const tds = [...tr.querySelectorAll("td")], row = []; let col = 0;
      tds.forEach(c => { while (col < heads.length && left[col] > 0) col++; const rs = Number(c.getAttribute("rowspan") || 1); if (rs > 1) left[col] = rs; row.push({ td: c, k: col, t: clean(c) }); col++; });
      left.forEach((v, k) => { if (v > 0) left[k] = v - 1; });
      row.forEach(x => {
        const green = x.td.classList.contains("adv");
        if (green && (!x.t || /^[—-]$/.test(x.t))) bad.push(`#${d.no} "${label}" col ${x.k}: empty green cell`);
        if (green && tr.classList.contains("tail")) bad.push(`#${d.no} "${label}" col ${x.k}: green list tail`);
        if ((green || x.td.querySelector(".lead")) && /תקר/.test(label)) bad.push(`#${d.no} "${label}" col ${x.k}: green / bold on a cap`);
        const dk = docOf(x.k);
        if (dk && dk.gt && tr.classList.contains("sub") && /^חריג/.test(label) && /^✓ אין/.test(x.t)) bad.push(`#${d.no} "${label}" ${dk.co} ${dk.num}: "✓ אין" on an appendix that defers to the general terms`);
      });
      if (!tr.classList.contains("sub") && !tr.classList.contains("tail")) {
        const c0 = row.find(x => x.k === 0); if (!c0) return;
        const f0 = figs(c0.t);
        row.forEach(x => { if (x.td.classList.contains("adv") && x.k && f0 && figs(x.t) === f0) bad.push(`#${d.no} "${label}" col ${x.k}: green on the same figures as the selected appendix (${f0})`); });
        if (c0.td.classList.contains("adv") && f0 && row.some(x => x.k && figs(x.t) === f0 && !/^(✗|—|לא|\?)/.test(x.t))) bad.push(`#${d.no} "${label}": selected green beside a parallel with the same figures (${f0})`);
      }
    });
  }
  /* #7 Clal 2670 and #40 Phoenix 9629 (client, 2026-12-25) */
  const by = (co, n) => docs.find(x => x.coId === co && x.num === n);
  const c = by("clal", "2670"), ph = by("phoenix", "9629"), A = (d, q) => (d.qa[q] && d.qa[q][1]) || "";
  [[/שאינם מחייבים פעולה רפואית מעבר לכריתה מקומית/, "polyps"], [/MGUS[^;]*ובלבד שהמבוטח לא מקבל טיפול תרופתי/, "MGUS"], [/T-cell lymphoma[^;]*נגעים שטחיים/, "T-cell"],
   [/Carcinoma in Situ, כולל דיספלזיה של צוואר הרחם/, "general CIS"], [/3\.2 Squamous Cell Carcinoma, אלא אם כן התפשטו/, "SCC only"]].forEach(([re, w]) => { if (!re.test(A(c, "base.exclusions"))) bad.push(`#7 Clal 2670 exclusions: ${w} sub-clause`); });
  if (!/Basal Cell Carcinoma ו-Hyperkeratosis מוחרגות תמיד/.test(A(c, "base.exceptions_to_exceptions"))) bad.push("#7 Clal 2670: 'אלא אם כן התפשטו' must be SCC only");
  if (/מנוכה|ינוכה/.test(A(c, "critical_illness.partial_offset")) || !/בנוסף/.test(A(c, "critical_illness.partial_offset"))) bad.push("#7 Clal 2670: early-cancer payment is 'בנוסף', not deducted");
  if (!c.gt || /אין חריג/.test(A(c, "base.congenital_preexisting_exclusions"))) bad.push("#7 Clal 2670: congenital exclusion must be 'כפוף לתנאים הכלליים'");
  if (!/30 חודשים/.test(PERIOD(ph, "qualifying_period_days", ["base.qualifying_period_details"], "qualifying_period_raw") || "")) bad.push("#40 Phoenix 9629: qualifying period not '30 חודשים'");
  if (!/מוגבלות מקצרת חיים/.test(targetOf(ph) || "")) bad.push(`#40 Phoenix 9629: target population "${targetOf(ph)}"`);
  if (!/50%/.test(A(ph, "mortgage.payout_basis"))) bad.push("#40 Phoenix 9629: payout basis without the 50% coverage ratio");
  if (!/תוך 30 ימים מהיום בו הוגשו/.test(A(ph, "base.claim_requirements"))) bad.push("#40 Phoenix 9629: claim payment within 30 days of the documents");
  if (/הפוליסה מתחדשת/.test(A(ph, "base.policy_term_renewal")) || !/אין חידוש אוטומטי/.test(A(ph, "base.policy_term_renewal"))) bad.push("#40 Phoenix 9629: §7 is reinstatement, not renewal");
  const view = (d, test) => { const cs = sortCos(d, Object.keys(COS).filter(x => x !== d.coId && findOutcome(d, x))); showCompare(d, cs);
    const heads = ["sel", ...cs], left = heads.map(() => 0); let label = "";
    [...document.getElementById("compare").querySelectorAll("article.panel")[1].querySelectorAll("table.sum tr")].slice(1).forEach(tr => {
      if (tr.classList.contains("grp")) return; const th = tr.querySelector("th[scope=row]"); if (th) label = th.textContent;
      const row = []; let col = 0;
      [...tr.querySelectorAll("td")].forEach(x => { while (col < heads.length && left[col] > 0) col++; const rs = Number(x.getAttribute("rowspan") || 1); if (rs > 1) left[col] = rs; row.push({ k: col, t: clean(x) }); col++; });
      left.forEach((v, k) => { if (v > 0) left[k] = v - 1; });
      if (tr.classList.contains("sub")) test(label, row, row.filter(x => !/^(✓|✗|נזכר|כלול|—|לא מפורט|לפי התנאים|כפוף|חסר במסמך)/.test(x.t)).map(x => x.t).join(" | "));
    }); };
  view(c, (label, row, key) => { const c0 = row.find(x => x.k === 0); if (!c0) return;
    if (/סרטן מוקדם/.test(label) && /CIN ?3/.test(key) && /^(נזכר|כלול)/.test(c0.t)) bad.push(`#7 "${label}": Clal CIN3 shown as "${c0.t}" (excluded p.3)`);
    if (/סרטן מוקדם|הרחבות|אירועים/.test(label) && /שד מקומי/.test(key) && /^✗ אין/.test(c0.t)) bad.push(`#7 "${label}": Clal "✗ אין" opposite breast CIS (§2.2.1)`);
    if (/^חריג/.test(label) && /התאבד|סמים|קרינ|גרעיני/.test(key) && /^✓ אין/.test(c0.t)) bad.push(`#7 "${label}": Clal "✓ אין" on "${key.slice(0, 40)}"`); });
  view(ph, (label, row, key) => { const c0 = row.find(x => x.k === 0); if (!c0) return;
    if (/^חריג/.test(label) && row.some(x => /^(ביטול הפוליסה|אי תשלום|פירעון ההלוואה)/.test(x.t))) bad.push(`#40 "${label}": termination event as an exclusion line`);
    if (/מה מכוסה|אירועים מכוסים/.test(label) && /פירעון הלוואת|ביטוח חיים|מקרה מוות|במות המבוטח/.test(key) && row.some(x => /^✗ אין/.test(x.t))) bad.push(`#40 "${label}": "✗ אין" on the core mortgage cover ("${key.slice(0, 50)}")`); });
  return bad;
}
"""


JS_VERDICT26 = r"""
() => {
  const bad = [];
  const GT = "כפוף לתנאים הכלליים (לא מפורט בנספח)";
  const clean = td => { const c = td.cloneNode(true); c.querySelectorAll(".pg, details, .qa-only").forEach(x => x.remove()); return c.textContent.replace(/\s+/g, " ").trim(); };
  /* One table per selected appendix (cos: the parallels shown); test(label, row, tr) per row, row = [{k, td, t}] (k 0 = selected). */
  const view = (d, cos, test) => { showCompare(d, cos); const ov = document.getElementById("compare").querySelectorAll("article.panel")[1]; if (!ov) return;
    const heads = ["sel", ...cos], left = heads.map(() => 0); let label = "";
    [...ov.querySelectorAll("table.sum tr")].slice(1).forEach(tr => {
      if (tr.classList.contains("grp")) return; const th = tr.querySelector("th[scope=row]"); if (th) label = th.textContent;
      const row = []; let col = 0;
      [...tr.querySelectorAll("td")].forEach(x => { while (col < heads.length && left[col] > 0) col++; const rs = Number(x.getAttribute("rowspan") || 1); if (rs > 1) left[col] = rs; row.push({ k: col, td: x, t: clean(x) }); col++; });
      left.forEach((v, k) => { if (v > 0) left[k] = v - 1; });
      test(label, row, tr);
    }); };
  const docOf = (d, cos, k) => k ? (findOutcome(d, cos[k - 1]) || {}).cand : d;
  /* global: procedural lines never green, a d.gtr side never "✓ אין" on a general-kind exclusion line, no "אין" green on a waiting
     row of an appendix that states a gap between claims elsewhere */
  for (const d of ORDER) {
    const cos = sortCos(d, Object.keys(COS).filter(c => c !== d.coId && findOutcome(d, c))); if (!cos.length) continue;
    view(d, cos, (label, row, tr) => {
      if (tr.classList.contains("sub")) {
        const own = row.filter(x => !/^(✓|✗|נזכר|כלול|—|לא מפורט|לפי התנאים|כפוף|חסר במסמך)/.test(x.t)).map(x => x.t);
        if (own.some(t => PROC_PT.test(t))) row.forEach(x => { if (x.td.classList.contains("adv") || /^(✓ אין|✗ אין)/.test(x.t)) bad.push(`#${d.no} "${label}" col ${x.k}: "${x.t.slice(0, 30)}" opposite a procedural line "${own[0].slice(0, 40)}"`); });
        row.forEach(x => { const dk = docOf(d, cos, x.k);
          if (dk && dk.gtr && /^חריג/.test(label) && /^✓ אין/.test(x.t) && own.some(t => GEN_EXCL.test(t))) bad.push(`#${d.no} "${label}" ${dk.co} ${dk.num}: "✓ אין" on "${own.find(t => GEN_EXCL.test(t)).slice(0, 40)}" - subject to general terms it lacks`); });
      } else if (label === "תקופת המתנה") row.forEach(x => { const dk = docOf(d, cos, x.k);
        if (dk && x.td.classList.contains("adv") && /^(✓ )?אין$/.test(x.t) && gapElsewhere(dk)) bad.push(`#${d.no} waiting row: ${dk.co} ${dk.num} green "אין" though it states a gap between claims`); });
    });
  }
  /* #4 Ayalon 1346 and #17 Hachshara 532 (client, 2026-12-25) */
  const by = (co, n) => docs.find(x => x.coId === co && x.num === n);
  const ay = by("ayalon", "1346"), h = by("hachshara", "532"), A = (d, q) => (d.qa[q] && d.qa[q][1]) || "", P = (d, q) => d.qa[q] ? [d.qa[q][3], ...(d.qa[q][4] || [])] : [];
  if (!ay.gtr) bad.push("#4 Ayalon 1346: not flagged as subject to the general terms (appendix 512, p.1)");
  if (!/365 ימים/.test(A(ay, "base.waiting_period_exists")) || !/180 ימים/.test(A(ay, "base.waiting_period_exists"))) bad.push("#4 Ayalon 1346: waiting period 365 / 180 days (§3.2.4-3.2.5, §7)");
  if (/ראשון או שני/.test(A(ay, "base.termination_after_claim")) || !/3\.2\.7/.test(A(ay, "base.termination_after_claim"))) bad.push("#4 Ayalon 1346: coverage ends only after a group-1 event (§3.2.7)");
  if (!/9\.4/.test(A(ay, "base.policy_term_renewal")) || ay.qa["base.policy_term_renewal"][3] !== 7) bad.push("#4 Ayalon 1346: renewal / termination cited to §9.4 p.7");
  if (!P(ay, "base.exclusions").includes(7)) bad.push("#4 Ayalon 1346: exclusions citation lacks p.7 (§8)");
  if (!A(ay, "base.congenital_preexisting_exclusions").includes(GT)) bad.push("#4 Ayalon 1346: pre-existing condition not deferred to the general terms");
  if (/אין הגבלת זמן/.test(A(h, "base.congenital_preexisting_exclusions")) || !/5\.4/.test(A(h, "base.congenital_preexisting_exclusions"))) bad.push("#17 Hachshara 532: pre-existing condition 'בכפוף לתקנות (סעיף 5.4, עמ' 4)'");
  if (!P(h, "base.cap_exists").includes(3)) bad.push("#17 Hachshara 532: expense caps lack p.3");
  if (!P(h, "base.exclusions").includes(4)) bad.push("#17 Hachshara 532: exclusions lack p.4");
  DATA.outcomes.forEach(o => { [["document_a", docs[o.f]], ["document_b", docs[o.t]]].forEach(([k, dd]) => (o.diffs || []).forEach(x => {
    if (dd === ay && /צנתור/.test(x.topic || "") && (/לא מכוסה/.test(x[k] || "") || !/2\.3\.7/.test(x[k] || ""))) bad.push(`#4 Ayalon 1346 -> ${(dd === docs[o.f] ? docs[o.t] : docs[o.f]).co}: catheterization "${(x[k] || "").slice(0, 40)}" (§2.3.7: a full insured event)`); })); });
  const one = (d, co, test) => view(d, [co], (label, row, tr) => { const c0 = row.find(x => x.k === 0), c1 = row.find(x => x.k === 1); if (c0 && c1) test(label, c0, c1, tr); });
  one(ay, "hachshara", (label, c0, c1, tr) => { if (tr.classList.contains("sub") && /תשישות נפש/.test(c0.t) && (/^✗ אין/.test(c1.t) || c0.td.classList.contains("adv"))) bad.push(`#4 vs Hachshara 178 "${label}": תשישות נפש = דמנציה (§17 p.8), shown "${c1.t.slice(0, 20)}"${c0.td.classList.contains("adv") ? " + green" : ""}`); });
  ["clal", "migdal"].forEach(co => one(ay, co, (label, c0, c1, tr) => { if (tr.classList.contains("sub") && /(שד|ערמונית) מקומי/.test(c0.t) && (/^✗ אין/.test(c1.t) || c0.td.classList.contains("adv"))) bad.push(`#4 vs ${co} "${label}": "${c0.t.slice(0, 30)}" = in situ / Gleason ≤ 6, shown "${c1.t.slice(0, 20)}"${c0.td.classList.contains("adv") ? " + green" : ""}`); }));
  one(ay, "aig", (label, c0, c1, tr) => {
    if (tr.classList.contains("sub") && /אלימ|מהומ/.test(c1.t) && !/^(✗|✓)/.test(c1.t) && (c0.td.classList.contains("adv") || /^✓ אין/.test(c0.t))) bad.push(`#4 vs AIG "${label}": "${c0.t.slice(0, 25)}" opposite "${c1.t.slice(0, 30)}" - general terms 512`);
    if (label === "תקופת המתנה" && (c0.td.classList.contains("adv") || c1.td.classList.contains("adv") || /^✗? ?אין$/.test(c0.t))) bad.push(`#4 vs AIG waiting row: "${c0.t.slice(0, 30)}" | "${c1.t.slice(0, 30)}"`); });
  one(ay, "harel", (label, c0, c1) => { if (label === "תקופת המתנה" && (c0.td.classList.contains("adv") || c1.td.classList.contains("adv") || /^✗? ?אין$/.test(c0.t))) bad.push(`#4 vs Harel waiting row: "${c0.t.slice(0, 30)}" | "${c1.t.slice(0, 30)}"`); });
  one(h, "clal", (label, c0, c1, tr) => { if (/צבא/.test(c1.t + c0.t) && /כפוף להנחיות/.test(c1.t + c0.t) && (c0.td.classList.contains("adv") || c1.td.classList.contains("adv"))) bad.push(`#17 vs Clal 4152 "${label}": green on the military-service notice`); });
  return bad;
}
"""



# Check 17: tier and synonym guardrails of 2026-12-26 (client, #21 Harel 462). Written apart from the page's rules.
def tier_fields(data: dict, pdf_dir: Path | None) -> list[str]:
    """The PDF's own "סוג הביטוח" field against the tag: "משלים" / "מעבר לזכאות" -> a משלים tier; "מהשקל הראשון" or
    "עם השתתפות עצמית" without "משלים" -> never a משלים tier (a SHABAN deductible waiver does not make it one)."""
    bad = []
    for d in data["docs"]:
        t = d.get("tier") or ""
        path = pdf_dir / d["pdf"].split("/")[-1] if pdf_dir else None
        if not ("שב" in t or "שקל" in t) or not path or not path.exists():
            continue
        text = re.sub(r"\s+", " ", " ".join(p.get_text() for p in fitz.open(path)))
        m = re.search(r"סוג הביטוח:? ?(.{0,45})", text)
        if not m:
            continue
        v = m.group(1)
        if re.search(r"משלים|מעבר", v) and not t.startswith("משלים"):
            bad.append(f"{d['co']} {d['num']}: PDF 'סוג הביטוח: {v[:35]}' but tier [{t}]")
        elif re.search(r"השקל הראשון|\"שקל הראשון\"|עם השתתפות עצמית", v) and not re.search(r"משלים|מעבר", v) and t.startswith("משלים"):
            bad.append(f"{d['co']} {d['num']}: PDF 'סוג הביטוח: {v[:35]}' (no SHABAN exhaustion) but tier [{t}]")
    return bad


JS_TIER26 = r"""
() => {
  const bad = [];
  const clean = td => { const c = td.cloneNode(true); c.querySelectorAll(".pg, details, .qa-only").forEach(x => x.remove()); return c.textContent.replace(/\s+/g, " ").trim(); };
  const view = (d, cos, test) => { showCompare(d, cos); const ov = document.getElementById("compare").querySelectorAll("article.panel")[1]; if (!ov) return;
    const heads = ["sel", ...cos], left = heads.map(() => 0); let label = "";
    [...ov.querySelectorAll("table.sum tr")].slice(1).forEach(tr => {
      if (tr.classList.contains("grp")) return; const th = tr.querySelector("th[scope=row]"); if (th) label = th.textContent;
      const row = []; let col = 0;
      [...tr.querySelectorAll("td")].forEach(x => { while (col < heads.length && left[col] > 0) col++; const rs = Number(x.getAttribute("rowspan") || 1); if (rs > 1) left[col] = rs; row.push({ k: col, td: x, t: clean(x) }); col++; });
      left.forEach((v, k) => { if (v > 0) left[k] = v - 1; });
      test(label, row, tr);
    }); };
  const MARK = /^(✓|✗|נזכר|כלול|—|לא מפורט|לפי התנאים|כפוף|חסר במסמך)/;
  /* a line that only names the SHABAN layer ("מעבר לזכאות שב"ן", "משלים שב"ן אינו חלק") is no cover item: never green, never
     "✗ אין" with green opposite */
  const LAYER = /^(ה)?(כיסוי )?(מעבר|מעל|בנוסף) ל?(ה)?(זכאות|זכויות|כיסוי)( (ה)?מבוטח)? (ב|מ|של )?(ה)?(שב["״”]?ן|תכנית (ה)?שב["״”]?ן)$|משלים שב["״”]?ן (אינו|אינה|לא) (חלק|כלול)|^(ה)?(כיסוי )?(ניתוחים (בישראל )?)?מהשקל הראשון$/;
  const SURG = t => /שב"ן|שקל ראשון/.test(t || ""), SUPP = t => /^משלים/.test(t || "");
  for (const d of ORDER) {
    const cos = sortCos(d, Object.keys(COS).filter(c => c !== d.coId && findOutcome(d, c))); if (!cos.length) continue;
    for (const cs of [cos, ...cos.map(c => [c])]) view(d, cs, (label, row, tr) => {
      if (!tr.classList.contains("sub")) return;
      const own = row.filter(x => !MARK.test(x.t)).map(x => x.t);
      if (own.some(t => LAYER.test(t))) row.forEach(x => { if (x.td.classList.contains("adv")) bad.push(`#${d.no} (${cs.length > 1 ? "all" : COS[cs[0]]}) "${label}" col ${x.k}: green beside the SHABAN-layer line "${own.find(t => LAYER.test(t)).slice(0, 40)}"`); });
    });
  }
  /* pair texts never say both are SHABAN-supplementary when only one is */
  DATA.outcomes.forEach(o => { const a = docs[o.f], b = docs[o.t];
    if (!SURG(a.tier) || !SURG(b.tier) || SUPP(a.tier) === SUPP(b.tier)) return;
    const s = JSON.stringify([o.r, o.rs, o.sp, o.s, o.diffs]);
    const m = s.match(/בשני(הם|הנספחים)[^."]{0,40}משלים[^."]{0,10}שב/);
    if (m) bad.push(`${a.co} ${a.num} [${a.tier}] vs ${b.co} ${b.num} [${b.tier}]: "${m[0]}"`); });
  /* a per-consultation cap is never "₪ להתייעצות בשנה" (client #21, Harel 462 §3.1: 3 a year, up to 1,500 ₪ each) */
  docs.forEach(d => Object.entries(d.qa).forEach(([q, a]) => { if (/₪ להתייעצות בשנה/.test(a[1] || "")) bad.push(`${d.co} ${d.num} ${q}: "₪ להתייעצות בשנה" - write "N התייעצויות בשנה, עד X ₪ להתייעצות"`); }));
  DATA.outcomes.forEach(o => { if (/₪ להתייעצות בשנה/.test(JSON.stringify([o.r, o.rs, o.sp, o.s, o.diffs]))) bad.push(`${docs[o.f].co} ${docs[o.f].num} vs ${docs[o.t].co} ${docs[o.t].num}: "₪ להתייעצות בשנה" in the pair text`); });
  /* #21 Harel 462 */
  const h = docs.find(x => x.coId === "harel" && x.num === "462"), A = q => (h.qa[q] && h.qa[q][1]) || "";
  if (h.tier !== "שקל ראשון עם השתתפות עצמית" || h.tierLabel !== 'ניתוחים עם השתתפות עצמית (3,000 ₪, ללא חובת מיצוי שב"ן)') bad.push(`#21 Harel 462: tier [${h.tier}] / "${h.tierLabel}" (p.5 "סוג הביטוח: ניתוחים עם השתתפות עצמית")`);
  if (!/לא משלים שב"ן/.test(A("surgeries.shaban_layer")) || h.qa["surgeries.shaban_layer"][3] !== 5) bad.push("#21 Harel 462: SHABAN layer answer = first shekel with a deductible, not משלים (p.5)");
  ["base.cap_exists", "base.insurance_amount_details"].forEach(q => { if (!/3 התייעצויות בשנה, עד 1,500 ₪ להתייעצות/.test(A(q))) bad.push(`#21 Harel 462 ${q}: "3 התייעצויות בשנה, עד 1,500 ₪ להתייעצות" (§3.1 p.2)`); });
  if (h.qa["base.covered_scope"][3] !== 2) bad.push(`#21 Harel 462: "מה מכוסה" cited p.${h.qa["base.covered_scope"][3]}, §3 is on p.2`);
  Object.keys(COS).filter(c => c !== "harel").forEach(c => { const r = findOutcome(h, c); if (r && SUPP(r.cand.tier) && DATA.outcomes.some(o => (o.f === h.i && docs[o.t].coId === c && !SUPP(docs[o.t].tier)) || (o.t === h.i && docs[o.f].coId === c && !SUPP(docs[o.f].tier))))
    bad.push(`#21 Harel 462 -> ${COS[c]}: parallel ${r.cand.num} [${r.cand.tier}] though a first-shekel one exists`); });
  DATA.outcomes.filter(o => (o.f === h.i || o.t === h.i) && docs[o.f === h.i ? o.t : o.f].coId === "aig").forEach(o => { const s = JSON.stringify([o.r, o.rs, o.sp, o.s, o.diffs]);
    if (/פעם אחת/.test(s) && /התייעצ/.test(s)) bad.push(`#21 Harel 462 vs AIG ${docs[o.f === h.i ? o.t : o.f].num}: consultation "פעם אחת" (Harel: 3 a year)`); });
  const one = (co, cand, test) => { const r = DATA.outcomes.find(o => (o.f === h.i && docs[o.t].coId === co && docs[o.t].num === cand) || (o.t === h.i && docs[o.f].coId === co && docs[o.f].num === cand)); if (!r) { bad.push(`#21: no pair with ${co} ${cand}`); return; }
    const save = findOutcome; findOutcome = (d, c) => d === h && c === co ? pairView(h.i, r.f === h.i ? r.t : r.f) : save(d, c);
    try { view(h, [co], (label, row, tr) => { const c0 = row.find(x => x.k === 0), c1 = row.find(x => x.k === 1); if (c0 && c1) test(label, c0, c1, tr); }); } finally { findOutcome = save; } };
  one("clal", "4154", (label, c0, c1, tr) => {
    if (label === "הרחבות" && c0.td.classList.contains("adv")) bad.push(`#21 vs Clal 4154 "הרחבות": Harel green on "${c0.t.slice(0, 40)}"`);
    if (/גוף (ביטחוני|בטחוני)/.test(c0.t) && /^✓ אין/.test(c1.t)) bad.push(`#21 vs Clal 4154 "${label}": "✓ אין" on the security-body exclusion (§6.2.1 "פעילות בעלת אופי צבאי")`); });
  [["directinsurance", "200/01"], ["migdal", null], ["phoenix", "6786"]].forEach(([co, n]) => { const c = n || (docs.find(x => x.coId === co && /2356/.test(x.num)) || {}).num; if (!c) return;
    one(co, c, (label, c0, c1, tr) => { if (tr.classList.contains("sub") && /קיצור (ה)?קיבה|בריאטרי/.test(c0.t) && (/^✗ אין/.test(c1.t) || c0.td.classList.contains("adv"))) bad.push(`#21 vs ${COS[co]} ${c} "${label}": bariatric carve-out shown "${c1.t.slice(0, 20)}"${c0.td.classList.contains("adv") ? " + Harel green" : ""}`); }); });
  return bad;
}
"""


# Check 18: global guardrails of 2026-12-27 (client, #47 AIG Extra Care d3.pdf). Written apart from the page's rules.
def toc_citations(data: dict, pdf_dir: Path | None) -> list[str]:
    """No citation (main or extra page) on a Table of Contents page (core.questions.evidence_page.is_toc_page)."""
    if not pdf_dir:
        return []
    bad = []
    for d in data["docs"]:
        path = pdf_dir / d["pdf"].split("/")[-1]
        if not path.exists():
            continue
        toc = toc_pages([p.get_text() for p in fitz.open(path)])
        for q, a in d["qa"].items():
            for pg in [a[3], *(a[4] if len(a) > 4 else [])]:
                if pg in toc and a[0] in ("FOUND", "AMBIGUOUS"):
                    bad.append(f"{d['co']} {d['num']} {q}: cites page {pg}, a Table of Contents page")
    return bad


AIG47_DISEASES = [
    "מחלת כבד סופנית", "אי ספיקת כבד פולמיננטית", "לב-ריאות", "פגיעה מוחית כתוצאה מתאונה", "תרדמת", "אטרופיה רב מערכתית",
    "סוכרת נעורים", "מצב וגטטיבי מתמשך", "דיסטרופיה שרירית", "מחלת דוויק", "מחלת יעקוב קרויצפלד", "נמק של חוט השדרה", "זאבת (לופוס)",
    "פסצאיטיס נימקית נקרוטית", "עמילואידוזיס ראשונית", "אוטם חריף בשריר הלב", "ניתוח לב פתוח", "ניתוח אבי העורקים", "ניתוח מעקפי לב",
    "קרדיומיופטיה", "דום לב עם השתלה של דפיברילטור", "צנתור כלילי טיפולי", "שבץ מוחי", "דלקת חיידקית של קרום המוח", "דלקת מוח",
    "טרשת נפוצה", "ניוון שרירים מסוג ALS", "פרקינסון", "תשישות נפש", "סרטן", "אי ספיקת כליות סופנית", "מחלת ריאות חסימתית כרונית",
    "השתלת מוח עצמות", "איבוד גפיים", "אובדן דיבור", "אנמיה אפלסטית חמורה", "גידול שפיר של המוח", "חירשות", "יתר לחץ דם ריאתי ראשוני",
    "כוויות קשות", "עיוורון", "צפדת", "פוליו", "טיפול נמרץ הדורש הנשמה מלאכותית", "כריתת ריאה שלמה", "גידול שפיר בחוט השדרה",
    "שיתוק (פרפלגיה, קוודריפלגיה)", "הפטיטיס"]


JS_GUARD27 = r"""
([diseases]) => {
  const bad = [];
  const clean = td => { const c = td.cloneNode(true); c.querySelectorAll(".pg, details, .qa-only").forEach(x => x.remove()); return c.textContent.replace(/\s+/g, " ").trim(); };
  const view = (d, cos, test) => { showCompare(d, cos); const ov = document.getElementById("compare").querySelectorAll("article.panel")[1]; if (!ov) return;
    const heads = ["sel", ...cos], left = heads.map(() => 0); let label = "";
    [...ov.querySelectorAll("table.sum tr")].slice(1).forEach(tr => {
      if (tr.classList.contains("grp")) return; const th = tr.querySelector("th[scope=row]"); if (th) label = th.textContent;
      const row = []; let col = 0;
      [...tr.querySelectorAll("td")].forEach(x => { while (col < heads.length && left[col] > 0) col++; const rs = Number(x.getAttribute("rowspan") || 1); if (rs > 1) left[col] = rs; row.push({ k: col, td: x, t: clean(x) }); col++; });
      left.forEach((v, k) => { if (v > 0) left[k] = v - 1; });
      test(label, row, tr);
    }); };
  const green = x => x.td.classList.contains("adv") || !!x.td.querySelector(".plus");
  const NONE = t => { const u = t.replace(/^מתוך הנספח \(לא הושווה ישירות\):\s*/, "").replace(/^[^:]{2,60}:\s*/, "").trim();
    return u.length <= 45 && /^(אין|לא|ללא)(\s|$)/.test(u) && !/^לא\s+(נמצא|מוזכר|ידוע|מפורט|צוין|הושווה)/.test(u); };
  const GOOD_ROWS = /^(מה מכוסה|אירועים מכוסים|הרחבות|סרטן מוקדם|מקרים שבהם חריג לא חל)/;
  for (const d of ORDER) {
    const cos = sortCos(d, Object.keys(COS).filter(c => c !== d.coId && findOutcome(d, c))); if (!cos.length) continue;
    for (const cs of [cos, ...cos.map(c => [c])]) view(d, cs, (label, row, tr) => {
      const who = `#${d.no} (${cs.length > 1 ? "all" : COS[cs[0]]}) "${label}"`;
      /* 3. a restriction ("ערמונית רק אחרי כריתה מלאה") is never an advantage */
      if (tr.classList.contains("sub") && GOOD_ROWS.test(label)) row.forEach(x => { if (/(^|\s)רק\s/.test(x.t) && green(x)) bad.push(`${who} col ${x.k}: green on the restriction "${x.t.slice(0, 50)}"`); });
      /* 3. "אין" that a compared parallel shares is never green (no age reduction on both sides) */
      if (!tr.classList.contains("sub") && /הפחת|השתתפות|חריג|סייג/.test(label)) { const c0 = row.find(x => x.k === 0);
        if (c0 && c0.td.classList.contains("adv") && NONE(c0.t) && row.some(x => x.k > 0 && NONE(x.t))) bad.push(`${who}: green on "${c0.t.slice(0, 40)}" though a parallel has none too`); }
      /* the option to cancel is procedural: never green either way */
      if (tr.classList.contains("sub") && row.some(x => /(אפשרות|זכות) (ל)?ביטול/.test(x.t))) row.forEach(x => { if (green(x)) bad.push(`${who} col ${x.k}: green beside the cancellation option`); });
    });
  }
  /* #47 AIG Extra Care (d3.pdf) */
  const a = ORDER.find(x => x.no === 47);
  if (!a || a.num !== "AIG-EXTRACARE-2023.08") { bad.push("#47 is not AIG Extra Care"); return bad; }
  const A = q => (a.qa[q] && a.qa[q][1]) || "", P = q => a.qa[q] && a.qa[q][3];
  const list = A("critical_illness.full_event_list");
  diseases.forEach(n => { if (!list.includes(n)) bad.push(`#47 disease list: "${n}" missing (ch. ב' p.4-9, 48 items)`); });
  if (/כבד-לב/.test(list + A("base.covered_events"))) bad.push('#47: "כבד-לב" (§3 p.4 lists לב-ריאות)');
  if (/(^|[,:]\s*)טיפולי כלילי/.test(list)) bad.push('#47: "טיפולי כלילי" (§22 p.6-7 "צנתור כלילי טיפולי")');
  if (!/איבוד לדעת/.test(A("base.exclusions"))) bad.push('#47 exclusions: "איבוד לדעת" as printed (ch. ד\' §5 p.14)');
  if (a.qa["base.events_limit"][0] !== "FOUND" || !/180/.test(A("base.events_limit"))) bad.push("#47 events_limit: 180-day spacing and group limits (ch. ג' §1.2-1.3 p.10-11)");
  [["base.covered_scope", 10], ["base.cap_exists", 10], ["base.insurance_amount_details", 10], ["base.insurance_amount_exists", 10], ["base.limitations", 10],
   ["base.policy_term_renewal", 18], ["base.events_limit", 10]].forEach(([q, pg]) => { if (P(q) !== pg) bad.push(`#47 ${q}: cited p.${P(q)}, expected p.${pg}`); });
  const one = (co, test) => { if (!findOutcome(a, co)) { bad.push(`#47: no parallel at ${COS[co]}`); return; } view(a, [co], (label, row, tr) => { const c0 = row.find(x => x.k === 0), c1 = row.find(x => x.k === 1); if (c0 && c1) test(label, c0, c1, tr); }); };
  const sub = (co, rx, test) => one(co, (label, c0, c1, tr) => { if (tr.classList.contains("sub") && (rx.test(c0.t) || rx.test(c1.t))) test(label, c0, c1); });
  ["ayalon", "directinsurance", "migdal", "phoenix"].forEach(co => sub(co, /זאבת|לופוס/, (l, c0, c1) => {
    if (/^✗ אין/.test(c0.t)) bad.push(`#47 vs ${COS[co]} "${l}": AIG "✗ אין" on lupus (§13 p.5)`);
    if (co === "directinsurance" && green(c1)) bad.push(`#47 vs Direct "${l}": Direct green on lupus`); }));
  ["hachshara", "harel", "migdal", "phoenix"].forEach(co => sub(co, /התאבד|איבוד (ל)?דעת/, (l, c0, c1) => {
    [c0, c1].forEach(x => { if (/^✓ אין|^לא מפורט בנספח/.test(x.t)) bad.push(`#47 vs ${COS[co]} "${l}": "${x.t.slice(0, 25)}" on suicide`); }); }));
  sub("harel", /תום תקופת/, (l, c0, c1) => { if (/^✓ אין/.test(c1.t)) bad.push(`#47 vs Harel "${l}": "✓ אין" on after the end of the period (§8.10 p.5)`); });
  sub("hachshara", /סרטן (חוזר|שני)/, (l, c0, c1) => { if (/^✗ אין/.test(c1.t)) bad.push(`#47 vs Hachshara "${l}": "✗ אין" on recurrent cancer (§1.4, after 60 months)`); });
  sub("menorah", /צנתור|מקרה ביטוח מיוחד/, (l, c0, c1) => { if (/^✗ אין/.test(c0.t)) bad.push(`#47 vs Menorah "${l}": AIG "✗ אין" on catheterization (§22 p.6-7)`); if (green(c1)) bad.push(`#47 vs Menorah "${l}": Menorah green on catheterization`); });
  sub("clal", /ערמונית רק/, (l, c0, c1) => { if (green(c0)) bad.push(`#47 vs Clal "${l}": AIG green on the prostate restriction`); if (/^✗ אין/.test(c1.t)) bad.push(`#47 vs Clal "${l}": Clal "✗ אין" (§2.3.2 p.11 Gleason 6)`); });
  sub("hachshara", /ביטול/, (l, c0, c1) => { if (green(c0) || green(c1)) bad.push(`#47 vs Hachshara "${l}": green on the cancellation option`); });
  ["directinsurance", "menorah"].forEach(co => one(co, (l, c0) => { if (/הפחתת סכום/.test(l) && c0.td.classList.contains("adv")) bad.push(`#47 vs ${COS[co]} "${l}": AIG green on no age reduction (both have none)`); }));
  const all = sortCos(a, Object.keys(COS).filter(c => c !== a.coId && findOutcome(a, c)));
  view(a, all, (l, row) => { const c0 = row.find(x => x.k === 0); if (/הפחתת סכום/.test(l) && c0 && c0.td.classList.contains("adv")) bad.push(`#47 (all) "${l}": AIG green on no age reduction`);
    if (/^מספר אירועים וזמן ביניהם/.test(l) && c0 && /לא נמצא|הנספח לא מתייחס/.test(c0.t)) bad.push('#47 "מספר אירועים וזמן ביניהם": "לא נמצא בנספח"'); });
  return bad;
}
"""

def open_page(p, html: str):
    browser = p.chromium.launch()
    page = browser.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def route(r):
        u = r.request.url
        if "/api/review/" in u:
            return r.fulfill(status=200, content_type="application/json", body="{}")
        if u.startswith("http://review.test/"):
            return r.fulfill(status=200, content_type="text/html", body=html) if "?" in u or u == "http://review.test/" else r.fulfill(status=404, body="")
        return r.continue_()

    page.route("**/*", route)
    page.goto("http://review.test/?k=test&qa=1", wait_until="load")  # QA view (FIX_CLIENT_VIEW_PROMPT: client view is the default)
    page.wait_for_function("typeof DATA !== 'undefined'")
    return browser, page, errors


def check_pdfs(data: dict, pdf_dir: Path | None, site: str | None) -> list[str]:
    bad = []
    for d in data["docs"]:
        name = d["pdf"].split("/")[-1]
        if site:
            url = site.rstrip("/") + "/" + d["pdf"]
            try:
                with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=30) as r:
                    if r.status != 200 or "application/pdf" not in (r.headers.get("Content-Type") or ""):
                        bad.append(f"{url}: {r.status} {r.headers.get('Content-Type')}")
            except Exception as e:  # noqa: BLE001
                bad.append(f"{url}: {e}")
        n = None
        if pdf_dir and (pdf_dir / name).exists():
            n = fitz.open(pdf_dir / name).page_count
        elif not site:
            bad.append(f"{d['pdf']}: missing in {pdf_dir}")
        if n is not None and d.get("pg") not in (None, n):
            bad.append(f"{d['pdf']}: page count {n}, page data says {d.get('pg')}")
        n = n or d.get("pg")
        for q, a in d["qa"].items():
            if a[3] is not None and (not n or not 1 <= a[3] <= n):
                bad.append(f"{d['co']} {d['num']} {q}: page {a[3]} of {n}")
    return bad


def check_quote_pages(data: dict, pdf_dir: Path | None) -> list[str]:
    """Cited pages that do not hold the quote while another page clearly does (client QA 2026-12-23)."""
    if not pdf_dir:
        return []
    bad = []
    for d in data["docs"]:
        path = pdf_dir / d["pdf"].split("/")[-1]
        if not path.exists() or d.get("replacedPdf"):  # old automatic answers of a replaced PDF are hidden (CROSS_FIX_PROMPT.md 2026-12-30)
            continue
        texts = [p.get_text() for p in fitz.open(path)]
        for q, a in d["qa"].items():
            if a[0] == "FOUND" and a[2] and a[3] and 1 <= a[3] <= len(texts):
                new = moved_page(a[3], a[2], texts) or fact_page(a[3], a[1], a[2], texts, q)
                if new:
                    bad.append(f"{d['co']} {d['num']} {q}: quote on page {new}, cited {a[3]}")
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("page", nargs="?", type=Path, default=DEFAULT_PAGE)
    ap.add_argument("--pdf-dir", type=Path, default=DEFAULT_PDFS)
    ap.add_argument("--site", help="hosted page base URL: check the PDFs there (HEAD 200 application/pdf)")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    html = args.page.read_text(encoding="utf-8")
    data = json.loads(re.search(r"^const DATA = (.*);$", html, re.M).group(1))
    fails: dict[str, list[str]] = {}

    fails["1 PDFs and cited pages"] = check_pdfs(data, args.pdf_dir if args.pdf_dir.exists() else None, args.site)
    fails["9 cited page holds the quote"] = check_quote_pages(data, args.pdf_dir if args.pdf_dir.exists() else None)
    docs = data["docs"]
    by = lambda co, num: next(d for d in docs if d["co"] == co and d["num"] == num)  # noqa: E731
    m708, c4253 = by("מנורה", "708"), by("כלל", "4253")
    ded = m708["qa"]["base.deductible_exists"]
    fails["3 deductible"] = [x for x in [
        None if ded[1] and ded[1].startswith("אין") and (m708.get("qs") or {}).get("base.deductible_exists", {}).get("has") is False else f"Menorah 708 deductible: {ded[1][:80]!r}",
        None if c4253["qa"].get("surgeries.shaban_deductible_refund", [None])[0] == "FOUND" else "Clal 4253: no FOUND refund row",
        None if not re.search(r"החזר|שיפוי|ישפה", c4253["qa"]["base.deductible_exists"][1] or "") else "Clal 4253: the deductible row still holds the refund",
    ] if x]

    with sync_playwright() as p:
        browser, page, errors = open_page(p, html)
        fails["6 topic rows"] = page.evaluate(JS_ROWS)
        sym = page.evaluate(JS_SYMMETRY)
        fails[f"5 symmetry ({sym['pairs']} pairs)"] = sym["bad"]
        fails["4 coverage tier"] = page.evaluate(JS_TIERS)
        r = page.evaluate(JS_RENDER)
        fails["2 equal periods marked green"] = r["equalGreen"]
        fails["7 rejected without 'אין מקביל · מוצג הקרוב ביותר'"] = r["dropMissing"] + ([] if r["dropHeads"] else ["no rejected candidate rendered - check not exercised"])
        fails["8 partial 'no differences' / 'לא נבדק'"] = r["partialNoDiff"] + [f"'לא נבדק מול חברה זו' in {x}" for x in r["notChecked"]]
        fails["1 page links past the PDF"] = r["pageLinks"]
        fails["10 blank / unknown-green / payment / diff 'זהה'"] = r["round2"]
        fails["11 final QA (partial lists, client items)"] = r["final"] + page.evaluate(JS_FINAL)
        fails["12 PDF audit 2026-12-24 (cover items, exclusions, mortgage cap, consultation, citation)"] = page.evaluate(JS_AUDIT)
        fails["13 global guardrails 2026-12-24 (full-text mentions, nuclear≠war, no green on same / worse, fact page)"] = page.evaluate(JS_GUARD)
        ft = page.evaluate(JS_FULLTEXT, [SUBJECTS, pdf_subjects(data, args.pdf_dir if args.pdf_dir.exists() else None)])
        fails["14 normalized full-text matching 2026-12-25 (no false none, no green on a mention, full exclusions in points)"] = (
            ft["none"] + ft["green"] + ft["wholeGreen"] + ft["kalul"] + ft["pts"] + ft["empty"])
        fails["15 global guardrails 2026-12-25 (general terms, termination≠exclusion, units, no cap / tie / empty green, #7 / #40)"] = page.evaluate(JS_GUARD25)
        fails["16 verdict guardrails 2026-12-25 (synonyms, procedural never green, general terms, waiting gap, #4 / #17)"] = page.evaluate(JS_VERDICT26)
        fails["17 tier & synonym guardrails 2026-12-26 (SHABAN layer, bariatric / security-body synonyms, consultation cap, #21)"] = (
            tier_fields(data, args.pdf_dir if args.pdf_dir.exists() else None) + page.evaluate(JS_TIER26))
        fails["18 global guardrails 2026-12-27 (TOC citations, synonyms, restriction / shared none never green, #47)"] = (
            toc_citations(data, args.pdf_dir if args.pdf_dir.exists() else None) + page.evaluate(JS_GUARD27, [AIG47_DISEASES]))
        fails["page errors"] = r["errors"] + errors
        aig = next(d for d in docs if d["num"] == "AIG-SURGERY-IL-SHABAN-DEDUCTIBLE-2023.09")
        if aig["fpFull"].get("qualifying_period_days") != 90:
            fails["2 equal periods marked green"].append(f"AIG #45 qualifying_period_days = {aig['fpFull'].get('qualifying_period_days')}, expected 90")
        browser.close()

    n_bad = 0
    for k, v in fails.items():
        print(("FAIL " if v else "ok   ") + k + (f": {len(v)}" if v else ""))
        for x in (v if os.environ.get("ALL_FAILS") else v[:15]):
            print("       " + x)
        n_bad += len(v)
    print("ALL PASS" if not n_bad else f"{n_bad} failures")
    return 1 if n_bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
