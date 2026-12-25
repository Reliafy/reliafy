import { useEffect, useId, useRef, useState } from "react";
import SegmentedControl from "./SegmentedControl.jsx";
import QuantityInput from "./QuantityInput.jsx";
import { checkHorizon, horizonText, sameHorizon, typedHorizon, unitOptions } from "../../horizon.js";
import "./Horizon.css";

const CUSTOM = "custom";

// The one control for a horizon or time window (#UI): any value in any unit the caller offers, with
// presets as shortcuts only. Presets are a compact SegmentedControl ending in "Custom"; Custom (or
// no presets at all) shows a QuantityInput with the units as its drop-down. A typed value is checked
// as you type (a number above 0, whole where the server counts whole days, within the caller's
// limit, with the limit said in words) and only a good one is passed on. Guideline:
// docs/design-system/components/Horizon.md; the logic and calendar conversions are in horizon.js.
//
//   label      the accessible name ("Look ahead"); also names the number box and its unit
//   value      {value, unit}
//   onChange   ({value, unit}) on a preset at once, on a typed value after a short pause
//   presets    [{value, unit}] shortcuts (optional; none: the number and unit alone)
//   units      the units offered, [{value, label}] or strings (calendar units, operating hours,
//              the diagram's, model's or part's own unit)
//   whole      whole numbers only
//   max        the longest horizon taken, {value, unit}; maxWhy: why, after the limit
//   size       "compact" for control-sm (a toolbar or a card head)
//   delay      ms after typing stops before a typed value is passed on (default 400)
export default function Horizon({
  label, value, onChange, presets = [], units, whole = false, max = null, maxWhy = "", size, delay = 400, className = "",
}) {
  const opts = unitOptions(units);
  const isPreset = presets.some((p) => sameHorizon(p, value));
  const [custom, setCustom] = useState(!isPreset || presets.length === 0);
  const [text, setText] = useState(value ? String(value.value) : "");
  const [unit, setUnit] = useState(value?.unit || opts[0]?.value);
  const timer = useRef(null);
  const id = `horizon-${useId().replace(/:/g, "")}`;
  const check = { whole, max, maxWhy, units: opts };

  // A value set from outside (a link, a remembered choice): the box shows it.
  useEffect(() => {
    if (!value) return;
    const typed = typedHorizon(text, unit, check);
    if (!sameHorizon(typed, value)) {
      setText(String(value.value));
      setUnit(value.unit);
    }
    if (presets.length && !presets.some((p) => sameHorizon(p, value))) setCustom(true);
  }, [value?.value, value?.unit]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => clearTimeout(timer.current), []);

  const pass = (nextText, nextUnit) => {
    clearTimeout(timer.current);
    const h = typedHorizon(nextText, nextUnit, check);
    if (!h || sameHorizon(h, value)) return;
    timer.current = setTimeout(() => onChange?.(h), delay);
  };
  const choose = (v) => {
    if (v === CUSTOM) { setCustom(true); return; }
    const p = presets[Number(v)];
    clearTimeout(timer.current);
    setCustom(false);
    setText(String(p.value));
    setUnit(p.unit);
    if (!sameHorizon(p, value)) onChange?.(p);
  };
  const chosen = custom ? CUSTOM : String(presets.findIndex((p) => sameHorizon(p, value)));
  const limit = max ? `Up to ${horizonText(max, opts)}${maxWhy ? `: ${maxWhy}` : ""}.` : undefined;

  return (
    <div className={"horizon" + (className ? ` ${className}` : "")} role="group" aria-label={label}>
      {presets.length > 0 && (
        <SegmentedControl size={size === "compact" ? "sm" : undefined} label={`${label}: shortcuts`} value={chosen}
                          onChange={choose}
                          options={[...presets.map((p, i) => ({ value: String(i), label: horizonText(p, opts) })),
                            { value: CUSTOM, label: "Custom", title: "Any number, in any unit" }]} />
      )}
      {custom && (
        <span className="horizon-custom">
          <QuantityInput id={id} label={label} chars={4} size={size} value={text} units={opts} unit={unit}
                         unitLabel={`${label} unit`} title={limit} min={0}
                         inputMode={whole ? "numeric" : "decimal"} step={whole ? 1 : "any"}
                         validate={(t) => checkHorizon(t, unit, check)}
                         onChange={(t) => { setText(t); pass(t, unit); }}
                         onUnitChange={(u) => { setUnit(u); pass(text, u); }}
                         onKeyDown={(e) => {
                           if (e.key !== "Enter") return;
                           const h = typedHorizon(text, unit, check);
                           if (h && !sameHorizon(h, value)) { clearTimeout(timer.current); onChange?.(h); }
                         }} />
        </span>
      )}
    </div>
  );
}
