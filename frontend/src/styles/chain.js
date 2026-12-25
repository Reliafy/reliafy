// The app's shared stylesheet as one text, for the tests that look for a rule
// in it. index.css is only the ordered list of @imports (the order is the
// cascade); the rules are in the files beside this one. This reads them in
// that order, so the text is what index.css held before it was split.
import { readFileSync } from "node:fs";

const INDEX = new URL("../index.css", import.meta.url);

/** The files index.css imports from styles/, in its order: ["base.css", …]. */
export function styleFiles() {
  const index = readFileSync(INDEX, "utf8");
  return [...index.matchAll(/^@import "\.\/styles\/([\w-]+\.css)";$/gm)].map((m) => m[1]);
}

/** Every rule of the shared stylesheet, in cascade order. */
export function readStyles() {
  return styleFiles().map((f) => readFileSync(new URL(`./${f}`, import.meta.url), "utf8")).join("");
}
