// An operating plan: how a position runs (backend/maintenance/operating_plan.py holds the
// saved shape and the same arithmetic). Pure: no React, so the tests can hold it.
//
//   {version: 1,
//    background: {kind: "shifts", shifts: [{days: ["Monday", ...], start: "06:00", stop: "22:00"}]}
//              | {kind: "roster", on: 4, off: 4, anchor: "2026-11-16", start: "07:00", stop: "19:00"}
//              | {kind: "rate", amount: 3, per: "day", meter: "hours"}
//              | {kind: "runs", runs: [["2026-11-14T12:31", "2026-11-15T03:27"], ...]}
//              | {kind: "continuous"},
//    specific: [{kind: "runs", runs: [[on, off], ...], covers: [from, to]}]}
//
// The hours shown ("about 80 hours a week", the strip of the next two weeks) are a simple
// in-app summary in clock hours, until the scheduling library's forecast replaces them. One
// rule already holds (Derryn, 14 Nov 2026): where specific runs hand over to the background,
// the background counts only the time the runs don't cover, pro rata, so no hours appear or
// vanish at the handover and each day's total is the sum of its parts.

// [kind, label, what it means]. The words say what each kind is, never an example that could
// be read as the user's own times (the form's "Reads as" line says those, from what's entered).
import { formatCount, formatDecimals, formatNumber } from "./format.js";
export const PLAN_KINDS = [
  ["shifts", "Every week", "The same clock times every week, on the days you tick"],
  ["roster", "Roster", "A run of days on, then days off, over and over"],
  ["rate", "Rate", "A rough amount of running, spread over each day"],
  ["runs", "Runs", "Only the runs you list, each an on and an off time, and off between them. For a campaign on top of a weekly plan, pick Every week and use Add runs on top below it"],
  ["use", "Km or cycles", "Distance or counts at a rate: kilometres, cycles, landings. For what wears by use, not by hours"],
  ["continuous", "All the time", "Around the clock, every day"],
];
// A plan of km (or cycles) alone is kept as one that runs all the time with that rate (the saved shape has no
// kind for it): the form opens it as "Km or cycles", and its hours are said to be an assumption, not entered.
export const onlyByUse = (plan) => plan?.background?.kind === "continuous" && !!plan.meters?.length
  && !plan.specific?.length && plan.utilisation == null;
export const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
export const RATE_PER = { day: 1, week: 7, month: 365.25 / 12, year: 365.25 };
const DAY_MS = 86400000;

// ---- moments: wall-clock times as minutes, with no time zone ------------------------------

const MOMENT = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{1,2}):(\d{2})/;
const DAY_FIRST = /^(\d{1,2})\/(\d{1,2})\/(\d{4})[ T]+(\d{1,2}):(\d{2})/;

// "2026-11-14T12:31" (or "2026-11-14 12:31", or "14/11/2026 12:31") as ms, or null.
export function parseMoment(text) {
  const s = String(text || "").trim();
  let m = MOMENT.exec(s);
  let y; let mo; let d; let h; let mi;
  if (m) [, y, mo, d, h, mi] = m.map(Number);
  else if ((m = DAY_FIRST.exec(s))) [, d, mo, y, h, mi] = m.map(Number);
  else return null;
  if (mo < 1 || mo > 12 || d < 1 || d > 31 || h > 24 || mi > 59) return null;
  const t = Date.UTC(y, mo - 1, d, h, mi);
  return new Date(t).getUTCDate() === d || h === 24 ? t : null;
}
const pad = (n) => String(n).padStart(2, "0");
export function momentText(ms) {
  const d = new Date(ms);
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}T${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`;
}
const dayMs = (iso) => Date.UTC(Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1, Number(iso.slice(8, 10)));
const clockMs = (hhmm) => (Number(hhmm.slice(0, 2)) * 60 + Number(hhmm.slice(3, 5))) * 60000;
const isoDay = (ms) => momentText(ms).slice(0, 10);
const weekdayOf = (ms) => (new Date(ms).getUTCDay() + 6) % 7;

// Pasted or imported runs: a line each, on then off (a comma, a tab or a semicolon between).
// A first line that isn't two times is taken as a heading. {runs, problems}.
export function parseRuns(text) {
  const runs = [];
  const problems = [];
  const lines = String(text || "").split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  lines.forEach((line, i) => {
    const cells = line.split(/\t|;|,(?=\s*\d)/).map((c) => c.trim()).filter(Boolean);
    const on = parseMoment(cells[0]);
    const off = parseMoment(cells[1]);
    if (on == null || off == null) {
      if (i === 0 && !/\d{4}|\d\/\d/.test(cells[0] || "")) return; // a heading row
      problems.push(`Line ${i + 1}: give an on and an off time, like 2026-11-14 12:31, 2026-11-15 03:27.`);
      return;
    }
    if (off <= on) {
      problems.push(`Line ${i + 1}: the off time must be after the on time.`);
      return;
    }
    runs.push([on, off]);
  });
  runs.sort((a, b) => a[0] - b[0]);
  for (let k = 1; k < runs.length; k += 1) {
    if (runs[k][0] < runs[k - 1][1]) {
      problems.push(`Two runs overlap: ${momentText(runs[k - 1][0]).replace("T", " ")} to ${momentText(runs[k - 1][1]).replace("T", " ")} and ${momentText(runs[k][0]).replace("T", " ")} onwards.`);
    }
  }
  return { runs: runs.map(([a, b]) => [momentText(a), momentText(b)]), problems };
}
export const runsText = (runs = []) => runs.map(([a, b]) => `${a.replace("T", " ")}, ${b.replace("T", " ")}`).join("\n");

// A campaign of the same run every day (every day from 7 to 20 Dec, 06:00 to 02:00): its runs as lines
// for the runs box, one a day, a stop before the start ending the next morning. {lines, n} or
// {problem} in words. At most a year of days.
export function dailyRuns({ from, to, start, stop } = {}) {
  const day = (t) => (/^\d{4}-\d{2}-\d{2}$/.test(String(t || "")) ? Date.parse(`${t}T00:00:00Z`) : NaN);
  const time = (t) => /^([01]\d|2[0-3]):[0-5]\d$/.test(String(t || ""));
  const a = day(from);
  const b = day(to);
  if (!Number.isFinite(a) || !Number.isFinite(b)) return { problem: "Give the first and last days." };
  if (b < a) return { problem: "The last day is before the first." };
  if (!time(start) || !time(stop)) return { problem: "Give the start and stop times, like 08:30 and 17:00." };
  if (start === stop) return { problem: "The stop time is the start time: give it a length." };
  const n = Math.round((b - a) / 86400000) + 1;
  if (n > 366) return { problem: "At most a year of days at once." };
  const overnight = stop < start;
  const lines = [];
  for (let k = 0; k < n; k += 1) {
    const on = isoDay(a + k * 86400000);
    const off = isoDay(a + (k + (overnight ? 1 : 0)) * 86400000);
    lines.push(`${on} ${start}, ${off} ${stop}`);
  }
  return { lines, n };
}

// ---- the form ------------------------------------------------------------------------------

// With no plan (brief null) the form opens empty: no kind picked, so nothing reads as a plan until
// one is chosen and saved. Each kind's fields hold a starting point, shown once it's picked.
export function formFromPlan(brief, today) {
  const p = brief?.plan;
  const bg = p?.background || { kind: "" };
  const specific = p?.specific || [];
  return {
    kind: onlyByUse(p) ? "use" : bg.kind,
    shifts: bg.kind === "shifts" ? bg.shifts.map((s) => ({ ...s, days: [...s.days] }))
      : [{ days: WEEKDAYS.slice(0, 5), start: "06:00", stop: "22:00" }],
    roster: bg.kind === "roster" ? { on: String(bg.on), off: String(bg.off), anchor: bg.anchor, start: bg.start, stop: bg.stop }
      : { on: "4", off: "4", anchor: today, start: "07:00", stop: "19:00" },
    rate: bg.kind === "rate" ? { amount: String(bg.amount), per: bg.per } : { amount: "3", per: "day" },
    runs: bg.kind === "runs" ? runsText(bg.runs) : "",
    specific: runsText(specific.flatMap((s) => s.runs)),
    name: brief?.name || "", from: today, notes: brief?.notes || "",
    // The plan's time zone (its times are that place's clock times); blank: the workspace's.
    timeZone: brief?.time_zone || "",
    // The share of the planned running that happens (kept as it was; offered from plan against actual).
    utilisation: p?.utilisation ?? null,
    // Use that isn't time, at a rate (400 km a day): a model in km meets the calendar at it.
    // The form edits the first; any others are kept as they were.
    use: p?.meters?.[0] ? { amount: String(p.meters[0].amount), meter: p.meters[0].meter, per: p.meters[0].per }
      : { amount: "", meter: "", per: "day" },
    otherUse: (p?.meters || []).slice(1),
  };
}

const CLOCK = /^([01]\d|2[0-3]):[0-5]\d$/;

// The plan the form says, or {problem}.
export function planFromForm(form) {
  let background;
  if (!form.kind) return { problem: "Pick how it runs.", empty: true };
  const useOnly = form.kind === "use";
  if (form.kind === "continuous" || useOnly) background = { kind: "continuous" };
  else if (form.kind === "shifts") {
    if (!form.shifts.length) return { problem: "Add a shift." };
    for (const [i, s] of form.shifts.entries()) {
      if (!s.days.length) return { problem: `Shift ${i + 1}: tick the days it runs.` };
      if (!CLOCK.test(s.start) || !CLOCK.test(s.stop)) return { problem: `Shift ${i + 1}: times are like 08:30.` };
      if (s.start === s.stop) return { problem: `Shift ${i + 1}: the start and stop are the same. For all day, pick All the time.` };
    }
    background = { kind: "shifts", shifts: form.shifts.map((s) => ({ days: WEEKDAYS.filter((d) => s.days.includes(d)), start: s.start, stop: s.stop })) };
    const clash = shiftClash(background);
    if (clash) return { problem: clash };
  } else if (form.kind === "roster") {
    const r = form.roster;
    if (!(Number.isInteger(Number(r.on)) && Number(r.on) >= 1)) return { problem: "Days on is a whole number, 1 or more." };
    if (!(Number.isInteger(Number(r.off)) && Number(r.off) >= 0)) return { problem: "Days off is a whole number, 0 or more." };
    if (!/^\d{4}-\d{2}-\d{2}$/.test(r.anchor || "")) return { problem: "Say the first day on." };
    if (!CLOCK.test(r.start) || !CLOCK.test(r.stop)) return { problem: "Times are like 07:00." };
    if (r.start === r.stop) return { problem: "The start and stop are the same: give each day on a length, like 07:00 to 19:00 (00:00 to 23:59 for nearly all day)." };
    background = { kind: "roster", on: Number(r.on), off: Number(r.off), anchor: r.anchor, start: r.start, stop: r.stop };
  } else if (form.kind === "rate") {
    const n = Number(form.rate.amount);
    if (!(n > 0)) return { problem: "Say about how many hours it runs: a number more than 0." };
    if (n > 24 * RATE_PER[form.rate.per]) return { problem: `There are only ${formatCount(24 * RATE_PER[form.rate.per])} hours in a ${form.rate.per}.` };
    background = { kind: "rate", amount: n, per: form.rate.per, meter: "hours" };
  } else {
    const { runs, problems } = parseRuns(form.runs);
    if (problems.length) return { problem: problems[0] };
    if (!runs.length) return { problem: "List at least one run: an on and an off time on each line." };
    background = { kind: "runs", runs };
  }
  const plan = { version: 1, background, specific: [] };
  if (!useOnly && form.utilisation != null && form.utilisation !== "" && Number(form.utilisation) < 1) {
    const u = Number(form.utilisation);
    if (!(u > 0)) return { problem: "Utilisation is a share more than 0 (1 is all of it)." };
    plan.utilisation = u;
  }
  const use = form.use || {};
  const meters = [];
  if (useOnly && !(Number(use.amount) > 0)) return { problem: "Say about how many km, cycles or landings it does: a number more than 0.", empty: String(use.amount ?? "").trim() === "" };
  if (String(use.amount ?? "").trim() !== "" || String(use.meter ?? "").trim() !== "") {
    const amount = Number(use.amount);
    const meter = String(use.meter || "").trim();
    if (!meter) return { problem: `Say what ${useOnly ? "it" : "the other use"} counts: km, cycles, landings.` };
    if (/^(h|hrs?|hours?|starts?)$/i.test(meter)) return { problem: `${meter} come from how it runs above, not a rate of their own.` };
    if (!(amount > 0)) return { problem: `Say about how many ${meter} a ${use.per || "day"}: a number more than 0.` };
    meters.push({ meter, amount, per: use.per || "day" });
  }
  for (const m of form.otherUse || []) if (!meters.some((x) => x.meter.toLowerCase() === m.meter.toLowerCase())) meters.push(m);
  if (meters.length) plan.meters = meters;
  if (form.kind !== "runs" && !useOnly && form.specific.trim()) {
    const { runs, problems } = parseRuns(form.specific);
    if (problems.length) return { problem: problems[0] };
    if (runs.length) {
      const first = runs[0][0].slice(0, 10);
      plan.specific = [{ kind: "runs", runs, covers: [`${first}T00:00`, runs[runs.length - 1][1]] }];
    }
  }
  return { plan };
}

// ---- the hours -----------------------------------------------------------------------------

function dayShifts(bg, day) {
  let found;
  if (bg.kind === "shifts") found = bg.shifts.filter((s) => s.days.includes(WEEKDAYS[weekdayOf(day)]));
  else {
    const cycle = bg.on + bg.off;
    const k = (((Math.round((day - dayMs(bg.anchor)) / DAY_MS)) % cycle) + cycle) % cycle;
    found = k < bg.on ? [bg] : [];
  }
  return found.map((s) => {
    const a = day + clockMs(s.start);
    let b = day + clockMs(s.stop);
    if (b <= a) b += DAY_MS;
    return [a, b];
  });
}

function shiftClash(bg) {
  const monday = Date.UTC(2024, 0, 1);
  const runs = [];
  for (let k = 0; k < 8; k += 1) runs.push(...dayShifts(bg, monday + k * DAY_MS));
  runs.sort((a, b) => a[0] - b[0]);
  for (let k = 1; k < runs.length; k += 1) {
    if (runs[k][0] < runs[k - 1][1]) return `Two shifts overlap on ${WEEKDAYS[weekdayOf(runs[k][0])]}: the same hour can't count twice.`;
  }
  return null;
}

const clip = (list, lo, hi) => list.filter(([a, b]) => b > lo && a < hi).map(([a, b]) => [Math.max(a, lo), Math.min(b, hi)]);
function minus(lo, hi, covers) {
  let free = [[lo, hi]];
  for (const [c0, c1] of covers) {
    const next = [];
    for (const [a, b] of free) {
      if (c1 <= a || c0 >= b) { next.push([a, b]); continue; }
      if (a < c0) next.push([a, c0]);
      if (c1 < b) next.push([c1, b]);
    }
    free = next;
  }
  return free;
}
const hoursOf = (list) => list.reduce((t, [a, b]) => t + (b - a), 0) / 3600000;

// What runs on one day: runs as hours from midnight (each specific or background), `spread` (a
// rate's hours over the day's uncovered time) and `hours` in all.
export function dayRuns(plan, isoDate) {
  const lo = dayMs(isoDate);
  const hi = lo + DAY_MS;
  const toMs = (runs) => runs.map(([a, b]) => [parseMoment(a), parseMoment(b)]);
  const covers = (plan.specific || []).map((s) => [parseMoment(s.covers[0]), parseMoment(s.covers[1])]);
  const free = minus(lo, hi, covers);
  const out = [];
  for (const s of plan.specific || []) for (const [a, b] of clip(toMs(s.runs), lo, hi)) out.push([a, b, "specific"]);
  const bg = plan.background;
  let spread = 0;
  if (bg.kind === "continuous") for (const [a, b] of free) out.push([a, b, "background"]);
  else if (bg.kind === "shifts" || bg.kind === "roster") {
    const mine = [...dayShifts(bg, lo - DAY_MS), ...dayShifts(bg, lo)];
    for (const run of mine) for (const [f0, f1] of free) for (const [a, b] of clip([run], Math.max(lo, f0), Math.min(hi, f1))) out.push([a, b, "background"]);
  } else if (bg.kind === "runs") for (const [a, b] of clip(toMs(bg.runs), lo, hi)) out.push([a, b, "background"]);
  else spread = (bg.amount / RATE_PER[bg.per]) * (hoursOf(free) / 24);
  out.sort((x, y) => x[0] - y[0]);
  return {
    date: isoDate, spread,
    runs: out.map(([a, b, layer]) => ({ from: (a - lo) / 3600000, to: (b - lo) / 3600000, layer })),
    hours: hoursOf(out) + spread,
  };
}

export function hoursByDay(plan, startIso, days = 14) {
  return Array.from({ length: days }, (_, k) => dayRuns(plan, isoDay(dayMs(startIso) + k * DAY_MS)));
}

// A day some days on (or back, below zero) from another.
export const dayAfter = (iso, days) => isoDay(dayMs(iso) + days * DAY_MS);

// Where the preview's two weeks start: at the first set run (a campaign is what's being added, whether it's
// to come or already running), else the plan's own first day when that's still ahead, else today.
export function stripStart(plan, { from = "", today }) {
  const runs = plan.background.kind === "runs" ? plan.background.runs : (plan.specific || []).flatMap((s) => s.runs);
  const first = runs.map((r) => r[0].slice(0, 10)).sort()[0];
  return first || (from > today ? from : today);
}

// The set runs that start before the plan's own first day, so aren't in it: {n, of, first} (null for none).
export function runsBefore(plan, from) {
  const runs = plan.background.kind === "runs" ? plan.background.runs : (plan.specific || []).flatMap((s) => s.runs);
  const early = runs.map((r) => r[0].slice(0, 10)).filter((d) => from && d < from).sort();
  return early.length ? { n: early.length, of: runs.length, first: early[0] } : null;
}

// The preview's hours in each of 12 calendar months from this one (from the plan's own first month when
// that's ahead), the days gone since it began included: [{start, hours}], as the server gives a saved plan's.
export function hoursByMonth(plan, { from = "", today, months = 12 }) {
  const month = `${today.slice(0, 7)}-01`;
  const start = from > month ? from : month;
  const [y, m] = start.split("-").map(Number);
  const ends = Array.from({ length: months }, (_, k) => isoDay(Date.UTC(y, m + k, 1)));
  return ends.map((end, k) => {
    const first = k ? ends[k - 1] : start;
    const days = hoursByDay(plan, first, Math.round((dayMs(end) - dayMs(first)) / DAY_MS));
    return { start: first, hours: days.reduce((t, d) => t + d.hours, 0) };
  });
}

// The background's hours in an ordinary week (null for runs only).
export function typicalWeek(plan) {
  const bg = plan.background;
  if (bg.kind === "continuous") return 168;
  if (bg.kind === "rate") return (bg.amount / RATE_PER[bg.per]) * 7;
  if (bg.kind === "shifts") {
    const monday = Date.UTC(2024, 0, 1);
    let t = 0;
    for (let k = 0; k < 7; k += 1) t += hoursOf(dayShifts(bg, monday + k * DAY_MS));
    return t;
  }
  if (bg.kind === "roster") {
    const [[a, b]] = dayShifts({ ...bg, on: 1, off: 0, anchor: "2024-01-01" }, Date.UTC(2024, 0, 1));
    return hoursOf([[a, b]]) * 7 * bg.on / (bg.on + bg.off);
  }
  return null;
}

// "about 80 hours a week" (whole hours from 10 up; one decimal below).
export function hoursWords(h) {
  if (h == null) return "";
  const r = h >= 10 ? Math.round(h) : Math.round(h * 10) / 10;
  return `about ${formatDecimals(r)} hour${r === 1 ? "" : "s"} a week`;
}
const hrs = (h) => {
  const r = h >= 10 ? Math.round(h) : Math.round(h * 10) / 10;
  return `${formatDecimals(r)} h`;
};
export { hrs as hoursShort };

// The form's times that run past midnight ("22:00 to 06:00" ends the next morning), each once:
// [[start, stop], ...]. Only the repeating week's shifts and the roster have clock times.
export function overnightTimes(form) {
  const pairs = form.kind === "shifts" ? form.shifts.map((s) => [s.start, s.stop])
    : form.kind === "roster" ? [[form.roster.start, form.roster.stop]] : [];
  const seen = new Set();
  return pairs.filter(([a, b]) => CLOCK.test(a || "") && CLOCK.test(b || "") && b < a && !seen.has(`${a}-${b}`) && seen.add(`${a}-${b}`));
}

// The use a plan gives besides hours, to lead with where the people count in it: "About 3,220 km a week",
// "About 3,220 km a week, 40 landings a day"; "" with none.
export function otherUseWords(plan) {
  const said = (plan?.meters || []).map((m) => `${formatDecimals(m.amount)} ${m.meter} a ${m.per}`).join(", ");
  return said && `About ${said}`;
}

// What a plan's use comes to at other lengths of time, to check it against what you know: "460 km a day ·
// 3,220 km a week · 14,000 km a month · 168,000 km a year" (3 significant figures; the rate as entered whole).
export function ratesOfUse(m) {
  const aDay = Number(m.amount) / RATE_PER[m.per];
  return ["day", "week", "month", "year"]
    .map((p) => `${p === m.per ? formatDecimals(m.amount) : formatNumber(aDay * RATE_PER[p], { sig: 3 })} ${m.meter} a ${p}`).join(" \u00b7 ");
}

// The use in each of the next 12 whole calendar months: [{month: "2027-01-01", amount}], for the picture beside it.
export function monthsOfUse(m, todayIso, months = 12) {
  const aDay = Number(m.amount) / RATE_PER[m.per];
  const y = Number(todayIso.slice(0, 4));
  const mo = Number(todayIso.slice(5, 7)); // the month after this one, counted from 0
  return Array.from({ length: months }, (_, k) => {
    const from = Date.UTC(y, mo + k, 1);
    return { month: isoDay(from), amount: aDay * Math.round((Date.UTC(y, mo + k + 1, 1) - from) / DAY_MS) };
  });
}

// The plan in words: "Monday to Friday, 06:00 to 22:00", "3 hours a day"; without `use`, when it runs alone.
export function planWords(plan, { runs = true, use = true } = {}) {
  const bg = plan.background;
  let text;
  if (bg.kind === "continuous") text = "All the time";
  else if (bg.kind === "rate") text = `About ${formatDecimals(bg.amount)} hours a ${bg.per}`;
  else if (bg.kind === "roster") text = `${bg.on} days on, ${bg.off} off, ${bg.start} to ${bg.stop}`;
  else if (bg.kind === "runs") text = `${bg.runs.length} run${bg.runs.length === 1 ? "" : "s"} only`;
  else {
    text = bg.shifts.map((s) => {
      const idx = s.days.map((d) => WEEKDAYS.indexOf(d));
      const run = idx.length > 2 && idx.every((v, i) => i === 0 || v === idx[i - 1] + 1);
      const days = s.days.length === 7 ? "Every day" : run ? `${s.days[0]} to ${s.days[s.days.length - 1]}` : s.days.map((d) => d.slice(0, 3)).join(", ");
      return `${days}, ${s.start} to ${s.stop}`;
    }).join("; ");
  }
  if (plan.utilisation) text += `, ${Math.round(plan.utilisation * 100)}% utilisation`;
  for (const m of (use && plan.meters) || []) text += `; about ${formatDecimals(m.amount)} ${m.meter} a ${m.per}`;
  const n = (plan.specific || []).reduce((t, s) => t + s.runs.length, 0);
  if (n && runs) text += `; ${n} set run${n === 1 ? "" : "s"} on top`;
  return text;
}

// How it runs, in words: a plan of km alone by its km ("About 3,220 km a week"), any other as planWords says it.
export const dutyWords = (plan, opts) => (onlyByUse(plan) ? otherUseWords(plan) : planWords(plan, opts));

// The set runs a plan books on top of its duty (its `specific` layers): how many, the first day
// and the last, and their hours added up, so a summary can say "14 booked runs, 4 Jan to 17 Jan
// 2027 · 412 h". Null when it has none. Days are the plan's wall-clock days (ISO).
export function bookedRuns(plan) {
  const runs = (plan?.specific || []).flatMap((s) => s.runs || []);
  if (!runs.length) return null;
  const sorted = [...runs].sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
  const ms = (t) => Date.parse(`${t.slice(0, 16)}:00Z`);
  const hours = sorted.reduce((t, [on, off]) => t + Math.max(0, ms(off) - ms(on)) / 3.6e6, 0);
  return {
    count: sorted.length,
    from: sorted[0][0].slice(0, 10),
    to: sorted.reduce((m, r) => (r[1] > m ? r[1] : m), sorted[0][1]).slice(0, 10),
    hours: Math.round(hours * 10) / 10,
  };
}

// The booked runs in words: "14 runs, 4 Jan to 17 Jan 2027 · 224 h"; "" with none. `fmt` formats
// an ISO day.
export function bookedWords(plan, fmt) {
  const b = bookedRuns(plan);
  if (!b) return "";
  const days = b.from === b.to ? fmt(b.from) : `${fmt(b.from)} to ${fmt(b.to)}`;
  return `${formatCount(b.count)} run${b.count === 1 ? "" : "s"}, ${days} · ${formatDecimals(b.hours, { max: 1 })} h`;
}
