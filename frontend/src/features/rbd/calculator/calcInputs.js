// What the calculator works out from the diagram and its inputs, with no state of its own: the
// blocks that take covariates or a state now, the current state as it is sent, and the horizon's
// presets and words.
import { needsUsageRate } from "../../../unitConvert.js";
import { unitInText } from "../../../components/unitText.js";
import { formatNumber, formatWithUnit, roundSig } from "../../../format.js";

// Window presets for a repairable diagram (#311), in hours.
export const WINDOW_PRESETS = [
  { id: "month", label: "1 month", short: "1 mo", hours: 730 },
  { id: "year", label: "1 year", short: "1 y", hours: 8760 },
  { id: "5y", label: "5 years", short: "5 y", hours: 43800 },
];

// A preset with the length it uses, in the diagram's own unit ("1 month (730 h)", "1 month (30.4 days)"):
// a contract month of 720 h isn't the app's 730 h. Just its name where the unit says the same ("1 year").
export function presetChip(w, hpu, unit) {
  const n = roundSig(w.hours / hpu, 6);
  const length = hpu === 1 ? `${formatNumber(n)} h` : Number.isInteger(n) ? formatWithUnit(n, unit, { sig: 6 }) : formatWithUnit(n, unit, { sig: 3 });
  return length === w.label ? w.label : `${w.label} (${length})`;
}

// Nodes backed by a proportional-hazards model need covariate values before
// they can be evaluated.
export const covNodesOf = (nodes) =>
  (nodes || [])
    .filter(
      (n) =>
        n.data?.model?.kind === "regression" &&
        (n.data.model.covariates || []).length
    )
    .map((n) => ({
      id: n.id,
      label: n.data.label || n.id,
      covariates: n.data.model.covariates,
      modelId: n.data.model.modelId || n.data.model.model_id || null,
      schedules: n.data.covariate_schedules || null, // #52
    }));

// The blocks a current state can be given: components not pinned working/failed.
export const stateBlocksOf = (nodes, unit, repairable) =>
  (nodes || [])
    // A condition-based block is already as of now (its unit's age from
    // its readings): another age would condition it twice.
    // A one-shot block (a chance per demand) has no age either.
    .filter((n) => n.type === "component" && !["working", "failed"].includes(n.data?.state)
      && n.data?.model?.kind !== "joint" && n.data?.model?.kind !== "per_demand")
    // A block counted in landings or starts (no usage rate) takes its age in them: a mission whose
    // phases count them runs it on them.
    .map((n) => ({ id: n.id, label: n.data?.label || n.id,
                   own: needsUsageRate(n.data?.model, unit) ? n.data.model.unit : null,
                   // A wear block can be given its wear measured today instead of an age.
                   wear: n.data?.model?.kind === "wear" ? { unit: n.data.model.level_unit || "", limit: n.data.model.threshold } : null,
                   // A repairable block on a plain life model (its replacements' life) can have its
                   // unit now judged by a condition and life model.
                   jointNow: !!repairable && !!n.data?.model && !n.data?.duty
                     && !["repairable", "regression", "wear", "degrading"].includes(n.data.model.kind)
                     && !n.data?.covariate_schedules && !n.data?.repair_quality }));

// The current state sent to the backend: {id: {down: true, since} | {age}}
// for a repairable diagram, {id: {failed: true} | {age}} for a non-repairable one.
export function currentStatePayload({ asOf, stateBlocks, blockStates, repairable }) {
  if (!asOf) return null;
  const out = {};
  for (const b of stateBlocks) {
    const st = blockStates[b.id];
    if (!st || st.mode === "new") continue;
    const v = st.value === "" || st.value == null ? 0 : Number(st.value);
    const isOut = st.mode === "down" || st.mode === "failed"; // down (repairable) or failed
    if (isOut && repairable) out[b.id] = { down: true, since: v };
    else if (isOut) out[b.id] = { failed: true };
    else if (st.mode === "joint" && b.jointNow && st.joint) out[b.id] = { joint: st.joint };
    else if (st.mode === "age" && v > 0) out[b.id] = { age: v };
    else if (st.mode === "level" && b.wear && st.value !== "" && st.value != null) out[b.id] = { level: v };
  }
  return Object.keys(out).length ? out : null;
}

// The preset a horizon of ``t`` (in the diagram's unit, ``hpu`` hours each) is, if any.
export const presetAt = (t, hpu) =>
  hpu && WINDOW_PRESETS.find((w) => Math.abs(t * hpu - w.hours) < 1e-6 * w.hours);

// The automatic window in years (#300: "auto" chose 35,521 h when a year was wanted); null when
// the horizon isn't automatic (``auto``) or there is nothing to say.
export function autoWindowText(result, hpu, auto) {
  const w = result?.kind === "repairable" ? result.exact?.window ?? result.t_simulation : null;
  if (!w || !hpu || !auto) return null;
  const years = (w * hpu) / 8760;
  return `≈ ${formatNumber(years, { sig: 2 })} year${years === 1 ? "" : "s"}`;
}

// The window a result was calculated over, in words (null: the long run).
export function windowLabelOf(t, hpu, unit) {
  if (t == null) return null;
  const p = presetAt(t, hpu);
  return p ? p.label : formatWithUnit(t, unit ? unitInText(unit) : "");
}

// y at xq when xq is a point of the (x, y) grid itself (the result's exact value there), else null:
// a figure stated as the answer at t is never read between two grid points (NEW-J19).
export function exactAt(x, y, xq) {
  if (!x || !y || xq == null || !Number.isFinite(Number(xq))) return null;
  const q = Number(xq);
  const tol = 1e-9 * Math.max(1, Math.abs(q));
  for (let i = 0; i < x.length; i++) {
    if (Math.abs(x[i] - q) <= tol) return y[i] == null ? null : y[i];
  }
  return null;
}

// Whether somebody may already be reading a diagram: it has a public link, or is in a report.
export const isShown = (kept) => (kept?.shared?.links || 0) + (kept?.shared?.reports || 0) > 0;

// Where they read it: "1 public link and 2 reports".
export function shownOn({ links = 0, reports = 0 } = {}) {
  const n = (count, one) => (count ? `${count} ${one}${count === 1 ? "" : "s"}` : null);
  return [n(links, "public link"), n(reports, "report")].filter(Boolean).join(" and ");
}

// The line under a saved non-repairable diagram's result: the time its shared pages and report
// sections show it at, and who kept it (a Calculate never moves it on its own). ``kept`` is
// GET /rbds/{id}/calc; ``unit`` the diagram's; ``when`` formats the kept date.
export function reportTimeText(kept, unit, when = (iso) => iso, network = false) {
  const u = unitInText(unit || "");
  const t = kept?.evaluate_at;
  if (network && !(Number(t) > 0)) return "Shared pages and reports show this network where its points are about 90% likely to be connected: no time is kept for it yet.";
  if (!(Number(t) > 0)) return "Shared pages and reports lead with this diagram's lives: no time is kept for its reliability yet.";
  return `Shared pages and reports show this diagram at ${keptAt(kept, u, when)}.`;
}
function keptAt(kept, u, when) {
  const who = [kept.set_by ? `by ${kept.set_by}` : null, kept.set_at ? `on ${when(kept.set_at)}` : null].filter(Boolean);
  return `${formatNumber(Number(kept.evaluate_at), { sig: 4 })}${u ? ` ${u}` : ""}${who.length ? ` (kept ${who.join(" ")})` : ""}`;
}

// The same for a diagram nobody has been sent: "shared pages show it at…" read there as if a customer
// already had one, and as if calculating again would change it.
export function unsharedTimeText(kept, unit, when = (iso) => iso) {
  const lead = "If you share this diagram or put it in a report, it";
  if (!(Number(kept?.evaluate_at) > 0)) return `${lead} leads with its lives: no time is kept for its reliability yet.`;
  return `${lead} shows at ${keptAt(kept, unitInText(unit || ""), when)}.`;
}
