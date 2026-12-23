// The pieces of a product's page (MaintenanceProducts.jsx) that the Explorer
// uses too: the design's failure reports rolled up across the items built from
// it, the Build an item dialog, and the New product dialog.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { buildProductItem, createProduct, getDesignRollup } from "../api.js";
import { Field, RoughDateField, fmtDate, roughDate, today } from "./MaintenanceParts.jsx";
import FormModal from "./ui/FormModal.jsx";
import { Checkbox, TextArea, TextInput } from "./ui/Controls.jsx";
import { roughDateValue } from "../maintenanceFields.js";
import { consequenceShort, isOpen, statusLabel } from "../failureReports.js";
import { buildProblem, itemPagePath, itemTreePath, revText, serialsOf, serialsText } from "../products.js";
import { nameMissing } from "../maintenanceText.js";
import Loading from "./ui/Loading.jsx";
import LoadFailed from "./LoadFailed.jsx";

// Where one report is: its item's tree, on the Failure reports tab, opened on it.
export function reportPath(r) {
  const top = r.unit?.top_position_id;
  if (!top) return null;
  const q = new URLSearchParams({ arrange: "positions", root: top, tab: "reports", sel: r.position?.id || top, report: r.id });
  return `/asset-register/explorer?${q}`;
}

// A design position's (or the whole product's) failure reports across every item
// built from it: which item, which design node, the status. Read-only: a report
// is filed on an item, so this says how and links to them.
export function DesignReports({ positionId, heading = false }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let live = true;
    setData(null);
    setError(null);
    getDesignRollup(positionId).then((d) => live && setData(d)).catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [positionId]);
  if (error) return <LoadFailed error={error} what="Couldn't load the failure reports." />;
  if (!data) return <Loading />;
  const reports = data.reports || [];
  const items = data.items || [];
  return (
    <div className="fr-panel stack pp-rollup">
      {heading && <h2>Failure reports across the items</h2>}
      <p className="fr-counts text-muted sm">
        {data.reports_total === 0 ? "No failure reports on the items built from this product here yet."
          : `${data.reports_total} ${data.reports_total === 1 ? "report" : "reports"} across the items, ${data.open_reports} open.`}
      </p>
      <p className="text-muted">
        A report is about an item: pick one of the items built from this product to add one.
        {items.length > 0 && <>{" "}{items.map((it, i) => (
          <span key={it.top_position_id}>{i > 0 && " · "}
            <Link className="link quiet" to={itemTreePath(it.top_position_id, it.position?.id)}>{it.serial || "(no serial)"}</Link>
          </span>
        ))}</>}
      </p>
      {reports.length > 0 && (
        <div className="maint-scroll">
          <table className="table">
            <thead><tr><th>Report</th><th>Item</th><th>Where in the design</th><th>Status</th><th>Occurred</th></tr></thead>
            <tbody>
              {reports.map((r) => {
                const to = reportPath(r);
                return (
                  <tr key={r.id}>
                    <td>{to ? <Link to={to} state={{ treeDetail: r.position?.id || r.unit?.top_position_id }}>{r.label}</Link> : r.label}
                      <div className="text-muted sm">{[r.title, r.consequence && consequenceShort(r.consequence)].filter(Boolean).join(" · ")}</div></td>
                    <td data-label="Item">{r.unit?.item_id ? <Link to={itemPagePath(r.unit.item_id)}>{r.unit.serial || "(no serial)"}</Link> : (r.unit?.serial || "—")}</td>
                    <td data-label="Where in the design">{[...(r.level || [])].join(" › ") || data.design_position?.name}</td>
                    <td data-label="Status"><span className={isOpen(r.status) ? "maint-badge" : "text-muted sm"}>{statusLabel(r.status)}</span></td>
                    <td data-label="Occurred" className="text-muted sm">{fmtDate(r.occurred_on)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

// New product: its name, part number (a new part in the catalogue) and revision,
// made together; then the page opens on it to add its functional structure.
export function NewProductModal({ onClose, onDone }) {
  const [name, setName] = useState("");
  const [number, setNumber] = useState("");
  const [rev, setRev] = useState("A");
  return (
    <FormModal title="New product" submitLabel="Create" canSubmit={!nameMissing(name)} missing={nameMissing(name, "the product")} onClose={onClose}
               onSubmit={async () => onDone(await createProduct({ name: name.trim(), part_number: number.trim(), rev: rev.trim() }))}>
      <Field label="Name" text={name} help="Such as IN-8 line inspection drone."><TextInput value={name} onChange={(e) => setName(e.target.value)} autoFocus /></Field>
      <Field label="Part number (optional)" help="Its code, such as PS-200: a new part in the catalogue, whose bill of materials is the product's parts list.">
        <TextInput value={number} onChange={(e) => setNumber(e.target.value)} />
      </Field>
      <Field label="Revision" help="Such as A or 2.1."><TextInput value={rev} onChange={(e) => setRev(e.target.value)} /></Field>
      <p className="text-muted">Then add its functional structure (what each part of it does) on its page, and build items from it.</p>
    </FormModal>
  );
}

// Build an item from a product: its serial, revision and the day it was built,
// then a dry run that lists the positions it will make, then Build. A serial
// already used is refused in the server's words. No default date (#1003): a
// build left on today counted an old unit and its parts as new.
export function BuildItemModal({ product, onClose, onDone }) {
  const [serial, setSerial] = useState("");
  const [rev, setRev] = useState(product.rev || "");
  const [on, setOn] = useState(roughDate(""));
  const [unknown, setUnknown] = useState(false);
  const [preview, setPreview] = useState(null);
  const change = (set) => (e) => { set(e.target.value); setPreview(null); };
  const onText = roughDateValue(on.text, on.precision);
  // Why Check is greyed, said beside it (it was greyed with no word until a date was set).
  const problem = buildProblem(serial, { dated: unknown || !!onText });
  const serials = serialsOf(serial);
  const several = serials.length > 1;
  const submit = async () => {
    const body = { rev: rev.trim(),
                   ...(unknown ? { date_unknown: true } : onText ? { on: onText, from_precision: on.precision } : {}) };
    // Several: every serial is checked before any is built, so one already used stops the lot.
    if (!preview) {
      const checked = [];
      for (const each of serials) checked.push(await buildProductItem(product.id, { ...body, serial: each, dry_run: true }));
      setPreview(checked[0]);
      return;
    }
    const built = [];
    try {
      for (const each of serials) built.push(await buildProductItem(product.id, { ...body, serial: each, dry_run: false }));
    } catch (e) {
      if (!built.length) throw e;
      // What's built stays built: the box keeps the ones still to do.
      setSerial(serials.slice(built.length).join("\n"));
      throw new Error(`Built ${serialsText(serials.slice(0, built.length))}. ${serials[built.length]} wasn't: ${e.message}`);
    }
    onDone({ ...built[built.length - 1], serials });
  };
  const c = preview?.counts;
  return (
    <FormModal title={`Build an item: ${product.name}`} submitLabel={preview ? (several ? `Build ${serials.length} items` : "Build item") : "Check"}
               pendingLabel={preview ? "Building…" : "Checking…"} canSubmit={!problem} missing={problem} onClose={onClose} onSubmit={submit}>
      <Field label="Serial number" help={`One, or several built on the same day: one per line, or a run such as 0010 to 0015.${several ? ` ${serials.length} here.` : ""}`}>
        <TextArea rows={several ? Math.min(serials.length, 6) : 1} value={serial} onChange={change(setSerial)} autoFocus placeholder="e.g. 0010" />
      </Field>
      <Field label="Revision"><TextInput value={rev} onChange={change(setRev)} /></Field>
      {!unknown && <RoughDateField label="Built on" value={on} onChange={setOn} max={today()} />}
      <Checkbox label="Date unknown" checked={unknown} onChange={(e) => setUnknown(e.target.checked)} />
      <p className="text-muted">{unknown ? "It isn't taken as new today: its parts' ages come from what their meters read, once those are entered."
        : "The item is fitted new on this day and its positions start then, so its age and its tasks count from it."}</p>
      {preview ? (
        <div className="pp-preview" aria-live="polite">
          {several && <p>{serials.length} items: <strong>{serials.join(", ")}</strong>. Each is like the first:</p>}
          <p><strong>{preview.name}</strong>{preview.rev ? ` · ${revText(preview.rev)}` : ""}: {c.positions} {c.positions === 1 ? "position" : "positions"},
            {" "}{c.failure_modes} failure {c.failure_modes === 1 ? "mode" : "modes"} and {c.tasks} {c.tasks === 1 ? "task" : "tasks"} copied from the design,
            {preview.meters ? ` ${preview.meters === 1 ? "a counter" : `${preview.meters} counters`} to read,` : ""} and the item (serial {preview.serial}{preview.item?.part ? `, part ${preview.item.part.part_number}` : ""}) {preview.date_unknown ? "fitted at the top, the date unknown" : "fitted new at the top"}{preview.date_unknown ? "" : preview.built_on ? ` on ${fmtDate(preview.built_on)}` : ""}.</p>
          <ul className="pp-paths">
            {preview.positions.map((p) => <li key={p.design_position_id}>{p.path}</li>)}
          </ul>
          {c.positions > preview.positions.length && <p className="text-muted">and {c.positions - preview.positions.length} more.</p>}
        </div>
      ) : (
        <p className="text-muted">Check first: it lists the positions it will make. Nothing is built until you press {several ? `Build ${serials.length} items` : "Build item"}.</p>
      )}
    </FormModal>
  );
}
