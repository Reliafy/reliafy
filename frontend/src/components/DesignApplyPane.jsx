// Apply to built items… (and New revision…) on a product's design row: a table pane in the
// Explorer's table room, the tree beside it (Products, operators only). Part 1 lists what changed
// in the design since each item was built; part 2 the items, each with the changes that apply and
// those skipped. Check (dry run) says per item what would be added, changed or skipped, and why,
// and writes nothing; Apply writes the changes ticked and marks the items with the revision. A copy
// edited on an item is skipped: Follow the design again (from the dry run's Skipped list) shows it
// beside the design's, then resets it. Recent Applies can be undone here until something is
// recorded on a position one added. Words and rules: designApply.js.
import { useCallback, useEffect, useState } from "react";
import {
  applyDesign, followDesign, getDesignChanges, newDesignRevision, undoDesignApply,
} from "../api.js";
import { saveErrorText } from "../confirm.js";
import {
  applyLabel, applyProblem, countRows, defaultChanges, defaultItems, followRows, kindText, notOfferedReasons,
  notOfferedText, canSpread, spreadRows, whereWhat,
} from "../designApply.js";
import { fmtDate, today as workspaceToday } from "./MaintenanceParts.jsx";
import TablePane from "./TablePane.jsx";
import Section from "./ui/Section.jsx";
import Field from "./ui/Field.jsx";
import Button from "./ui/Button.jsx";
import Loading from "./ui/Loading.jsx";
import Reason from "./ui/Reason.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import { Actions, Cluster, Stack } from "./ui/Layout.jsx";
import { formatCount } from "../format.js";
import "./DesignApplyPane.css";
import "../views/MaintenanceProducts.css";

const failText = (e) => saveErrorText(e, { offline: navigator.onLine === false });
const flip = (set, key) => {
  const next = new Set(set);
  if (next.has(key)) next.delete(key); else next.add(key);
  return next;
};

function NewRevision({ product, onSaved, readOnly, primary }) {
  const [rev, setRev] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  const problem = readOnly || (!rev.trim() ? "Give the new revision's label." : null);
  const save = async () => {
    if (problem || busy) return;
    setBusy(true);
    setFailed(null);
    try {
      await newDesignRevision(product.id, { rev: rev.trim(), note });
      setRev("");
      setNote("");
      onSaved(rev.trim());
    } catch (e) {
      setFailed(failText(e));
    }
    setBusy(false);
  };
  return (
    <Section title="New revision" id="design-new-revision">
      <Stack as="form" gap={3} className="dap-form" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <p className="text-muted sm m-0">Names the change and dates it. Nothing else moves: items take it when the
          changes are applied to them.</p>
        <Cluster gap={4} className="dap-fields">
          <Field label="Revision" className="dap-field-rev">
            <TextInput value={rev} disabled={busy} onChange={(e) => setRev(e.target.value)} maxLength={40} />
          </Field>
          <Field label="What changed" className="dap-field-note" help="Optional">
            <TextInput value={note} disabled={busy} onChange={(e) => setNote(e.target.value)} />
          </Field>
        </Cluster>
        {failed && <p className="field-error" role="alert">{failed}</p>}
        <Actions>
          <Button type="submit" variant={primary ? "primary" : "secondary"} disabled={!!problem || busy} reason={problem}>
            {busy ? "Saving…" : "Save the revision"}</Button>
        </Actions>
      </Stack>
    </Section>
  );
}

// Follow the design again: the item's copy beside the design's, then reset.
function FollowDesign({ target, onDone, onCancel, readOnly }) {
  const [view, setView] = useState(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  useEffect(() => {
    let live = true;
    followDesign({ kind: target.copy.kind, copy_id: target.copy.id, dry_run: true })
      .then((v) => live && setView(v), (e) => live && setFailed(failText(e)));
    return () => { live = false; };
  }, [target.copy.kind, target.copy.id]);
  const go = async () => {
    setBusy(true);
    setFailed(null);
    try {
      await followDesign({ kind: target.copy.kind, copy_id: target.copy.id, dry_run: false });
      onDone(`${whereWhat(target)} on ${target.serial} follows the design again.`);
    } catch (e) {
      setFailed(failText(e));
      setBusy(false);
    }
  };
  return (
    <Section title={`Follow the design again · ${whereWhat(target)} on ${target.serial}`} id="design-follow">
      <p className="text-muted sm m-0">Edited here, so it's this item's own: changes to the design's don't reach it.
        After this it follows the design's until it's edited here again.</p>
      {failed && <p className="field-error" role="alert">{failed}</p>}
      {!view ? (!failed && <Loading inline as="p" />) : (
        <div className="maint-scroll">
          <table className="table table-compact">
            <thead><tr><th scope="col"><span className="sr-only">Field</span></th><th scope="col">This item's copy</th>
              <th scope="col">The design's</th></tr></thead>
            <tbody>
              {followRows(view).map(([label, mine, design]) => (
                <tr key={label}><th scope="row">{label}</th><td>{mine}</td><td>{design}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Actions>
        <Button variant="secondary" onClick={onCancel} disabled={busy}>Cancel</Button>
        <Button onClick={go} disabled={!view || busy || !!readOnly} reason={readOnly}>
          {busy ? "Saving…" : "Follow the design"}</Button>
      </Actions>
    </Section>
  );
}

function DryRun({ check, onFollow }) {
  const skipped = check.items.flatMap((r) => r.skipped.map((s) => ({ ...s, serial: r.serial })));
  const notOffered = check.items.flatMap((r) => r.not_offered.map((s) => ({ ...s, serial: r.serial })));
  return (
    <>
      <Section title="Dry run · nothing saved yet" id="design-dry-run">
        <dl className="td-kv dap-counts">
          {countRows(check.counts).map((r) => <div key={r.key}><dt>{r.label}</dt><dd className="num">{r.value}</dd></div>)}
        </dl>
      </Section>
      {check.spread?.length > 0 && (
        <Section title="First dates" count={check.spread.length} id="design-first-dates">
          <ul className="dap-list">
            {/* Each date with its serial stays on one line. */}
            {spreadRows(check.spread).map((r) => (
              <li key={r.name}>{r.name}
                <Cluster className="text-muted sm">{r.dates.map((d) => <span key={d}>{d}</span>)}</Cluster></li>
            ))}
          </ul>
        </Section>
      )}
      {skipped.length > 0 && (
        <Section title="Skipped" count={skipped.length} id="design-skipped">
          <div className="maint-scroll">
            <table className="table table-compact">
              <thead><tr><th scope="col">Serial</th><th scope="col">Change</th><th scope="col">Why</th>
                <th scope="col"><span className="sr-only">Action</span></th></tr></thead>
              <tbody>
                {skipped.map((s) => (
                  <tr key={`${s.serial}:${s.key}`}>
                    <td>{s.serial}</td><td>{kindText(s.kind)} {whereWhat(s)}</td><td className="text-muted sm">{s.reason}</td>
                    <td>{s.copy && <Button variant="secondary" size="sm" onClick={() => onFollow(s)}>Follow the design again</Button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}
      {notOffered.length > 0 && (
        <Section title="Not offered" count={notOffered.length} id="design-not-offered">
          <ul className="dap-list">
            {notOffered.map((s) => (
              <li key={`${s.serial}:${s.key}`}>{kindText(s.kind)} {s.what} on {s.serial}
                <span className="text-muted sm"> · {s.reason}</span></li>
            ))}
          </ul>
        </Section>
      )}
    </>
  );
}

export default function DesignApplyPane({ product, item = null, revise = false, phone = false, headingRef = null,
  onClose, onApplied, onRevised, readOnly = null }) {
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(null);
  const [changes, setChanges] = useState(new Set());
  const [items, setItems] = useState(new Set());
  const [rev, setRev] = useState("");
  const [spreadFrom, setSpreadFrom] = useState(null); // the first of the new tasks' first dates; null: all from today
  const [check, setCheck] = useState(null);
  const [busy, setBusy] = useState(null); // "check" | "apply" | an apply id being undone
  const [follow, setFollow] = useState(null);
  const [said, setSaid] = useState(null);
  // One primary at a time, the step in hand: naming the revision, then (once it's saved) applying it.
  const [named, setNamed] = useState(!revise);

  const load = useCallback((keepPicks = false) => {
    getDesignChanges(product.id).then((d) => {
      setData(d);
      setFailed(null);
      if (!keepPicks) {
        setChanges(defaultChanges(d.changes));
        setItems(defaultItems(d.items, item));
      }
      setRev(d.product.rev || "");
    }, (e) => setFailed(failText(e)));
  }, [product.id, item]);
  useEffect(() => { load(); }, [load]);

  const sameRev = !data || data.items.filter((r) => items.has(r.top_position_id)).every((r) => r.rev === rev.trim());
  const spreads = canSpread(data?.changes, changes, items.size);
  const spreadOn = spreads && spreadFrom !== null;
  const problem = readOnly || applyProblem({ items: items.size, changes: changes.size, rev, sameRev })
    || (spreadOn && !spreadFrom ? "Pick the first date to spread from." : null);
  const body = (dryRun) => ({ items: [...items], changes: [...changes], rev: rev.trim(), dry_run: dryRun,
    ...(spreadOn ? { spread_from: spreadFrom } : {}) });
  const pick = (setter) => (key) => { setter((s) => flip(s, key)); setCheck(null); };

  const run = async (dryRun) => {
    if (problem || busy) return;
    setBusy(dryRun ? "check" : "apply");
    setFailed(null);
    try {
      const out = await applyDesign(product.id, body(dryRun));
      if (dryRun) setCheck(out);
      else onApplied?.(out);
    } catch (e) {
      setFailed(failText(e));
    }
    setBusy(null);
  };
  const undo = async (a) => {
    setBusy(a.apply_id);
    setFailed(null);
    try {
      const out = await undoDesignApply(a.apply_id);
      setSaid([out.message, ...(out.skipped || [])].join(" "));
      setCheck(null);
      load();
    } catch (e) {
      setFailed(`Couldn't undo it: ${failText(e)}`);
    }
    setBusy(null);
  };

  return (
    <TablePane title={revise ? "New revision" : "Apply to built items"}
               subject={`${product.name}${data?.product?.rev ? ` (design rev ${data.product.rev})` : ""}`}
               phone={phone} busy={busy === "apply"} headingRef={headingRef} onClose={onClose} className="dap-pane">
      <div className="dap">
        {said && <p className="pp-said" role="status">{said}</p>}
        {failed && <p className="field-error" role="alert">{failed}</p>}
        {revise && <NewRevision product={product} readOnly={readOnly} primary={!named}
                                onSaved={(r) => { setNamed(true); setSaid(`The design is on revision ${r} now.`); load(true); onRevised?.(); }} />}
        {!data ? (!failed && <Loading inline as="p" />) : follow ? (
          <FollowDesign target={follow} readOnly={readOnly} onCancel={() => setFollow(null)}
                        onDone={(text) => { setFollow(null); setSaid(text); setCheck(null); load(true); }} />
        ) : (
          <>
            <Section title="1 What changed in the design" count={data.changes.length || null} id="design-changes">
              {data.changes.length === 0 ? (
                <EmptyState inline>Every built item has the design's positions, tasks and life models.</EmptyState>
              ) : (
                <div className="maint-scroll">
                  <table className="table table-compact">
                    <thead><tr><th scope="col"><span className="sr-only">Apply</span></th><th scope="col">Change</th>
                      <th scope="col">Where</th><th scope="col">What</th><th scope="col" className="num">Items</th>
                      <th scope="col">Since</th></tr></thead>
                    <tbody>
                      {data.changes.map((c) => (
                        <tr key={c.key}>
                          <td><Checkbox checked={changes.has(c.key)} onChange={() => pick(setChanges)(c.key)}
                                        aria-label={`Apply ${kindText(c.kind)} ${c.what}`} disabled={!!busy} /></td>
                          <td>{kindText(c.kind)}</td>
                          <td className="text-muted sm">{c.where}</td>
                          <td>{c.what}{c.detail && <div className="text-muted sm">{c.detail}</div>}</td>
                          <td className="num">{formatCount(c.items)}</td>
                          <td className="text-muted sm">{c.since ? `rev ${c.since}` : "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {data.not_offered.length > 0 && (
                <ul className="dap-list">
                  {data.not_offered.map((r) => (
                    <li key={r.key}>Not offered: {kindText(r.kind)} {notOfferedText(r)}
                      <span className="text-muted sm"> · {notOfferedReasons(r)}. Positions with history are never removed.</span></li>
                  ))}
                </ul>
              )}
            </Section>
            <Section title="2 Which items" count={data.items.length || null} id="design-items">
              <div className="maint-scroll">
                <table className="table table-compact">
                  <thead><tr><th scope="col"><span className="sr-only">Apply to</span></th><th scope="col">Serial</th>
                    <th scope="col">On rev</th><th scope="col" className="num">Changes that apply</th>
                    <th scope="col" className="num">Skipped</th></tr></thead>
                  <tbody>
                    {data.items.map((r) => (
                      <tr key={r.top_position_id}>
                        <td><Checkbox checked={items.has(r.top_position_id)} disabled={!!busy}
                                      onChange={() => pick(setItems)(r.top_position_id)} aria-label={`Apply to ${r.serial}`} /></td>
                        <td>{r.serial || "(no serial)"}</td>
                        <td>{r.rev || "—"}</td>
                        <td className="num">{formatCount(r.applies)}</td>
                        <td className="num">{r.skipped ? formatCount(r.skipped) : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Field label="Mark these items as revision" className="dap-field-rev">
                <TextInput value={rev} disabled={!!busy} maxLength={40}
                           onChange={(e) => { setRev(e.target.value); setCheck(null); }} />
              </Field>
              {spreads && (
                <Checkbox checked={spreadOn} disabled={!!busy} label="Spread the new tasks' first dates over the items"
                          onChange={(e) => { setSpreadFrom(e.target.checked ? workspaceToday() : null); setCheck(null); }} />
              )}
              {spreadOn && (
                <Field label="The first is due"
                       help="The others follow, evenly across each task's interval, so they don't all fall due on one day.">
                  <DateInput value={spreadFrom} disabled={!!busy} onChange={(e) => { setSpreadFrom(e.target.value); setCheck(null); }} />
                </Field>
              )}
            </Section>
            {check && <DryRun check={check} onFollow={setFollow} />}
            <Actions className="dap-foot">
              <Button variant="secondary" onClick={() => run(true)} disabled={!!problem || !!busy}>
                {busy === "check" ? "Checking…" : "Check (dry run)"}</Button>
              <Button variant={named ? "primary" : "secondary"} onClick={() => run(false)} disabled={!!problem || !!busy} reason={problem}>
                {busy === "apply" ? "Applying…" : applyLabel(items.size)}</Button>
            </Actions>
            {data.applies.length > 0 && (
              <Section title="Applied before" count={data.applies.length} id="design-applies">
                <div className="maint-scroll">
                  <table className="table table-compact">
                    <thead><tr><th scope="col">Day</th><th scope="col">Revision</th><th scope="col" className="num">Items</th>
                      <th scope="col"><span className="sr-only">Undo</span></th></tr></thead>
                    <tbody>
                      {data.applies.map((a) => (
                        <tr key={a.apply_id}>
                          <td>{fmtDate(a.on)}</td><td>{a.rev || "—"}</td><td className="num">{formatCount(a.items)}</td>
                          <td>{a.undone ? <span className="text-muted sm">Undone</span> : (
                            <>
                              <Button variant="secondary" size="sm" disabled={!a.can_undo || !!busy || !!readOnly}
                                      onClick={() => undo(a)}>{busy === a.apply_id ? "Undoing…" : "Undo"}</Button>
                              {(!a.can_undo || readOnly) && <Reason under>{readOnly || a.undo_blocked}</Reason>}
                            </>
                          )}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Section>
            )}
          </>
        )}
      </div>
    </TablePane>
  );
}
