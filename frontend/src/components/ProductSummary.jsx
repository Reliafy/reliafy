// A product's own row in the Explorer (its page, /products/:id, is the
// Explorer on its design): the Summary panel holds what the product page's
// header and tabs held. Facts (revision, part, positions, items built, open
// reports) in place of an asset's (nothing is fitted to a design or kept
// anywhere); Build an item; the items built from it; their failure reports
// rolled up; and the analyses of the design (its RBDs, a reliability
// prediction), and its Bill of materials (the structure of its part: what it's
// made of). The tree's Parts tab (ProductPartsList at the top of it) is hidden
// for now (explorerTabs.js), so the Summary is where the parts list is.
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  generatePositionRbd, getDesignChanges, getPartStructure, getProduct, listProductItems, listRbds,
} from "../api.js";
import { behindText, revisionRows } from "../designApply.js";
import Section from "./ui/Section.jsx";
import { useConfirm } from "./ConfirmProvider.jsx";
import RedundancyAsk from "./RedundancyAsk.jsx";
import { useViewOnly } from "./MaintenanceDoor.jsx";
import { arrangementsFrom, askProblem } from "../redundancyAsk.js";
import { fmtDate, fmtDated } from "./MaintenanceParts.jsx";
import { RollupCard, StructureTree } from "./MaintenanceStructure.jsx";
import ItemReadings from "./ItemReadings.jsx";
import { BuildItemModal, DesignReports } from "./ProductPanels.jsx";
import TreeSummary from "./TreeSummary.jsx";
import { newPredictionPath } from "../predictions.js";
import {
  builtText, hoursText, itemPagePath, itemTreePath, itemsBuiltText, productRbds, revText,
} from "../products.js";
import "../views/MaintenanceProducts.css";
import LoadFailed from "./LoadFailed.jsx";
import Loading from "./ui/Loading.jsx";
import Button from "./ui/Button.jsx";
import { TimedOut, withTimeout } from "../timeout.js";
import Panel from "./Panel.jsx";
import { formatCount } from "../format.js";
import EmptyState from "./ui/EmptyState.jsx";

// How long Make an RBD waits before it gives up and offers Try again.
const MAKE_WAIT_MS = 60000;
const MAKE_LATE = "Making the RBD took more than a minute, so it stopped waiting. The server may be busy. "
  + "Try again: it checks first, so if the RBD was made after all, it offers that one rather than a second copy.";

const quiet = (text) => <span className="text-muted sm">{text}</span>;

function useProduct(id, version) {
  const [state, setState] = useState({ id: null, product: null, error: null });
  useEffect(() => {
    let live = true;
    getProduct(id).then((product) => live && setState({ id, product, error: null }))
      .catch((e) => live && setState({ id, product: null, error: e.message }));
    return () => { live = false; };
  }, [id, version]);
  return state.id === id ? state : { id, product: null, error: null };
}

function ProductFacts({ product }) {
  const rows = [
    ["Revision", product.rev ? revText(product.rev) : quiet("None")],
    ["Part", product.part ? <><Link to={`/asset-register/parts/${product.part.id}`}>{product.part.part_number}</Link>
      <span className="text-muted xs td-sub">{product.part.name}</span></> : quiet("No part yet")],
    ["Positions", formatCount(product.positions || 0)],
    ["Items built", itemsBuiltText(product.items_built, product.items_of_part)],
    ["Open failure reports", product.open_reports ? formatCount(product.open_reports) : quiet("None")],
  ];
  return (
    <Section title="Facts">
      <dl className="td-kv">
        {rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
      </dl>
    </Section>
  );
}

// The items built from the product: serial, revision, how far behind the design (a count of its
// changes not on the item, which opens Apply to built items for it), hours, where, open reports;
// then the readings (`children`), what a new item needs next, and the design's revisions.
function BuiltItems({ product, version, onBuild, children }) {
  const [data, setData] = useState(null);
  const [changes, setChanges] = useState(null);
  const [error, setError] = useState(null);
  const [, setParams] = useSearchParams();
  useEffect(() => {
    listProductItems(product.id).then(setData).catch((e) => setError(e.message));
    // Behind the design and the revisions: left out quietly if they can't be read.
    getDesignChanges(product.id).then(setChanges).catch(() => setChanges(null));
  }, [product.id, version]);
  const rows = data?.items || [];
  const hours = rows.some((r) => r.hours?.value != null); // each item's own meter; its parts' are under Readings
  const behind = new Map((changes?.items || []).map((r) => [r.top_position_id, r.behind]));
  const openApply = (top) => setParams((q) => { q.set("apply", product.id); q.set("applyitem", top); return q; });
  return (
    <>
    <Section title="Built items" count={rows.length || null} id="built-items"
             action={onBuild ? { label: "Build an item…", onClick: onBuild } : null}>
      {error ? <p className="field-error" role="alert">The items didn't load: {error}</p>
        : !data ? <Loading inline as="p" />
        : rows.length === 0 ? (
          <EmptyState inline>No items built yet. Build one for each serial number: it copies this structure into the
            item's own tree, so its fitments, readings and failure reports are its own and roll up here.</EmptyState>
        ) : (
          <div className="maint-scroll">
            <table className="table">
              <thead><tr><th>Serial</th><th>Revision</th><th className="num">Behind the design</th>{hours && <th className="num">Hours</th>}<th>Where</th><th className="num">Open failure reports</th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.top_position_id}>
                    <td><Link to={itemTreePath(r.top_position_id)}>{r.serial || "(no serial)"}</Link>
                      <div className="text-muted sm">{r.item && <Link to={itemPagePath(r.item.id)}>Its details</Link>}
                        {r.built?.precision === "unknown" ? " · build date unknown"
                          : r.built_on && ` · built ${fmtDated(r.built?.on || r.built_on, r.built?.precision)}`}</div></td>
                    <td data-label="Revision">{r.rev || <span className="text-muted sm">—</span>}</td>
                    <td className="num" data-label="Behind the design">{behind.get(r.top_position_id)
                      ? <button type="button" className="plain link" onClick={() => openApply(r.top_position_id)}>
                          {behindText(behind.get(r.top_position_id))} ›</button>
                      : <span className="text-muted sm">{behindText(0)}</span>}</td>
                    {hours && <td className="num" data-label="Hours">{hoursText(r.hours)}</td>}
                    <td data-label="Where" className="text-muted sm">{r.location?.display || "Not at a location"}</td>
                    <td className="num" data-label="Open failure reports">{r.open_reports > 0
                      ? <Link to={`${itemTreePath(r.top_position_id)}&tab=reports`}>{r.open_reports}</Link> : <span className="text-muted sm">0</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
    </Section>
    {children}
      {changes?.revisions?.length > 0 && (
        <Section title="Revisions" count={changes.revisions.length} id="design-revisions">
          <div className="maint-scroll">
            <table className="table table-compact">
              <thead><tr><th>Revision</th><th>Made</th><th>What changed</th><th className="num">Items on it</th></tr></thead>
              <tbody>
                {revisionRows(changes.revisions).map((r) => (
                  <tr key={r.rev}><td>{r.rev}</td><td>{r.on ? fmtDate(r.on) : "—"}</td>
                    <td className="text-muted sm">{r.note || "—"}</td><td className="num">{r.items}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}
    </>
  );
}

// The product's bill of materials, on its Summary: its part and what that's
// made of, as designed (no stock), with the quantities rolled up. Where the
// parts list is while the tree's Parts tab is hidden.
function BillOfMaterials({ product }) {
  const navigate = useNavigate();
  const [structure, setStructure] = useState(null);
  const [error, setError] = useState(null);
  const part = product.part;
  useEffect(() => {
    if (!part?.id) return undefined;
    let live = true;
    getPartStructure(part.id).then((d) => live && setStructure(d)).catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [part?.id, part?.name]);
  const empty = !(structure?.tree?.children || []).length;
  return (
    <Section title="Bill of materials" id="bill-of-materials"
             action={part ? { label: "Change it…", onClick: () => navigate(`/asset-register/parts/${part.id}`), ariaLabel: `Change it on ${part.part_number}'s page` } : null}
             tip="The parts list: the structure of the product's part, as designed. Add or change what goes in it on the part's page.">
      {!part ? (
        <p className="text-muted sm m-0">This product has no part yet, so it has no bill of materials.</p>
      ) : error ? <p className="field-error" role="alert">The bill of materials didn't load: {error}</p>
        : !structure ? <Loading inline as="p" />
        : empty ? <EmptyState inline>Nothing inside {part.part_number} yet: add what goes in it on the part's page.</EmptyState>
        : (
          <>
            <p className="text-muted sm m-0">As designed: what {part.part_number} ({part.name}) is made of.</p>
            <div className="maint-scroll"><StructureTree tree={structure.tree} /></div>
            <RollupCard structure={structure} design designId={product.id} rev={product.rev} />
          </>
        )}
    </Section>
  );
}

// The analyses of the design: its RBDs (made from its structure, or named
// after it), Make an RBD from this structure, and a reliability prediction.
function Analyses({ product }) {
  const viewOnly = useViewOnly();
  const navigate = useNavigate();
  const confirm = useConfirm();
  const [rbds, setRbds] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  // Look-alike positions to ask about first (null: not asked yet), and the answers.
  const [sets, setSets] = useState(null);
  const [answers, setAnswers] = useState({});
  const [tried, setTried] = useState(false);
  // The RBD made from this structure before ({rbd_id, name, updated_at, ask}): it's never
  // overwritten unasked. `mode`: what was chosen for it (copy or rebuild), carried through the ask.
  const [found, setFound] = useState(null);
  const [mode, setMode] = useState(null);
  useEffect(() => {
    listRbds().then((d) => setRbds(productRbds(product, d.rbds || []))).catch((e) => setError(e.message));
  }, [product]);
  // `timedOut`: the last try gave up waiting, so the error offers Try again.
  const [timedOut, setTimedOut] = useState(false);
  const fail = (e) => {
    const late = e instanceof TimedOut;
    setTimedOut(late);
    setError(late ? e.message : `The RBD wasn't made: ${e.message}`);
    setBusy(false);
  };
  // Every call gives up after MAKE_WAIT_MS, so "Making…" never stays for good (a build takes about a second).
  const ask = (body) => withTimeout((signal) => generatePositionRbd(product.id, body, { signal }), MAKE_WAIT_MS, MAKE_LATE);
  const make = (arrangements = [], existing = mode) => ask({
    ...(arrangements.length ? { arrangements } : {}), ...(existing ? { existing } : {}),
  }).then((r) => navigate(`/systems/b/${r.rbd_id}`)).catch(fail);
  const unanswered = sets ? askProblem(sets, answers) : null;
  const reset = () => { setSets(null); setAnswers({}); setTried(false); setFound(null); setMode(null); };
  // Copy or rebuild the one made before: the look-alikes are asked about first, as for a new one.
  const go = (existing) => {
    const ask = found?.ask || [];
    setFound(null); setMode(existing);
    if (ask.length) { setSets(ask); return; }
    setBusy(true);
    make([], existing);
  };
  const rebuild = async () => {
    const ok = await confirm({
      title: "Rebuild the RBD from the structure?",
      body: `“${found.name}” is drawn again from ${product.name}'s structure. Everything changed on it since it was `
        + "made is lost: repairable or not, repair times, costs, models set on blocks, wiring and layout. "
        + "To keep them, make a new copy instead.",
      confirmLabel: "Rebuild and replace my edits",
    });
    if (ok) go("rebuild");
  };
  const derive = () => {
    setError(null);
    setTimedOut(false);
    if (sets?.length) {
      setTried(true);
      if (unanswered) return;
      setBusy(true);
      make(arrangementsFrom(sets, answers));
      return;
    }
    setBusy(true);
    ask({ check: true }).then((r) => {
      setBusy(false);
      if (r.existing) { setFound({ ...r.existing, ask: r.ask || [] }); return; }
      if (r.ask?.length) { setSets(r.ask); return; }
      setBusy(true);
      make();
    }).catch(fail);
  };
  // After a timeout: check first (the build may have finished after all), then carry on
  // from where it stopped, with the look-alikes' answers kept.
  const retry = () => {
    setError(null);
    setTimedOut(false);
    setBusy(true);
    ask({ check: true }).then((r) => {
      setBusy(false);
      if (r.existing && !mode) { setSets(null); setFound({ ...r.existing, ask: r.ask || [] }); return; }
      if (sets?.length) { derive(); return; }
      if (r.ask?.length) { setSets(r.ask); return; }
      setBusy(true);
      make();
    }).catch(fail);
  };
  return (
    <Section title="Analyses of this design" count={rbds?.length || null} id="design-analysis">
      {error && <p className="field-error" role="alert">{error}</p>}
      {timedOut && !busy && (
        <div className="maint-row"><Button variant="secondary" size="sm" onClick={retry}>Try again</Button></div>
      )}
      {rbds === null ? (!error && <Loading inline as="p" />) : rbds.length === 0 ? (
        <EmptyState inline>No RBD of this product yet.</EmptyState>
      ) : (
        <ul className="pp-links">
          {rbds.map((r) => (
            <li key={r.id}><Link className="link quiet" to={`/systems/b/${r.id}`}>{r.name}</Link>
              {r.updated_at && <span className="text-muted sm"> · updated {fmtDate(r.updated_at)}</span>}</li>
          ))}
        </ul>
      )}
      {found && (
        <div className="pp-existing" role="group" aria-label="An RBD from this structure exists">
          <p>An RBD was made from this structure before: <Link to={`/systems/b/${found.rbd_id}`}>{found.name}</Link>
            {found.updated_at && <span className="text-muted"> · updated {fmtDate(found.updated_at)}</span>}.
            {" "}Open it to keep your edits, or make a new copy beside it.</p>
          <div className="maint-row">
            <button type="button" className="sm" onClick={() => navigate(`/systems/b/${found.rbd_id}`)}>
              Open the existing RBD</button>
            <button type="button" className="secondary sm" onClick={() => go("copy")}>Make a new copy</button>
            <button type="button" className="secondary danger sm" onClick={rebuild}>Rebuild it (replaces your edits)…</button>
            <button type="button" className="ghost sm" onClick={reset}>Cancel</button>
          </div>
        </div>
      )}
      {sets?.length > 0 && (
        <RedundancyAsk sets={sets} answers={answers} onChange={setAnswers} disabled={busy} tried={tried} />
      )}
      <div className="maint-row">
        {!found && (
          <button type="button" className="secondary sm" onClick={derive} disabled={!!viewOnly || busy}>
            {busy ? "Making…" : !sets?.length ? "Make an RBD from this structure"
              : mode === "copy" ? "Make the copy" : mode === "rebuild" ? "Rebuild the RBD" : "Make the RBD"}</button>
        )}
        {sets?.length > 0 && (
          <button type="button" className="secondary sm" disabled={busy} onClick={reset}>Cancel</button>
        )}
        <button type="button" className="secondary sm" onClick={() => navigate(newPredictionPath({ product: product.id }))}>
          New prediction from its parts list
        </button>
      </div>
      <p className="text-muted sm m-0">Making an RBD turns each part directly under {product.name} into a block, wired by its connections
        and redundancy sets. Each block takes its position's model (or its class's, or its parts-count rate; a part made of
        others becomes a sub-system); only one with none of these gets a placeholder, which the RBD says. Parts that look
        alike are asked about first. Making it again never changes the one you have unless you choose to rebuild it. A prediction is
        a parts count from handbook base rates, for a design with no failure data yet.</p>
    </Section>
  );
}

// The product's own row: its Summary.
export default function ProductSummary({ row, version: treeVersion = 0, actions = [], ...props }) {
  const [version, setVersion] = useState(0);
  const viewOnly = useViewOnly();
  const [building, setBuilding] = useState(false);
  const [said, setSaid] = useState(null);
  const { product, error } = useProduct(row.key, `${treeVersion}:${version}`);
  const built = useCallback((out) => {
    setBuilding(false);
    setSaid(builtText(out));
    setVersion((v) => v + 1);
  }, []);
  const facts = error ? <p className="field-error" role="alert">The product didn't load: {error}</p>
    : product ? <ProductFacts product={product} /> : <Loading inline as="p" />;
  return (
    <>
      {/* Build an item… is the Built items section's button here, not a footer one. */}
      <TreeSummary row={row} {...props} version={treeVersion} actions={actions.filter((a) => a.id !== "build-item")} design facts={facts}>
        {said && <p className="pp-said" role="status">{said}</p>}
        {product && (
          <>
            <BuiltItems product={product} version={version} onBuild={viewOnly ? null : () => setBuilding(true)}>
              <ItemReadings productId={product.id} version={`${treeVersion}:${version}`} onSaved={() => setVersion((v) => v + 1)} />
            </BuiltItems>
            <Section title="Failure reports on the built items" count={product.open_reports || null} id="design-reports"
                     tip="A report is about an item, filed on its tree; here they roll up to the design.">
              <DesignReports positionId={product.id} />
            </Section>
            <BillOfMaterials product={product} />
            <Analyses product={product} />
          </>
        )}
      </TreeSummary>
      {building && product && <BuildItemModal product={product} onClose={() => setBuilding(false)} onDone={built} />}
    </>
  );
}

// The product's parts list: its part and what it's made of (the top of the
// Parts tab on the product's own row).
export function ProductPartsList({ productId }) {
  const { product, error: productError } = useProduct(productId, 0);
  const [structure, setStructure] = useState(null);
  const [error, setError] = useState(null);
  const part = product?.part;
  useEffect(() => {
    if (part?.id) getPartStructure(part.id).then(setStructure).catch((e) => setError(e.message));
  }, [part?.id, part?.name]);
  if (productError) return <LoadFailed what="Couldn't load the product." error={productError} />;
  if (!product) return <Loading card />;
  if (!part) {
    return (
      <EmptyState level={2} title="No part yet"
                  body="The parts list is the bill of materials of the product's part. This product has no part yet: make one with New part below, then give it to the product." />
    );
  }
  if (error) return <LoadFailed what="Couldn't load the parts list." error={error} />;
  if (!structure) return <Loading card />;
  const empty = !(structure.tree?.children || []).length;
  return (
    <>
      <Panel.Section title="Parts list" headingLevel={2} page aside={<><Link to={`/asset-register/parts/${part.id}`}>Change it on {part.part_number}'s page</Link></>}>
        <p className="text-muted">As designed: the structure of the product's part, {part.part_number} ({part.name}).</p>
        {empty ? <p>Nothing inside {part.part_number} yet: add what goes in it on the part's page, or import a BOM below.</p>
          : <div className="maint-scroll"><StructureTree tree={structure.tree} /></div>}
      </Panel.Section>
      {!empty && <RollupCard structure={structure} design designId={productId} rev={product.rev} />}
    </>
  );
}
