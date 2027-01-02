// Whether a repairable diagram's exact figures over time come back quickly enough to ask for with every Calculate.
// The server works them out unasked up to 30 blocks, whatever the blocks are. Above that it waits to be asked, by
// the count alone; but the time goes on the different life and repair models there are, not the blocks: 32 identical
// units take no longer than one, and exponential lives and repairs have a formula. Asked for straight away, the
// answer given is for the window chosen, not the long run in its place.
const DIFFERENT = 30; // life and repair models: as many as the server follows unasked
const FOLLOWED = 60; // blocks with other lives, whose failures are followed through time
const MOST = 120; // blocks the server works out at all

// What a block may have set and still be this simple: its models, its costs and which block it is.
const PLAIN = new Set(["label", "name", "position_id", "item_id", "serial", "note", "model", "repair", "instant_repair",
  "costs", "capacity"]);
const WHOLE = new Set(["ccf_groups", "maintenance_groups", "repair_crews", "conditions", "safety_function"]);

const isSet = (v) => v != null && v !== false && v !== "" && !(typeof v === "object" && !Object.keys(v).length);
// A life or repair by its distribution's name; "" for one that is more than that (a regression, a recurrent model).
const LIVES = new Set(["exponential", "weibull", "normal", "lognormal", "gamma", "loglogistic"]);
const shape = (m) => (LIVES.has(m?.distribution_id) && !m.extras && [undefined, null, "distribution"].includes(m.kind) ? m.distribution_id : "");

export function quickExact(graph) {
  if (!graph?.repairable || [...WHOLE].some((k) => isSet(graph[k]))) return false;
  let blocks = 0;
  let formula = true;
  const kinds = new Set();
  for (const { type, data = {} } of graph.nodes || []) {
    if (["input", "output", "knode"].includes(type)) continue;
    if (type !== "component" || Object.keys(data).some((k) => !PLAIN.has(k) && isSet(data[k]))) return false;
    if (!shape(data.model) || !(data.instant_repair || shape(data.repair))) return false;
    blocks += 1;
    formula = formula && shape(data.model) === "exponential" && (!!data.instant_repair || shape(data.repair) === "exponential");
    kinds.add(JSON.stringify([data.model, data.instant_repair ? null : data.repair]));
  }
  if (!blocks || blocks > MOST) return false;
  return formula || (blocks <= FOLLOWED && kinds.size <= DIFFERENT);
}
