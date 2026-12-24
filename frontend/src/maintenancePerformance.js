// Maintenance › Performance (views/MaintenancePerformance.jsx): how maintenance went over a period, for
// everything or one asset or place. The server counts (backend/maintenance/performance/); this keeps what's
// asked in the address, and puts its figures into tiles, bars and table cells. Pure, so tested on its own.
import { formatChance, formatCount, formatDecimals } from "./format.js";
import { hoursText } from "./assetStops.js";
import { availabilityText } from "./maintainability.js";
import { prefixCurrency } from "./money.js";
import { COLORWAY, INK, SURFACE } from "./plotTheme.js";

// ---- what's asked: ?period= (or from= and to=) and ?at= --------------------------------------------

// The periods a click away; "custom" shows the two days. Every one ends today and starts on the first of a month.
export const PERIODS = [
  { value: "1", label: "This month" }, { value: "3", label: "3 months" }, { value: "12", label: "12 months" },
  { value: "custom", label: "Custom" },
];
const USUAL = "12";
const DAY = /^\d{4}-\d{2}-\d{2}$/;

// The first of the month, `months` months counting this one: ("2026-12-24", 3) → "2026-10-01".
export function firstDay(today, months) {
  const at = Number(today.slice(0, 4)) * 12 + Number(today.slice(5, 7)) - months;
  return `${Math.floor(at / 12)}-${String((at % 12) + 1).padStart(2, "0")}-01`;
}

// The address as what it asks: { period, start, end, at: {kind, id} | null, list: {figure, part, month, asset_id, key, person} | null }.
export function asked(params, today) {
  const from = params.get("from") || "";
  const to = params.get("to") || "";
  const custom = DAY.test(from) || DAY.test(to);
  const period = custom ? "custom" : PERIODS.some((p) => p.value === params.get("period") && p.value !== "custom") ? params.get("period") : USUAL;
  const [kind, id] = (params.get("at") || "").split(/:(.*)/s);
  const figure = params.get("list");
  return {
    period,
    start: custom ? (DAY.test(from) ? from : "") : firstDay(today, Number(period)),
    end: custom ? (DAY.test(to) ? to : "") : today,
    at: id && (kind === "position" || kind === "location") ? { kind, id } : null,
    list: figure in FIGURES ? {
      figure, part: params.get("part") || "", month: params.get("month") || "", asset_id: params.get("asset") || "", key: params.get("key") || "",
      person: params.get("person") || "",
    } : null,
  };
}

// What the server is sent for it, without the list.
export const query = (a) => ({ start: a.start, end: a.end, ...(a.at ? { [`${a.at.kind}_id`]: a.at.id } : {}) });

const LIST = ["list", "part", "month", "asset", "key", "person"];
// The address with something changed. A list belongs to the figures it was opened from: changing the period or the
// place closes it, and opening one keeps both.
export function withPeriod(params, period, dates = null) {
  const q = bare(params);
  for (const k of ["period", "from", "to"]) q.delete(k);
  if (period === "custom") {
    if (dates?.start) q.set("from", dates.start);
    if (dates?.end) q.set("to", dates.end);
  } else if (period !== USUAL) q.set("period", period);
  return q;
}
export function withPlace(params, at) {
  const q = bare(params);
  if (at) q.set("at", `${at.kind}:${at.id}`);
  else q.delete("at");
  return q;
}
export function withList(params, figure, { part, month, asset_id, key, person } = {}) {
  const q = bare(params);
  q.set("list", figure);
  for (const [k, v] of Object.entries({ part, month, asset: asset_id, key, person })) if (v) q.set(k, v);
  return q;
}
export function bare(params) {
  const q = new URLSearchParams(params);
  for (const k of LIST) q.delete(k);
  return q;
}

// The place picker's rows: everything, then the places, then the assets with the way down to each.
export function placeOptions(locations, positions, current) {
  const out = [{ value: "", label: "Everything" }];
  if (locations?.length) out.push({ heading: "Places" }, ...locations.map((l) => ({ value: `location:${l.id}`, label: l.label })));
  if (positions?.length) {
    out.push({ heading: "Assets" });
    for (const p of positions) {
      const hint = (p.path || []).join(" › ");
      out.push({ value: `position:${p.id}`, label: p.tag && p.tag !== p.name ? `${p.tag} · ${p.name}` : p.name, ...(hint ? { hint } : {}) });
    }
  }
  const at = current?.id ? `${current.kind}:${current.id}` : "";
  if (at && !out.some((o) => o.value === at)) out.splice(1, 0, { value: at, label: current.name || "Loading…" });
  return out;
}

// ---- amounts ----------------------------------------------------------------------------------------

const count = (v) => formatDecimals(v, { max: 2 });
export const money = (v) => prefixCurrency(Number.isInteger(v) ? formatCount(v) : formatDecimals(v, { min: 2, max: 2 }));
const wholeMoney = (v) => prefixCurrency(formatDecimals(v, { max: 0 }));
const hours = (v) => `${formatDecimals(v, { max: 2 })} h`; // to the minute, so a list adds up by eye
const days = (v) => `${formatDecimals(v, { max: 1 })} ${v === 1 ? "day" : "days"}`;
export const plural = (n, one, many = `${one}s`) => `${formatCount(n)} ${n === 1 ? one : many}`;

// Each figure: what its rows are called, how its amounts read (one way, or one for each part), the parts drawn by
// month, and the ones a list of it adds up (none where it counts rows).
export const FIGURES = {
  visits: { rows: ["visit"], amount: count, chart: ["on_time", "late", "deferred", "skipped"] },
  overdue: { rows: ["job overdue", "jobs overdue"], amount: count },
  work: { rows: ["work order"], amount: count, chart: ["planned", "unplanned", "other"] },
  repair: { rows: ["repair"], amount: { hours, days }, chart: ["hours"], sums: ["hours", "days"] },
  downtime: { rows: ["stop"], amount: hours, chart: ["unplanned", "planned"], sums: ["unplanned", "planned"] },
  availability: { rows: ["entry", "entries"], amount: { failures: count, unplanned: hours, planned: hours }, sums: ["failures", "unplanned", "planned"] },
  cost: { rows: ["entry", "entries"], amount: money, chart: ["labour", "parts", "other"], sums: ["labour", "parts", "other"] },
  deferred: { rows: ["entry", "entries"], amount: count },
  parts: { rows: ["part used", "parts used"], amount: { quantity: count, cost: money }, sums: ["quantity", "cost"] },
  people: { rows: ["entry", "entries"], amount: hours, sums: ["hours"] },
};

export function amountText(figure, part, value) {
  const how = FIGURES[figure].amount;
  return (typeof how === "function" ? how : how[part])(value || 0);
}

export const partOf = (x, key) => x.parts.find((p) => p.key === key)?.value || 0;

// ---- the figures at the top ---------------------------------------------------------------------------

const NOT_YET = "Not enough yet";

// Done on time, overdue, planned and stopped: a share only where the server gives one (from five), and what it's of.
export function tiles(read) {
  const { visits, overdue, work, downtime } = read.figures;
  const share = (f) => (f.share == null ? (f.of ? NOT_YET : "None") : formatChance(f.share));
  const stopped = partOf(downtime, "unplanned");
  return [
    { label: "Done on time", value: share(visits), hint: visits.of ? `${formatCount(visits.value)} of ${plural(visits.of, "visit")}` : "No visits due" },
    { label: "Overdue now", value: formatCount(overdue.count), hint: overdue.oldest ? `Oldest ${plural(overdue.oldest.days, "day")} late` : "As of today" },
    { label: "Planned work", value: share(work), hint: work.of ? `${formatCount(work.value)} of ${plural(work.of, "work order")}` : "No work orders closed" },
    { label: "Stopped, not planned", value: hoursText(stopped), hint: downtime.unplanned_stops ? `From ${plural(downtime.unplanned_stops, "stop")}` : "None recorded" },
  ];
}

// A figure's own line under its title: what it comes to, with the counts it's from.
export function answerText(x) {
  if (x.key !== "cost" || !x.total) return moneySaid(x.key, x.answer);
  return `${wholeMoney(x.total)} in all.`; // the parts, in the workspace's money, are in the table beside it
}

// The server's sentences give money as a plain number; on screen it has the workspace's symbol, as every other cost does.
const MONEY_SAID = { cost: /^[\d,]+(?= (?:so far on|of it is) )/, parts: /[\d,]+(?= in all\.$)/ };
export const moneySaid = (key, text) => (MONEY_SAID[key] ? text.replace(MONEY_SAID[key], (n) => prefixCurrency(n)) : text);

// The rows beside a figure's chart: {key, label, text, value, share}. The share of the whole only where the figure
// has enough to give one, and never for what isn't part of it (still inside its window, couldn't be judged).
export function partRows(x) {
  const inWhole = x.key === "visits" ? ["on_time", "late", "deferred", "skipped"] : x.key === "work" ? ["planned", "unplanned"] : [];
  return x.parts
    .filter((p) => p.value || !["other", "waiting", "unjudged"].includes(p.key) || x.key === "cost")
    .map((p) => ({ ...p, text: amountText(x.key, p.key, p.value),
      share: x.share != null && inWhole.includes(p.key) ? formatChance(p.value / x.of) : "" }));
}

// ---- by month ------------------------------------------------------------------------------------------

const SHAPES = ["", "/", "x", "."]; // the first is solid: bars differ in fill as well as in colour
const AXES = { visits: "Visits", work: "Work orders", repair: "Hours logged", downtime: "Hours stopped", cost: "Cost" };
const MOST_LABELS = 14; // more bars than this and what's written over them would run together

const isWhole = (x) => x.key === "visits" || x.key === "work";
const judged = (at) => ["on_time", "late", "deferred", "skipped"].reduce((s, k) => s + (at[k] || 0), 0);

// What's written over a month's bar: "5/6" on time of due, or the month's total.
function overText(x, at) {
  const v = (k) => at[k] || 0;
  if (x.key === "visits") return judged(at) ? `${v("on_time")}/${judged(at)}` : "";
  if (x.key === "work") return v("planned") + v("unplanned") ? `${v("planned")}/${v("planned") + v("unplanned")}` : "";
  const total = FIGURES[x.key].chart.reduce((s, k) => s + v(k), 0);
  if (!total) return "";
  return x.key === "cost" ? wholeMoney(total) : formatDecimals(total, { max: 1 });
}

// The chart: a bar a month, a fill for each part, the month's numbers written over it. On a phone the months run
// down the side, so the numbers have room. Null with fewer than two months: a bar on its own shows no trend.
export function monthChart(x, months, { phone = false } = {}) {
  const keys = FIGURES[x.key].chart;
  if (!keys || months.length < 2 || !keys.some((k) => months.some((m) => x.months[m.key]?.[k]))) return null;
  const labels = months.map((m) => shortMonth(m, months));
  const at = months.map((m) => x.months[m.key] || {});
  const bar = (over) => (phone ? { orientation: "h", y: labels, x: over } : { x: labels, y: over });
  const drawn = keys.filter((k) => at.some((m) => m[k]));
  const data = drawn.map((k) => {
    const i = keys.indexOf(k);
    const color = COLORWAY[i];
    const name = x.parts.find((p) => p.key === k).label;
    return {
      type: "bar", name, ...bar(at.map((m) => m[k] || null)),
      marker: { color, line: { color: i ? color : SURFACE, width: i ? 1 : 0 },
        ...(i ? { pattern: { shape: SHAPES[i], size: 6, solidity: 0.45, bgcolor: SURFACE, fgcolor: color } } : {}) },
      customdata: at.map((m) => amountText(x.key, k, m[k])),
      hovertemplate: `%{${phone ? "y" : "x"}}: %{customdata}<extra>${name}</extra>`,
    };
  });
  const written = phone || months.length <= MOST_LABELS;
  if (written) {
    const tops = at.map((m) => keys.reduce((s, k) => s + (m[k] || 0), 0));
    data.push({ type: "scatter", mode: "text", ...(phone ? { y: labels, x: tops } : { x: labels, y: tops }), text: at.map((m) => (phone ? " " : "") + overText(x, m)),
      textposition: phone ? "middle right" : "top center", textfont: { color: INK, size: 12 }, hoverinfo: "skip", showlegend: false, cliponaxis: false });
  }
  const top = Math.max(...at.map((m) => keys.reduce((s, k) => s + (m[k] || 0), 0)));
  // A handful of jobs: whole numbers up the side.
  const whole = isWhole(x) && top <= 5 ? { dtick: 1 } : {};
  const amount = { ...whole, title: { text: AXES[x.key] }, range: [0, top * (phone ? 1.25 : 1.15)], fixedrange: false };
  const names = { type: "category", automargin: true };
  return {
    written,
    data,
    layout: {
      barmode: "stack", bargap: 0.35, showlegend: drawn.length > 1,
      height: phone ? 110 + 30 * months.length : 260, legend: { traceorder: "normal" },
      ...(phone ? { yaxis: { ...names, autorange: "reversed" }, xaxis: amount } : { xaxis: names, yaxis: amount }),
    },
    caption: written && isWhole(x) ? `Written on each bar: ${x.key === "visits" ? "done on time / due" : "planned / planned and not"}.` : "",
  };
}

// "Mar" where the year is plain from the others, "Jan 2026" on the first and on each January.
export function shortMonth(m, months) {
  const first = months[0].key === m.key || m.key.endsWith("-01");
  return months.length > 1 && !first ? m.label.split(" ")[0] + (repeats(m, months) ? ` ${m.label.split(" ")[1]}` : "") : m.label;
}
const repeats = (m, months) => months.length > 12 && months.some((x) => x.key !== m.key && x.key.slice(5) === m.key.slice(5));

// ---- by asset -------------------------------------------------------------------------------------------

// The columns of the table by asset: {key, label, unit, part?, text(row), value(row)}. A dash where there's nothing.
const onTime = (v) => (v.of ? `${formatCount(v.on_time)} of ${formatCount(v.of)}` : "");
const added = (rows, of) => rows.reduce((s, r) => s + of(r), 0);
export const ASSET_COLUMNS = [
  { key: "visits", part: "due", label: "On time", unit: "of visits due", text: (r) => onTime(r.visits) },
  { key: "overdue", label: "Overdue", unit: "now", text: (r) => (r.overdue ? formatCount(r.overdue) : "") },
  { key: "work", part: "either", label: "Planned work", unit: "of closed", text: (r) => {
    const of = r.work.planned + r.work.unplanned;
    return of ? `${formatCount(r.work.planned)} of ${formatCount(of)}` : "";
  } },
  { key: "repair", label: "Repairs", unit: "hours logged", text: (r) => (r.repair.repairs ? (r.repair.with_hours ? hours(r.repair.hours) : "None logged") : "") },
  { key: "downtime", part: "unplanned", label: "Stopped", unit: "not planned", text: (r) => (r.downtime.unplanned ? hours(r.downtime.unplanned) : "") },
  { key: "cost", label: "Cost", unit: "in all", text: (r) => (r.cost.total ? wholeMoney(r.cost.total) : "") },
];

// ---- availability ---------------------------------------------------------------------------------------

// A share of the time to two places, as the reliability pages give an availability; never 100% if it stopped at all.
export const upText = (v) => (v == null ? "" : v >= 1 ? "100%" : v > 0.9999 ? ">99.99%" : availabilityText(v));
const TOO_FEW = "Too few to say";
// Hours: whole from 100 ("2,190 h"), else to the tenth.
const meanText = (v) => `${formatDecimals(v, { max: v >= 100 ? 0 : 1 })} h`;

// The table of assets: {key, label, unit, part?, text(row)}. A column with a part opens what it's from: the asset's
// failures, or its stops. ``fewest``: how many a mean is given from.
export const UP_COLUMNS = [
  { key: "all", label: "Availability", unit: "all stops", text: (r) => upText(r.availability) || "No stops recorded" },
  { key: "unplanned", label: "Availability", unit: "unplanned stops only", text: (r) => upText(r.availability_unplanned) },
  { key: "failures", part: "failures", label: "Failures", unit: "in the period", text: (r) => (r.failures ? formatCount(r.failures) : "") },
  { key: "between", label: "Mean time between failures", unit: "of running time",
    text: (r, fewest) => (r.mean_between ? meanText(r.mean_between) : r.failures >= fewest ? "No running time" : r.failures ? TOO_FEW : "") },
  { key: "stopped", part: "unplanned", label: "Stopped", unit: "not planned", text: (r) => (r.stopped.unplanned ? hours(r.stopped.unplanned) : "") },
  { key: "each", label: "Mean time stopped", unit: "each unplanned stop", text: (r) => (r.mean_stopped ? meanText(r.mean_stopped) : r.unplanned_stops ? TOO_FEW : "") },
];

// The figure's note about repairs that named no failure mode, apart: {n: "2 repairs", rest: " named no failure mode, so…", note},
// for the number to open them; null when there are none.
export function unnamedRepairs(x) {
  const n = x.unnamed ? plural(x.unnamed, "repair") : "";
  const note = n && x.notes.find((t) => t.startsWith(`${n} named no failure mode`));
  return note ? { n, rest: note.slice(n.length), note } : null;
}

// ---- by person ------------------------------------------------------------------------------------------

// Whether anyone is named on the work, or on its hours: with nobody, there's no table to show.
export const hasPeople = (x) => x.listed.some((r) => r.key !== "nobody");

// Hours by who worked them; the rest by who leads each work order. Every column adds up to its own figure.
export const PERSON_COLUMNS = [
  { key: "people", label: "Hours", unit: "logged", text: (r) => (r.hours ? hours(r.hours) : ""), sum: (rows) => hours(added(rows, (r) => r.hours)) },
  { key: "visits", part: "due", label: "On time", unit: "of visits due", text: (r) => onTime(r.visits),
    sum: (rows) => onTime({ on_time: added(rows, (r) => r.visits.on_time), of: added(rows, (r) => r.visits.of) }) },
  { key: "overdue", label: "Overdue", unit: "now", text: (r) => (r.overdue ? formatCount(r.overdue) : ""), sum: (rows) => formatCount(added(rows, (r) => r.overdue)) },
  { key: "work", label: "Closed", unit: "work orders", text: (r) => (r.closed ? formatCount(r.closed) : ""), sum: (rows) => formatCount(added(rows, (r) => r.closed)) },
];

// ---- a list ----------------------------------------------------------------------------------------------

// What a share is of ("5 of 6"), opened as one list; and what a figure says it leaves out.
const WHOLE = { due: "All that were due", either: "Planned and not planned", unnamed: "Repairs with no failure mode" };

// "Done on time: Late" for the page a figure opens.
export function listTitle(list, read) {
  const x = read?.figures?.[list.figure];
  const part = x?.parts.find((p) => p.key === list.part)?.label || WHOLE[list.part];
  return `${x?.title || "Performance"}${part ? `: ${part}` : ""}`;
}

// The columns of amounts in a list: each part of a figure that adds up (hours, money), none for one that counts rows.
export const amountColumns = (found, x) => (FIGURES[found.figure].sums || [])
  .filter((k) => !found.part || found.part === k)
  .map((k) => ({ key: k, label: x.parts.find((p) => p.key === k).label, text: (v) => (v == null ? "" : amountText(found.figure, k, v)) }));

// "14 visits", or "7 stops · Not planned 46 h · Planned 6.5 h": how many are listed, and what they come to.
export const listCount = (found, x) => [plural(found.total, ...(found.part === "unnamed" ? ["repair"] : FIGURES[found.figure].rows)),
  ...amountColumns(found, x).filter((c) => found.adds?.[c.key]).map((c) => `${c.label} ${c.text(found.adds[c.key])}`)].join(" · ");

// What a list is of, under its title: the days, the place, and which month, asset, person, reason or part was opened.
export function listScope(list, read, fmtDate = (d) => d) {
  const month = read.months.find((m) => m.key === list.month)?.label;
  const x = read.figures[list.figure];
  return [list.figure === "overdue" ? `As of ${fmtDate(read.today)}` : month || `${fmtDate(read.start)} to ${fmtDate(read.end)}`,
    read.scope.kind !== "all" && read.scope.name,
    read.assets.find((r) => r.id === list.asset_id && r.id !== read.scope.id)?.name,
    list.key && list.key !== read.scope.id && (x.reasons?.find((r) => r.key === list.key)?.reason || x.listed?.find((p) => p.key === list.key)?.name || list.key),
    list.person && (read.figures.people?.listed.find((p) => p.key === list.person)?.name || list.person)].filter(Boolean);
}

export const OUTCOMES = {
  on_time: { label: "On time", tone: "success" }, late: { label: "Late", tone: "danger" }, deferred: { label: "Deferred", tone: "warning" },
  skipped: { label: "Skipped", tone: "warning" }, waiting: { label: "Inside its window", tone: "neutral" }, unjudged: { label: "Not judged", tone: "neutral" },
};

// What happened, in a line: the server's own words, with how late or how long.
export function rowText(row, fmtDate = (d) => d) {
  const bits = [];
  if (row.outcome === "on_time" || row.outcome === "late" || row.outcome === "deferred") {
    bits.push(row.done_on ? `Done ${fmtDate(row.done_on)}` : row.outcome === "on_time" ? "" : "Not done yet");
  }
  // One deferred isn't called late: it's past the window it began with, and still to do until its new date.
  if (row.outcome === "deferred") {
    if (row.done_on) bits.push(`${plural(row.days_late, "day")} past its window`);
  } else if (row.days_late > 0) bits.push(`${plural(row.days_late, "day")} late`);
  const last = bits.filter(Boolean).join(", ");
  // The chip beside it has said "Skipped".
  const text = row.outcome === "skipped" ? (row.text || "").replace(/^Skipped(: )?/, "") : row.text;
  return [last, text].filter(Boolean).join(". ");
}
