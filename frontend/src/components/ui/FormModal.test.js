// FormModal (docs/design-system/components/FormModal.md): Cancel then the submit,
// primary last; a greyed submit says why (`missing`) in the footer, never only
// as a tooltip; while a request runs the submit says `pendingLabel`, both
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
            export default function Modal({ title, locked, footer, className, children }) {
              return jsxs("div", { role: "dialog", "data-locked": locked ? "yes" : "no", "data-class": className || "", children: [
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

test("Cancel can say what it keeps, where the submit itself cancels something", async () => {
  const { render } = await load();
  const html = render({ ...base, submitLabel: "Cancel work order", cancelLabel: "Keep it" });
  assert.match(html, /<button type="button" class="secondary">Keep it<\/button>/);
  assert.doesNotMatch(html, />Cancel</);
});

test("a greyed submit says why beside the buttons, not only in a tooltip", async () => {
  const { render } = await load();
  const html = render({ ...base, canSubmit: false, missing: "Give the product a name to create it." });
  // The note is the greyed button's accessible description (aria-describedby names its id).
  const id = html.match(/<span id="([^"]+)" class="text-muted sm" role="status">Give the product a name to create it\.<\/span>/)?.[1];
  assert.ok(id, html);
  assert.ok(html.includes(`<button type="button" disabled="" aria-describedby="${id}">Create</button>`), html);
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

test("a step dialog: Back sits between Cancel and the submit; a note says what the submit will do", async () => {
  const { render } = await load();
  const html = render({ ...base, submitLabel: "Add", onBack() {}, note: "Adds 3 failure modes." });
  const foot = html.slice(html.indexOf('class="modal-foot"'));
  assert.ok(foot.indexOf(">Cancel<") < foot.indexOf(">Back<") && foot.indexOf(">Back<") < foot.indexOf(">Add<"), foot);
  assert.match(foot, /<button type="button" class="secondary">Back<\/button>/);
  assert.match(foot, /<span class="text-muted sm" role="status">Adds 3 failure modes\.<\/span>/);
  // Greyed: the reason it's greyed takes the note's place.
  const greyed = render({ ...base, canSubmit: false, missing: "Map Task to go on.", note: "Adds 3 failure modes." });
  assert.match(greyed, /role="status">Map Task to go on\.<\/span>/);
  // No Back unless asked; Back can be named.
  assert.doesNotMatch(render(base), />Back</);
  assert.match(render({ ...base, onBack() {}, backLabel: "Choose another file" }), />Choose another file</);
});

test("className reaches the Modal (its width)", async () => {
  const { readFileSync } = await import("node:fs");
  const src = readFileSync(new URL("./FormModal.jsx", import.meta.url), "utf8");
  assert.match(src, /className=\{className\}/);
  assert.match(src, /submitOnEnter \?/);
});

test("`start` puts one quieter action at the footer's start, before Cancel and the submit; `className` reaches the Modal", async () => {
  const { createElement: h } = await import("react");
  const { render } = await load();
  const html = render({ ...base, className: "rbd-phases-modal", start: h("button", { type: "button", className: "secondary danger sm" }, "Remove the phases") });
  assert.match(html, /data-class="rbd-phases-modal"/);
  const foot = html.slice(html.indexOf('class="modal-foot"'));
  assert.ok(foot.indexOf(">Remove the phases<") < foot.indexOf(">Cancel<") && foot.indexOf(">Cancel<") < foot.indexOf(">Create<"), foot);
  // Given as ({busy}) => …, it's told whether the request is running.
  assert.match(render({ ...base, start: ({ busy }) => h("button", { type: "button", disabled: busy }, "Remove") }), /<button type="button">Remove<\/button>/);
});

// useSendOnce with React's hooks stubbed: state is kept in plain variables.
async function loadSend() {
  const out = await build({
    stdin: {
      contents: `
        import { useSendOnce } from "./useSendOnce.js";
        export const make = (onSubmit, canSubmit) => {
          const state = []; let i = 0;
          globalThis.__hooks = { state, next: () => i++ };
          const hook = () => { i = 0; return useSendOnce(onSubmit, canSubmit); };
          return { hook, state };
        };
      `,
      resolveDir: HERE, loader: "js",
    },
    bundle: true, write: false, format: "esm", platform: "node", logLevel: "silent",
    plugins: [{
      name: "stub-react",
      setup(b) {
        b.onResolve({ filter: /^react$/ }, () => ({ path: "react", namespace: "stub" }));
        b.onLoad({ filter: /.*/, namespace: "stub" }, () => ({
          contents: `
            export function useState(init) {
              const { state, next } = globalThis.__hooks; const k = next();
              if (!(k in state)) state[k] = { v: init, log: [] };
              const cell = state[k];
              return [cell.v, (v) => { cell.v = v; cell.log.push(v); }];
            }
            const refs = new Map();
            export function useRef(init) { const k = "r" + globalThis.__hooks.next(); if (!refs.has(k)) refs.set(k, { current: init }); return refs.get(k); }`,
          loader: "js",
        }));
      },
    }],
  });
  const cache = join(HERE, "../../../node_modules/.cache");
  mkdirSync(cache, { recursive: true });
  const dir = mkdtempSync(join(cache, "sendonce-"));
  const file = join(dir, "bundle.mjs");
  writeFileSync(file, out.outputFiles[0].text);
  try {
    return await import(file);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

test("a synchronous submit (edits in place) is done at once: never busy, a throw still shows", async () => {
  const { make } = await loadSend();
  let calls = 0;
  const sync = make(() => { calls += 1; }, true);
  await sync.hook().submit();
  assert.equal(calls, 1);
  assert.deepEqual(sync.state[0].log, [], "busy never set");
  const throws = make(() => { throw new Error("k can't exceed the number of units."); }, true);
  await throws.hook().submit();
  assert.equal(throws.state[1].v, "k can't exceed the number of units.");
  assert.deepEqual(throws.state[0].log, []);
});

test("an async submit is busy while it runs, then gives the button back", async () => {
  const { make } = await loadSend();
  let release;
  const s = make(() => new Promise((r) => { release = r; }), true);
  const p = s.hook().submit();
  assert.equal(s.state[0].v, true, "busy while in flight");
  await s.hook().submit(); // a second click sends nothing more
  release();
  await p;
  assert.deepEqual(s.state[0].log, [true, false]);
  const refused = make(async () => { throw new Error("That name is taken."); }, true);
  await refused.hook().submit();
  assert.equal(refused.state[1].v, "That name is taken.");
});

test("what a submit resolves to, a function, runs once it's saved, and not when it's refused or sent for approval", async () => {
  const { make } = await loadSend();
  const said = [];
  const saved = make(async () => () => said.push("Saved"), true);
  await saved.hook().submit();
  assert.deepEqual(said, ["Saved"]);
  const refused = make(async () => { throw new Error("Sent for approval. Nothing has been changed yet."); }, true);
  await refused.hook().submit();
  assert.deepEqual(said, ["Saved"]);
});

test("the fields can be drawn from the send's state (to grey them while it saves)", async () => {
  const { render } = await load();
  let seen = null;
  const html = render(base, ({ busy }) => { seen = busy; return "fields while idle"; });
  assert.equal(seen, false);
  assert.match(html, /<div class="rcm-form">fields while idle<\/div>/);
});

test("a save refused at the plan's limit says so in the one error place, with the upgrade link", async () => {
  const { readFileSync } = await import("node:fs");
  const src = readFileSync(new URL("./FormModal.jsx", import.meta.url), "utf8");
  assert.match(src, /error && \(isCapRefusal\(failure\)[\s\S]*<ProPrompt role="alert"[\s\S]*<Callout tone="danger"/);
  const once = readFileSync(new URL("./useSendOnce.js", import.meta.url), "utf8");
  assert.match(once, /return \{ busy, error, failure, submit \}/);
});
