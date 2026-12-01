import { useId } from "react";
import Field from "./ui/Field.jsx";
import Button from "./ui/Button.jsx";
import { Radio, TextInput } from "./ui/Controls.jsx";
import { exponentialLabel, exponentialOther, implausibleExponential, unitOne } from "../explorerModels.js";
import "./ExponentialLifeField.css";

// An exponential life typed in (#1005, #1010): the one shared way to enter it, wherever a form takes
// one. The MTBF comes first (what a data sheet or handbook gives), with the failure rate it means
// shown under it; "Failure rate" is the second choice, with its MTBF under it. A figure that means an
// MTBF under about an hour is warned about, with one click to take it the other way. Nothing is
// changed for the user.
//
//   value     the figure as typed (a string)
//   as        "mtbf" (default) or "rate": what the figure is
//   onChange  ({ value, as }) on every change; the rate it means is exponentialRate(as, value)
//   unit      the model's unit ("hours", "flight hours", "cycles"); "" for none
export default function ExponentialLifeField({ value = "", as = "mtbf", onChange, unit = "" }) {
  const name = `exp-as-${useId()}`;
  const odd = implausibleExponential(as, value, unit);
  const other = exponentialOther(as, value, unit);
  const flip = as === "rate" ? "mtbf" : "rate";
  return (
    <div className="exp-life">
      <Field label="Give it as" as="fieldset">
        <div className="exp-life-modes">
          <Radio name={name} checked={as !== "rate"} onChange={() => onChange({ value: "", as: "mtbf" })}
                 label={<>MTBF ({unit || "time"} between failures)</>} />
          <Radio name={name} checked={as === "rate"} onChange={() => onChange({ value: "", as: "rate" })}
                 label={<>Failure rate (failures per {unitOne(unit)})</>} />
        </div>
      </Field>
      <Field label={exponentialLabel(as, unit)} help={other || null}>
        <TextInput inputMode="decimal" value={value} onChange={(e) => onChange({ value: e.target.value, as })} />
      </Field>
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
