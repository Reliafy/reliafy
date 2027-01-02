// What gave a saved Strategy analysis its answer: the inputs as rows a
// reviewer reads ("Planned replacement cost: $2,500"), and a link that opens
// the tool again on the same model and figures, to rerun with a new price.
// Pure functions (node --test covers them).
import { formatNumber, formatTarget, roundSig } from "./format.js";
import { formatCost } from "./money.js";
import { PARAMS } from "./paramLabels.js";
import { rateWords } from "./recurrentResults.js";
import { savedPlanLink } from "./savedPlans.js";
import { releaseAsk } from "./releaseResult.js";
import { TYPED_FORMS } from "./overhaulReplace.js";

const blank = (v) => v === null || v === undefined || v === "";

// The saved model a tool ran on, as inputs it keeps beside the figures (the
// server ignores them; the saved page shows them and reopens the tool).
export function savedInputs(model) {
  if (model?.source !== "saved" || !model.modelId) return {};
  return { model_id: model.modelId, model_name: model.name || "" };
}

// A typed parameter in words, by its meaning and with its unit ("failure rate λ 0.1142 per 1,000 hours",
// "scale η 4,147 hours"), never SurPyval's name for it.
const FORM_PARAMS = { alpha: ["Scale α", "time"], beta: ["Shape β"] }; // a repairable form's two
function paramText(names, { name, value }, unit) {
  const [words, kind] = names?.[name] || [];
  const v = formatNumber(value, { sig: 4 });
  if (!words) return [name, v].filter(Boolean).join(" ");
  const label = words.charAt(0).toLowerCase() + words.slice(1);
  if (kind === "rate" && unit) {
    const rate = rateWords(value, unit);
    return `${label} ${rate.value} ${rate.per}`;
  }
  return `${label} ${v}${kind === "time" && unit ? ` ${unit}` : ""}`;
}

// The model in words: its saved name, else the distribution and parameters.
export function modelText(inputs) {
  if (!inputs) return "—";
  if (inputs.model_name) return inputs.model_name;
  const id = String(inputs.distribution_id || "model");
  // A repairable model's form, typed in as its scale alpha and shape beta (plain numbers).
  const form = TYPED_FORMS.find((f) => f.value === id)?.label.replace(/ \(.*$/, "");
  const params = (inputs.params || [])
    .map((p, k) => (p && typeof p === "object" ? p : { name: form ? ["alpha", "beta"][k] : null, value: p }))
    .map((p) => paramText(form ? FORM_PARAMS : PARAMS[id], p, String(inputs.unit || "").toLowerCase()))
    .join(", ");
  return params ? `${form || `${id[0].toUpperCase()}${id.slice(1)}`} (${params})` : id;
}

const withUnit = (v, unit) => (blank(v) ? null : `${formatNumber(v, { sig: 4 })}${unit ? ` ${unit}` : ""}`);

function shutText(s, currency) {
  const price = formatCost(s.cost, currency);
  if (Array.isArray(s.dates) && s.dates.length) return `${s.name}: ${price}, on ${s.dates.join(", ")}`;
  const every = blank(s.every) ? "" : `, every ${formatNumber(s.every)} ${s.every_unit || "days"}`;
  return `${s.name}: ${price}${every}${s.start ? ` from ${s.start}` : ""}`;
}

// A demonstration test's inputs: a plan's, or a finished test's counts.
function demonstrationRows(i, unit, add) {
  const pct = (v) => (blank(v) ? null : formatTarget(v));
  const mtbf = i.method === "mtbf";
  const life = blank(i.mission_time) ? null : withUnit(i.mission_time, unit);
  add("Test", i.finished ? "Finished" : "Planned");
  add("Test type", mtbf ? "MTBF (failures against test time)" : "Pass/fail (failures against units)");
  if (mtbf) add("Target MTBF", withUnit(i.mtbf, unit));
  else if (!blank(i.b_life)) add("Target", `B${formatNumber(i.b_life)}${life ? ` ≥ ${life}` : ""}`);
  else {
    add("Target reliability", pct(i.reliability));
    add("Mission time", life);
  }
  add("Confidence", blank(i.confidence) ? null : `${pct(i.confidence)} one-sided`);
  add("Units tested", i.finished && !mtbf && !blank(i.units) ? formatNumber(i.units, { sig: 7 }) : null);
  add(mtbf ? "Units on test" : "Units available", !i.finished && !blank(i.units) ? formatNumber(i.units, { sig: 7 }) : null);
  add("Total test time", blank(i.test_time) ? null : `${formatNumber(i.test_time, { sig: 9 })}${unit ? ` ${unit}` : ""}`);
  // With a producer's risk the plan chooses the failures allowed.
  if (blank(i.producer_risk)) add(i.finished ? "Failures seen" : "Failures allowed", blank(i.failures) ? "0" : formatNumber(i.failures));
  if (!mtbf && !blank(i.test_multiple) && Number(i.test_multiple) !== 1) {
    add("Test length per unit", `${formatNumber(i.test_multiple, { sig: 4 })} × ${blank(i.b_life) ? "the mission" : "the life"}`);
  }
  // At a unit's test length of one mission the shape plays no part: left out, as in the plan's own words.
  const usesShape = !mtbf && (blank(i.test_multiple) ? !blank(i.units) : Number(i.test_multiple) !== 1);
  add("Weibull shape β", blank(i.shape) || !usesShape ? null : `${formatNumber(i.shape, { sig: 4 })}${i.shape_model ? `, from ${i.shape_model}` : ""}`);
  add("Design's true reliability", pct(i.design_reliability));
  add("Design's true MTBF", withUnit(i.design_mtbf, unit));
  add("Producer's risk", pct(i.producer_risk));
  if (mtbf) add("Stops", i.failure_terminated ? "At its last failure" : "At a set test time");
}

// [{ label, value }] for a saved analysis' inputs; [] for a kind it doesn't know.
export function inputRows(kind, inputs, currency = "$") {
  const i = inputs || {};
  const unit = String(i.unit || "").toLowerCase();
  const rows = [];
  const add = (label, value) => { if (!blank(value)) rows.push({ label, value }); };
  if (kind === "optimal_replacement") {
    add("Model", modelText(i));
    add("Time unit", i.unit);
    add("Planned replacement cost", blank(i.planned_cost) ? null : formatCost(i.planned_cost, currency));
    add("Unplanned (failure) cost", blank(i.unplanned_cost) ? null : formatCost(i.unplanned_cost, currency));
    add("Interval now", withUnit(i.current_interval, unit));
    add("Use a year, per unit", withUnit(i.use_per_year, unit));
    add("Units", blank(i.units) ? null : formatNumber(i.units, { sig: 6 }));
  } else if (kind === "failure_finding") {
    add("Model", modelText(i));
    add("Time unit", i.unit);
    add("Target availability", blank(i.target_availability) ? null : formatTarget(i.target_availability));
    add("Each test takes", withUnit(i.test_duration, unit));
    add("Cost per test", blank(i.test_cost) ? null : formatCost(i.test_cost, currency));
    add("Each test", i.renewed_at_test === false ? "leaves a working device as it was" : "renews the device");
  } else if (kind === "overhaul_replace") {
    add("Model", i.model_name || modelText({ distribution_id: i.form, params: i.params, unit: i.unit }));
    add("Time unit", i.unit);
    add("Repair cost, per failure", blank(i.cost_repair) ? null : formatCost(i.cost_repair, currency));
    add("Overhaul cost", blank(i.cost_overhaul) ? null : formatCost(i.cost_overhaul, currency));
    add(i.either ? "Overhaul or replacement cost" : "Replacement cost", blank(i.cost_replace) ? null : formatCost(i.cost_replace, currency));
    add("An overhaul takes off", blank(i.overhaul_restores) ? null : `${formatNumber(i.overhaul_restores, { sig: 4 })}% of its age`);
    add("Hours down per repair", blank(i.downtime_repair) ? null : formatNumber(i.downtime_repair, { sig: 4 }));
    add("Hours down per overhaul", blank(i.downtime_overhaul) ? null : formatNumber(i.downtime_overhaul, { sig: 4 }));
    add("Hours down per replacement", blank(i.downtime_replace) ? null : formatNumber(i.downtime_replace, { sig: 4 }));
    add("Cost of an hour down", blank(i.downtime_cost) ? null : formatCost(i.downtime_cost, currency));
    add("Replaced now at", withUnit(i.current_interval, unit));
    add("Use a year", withUnit(i.use_per_year, unit));
    add("Most overhauls searched", blank(i.max_overhauls) ? null : formatNumber(i.max_overhauls, { sig: 4 }));
  } else if (kind === "release_time") {
    const each = unit ? unit.replace(/s$/, "") : "unit of time";
    add("Model", i.model_name);
    add("Time unit", i.unit);
    add("Tested so far", withUnit(i.data_end, unit));
    add(`Testing, per ${each}`, blank(i.test_cost) ? null : formatCost(i.test_cost, currency));
    add("Testing in a week", withUnit(i.per_week, unit));
    add("A fault fixed in testing", blank(i.fix_cost) ? null : formatCost(i.fix_cost, currency));
    add("A fault found in use", blank(i.field_cost) ? null : formatCost(i.field_cost, currency));
    add("Use ends at", withUnit(i.life, unit));
    add("Reliability target", blank(i.reliability) ? null : `${formatTarget(i.reliability)} over ${withUnit(i.mission, unit)}`);
  } else if (kind === "calendar_replacement") {
    add("Model", modelText(i));
    add("Time unit", i.unit);
    add("Today (time 0)", i.today);
    (i.opportunities || []).forEach((s, k) => add(k === 0 ? "Shuts" : "", shutText(s, currency)));
    add("Failure (unplanned) cost", blank(i.failure_cost) ? null : formatCost(i.failure_cost, currency));
    add("Replacing between shuts costs", blank(i.anytime_cost) ? "not allowed" : formatCost(i.anytime_cost, currency));
  } else if (kind === "comparison_test") {
    const pct = (v) => (blank(v) ? null : `${formatNumber(v * 100, { sig: 4 })}%`);
    if (i.kind === "rate_ratio") {
      add("Comparison", "Before and after a change (one fleet)");
      add("Failures before the change", blank(i.failures_before) ? null : formatNumber(i.failures_before, { sig: 7 }));
      add("Operating time before", withUnit(i.exposure_before, unit));
      add("Operating time after", withUnit(i.exposure_after, unit));
      add("Drop in failure rate to detect", blank(i.rate_ratio) ? null : pct(1 - i.rate_ratio));
    } else {
      add("Comparison", "Old and new side by side (two groups)");
      add("Drop in failure rate to detect", blank(i.hazard_ratio) ? null : pct(1 - i.hazard_ratio));
      add("Share of units failing during the study", pct(i.event_probability));
      add("Units in each group", blank(i.units_per_group) ? null : formatNumber(i.units_per_group, { sig: 7 }));
      add("Looks at the failures", blank(i.looks) ? null : formatNumber(i.looks));
      add("Stopping boundary", { obrien_fleming: "O'Brien-Fleming type", pocock: "Pocock type" }[i.boundary] || null);
      if (Number(i.looks) > 1) add("Also stop early for futility", i.futility ? "Yes" : "No");
    }
    add("Power", pct(i.power));
    add("Confidence", blank(i.confidence) ? null : `${pct(i.confidence)} ${i.one_sided ? "one-sided" : "two-sided"}`);
  } else if (kind === "demonstration_test") {
    demonstrationRows(i, unit, add);
  } else if (kind === "sequential_test") {
    const pct = (v) => (blank(v) ? null : `${formatNumber(v * 100, { sig: 4 })}%`);
    if (i.method === "attribute") {
      add("Test type", "Pass/fail (failures against units)");
      add("Reliability to demonstrate", pct(i.reliability));
      add("A good design's reliability", pct(i.good_reliability));
    } else {
      add("Test type", "MTBF (failures against test time)");
      add("MTBF to demonstrate", withUnit(i.mtbf, unit));
      add("A good design's MTBF", withUnit(i.good_mtbf, unit));
    }
    add("Confidence", pct(i.confidence));
    add("Producer's risk", pct(i.producer_risk));
    add("Failures so far", blank(i.failures_seen) ? null : formatNumber(i.failures_seen));
    // A count kept as entered (a record of the test), not rounded to 4 figures.
    add("Total test time so far", blank(i.time_seen) ? null : `${formatNumber(i.time_seen, { sig: 9 })}${unit ? ` ${unit}` : ""}`);
    add("Units tested so far", blank(i.units_seen) ? null : formatNumber(i.units_seen, { sig: 7 }));
  }
  return rows;
}

// The tool again with these inputs ({ to, label }), or null when the
// analysis isn't on a saved model (typed parameters have no id to reopen).
// A test plan reopens from the saved analysis itself (``id``), as it has no model.
export function reopenLink(kind, inputs, id = null) {
  const plan = savedPlanLink(kind, id);
  if (plan) return { to: plan, label: "Open in Test planning" };
  const i = inputs || {};
  if (!i.model_id) return null;
  if (kind === "release_time") {
    return { to: `/models/recurrent/${encodeURIComponent(i.model_id)}?${releaseAsk(i)}`, label: "Open on the model" };
  }
  const q = new URLSearchParams({ model: i.model_id });
  if (kind === "optimal_replacement") {
    if (!blank(i.planned_cost)) q.set("planned", String(i.planned_cost));
    if (!blank(i.unplanned_cost)) q.set("unplanned", String(i.unplanned_cost));
    if (!blank(i.current_interval)) q.set("now", String(i.current_interval));
    if (!blank(i.use_per_year)) q.set("use", String(i.use_per_year));
    if (!blank(i.units)) q.set("units", String(i.units));
    return { to: `/strategy/replacement?${q}`, label: "Open in Optimal replacement" };
  }
  if (kind === "failure_finding") {
    if (!blank(i.target_availability)) q.set("target", String(roundSig(i.target_availability * 100, 10)));
    return { to: `/strategy/failure-finding?${q}`, label: "Open in Failure finding" };
  }
  if (kind === "overhaul_replace") {
    for (const [k, key] of [["cost_repair", "repair"], ["cost_overhaul", "overhaul"], ["cost_replace", "replace"], ["overhaul_restores", "restores"], ["current_interval", "now"], ["use_per_year", "use"]]) {
      if (!blank(i[k])) q.set(key, String(i[k]));
    }
    return { to: `/strategy/overhaul-replace?${q}`, label: "Open in Overhaul and replace" };
  }
  if (kind === "calendar_replacement") {
    q.set("mode", "calendar");
    return { to: `/strategy/replacement?${q}`, label: "Open in Shutdown calendar" };
  }
  return null;
}
