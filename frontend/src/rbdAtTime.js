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
  return { pfd: peak.value, value: formatNumber(peak.value, { sig: 4 }), where: `just before the test at ${formatNumber(peak.t, { sig: 6 })}${u}` };
}

// How far a peak PFD is past a SIL's limit ("1.4× the SIL 2 limit (0.01)"), or null within it or with no
// SIL to hold it to. The SIL itself is of the average, so this stands beside the peak, not the SIL.
export function peakPastLimit(pfd, sil) {
  const limit = sil ? 10 ** -sil : null;
  return limit == null || pfd == null || pfd < limit ? null
    : `${formatNumber(pfd / limit, { sig: 2 })}× the SIL ${sil} limit (${formatNumber(limit)}), which the average is held to`;
}

// A safety function's parameter uncertainty: its PFDavg with its range, and the SIL at each end.
//   pfd    { nominal, lower, upper, sil_nominal, sil_lower, sil_upper } (no SIL is null)
//   level  "90%"
export function pfdStats(pfd, level) {
  const f = (v) => (v == null ? "—" : formatNumber(v, { sig: 3 }));
  const sil = (n) => (n ? `SIL ${n}` : "No SIL");
  const same = pfd.sil_lower === pfd.sil_upper;
  return [
    { label: "PFDavg", value: f(pfd.nominal), hint: `${level}: ${f(pfd.lower)} – ${f(pfd.upper)}` },
    { label: "SIL", value: sil(pfd.sil_nominal),
      hint: `${level}: ${same ? `${sil(pfd.sil_lower)} at both ends` : `${sil(pfd.sil_lower)} – ${sil(pfd.sil_upper)}`}` },
  ];
}
