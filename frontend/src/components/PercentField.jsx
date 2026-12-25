// A percentage input (#2 of the 18 Oct UX review): a Field round a QuantityInput with unit "%",
// takes 95 for 95%, and asks "Did you mean 99%?" when a value of 1 or less looks like a
// fraction typed by habit. The form converts with percentFraction (or the check's .fraction)
// and runs only when percentsReady says so. The parsing and the checks are percent.js's,
// unchanged; only the look is the shared one (label above, the % inside the box).
import { useId } from "react";
import { checkPercent, keepAsTyped } from "../percent.js";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import "./PercentField.css";

export default function PercentField({
  label,
  value,
  onChange,
  check = null,
  optional = false,
  fractionCheck = true,
  allowMax = false,
  className = "",
  hint = null,
  placeholder,
  disabled = false,
  title,
  ariaLabel,
  size,
  inputProps = {},
}) {
  const id = `pct${useId()}`;
  const msgId = `${id}-msg`;
  const c = check || checkPercent(value, { optional, fractionCheck, allowMax });
  const showMsg = !disabled && (c.state === "error" || c.state === "confirm") && String(value ?? "").trim() !== "";
  const error = showMsg && c.state === "error" ? c.message : null;
  const confirm = showMsg && c.state === "confirm";
  return (
    <Field label={label} optional={optional} id={id} className={("pct-field " + className).trim()} size={size}
           error={error} help={showMsg ? null : hint}>
      <QuantityInput
        type="text"
        inputMode="decimal"
        autoComplete="off"
        unit="%"
        label={ariaLabel || (typeof label === "string" ? label : undefined)}
        value={value ?? ""}
        placeholder={placeholder}
        disabled={disabled}
        title={title}
        invalid={showMsg || undefined}
        aria-describedby={confirm ? msgId : undefined}
        onChange={(v) => onChange(v)}
        {...inputProps}
      />
      {confirm && (
        <span id={msgId} className="pct-msg" role="status" aria-live="polite">
          {c.message}
          <span className="actions items-stretch gap-1-5">
            {c.suggestion && (
              <button type="button" className="secondary pct-btn" onClick={() => onChange(c.suggestion)}>
                Use {c.suggestion}%
              </button>
            )}
            <button type="button" className="ghost pct-btn" onClick={() => onChange(keepAsTyped(value))}>
              Keep {String(value).trim()}%
            </button>
          </span>
        </span>
      )}
    </Field>
  );
}
