// FormModal (docs/design-system/components/FormModal.md): Cancel then the submit,
// primary last; a greyed submit says why (`missing`) in the footer and as the
// button's tooltip; while a request runs the submit says `pendingLabel`, both
// buttons wait and the dialog is locked; a refusal shows once, as a danger
// Callout (role="alert") under the form. Rendered with react-dom/server, the
// Modal stubbed (it portals) to a plain box that shows its props.
import test from "node:test";
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";
import { formModalFooter } from "./formModalFooter.js";
import { sendErrorText } from "./useSendOnce.js";

const HERE = fileURLToPath(new URL(".", import.meta.url));

async function load() {
  const out = await build({
    stdin: {
      contents: `
        import { createElement as h } from "react";
        import { renderToStaticMarkup } from "react-dom/server";
        import FormModal from "./FormModal.jsx";
        export const render = (props, kids = null) => renderToStaticMarkup(h(FormModal, props, kids));
      `,
      resolveDir: HERE, loader: "jsx",
    },
    bundle: true, write: false, format: "esm", platform: "node", jsx: "automatic",
    loader: { ".css": "empty" }, logLevel: "silent",
    external: ["react", "react-dom", "react-dom/*"],
    plugins: [{
      name: "stub-modal",
      setup(b) {
        b.onResolve({ filter: /\/Modal\.jsx$/ }, () => ({ path: "Modal", namespace: "stub" }));
        b.onLoad({ filter: /.*/, namespace: "stub" }, () => ({
          contents: `import { jsx, jsxs } from "react/jsx-runtime";
            export default function Modal({ title, locked, footer, children }) {
              return jsxs("div", { role: "dialog", "data-locked": locked ? "yes" : "no", children: [
                jsx("h3", { children: title }), jsx("div", { className: "modal-body", children }),
                jsx("div", { className: "modal-foot", children: footer })] });
            }`,
          loader: "js",
        }));
      },
    }],
  });
  const cache = join(HERE, "../../../node_modules/.cache");
  mkdirSync(cache, { recursive: true });
  const dir = mkdtempSync(join(cache, "formmodal-"));
  const file = join(dir, "bundle.mjs");
  writeFileSync(file, out.outputFiles[0].text);
  try {
    return await import(file);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

const base = { title: "New product", submitLabel: "Create", onClose() {}, onSubmit: async () => {} };

test("Cancel first, the submit last (primary), the form inside, no error yet", async () => {
  const { render } = await load();
  const html = render(base, "<fields>");
  const foot = html.slice(html.indexOf('class="modal-foot"'));
  assert.ok(foot.indexOf(">Cancel<") < foot.indexOf(">Create<"), foot);
  assert.match(foot, /<button type="button" class="secondary"[^>]*>Cancel<\/button>/);
  assert.match(foot, /<button type="button"(?! class)[^>]*>Create<\/button>/, "the submit is the primary button");
  assert.match(html, /class="rcm-form"/);
  assert.doesNotMatch(html, /role="alert"/);
  assert.match(html, /data-locked="no"/);
});

test("a greyed submit says why, beside the buttons and as its tooltip", async () => {
  const { render } = await load();
  const html = render({ ...base, canSubmit: false, missing: "Give the product a name to create it." });
  assert.match(html, /<span class="text-muted sm" role="status">Give the product a name to create it\.<\/span>/);
  assert.match(html, /<button type="button" disabled="" title="Give the product a name to create it\.">Create<\/button>/);
  // Ready: the note is empty and the button has no tooltip.
  const ready = render({ ...base, canSubmit: true, missing: "Give the product a name to create it." });
  assert.match(ready, /<span class="text-muted sm" role="status"><\/span>/);
  assert.doesNotMatch(ready, /title=/);
});

test("danger makes the submit the danger button", async () => {
  const { render } = await load();
  assert.match(render({ ...base, danger: true, submitLabel: "Retire" }), /class="secondary danger"[^>]*>Retire</);
});

test("the footer's state: busy greys both buttons, and a reason shows only when greyed and idle", () => {
  assert.deepEqual(formModalFooter({ busy: true, canSubmit: true }), { why: null, submitDisabled: true, cancelDisabled: true, showNote: false });
  assert.equal(formModalFooter({ busy: true, canSubmit: false, missing: "x" }).why, null);
  assert.equal(formModalFooter({ busy: false, canSubmit: false, missing: "Name it." }).why, "Name it.");
  assert.equal(formModalFooter({ canSubmit: false }).why, null);
  assert.equal(formModalFooter({ canSubmit: true, missing: "Name it." }).showNote, true);
});

test("a refusal is said in the server's words, or what to do with no answer", () => {
  assert.equal(sendErrorText(new Error("That name is taken.")), "That name is taken.");
  for (const m of ["Failed to fetch", "NetworkError when attempting to fetch resource.", "Load failed", ""]) {
    assert.equal(sendErrorText(new Error(m)), "Couldn't save. Check your connection and try again.");
  }
});

test("FormModal shows its error once, as a danger Callout under the form, and locks while busy", async () => {
  const { readFileSync } = await import("node:fs");
  const src = readFileSync(new URL("./FormModal.jsx", import.meta.url), "utf8");
  assert.match(src, /locked=\{busy\}/);
  assert.equal((src.match(/<Callout tone="danger"/g) || []).length, 1);
  assert.ok(src.indexOf('className="rcm-form"') < src.indexOf('<Callout tone="danger"'), "the error sits under the form, above the footer");
  assert.match(src, /busy \? pendingLabel : submitLabel/);
});
