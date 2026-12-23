// Condition and life: remaining life from condition readings (joint models of readings and failures): the pure
// helpers behind the new-model page, the results page and the RBD block —
// first guesses for the two tables' columns, the covariate parts, the risk
// table's words and a block's one line. `node --test src/` covers them.
import { censorInverted, guessLifeColumns, guessUnit, isNumeric } from "./datasetGuess.js";
import { formatCount, formatDecimals, formatNumber, formatPercent, formatPercentDecimals, formatWithUnit } from "./format.js";
import { LEVEL_TEXT } from "./levels.js";
import { unitInText } from "./components/unitText.js";
import { pickValue } from "./lifeData.js";
import { roleName, roleNames } from "./roleNames.js";

// A column name as words: "unit_id" → "unit id".
const words = (name) =>
  String(name || "").replace(/([a-z])([A-Z])/g, "$1 $2").replace(/[_\-./()[\]#:]+/g, " ").trim();

const ID_RE = /\b(id|ids|serial|sn|tag|asset|unit|item|equipment|pump|machine|truck|engine|component|name|no)\b/i;
const AGE_RE = /\b(age|hours?|hrs?|time|days?|weeks?|months?|years?|cycles?|km|miles?|t)\b/i;
const VALUE_RE = /\b(value|reading|readings|measure|measurement|marker|vib|vibration|wear|temp|temperature|debris|level|thickness|pressure|y)\b/i;

// The unit id column: named like an id; else the first text column; else the first.
export function guessIdColumn(columns) {
  const named = columns.find((c) => ID_RE.test(words(c.name)));
  if (named) return named.name;
  return (columns.find((c) => !isNumeric(c.dtype)) || columns[0])?.name || "";
}

// First guesses for the lifetimes table: id, age (x), censoring flag (c),
// whether that flag is 1 = failed (invert), the time unit, and the numeric
// columns left over as candidate covariates.
export function guessLifetimeColumns(columns) {
  const id = guessIdColumn(columns);
  const rest = columns.filter((c) => c.name !== id);
  const g = guessLifeColumns(rest);
  const used = new Set([id, g.x, g.c, g.n].filter(Boolean));
  return {
    id,
    x: g.x,
    c: g.c,
    invert: !!g.c && censorInverted(g.c),
    unit: g.unit || guessUnit(g.x),
    covariates: rest.filter((c) => isNumeric(c.dtype) && !used.has(c.name)).map((c) => c.name),
  };
}

// First guesses for the readings table: unit id, age and value.
export function guessReadingColumns(columns) {
  const id = guessIdColumn(columns);
  const numeric = columns.filter((c) => c.name !== id && isNumeric(c.dtype));
  const age = (numeric.find((c) => AGE_RE.test(words(c.name))) || numeric[0])?.name || "";
  const value = (numeric.find((c) => c.name !== age && VALUE_RE.test(words(c.name)))
    || numeric.find((c) => c.name !== age))?.name || "";
  return { id, age, value };
}

// The covariates' parts as the fit takes them: ``rows`` are
// [{name, risk, path}] (each in the failure risk, the reading's path, or
// both). Every covariate in both: no parts (the model's default).
export function covariateParts(rows) {
  const used = rows.filter((r) => r.risk || r.path);
  const covariates = used.map((r) => r.name);
  if (used.every((r) => r.risk && r.path)) return { covariates };
  return {
    covariates,
    hazard_covariates: used.filter((r) => r.risk).map((r) => r.name),
    path_covariates: used.filter((r) => r.path).map((r) => r.name),
  };
}

// Readings typed as "age value" pairs, one per line (or "age: value", or
// separated by commas): [[age, value], ...] sorted by age, or an error.
export function parseReadings(text) {
  const lines = String(text || "")
    .split(/\n|;/)
    .map((l) => l.trim())
    .filter(Boolean);
  const out = [];
  for (const line of lines) {
    const parts = line.split(/[\s,:=\t]+/).filter(Boolean);
    if (parts.length !== 2) return { error: `“${line}”: give an age and a value.` };
    const [a, v] = parts.map(Number);
    if (!Number.isFinite(a) || !Number.isFinite(v)) return { error: `“${line}”: both must be numbers.` };
    if (a < 0) return { error: `“${line}”: ages are since new, 0 or more.` };
    out.push([a, v]);
  }
  out.sort((p, q) => p[0] - q[0]);
  return { readings: out };
}

export const readingsText = (markers) => (markers || []).map(([a, v]) => `${a} ${v}`).join("\n");

// "not reached" for a median remaining life the curve never falls to; never a
// mean (it can be infinite).
// Where the row carries its life bound (the Explorer's positions: `life_level`, 0.9), the
// one-sided lower bound follows: "531 days (at least 402 days, 90%)"; one that couldn't be
// worked out says so rather than showing nothing.
export function medianText(row, unit = "") {
  if (!row || row.median_reached === false || row.median_remaining == null) return "not reached";
  const u = unit ? ` ${unit.toLowerCase()}` : "";
  const text = `${lifeLeftNumber(row.median_remaining)}${u}`;
  if (row.life_level == null) return text;
  const level = `${Math.round(Number(row.life_level) * 100)}%`;
  return row.median_lower == null ? `${text} (no ${level} bound here)`
    : `${text} (at least ${lifeLeftNumber(row.median_lower)}${u}, ${level})`;
}

// A band's name from the two-sided level it was drawn at (alpha_ci: 0.1 → "90%").
export function bandLevel(alpha, fallback = 0.05) {
  const a = Number(alpha);
  return `${Math.round((1 - (Number.isFinite(a) && a > 0 && a < 1 ? a : fallback)) * 100)}%`;
}

// A remaining life with the same decimals across a column: one decimal under
// 100 ("10.0", "12.0", "22.4"), else three significant figures ("1,230").
// formatNumber alone gives "9.99" beside "12", which reads as two precisions.
export function lifeLeftNumber(v) {
  const n = Number(v);
  if (v == null || !Number.isFinite(n)) return "—";
  return Math.abs(n) < 100 ? formatDecimals(n, { min: 1, max: 1 }) : formatNumber(n);
}

// A model's chance of failing: never "100%" or "0%", which would read as
// certainty. Above 99.9% it's "> 99.9%", below 0.1% "< 0.1%", and from 99%
// one decimal so 99.6% doesn't round up to 100%.
export function riskText(p) {
  if (p == null || !Number.isFinite(Number(p))) return "—";
  const v = Number(p);
  if (v >= 0.999) return "> 99.9%";
  if (v < 0.001) return "< 0.1%";
  if (v >= 0.99) return formatPercentDecimals(Math.floor(v * 1000) / 1000, { decimals: 1 });
  return formatPercent(v);
}

// A chance's 90% one-sided upper bound in a cell: "≤ 80%" (blank without one).
export function riskUpperText(p) {
  if (p == null || !Number.isFinite(Number(p))) return "";
  return Number(p) >= 0.999 ? "≤ 100%" : `≤ ${riskText(p)}`;
}

// A median life left's 90% lower bound in a cell: "≥ 6.6 days" (blank without one).
export function medianLowerText(row, unit = "") {
  if (!row || row.median_lower == null || row.median_reached === false || row.median_remaining == null) return "";
  return `≥ ${lifeLeftNumber(row.median_lower)}${unit ? ` ${unit.toLowerCase()}` : ""}`;
}

// The risk table as CSV, every stretch in it (a phone shows one): each chance as a number from 0 to 1 with its
// 90% upper bound, and the median life left with its 90% lower bound.
export function riskCsvRows(rows, labels = [], unit = "") {
  const u = unit ? ` (${unit.toLowerCase()})` : "";
  const known = (rows || []).filter((r) => r.risk);
  return [
    ["Unit", `Age${u}`,
      ...labels.flatMap((l) => [`Chance of failing in the next ${l}`, `At most (${LEVEL_TEXT} one-sided), next ${l}`]),
      `Median life left${u}`, `Median life left, at least (${LEVEL_TEXT} one-sided)${u}`],
    ...known.map((r) => [r.id, r.age ?? "", ...labels.flatMap((_, i) => [r.risk[i] ?? "", r.risk_upper?.[i] ?? ""]),
      r.median_reached === false ? "not reached" : r.median_remaining ?? "",
      r.median_reached === false ? "" : r.median_lower ?? ""]),
  ];
}

// How long a fit takes, from its readings: a range as wide as it is (it depends on the path, on what the risk
// follows and on how busy the service is). "a few seconds to 40 seconds", "10 seconds to 3 minutes".
export function fitTimeWords(readings) {
  const n = Number(readings);
  if (!(n > 0)) return "";
  const [low, high] = [n * FIT_SECONDS[0], n * FIT_SECONDS[1]];
  const words = (s) => (s < 60 ? `${Math.max(10, Math.ceil(s / 10) * 10)} seconds`
    : `${Math.ceil(s / 60)} minute${Math.ceil(s / 60) === 1 ? "" : "s"}`);
  return `${low < 5 ? "a few seconds" : words(low)} to ${words(high)}`;
}
// Seconds a reading, from timed fits: alone on a machine, and on a busy one.
const FIT_SECONDS = [0.02, 0.3];

// "45 s", "2 min 5 s": how long something has been going.
export const elapsedWords = (s) => (s < 60 ? `${Math.floor(s)} s` : `${Math.floor(s / 60)} min ${Math.floor(s % 60)} s`);

// What the risk table says about its bounds: the level when rows carry them,
// else why there are none. ``rows``: the table's rows with a risk.
export function riskBoundNote(rows, level = 0.9) {
  const scored = (rows || []).filter((r) => r.risk);
  if (!scored.length) return "";
  const pct = `${Math.round(level * 100)}%`;
  if (scored.some((r) => r.risk_upper)) {
    return `Under each chance, its ${pct} one-sided upper bound; under each median life left, its ${pct} one-sided lower bound.`;
  }
  return `No ${pct} bounds on these chances: this model was saved before they were worked out. `
    + "Fit a new model from the same data to see them.";
}

// The column a risk table is sorted by: the middle horizon where there is
// one, else the first.
export const sortColumn = (labels) => ((labels || []).length > 1 ? 1 : 0);

// The horizon the ranking uses: the one whose shown figures tell the units
// apart best (the most different values), the middle one on a tie, then the
// shorter. Where every unit is "> 99.9%" over 90 days, the 90-day column
// can't rank them, so the ranking (and the words naming it) use the one that
// can. ``rows``: the scored rows ({risk: [...]}).
export function rankColumn(rows, labels) {
  const n = (labels || []).length;
  if (n <= 1) return 0;
  const scored = (rows || []).filter((r) => r.risk);
  const mid = sortColumn(labels);
  const spread = (c) => new Set(scored.map((r) => riskText(r.risk?.[c]))).size;
  let best = mid;
  for (let c = 0; c < n; c += 1) {
    if (spread(c) > spread(best)) best = c;
  }
  return best;
}

// A class's fleet in one line (the Explorer by Classes): how many positions,
// how many have risk now, and the highest. Members come highest risk first.
export function fleetAnswer(fleet) {
  if (!fleet) return "";
  const n = fleet.positions;
  const parts = [`${formatCount(n)} position${n === 1 ? "" : "s"}`];
  if (fleet.scored) {
    const scored = fleet.members.filter((m) => m.scored);
    const col = rankColumn(scored, fleet.horizons.labels);
    const top = sortRiskRows(scored, col)[0];
    parts.push(`${fleet.scored === n ? "all" : formatCount(fleet.scored)} with risk now`);
    if (top) parts.push(`highest: ${top.position.name || "(no name)"}, ${riskText(top.risk[col])} in the next ${fleet.horizons.labels[col]}`);
  } else {
    parts.push("no risk now yet");
  }
  return parts.join(" · ");
}

// Condition monitoring on a node with positions below it (the Explorer aggregates downwards), in one
// line: how many positions there are, how many have condition monitoring and risk now, and the
// highest. Risks are never added up: chances of failing don't sum across positions.
export function belowAnswer(read) {
  if (!read) return "";
  const k = (v, one, many = `${one}s`) => `${formatCount(v)} ${v === 1 ? one : many}`;
  const parts = [`${k(read.positions, "position")} with condition monitoring here and below`];
  if (read.scored) {
    const scored = read.members.filter((m) => m.scored);
    const col = rankColumn(scored, read.horizons.labels);
    const top = sortRiskRows(scored, col)[0];
    parts.push(`${read.scored === read.positions ? "all" : formatCount(read.scored)} with risk now`);
    if (top) parts.push(`highest: ${top.position.name || "(no name)"}, ${riskText(top.risk[col])} in the next ${read.horizons.labels[col]}`);
  } else if (read.positions) {
    parts.push("no risk now yet");
  }
  return parts.join(" · ");
}

// One position's risk now (the Explorer's Condition monitoring tab on a position, and the member
// a class's fleet has chosen), from its read (api.js getPositionCondition): what to show.
// "scored": its summary and charts. Else why there is no risk, in words, never a blank panel:
// "no-model" (no condition and life model linked: the tab says how to link one) or "not-scored"
// (a model, and the reason the read gives). `why`: the reason; `facts`: what is known all the
// same (the item fitted, its age, its last reading), one line, null with nothing fitted.
export function positionRisk(read) {
  if (!read) return null;
  const m = read.member || null;
  if (read.model && m?.scored && m.unit) return { state: "scored", why: null, facts: null };
  const facts = positionFacts(m, read.age_unit);
  if (!read.model) return { state: "no-model", why: m ? null : read.why || null, facts };
  const why = (m ? m.why : read.why) || "The model gave no risk for this position: check its readings and its item's in-service date.";
  return { state: "not-scored", why, facts };
}

// A member's facts in a line: "Fitted here: Unit 7 (S-7), age 120 days. Last reading of
// Vibration: 4.2 mm/s on 2026-11-01."
export function positionFacts(member, ageUnit = "Days") {
  if (!member) return null;
  const item = `${member.item?.name || "(no name)"}${member.item?.serial ? ` (${member.item.serial})` : ""}`;
  const unit = String(ageUnit || "").toLowerCase();
  const age = Number(member.age) === 1 ? unit.replace(/s$/, "") : unit;
  const parts = [`Fitted here: ${item}, age ${formatNumber(member.age)}${age ? ` ${age}` : ""}.`];
  const point = member.point?.name || "";
  const last = member.last_reading;
  if (last) parts.push(`Last reading${point ? ` of ${point}` : ""}: ${formatNumber(last.value)}${last.unit ? ` ${last.unit}` : ""} on ${last.on}.`);
  else if (point) parts.push(`No readings of ${point} since this item went in.`);
  return parts.join(" ");
}

// The number riskText shows, for sorting: rows that show the same figure tie.
function shownRisk(p) {
  const t = riskText(p);
  if (t === "—") return -1;
  const n = parseFloat(t.replace(/[^\d.]/g, ""));
  return t.startsWith(">") ? n + 0.01 : t.startsWith("<") ? n - 0.01 : n;
}

// The risk table's order, by one named column: the chance of failing over the
// horizon the ranking uses (rankColumn; "Highest risk" quotes it), highest first; rows that
// show the same figure there go shortest median life left first.
export function sortRiskRows(rows, col = 1) {
  const life = (r) => (r.median_reached === false || r.median_remaining == null ? Infinity : r.median_remaining);
  return [...(rows || [])].sort((a, b) => shownRisk(b.risk?.[col]) - shownRisk(a.risk?.[col]) || life(a) - life(b));
}

// A risk's tone: high (≥ 50%), medium (≥ 10%), low.
export function riskTone(p) {
  if (p == null) return "neutral";
  return p >= 0.5 ? "danger" : p >= 0.1 ? "warning" : "success";
}

export const isJointModel = (model) => model?.kind === "joint";

// A joint block's one line on the canvas: "Condition and life · unit P12" or
// "Condition and life · age 120 h, 3 readings".
export function jointBlockLine(model, unitAbbr = "") {
  const u = model?.joint_unit || {};
  if (u.id != null && u.id !== "") return `Condition and life · unit ${u.id}`;
  if (u.age != null) {
    const n = (u.markers || []).length;
    return `Condition and life · age ${formatNumber(u.age)}${unitAbbr ? ` ${unitAbbr}` : ""}, ${n} reading${n === 1 ? "" : "s"}`;
  }
  return "Condition and life · pick a unit";
}

// The RBD block's model for a joint model and a unit (a fitted running unit's
// id, or entered values).
export function jointBlockModel(model, unit) {
  return {
    source: "joint",
    kind: "joint",
    modelId: model.id,
    name: model.name,
    distribution: "Condition and life",
    unit: model.unit || model.results?.unit || "",
    joint_unit: unit,
  };
}

// The parameters, grouped by part in the order the fit gives them.
export function paramGroups(params) {
  const groups = [];
  for (const p of params || []) {
    let g = groups.find((x) => x.part === p.part);
    if (!g) groups.push((g = { part: p.part, label: p.part_label || p.part, rows: [] }));
    g.rows.push(p);
  }
  return groups;
}

// Whether a saved condition and life model scores positions on the asset tree:
// some position links it (`links` from GET /api/maintenance/position-models).
// Then its page adds a link to the Explorer beside its own Risk now tab.
export function usedOnPositions(links, modelId) {
  return !!modelId && (links || []).some((l) => l?.model_type === "model" && l?.model_id === modelId);
}

// The condition-and-life Data step: the shared selectors (ColumnMapper) for
// each of its two tables. Lifetimes: i (the item id, sent as ``id``), x and
// its range, c (0/1 codes, flipped with c_invert) and tl; readings: i, x
// (when the reading was taken, sent as ``age``) and m (the measured value,
// sent as ``value``): measurements, not covariates.
export const JOINT_LIFE_ROWS = ["i", "x", "c", "tl"];
export const JOINT_LIFE_KEYS = { i: "id" };
export const JOINT_READ_ROWS = ["i", "x", "m"];
export const JOINT_READ_KEYS = { i: "id", x: "age", m: "value" };

// The lifetimes mapping sent: x, or the range (xl, xr) when x is blank, never
// both (the fit reads one or the other); unset columns left out.
export function jointLifeMapping(map) {
  const m = map.x ? { id: map.id, x: map.x, c: map.c, tl: map.tl }
    : { id: map.id, xl: map.xl, xr: map.xr, c: map.c, tl: map.tl };
  return Object.fromEntries(Object.entries(m).filter(([, v]) => v));
}

// What stops a condition-and-life fit, beside its selector: [{ table, row, text }].
export function jointIssues(map, rmap) {
  const out = [];
  const add = (table, row, text) => out.push({ table, row, text });
  const range = !!(map.xl || map.xr);
  if (!map.id) add("life", "i", `Pick a column for ${roleName("i")}: which item each row is.`);
  if (map.x && range) add("life", "x", `Condition and life takes ${roleName("x")} or a range (${roleNames(["xl", "xr"])}), not both: clear one.`);
  else if (range && !(map.xl && map.xr)) add("life", "x", `Pick both ${roleName("xl")} and ${roleName("xr")} for the range, or neither.`);
  else if (!map.x && !range) add("life", "x", pickValue());
  if (!map.c) add("life", "c", `Pick a column for ${roleName("c")}.`);
  if (!rmap.id) add("reads", "i", `Pick a column for ${roleName("i")}: which item each reading belongs to.`);
  if (!rmap.age) add("reads", "x", pickValue("readings"));
  if (!rmap.value) add("reads", "m", `Pick a column for ${roleName("m")}: the measured value.`);
  return out;
}

// A saved dataset's reading as the condition-and-life fit's two mappings (no
// column step). The life data from the main reading: i (sent as ``id``), x or
// its range, c and tl, with c_invert and the time unit; the readings from the
// reading of the measurements part (``r.measurements``: i, x, m), or, for one
// table holding both (``combined``), the main reading's i, x and m. The fit
// takes c as 0/1 codes: a status read by words (c_map) is turned into
// c_invert when its values are 0 and 1, else sent as ``cMap`` (the words'
// codes); a word read as anything but 0 or 1 is said in ``statusIssue``.
// Covariates: Z, numeric columns only (``lifeFacts``: column facts).
// { map, rmap, invert, cMap, unit, markerUnit, covariates, statusIssue }.
export function jointMappingsFromReading(r, { combined = false, lifeFacts = {} } = {}) {
  const life = r || {};
  const map = {
    id: life.i || "", x: life.x || "", xl: life.x ? "" : life.xl || "", xr: life.x ? "" : life.xr || "",
    c: life.c || "", tl: life.tl || "",
  };
  const meas = (combined ? { i: life.i, x: life.x, m: life.m, m_unit: life.m_unit } : life.measurements) || {};
  const rmap = { id: meas.i || "", age: meas.x || "", value: meas.m || "" };
  let invert = !!life.c_invert && !!life.c;
  let statusIssue = null;
  let cMap = null;
  if (life.c && life.c_map && Object.keys(life.c_map).length) {
    const entries = Object.entries(life.c_map);
    if (entries.every(([k, v]) => ["0", "1"].includes(String(k).trim()) && [0, 1].includes(Number(v)))) {
      invert = entries.some(([k, v]) => String(k).trim() === "1" && Number(v) === 0);
    } else if (entries.every(([, v]) => [0, 1].includes(Number(v)))) {
      // Words ("failed", "running"): sent as the reading reads them (CMA-J05), not refused.
      cMap = Object.fromEntries(entries.map(([k, v]) => [k, Number(v)]));
    } else {
      statusIssue = `${roleName("c")}, “${life.c}”, reads some values as neither failed nor still running; condition and life `
        + "takes failed (0) or still running (1) only. Change the reading of c.";
    }
  }
  const covariates = (life.z || []).filter((c) => !lifeFacts[c]?.dtype || isNumeric(lifeFacts[c].dtype));
  return { map, rmap, invert, cMap, unit: life.unit || "", markerUnit: meas.m_unit || "", covariates, statusIssue };
}

// The fit request's column fields, as the page sends them (with dataset_id,
// name, path_model, unit, marker and marker_unit beside).
export function jointRequest(map, rmap, invert, covs, cMap = null) {
  return {
    mapping: jointLifeMapping(map),
    readings_mapping: rmap,
    c_invert: invert,
    ...(cMap ? { c_map: cMap } : {}),
    ...covariateParts(covs),
  };
}

// What of the reading the risk follows, as the fit's "How it was fitted" words
// (``link``: "value", the default, for models saved before the choice).
export const JOINT_LINKS = [
  { value: "value", label: "Level", title: "The risk follows where the reading is now." },
  { value: "slope", label: "Rate of change", title: "The risk follows how fast the reading is moving, whatever its level." },
  { value: "value_slope", label: "Level and rate of change", title: "The risk follows both where the reading is and how fast it is moving." },
  { value: "cumulative", label: "Accumulated exposure", title: "The risk follows the reading's total so far: the area under its path since new. Time spent at a high reading adds up, and stays when the reading falls." },
];
// The paths a rate-of-change link can start from new on (a finite slope at age 0).
export const SLOPE_PATHS = ["linear", "exponential", "quadratic"];

export function jointLinkWords(link) {
  if (link === "slope") return "how fast the reading is changing";
  if (link === "value_slope") return "the reading's current value and how fast it is changing";
  if (link === "cumulative") return "the reading's accumulated total since new (the area under its path)";
  return "the reading's current value";
}

// The "How it was fitted" note in one sentence: "The reading follows a linear path (a + b·t)
// for each unit, with the units' paths spread about the mean; the failure risk is Weibull,
// raised or lowered by the reading's current value and the covariates."
export function jointFitSentence(r) {
  const path = String(r?.path_label || "").toLowerCase();
  const formula = r?.path_formula ? ` (${r.path_formula})` : "";
  const covs = (r?.covariates || []).length ? " and the covariates" : "";
  return `The reading follows ${path ? `a ${path} path${formula}` : `its path${formula}`} for each unit, with the units' `
    + `paths spread about the mean; the failure risk is Weibull, raised or lowered by ${jointLinkWords(r?.link)}${covs}.`;
}

// Whether a link can go with a path; the reason when it can't.
export function linkIssue(link, path, paths = SLOPE_PATHS) {
  if (!link || !String(link).includes("slope") || paths.includes(path)) return null;
  return "Rate of change needs a linear, exponential or quadratic path: this path's rate is infinite at age 0.";
}

// The "Count exposure above" level, for the accumulated-exposure link only:
// { value: number | null, error: string | null }. Blank counts from 0.
export function exposureLevel(text, link) {
  const t = String(text ?? "").trim();
  if (link !== "cumulative" || t === "") return { value: null, error: null };
  const v = Number(t);
  if (!Number.isFinite(v)) return { value: null, error: "Enter a number, or leave it blank to count from 0." };
  return { value: v, error: null };
}

// "mm/s·day": an accumulated exposure's unit, the reading's times the time unit.
export function exposureUnit(markerUnit, unit) {
  return `${String(markerUnit || "").trim() || "unit"}·${timeWord(unit)}`;
}

// "day" for "Days": one of the model's time unit.
export function timeWord(unit) {
  const t = String(unit || "").trim().toLowerCase();
  return !t ? "time unit" : t.endsWith("s") ? t.slice(0, -1) : t;
}

// Said with a prediction entered at an age before the last one in the data ("Fitted to data up to 12,000 hours…"):
// the model already knows what happened after it, so as a look back it isn't what was known then. "" otherwise.
export function fittedPastAge(view, unit = "") {
  const to = Number(view?.fitted_to);
  if (view?.fitted_to == null || !Number.isFinite(to) || !(Number(view.age) < to)) return "";
  return `Fitted to data up to ${formatWithUnit(to, unitInText(unit))}. For what was known at this age, fit a dataset that stops at it.`;
}
