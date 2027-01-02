import { useCallback, useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { useSearchParams } from "react-router-dom";
import { getMaintenanceItem, getMaintenanceTree, getStores } from "../api.js";
import LabelDrawing from "../components/LabelDrawing.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import { Field } from "../components/MaintenanceParts.jsx";
import { ListFilter, SectionToolbar, countText } from "../components/SectionPage.jsx";
import Button from "../components/ui/Button.jsx";
import { Checkbox, Select } from "../components/ui/Controls.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Loading from "../components/ui/Loading.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import QuantityInput from "../components/ui/QuantityInput.jsx";
import { PageTitle } from "../components/usePageTitle.js";
import {
  LABEL_SIZES, MAX_LABELS, ONE, itemLabel, labelMatches, printText, scanAddress, sheetsOf, shelfLabels, sizeFor, tickedFirst, treeLabels,
} from "../labels.js";
import "./Maintenance.css";
import "../components/Labels.css";

// Labels to print (/asset-register/labels): a QR code, a name and a code for each thing ticked, on sheets of A4
// labels or one to a page. Opened on an asset or place with what's in it (?inside=, &only=1 for it alone), an item
// (?item=), a store's shelves (?store=) or, with none of those, everything. Scanning one opens its page (ScannedRedirect.jsx).
export default function MaintenanceLabels() {
  const [params] = useSearchParams();
  const asked = useMemo(() => ({ inside: params.get("inside") || "", only: params.get("only") === "1", item: params.get("item") || "", store: params.get("store") || "" }), [params]);
  const [labels, setLabels] = useState(null);
  const [error, setError] = useState(null);
  const [ticked, setTicked] = useState(new Set());
  const [query, setQuery] = useState("");
  const [group, setGroup] = useState("");
  const [size, setSize] = useState("21");
  const [roll, setRoll] = useState({ w: String(ONE.w), h: String(ONE.h) });
  const [skip, setSkip] = useState("0");
  const [printing, setPrinting] = useState(null); // {labels, size, skip}: what's on the sheets now

  const load = useCallback(() => {
    setError(null);
    const read = asked.store ? getStores().then((d) => shelfLabels(d.rows, asked.store))
      : asked.item ? getMaintenanceItem(asked.item).then((i) => [itemLabel(i)])
      : getMaintenanceTree({ within: asked.inside || null }).then(treeLabels);
    read.then((found) => { setLabels(found); setTicked(tickedFirst(found, asked)); }, setError);
  }, [asked]);
  useEffect(() => { setLabels(null); load(); }, [load]);

  const sized = sizeFor(size, { w: Number(roll.w), h: Number(roll.h) });
  const chosen = (labels || []).filter((l) => ticked.has(l.id));
  const some = chosen.slice(0, MAX_LABELS);
  const sheets = sized ? sheetsOf(some, sized, Number(skip)) : [];
  // The sheets are drawn as they're printed, not on every tick: then the browser's own print window opens.
  useEffect(() => { if (printing) window.print(); }, [printing]);

  if (error) return <div className="app"><LoadFailed header error={error} onRetry={load} notFound="There's nothing here to label." to="/asset-register" label="Open the assets" /></div>;
  const groups = [...new Set((labels || []).map((l) => l.group))];
  const shown = (labels || []).filter((l) => (!group || l.group === group) && labelMatches(l, query));
  const all = shown.length > 0 && shown.every((l) => ticked.has(l.id));
  const tick = (ids, on) => setTicked((t) => { const next = new Set(t); for (const id of ids) if (on) next.add(id); else next.delete(id); return next; });
  return (
    <div className="app">
      <PageTitle name="Labels" />
      <PageHeader crumbs={[{ label: "Assets", to: "/asset-register" }]} title="Labels"
                  meta="A QR code for each thing you tick. Scanning it opens its page, once you've signed in."
                  primary={<Button disabled={!some.length || !sized} onClick={() => setPrinting({ labels: some, size: sized, skip: Number(skip) })}>Print…</Button>} />
      {!labels ? <Loading card /> : !labels.length ? <EmptyState body={asked.store ? "This store keeps no parts yet." : "There's nothing here to label yet."} /> : (
        <>
          <div className="labels-how">
            <div className="stack gap-3">
              <Field label="Size">
                <Select value={size} onChange={(e) => setSize(e.target.value)}>{LABEL_SIZES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}</Select>
              </Field>
              {size === "one" ? (
                <div className="cluster items-start gap-3">
                  <Field label="Width"><QuantityInput label="Width" value={roll.w} onChange={(w) => setRoll((r) => ({ ...r, w }))} unit="mm" min={ONE.least} max={ONE.most} /></Field>
                  <Field label="Height"><QuantityInput label="Height" value={roll.h} onChange={(h) => setRoll((r) => ({ ...r, h }))} unit="mm" min={ONE.least} max={ONE.most} /></Field>
                </div>
              ) : (
                <Field label="Labels already used on the first sheet" help="Printing starts after them.">
                  <QuantityInput label="Labels already used on the first sheet" value={skip} onChange={setSkip} min={0} max={sized.across * sized.down - 1} step={1} inputMode="numeric" chars={3} />
                </Field>
              )}
              <p className="m-0" role="status">{!sized ? `Give the label's width and height, ${ONE.least} to ${ONE.most} mm.` : printText(some.length, sheets.length, sized)}
                {chosen.length > some.length ? ` The first ${MAX_LABELS} of ${chosen.length}: print the rest after.` : ""}</p>
              {some.length > 0 && <p className="m-0 text-muted sm">Print at 100% (“Actual size”) with no margins, so the labels line up.</p>}
            </div>
            {some.length > 0 && sized && (
              <figure className="label-sample">
                <LabelDrawing label={some[0]} size={sized} address={scanAddress(window.location.origin, some[0].id)} />
                <figcaption className="text-muted sm">How one looks</figcaption>
              </figure>
            )}
          </div>
          <SectionToolbar className="maint-filters" count={`${countText(shown.length, labels.length, ["label", "labels"])}, ${chosen.length} ticked`}
                          search={{ value: query, onChange: setQuery, placeholder: "Search names and codes…" }}>
            {groups.length > 1 && <ListFilter label={asked.store ? "Store" : "Kind"} value={group} onChange={setGroup} options={[{ value: "", label: "Everything" }, ...groups.map((g) => ({ value: g, label: g }))]} />}
          </SectionToolbar>
          {!shown.length ? <EmptyState inline>Nothing matches.</EmptyState> : (
            <div className="lib list-rows maint-scroll"><table className="table">
              <thead><tr>
                <th className="lib-pick"><Checkbox aria-label="Tick every row shown" checked={all} onChange={(e) => tick(shown.map((l) => l.id), e.target.checked)} /></th>
                <th>Name</th><th>Code</th><th>{asked.store ? "Store" : "Kind"}</th>
              </tr></thead>
              <tbody>{shown.map((l) => (
                <tr key={l.id} className="is-clickable" onClick={() => tick([l.id], !ticked.has(l.id))}>
                  <td className="lib-pick" onClick={(e) => e.stopPropagation()}><Checkbox aria-label={`Tick ${l.name}`} checked={ticked.has(l.id)} onChange={(e) => tick([l.id], e.target.checked)} /></td>
                  <td className="label-name" style={{ "--label-depth": Math.min(l.depth, 6) }}>{l.name}</td>
                  <td className="text-muted sm">{l.code || "—"}</td>
                  <td className="text-muted sm">{asked.store ? l.group : KIND[l.group]}</td>
                </tr>
              ))}</tbody>
            </table></div>
          )}
        </>
      )}
      {printing && <Sheets {...printing} />}
    </div>
  );
}
const KIND = { Places: "Place", Assets: "Asset", Items: "Item" };

// What goes on paper: outside the app's own frame, shown only in print (Labels.css), a page for each sheet.
function Sheets({ labels, size, skip }) {
  const origin = window.location.origin;
  return createPortal(
    <div className={`labels-sheets${size.one ? " labels-one" : ""}`} aria-hidden="true"
         style={{ "--label-w": `${size.w}mm`, "--label-h": `${size.h}mm`, "--labels-across": size.across, "--labels-down": size.down, "--labels-gap": `${size.gap}mm` }}>
      {size.one && <style>{`@page label-roll { size: ${size.w}mm ${size.h}mm; margin: 0; }`}</style>}
      {sheetsOf(labels, size, skip).map((sheet, i) => (
        <div key={i} className="labels-sheet">
          {/* By place: a place on a sheet can be empty. */}
          {sheet.map((l, n) => (l ? <LabelDrawing key={l.id} label={l} size={size} address={scanAddress(origin, l.id)} /> : <div key={`empty-${n}`} />))}
        </div>
      ))}
    </div>, document.body);
}
