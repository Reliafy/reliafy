// The quick forecast tool opened from the Explorer (Open in › on a position, task or package;
// forecast plan step 2, Nov 2026): no form, the records are the inputs. The answer is lines by owner
// (GET /api/maintenance/<kind>/<id>/forecast-lines): each task's own line (certain), each failure
// mode's line with its follow-on (found at an inspection) and corrective (after a failure) lines
// (worked out, with ranges), a total, and what's not counted with where to fix it. Pure parts,
// tested in forecastLines.test.js; drawn by views/ForecastTool.jsx.

import { formatBound, formatCount, formatDecimals, formatNumber, formatPercentDecimals, roundSig } from "./format.js";
import { LEVEL_TEXT } from "./levels.js";
import { formatDate, formatDateTime, formatDay } from "./dates.js";
import { typedNumber } from "./typedNumber.js";

// A number to n significant figures through the shared formatter (never a long float).
const sig = (v, n = 3) => formatNumber(v, { sig: n });

// An expected count of events: 3 significant figures; a very small count reads "≈ 0.002" (to one
// figure), and one under 0.0005 "≈ 0", never a long decimal or "6.79e-12" (the server's
// sentences say it the same way: forecast_lines.count_words).
export function countText(v) {
  if (v == null || v === "" || !Number.isFinite(Number(v))) return "—";
  const n = Number(v);
  if (n <= 0) return "0";
  if (n < 0.0005) return "≈ 0";
  if (n < 0.01) return `≈ ${formatDecimals(roundSig(n, 1), { max: 3 })}`;
  return sig(n);
}

// Hours and money on a line that's almost nothing (a failure so unlikely it costs a fraction of
// a cent) read "≈ 0 h" and "≈ $0", never "6.79e-12 h".
export const hoursText = (v) => {
  const n = Number(v);
  return `${Number.isFinite(n) && n > 0 && n < 0.01 ? countText(n) : sig(v)} h`;
};
export const tidyMoney = (money) => (v) => {
  const n = Number(v);
  return Number.isFinite(n) && n !== 0 && Math.abs(n) < 0.0005 ? `≈ ${money(0)}` : money(v);
};

// The failures expected over the horizon, from a forecast's lines: the corrective lines added
// up (the failures the checks miss), or null when there are none.
export function failuresExpected(lines) {
  const corr = (lines?.lines || []).filter((l) => l.kind === "corrective" && l.times?.expected != null);
  if (!corr.length) return null;
  return corr.reduce((a, l) => a + Number(l.times.expected || 0), 0);
}

// The 90% two-sided range on that figure: the one corrective line's own; with several, the forecast's
// range on all its failures when they're the same figure (no check finds any first). Null otherwise:
// ranges on separate lines don't add.
export function failuresRange(out) {
  const corr = (out?.lines?.lines || []).filter((l) => l.kind === "corrective" && l.times?.expected != null);
  if (!corr.length) return null;
  if (corr.length === 1) return corr[0].times.interval || null;
  const sum = failuresExpected(out.lines);
  const t = out.totals || {};
  const r = t.failures_range;
  if (t.failures == null || !r || r[0] == null || r[1] == null) return null;
  return Math.abs(Number(t.failures) - sum) <= 1e-3 * Math.max(1, sum) ? r : null;
}

const KIND_LABEL = { follow_on: "Follow-on: found at an inspection", corrective: "Corrective: after a failure" };
// How each line's figure is counted, in plain words (#993: not "Certain" / "Worked out").
const NUMBER_WORDS = { certain: "From the schedule", "worked out": "From the life model", simulated: "Simulated from the life model" };

// The one line under every forecast on what its ranges mean (#993: "0.0465 (0 to 0)" read as no range).
export const RANGE_NOTE = `Ranges are ${LEVEL_TEXT} two-sided; on a count of failures they're whole numbers.`;

// "1 weeks", as the schedule keeps it, read as "1 week".
const onceUnit = (every) => String(every || "").replace(/^1 (\w+)s$/, "1 $1");

// The table's rows in order: tasks (and visits) first, then each failure mode with its two lines
// under it. [{id, depth, owner, meta, times, hours, cost, spares, number, gaps}]
export function tableRows(lines) {
  const all = lines?.lines || [];
  const planned = all.filter((l) => l.kind === "planned");
  const groups = all.filter((l) => l.kind === "failures");
  const rows = planned.map((l) => ({
    id: l.id, depth: 0, owner: l.owner, link: l.link || null,
    meta: [onceUnit(l.how_often), l.position?.name, l.does?.text, l.note].filter(Boolean).join(" · "),
    marker: l.does?.marker || null, line: l,
  }));
  for (const g of groups) {
    const on = g.where || g.on || g.position?.name || "";
    const found = g.found_share != null ? `finds ${Math.round(g.found_share * 100)}% in time` : "";
    rows.push({ id: g.id, depth: 0, owner: g.owner, link: g.link || null,
      meta: [on, g.life === g.owner ? "" : g.life, found].filter(Boolean).join(" · "), line: g, group: true });
    for (const id of g.lines || []) {
      const l = all.find((x) => x.id === id);
      if (l) rows.push({ id: l.id, depth: 1, owner: KIND_LABEL[l.kind] || l.kind, meta: "", line: l });
    }
  }
  return rows;
}

// A line's cells: times (a range for a chance), hours, cost and spares, or why one isn't known.
export function cells(line, given = (v) => `$${sig(v, 4)}`) {
  const money = tidyMoney(given);
  const t = line.times || {};
  const chance = line.number !== "certain";
  const times = t.expected == null ? "—" : chance
    ? `${countText(t.expected)}${t.interval ? ` (${countText(t.interval[0])} to ${countText(t.interval[1])})` : ""}` : countText(t.expected);
  const gap = (view) => (line.gaps || []).find((g) => g.view === view)?.text || null;
  const amount = (b, fmt, view) => {
    if (line.kind === "failures") return { text: "", gap: null };
    if (b == null) return { text: null, gap: gap(view) };
    return { text: fmt(b.expected), gap: null };
  };
  const spares = (line.spares || []).map((s) => `${countText(s.expected)} × ${s.name}`).join("; ");
  return {
    times,
    hours: amount(line.hours, hoursText, "hours"),
    cost: amount(line.cost, money, "cost"),
    spares: line.kind === "failures" ? "" : spares || "—",
    number: NUMBER_WORDS[line.number] || line.number,
  };
}

// Said on a failures figure that rests on running all the time (the server's own words, #1010).
export const ASSUMES_24H = "assuming it runs 24 h a day: no duty or hours counter set";

// No duty set, so the hours are the hour meter's own rate (the readings' recent use): said on the
// figure that rests on it, so a rate worked out from readings never reads as a plan.
export function inferredRateText(out) {
  const rate = Number(out?.hours_rate_per_day);
  if (out?.hours_source !== "rate" || !(rate > 0)) return "";
  return `at about ${sig(rate, 3)} h a day, worked out from its hour-meter readings (no duty set)`;
}

// A view's figures as labelled tiles: {tiles [{label, value, hint?}] (four at most), more [{label, value}]
// (the figures past four, for a Details fold), known, leavesOut, gap (what isn't recorded, or null), empty}.
// The window is on the card's own controls, so it isn't repeated in the labels.
export function headline(out, view, given = (v) => `$${sig(v, 4)}`) {
  const money = tidyMoney(given);
  const tot = out.lines?.totals || {};
  if (view === "spares") {
    const sp = tot.spares || {};
    const likes = sp.like_items;
    const certain = (sp.items || []).filter((x) => x.certain);
    const tiles = [];
    if (likes) {
      tiles.push({ label: "Like items to replace failures", value: countText(likes.expected),
        hint: formatBound(likes.expected, { lower: likes.interval[0], upper: likes.interval[1] }, { fmt: countText }) || undefined });
    }
    for (const c of certain) tiles.push({ label: c.name, value: countText(c.expected), hint: "From the schedule" });
    if (!tiles.length) {
      // A life here that couldn't be forecast isn't "none": what it needs is under Not counted.
      const missing = (out.lines?.not_counted || []).some((x) => x.kind === "not_forecast");
      tiles.push(missing ? { label: "Spares", value: "Not known", hint: "See Not counted" } : { label: "Spares", value: "None recorded" });
    }
    return withNoFailure(out, { tiles, known: sp.known !== false, leavesOut: sp.leaves_out || [] });
  }
  // On the Hours forecast, the hours it runs lead: its own plan's or counter's, over the window.
  const own = view === "hours" && hoursCount(out) ? hourColumns(out).find((c) => c.key === "own") : null;
  const runs = own ? [{ label: "Operating hours", value: `${formatNumber(own.total, { sig: 5 })} h`,
    hint: out.hours_source === "rate" ? "At its readings' rate" : "From its operating plan" }] : [];
  // Nothing here to forecast from (no task, no item fitted with a life): never a bare "0 h" or "$0".
  const anything = ["hours", "cost"].some((k) => Number(tot[k]?.expected) > 0);
  if (!(out.lines?.lines || []).length && !anything) {
    const why = (out.lines?.not_counted || []).length ? " See Not counted for what's missing." : "";
    return { tiles: runs, more: [], known: false, leavesOut: [], empty: true,
      gap: `Nothing here has a task, or an item fitted with a life model: add a task, or fit an item at a position with a life model.${why}` };
  }
  const key = view === "hours" ? "hours" : "cost";
  const t = tot[key] || {};
  const fmt = key === "hours" ? hoursText : money;
  const known = t.known !== false;
  const ranged = t.interval && t.interval[0] !== t.interval[1];
  // The one failures figure (the run-sheet's "≈ 0.002 per plan"): the corrective lines added up.
  const failures = failuresExpected(out.lines);
  // With its 90% two-sided range (the bounds rule), as the table shows it.
  const fr = failures != null ? failuresRange(out) : null;
  const frRow = fr ? formatBound(failures, { lower: fr[0], upper: fr[1] }, { fmt: countText }) : "";
  // No duty and no hours counter: the failures rest on running 24 h a day, said on the figure (#1010).
  const assumes24h = failures != null && !!out.totals?.assumes_24h;
  const inferred = failures != null ? inferredRateText(out) : "";
  // Nothing known at all is never "0 h known hours" (#993): that the hours or costs aren't recorded is
  // said under the tiles (`gap`).
  const none = !known && !(Number(t.expected) > 0);
  const what = key === "hours" ? "labour hours" : "costs";
  const gap = none ? `The ${what} aren't recorded for this work (the tasks' and the repairs'), so none are counted: see Not counted for what to add.` : null;
  const tiles = [...runs];
  const label = key === "hours" ? "Labour hours" : "Cost";
  if (!none) {
    const range = ranged ? formatBound(t.expected || 0, { lower: t.interval[0], upper: t.interval[1] }, { fmt }) : "";
    tiles.push({ label, value: fmt(t.expected || 0),
      hint: [range || null, known ? null : `known ${what} only`].filter(Boolean).join("; ") || undefined });
  } else if (failures == null) {
    tiles.push({ label, value: "Not recorded" });
  }
  if (failures != null) {
    // "missed by the checks" said plainly (#993), and only where there are checks to miss them.
    const checks = (out.lines?.lines || []).some((l) => l.kind === "follow_on");
    const hint = [frRow || null, checks ? "the ones a check doesn't catch first" : null,
      assumes24h ? ASSUMES_24H : inferred || null].filter(Boolean).join("; ");
    tiles.push({ label: "Failures expected", value: countText(failures), ...(hint ? { hint } : {}) });
  }
  const kinds = [];
  if (key === "cost" && t.by_kind) {
    kinds.push({ label: "Planned", value: money(t.by_kind.planned || 0) });
    if (out.lines.lines.some((l) => l.kind === "follow_on")) kinds.push({ label: "Follow-on", value: t.by_kind.follow_on ? money(t.by_kind.follow_on) : "not known" });
    if (out.lines.lines.some((l) => l.kind === "corrective")) kinds.push({ label: "Corrective", value: money(t.by_kind.corrective || 0) });
  }
  return withNoFailure(out, { tiles, kinds, known, leavesOut: t.leaves_out || [], gap });
}

// A chance as people read it: "90.5%", "3.23%"; "under 0.1%" and "over 99.9%" at the ends.
export function percentText(p) {
  const n = Number(p);
  if (!Number.isFinite(n)) return "—";
  if (n < 0.001) return "under 0.1%";
  if (n > 0.999 && n < 1) return "over 99.9%";
  return `${formatNumber(n * 100)}%`;
}

// A stock's chance of being enough beside a service level: one decimal, more where rounding would put it on the
// other side of the level (one fewer's 94.96% isn't "95.0%" at 95%).
export function enoughText(p, level) {
  const n = Number(p);
  if (p == null || !Number.isFinite(n) || n < 0.001 || n > 0.999) return percentText(p ?? NaN);
  const shows = (d) => Math.round(n * 100 * 10 ** d) / 10 ** d >= level * 100 - 1e-9;
  let decimals = 1;
  while (decimals < 6 && shows(decimals) !== n >= level - 1e-9) decimals += 1;
  return formatPercentDecimals(n, { decimals });
}

// The chance of no failure at all across every life here as a tile (the server's own rounding,
// `percent`), then the cost split by kind; the figures past four go to `more` (a Details fold).
function withNoFailure(out, h) {
  const nf = out.totals?.no_failure;
  const all = [...h.tiles];
  if (nf && nf.probability != null) {
    all.push({ label: "No failure at all", value: nf.percent || percentText(nf.probability),
      hint: nf.independent ? `${nf.lives} lives, independent` : null });
  }
  all.push(...(h.kinds || []));
  const { kinds: _kinds, ...rest } = h;
  return { ...rest, tiles: all.slice(0, 4), more: all.slice(4).map(({ label, value }) => ({ label, value })) };
}

// The line under the header: "3 lives (age now 900 h each) · Hours from the operating plan (…) · 12 months".
export function metaLine(out) {
  const groups = (out.lines?.lines || []).filter((l) => l.kind === "failures");
  const bits = [];
  if (groups.length) {
    // Each life in its own group's unit (a line in days beside one in hours).
    const unitOf = (g) => (g.unit === "hours" ? "h" : g.unit || "");
    const lives = groups.flatMap((g) => (g.ages || []).filter((a) => a != null).map((a) => ({ a, u: unitOf(g) })));
    const oneUnit = lives.every((x) => x.u === lives[0].u);
    const same = lives.length && oneUnit && lives.every((x) => x.a === lives[0].a);
    const withUnit = (a, u) => `${sig(a, 4)}${u ? ` ${u}` : ""}`;
    const listed = same ? `${withUnit(lives[0].a, lives[0].u)}${lives.length === 1 ? "" : " each"}`
      // A fleet's (over 6): the youngest and the oldest, not every age.
      : oneUnit && lives.length > 6 ? `${sig(Math.min(...lives.map((x) => x.a)), 4)} to ${withUnit(Math.max(...lives.map((x) => x.a)), lives[0].u)}`
      : oneUnit ? `${lives.map((x) => sig(x.a, 4)).join(", ")}${lives[0].u ? ` ${lives[0].u}` : ""}`
      : lives.map((x) => withUnit(x.a, x.u)).join(", ");
    // One part: its name and how old it is now ("1 life (2,986 h)" didn't say what the hours were).
    const name = groups.length === 1 && lives.length === 1 ? groups[0].where || groups[0].on || groups[0].position?.name : null;
    bits.push(name ? `${name}, age now ${listed}`
      : `${lives.length} ${lives.length === 1 ? "life" : "lives"}${lives.length ? ` (${same ? "age" : "ages"} now ${listed})` : ""}`);
  }
  // Lives in km (or another use that isn't hours): what lays them on dates. The hours are said when a
  // life or a task goes by them.
  for (const text of (out.use_basis || []).slice(0, 2)) bits.push(text[0].toUpperCase() + text.slice(1));
  if (out.hours_basis && hoursCount(out)) bits.push(out.hours_basis);
  return bits.join(" · ");
}

// What's not counted, one line for each reason: over three positions left out for the same reason are one
// line (512 door engines with no km a day), with the first of them to open and `items`, each position with
// its own link. [{text, link, fix, n, items?}]
export function notCountedLines(rows) {
  return byReason((rows || []).map(withFix), (x) => `${x.fix || ""}|${afterName(x)}`).flatMap((all) => {
    if (all.length === 1) return [{ text: all[0].text, link: all[0].link || null, fix: all[0].fix || null, n: 1 }];
    const first = all[0];
    return [{ text: `${positionsText(all)}: ${afterName(first)}`,
      link: first.link || null, fix: first.link && first.fix ? `${first.fix} the first` : null, n: all.length,
      items: all.map((x) => ({ name: x.position.name, link: x.link || null, fix: x.fix || null })) }];
  });
}

// A position with a life model and nothing fitted has no age to count failures from: the way on is its
// Summary, where Fit an item… is.
const nothingFitted = (x) => x.kind === "not_forecast" && afterName(x) === "nothing fitted here";
const withFix = (x) => (nothingFitted(x) && x.link
  ? { ...x, fix: "Fit an item", link: x.link.replace(/([?&])tab=[^&]*/, "$1tab=summary") } : x);

// Why there's no stock to hold on a forecast opened from the Explorer, and where to put that right:
// {text, link, fix}. Positions with a life model and nothing fitted come first (a built item's parts, until
// what's in them is recorded), then positions with no life model.
export function holdGap(out) {
  const rows = (out?.lines?.not_counted || []).map(withFix);
  const empty = rows.filter(nothingFitted);
  const none = rows.filter((x) => x.kind === "no_life_model");
  const at = (all) => (all.length === 1 ? all[0].position.name : `${formatCount(all.length)} positions`);
  if (empty.length) {
    return { text: `Nothing to hold for yet: ${at(empty)} ${empty.length === 1 ? "has" : "have"} a life model and no item fitted, so there's no age to count failures from.`,
      link: empty[0].link || null, fix: empty.length === 1 ? "Fit an item" : `Fit an item at ${empty[0].position.name}` };
  }
  if (none.length) {
    return { text: `Nothing to hold for yet: ${at(none)} ${none.length === 1 ? "has" : "have"} no life model, so no failures are counted.`,
      link: none[0].link || null, fix: none.length === 1 ? "Link a model" : `Link a model at ${none[0].position.name}` };
  }
  // Nothing fitted and no life anywhere in it: the server lists only positions with something on them. Its own
  // Models tab is where a life goes on, or on a position inside it.
  if (!(out?.lines?.lines || []).some((l) => l.kind === "failures") && out?.from?.kind === "position" && out.from.link) {
    const link = /[?&]tab=/.test(out.from.link) ? out.from.link.replace(/([?&])tab=[^&]*/, "$1tab=models") : `${out.from.link}&tab=models`;
    return { text: `Nothing to hold for yet: ${out.from.name} has no life model on it or on anything inside it, so no failures are counted.`,
      link, fix: "Add a life model" };
  }
  return { text: "No part here has a count of failures worked out, so there's nothing to hold for yet.", link: null, fix: null };
}
// What's said of a position after its name ("Door engine D01: nothing fitted here"); null when the row
// names none, or its words start another way.
const afterName = (x) => {
  const name = x.position?.name;
  return name && String(x.text).startsWith(`${name}: `) ? x.text.slice(name.length + 2) : null;
};
// "512 positions (Door engine D01 and 511 more)".
export const positionsText = (rows) => `${formatCount(rows.length)} positions (${rows[0].position.name} and ${formatCount(rows.length - 1)} more)`;
// Rows on positions, together where over three say the same thing (`words`, null: on its own); three or
// fewer stay apart, each in its place. [[row]]
export function byReason(rows, words) {
  const groups = new Map();
  for (const x of rows || []) {
    const said = afterName(x) == null && x.text != null ? null : words(x);
    const key = said == null ? Symbol("own") : `${x.kind || ""}|${said}`;
    groups.set(key, [...(groups.get(key) || []), x]);
  }
  return [...groups.values()].flatMap((all) => (all.length > 3 ? [all] : all.map((x) => [x])));
}

// The operating hours beside By month: the opened position's own (its plan or its hours counter),
// else one column for each position below it with hours of its own (a fleet of rigs, each on its
// own plan). [{key, label, hours [per period], total}]; [] when nothing here has hours.
export function hourColumns(out) {
  const rows = out?.rows || [];
  if (rows.length && rows.every((r) => r.hours != null)) {
    const rate = Number(out.hours_rate_per_day);
    const label = out.hours_source === "rate" && rate > 0 ? `Operating hours (about ${sig(rate, 3)} h a day from its readings)` : "Operating hours";
    return [{ key: "own", label, hours: rows.map((r) => r.hours),
      total: out.totals?.hours ?? rows.reduce((a, r) => a + Number(r.hours || 0), 0) }];
  }
  return (out?.hours_by_position || []).map((p) => ({ key: p.position.id, label: `${p.position.name}: hours`, hours: p.hours, total: p.total }));
}

// Whether the operating hours say anything here: not when every life is in km (or another use that isn't
// hours) and no task goes by hours.
export const hoursCount = (out) => !(out?.use_only && !(out.tasks || []).some((t) => t.by_use));

// What the lives in km (or landings, cycles) run each period, beside By month: one column for all that run
// the same, "Distance, each" for a fleet's. [{key, label, unit, amounts [per period], total}]
const DISTANCE = /^(km|kms|kilomet(re|er)s?|mi|miles?)$/i;
const shortUnit = (unit) => (/^kilomet(re|er)s?$/i.test(unit) ? "km" : unit);
export const countedText = (v, unit) => (v == null ? "—" : `${formatNumber(v, { sig: 5 })} ${shortUnit(unit)}`);
const countedWord = (unit) => (DISTANCE.test(unit) ? "Distance" : `${unit[0].toUpperCase()}${unit.slice(1)}`);
export function countedColumns(out) {
  const all = (out?.use_by_period || []).filter((u) => u.unit);
  return all.map((u, k) => {
    const who = all.length === 1 ? (u.items > 1 ? ", each" : "")
      : `: ${u.items > 1 ? `${formatCount(u.items)} positions, each` : u.positions?.[0]?.name || "one position"}`;
    return { key: `use:${k}`, label: `${countedWord(u.unit)}${who}`, unit: shortUnit(u.unit), amounts: u.amounts || [], total: u.total };
  });
}

// By month (or week) as a CSV: each period's dates, distance (or other use), operating hours, tasks, labour,
// planned cost, failures and unplanned cost, every hour column included (the screen shows at most four).
export function byPeriodCsv(out) {
  const use = countedColumns(out);
  const cols = hoursCount(out) ? hourColumns(out) : [];
  const n4 = (v) => (v == null || !Number.isFinite(Number(v)) ? "" : roundSig(Number(v), 4));
  const head = ["from", "to", ...use.map((u) => `${u.label} (${u.unit})`), ...cols.map((c) => (c.key === "own" ? "operating_hours" : c.label)), "tasks", "labour_hours",
    "planned_cost", "failures", "unplanned_cost"];
  return [head, ...(out?.rows || []).map((r, k) => [r.start, r.end, ...use.map((u) => (u.amounts[k] == null ? "" : roundSig(Number(u.amounts[k]), 6))), ...cols.map((c) => n4(c.hours[k])), r.tasks,
    n4(r.labour_hours), n4(r.planned_cost), n4(r.failures), n4(r.unplanned_cost)])];
}

// Each part's failures on both sides of a plan what-if (two parts or more), so the split by part
// follows the what-if as the total does.
function partRows(now, alt, diff, dash) {
  const ids = [];
  const name = {};
  for (const x of [...(now.parts || []), ...(alt.parts || [])]) {
    const id = x.position?.id;
    if (id && !ids.includes(id)) { ids.push(id); name[id] = x.position.name; }
  }
  // A fleet's (512 door engines) are in the total: a line for each would bury it.
  if (ids.length < 2 || ids.length > 12) return [];
  const of = (side, id) => (side.parts || []).find((x) => x.position?.id === id)?.failures ?? null;
  return ids.map((id) => {
    const a = of(now, id);
    const b = of(alt, id);
    return { key: `part:${id}`, label: `${name[id]}: failures expected`, now: a == null ? dash : countText(a),
      alt: b == null ? dash : countText(b), change: diff(a ?? 0, b ?? 0, countText) };
  });
}

// An unsaved what-if operating plan beside the plans as they are (the forecast's plan_whatif): the rows
// of the comparison, [{key, label, now, alt, change}], each already in words. Operating hours are the
// opened position's own, else the positions' with hours of their own added up; services list each
// task's dates (the moment, by use).
export function planCompareRows(side, given = (v) => `$${sig(v, 4)}`) {
  const money = tidyMoney(given);
  // Like with like: the what-if position's own hours on both sides (target_hours), never
  // the parts' hours added up on one side against the position's on the other.
  const hoursOf = (x) => ("target_hours" in x ? x.target_hours : x.hours ?? null);
  const MINUS = "\u2212";
  const diff = (a, b, fmt) => {
    if (a == null || b == null) return "";
    const d = Number(b) - Number(a);
    if (Math.abs(d) < 1e-9) return "no change";
    return `${d > 0 ? "+" : MINUS}${fmt(Math.abs(d))}`;
  };
  const range = (x) => (x.failures_range && x.failures_range[0] != null ? ` (${countText(x.failures_range[0])} to ${countText(x.failures_range[1])})` : "");
  const pct = (p) => (p == null ? "\u2014" : percentText(p));
  const pts = (a, b) => (a == null || b == null ? "" : Math.abs(b - a) < 5e-5 ? "no change"
    : `${b > a ? "+" : MINUS}${formatNumber(Math.abs(b - a) * 100, { sig: 2 })} points`);
  const { as_is: now, whatif: alt } = side;
  const h = (v) => (v == null ? "\u2014" : `${formatNumber(v, { sig: 5 })} h`);
  const dash = "\u2014";
  // A life in km: what each runs over the window on both sides, before the hours.
  const [mine, theirs] = [now, alt].map((x) => (x.use?.length === 1 ? x.use[0] : null));
  const use = mine || theirs;
  const same = !mine || !theirs || mine.unit === theirs.unit;
  const rows = [
    ...(use && same ? [{ key: "use", label: `${countedWord(use.unit)}${use.items > 1 ? ", each" : ""}`, now: countedText(mine?.total, use.unit),
      alt: countedText(theirs?.total, use.unit), change: diff(mine?.total, theirs?.total, (v) => countedText(v, use.unit)) }] : []),
    { key: "hours", label: side.position?.name ? `Operating hours: ${side.position.name}` : "Operating hours", now: h(hoursOf(now)), alt: h(hoursOf(alt)), change: diff(hoursOf(now), hoursOf(alt), (v) => `${formatNumber(v, { sig: 4 })} h`) },
    { key: "failures", label: `Failures expected (${LEVEL_TEXT} two-sided)`, now: now.failures == null ? dash : `${countText(now.failures)}${range(now)}`,
      alt: alt.failures == null ? dash : `${countText(alt.failures)}${range(alt)}`, change: diff(now.failures, alt.failures, countText) },
    ...partRows(now, alt, diff, dash),
    { key: "none", label: "No failure at all", now: now.no_failure_percent || pct(now.no_failure), alt: alt.no_failure_percent || pct(alt.no_failure), change: pts(now.no_failure, alt.no_failure) },
    { key: "unplanned", label: "Failure cost", now: now.failure_cost == null ? dash : money(now.failure_cost),
      alt: alt.failure_cost == null ? dash : money(alt.failure_cost), change: diff(now.failure_cost, alt.failure_cost, money) },
    { key: "planned", label: "Planned cost", now: money(now.planned_cost || 0), alt: money(alt.planned_cost || 0), change: diff(now.planned_cost || 0, alt.planned_cost || 0, money) },
    { key: "cost", label: "Cost in all", now: money(now.cost || 0), alt: money(alt.cost || 0), change: diff(now.cost || 0, alt.cost || 0, money) },
  ];
  // Services added or dropped whose cost isn't recorded (#993): the planned cost can't show them, so the
  // change says so ("+1 service, cost unknown"), never "$0 → $0, no change".
  const unpriced = (alt.services || []).concat((now.services || []).filter((t) => !(alt.services || []).some((x) => x.id === t.id)))
    .filter((t) => t.cost_known === false)
    .reduce((a, t) => {
      const times = (x) => (x ? (x.moments?.length ? x.moments : x.dates || []).length : 0);
      return a + times((alt.services || []).find((x) => x.id === t.id)) - times((now.services || []).find((x) => x.id === t.id));
    }, 0);
  if (unpriced) {
    const plan = rows.find((r) => r.key === "planned");
    const said = `${unpriced > 0 ? "+" : MINUS}${Math.abs(unpriced)} ${Math.abs(unpriced) === 1 ? "service" : "services"}, cost unknown`;
    plan.change = plan.change === "no change" ? said : `${plan.change}; ${said}`;
  }
  const when = (t) => (t.moments?.length ? t.moments.map((m) => formatDateTime(`${m}:00`)) : (t.dates || []).map((d) => formatDate(d)));
  for (const t of now.services || []) {
    const other = (alt.services || []).find((x) => x.id === t.id) || { dates: [], moments: [] };
    const a = when(t);
    const b = when(other);
    const n = b.length - a.length;
    rows.push({ key: `task:${t.id}`, label: t.name, task: true, now: a.length ? a.join("; ") : "none",
      alt: b.length ? b.join("; ") : "none",
      change: n === 0 ? (a.join() === b.join() ? "no change" : "moved") : `${n > 0 ? "+" : MINUS}${Math.abs(n)}` });
  }
  return rows;
}

// How many to hold, per part, at a service level (the chance of not running out over the window), read off
// each part's count distribution the server sends (cdf: the chance of 0, 1, 2… or fewer), as the server's
// hold_at: the smallest stock whose chance reaches the level. [{key, name, where, expected, hold, enough,
// oneLess, cdf}]; the parts first, then all like items together when there's more than one part. A row is named as
// the storeroom would (the name its positions share, or their class, with the items' part number), and the life
// model or failure mode it's forecast from is said under it.
export function holdAt(cdf, level) {
  if (!cdf || !cdf.length) return null;
  let at = cdf.findIndex((c) => c >= level - 1e-9);
  if (at < 0) at = cdf.length - 1;
  return { hold: at, enough: cdf[at], oneLess: at > 0 ? cdf[at - 1] : 0 };
}

// The time the stock to hold covers, for its column: "12 months", "10 weeks", "14 Dec 2026 to 24 Dec 2026".
export function holdSpan(of) {
  if (of?.starts_later && of.span_text) return of.span_text;
  const w = of?.window;
  if (!w) return countWord(of?.months || 12, "month");
  const unit = String(w.unit || "").replace(/s$/, "");
  return countWord(w.value, unit);
}
const countWord = (n, word) => `${formatNumber(n, { sig: 6 })} ${word}${Number(n) === 1 ? "" : "s"}`;

export function holdRows(spares, level = 0.95) {
  const rows = [];
  const parts = spares?.parts || [];
  for (const [k, p] of parts.entries()) {
    const h = holdAt(p.cdf, level);
    if (!h) continue;
    // Two failure modes of one part are two rows: each says its own.
    const named = p.part && parts.filter((x) => x.part === p.part).length === 1;
    const at = p.positions > 1 ? `${p.positions} positions` : "";
    rows.push({ key: `p${k}`, expected: p.expected, cdf: p.cdf, ...h,
      ...(named ? { name: p.part_number ? `${p.part} (${p.part_number})` : p.part, where: [at, p.name === p.part ? "" : p.name].filter(Boolean).join(" · ") }
        : { name: p.name, where: p.where || at }) });
  }
  const all = spares?.like_items;
  if (rows.length > 1 && all?.cdf) {
    const h = holdAt(all.cdf, level);
    if (h) rows.push({ key: "all", name: "All like items", where: "if one stock covers every part", expected: all.expected, cdf: all.cdf, ...h, total: true });
  }
  return rows;
}

// What the hours rest on where nothing says how it runs: said once above the figures, with the link to set a
// duty. null when every life here has a duty or a counter.
export function assumes24hText(a) {
  if (!a?.lives) return null;
  const who = a.lives < a.of ? `${a.lives} of the ${a.of} lives here` : a.of === 1 ? "The life here" : `All ${a.of} lives here`;
  return `${who} ${a.lives === 1 ? "is" : "are"} counted at 24 h a day: no duty is set, and no hours counter has the two readings a rate needs.`;
}

// How the lives here run, a fact beside the stock to hold: [text], the most common first (three at most, then how many
// more ways); each with its lives where they differ. [] where none is counted by its hours or use.
export function runningWords(running) {
  const ways = running?.ways || [];
  if (ways.length <= 1) return ways.map((w) => w.text);
  const said = ways.slice(0, 3).map((w) => `${w.lives === 1 ? "1 life" : `${formatCount(w.lives)} lives`}: ${w.text[0].toLowerCase()}${w.text.slice(1)}`);
  return ways.length > 3 ? [...said, `and ${countWord(ways.length - 3, "other way")} of running`] : said;
}

// The window's last day ("2026-12-24") from its first day and {value, unit} (days, weeks, months), as the
// server counts it (forecast_lines.window_end): 11 days from 14 Dec ends 24 Dec; a month from 1 Dec ends
// 31 Dec. Null for operating hours (only the server can put those on dates) or a value that isn't a number.
const isoDay = (d) => `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}-${String(d.getUTCDate()).padStart(2, "0")}`;
export function windowLastDay(first, span) {
  const v = typedNumber(span?.value);
  if (!first || !(v > 0)) return null;
  const d = new Date(`${first}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return null;
  if (span.unit === "days" || span.unit === "weeks") {
    const days = Math.max(1, Math.ceil(v * (span.unit === "weeks" ? 7 : 1) - 1e-9));
    d.setUTCDate(d.getUTCDate() + days - 1);
    return isoDay(d);
  }
  if (span.unit === "months" && Number.isInteger(v)) {
    const day = d.getUTCDate();
    const end = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + v, 1));
    const last = new Date(Date.UTC(end.getUTCFullYear(), end.getUTCMonth() + 1, 0)).getUTCDate();
    end.setUTCDate(Math.min(day, last));
    end.setUTCDate(end.getUTCDate() - 1);
    return isoDay(end);
  }
  return null;
}

// A window to a last day: {value: the days from the first day to it, both counted, unit: "days"}; null
// for a last day before the first.
export function spanToDay(first, last) {
  const a = new Date(`${first}T00:00:00Z`).getTime();
  const b = new Date(`${last}T00:00:00Z`).getTime();
  if (!Number.isFinite(a) || !Number.isFinite(b) || b < a) return null;
  return { value: String(Math.round((b - a) / 86400000) + 1), unit: "days" };
}

// The line under the Explorer forecast's window: an hours window's sum ("2,000 h ≈ 547 days at 3.66 h a
// day, ..."), said where the window is set; otherwise that the window can be in operating hours, so it's
// found without opening the unit list. Nothing while a refusal says why instead, or where nothing here goes by
// hours (doors that wear by the km).
export function windowNote(span, out, refused) {
  if (refused) return "";
  const conv = out?.of?.window?.conversion;
  if (span.unit === "operating hours") return conv || "Operating hours go on dates by this position's operating plan, else its hours readings' rate.";
  if (out && !hoursCount(out)) return "";
  return "The window can also be in operating hours: pick it beside the number.";
}

// What's wrong with the window as typed, in words, or null when it can be asked (#992): checked as you
// type, so a date typed into the length ("29 Dec") is refused there instead of the last good answer
// standing in for it. The server checks the same again. `firstDay` and `today` (ISO days): a window that starts
// before today can't be forecast (its records are read as they stand now), so its dates never sit over another
// window's figures.
const MONTH_WORD = /\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b/i;
const MOST = { days: 3653, weeks: 521, months: 120 };
export function windowProblem(span, { firstDay = "", today = "" } = {}) {
  if (firstDay && today && firstDay < today) {
    return `A forecast starts today (${formatDay(today)}) or later: ${formatDay(firstDay)} has passed. Change From.`;
  }
  const raw = String(span?.value ?? "").trim();
  if (!raw) return "Type how long the window is: a number of days, weeks, months or operating hours.";
  if (MONTH_WORD.test(raw) || /^\d{1,4}[/-]\d{1,2}([/-]\d{1,4})?$/.test(raw)) {
    return `"${raw}" is a date, not a length. Type a number (16 days, say), or pick the last day in "to".`;
  }
  const v = typedNumber(raw);
  if (!Number.isFinite(v)) return `"${raw}" isn't a number. Type how long the window is, such as 12.`;
  if (!(v > 0)) return "The window must be more than 0.";
  if (span.unit === "months" && !Number.isInteger(v)) return "A window in months is a whole number: give it in days or weeks instead.";
  if (MOST[span.unit] && v > MOST[span.unit]) return "The window is at most 10 years.";
  return null;
}
