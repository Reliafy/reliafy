import { useEffect, useState } from "react";
import { taskValue } from "../api.js";
import { workspaceCurrency } from "../money.js";
import { horizonText } from "../horizon.js";
import { valueBody, valueDetails, valueNote, valueTiles } from "../taskValue.js";
import Horizon from "./ui/Horizon.jsx";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import Loading from "./ui/Loading.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import Section from "./ui/Section.jsx";

const PRESETS = [{ value: 12, unit: "months" }, { value: 36, unit: "months" }];
const MAX = { value: 120, unit: "months" };

// The value of a replace task at its interval now, in Optimise's pane (task_value.py): what it saves
// against not doing it over a window from today, as labelled numbers with a range across the model's
// 90% parameter bounds. `body` is what Optimise worked the answer out from (bodyFor), so the two agree;
// it's read again when that changes (after "Calculate again").
export default function TaskValue({ taskId, body, ready }) {
  const [horizon, setHorizon] = useState({ value: 12, unit: "months" });
  const [state, setState] = useState({ key: null, data: null, error: null });
  const key = ready ? JSON.stringify(valueBody(body, horizon.value)) : null;
  useEffect(() => {
    if (!key) return undefined;
    let live = true;
    taskValue(taskId, JSON.parse(key)).then((data) => live && setState({ key, data, error: null }),
      (e) => live && setState({ key, data: null, error: e.message }));
    return () => { live = false; };
  }, [taskId, key]);
  if (!ready) return null;
  const symbol = workspaceCurrency();
  const shown = state.key === key ? state : { data: null, error: null };
  const row = shown.data?.modes?.[0];
  return (
    <Section headingLevel={4} title={`Value at its interval now, over ${horizonText(horizon)}`} className="to-value"
             aside={<Horizon label="Value over" size="compact" value={horizon} onChange={setHorizon} presets={PRESETS}
                             units={["months"]} whole max={MAX} maxWhy="the longest window the value is worked out over" />}>
      {shown.error && <p className="field-error" role="alert">{shown.error}</p>}
      {!shown.data && !shown.error && <Loading shape="fields" rows={2} label="Working out the value…" />}
      {row && row.none && <EmptyState inline>{row.none}</EmptyState>}
      {row && !row.none && (
        <>
          <ResultSummary stats={valueTiles(row, symbol)}>{valueNote(row, shown.data)}</ResultSummary>
          <ResultDetails rows={valueDetails(row, symbol)}>
            {row.notes?.length > 0 && <ul className="to-value-notes text-muted sm">{row.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
          </ResultDetails>
        </>
      )}
    </Section>
  );
}
