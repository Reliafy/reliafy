// A degrading block's stages (backend/services/rbd_degrading.py): a part that runs at one capacity,
// then at a lower one, and so on, before it fails — a pump at full output until it wears, then at
// half output until it fails. Each stage is a capacity and a life model for the time spent in it.
// No reliability maths here: RePyability works the block out (its DegradingNode).

export const MAX_STAGES = 6;

export const isDegrading = (model) => model?.kind === "degrading";

// The dialog's rows from a stored block: [{capacity (text), model}]; two stages to start (100 then 50).
export function stageRows(model) {
  if (isDegrading(model) && Array.isArray(model.stages) && model.stages.length) {
    return model.stages.map((s) => ({ capacity: String(s.capacity ?? ""), model: s.model ?? null }));
  }
  return [{ capacity: "100", model: null }, { capacity: "50", model: null }];
}

// The rows as a stored model: { value, error }. value is null until every stage has a positive
// capacity and a life model.
export function degradingFrom(rows) {
  if (!rows?.length) return { value: null, error: "Give at least one stage." };
  if (rows.length > MAX_STAGES) return { value: null, error: `At most ${MAX_STAGES} stages.` };
  for (const [i, r] of rows.entries()) {
    const c = Number(r.capacity);
    if (String(r.capacity ?? "").trim() === "" || !Number.isFinite(c) || c <= 0) {
      return { value: null, error: `Stage ${i + 1}: its capacity must be a positive number (e.g. 100 for full, 50 for half).` };
    }
    if (!r.model) return { value: null, error: `Stage ${i + 1}: give how long the part stays in it (a mean, parameters or a saved model).` };
  }
  return { value: { kind: "degrading", stages: rows.map((r) => ({ capacity: Number(r.capacity), model: r.model })) }, error: null };
}

// "2 stages: 100 → 50" — the block's line on the canvas and the folded summary.
export function stagesSummary(model) {
  if (!isDegrading(model)) return "";
  const caps = (model.stages || []).map((s) => s.capacity);
  return `${caps.length} stage${caps.length === 1 ? "" : "s"}: ${caps.join(" → ")}`;
}
