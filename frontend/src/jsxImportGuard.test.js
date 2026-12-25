// Every component drawn in JSX must be imported or declared in its file.
// ESLint's no-undef doesn't see JSX names without the React plugin, and a
// missing import only shows as a crash when the screen opens (TreeSheetPane's
// and FleetItemsImport's CardHeader, December 2026). The check: each <Name …>
// or <Name.Part …> must appear in the file somewhere other than a JSX tag
// (an import, a declaration, a parameter). It ignores comments.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";

const SRC = new URL(".", import.meta.url).pathname;

function files(dir) {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) return files(p);
    return /\.jsx$/.test(name) ? [p] : [];
  });
}

function stripComments(src) {
  return src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`])\/\/.*$/gm, "$1");
}

test("every JSX component is imported or declared in its file", () => {
  const missing = [];
  for (const file of files(SRC)) {
    const src = stripComments(readFileSync(file, "utf8"));
    const names = new Set([...src.matchAll(/<\/?([A-Z][A-Za-z0-9_]*)[\s.>/]/g)].map((m) => m[1]));
    const rest = src.replace(/<\/?[A-Z][A-Za-z0-9_]*(?=[\s.>/])/g, "");
    for (const name of names) {
      if (!new RegExp(`\\b${name}\\b`).test(rest)) missing.push(`${relative(SRC, file)}: <${name}>`);
    }
  }
  assert.deepEqual(missing, [], `Drawn but never imported or declared:\n${missing.join("\n")}`);
});
