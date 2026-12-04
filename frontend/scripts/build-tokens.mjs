// tokens.css from the design system's tokens.json (docs/design-system).
//   node scripts/build-tokens.mjs           # from frontend/: writes src/tokens.css
// tokensSync.test.js checks the file matches, so a value is only ever
// changed in tokens.json.
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

export const TOKENS_JSON = fileURLToPath(new URL("../../docs/design-system/tokens.json", import.meta.url));
export const TOKENS_CSS = fileURLToPath(new URL("../src/tokens.css", import.meta.url));

const HEADER = `/* Reliafy design tokens (design system v2).
   Generated from docs/design-system/tokens.json by \`npm run tokens\`:
   change a value there, never here (tokensSync.test.js checks).
   - Ramps (neutral, blue, green, amber, red, teal, violet, pink; 50–950): the
     raw colours. Step N has the same lightness in every hue: 600 is the first
     text-safe step, 500 the first with 3:1, 700 coloured text on its own tint.
   - Roles (bg-*, border*, text*, accent*, success*, warning*, danger*, cat-*,
     chart-*): what rules use. Light is the default; [data-theme="dark"]
     remaps the roles onto the same ramps.
   - fs-N always goes with lh-N; space-N is N x 4px; one control height per size.
   - duration-* and ease-* (motion): every transition and animation names one.
   - .type-<style> (type.groups): the README's named type styles, one class each,
     built from the fs/lh/weight tokens. */`;

const ref = (v) => {
  const m = /^\{(.+)\}$/.exec(v);
  return m ? `var(--${m[1]})` : v;
};

export function tokensCss(tokens) {
  const themes = tokens.color.themes.map((t) => t.id);
  const valueIn = (t, theme, i) => (typeof t.value === "string" ? (i === 0 ? t.value : null) : t.value[theme] ?? null);
  const out = [HEADER];
  themes.forEach((theme, i) => {
    out.push(`${i === 0 ? ":root, " : ""}[data-theme="${theme}"] {`);
    for (const family of ["color", "shadow"]) {
      for (const t of tokens[family].tokens) {
        const v = valueIn(t, theme, i);
        if (v != null) out.push(`  --${t.name}: ${ref(v)};`);
      }
    }
    out.push("}");
  });
  out.push(":root {");
  for (const family of ["spacing", "radius", "zIndex", "size", "motion", "fontSize", "lineHeight", "fontWeight"]) {
    for (const t of tokens[family]?.tokens || []) out.push(`  --${t.name}: ${t.value};`);
  }
  for (const [key, stack] of Object.entries(tokens.type.families)) out.push(`  --font-${key}: ${stack};`);
  out.push("}");
  out.push(...typeStyleCss(tokens));
  return out.join("\n") + "\n";
}

// One class per named type style: size, its line height, weight, tracking and family,
// each from a token (a size with no token is an error, so the scale stays eight sizes).
function typeStyleCss(tokens) {
  const byValue = (family, value) => tokens[family].tokens.find((t) => t.value === String(value));
  const out = [];
  for (const group of tokens.type.groups) {
    for (const s of group.styles) {
      const fs = byValue("fontSize", s.fontSize);
      if (!fs) throw new Error(`type style ${s.name}: ${s.fontSize} is not on the type scale`);
      const n = fs.name.slice(3);
      const lh = tokens.lineHeight.tokens.find((t) => t.name === `lh-${n}`);
      if (!lh || lh.value !== s.lineHeight) throw new Error(`type style ${s.name}: ${s.fontSize} goes with lh-${n} (${lh?.value}), not ${s.lineHeight}`);
      const w = byValue("fontWeight", s.fontWeight);
      const decls = [`font-size: var(--fs-${n})`, `line-height: var(--lh-${n})`, `font-weight: ${w ? `var(--${w.name})` : s.fontWeight}`];
      if (s.letterSpacing) decls.push(`letter-spacing: ${s.letterSpacing}`);
      if (s.family) decls.push(`font-family: var(--font-${s.family})`, "font-variant-numeric: tabular-nums");
      out.push(`.type-${s.name} { ${decls.join("; ")}; }`);
    }
  }
  return out;
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  writeFileSync(TOKENS_CSS, tokensCss(JSON.parse(readFileSync(TOKENS_JSON, "utf8"))));
  console.log(`wrote ${TOKENS_CSS}`);
}
