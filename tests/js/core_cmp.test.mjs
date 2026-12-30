// Unit tests for coreCmp (CROSS_FIX_PROMPT.md 2026-12-30 §7). The function is taken from the page itself, not copied.
// Run: node tests/js/core_cmp.test.mjs [frontend/public/review.html]
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";

const page = readFileSync(process.argv[2] || new URL("../../frontend/public/review.html", import.meta.url), "utf8");
const start = page.indexOf("const ymMonths = ");
const end = page.indexOf("const profileLink = d =>");
assert.ok(start > 0 && end > start, "coreCmp not found in the page");
const coreCmp = new Function(page.slice(start, end) + "\nreturn coreCmp;")();

const high = { num: true, dir: "high" }, low = { num: true, dir: "low" };
const c = (n, ils = true, b = "y3|out") => ({ n, b, ...(ils ? { ils: true } : {}) });
const cases = [
  ["1500 (2023-08) vs 1300 (2022-06) -> a", coreCmp(high, c(1500), c(1300), "2023-08", "2022-06"), "a"],
  ["1500 (2023-08) vs 1450 (2022-08) -> idx", coreCmp(high, c(1500), c(1450), "2023-08", "2022-08"), "idx"],
  ["1310 (2022-06) vs 1300 (2023-08) -> a", coreCmp(high, c(1310), c(1300), "2022-06", "2023-08"), "a"],
  ["missing idx -> idx", coreCmp(high, c(1500), c(1300), "2023-08", null), "idx"],
  ["missing idx, other side -> idx", coreCmp(high, c(1500), c(1300), null, "2022-06"), "idx"],
  ["no ils: unchanged (high)", coreCmp(high, c(1500, false), c(1450, false), "2023-08", "2022-08"), "a"],
  ["no ils: unchanged, idx missing", coreCmp(high, c(1500, false), c(1300, false)), "a"],
  ["no ils: unchanged (low)", coreCmp(low, c(12, false, "m"), c(24, false, "m")), "a"],
  ["one side ils only: unchanged", coreCmp(high, c(1500), c(1450, false), "2023-08", "2022-08"), "a"],
  ["tie stays tie", coreCmp(high, c(1500), c(1500), null, null), "tie"],
  ["different basis stays basis", coreCmp(high, c(1500), c(1300, true, "other"), "2023-08", "2022-06"), "basis"],
  ["b side bigger, b better unless gap small", coreCmp(high, c(1300), c(1500), "2022-06", "2023-08"), "b"],
];
let fail = 0;
for (const [name, got, want] of cases) {
  if (got === want) console.log("ok  ", name);
  else { fail++; console.log("FAIL", name, "got", got, "want", want); }
}
if (fail) { console.log(fail, "failed"); process.exit(1); }
console.log(cases.length, "passed");
