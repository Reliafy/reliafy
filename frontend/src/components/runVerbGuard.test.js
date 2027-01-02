// ---- The run-verb guard (design system: ToolPage.md) ------------------------------------
// One verb runs a calculation, everywhere: "Calculate" ("Calculating…" while it runs,
// "Calculate again" once the inputs changed), from ToolPage.jsx's RunButton or runLabel.
// This counts, per file, a string or JSX text that starts with one of the older verbs
// ("Compute", "Computing", "Work it out", "Work out", "Working it out", "Recalculate") and
// fails when a file has more than runVerbGuard.baseline.json allows. A descriptive wait
// line ("Working out the forecast…") is fine: it says what, not the button's verb. The
// counts may only shrink: lower the baseline when you take one out.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL("..", import.meta.url)).replace(/\/$/, "");
const BASELINE = JSON.parse(readFileSync(new URL("./runVerbGuard.baseline.json", import.meta.url), "utf8"));

function files(dir, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = `${dir}/${entry.name}`;
    if (entry.isDirectory()) { if (entry.name !== "node_modules" && entry.name !== "content") files(p, out); }
    else if (/\.jsx?$/.test(entry.name) && !entry.name.includes(".test.")) out.push(p);
  }
  return out;
}
const rel = (p) => p.slice(SRC.length + 1);

const OLD = /(["'`>])\s*(Compute|Computing|Work it out|Work out|Working it out|Recalculate)\b/g;

// The older verbs in a file's strings and JSX text, comments left out.
export function oldVerbs(text) {
  const code = text.replace(/\/\*[\s\S]*?\*\//g, "").split("\n").filter((l) => !/^\s*\/\//.test(l)).join("\n");
  return [...code.matchAll(OLD)].map((m) => m[2]);
}

test("oldVerbs finds a button's verb, not a wait line or a comment", () => {
  assert.deepEqual(oldVerbs('<button>{busy ? "Computing…" : "Compute"}</button>'), ["Computing", "Compute"]);
  assert.deepEqual(oldVerbs("<button>Work it out</button>"), ["Work it out"]);
  assert.deepEqual(oldVerbs('<p>Working out the forecast…</p>'), []);
  assert.deepEqual(oldVerbs('// press "Compute" to update'), []);
  assert.deepEqual(oldVerbs('<RunButton busy={busy} />'), []);
});

test("no file gains a run verb other than Calculate", () => {
  const over = [];
  for (const f of files(SRC)) {
    const n = oldVerbs(readFileSync(f, "utf8")).length;
    const allowed = BASELINE[rel(f)] || 0;
    if (n > allowed) over.push(`${rel(f)}: ${n} (allowed ${allowed})`);
  }
  assert.deepEqual(over, [], "Use RunButton or runLabel (components/ToolPage.jsx): the verb is Calculate.");
});
