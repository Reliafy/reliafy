import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { getTaskLsa, setTradeRate } from "../api.js";
import { saveErrorText } from "../confirm.js";
import { costWhere, money } from "../lsaTab.js";
import { workspaceCurrency } from "../money.js";
import { explorerHere } from "../products.js";
import { costWords, labourWords, partWords } from "../taskExtras.js";
import { StepLabel } from "./RcmModeTasks.jsx";
import RateBoxes from "./RateBoxes.jsx";
import TaskExtras from "./TaskExtras.jsx";
import NeedsBody, { LabourRows, SparesRows, needsTotals, useNeeds } from "./TaskNeeds.jsx";
import Button from "./ui/Button.jsx";
import Field from "./ui/Field.jsx";
import Loading from "./ui/Loading.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { useSendOnce } from "./ui/useSendOnce.js";

const amount = (v) => (v === "" || v == null ? null : Number(v));
const badAmount = (v) => v !== "" && !(Number(v) >= 0);

// A task's cost and what it needs, in its details on the RCM tab (Derryn, 23 Nov 2026: "Logistics and
// Cost must also be in the Maintenance task panel: the same data and the same component"): the same
// fold-outs as the Maintenance tab's task panel (TaskExtras), filled in here with the same fields
// (TaskNeeds), so writing up a job doesn't mean a trip to the other tab and back. Nothing is saved
// until Save, which comes up under the fold-outs once something in them has changed.
//   ops.editTask     saves them (and reads the RCM again)
//   dirtyRef         set while something typed isn't saved, so leaving asks first
export default function RcmTaskNeeds({ taskId, positionId, ops, readOnly = false, onSaid, dirtyRef = null }) {
  // On a product's page the link stays there (its design's record); elsewhere the Explorer's.
  const location = useLocation();
  const [state, setState] = useState({ data: null, error: null });
  const [tick, setTick] = useState(0);
  const [open, setOpen] = useState({});
  const [cost, setCost] = useState("");
  const [rates, setRates] = useState({});
  useEffect(() => {
    let on = true;
    getTaskLsa(taskId).then((data) => {
      if (!on) return;
      setState({ data, error: null });
      setCost(data.task.cost?.typed != null ? String(data.task.cost.typed) : "");
      setRates({});
    }, (e) => { if (on) setState({ data: null, error: e.message || "It didn't load." }); });
    return () => { on = false; };
  }, [taskId, tick]);
  const { data, error } = state;
  const needs = useNeeds(data);
  const task = data?.task || null;
  const typed = task?.cost?.typed ?? null;
  const lsa = task?.cost?.lsa || {};
  const can = !readOnly && !!ops?.editTask;
  const costChanged = !!task && amount(cost) !== typed;
  const changed = can && needs.ready && (costChanged || Object.values(rates).some((v) => v !== "") || Object.keys(needs.body()).length > 0);
  const problem = badAmount(cost) || Object.values(rates).some(badAmount) ? "Enter the costs as numbers, 0 or more." : null;
  useEffect(() => { if (dirtyRef) dirtyRef.current = changed; }, [dirtyRef, changed]);
  useEffect(() => () => { if (dirtyRef) dirtyRef.current = false; }, [dirtyRef]);
  const send = useSendOnce(async () => {
    try {
      for (const [trade, rate] of Object.entries(rates)) if (rate !== "") await setTradeRate(trade, Number(rate));
      await ops.editTask(taskId, { ...needs.body(), ...(costChanged ? { cost: amount(cost) } : {}) });
    } catch (e) {
      throw new Error(saveErrorText(e, { offline: navigator.onLine === false }));
    }
    if (dirtyRef) dirtyRef.current = false;
    setTick((t) => t + 1);
    onSaid?.("Saved what the task needs.");
  }, !problem);
  const undo = () => setState((s) => ({ ...s, data: { ...s.data } })); // the draft starts again from what's saved
  const cancel = () => { undo(); setCost(typed != null ? String(typed) : ""); setRates({}); };

  if (!data || !needs.ready) {
    return (
      <section className="rw-sg rw-logistics" aria-label="Cost and needs">
        <StepLabel>Cost and needs</StepLabel>
        <div className="rw-sc rim-tcell">
          {error ? <p className="text-muted sm wrap-anywhere m-0">Couldn&apos;t read it: {error}</p> : <Loading inline as="p" label="Reading…" />}
        </div>
      </section>
    );
  }
  const off = !can || send.busy;
  const missing = (lsa.missing_rates || []).filter((t) => t !== "no trade");
  const { draft } = needs;
  // Opened with nothing in it, Labour and Parts start on a line to fill in (a blank one is never saved).
  const toggle = (k, o) => {
    setOpen((x) => ({ ...x, [k]: o }));
    if (o && !off && k === "labour" && !draft.labour.length) needs.set("labour", [{ trade: "", people: "1", hours: "" }]);
    if (o && !off && k === "parts" && !draft.spares.length) needs.set("spares", [{ part_id: "", name: "", qty: "1", part_number: "" }]);
  };
  return (
    <section className="rw-sg rw-logistics" aria-label="Cost and needs">
      <StepLabel>Cost and needs</StepLabel>
      <div className="rw-sc rim-tcell">
        <TaskExtras open={open} onToggle={toggle} items={[
          { key: "labour", title: "Labour", summary: labourWords(draft.labour), body: <LabourRows data={data} needs={needs} disabled={off} /> },
          { key: "parts", title: "Parts", summary: partWords(draft.spares), body: <SparesRows data={data} needs={needs} disabled={off} /> },
          { key: "needs", title: "Tools, permits and method", summary: needsTotals(task.resources || {}), body: <NeedsBody data={data} needs={needs} disabled={off} inRcm /> },
          { key: "cost", title: "Cost", summary: costWords(cost) || (lsa.amount != null ? `${money(lsa.amount)} each time, from its labour and parts` : ""), body: (
            <>
              <Field label="Each time" optional help={cost !== "" && lsa.amount != null ? `Blank: ${money(lsa.amount)}, from its labour and parts.` : null}>
                <QuantityInput label="Cost each time" min="0" value={cost} suffix={workspaceCurrency()} chars={7} disabled={off} onChange={setCost} />
              </Field>
              <p className="field-help" role="note">{costWhere(task.cost)}</p>
              {cost === "" && <RateBoxes trades={missing} rates={rates} onRates={setRates} disabled={off} />}
            </>
          ) },
        ]} />
        {(send.error || problem) && <p className="field-error" role="alert">{send.error || problem}</p>}
        {changed && (
          <div className="actions justify-start mt-2">
            <Button size="sm" onClick={send.submit} disabled={send.busy || !!problem}>{send.busy ? "Saving…" : "Save"}</Button>
            <Button size="sm" variant="secondary" onClick={cancel} disabled={send.busy}>Cancel</Button>
          </div>
        )}
        <Link className="rim-quietgo text-muted sm" to={explorerHere(location.pathname, location.search, { sel: positionId, tab: "maintenance", mtask: taskId })}>
          Open in Maintenance ›
        </Link>
      </div>
    </section>
  );
}
