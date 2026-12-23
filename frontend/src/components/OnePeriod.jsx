// A life fit's Model step: rows that hold one period only (a year's removals and what's in service at its end).
// Units that failed before it started aren't in them, so counted from new the survivors make the life too long.
// Asked only of data with units still running and no age each was first watched at; the total of the rows against
// what was run in the period shows it.
import { useState } from "react";
import Field from "./ui/Field.jsx";
import InputGroup, { Addon } from "./ui/InputGroup.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { ResultDetails } from "./ui/ResultSummary.jsx";
import Callout from "./ui/Callout.jsx";
import { onePeriodWords } from "../lifeData.js";
import "./RecurrentAside.css";

export default function OnePeriod({ total, unit, onChange = null }) {
  const [run, setRun] = useState("");
  const u = unit ? String(unit).trim().toLowerCase() : "";
  const said = onePeriodWords(total, run, u);
  return (
    <ResultDetails summary="Do the rows cover one period only, such as a year’s failures and what’s in service now?">
      <div className="stack gap-3 one-period">
        <Field label={`${u ? `${u.charAt(0).toUpperCase()}${u.slice(1)} run` : "Run"} in that period, all units together`} optional
               help="From the period’s start to its end, added over every unit.">
          <InputGroup label="Run in the period, and its unit">
            <TextInput type="number" inputMode="decimal" min="0" step="any" value={run} onChange={(e) => setRun(e.target.value)}
                       aria-label="Run in the period, all units together" />
            {u && <Addon>{u}</Addon>}
          </InputGroup>
        </Field>
        {said && (said.over
          ? <Callout tone="warning" title={said.title}
                     actions={onChange && <button type="button" className="secondary" onClick={onChange}>Change the reading</button>}>{said.text}</Callout>
          : <p className="text-muted m-0" role="status">{said.text}</p>)}
      </div>
    </ResultDetails>
  );
}
