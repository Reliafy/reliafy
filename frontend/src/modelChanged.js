// "Model changed since 29 Nov 2026": a saved forecast or analysis whose model has changed since it
// was last worked out or saved (SUP-RET-01, NEW-J16, Dec 2026), as missions say theirs (#1442).
// The server sends { since, was, now, last? }: `was` and `now` are { distribution, distribution_id,
// unit, params: [{ name, value }] } (`was` null when what it was isn't known), `last` the figure it
// gave then ({ expected, at, periods, period_label }, fleets only).
import { formatDate } from "./dates.js";
import { formatExpected, formatNumber } from "./format.js";
import { paramLabel } from "./paramLabels.js";

const DIST_NAMES = { weibull: "Weibull", exponential: "Exponential", lognormal: "Lognormal", normal: "Normal",
  gamma: "Gamma", loglogistic: "Log-logistic", gumbel: "Gumbel", logistic: "Logistic", rayleigh: "Rayleigh" };

// "Weibull, Scale η (hours) 7,000, Shape β 2.2"; a model with no parameters to show, its name.
export function modelSummary(m) {
  if (!m) return "";
  const dist = m.distribution || DIST_NAMES[m.distribution_id] || m.distribution_id || "";
  const params = (m.params || []).map((p) =>
    `${paramLabel(m.distribution_id, p.name, m.unit)} ${formatNumber(p.value, { sig: 4 })}`);
  const text = [dist, ...params].filter(Boolean).join(", ");
  return text || m.name || "";
}

// The notice's sentences: the change, then (a fleet) the last figure beside today's.
export function modelChangedText(change, nowExpected = null) {
  if (!change) return null;
  const since = formatDate(change.since);
  const now = modelSummary(change.now);
  const was = change.was ? modelSummary(change.was) : null;
  const head = `Model changed since ${since}: ${was ? `${was} → ${now}` : `now ${now}`}.`;
  const last = change.last;
  if (!last || last.expected == null) return head;
  const over = last.periods ? ` over ${last.periods} ${last.period_label || "periods"}` : "";
  const today = nowExpected != null ? `; now ${formatExpected(nowExpected, { approx: true })}` : "";
  return `${head} Last figure ${formatExpected(last.expected, { approx: true })}${over} (${formatDate(last.at)})${today}.`;
}
