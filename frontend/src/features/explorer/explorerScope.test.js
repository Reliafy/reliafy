import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";

// The Explorer's parts share the page's names through `scope` (index.js says how). Nothing checks
// a name read from a plain object, so this does: every name a part reads was added by a part that
// runs before it, and every scope.name read later in a handler is one a part adds.
const DIR = new URL("./", import.meta.url);
const page = readFileSync(new URL("../../views/AssetExplorer.jsx", import.meta.url), "utf8");
const names = (text) => text.split(",").map((s) => s.trim()).filter(Boolean);

// The parts, in the order the page runs them, and the props it starts scope with.
const order = [...page.matchAll(/^ {2}(?:return )?(\w+)\(scope\);$/gm)].map((m) => m[1]);
const props = names(page.match(/const scope = \{([^}]*)\};/)[1]);

const parts = new Map();
for (const f of readdirSync(DIR).filter((x) => /\.jsx?$/.test(x) && !x.endsWith(".test.js"))) {
  const src = readFileSync(new URL(f, DIR), "utf8");
  for (const m of src.matchAll(/^export function (\w+)\(scope\) \{\n([\s\S]*?)\n\}\n/gm)) {
    const body = m[2];
    const reads = body.match(/^ {2}const \{([^}]*)\} = scope;\n/);
    const gives = [
      ...[...body.matchAll(/Object\.assign\(scope, \{([^}]*)\}\);/g)].flatMap((g) => names(g[1])),
      ...[...body.matchAll(/^ {2}scope\.(\w+) = \1;$/gm)].map((g) => g[1]),
    ];
    const later = [...body.matchAll(/(?<![.\w])scope\.(\w+)\b(?! = )/g)].map((g) => g[1]);
    parts.set(m[1], { file: f, reads: reads ? names(reads[1]) : [], gives, later });
  }
}

test("the page runs every part once, and index.js exports each", () => {
  assert.deepEqual([...order].sort(), [...parts.keys()].sort());
  assert.equal(new Set(order).size, order.length);
  const index = readFileSync(new URL("index.js", DIR), "utf8");
  for (const name of order) assert.match(index, new RegExp(`\\b${name}\\b`), name);
});

test("a part calls hooks exactly when its name starts with use", () => {
  for (const [name, p] of parts) {
    const src = readFileSync(new URL(p.file, DIR), "utf8");
    const body = src.slice(src.indexOf(`export function ${name}(scope) {`)).split(/\n\}\n/)[0];
    const hooks = /^ {2}(?:const [^=\n]+ = )?use[A-Z]\w*\(/m.test(body);
    assert.equal(hooks, /^use[A-Z]/.test(name), `${name} (${p.file})`);
  }
});

test("every name a part reads from scope was added by a part that runs before it", () => {
  const have = new Set(props);
  for (const name of order) {
    const p = parts.get(name);
    for (const n of p.reads) assert.ok(have.has(n), `${name} (${p.file}) reads ${n} before any part adds it`);
    for (const n of p.gives) {
      assert.ok(!have.has(n), `${name} (${p.file}) adds ${n}, which scope has already`);
      have.add(n);
    }
  }
});

test("every scope.name read after the render is one a part adds", () => {
  const all = new Set([...props, ...[...parts.values()].flatMap((p) => p.gives)]);
  for (const [name, p] of parts) for (const n of p.later) assert.ok(all.has(n), `${name} (${p.file}) reads scope.${n}, which no part adds`);
});
