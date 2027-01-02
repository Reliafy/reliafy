import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { getTaskLsa, setTradeRate } from "../api.js";
import { saveErrorText } from "../confirm.js";
import { costWhere, money, needsUnfinished } from "../lsaTab.js";
import { workspaceCurrency } from "../money.js";
import { explorerHere } from "../products.js";
import { workedCostLine } from "../taskCosts.js";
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

// A pick, a tick or a line taken out is kept after a moment, so a few in a row go together.
const SOON = 400;
const isTyping = (el) => !!el?.matches?.("input:not([type=checkbox]):not([type=radio]), textarea");

// A task's cost and what it needs, in its details on the RCM tab (Derryn, 23 Nov 2026: "Logistics and
// Cost must also be in the Maintenance task panel: the same data and the same component"): the same
// fold-outs as the Maintenance tab's task panel (TaskExtras), filled in here with the same fields
// (TaskNeeds), so writing up a job doesn't mean a trip to the other tab and back. It saves as you go,
// as every answer over it does: a box as you leave it (or press Enter), a pick at once, with the same
// "✓ Saved" by its label. A line that isn't finished says what it wants, and one the server refuses
// stays as typed, with why and a way to try again.
//   ops.editTask     saves them (and reads the RCM again)
//   onLost           (why) a save refused once these details have gone
//   dirtyRef         set while something typed can't be saved yet, so leaving asks first
//   toolsAt, onSaved `toolsAt` goes up when the task's tools changed elsewhere in these details (the measuring
//                    point it reads is a tool line): they're read again under what's typed; onSaved says so back
export default function RcmTaskNeeds({ taskId, positionId, ops, readOnly = false, onLost = null, dirtyRef = null, toolsAt = 0, onSaved = null }) {
  // On a product's page the link stays there (its design's record); elsewhere the Explorer's.
  const location = useLocation();
  const [state, setState] = useState({ data: null, error: null });
  const [start, setStart] = useState(null); // the first read: what the fields start from
  const [open, setOpen] = useState({});
  const [cost, setCost] = useState("");
  const [kept, setKept] = useState(null); // the cost each time as saved
  const [rates, setRates] = useState({});
  const [saved, setSaved] = useState(0);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const read = () => getTaskLsa(taskId).then((data) => { if (alive.current) setState({ data, error: null }); return data; });
  useEffect(() => {
    let on = true;
    read().then((data) => {
      if (!on) return;
      setStart(data);
      setCost(data.task.cost?.typed != null ? String(data.task.cost.typed) : "");
      setKept(data.task.cost?.typed ?? null);
      setRates({});
    }, (e) => { if (on) setState({ data: null, error: e.message || "It didn't load." }); });
    return () => { on = false; };
  }, [taskId]); // eslint-disable-line react-hooks/exhaustive-deps
  const { data, error } = state;
  const needs = useNeeds(start);
  const seen = useRef(toolsAt);
  useEffect(() => {
    if (seen.current === toolsAt) return;
    seen.current = toolsAt;
    read().then((newer) => { if (alive.current) needs.rebase(newer); }).catch(() => {}); // saving reads it again
  }, [toolsAt]); // eslint-disable-line react-hooks/exhaustive-deps
  const task = data?.task || null;
  const lsa = task?.cost?.lsa || {};
  const can = !readOnly && !!ops?.editTask;
  const costChanged = !!task && amount(cost) !== kept;
  const changed = can && needs.ready && (costChanged || Object.values(rates).some((v) => v !== "") || Object.keys(needs.body()).length > 0);
  const problem = badAmount(cost) || Object.values(rates).some(badAmount) ? "Enter the costs as numbers, 0 or more." : needsUnfinished(needs.draft);
  const send = useSendOnce(async () => {
    const given = amount(cost);
    let body;
    try {
      body = needs.rebase(await getTaskLsa(taskId)); // never an old list of tools over a newer one
      for (const [trade, rate] of Object.entries(rates)) if (rate !== "") await setTradeRate(trade, Number(rate));
      await ops.editTask(taskId, { ...body, ...(costChanged ? { cost: given } : {}) });
    } catch (e) {
      const why = saveErrorText(e, { offline: navigator.onLine === false });
      if (!alive.current) onLost?.(why); // another row is open: there's no field left to say it under
      throw new Error(why);
    }
    // Once it's really saved, so not when a rule sent it for approval instead.
    return () => {
      if (!alive.current) return;
      needs.markSaved(body);
      setKept(given);
      setRates((now) => Object.fromEntries(Object.entries(now).filter(([k, v]) => v !== rates[k])));
      setSaved((n) => n + 1);
      if (body.resources?.tools !== undefined) onSaved?.();
      read().catch(() => {}); // its cost worked out again
    };
  }, changed && !problem);
  // Sent for approval: what was typed stays as it was asked for, and leaving loses nothing.
  const asked = !!send.failure?.sentForApproval;
  // Only what can't be saved is worth asking about on the way out: the rest is sent as the focus leaves it.
  const stuck = changed && (!!problem || (!!send.error && !asked));
  useEffect(() => { if (dirtyRef) dirtyRef.current = stuck; }, [dirtyRef, stuck]);
  useEffect(() => () => { if (dirtyRef) dirtyRef.current = false; }, [dirtyRef]);
  const tried = useRef(""); // what was sent last: refused, it waits for a change or Try again
  const box = useRef(null);
  const typedKey = changed ? JSON.stringify([needs.body(), cost, rates]) : "";
  const owed = useRef(false); // a box left while the save before it was still going: it goes next
  const submit = () => {
    owed.current = send.busy;
    if (send.busy) return;
    tried.current = typedKey;
    send.submit();
  };
  // A box being typed in is sent as it's left (onBlur), so half a number isn't; anything else, soon.
  useEffect(() => {
    if (!typedKey || problem || send.busy || (send.error && tried.current === typedKey)) return undefined;
    if (owed.current) { submit(); return undefined; }
    if (box.current?.contains(document.activeElement) && isTyping(document.activeElement)) return undefined;
    const t = setTimeout(submit, SOON);
    return () => clearTimeout(t);
  }, [typedKey, !!problem, send.busy]); // eslint-disable-line react-hooks/exhaustive-deps
  const onBlur = (e) => { if (isTyping(e.target)) submit(); };
  const onKeyDown = (e) => { if (e.key === "Enter" && e.target.matches("input")) submit(); };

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
  const off = !can;
  const missing = (lsa.missing_rates || []).filter((t) => t !== "no trade");
  const { draft } = needs;
  // Opened with nothing in it, Labour and Parts start on a line to fill in (a blank one is never saved).
  const toggle = (k, o) => {
    setOpen((x) => ({ ...x, [k]: o }));
    if (o && !off && k === "labour" && !draft.labour.length) needs.set("labour", [{ trade: "", people: "1", hours: "" }]);
    if (o && !off && k === "parts" && !draft.spares.length) needs.set("spares", [{ part_id: "", name: "", qty: "1", part_number: "" }]);
  };
  return (
    <section className="rw-sg rw-logistics" aria-label="Cost and needs" ref={box} onBlur={onBlur} onKeyDown={onKeyDown}>
      <StepLabel saved={saved}>Cost and needs</StepLabel>
      <div className="rw-sc rim-tcell">
        <TaskExtras open={open} onToggle={toggle} items={[
          { key: "labour", title: "Labour", summary: labourWords(draft.labour), body: <LabourRows data={data} needs={needs} disabled={off} /> },
          { key: "parts", title: "Parts", summary: partWords(draft.spares), body: <SparesRows data={data} needs={needs} disabled={off} /> },
          { key: "needs", title: "Tools, permits and method", summary: needsTotals(task.resources || {}), body: <NeedsBody data={data} needs={needs} disabled={off} inRcm /> },
          { key: "cost", title: "Cost", summary: costWords(cost) || workedCostLine(task.cost, money), body: (
            <>
              <Field label="Each time" optional help={cost !== "" && lsa.amount != null ? `Blank: ${money(lsa.amount)}, from its labour and parts.` : null}>
                <QuantityInput label="Cost each time" min="0" value={cost} suffix={workspaceCurrency()} chars={7} disabled={off} onChange={setCost} />
              </Field>
              <p className="field-help" role="note">{costWhere(task.cost)}</p>
              {cost === "" && <RateBoxes trades={missing} rates={rates} onRates={setRates} disabled={off} />}
            </>
          ) },
        ]} />
        {asked ? <p className="text-muted sm m-0" role="status">{send.error}</p> : send.error ? (
          <div className="cluster gap-2">
            <p className="field-error m-0" role="alert">{send.error}</p>
            <Button size="sm" variant="secondary" onClick={submit} disabled={send.busy}>Try again</Button>
          </div>
        ) : changed && problem && <p className="text-muted sm m-0" role="status">{problem}</p>}
        <Link className="rim-quietgo text-muted sm" to={explorerHere(location.pathname, location.search, { sel: positionId, tab: "maintenance", mtask: taskId })}>
          Open in Maintenance ›
        </Link>
      </div>
    </section>
  );
}
