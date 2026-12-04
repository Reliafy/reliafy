import { Fragment, useRef } from "react";
import { choiceStep, choiceTabStop, choiceToggle } from "../../choiceChips.js";
import Reason from "./Reason.jsx";

// One of a few large choices, each a tile with a title and a line saying what
// it means (how to start a model, how positions back each other up, which
// evidence). A radio group: Tab reaches the chosen tile (else the first), ← →
// (and ↑ ↓) move and choose, Tab leaves. The chosen tile is filled with a ✓, so
// it isn't shown by colour alone. See docs/design-system/components/ChoiceTile.md.
//
//   options    [{ value, title, body?, badge?, disabled?, reason? }]
//              body: the line under (or, size "sm", beside) the title; badge: a
//              node after the title (a Chip); reason: why a disabled tile can't be chosen, shown in the tile
//   groups     instead of options: [{ title, options }], a heading over each
//   value      the chosen value (null: none); with `multiple`, an array
//   onChange   (value) on a choice; with `multiple`, the new array (in the order picked)
//   label      the group's accessible name (or labelledBy: the id of its visible label)
//   multiple   tick any number (checkboxes); the first picked comes first
//   moveOnly   arrows move the focus only; Enter, Space or a click chooses (tiles
//              whose choice moves on at once, such as a page's first question)
//   columns    1 (a list, the default), 2, 3 or "auto"; one column on a phone
//   size       "sm": compact tiles for a list (title and body on one line)
//   disabled   every tile
export default function ChoiceTile({
  options, groups, value, onChange, label, labelledBy, multiple = false, moveOnly = false,
  columns = 1, size, disabled = false, className, id,
}) {
  const box = useRef(null);
  const sections = groups || [{ title: null, options: options || [] }];
  const flat = sections.flatMap((g) => g.options).map((o) => ({ ...o, disabled: disabled || o.disabled }));
  const isOn = (v) => (multiple ? (value || []).includes(v) : v === value);
  const at = multiple ? -1 : choiceTabStop(flat, value);
  const pick = (o) => {
    if (o.disabled) return;
    onChange(multiple ? choiceToggle(value || [], o.value) : o.value);
  };
  const keys = (e, i) => {
    const j = choiceStep(flat, i, e.key);
    if (j == null) return;
    e.preventDefault();
    box.current?.querySelectorAll(".choice-tile")[j]?.focus();
    if (!multiple && !moveOnly) pick(flat[j]);
  };
  let n = -1;
  return (
    <div
      ref={box}
      id={id}
      className={"choice-tiles" + (size === "sm" ? " choice-tiles-sm" : "") + (columns !== 1 ? ` choice-tiles-cols-${columns}` : "")
        + (className ? ` ${className}` : "")}
      role={multiple ? "group" : "radiogroup"}
      aria-label={labelledBy ? undefined : label}
      aria-labelledby={labelledBy}
      aria-disabled={disabled || undefined}
    >
      {sections.map((g, gi) => (
        <Fragment key={g.title ?? gi}>
          {g.title && <p className="choice-tiles-head">{g.title}</p>}
          {g.options.map((o) => {
            n += 1;
            const i = n;
            const on = isOn(o.value);
            const off = flat[i].disabled;
            return (
              <button key={String(o.value)} type="button" role={multiple ? "checkbox" : "radio"} aria-checked={on}
                      className={"choice-tile" + (on ? " on" : "")} disabled={off}
                      tabIndex={multiple || i === at ? 0 : -1}
                      onClick={() => pick(flat[i])} onKeyDown={(e) => keys(e, i)}>
                <span className="choice-tile-text">
                  <span className="choice-tile-title">{o.title}{o.badge}</span>
                  {o.body != null && o.body !== "" && <span className="choice-tile-body">{o.body}</span>}
                  {off && <Reason>{o.reason}</Reason>}
                </span>
                <span className="choice-tile-tick" aria-hidden="true">{on ? "✓" : ""}</span>
              </button>
            );
          })}
        </Fragment>
      ))}
    </div>
  );
}
