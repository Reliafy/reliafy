// ---- The swatch guard (design system: Swatch and Legend) ----------------------------
// A colour key (the dot, square, bar or line tying words to a chart's or diagram's
// colour) is the shared `Swatch`, and a key outside a chart is `Legend`
// (docs/design-system/components/Swatch.md). This fails, naming the file:
//   - when a component or stylesheet uses a retired swatch or legend class again;
//   - when a stylesheet defines a new class ending in -dot, -dots or -swatch that
//     isn't on the list below of things that aren't colour keys (each with why).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL("..", import.meta.url)).replace(/\/$/, "");

export const RETIRED = [
  "combo-dot", "cr-dot", "rl-dot", "rec-dot", "chip-dot", "dm-dot", "fm-swatch", "sg-swatch",
  "fm-key", "fm-key-note", "op-key", "op-legend", "op-specific-key", "op-background-key",
  "dm-key", "dm-key-node", "dm-key-line", "dm-key-dash", "dm-key-warn",
];

// Classes named *-dot(s) that aren't colour keys.
const NOT_KEYS = {
  "chat-tool-dot": "a tool call's live status (pulses while running), coloured by its row's state",
  "rbd-save-dot": "the RBD's save status on a phone, coloured by the status text and pulsing while saving",
  "hp-dot": "a data point drawn in the home page's SVG illustration",
  "viz-dot": "a data point drawn in the landing page's SVG illustrations",
  "blog-dot": "the · between a post's date and reading time",
  "ft-row-dots": "the ⋯ menu button on a fault-tree row",
};

function files(dir, ext, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = `${dir}/${entry.name}`;
    if (entry.isDirectory()) { if (entry.name !== "node_modules") files(p, ext, out); }
    else if (entry.name.endsWith(ext) && !entry.name.includes(".test.")) out.push(p);
  }
  return out;
}
const rel = (p) => p.slice(SRC.length + 1);
const word = (c) => new RegExp(`(?<![\\w-])${c}(?![\\w-])`);

test("no component uses a retired swatch or legend class", () => {
  const over = [];
  for (const f of [...files(SRC, ".jsx"), ...files(SRC, ".js")]) {
    const text = readFileSync(f, "utf8");
    const got = RETIRED.filter((c) => word(c).test(text));
    if (got.length) over.push(`${rel(f)}: ${got.join(", ")}`);
  }
  assert.deepEqual(over, [], "use Swatch / Legend from components/ui: docs/design-system/components/Swatch.md");
});

test("no stylesheet defines a retired class or a new colour-key class", () => {
  const over = [];
  for (const f of files(SRC, ".css")) {
    if (rel(f) === "components/ui/Swatch.css") continue;
    const css = readFileSync(f, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    const names = new Set([...css.matchAll(/\.([a-z][\w-]*)/g)].map((m) => m[1]));
    const bad = [...names].filter((n) => RETIRED.includes(n) || (/-(dot|dots|swatch)$/.test(n) && !NOT_KEYS[n]));
    if (bad.length) over.push(`${rel(f)}: ${bad.join(", ")}`);
  }
  assert.deepEqual(over, [], "a colour key is Swatch (a legend is Legend): docs/design-system/components/Swatch.md");
});
