// A test plan's inputs, both ways: whether an answer on screen still belongs to its form, and a saved
// analysis' inputs (the calculator's request) back as the form's own values, so a saved plan can be opened,
// changed and calculated again. Pure functions, tested in savedPlans.test.js.
import { roundSig } from "./format.js";
import { TEST_PLAN_TABS } from "./testPlanning.js";

const blank = (v) => v === null || v === undefined || v === "" || v === false;
const text = (v) => (blank(v) ? "" : String(v));
// 0.95 → "95", without the noise of 0.95 × 100.
const pct = (v) => (blank(v) ? "" : String(roundSig(Number(v) * 100, 10)));

// Whether two requests ask the same thing: a field left empty and one not sent are the same.
export function samePlan(a, b) {
  const tidy = (o) => JSON.stringify(Object.entries(o || {}).filter(([, v]) => !blank(v)).sort(([x], [y]) => (x < y ? -1 : 1)));
  return tidy(a) === tidy(b);
}

// The Test planning tab each saved kind belongs to.
const TAB_OF = { demonstration_test: "demonstration", sequential_test: "sequential", comparison_test: "comparison" };

export const savedPlanTab = (kind) => TAB_OF[kind] || null;

// The page that opens a saved plan's inputs again, or null for a kind that isn't a test plan.
export function savedPlanLink(kind, id) {
  const tab = TEST_PLAN_TABS.find((t) => t.id === TAB_OF[kind]);
  return tab && id ? `${tab.path}?saved=${encodeURIComponent(id)}` : null;
}

export function demoForm(inputs) {
  const i = inputs || {};
  const attribute = i.method !== "mtbf";
  const out = {
    reading: !!i.finished,
    method: attribute ? "attribute" : "mtbf",
    solveFor: attribute && !i.finished && !blank(i.units) ? "test_time" : "units",
    target: blank(i.b_life) ? "reliability" : "b_life",
    reliability: pct(i.reliability),
    confidence: pct(i.confidence) || "90",
    missionTime: text(i.mission_time),
    unit: text(i.unit),
    failures: text(i.failures) || "0",
    multiple: text(i.test_multiple) || "1",
    shape: text(i.shape),
    units: text(i.units),
    mtbf: text(i.mtbf),
    testTime: text(i.test_time),
    design: attribute ? pct(i.design_reliability) : text(i.design_mtbf),
    producerRisk: pct(i.producer_risk),
    stopAt: i.failure_terminated ? "failure" : "time",
  };
  if (!blank(i.b_life)) out.bLife = String(i.b_life);
  // A shape read from a saved model keeps its name and interval.
  if (i.shape_model && !blank(i.shape)) {
    const [lower, upper] = i.shape_interval || [null, null];
    out.beta = { name: i.shape_model, estimate: Number(i.shape), lower: lower ?? null, upper: upper ?? null };
  }
  return out;
}

export function sequentialForm(inputs) {
  const i = inputs || {};
  const mtbf = i.method !== "attribute";
  return {
    method: mtbf ? "mtbf" : "attribute",
    confidence: pct(i.confidence) || "90",
    producerRisk: pct(i.producer_risk) || "10",
    failuresSeen: text(i.failures_seen),
    seen: text(mtbf ? i.time_seen : i.units_seen),
    ...(mtbf ? { target: text(i.mtbf), good: text(i.good_mtbf), unit: text(i.unit) }
      : { rTarget: pct(i.reliability), rGood: pct(i.good_reliability) }),
  };
}

export function comparisonForm(inputs) {
  const i = inputs || {};
  const rate = i.kind !== "logrank";
  const drop = (v) => (blank(v) ? null : pct(1 - Number(v)));
  const out = {
    kind: rate ? "rate_ratio" : "logrank",
    confidence: pct(i.confidence) || "90",
    oneSided: !!i.one_sided,
  };
  const set = (k, v) => { if (!blank(v)) out[k] = v; };
  set("power", pct(i.power));
  if (rate) {
    set("rrSolve", i.solve_for);
    set("failuresBefore", text(i.failures_before));
    set("exposureBefore", text(i.exposure_before));
    set("exposureAfter", text(i.exposure_after));
    set("drop", drop(i.rate_ratio));
    out.unit = text(i.unit);
  } else {
    set("lrSolve", i.solve_for);
    set("hrDrop", drop(i.hazard_ratio));
    set("eventPct", pct(i.event_probability));
    set("perGroup", text(i.units_per_group));
    set("ratio", text(i.allocation_ratio));
    set("looks", text(i.looks));
    set("boundary", i.boundary);
    out.futility = !!i.futility;
  }
  return out;
}
