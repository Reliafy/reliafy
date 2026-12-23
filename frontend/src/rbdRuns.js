// Simulation run history (#112) and runtime quotes (#286): the words the runs
// views use, kept here so they can be tested without a browser.
import { availabilityPct, downPct, HIGH_AVAILABILITY } from "./components/availabilityPrecision.js";

import { formatBound, formatDecimals } from "./format.js";
import { relativeTime } from "./instrument.js";
// "0.4 s", "12 s", "3 min 20 s": how long a run took.
export function runtimeText(s) {
  if (s == null || !Number.isFinite(s)) return "—";
  if (s < 10) return `${formatDecimals(s, { min: 1, max: 1 })} s`;
  if (s < 59.5) return `${Math.round(s)} s`;
  const m = Math.floor(s / 60);
  const rest = Math.round(s - 60 * m);
  if (m >= 60) {
    const h = Math.floor(m / 60);
    return `${h} h ${m - 60 * h} min`;
  }
  return rest ? `${m} min ${rest} s` : `${m} min`;
}

// "You", a teammate's name, or "A teammate".
export const byText = (row) => (row?.by?.you ? "You" : row?.by?.name || "A teammate");

// "App", "Claude (MCP)", or "—" for a run from before this was recorded.
export const viaText = (row) => row?.via?.label || "—";

// A run's status as a chip: colour for meaning only (a failure is red, a run
// still going is the accent; a finished run is plain).
export function statusChip(status) {
  switch (status) {
    case "done":
      return { tone: "neutral", label: "Done" };
    case "failed":
      return { tone: "danger", label: "Failed" };
    case "running":
      return { tone: "accent", label: "Running" };
    case "queued":
      return { tone: "accent", label: "Queued" };
    case "cancelled":
      return { tone: "neutral", label: "Cancelled" };
    default:
      return { tone: "neutral", label: status || "—" };
  }
}

// "95.12%" and "90% two-sided 94.80–95.44%": a run's window availability and its
// interval, to about four significant figures, the interval naming its level and
// sides (the app's rule: every bound says so). Above 99.9% the downtime carries
// the detail: "99.97%" and "down 0.0314% (90% two-sided 0.0311–0.0323%)", the
// range being the downtime's (1 − the availability's ends).
//
// Where the window's figure is exact (or numerical) and the interval is the
// simulation's around its own mean, both are named, as the point can sit
// outside that interval: "Exact 91.40%" and "Simulated 91.36% (91.33 to
// 91.39%, 90% two-sided)".
export function availabilityText(a) {
  if (!a || a.value == null) return { value: "—", interval: null };
  const both = a.lower != null && a.upper != null;
  const level = a.confidence || 0.9;
  // The figures carry their own "%": the low end drops it, as a range writes it once.
  const bare = (s) => s.replace("%", "");
  if (a.simulated != null && (a.basis === "exact" || a.basis === "numerical")) {
    const head = `${a.basis === "exact" ? "Exact" : "Numerical"} ${availabilityPct(a.value)}`;
    if (a.value > HIGH_AVAILABILITY) {
      const down = both
        ? formatBound(downPct(a.simulated), { lower: bare(downPct(a.upper)), upper: downPct(a.lower) }, { level, form: "sentence" })
        : downPct(a.simulated);
      return { value: head, interval: `Simulated down ${down}` };
    }
    const sim = both
      ? formatBound(availabilityPct(a.simulated), { lower: bare(availabilityPct(a.lower)), upper: availabilityPct(a.upper) }, { level, form: "sentence" })
      : availabilityPct(a.simulated);
    return { value: head, interval: `Simulated ${sim}` };
  }
  if (a.value > HIGH_AVAILABILITY) {
    // The downtime's range: 1 − upper to 1 − lower (the availability's ends flipped).
    const down = both
      ? formatBound(downPct(a.value), { lower: bare(downPct(a.upper)), upper: downPct(a.lower) }, { level, form: "sentence" })
      : downPct(a.value);
    return { value: availabilityPct(a.value), interval: `down ${down}` };
  }
  const interval = both ? formatBound(null, { lower: bare(availabilityPct(a.lower)), upper: availabilityPct(a.upper) }, { level }) : null;
  return { value: availabilityPct(a.value), interval: interval || null };
}

// "12 s · quoted about 15 s, up to 40 s" (the quote only once the run is done).
export function runtimeVsQuote(row) {
  const took = runtimeText(row?.runtime_s);
  const quoted = row?.quote?.text;
  if (row?.runtime_s == null) return quoted ? `Quoted ${quoted}` : "—";
  return quoted ? `${took} · quoted ${quoted}` : took;
}

// The comparison's answer: the spread of the runs' window availabilities, and
// whether their intervals overlap (all share a common range).
export function compareSummary(runs) {
  const rows = (runs || []).filter((r) => r?.availability?.value != null);
  if (rows.length < 2) return null;
  const values = rows.map((r) => r.availability.value);
  const lows = rows.map((r) => r.availability.lower).filter((v) => v != null);
  const highs = rows.map((r) => r.availability.upper).filter((v) => v != null);
  const withBands = lows.length === rows.length && highs.length === rows.length;
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  // Near 100% compare the downtimes, which differ where the availabilities don't.
  const high = lo > HIGH_AVAILABILITY;
  return {
    count: rows.length,
    low: high ? `${availabilityPct(lo)} (down ${downPct(lo)})` : availabilityPct(lo),
    high: high ? `${availabilityPct(hi)} (down ${downPct(hi)})` : availabilityPct(hi),
    overlap: withBands ? Math.max(...lows) <= Math.min(...highs) : null,
  };
}

// The queue status line while a simulation job is in flight (#146, #286):
// "Queued — 2 ahead of you, starts in about 40 s. Then about 15 s, up to 40 s."
export function jobStatusLine(job) {
  if (!job) return "";
  const quote = job.quote?.text;
  if (job.status === "running") return quote ? `Running the simulation — ${quote}…` : "Running the simulation…";
  const ahead = job.queue_position;
  const head = ahead == null || ahead <= 0 ? "Queued — you're next" : `Queued — ${ahead} ahead of you`;
  const wait = ahead > 0 && job.wait_text ? `, starts in ${job.wait_text}` : "";
  return quote ? `${head}${wait}. Then ${quote}.` : `${head}${wait}…`;
}

// "/systems/runs?rbd=…": a diagram's runs.
export const runsPath = (rbdId = null) => (rbdId ? `/systems/runs?rbd=${encodeURIComponent(rbdId)}` : "/systems/runs");

// "Last simulation: 5 minutes ago, over 1 year." for a diagram's newest run (``window``: its window in
// words), or that one is on its way; null for a run with nothing to open. No figure: the diagram may
// have changed since.
export function lastRunText(run, window = null) {
  if (run?.status === "queued" || run?.status === "running") return "A simulation of this diagram is running.";
  if (run?.status !== "done") return null;
  return `Last simulation: ${relativeTime(run.created_at)}${window ? `, over ${window}` : ""}.`;
}

// How long runs are kept (#282; components/RunsKept.jsx): the server's words, and whether they go with the
// Pro notice (on the free plan). Null until loaded.
export function keptLine(data) {
  const r = data?.retention;
  // A run made on Pro keeps its own days when Pro ends: "7 days" under a list of those alone read as
  // though they were about to go.
  const own = r?.days && r.plan !== "pro" && (data.runs || []).some((x) => x.kept_until
    && new Date(x.kept_until) - new Date(x.created_at) > (r.days + 1) * 86_400_000);
  if (r?.text) return { text: own ? `${r.text} Runs made on Pro keep the date shown.` : r.text, upgrade: r.plan !== "pro" };
  if (data?.kept_days) return { text: `Runs are kept for ${data.kept_days} days.`, upgrade: false };
  return null;
}
