// The calculator's side rail (Calculator.jsx and the other model calculators): small rules kept
// apart so they can be tested without React. The rail's cards are compact inline Panels
// (Panel.jsx, docs/design-system/components/panel.md).
import { boundText } from "./panel.js";
import { calendarUnit, convertTime } from "../friendlyTime.js";

// A parameter's interval under its value, in the Panel's one bound form. `ciLabel` is the
// model's interval level as intervalLevel() names it: "90%" (a two-sided confidence interval),
// "90% credible" (a Bayesian update) or "Source's 5–95%" (a library model). `lo` and `hi` are
// already formatted.
export function paramBound(lo, hi, ciLabel = "90%") {
  if (lo == null || hi == null) return null;
  const label = String(ciLabel || "90%").trim();
  const plain = /^(\d+(?:\.\d+)?)\s*%$/.exec(label);
  if (plain) {
    const pct = Number(plain[1]);
    // boundText rounds the level; keep a level such as 95.5% as it was given.
    return Number.isInteger(pct) ? boundText({ lo, hi, level: pct }) : `${lo}–${hi} · ${label} two-sided`;
  }
  // A credible or a source's interval says what it is, lower-cased mid-line.
  return `${lo}–${hi} · ${label.charAt(0).toLowerCase()}${label.slice(1)}`;
}

// A hint for a mission time: a year, in the model's unit when that's calendar time ("e.g. 8766
// (a year)" for hours, "e.g. 365 (a year)" for days); none for minutes, cycles, distance or a
// blank unit, where any number we picked would be a guess at the scale.
export function missionPlaceholder(unit) {
  if (!calendarUnit(unit)) return "";
  const year = convertTime(1, "years", unit);
  if (year == null) return "";
  const n = year >= 10 ? Math.round(year) : Number(year.toPrecision(3));
  return `e.g. ${n} (a year)`;
}
