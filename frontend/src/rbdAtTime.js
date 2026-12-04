// The repairable calculator's "Availability at a time" answer (components/RbdCalculator.jsx):
// the plain-words parts, kept pure so they can be tested.
import { formatNumber } from "./format.js";
import { LEVEL_TEXT } from "./levels.js";

// The point availability's label: "Availability at 50 hours from new".
export function atTimeLabel(row, unitText, fromNow) {
  const u = unitText ? ` ${unitText}` : "";
  return `Availability at ${formatNumber(row.t, { sig: 4 })}${u} ${fromNow ? "from now" : "from new"}`;
}

// Who the answer is for: exact, so no sampling range, and where the fitted-model range lives.
export const AT_TIME_NOTE =
  "Exact: worked out from the failure and repair models, not simulated, so there is no sampling range. " +
  `It takes the models as given; to see how their fitted uncertainty widens it (${LEVEL_TEXT} two-sided), use What to improve.`;
