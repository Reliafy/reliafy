import { roundSig } from "./format.js";
// Next steps from a fitted non-repairable model (#294): which tools can take it, the
// links that open them with the model chosen, the model a Strategy tool
// starts on, a saved model as a picker / RBD block value, and the block a
// model becomes when it's added to a diagram. Pure functions (plus a guarded
// localStorage memo), so `node --test` covers them.

export const SAMPLE_SUFFIX = /\s*\(sample\)\s*$/i;

// A model's name without the shared samples' "(sample)" suffix.
export const plainName = (name) => String(name || "").replace(SAMPLE_SUFFIX, "").trim();

// The tools a model of this kind can be used in. ``result`` is the fit's
// results payload (``kind``, ``distribution_id``). Replacement needs one
// plain parametric distribution; a fleet forecast and an RBD block also take
// a regression model (each item or block at its own covariates).
export function nextStepsFor(result) {
  const kind = result?.kind || "distribution";
  const id = result?.distribution_id || "";
  const parametric = kind === "distribution" && id !== "mixture" && id !== "best";
  const block = kind === "distribution" || kind === "regression";
  return {
    replacement: parametric,
    failureFinding: parametric,
    fleet: block && !result?.tvc,
    test: kind === "distribution" || kind === "nonparametric" || kind === "flexible" || kind === "discrete",
    rbd: block && !result?.tvc,
    // As modelAdjust.js adjustableWhy: one distribution with parameters it can put a factor on.
    // On the asset register: any one life, or a regression at each position's own covariates.
    positions: block && !result?.tvc,
    adjust: parametric && (result?.params || []).length > 0 && !result?.no_finite_maximum && result?.method !== "bayesian_update",
  };
}

// Each tool's name, and what it gives you in a line (the "Use this model"
// dialog lists both), in the order they're offered.
export const STEP_LABELS = {
  replacement: "Find the best replacement interval",
  failureFinding: "Set a test interval (hidden failure)",
  fleet: "Forecast a fleet",
  test: "Plan a demonstration test",
  rbd: "Add to an RBD",
  positions: "Put it on positions",
  adjust: "Adjust for other conditions",
};
export const STEP_WHAT = {
  replacement: "The age to replace at for the lowest cost, from this model and your planned and failure costs.",
  failureFinding: "How often to test a protective device whose failure stays hidden until it's needed.",
  fleet: "How many failures a fleet will see over a horizon, and the spares to hold.",
  test: "How many units to test, and for how long, to show a reliability target.",
  rbd: "This model as a block in a reliability block diagram: a new one or one of yours.",
  positions: "On your assets: each position it's on is forecast from it, at its own age.",
  adjust: "The life somewhere hotter or milder, by a factor or two temperatures, saved as a new model.",
};

// The steps a result offers, in that order, less any in ``skip``. ``register``: the account has the asset
// register's models, so the life can go on positions.
export function stepsFor(result, skip = [], { register = false } = {}) {
  const can = nextStepsFor(result);
  return Object.keys(STEP_LABELS).filter((s) => can[s] && !skip.includes(s) && (s !== "positions" || register));
}

const withModel = (path, id, extra = {}) => {
  const q = new URLSearchParams({ ...extra, model: id });
  return `${path}?${q.toString()}`;
};

// The tool pages, opened with the saved model ``id`` chosen.
export function nextStepLink(step, id, { unit = "" } = {}) {
  if (step === "replacement") return withModel("/strategy/replacement", id);
  if (step === "failureFinding") return withModel("/strategy/failure-finding", id);
  if (step === "fleet") return withModel("/forecasts", id, { new: "1" });
  if (step === "adjust") return `/models/m/${encodeURIComponent(id)}?adjust=1`;
  if (step === "test") return withModel("/strategy/test-planning", id, unit ? { unit } : {});
  return null;
}

// Only the latest of several requests counts: each call starts one and
// returns a check that stays true until the next call. A saved model picked
// while an earlier pick (the page's own first choice) is still loading must
// not be overwritten when that earlier reply lands last.
export function latestOnly() {
  let n = 0;
  return () => {
    const mine = ++n;
    return () => mine === n;
  };
}

// The model id a link carries (``?model=``), or null.
// The model opened last, remembered per browser (a model page notes it).
// Storage can be missing or throw (a private window): then nothing is kept.
const RECENT_KEY = "reliafy:recent-model";

export function rememberModel(id) {
  if (!id) return;
  try {
    window.localStorage.setItem(RECENT_KEY, String(id));
  } catch {
    /* no storage: nothing to remember */
  }
}

export function modelFromSearch(search) {
  const id = new URLSearchParams(search || "").get("model");
  return id && /^[\w.:-]{1,200}$/.test(id) ? id : null;
}

// A saved model (``getModel``'s answer) as the value a model picker emits and
// an RBD block carries: the id, so the server reads the saved model, plus
// what the client shows and evaluates.
export function savedModelRef(full) {
  const r = full?.results || {};
  return {
    source: "saved",
    kind: full.kind,
    modelId: full.id,
    name: full.name,
    distribution: r.distribution,
    distribution_id: r.distribution_id,
    params: r.params || [],
    // Extra fitted quantities (offset/LFP/ZI) so calculators rebuild the
    // model exactly as it was fitted.
    extras: r.extras || null,
    // Covariate field definitions for proportional-hazards models; the RBD
    // calculator prompts for these values.
    covariates: (r.functions && r.functions.covariates) || [],
    unit: r.unit || "",
    // A mixture fit's modes follow this distribution (#318).
    ...(r.distribution_id === "mixture" ? { base_distribution_id: r.base_distribution_id || "weibull" } : {}),
    // Two clocks: the usage rate it runs at (its second clock per unit of the first: starts per hour,
    // landings per flight hour), the fleet's typical one to start, and how to say its clocks.
    ...(full.kind === "two_clock" ? { usage_rate: r.default_rate ?? null, clocks: r.clocks || null,
                                      second_unit: r.second_unit || "" } : {}),
  };
}

// A saved degradation model picked for a tool that takes a life (Optimal
// replacement, the shutdown calendar): its life to the limit, the plain
// distribution of the units' crossing times its fit gives. ``modelId`` keeps
// the ``deg:`` prefix, so a saved analysis reopens on the same model. Null
// when the fit has no life model (a tool can't use it).
export const DEG = "deg:";
export function degradationLifeRef(full) {
  const life = full?.results?.life_model;
  if (!life?.distribution_id || !(life.params || []).length) return null;
  const r = full.results;
  const limit = r.threshold != null ? ` to ${roundSig(r.threshold, 4)}${r.measurement_unit ? ` ${r.measurement_unit}` : ""}` : "";
  return {
    source: "saved",
    kind: "degradation",
    modelId: DEG + full.id,
    name: full.name,
    distribution: `${life.distribution || life.distribution_id} life${limit}`,
    distribution_id: life.distribution_id,
    params: life.params,
    extras: null,
    covariates: [],
    unit: r.unit || full.unit || "",
  };
}

// A two-clock model picked for use (an RBD block, a strategy tool) at a usage rate:
// its reference with ``usage_rate`` and, for tools that take a distribution and its parameters,
// the plain distribution it equals at that rate (the server's as_distribution).
export function twoClockAt(ref, atRate) {
  const plain = atRate?.as_distribution || {};
  return {
    ...ref, usage_rate: atRate?.rate ?? ref.usage_rate ?? null, rate_words: atRate?.rate_words || "",
    clocks: atRate?.clocks || ref.clocks || null,
    ...(plain.distribution_id ? { distribution_id: plain.distribution_id, params: plain.params } : {}),
    distribution: `${ref.distribution || "Two clocks"}${atRate?.rate_words ? ` at ${atRate.rate_words}` : ""}`,
  };
}

// A saved analysis' default name: "Replacement: Pump bearings", from the
// model's name; a model typed as parameters has none, so its distribution.
export function analysisName(what, model, fallback = "") {
  const name = model?.source === "saved" ? plainName(model.name) : "";
  const tail = name || fallback;
  return tail ? `${what}: ${tail}` : what;
}

const EDGE = { type: "smoothstep", markerEnd: { type: "arrowclosed", width: 18, height: 18 } };

// A diagram with a block for ``model`` (a savedModelRef) added: { graph,
// id, wired }. ``graph`` is a saved diagram's graph, or null for a new one. A
// new (or empty) diagram gets the block wired from Input to Output, and the
// model's unit when it has none; an existing one gets it below the blocks,
// not wired in: where it belongs is the user's call.
export function graphWithModel(graph, model) {
  const nodes = (graph?.nodes || []).map((n) => ({ ...n }));
  const edges = [...(graph?.edges || [])];
  const fresh = nodes.length === 0;
  if (fresh) {
    nodes.push(
      { id: "input", type: "input", data: { label: "Input" }, position: { x: 0, y: 120 } },
      { id: "output", type: "output", data: { label: "Output" }, position: { x: 520, y: 120 } },
    );
  }
  const nums = nodes.map((n) => parseInt(String(n.id).replace(/^\D+/, ""), 10)).filter((x) => !Number.isNaN(x));
  const id = `c${(nums.length ? Math.max(...nums) : 0) + 1}`;
  const empty = edges.length === 0 && nodes.every((n) => n.type === "input" || n.type === "output");
  const ys = nodes.map((n) => n.position?.y ?? 0);
  const xs = nodes.map((n) => n.position?.x ?? 0);
  const position = empty
    ? { x: 240, y: 120 }
    : { x: Math.round((Math.min(...xs) + Math.max(...xs)) / 2), y: Math.max(...ys) + 110 };
  nodes.push({
    id,
    type: "component",
    data: { label: plainName(model.name) || "Component", model },
    position,
    sourcePosition: "right",
    targetPosition: "left",
    selected: true,
  });
  if (empty) {
    edges.push({ id: `e-input-${id}`, source: "input", target: id, ...EDGE });
    edges.push({ id: `e-${id}-output`, source: id, target: "output", ...EDGE });
  }
  const unit = graph?.unit || (empty ? model.unit || "" : "");
  return { graph: { ...(graph || {}), nodes, edges, unit }, id, wired: empty };
}
