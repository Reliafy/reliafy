import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { getForecastStart } from "../api.js";
import { fromParam } from "../sparesForecast.js";
import ToolPage from "../components/ToolPage.jsx";
import { SavedOfKind } from "../components/StrategyTool.jsx";
import { STRATEGY_TOOLS } from "../strategyTools.js";
import Card from "../components/ui/Card.jsx";
import SegmentedControl from "../components/ui/SegmentedControl.jsx";
import OptimalReplacement from "../components/OptimalReplacement.jsx";
import CalendarReplacement from "../components/CalendarReplacement.jsx";
import NextReplacement from "../components/NextReplacement.jsx";
import { nextReplacementPrefill } from "../strategyTools.js";
import usePhone from "../usePhone.js";

// Strategy › Optimal replacement: by age (one planned price on any day), over a shutdown calendar
// (?mode=calendar: replacing costs less at the shuts), or one unit's next planned replacement (?mode=next:
// as planned, now, later or skipped).
export default function StrategyReplacement() {
  const [params, setParams] = useSearchParams();
  const phone = usePhone(); // three long options: one a row, whole
  // Opened from the Explorer (Open in › Optimise, ?from=task:<id>): the task's model in use, its cost
  // each time as the planned cost and a failure's cost there, filled in once; its interval now said.
  // A scratch version: to change the task's interval, use Optimise… on the task.
  const from = fromParam(params);
  const fromKey = from ? `${from.kind}:${from.id}` : "";
  const [start, setStart] = useState({ key: "", data: null, error: null });
  useEffect(() => {
    if (!fromKey || start.key === fromKey) return undefined;
    let live = true;
    getForecastStart({ kind: from.kind, id: from.id, root: params.get("root") })
      .then((data) => {
        if (!live) return;
        setStart({ key: fromKey, data, error: null });
        const next = new URLSearchParams(params);
        if (data.model?.id && !next.get("model")) next.set("model", data.model.id);
        if (data.planned_cost != null && !next.get("planned")) next.set("planned", String(data.planned_cost));
        if (data.failure_cost != null && !next.get("unplanned")) next.set("unplanned", String(data.failure_cost));
        // One planned replacement: the one unit's age, the task's interval as the plan's, when it's next due.
        for (const [k, v] of Object.entries(nextReplacementPrefill(data))) if (!next.get(k)) next.set(k, v);
        setParams(next, { replace: true });
      })
      .catch((e) => live && setStart({ key: fromKey, data: null, error: e.message }));
    return () => { live = false; };
  }, [fromKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const fromLine = from && (
    <p className="text-muted" role="note" data-testid="repl-from">
      {start.error ? `Couldn't fill it in from the Explorer: ${start.error}`
        : !start.data ? "Filling it in from the Explorer…"
          : <>From: <Link to={start.data.from.link}>{start.data.from.path || start.data.from.name}</Link>
            {start.data.task ? <> · {start.data.task.name}, every {start.data.task.interval} {start.data.task.unit} now</> : null}.
            {" "}A scratch version: to change the task&apos;s interval, use Optimise… on the task.</>}
    </p>
  );
  const mode = ["calendar", "next"].includes(params.get("mode")) ? params.get("mode") : "age";
  // A tool once opened stays, out of sight: a look at the calendar wiped the costs typed for the age and the answer.
  const [opened, setOpened] = useState([mode]);
  useEffect(() => { setOpened((o) => (o.includes(mode) ? o : [...o, mode])); }, [mode]);
  // What stands in Age replacement, for One planned replacement to start from when it's first opened.
  const [typed, setTyped] = useState(null);
  const pick = (m) => {
    const next = new URLSearchParams(params);
    if (m === "age") next.delete("mode");
    else next.set("mode", m);
    setParams(next, { replace: true });
  };
  const tool = STRATEGY_TOOLS[mode === "calendar" ? "calendar" : "replacement"];
  const PURPOSE = {
    calendar: "The best replacement rule when replacing at a shutdown costs less than between shuts, against running to failure and plain age replacement.",
    next: "One unit's next planned replacement on a fixed plan: as planned, now, later or skipped, each option's expected cost.",
    age: <>The age-based preventive-replacement interval that minimises the long-run cost rate, versus running to failure. For a unit
      that&apos;s repaired and goes on, use <Link to="/strategy/overhaul-replace">Overhaul and replace</Link>.</>,
  };
  return (
    <ToolPage
      section="strategy"
      title="Optimal replacement"
      help={tool.help}
      purpose={PURPOSE[mode]}
    >
      {fromLine}
      <SegmentedControl
        label="Replacement mode"
        stack={phone}
        value={mode}
        onChange={pick}
        options={[
          { value: "age", label: "Age replacement" },
          { value: "calendar", label: "Shutdown calendar" },
          { value: "next", label: "One planned replacement" },
        ]}
      />
      <Card>
        {/* "Take the tour" started here sets ?model=&planned=&unplanned= on this
            page: a new key starts the tool again from them, so the tour's costs fill in. */}
        {["age", "calendar", "next"].filter((m) => m === mode || opened.includes(m)).map((m) => (
          <div key={m} hidden={m !== mode}>
            {m === "calendar" ? <CalendarReplacement />
              : m === "next" ? <NextReplacement start={typed} key={["model", "planned", "unplanned", "age", "every", "due"].map((k) => params.get(k) || "").join("|")} />
                : <OptimalReplacement onInputs={setTyped} key={["model", "planned", "unplanned"].map((k) => params.get(k) || "").join("|")} />}
          </div>
        ))}
      </Card>
      {mode !== "next" && <SavedOfKind kind={tool.kind} noun={tool.noun} />}
    </ToolPage>
  );
}
