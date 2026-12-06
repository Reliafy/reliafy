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

// A safety function reads PFD(t) at the time instead (FSE-J01): "PFD at 8,759 hours from new".
export function pfdAtLabel(row, unitText, fromNow) {
  const u = unitText ? ` ${unitText}` : "";
  return `PFD at ${formatNumber(row.t, { sig: 4 })}${u} ${fromNow ? "from now" : "from new"}`;
}

// The highest PFD(t), reached just before a proof test: the value and where it is,
// "just before the test at 8,760 hours". Null when the result has none.
export function peakPfdText(peak, unitText) {
  if (!peak || peak.value == null || peak.t == null) return null;
  const u = unitText ? ` ${unitText}` : "";
  return { value: formatNumber(peak.value, { sig: 4 }), where: `just before the test at ${formatNumber(peak.t, { sig: 6 })}${u}` };
}
