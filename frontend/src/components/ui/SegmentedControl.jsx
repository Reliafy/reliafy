import { useRef } from "react";
import { choiceStep, choiceTabStop } from "../../choiceChips.js";
import Reason from "./Reason.jsx";

// A row of mutually exclusive options (#310): sans, sentence case, the chosen
// option tinted in the accent. Renders the shared .seg / .seg-btn markup, so a
// caller can still scope layout with className. A radio group: Tab reaches the
// chosen option, ← → (and ↑ ↓) move and choose, skipping disabled ones.
//
//   options   [{ value, label, title?, disabled?, icon?, ariaLabel? }]
//             icon: a node shown before the label (aria-hidden); ariaLabel: the
//             option's accessible name where the label alone is short ("1")
//   value     the chosen option's value
//   onChange  (value) => void
//   label     accessible name of the group (shown above it with showLabel)
//   iconOnly  show only the icons: each label becomes the option's name and tooltip
//   disabled  true, or a sentence saying why: the control stays on show, greyed,
//             with the chosen option marked, and refuses every choice
//   fill      equal-width segments across the full width (opt-in)
//   stack     one option per row, full width: for a column too narrow for the
//             options on one line (a side rail), so no option's words wrap
//   size      "sm" for the compact size used inside cards and toolbars
export default function SegmentedControl({
  options,
  value,
  onChange,
  label,
  showLabel = false,
  size,
  fill = false,
  stack = false,
  iconOnly = false,
  disabled = false,
  className,
  style,
}) {
  const box = useRef(null);
  const locked = !!disabled;
  const why = typeof disabled === "string" ? disabled : undefined;
  const at = choiceTabStop(options, value);
  const choose = (o) => {
    if (locked || o.disabled) return;
    onChange(o.value);
  };
  const keys = (e, i) => {
    const j = choiceStep(options, i, e.key);
    if (j == null || locked) return;
    e.preventDefault();
    choose(options[j]);
    // A frame later: a caller that changes the address can re-render the control.
    setTimeout(() => box.current?.querySelectorAll("[role=radio]")[j]?.focus(), 0);
  };
  const group = (
    <div
      ref={box}
      className={"seg" + (size === "sm" ? " seg-sm" : "") + (fill ? " seg-fill" : "") + (stack ? " seg-stack" : "") + (iconOnly ? " seg-icons" : "")
        + (locked ? " seg-locked" : "") + (className ? " " + className : "")}
      role="radiogroup"
      aria-label={label}
      aria-disabled={locked ? "true" : undefined}
      style={style}
    >
      {options.map((o, i) => {
        const on = o.value === value;
        const bare = iconOnly && o.icon;
        const tip = o.title ?? (bare ? o.label : undefined);
        return (
          <button
            key={String(o.value)}
            type="button"
            role="radio"
            aria-checked={on}
            aria-label={bare ? o.ariaLabel || o.label : o.ariaLabel}
            aria-disabled={locked && !on ? "true" : undefined}
            data-value={String(o.value)}
            tabIndex={i === at ? 0 : -1}
            className={"seg-btn" + (on ? " active" : "") + (o.icon ? " seg-has-ico" : "")}
            title={tip}
            disabled={o.disabled}
            onClick={() => choose(o)}
            onKeyDown={(e) => keys(e, i)}
          >
            {o.icon && <span className="seg-ico" aria-hidden="true">{o.icon}</span>}
            {o.icon ? (!bare && <span className="seg-lbl">{o.label}</span>) : o.label}
          </button>
        );
      })}
    </div>
  );
  // A greyed control says why beside it, not only on hover.
  const said = why ? <>{group}<Reason>{why}</Reason></> : group;
  if (!showLabel || !label) return said;
  return (
    <div className="seg-field">
      <span className="seg-label">{label}</span>
      {said}
    </div>
  );
}
