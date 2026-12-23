import { Link } from "react-router-dom";
import Field from "./ui/Field.jsx";
import Button from "./ui/Button.jsx";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { countsReading, failuresProblem } from "../constantRate.js";
import { exponentialLabel, exponentialOther, implausibleExponential } from "../explorerModels.js";
import "./ExponentialLifeField.css";

// An exponential life typed in (#1005, #1010, #1013): the one shared way to enter it, wherever a form
// takes one. One field, the MTBF (what a data sheet or handbook gives), with the failure rate it means
// shown under it; a quiet link takes a failure rate instead (and back). A figure that means an MTBF
// under about an hour is warned about, with one click to take it the other way. Nothing is changed
// for the user.
//
//   value     the figure as typed (a string)
//   as        "mtbf" (default) or "rate": what the figure is
//   onChange  ({ value, as }) on every change; the rate it means is exponentialRate(as, value)
//   unit      the model's unit ("hours", "flight hours", "cycles"); "" for none
//   counts    opt-in: { failures, time, stopped }, a rate known as failures in a total running time. A
//             second link offers it (`as` "counts") and onChange also carries `counts`. The rate is
//             countsRate(counts, unit) (constantRate.js); its exact bounds come with the saved model.
export default function ExponentialLifeField({ value = "", as = "mtbf", onChange, unit = "", counts = null }) {
  if (as === "counts" && counts) return <Counts counts={counts} unit={unit} onChange={onChange} />;
  const odd = implausibleExponential(as, value, unit);
  const other = exponentialOther(as, value, unit);
  const flip = as === "rate" ? "mtbf" : "rate";
  return (
    <div className="exp-life">
      <Field label={exponentialLabel(as, unit)} help={other || (as === "rate" && !value ? "Its own words are read too: 40 per million hours, 250 FIT." : null)}>
        <TextInput inputMode="decimal" value={value} onChange={(e) => onChange({ value: e.target.value, as })} />
      </Field>
      <Button variant="link" size="sm" className="exp-life-switch" onClick={() => onChange({ value: "", as: flip })}>
        {flip === "rate" ? "Give a failure rate instead" : "Give the MTBF instead"}
      </Button>
      {counts && (
        <Button variant="link" size="sm" className="exp-life-switch" onClick={() => onChange({ value: "", as: "counts", counts })}>
          Give failures in a total time instead
        </Button>
      )}
      {odd && (
        <p className="field-warning" role="status" data-testid="exp-life-odd">
          <span>
            {odd}{" "}
            <Button variant="link" size="sm" onClick={() => onChange({ value, as: flip })}>
              {flip === "mtbf" ? `Use ${value} as the MTBF` : `Use ${value} as the failure rate`}
            </Button>
          </span>
        </p>
      )}
    </div>
  );
}

// Failures over the time every unit ran, added up: 11 failures in 9.1 million unit-hours.
function Counts({ counts, unit, onChange }) {
  const set = (part) => onChange({ value: "", as: "counts", counts: { ...counts, ...part } });
  return (
    <div className="exp-life">
      <Field label="Failures" error={Number(counts.failures) === 0 && failuresProblem(counts)
        ? <>{failuresProblem(counts)} <Link to="/strategy/test-planning">Test planning</Link> › Read a finished test gives the MTBF that time shows.</>
        : failuresProblem(counts)}>
        <QuantityInput type="text" inputMode="numeric" chars={6} value={counts.failures} onChange={(v) => set({ failures: v })} />
      </Field>
      <Field label="Total running time" help={countsReading(counts, unit) || "Every unit's running time added up. Type 4,200,000, 4.2 million or 480 years."}>
        <QuantityInput type="text" chars={12} suffix={unit || "time units"} value={counts.time} onChange={(v) => set({ time: v })} />
      </Field>
      <Checkbox checked={!!counts.stopped} onChange={(e) => set({ stopped: e.target.checked })}
                label="The test stopped at its last failure" />
      <Button variant="link" size="sm" className="exp-life-switch" onClick={() => onChange({ value: "", as: "mtbf", counts })}>
        Give the MTBF instead
      </Button>
    </div>
  );
}
