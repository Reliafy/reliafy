import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { backInService, getOperations, takeOutOfService } from "../api.js";
import { saveErrorText } from "../confirm.js";
import { dutyHeadline, opsById, opsCellText, opsPhoneLine, windowText } from "../explorerOperations.js";
import { latestOnly } from "../explorerMissions.js";
import { useConfirm } from "./ConfirmProvider.jsx";
import ServiceReturnDialog from "./ServiceReturnDialog.jsx";
import Chip from "./ui/Chip.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import "./OperationsTable.css";
import { formatDecimals } from "../format.js";
import EmptyState from "./ui/EmptyState.jsx";
import { CardHeader } from "./ui/Card.jsx";

// The Explorer's Operations tab (explorerOperations.js): the read of every position's operations,
// a position row's cells, its phone line, and the shutdowns section of its details (the operating
// plan editor, OperatingPlanPane, with this under it).

// Every position's operations inside the asset opened, read when the tab is on (and again on
// `load`, after a plan or an outage is saved). The read asked for last is the one shown.
export function useTreeOperations({ on, root = null }) {
  const [state, setState] = useState({ data: null, byId: new Map(), error: null });
  const asked = useRef(null);
  if (!asked.current) asked.current = latestOnly();
  const load = useCallback(() => {
    const latest = asked.current();
    return getOperations(root)
      .then((d) => latest() && setState({ data: d, byId: opsById(d), error: null }))
      .catch((e) => latest() && setState((s) => ({ ...s, error: e.message })));
  }, [root]);
  useEffect(() => { if (on) load(); }, [on, load]);
  return { ...state, load };
}

// One cell of a position's row. An item runs as the position it's fitted to: said once, quietly.
export function OpsCell({ r, col, op, zone }) {
  if (r.type === "item") return col.id === "duty" ? <span className="rw-blank">Runs as the position it&apos;s fitted to</span> : null;
  if (r.type !== "pos") return null;
  if (!op) return col.id === "duty" ? <span className="rw-blank">—</span> : null;
  const text = opsCellText(op, col.id, zone);
  if (col.id === "source") {
    return <Chip tone={op.duty?.source === "own" ? "accent" : "neutral"} title={text}>{text}</Chip>;
  }
  if (!text) return <span className="rw-blank">—</span>;
  const quiet = col.id === "duty" && op.duty?.source === "none";
  return <span className={"ops-cell" + (quiet ? " text-muted sm" : "")} title={text}>{text}</span>;
}

export function opsPhoneRow(r, op) {
  if (r.type === "item") return { line: "Runs as the position it's fitted to", status: null };
  if (r.type !== "pos" || !op) return { line: "", status: null };
  return { line: opsPhoneLine(op), status: null };
}

// The heading's one line for the position picked: "Own · Monday to Friday …"; "All the time (no duty set)".
export function opsHeadline(op) {
  if (!op) return "";
  return dutyHeadline(op);
}

// The details' shutdowns section: every window that takes the position off-line in the year ahead
// (its own and inherited, each saying where it's set), a shutdown package opening in the
// Maintenance tab, and a planned outage of its own (Plan an outage…, Back in service).
export function OperationsShutdowns({ op, position, readOnly = null, onChanged, today = null }) {
  const confirm = useConfirm();
  const { pathname, search } = useLocation();
  const [form, setForm] = useState(null);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(null);
  const windows = op?.windows || [];
  const ownOutage = windows.find((w) => w.kind === "outage" && w.own);
  // Not started yet: it's cancelled rather than ended.
  const planned = ownOutage && today && ownOutage.start > today;
  const pkgLink = (id) => {
    const q = new URLSearchParams(search);
    q.set("tab", "maintenance");
    q.set("mpkg", id);
    for (const k of ["plan", "pane"]) q.delete(k);
    return `${pathname}?${q}`;
  };
  const save = async () => {
    if (!form.reason.trim()) { setFailed("Say why it's off-line (the reason shows on its tasks)."); return; }
    setSaving(true);
    setFailed(null);
    try {
      await takeOutOfService(position.id, { start: form.start || null, until: form.until || null, reason: form.reason.trim() });
      setForm(null);
      onChanged?.(`${position.name} is planned off-line from ${form.start || "today"}.`);
    } catch (e) {
      setFailed(saveErrorText(e, { offline: navigator.onLine === false }));
    } finally {
      setSaving(false);
    }
  };
  // Out already: what its tasks' dates do is chosen in the dialog. Not begun: nothing to choose.
  const [returning, setReturning] = useState(false);
  const back = async () => {
    if (!planned) { setReturning(true); return; }
    const ok = await confirm({
      title: "Cancel the outage?", body: `${position.name}'s planned outage is taken off; its tasks stay due as usual.`,
      confirmLabel: "Cancel the outage", pendingLabel: "Saving…", failedWhat: "end it",
      run: () => backInService(position.id).then(() => true),
    });
    if (ok) onChanged?.(`${position.name}'s planned outage is cancelled.`);
  };
  return (
    <section className="op-history ops-shut" aria-label="Shutdowns and outages">
      <CardHeader level={3} spaced title="Shutdowns and outages · the year ahead" />
      {windows.length ? (
        <ul className="td-rows">
          {windows.map((w, i) => (
            <li key={`${w.kind}:${w.package_id || w.source?.id}:${w.start}:${i}`} className="op-hist-row ops-win">
              <span>{windowText(w, { from: false })}</span>
              <span className="text-muted sm">
                {w.own ? "Set here" : `From ${w.source?.name || "above"}`}
                {w.kind === "shutdown" && w.cost != null ? ` · costs ${formatDecimals(w.cost)} each time` : ""}
                {w.rule ? ` · ${w.rule}` : ""}
                {w.kind === "shutdown" && w.package_id && (
                  <>{" · "}<Link to={pkgLink(w.package_id)}>Open the package</Link></>
                )}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState inline>None planned here or above it. A shutdown is a work package (Maintenance tab) that takes its position off-line; an outage is set here.</EmptyState>
      )}
      {returning && <ServiceReturnDialog id={position.id} name={position.name} onClose={() => setReturning(false)}
                                         onDone={(text) => { setReturning(false); onChanged?.(text); }} />}
      {failed && <p className="field-error" role="alert">{failed}</p>}
      {!readOnly && !form && (
        <div className="op-actions">
          {ownOutage
            ? <button type="button" className="secondary" onClick={back}>{planned ? "Cancel the outage…" : "Back in service…"}</button>
            : <button type="button" className="secondary" onClick={() => { setFailed(null); setForm({ start: "", until: "", reason: "" }); }}>Plan an outage…</button>}
        </div>
      )}
      {form && (
        <form className="op-form ops-outage" onSubmit={(e) => { e.preventDefault(); save(); }}>
          <div className="op-row op-meta">
            <label htmlFor="ops-from">From</label>
            <DateInput id="ops-from" value={form.start} onChange={(e) => setForm({ ...form, start: e.target.value })} disabled={saving} />
            <label htmlFor="ops-until">Back on <span className="field-opt">optional</span></label>
            <DateInput id="ops-until" value={form.until} onChange={(e) => setForm({ ...form, until: e.target.value })} disabled={saving} />
          </div>
          <div className="op-row op-meta">
            <label htmlFor="ops-reason">Why</label>
            <TextInput id="ops-reason" className="op-name" value={form.reason} maxLength={200} placeholder="e.g. Rebuild" disabled={saving}
                       onChange={(e) => setForm({ ...form, reason: e.target.value })} />
          </div>
          <p className="text-muted op-text">Its tasks, and those of everything inside it, aren&apos;t due meanwhile. Leave the date blank for today.</p>
          <div className="op-actions">
            <button type="submit" disabled={saving}>{saving ? "Saving…" : "Save the outage"}</button>
            <button type="button" className="secondary" onClick={() => setForm(null)} disabled={saving}>Cancel</button>
          </div>
        </form>
      )}
    </section>
  );
}
