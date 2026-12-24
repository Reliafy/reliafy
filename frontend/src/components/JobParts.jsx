import { useEffect, useState } from "react";
import { getJobParts, listMaintenanceParts, planJobPart } from "../api.js";
import { isOpenOrder } from "../maintenanceOrders.js";
import { amount, insteadOf, jobPartState, jobStoreText, partPath, shelvesOf, showsJobParts } from "../stores.js";
import { RowActions, RowLink } from "./LibRows.jsx";
import Panel from "./Panel.jsx";
import { PlanPartModal, StoreChoiceModal } from "./StoreForms.jsx";
import { useViewOnly } from "./MaintenanceDoor.jsx";
import Button from "./ui/Button.jsx";
import Callout from "./ui/Callout.jsx";
import Chip from "./ui/Chip.jsx";
import EmptyState from "./ui/EmptyState.jsx";

// The parts a job is planned to use: how many, how many are left to find, and whether its store has them
// in time. Shown only where parts are kept in a store. What's been used is recorded under Labour, parts
// and costs, as ever.
export default function JobParts({ wo }) {
  const viewOnly = useViewOnly();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [failed, setFailed] = useState(null);
  const [modal, setModal] = useState(null);
  const [parts, setParts] = useState([]);
  // Read again with the job: a part recorded on it, a line answered, a date moved.
  useEffect(() => {
    let live = true;
    getJobParts(wo.id).then((d) => live && setData(d)).catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [wo]);
  const open = isOpenOrder(wo);
  if (error) return <Callout tone="danger">Couldn&apos;t check the parts against the stores: {error}</Callout>;
  if (!showsJobParts(data, open)) return null;
  const can = open && !viewOnly;
  const done = (d) => { setData(d); setModal(null); setFailed(null); };
  const plan = () => { setModal({ is: "plan" }); listMaintenanceParts().then((d) => setParts(d.parts)).catch(() => {}); };
  const actions = (r) => [
    { id: "many", label: "Change how many…", onSelect: () => setModal({ is: "plan", row: r }) },
    r.own && { id: "usual", label: r.tasks.length ? "Go back to what its tasks say" : "Take it off this job",
      onSelect: () => planJobPart(wo.id, r.part.id, null).then(done).catch((e) => setFailed(e.message)) },
  ].filter(Boolean);
  return (
    <Panel.Section title="Parts it needs" headingLevel={2} page aside={can ? <div className="maint-row mt-0">
      <button className="secondary" onClick={plan}>Plan a part</button></div> : null}>
      {open && (
        <p className="text-muted">{jobStoreText(data)}{" "}
          {can && (data.stores.length > 1 || !data.store) && <Button variant="link" size="sm" className="quiet" aria-label={data.store ? "Change the store" : undefined}
                  onClick={() => setModal({ is: "store" })}>{data.store ? "Change" : "Choose a store"}</Button>}</p>
      )}
      {failed && <Callout tone="danger">{failed}</Callout>}
      {data.parts.length === 0 ? <EmptyState inline>No parts planned for this job.</EmptyState> : (
        <div className="lib list-rows maint-scroll"><table className="table">
          <thead><tr><th>Part</th><th className="num">Planned</th><th className="num">Used</th>{open && <><th className="num">Still needed</th><th>In the store</th></>}
            {can && <th><span className="sr-only">Actions</span></th>}</tr></thead>
          <tbody>{data.parts.map((r) => <JobPart key={r.part.id} r={r} open={open} actions={can ? actions(r) : null} />)}</tbody>
        </table></div>
      )}
      {data.unnamed.length > 0 && (
        <p className="text-muted">Its tasks also name in words: {data.unnamed.map((n) => n.name).join(", ")}. Link them to the catalogue to check them against the stores.</p>
      )}
      {modal?.is === "plan" && <PlanPartModal jobId={wo.id} row={modal.row} parts={parts} onClose={() => setModal(null)} onDone={done} />}
      {modal?.is === "store" && (
        <StoreChoiceModal title="Where this job's parts come from" usual="The usual one for where it is" value={data.store?.how === "chosen" ? data.store.id : ""}
                          stores={data.stores} jobId={wo.id} onClose={() => setModal(null)} onDone={done} />
      )}
    </Panel.Section>
  );
}

function JobPart({ r, open, actions }) {
  const state = jobPartState(r);
  const shelf = shelvesOf(r);
  const instead = insteadOf(r);
  return (
    <tr>
      <td><RowLink to={partPath(r.part.id)}>{r.part.part_number} {r.part.name}</RowLink>
        {(r.own || instead) && <div className="text-muted sm">{[r.own && "Set for this job", instead && `use ${instead}, which took its place`].filter(Boolean).join(" · ")}</div>}</td>
      <td className="num" data-label="Planned">{amount(r.planned, r.part)}</td>
      <td className="num" data-label="Used">{amount(r.used, r.part)}</td>
      {open && (
        <>
          <td className="num" data-label="Still needed">{amount(r.left, r.part)}</td>
          <td><Chip tone={state.tone}>{state.text}</Chip>
            {(shelf || state.more) && <span className="text-muted sm"> {[shelf, state.more].filter(Boolean).join(" · ")}</span>}</td>
        </>
      )}
      {actions && <RowActions name={r.part.part_number} actions={actions} />}
    </tr>
  );
}
