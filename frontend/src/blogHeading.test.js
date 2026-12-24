// A post's heading is a <header>, and library.css lays every <header> out as a
// row. blog.css has to undo that, or a short title sits at the right-hand edge
// instead of under its date (What's new posts, Terms, Privacy).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const css = (name) => readFileSync(new URL(`./styles/${name}`, import.meta.url), "utf8");

test("a post's title goes under its date, not beside it", () => {
  assert.match(css("library.css"), /^header \{[^}]*display: flex;/m);
  assert.match(css("blog.css"), /^\.blog-article-head \{[^}]*display: block;/m);
});
