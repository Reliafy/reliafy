// ---- The modal guard (design system role 11) ----------------------------------
// Every form in a dialog is <FormModal> (components/ui/FormModal.jsx): Cancel and
// the submit, primary last; "Saving…" while it runs; `locked` meanwhile; one
// error place; `missing` for a greyed submit. A confirmation is useConfirm()
// (components/ConfirmProvider.jsx), never a dialog or an inline "Remove? Yes/No"
// of its own (docs/design-system/components/Modal.md, FormModal.md).
//
// This fails, naming the file:
//   - when FormModal is imported from anywhere but components/ui/FormModal.jsx,
//     or a second FormModal is defined;
//   - on the retired inline confirms `maint-confirm` and `rw-pdf-confirm`, in a
//     component or a stylesheet;
//   - on a new private delete dialog: a component named Delete…Modal/Dialog or
//     Remove…Modal/Dialog, or a <Modal>/<FormModal> whose title starts "Delete"
//     or "Remove" (DELETE_FORMS lists the few that are real forms, with why);
//   - on a FormModal that can be greyed (`canSubmit`) and never says why (no
//     `missing`): the person is left guessing which box is wrong (SAYS_ITSELF
//     lists the ones whose own line says it, with where);
//   - on a component that hand-rolls a form in a <Modal>, past
//     modalGuard.baseline.json (which may only shrink).
//
// How a hand-rolled form is found. Each file is cut into its top-level
// components (a line starting `function X`, `export function X`, `export
// default function X` or `const X = (`…), so a picker in one component and a
// save button in another don't add up. A component hand-rolls a form when all
// three are in it:
//   1. it draws a <Modal> (the shared one);
//   2. it keeps its own in-flight state: a useState named busy, saving,
//      submitting, sending, deleting, creating, working, importing, uploading,
//      adding, applying, removing, running, posting, signing, (re)fitting,
//      publishing or exporting (is… too), it calls useSendOnce itself, or it
//      passes the Modal `locked={…}` from a flag of its own;
//   3. it has its own error line or footer: an error state (setError /
//      setFailed / setProblem), a danger Callout, an InlineError, a role="alert",
//      or the Modal's `footer=`;
// or, with no request of its own (a block dialog that edits the diagram in
// place), it draws a <Modal> with its own `footer=` buttons round form fields
// (Field, TextInput, Select, QuantityInput, a raw input, or a component named
// …Field, …Input, …Picker, …Rows or …Calculator).
// A dialog that only shows or picks (a viewer, GlobalSearch, a record picker)
// has no in-flight state of its own and isn't counted. One that does but still
// isn't a form goes in the baseline's "notForms" with its reason.
// The baseline counts the components left per file, grouped by stage 2's areas.
// When a file drops below its count, lower it:
//   UPDATE_MODAL_BASELINE=1 node --test src/components/modalGuard.test.js
// rewrites the counts (review the diff: they must only go down).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL("..", import.meta.url)).replace(/\/$/, "");
const BASELINE_URL = new URL("./modalGuard.baseline.json", import.meta.url);
const BASELINE = JSON.parse(readFileSync(BASELINE_URL, "utf8"));

const FORM_MODAL = "components/ui/FormModal.jsx";
const MODAL = "components/Modal.jsx";

// Delete/Remove dialogs that are real forms (fields to fill in), not confirms.
export const DELETE_FORMS = {
  "views/MaintenancePosition.jsx#RemoveModal": "Taking the fitted item out: the date it came out, why, and the failure mode. A form, not a confirm.",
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

// The file's top-level components: [{name, text}].
const TOP = /^(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function\s+(\w+)|const\s+(\w+)\s*=\s*(?:\(|async\b|function\b|memo\(|forwardRef\())/;
export function components(text) {
  const out = [];
  let cur = { name: "(top)", lines: [] };
  for (const line of text.split("\n")) {
    const m = TOP.exec(line);
    if (m) {
      out.push(cur);
      cur = { name: m[1] || m[2], lines: [] };
    }
    cur.lines.push(line);
  }
  out.push(cur);
  return out.map((c) => ({ name: c.name, text: c.lines.join("\n") })).filter((c) => c.text.trim());
}

const DRAWS_MODAL = /<Modal\b/;
const BUSY_NAMES = "busy|saving|submitting|sending|deleting|creating|working|importing|uploading|adding|applying|removing|running|posting|signing|refitting|fitting|publishing|exporting";
const BUSY_STATE = new RegExp(String.raw`\[\s*(?:is)?(?:${BUSY_NAMES})\w*\s*,\s*set\w*\s*\]\s*=\s*useState`, "i");
// useSendOnce called directly, or a Modal `locked` by the component's own flag.
const OWN_SEND = /\buseSendOnce\(|\blocked=\{\w/;
const ERROR_OR_FOOTER = /\bset(?:Error|Failed|Problem)\(|<Callout\b[^>]*tone=["{]?["']?danger|<InlineError\b|role=["']alert["']|<Modal\b[^>]*?\bfooter=|\bfooter=\{/s;

const OWN_FOOTER = /\bfooter=\{/;
const FIELDS = /<(?:Field|TextInput|TextArea|Select|QuantityInput|PercentField|DateInput|Checkbox|input|textarea|select)\b|<[A-Z]\w*(?:Field|Input|Picker|Rows|Calculator)\b/;

// The components in a file that hand-roll a form in a <Modal>.
export function handRolled(text, file = "") {
  if (file === MODAL || file === FORM_MODAL) return [];
  return components(text)
    .filter((c) => {
      if (!DRAWS_MODAL.test(c.text)) return false;
      const busy = BUSY_STATE.test(c.text) || OWN_SEND.test(c.text);
      return (busy && ERROR_OR_FOOTER.test(c.text)) || (OWN_FOOTER.test(c.text) && FIELDS.test(c.text));
    })
    .map((c) => c.name);
}

// FormModal from anywhere but ui/, or a second one defined.
const IMPORT = /import\s+(?:(\w+)\s*,?\s*)?(?:\{([^}]*)\})?\s*from\s*["']([^"']+)["']/g;
export function formModalOffences(text, file = "") {
  const found = [];
  for (const m of text.matchAll(IMPORT)) {
    const named = (m[2] || "").split(",").map((s) => s.trim().split(/\s+as\s+/)[0]);
    const takes = named.includes("FormModal") || (m[1] === "FormModal");
    if (takes && !/(?:^|\/)ui\/FormModal\.jsx$/.test(m[3]) && !(file === "components/ui/FormModal.jsx")) found.push(`FormModal from ${m[3]}`);
  }
  if (file !== FORM_MODAL && /^(?:export\s+)?(?:default\s+)?function\s+FormModal\b|^(?:export\s+)?const\s+FormModal\s*=/m.test(text)) {
    found.push("a FormModal of its own");
  }
  return found;
}

const RETIRED = ["maint-confirm", "rw-pdf-confirm"];
export function inlineConfirms(text) {
  const found = [];
  for (const c of RETIRED) if (new RegExp(String.raw`(?:^|[\s"'\`.])${c}(?![\w-])`, "m").test(text)) found.push(c);
  return found;
}

// A private delete dialog: by its name, or a dialog titled "Delete …" / "Remove …".
const DELETE_NAME = /^(?:Delete|Remove)\w*(?:Modal|Dialog)$/;
const DELETE_TITLE = /<(?:Form)?Modal\b[^>]*?\btitle=(?:\{[^\n]*?|)["'`“](?:Delete|Remove)\b/s;
export function deleteDialogs(text, file = "") {
  return components(text)
    .filter((c) => DELETE_NAME.test(c.name) || DELETE_TITLE.test(c.text))
    .map((c) => `${file}#${c.name}`)
    .filter((key) => !DELETE_FORMS[key]);
}

// Forms with a line of their own that says why: a second one in the footer would be read out twice.
export const SAYS_ITSELF = {
  "components/RcmMoveModal.jsx": "the line over the footer: pick a place, why a place is refused, or what the move takes with it",
  "components/PointMoveModal.jsx": "the line over the footer, the same as the RCM move's: pick the position, or where it goes",
};

// The FormModals that pass `canSubmit` and no `missing`: each one's opening tag, read past the
// braces and strings in its props, as the line it starts on.
export function greyedWithNoReason(text) {
  const out = [];
  for (const m of text.matchAll(/<FormModal\b/g)) {
    let depth = 0;
    let quote = null;
    let i = m.index;
    for (; i < text.length; i += 1) {
      const c = text[i];
      if (quote) {
        if (c === "\\") i += 1;
        else if (c === quote) quote = null;
      } else if (c === '"' || c === "`" || (c === "'" && depth > 0)) quote = c;
      else if (c === "{") depth += 1;
      else if (c === "}") depth -= 1;
      else if (c === ">" && depth === 0) break;
    }
    const tag = text.slice(m.index, i);
    if (/\bcanSubmit=/.test(tag) && !/\bmissing=/.test(tag)) out.push(text.slice(0, m.index).split("\n").length);
  }
  return out;
}

const flatBaseline = () => Object.assign({}, ...Object.values(BASELINE.handRolled));

test("every area in the baseline has its reason, and every file one area", () => {
  for (const area of Object.keys(BASELINE.handRolled)) assert.ok(BASELINE.areas?.[area], `what ${area} covers`);
  const seen = {};
  for (const [area, list] of Object.entries(BASELINE.handRolled)) {
    for (const f of Object.keys(list)) {
      assert.ok(!seen[f], `${f} is in ${seen[f]} and ${area}`);
      seen[f] = area;
      assert.equal(BASELINE.reasons?.[f], `stage 2: ${area}`, `${f}'s reason`);
    }
  }
  for (const f of Object.keys(BASELINE.reasons || {})) assert.ok(seen[f], `${f} has a reason but no count`);
  for (const [key, why] of Object.entries(BASELINE.notForms || {})) assert.ok(why && key.includes("#"), key);
});

test("FormModal comes only from components/ui/FormModal.jsx", () => {
  const found = [];
  for (const f of files(SRC, ".jsx").concat(files(SRC, ".js"))) {
    for (const o of formModalOffences(readFileSync(f, "utf8"), rel(f))) found.push(`${rel(f)}: ${o}`);
  }
  assert.deepEqual(found, [], "import FormModal from components/ui/FormModal.jsx");
});

test("no inline Remove? Yes/No confirm: use useConfirm()", () => {
  const found = [];
  for (const f of files(SRC, ".jsx").concat(files(SRC, ".css"))) {
    const text = readFileSync(f, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    for (const c of inlineConfirms(text)) found.push(`${rel(f)}: ${c}`);
  }
  assert.deepEqual(found, []);
});

test("no private delete dialog: a delete is useConfirm()", () => {
  const found = [];
  for (const f of files(SRC, ".jsx")) found.push(...deleteDialogs(readFileSync(f, "utf8"), rel(f)));
  assert.deepEqual(found, [], "ask with useConfirm() (with `load` for a dry run's counts) instead");
});

test("no new hand-rolled form in a dialog: use FormModal", () => {
  const allowed = flatBaseline();
  const notForms = BASELINE.notForms || {};
  const over = [];
  const counts = {};
  for (const f of files(SRC, ".jsx")) {
    const name = rel(f);
    const got = handRolled(readFileSync(f, "utf8"), name).filter((c) => !notForms[`${name}#${c}`]);
    if (got.length) counts[name] = got.length;
    const limit = allowed[name] || 0;
    if (got.length > limit) over.push(`${name}: ${got.length} (allowed ${limit}): ${got.join(", ")}`);
    else if (got.length < limit && !process.env.UPDATE_MODAL_BASELINE) over.push(`${name}: down to ${got.length}; lower modalGuard.baseline.json to match`);
  }
  for (const f of Object.keys(allowed)) {
    if (!counts[f] && !process.env.UPDATE_MODAL_BASELINE && !over.some((o) => o.startsWith(`${f}:`))) {
      over.push(`${f}: down to 0; take it out of modalGuard.baseline.json`);
    }
  }
  if (process.env.UPDATE_MODAL_BASELINE) {
    const next = { ...BASELINE, handRolled: {}, reasons: {} };
    for (const [area, list] of Object.entries(BASELINE.handRolled)) {
      next.handRolled[area] = Object.fromEntries(Object.keys(list).filter((f) => counts[f]).map((f) => [f, Math.min(counts[f], list[f])]));
      for (const f of Object.keys(next.handRolled[area])) next.reasons[f] = `stage 2: ${area}`;
    }
    writeFileSync(BASELINE_URL, `${JSON.stringify(next, null, 2)}\n`);
    return;
  }
  assert.deepEqual(over, [], "move the dialog onto FormModal (components/ui/FormModal.jsx)");
});

test("a form whose submit can be greyed says why", () => {
  const found = [];
  const own = [];
  for (const f of files(SRC, ".jsx")) {
    const lines = greyedWithNoReason(readFileSync(f, "utf8"));
    if (SAYS_ITSELF[rel(f)]) own.push([rel(f), lines.length]);
    else found.push(...lines.map((line) => `${rel(f)}:${line}`));
  }
  assert.deepEqual(found, [], "pass `missing`, naming the box: \"Give the product a name to create it.\" (docs/design-system/components/FormModal.md)");
  assert.deepEqual(own.filter(([, n]) => n !== 1), [], "one form each: take a file out of SAYS_ITSELF once its form passes `missing`");
  assert.deepEqual(greyedWithNoReason(`
<FormModal title={a > b ? "It's > that" : \`x > \${y}\`} canSubmit={!!name}
           onSubmit={async () => save({ name })}>
  <Field label="missing=" />
</FormModal>
<FormModal title="Said" canSubmit={!why} missing={why}><i /></FormModal>
<FormModal title="Never greyed" onSubmit={() => save()}><i /></FormModal>`), [2]);
});

test("the guard catches the hand-rolled copies and lets the shared ones through", () => {
  const rolled = `
function EditThing({ onClose }) {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  return <Modal title="Edit" onClose={onClose} footer={<button disabled={saving}>Save</button>}>{error}</Modal>;
}`;
  assert.deepEqual(handRolled(rolled), ["EditThing"]);
  const shared = `
function EditThing({ onClose }) {
  return <FormModal title="Edit" submitLabel="Save" onClose={onClose} onSubmit={save}><Field /></FormModal>;
}`;
  assert.deepEqual(handRolled(shared), []);
  // A viewer (no in-flight state) and a busy page whose dialog is in another component.
  assert.deepEqual(handRolled(`function Viewer() { const [error, setError] = useState(null); return <Modal footer={<b />} />; }`), []);
  assert.deepEqual(handRolled(`
function Page() {
  const [busy, setBusy] = useState(false);
  return <button disabled={busy} />;
}
function Picker() {
  return <Modal title="Pick" />;
}`), []);
  assert.deepEqual(formModalOffences('import { Field, FormModal } from "./MaintenanceParts.jsx";'), ["FormModal from ./MaintenanceParts.jsx"]);
  assert.deepEqual(formModalOffences('import FormModal from "./ui/FormModal.jsx";'), []);
  assert.deepEqual(formModalOffences('import FormModal from "../components/ui/FormModal.jsx";'), []);
  assert.deepEqual(formModalOffences("export function FormModal() {}", "components/Other.jsx"), ["a FormModal of its own"]);
  assert.deepEqual(inlineConfirms('<span className="maint-confirm" />'), ["maint-confirm"]);
  assert.deepEqual(inlineConfirms(".rw-pdf-confirm { display: flex; }"), ["rw-pdf-confirm"]);
  assert.deepEqual(inlineConfirms('<span className="maint-confirmed" />'), []);
  assert.deepEqual(deleteDialogs("export function DeleteThingModal() { return null; }", "x.jsx"), ["x.jsx#DeleteThingModal"]);
  assert.deepEqual(deleteDialogs('function Gone() {\n  return <FormModal title={`Delete “${n}”?`} danger />;\n}', "x.jsx"), ["x.jsx#Gone"]);
  assert.deepEqual(deleteDialogs('function Gone() {\n  return <Modal title="Remove this link?" />;\n}', "x.jsx"), ["x.jsx#Gone"]);
  assert.deepEqual(deleteDialogs('function useDeleteTree() {\n  return confirm({ title: "Delete it?" });\n}', "x.jsx"), []);
});
