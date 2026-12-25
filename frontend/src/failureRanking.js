// The failure ranking (the Explorer's History tab, Ranking): which positions, parts or
// failure modes below the row fail most, by count, rate, downtime or cost, over a window.
// The server works the numbers out (backend/maintenance/failure_ranking.py); these pure
// functions choose what to ask, word the cells and build the CSV and the Pareto chart.
// Tested in failureRanking.test.js.

import { formatBound, formatCount, formatDecimals, formatNumber } from "./format.js";
import { LEVEL_TEXT } from "./levels.js";

export const VIEWS = [
  { value: "reports", label: "Reports" },
  { value: "ranking", label: "Ranking" },
  { value: "downtime", label: "Downtime" },
];
export const RANK_BY = [
  { value: "failures", label: "Failures" },
  { value: "rate", label: "Failure rate" },
  { value: "downtime", label: "Downtime" },
  { value: "cost", label: "Cost" },
];
export const GROUP_BY = [
  { value: "position", label: "Position" },
  { value: "part", label: "Part" },
  { value: "failure_mode", label: "Failure mode" },
];
export const WINDOWS = [
  { value: "12m", label: "Last 12 months" },
  { value: "all", label: "All" },
  { value: "range", label: "Dates" },
];
export const DEFAULT_RANKING = { group_by: "position", rank_by: "failures", window: "12m", since: "", until: "" };

// What the address asks the History tab to open on (urlAsks.js): ?fview=ranking or downtime, and the ranking's
// ?group= (failure_mode, or "mode"; part; position), ?rank= and ?window=. Anything else: the usual.
export function viewAsked(query) {
  const v = new URLSearchParams(query || "").get("fview");
  return VIEWS.some((x) => x.value === v) ? v : "reports";
}
export function rankingAsked(query) {
  const q = new URLSearchParams(query || "");
  const pick = (list, v) => (list.some((x) => x.value === v) ? v : null);
  const group = pick(GROUP_BY, q.get("group") === "mode" ? "failure_mode" : q.get("group"));
  const rank = pick(RANK_BY, q.get("rank"));
  const day = (k) => (/^\d{4}-\d{2}-\d{2}$/.test(q.get(k) || "") ? q.get(k) : "");
  const dates = { since: day("since"), until: day("until") };
  const win = pick(WINDOWS.filter((w) => w.value !== "range" || dates.since || dates.until), q.get("window"));
  return {
    ...DEFAULT_RANKING,
    ...(group ? { group_by: group } : {}),
    ...(rank ? { rank_by: rank } : {}),
    ...(win ? { window: win } : {}),
    ...(win === "range" ? dates : {}),
  };
}

// The same address with these choices in it (the usual ones left out), so coming back, or a link, opens on them.
export function rankingAddress(query, opts) {
  const q = new URLSearchParams(query || "");
  const put = (name, v, usual) => (v && v !== usual ? q.set(name, v) : q.delete(name));
  put("group", opts.group_by, DEFAULT_RANKING.group_by);
  put("rank", opts.rank_by, DEFAULT_RANKING.rank_by);
  put("window", opts.window, DEFAULT_RANKING.window);
  put("since", opts.window === "range" ? opts.since : "", "");
  put("until", opts.window === "range" ? opts.until : "", "");
  return q;
}

// The query the server takes.
export function rankingParams(positionId, opts = {}) {
  const o = { ...DEFAULT_RANKING, ...opts };
  const out = { position_id: positionId, group_by: o.group_by, rank_by: o.rank_by, window: o.window };
  if (o.window === "range") {
    if (o.since) out.since = o.since;
    if (o.until) out.until = o.until;
  }
  return out;
}

const n0 = (v) => formatCount(v || 0);

export const hoursText = (h) => (h == null ? "—" : `${formatNumber(h)} h`);
export const rateText = (r) => (r == null ? "—" : formatNumber(r.value));
export const rangeText = (r) => (r == null ? "" : formatBound(r.value, { lower: r.lower, upper: r.upper }));
export const shareText = (s) => (s == null ? "—" : `${Math.round(s * 100)}%`);
export function moneyText(v) {
  if (v == null) return "—";
  return `$${formatDecimals(v, { max: v >= 100 ? 0 : 2 })}`;
}
export const downtimeText = (v) => (v == null ? "—" : `${formatNumber(v)} h`);

// "Unit", "Part", "Failure mode": the first column's heading.
export function groupHeading(groupBy, scopeKind) {
  if (groupBy === "position") return scopeKind === "design" ? "Unit" : "Position";
  return groupBy === "part" ? "Part" : "Failure mode";
}

// What the row's Open in › Failure reports filters the list to (null: it opens the node instead).
export function reportsFilter(row, window) {
  if (!row?.filter || row.filter.position_id) return null;
  const out = { status: "all", failure_mode_id: row.filter.failure_mode_id || "", part_id: row.filter.part_id || "",
    since: window?.since || "", until: window?.until || "" };
  return out.failure_mode_id || out.part_id ? out : null;
}

// A row's test against the pooled rate, as a label (the server's sentence isn't shown): the Poisson
// chance of this many failures or more (or this few or fewer) at the pooled rate, or why there's none.
export function rankTest(r) {
  if (r?.expected == null || r?.p_value == null) return "No operating hours: no rate or expected count";
  const p = r.p_value < 0.001 ? "p < 0.001" : `p = ${formatNumber(r.p_value, { sig: 2 })}`;
  const side = r.direction === "fewer" ? "this few or fewer" : "this many or more";
  return `Poisson test against the pooled rate (${side}): ${p}${r.too_few ? " · fewer than 3 failures and expected" : ""}`;
}

// The table as a CSV: the numbers as drawn, plus the unrounded ones.
export function rankingCsv(data) {
  const head = [groupHeading(data.group_by, data.scope?.kind), "Rank", "Failures", "No fault found",
    "Operating hours", "Rate per 1,000 h", `Rate ${LEVEL_TEXT} lower`, `Rate ${LEVEL_TEXT} upper`, "Expected at the pooled rate",
    "P-value", "Downtime (h)", "Cost", "Share", "Cumulative share", "Test"];
  const rows = (data.rows || []).map((r) => [
    r.name, r.rank, r.failures, r.no_fault_found, r.hours ?? "", r.rate_per_1000h?.value ?? "",
    r.rate_per_1000h?.lower ?? "", r.rate_per_1000h?.upper ?? "", r.expected ?? "", r.p_value ?? "",
    r.downtime_hours ?? "", r.cost ?? "", r.share ?? "", r.cumulative_share ?? "", rankTest(r),
  ]);
  return [head, ...rows];
}

// The Pareto chart: a bar a group by the rank-by metric, and the cumulative share (0–100%).
export function paretoSeries(data, max = 15) {
  const rows = (data?.rows || []).filter((r) => r.value != null && r.value > 0).slice(0, max);
  return {
    x: rows.map((r) => r.name),
    // Tick labels: the words every name shares at the start left out (three units "Power module on …"),
    // then cut to fit a phone; the full name is in the hover.
    labels: tickLabels(rows.map((r) => r.name)),
    y: rows.map((r) => r.value),
    cumulative: rows.map((r) => (r.cumulative_share == null ? null : r.cumulative_share * 100)),
  };
}

// Names as short chart labels: a word prefix they all share dropped (when two or more), then each cut
// to `max` characters with "…".
export function tickLabels(names, max = 22) {
  let cut = 0;
  if (names.length > 1) {
    const words = names.map((n) => n.split(" "));
    while (words.every((w) => w.length > cut + 1 && w[cut] === words[0][cut])) cut += 1;
  }
  return names.map((n) => {
    const t = n.split(" ").slice(cut).join(" ");
    return t.length > max ? `${t.slice(0, max - 1)}…` : t;
  });
}

export const METRIC_AXIS = {
  failures: "Failures", rate: "Failures per 1,000 h", downtime: "Downtime (h)", cost: "Cost ($)",
};

// "12 failures · 1 no fault found · 3,120 operating hours".
export function totalsLine(t) {
  if (!t) return "";
  // Some logged without a report: say so, or the count can't be squared with the reports' own.
  const how = t.reports && t.logged ? ` (${n0(t.reports)} reported, ${n0(t.logged)} with no report)` : "";
  const bits = [`${n0(t.failures)} ${t.failures === 1 ? "failure" : "failures"}${how}`];
  if (t.no_fault_found) bits.push(`${n0(t.no_fault_found)} no fault found`);
  if (t.hours) bits.push(`${formatNumber(t.hours)} operating hours`);
  if (t.rate_per_1000h) {
    const r = t.rate_per_1000h;
    bits.push(`${formatBound(r.value, { lower: r.lower, upper: r.upper }, { form: "sentence" })} per 1,000 h`);
  }
  return bits.join(" · ");
}
