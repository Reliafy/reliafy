// The Explorer's Modelling tab (Derryn, 9 Nov 2026: "a Modelling tab on the product and
// Explorer page ... life models against every functional location"): a tree-table like
// the RCM and Measurements tabs. The tree, arranged by positions, is the first column;
// under each position hang the life models attached to it (a Weibull fitted to its own
// history, its class's model, any saved model assigned), before the positions inside it,
// with Kind, Source, the headline numbers, Mean life (or B10), Confidence and Used by
// beside them. A position rolls up its own rows ("3 models · 1 stale"), and a closed one
// what's inside it too. Pure functions, tested in explorerModels.test.js; the cells are
// drawn by ModelTable.jsx. The links come from GET /api/maintenance/position-models.

import { classKey } from "./positionClass.js";
import { formatBound, formatCount, formatNumber, formatPlain, roundSig } from "./format.js";
import { handbookCovariates } from "./predictions.js";
import { isCovariateId, lineConditions } from "./covariate.js";
import { strategiesFor, strategyKey } from "./positionStrategy.js";
import { LEVEL_TEXT, levelPct } from "./levels.js";
import { readEntry } from "./modelPickerSource.js";

export const MODEL_TYPE = "pmodel";
export const isModelRow = (r) => r?.type === MODEL_TYPE;

// A model row's key in the tree (a link's id could be any row's key).
export const modelKey = (linkId) => `L:${linkId}`;

const noStatus = () => ({ overdue: 0, open_work: 0, alarms: 0, next_due: null, not_analysed: 0, positions: 0, empty: 0 });
const blank = () => ({ n: 0, stale: 0, missing: 0 });

// The table's columns beside the tree. `usual: false`: offered in Columns…, off at first.
export const MODEL_COLUMNS = [
  { id: "kind", label: "Kind", width: 150 },
  { id: "source", label: "Source", width: 230 },
  { id: "numbers", label: "Headline", width: 260, title: `The model's main numbers in its unit, with ${LEVEL_TEXT} bounds where it has them` },
  { id: "mean", label: "Mean life", width: 150, num: true, title: `The mean life, with its ${LEVEL_TEXT} lower bound` },
  { id: "b10", label: "B10 life", width: 150, num: true, usual: false, title: `The age by which 10% have failed, with its ${LEVEL_TEXT} lower bound` },
  { id: "quality", label: "Data behind it", width: 150, title: "Typed in, not fitted to data: where the numbers came from (Supplier's figure, Handbook, Our estimate), else Assumed. Rough, Fair or Good: how many failures it was fitted to. Check: the fit came with a warning" },
  { id: "used", label: "Used by", width: 150, title: "RCM decisions that link it as evidence, and RBD blocks on it" },
];
export const MODEL_USUAL = MODEL_COLUMNS.filter((c) => c.usual !== false).map((c) => c.id);
export const MODEL_TREE_HEAD = "Position, its models and their missions";

// A number in the app's shared format (format.js formatNumber: three significant figures,
// thousands separated), so a model's mean life reads the same here as on its own page (it was
// four figures here, 5,324 h beside the page's 5,320 h); "—" for none.
export function fmt(v) {
  return formatNumber(v);
}

// The bound beside a fitted number: "1,410–2,530" (two-sided), or "≥ 467" (one-sided
// lower). A B-life or mean life fitted with a prior carries its level (bayes_life.py):
// "≥ 3,810 · 90% one-sided credible", as the saved model's page says it; a plain fit's
// (``kind: "confidence"``) "≥ 3,810 · 90% one-sided". null with no bound.
export function rangeBound(p) {
  if (!p || p.lower == null) return null;
  if (p.upper != null) return formatBound(null, { lower: p.lower, upper: p.upper }, { level: p.level });
  if (!(p.bound === "lower" && p.level)) return `≥ ${fmt(p.lower)}`;
  return formatBound(null, { lower: p.lower }, { side: "lower", level: p.level, credible: p.kind !== "confidence" });
}

// A model's time unit as people write it ("Hours" → "hours").
export const unitWord = (unit) => String(unit || "").trim().toLowerCase();

// A level as a percentage: 0.9 → "90%".
const pct = (level) => levelPct(Number(level || 0.9));

// What a model's intervals are, for a column or a legend: a Bayesian update's are
// credible intervals at its level ("90% credible interval"), never "bounds" or
// "confidence"; a fitted model's are its 90% bounds (``ci_level``).
export const boundsLabel = (model) => (model?.credible ? `${pct(model.credible_level)} credible interval`
  : `${pct(model?.ci_level ?? 0.9)} bounds`);

// One number with its bounds and unit: "1,435 hours (1,234–1,669)"; a one-sided lower
// bound: "1,239 hours (at least 1,109, 90% one-sided)"; a credible interval (a Bayesian
// update, `level` its level): "4.15 years (3.23 to 5.35, 90% two-sided credible)".
export function withBounds(n, level = 0.9) {
  if (!n) return "—";
  if (n.text) return n.text;
  const lo = n.lower != null ? fmt(n.lower) : null;
  const hi = n.upper != null ? fmt(n.upper) : null;
  if (n.bound === "credible") return formatBound(n.value, { lower: n.lower, upper: n.upper }, { level, form: "sentence", unit: unitWord(n.unit), credible: true });
  const side = lo && hi ? "two" : n.bound === "lower" ? "lower" : "two";
  return formatBound(n.value, { lower: n.lower, upper: n.upper }, { side, form: "sentence", unit: unitWord(n.unit) });
}

const byId = (model, id) => (model?.numbers || []).find((n) => n.id === id) || null;

// The Headline cell: characteristic life and shape for a Weibull, MTBF for an
// exponential, the failure rate and trend for a repairable model, where a degradation
// model fails; a non-repairable RBD, its mean life first (time to the system's first
// failure: never an MTBF); a model with none of these, its mean life.
export function headline(model) {
  if (!model) return "";
  const parts = [];
  const lv = model.credible_level;
  const life = byId(model, "char_life");
  const shape = byId(model, "shape");
  // A Weibull's parameters by their names (scale η, shape β), as the model pages give them; an
  // accelerated-life model's is its characteristic life at the level named after it.
  const alt = !!byId(model, "reference");
  if (life) parts.push(`${alt ? "Characteristic life" : "Scale η"} ${withBounds(life, lv)}`);
  if (shape) parts.push(`shape β ${withBounds(shape, lv)}`);
  const mtbf = byId(model, "mtbf");
  const rate = byId(model, "rate");
  // A repairable model's rate is at the position's age ("at 3,200 hours (its age now)"), or says
  // where it's taken when no age can be read (the end of its record, the model's horizon).
  if (rate) parts.push(`Rate ${withBounds(rate)}${rate.at ? ` ${rate.at}` : ""}`);
  else if (mtbf) parts.push(`MTBF ${withBounds(mtbf)}${mtbf.at ? ` ${mtbf.at}` : ""}`);
  if (model.trend) parts.push(model.trend);
  for (const id of ["threshold", "marker", "reference"]) {
    const n = byId(model, id);
    if (n) parts.push([n.label, n.text].filter(Boolean).join(" "));
  }
  const mean = byId(model, "mean");
  if (mean && model.family === "rbd") parts.unshift(`Mean life ${withBounds(mean, lv)}`);
  else if (!parts.length && mean) parts.push(`Mean life ${withBounds(mean, lv)}`);
  // A parts count that left lines out says what it covers ("electronics only: 3 lines left out").
  if (model.covers?.short && parts.length) parts.push(model.covers.short);
  return parts.join(" · ");
}

// The Mean life / B10 cells.
export const meanText = (model) => (byId(model, "mean") ? withBounds(byId(model, "mean"), model.credible_level) : "—");
export const b10Text = (model) => (byId(model, "b10") ? withBounds(byId(model, "b10"), model.credible_level) : "—");

// The data behind it in a few words: "30 failures, 0 suspensions", "6 units measured".
export function countsText(model) {
  const c = model?.counts || {};
  const n = (v, one, many = `${one}s`) => `${formatCount(v)} ${Number(v) === 1 ? one : many}`;
  if (c.units != null) return n(c.units, "unit measured", "units measured");
  if (c.blocks != null) {
    // Placeholders are counted through every sub-system ("27 of 27 basic blocks placeholders").
    const basic = c.basic_blocks;
    if (c.placeholders && basic != null && c.nested) {
      return `${n(c.blocks, "block")}; ${formatCount(c.placeholders)} of ${n(basic, "basic block")} ${c.placeholders === 1 ? "is a placeholder" : "are placeholders"}`;
    }
    return [n(c.blocks, "block"), c.placeholders ? n(c.placeholders, "placeholder") : ""].filter(Boolean).join(", ");
  }
  const out = [];
  if (c.failures != null) out.push(n(c.failures, "failure"));
  if (c.suspensions != null) out.push(n(c.suspensions, "suspension"));
  if (c.systems != null) out.push(n(c.systems, "system"));
  return out.join(", ");
}

// The Used by cell: "2 decisions · 1 RBD", "" for none.
export function usedText(link) {
  const d = link?.used_by?.decisions?.length || 0;
  const r = link?.used_by?.rbds?.length || 0;
  const t = link?.used_by?.tasks?.length || 0;
  const out = [];
  if (d) out.push(`${d} decision${d === 1 ? "" : "s"}`);
  if (r) out.push(`${r} RBD${r === 1 ? "" : "s"}`);
  // The tasks whose interval Optimise rests on it ("sets the interval of").
  if (t) out.push(`${t} task interval${t === 1 ? "" : "s"}`);
  return out.join(" · ");
}

// What a link is for: its failure modes, or every failure of the position.
// A parts count that left lines out covers only what it counted, so it never says "All failures".
export const forText = (link) => (link?.failure_modes?.length
  ? link.failure_modes.map((f) => f.text).join(", ")
  : link?.model?.covers?.words ? `the failures of what it counted. ${link.model.covers.words}` : "All failures of this position");

// The tree with each position's model rows in it. The display given is left as it
// is; position rows gain `lsum` (their own rows' counts), `lall` (theirs and every
// position's inside them) and `modelKids`.
// `strategies` ({link id: [saved strategy analysis]}, positionStrategy.strategiesByLink): a model row
// with any gets a Strategy row under it (Strategy is optional: none, no row).
export function graftModels(display, links = [], strategies = {}) {
  const rows = new Map();
  for (const [k, r] of display.rows) rows.set(k, { ...r, kids: [...r.kids] });
  const out = { ...display, rows, models: true };
  for (const r of rows.values()) {
    if (r.type === "pos") Object.assign(r, { lsum: blank(), lall: blank(), modelKids: 0 });
  }
  const byPos = new Map();
  for (const link of links) {
    const p = rows.get(link.position_id);
    if (!p || p.type !== "pos") continue;
    if (!byPos.has(p.key)) byPos.set(p.key, []);
    byPos.get(p.key).push(link);
  }
  for (const [pk, list] of byPos) {
    const p = rows.get(pk);
    const keys = [];
    p.inUse = list.find((l) => l.in_use) || null;
    for (const link of list) {
      const key = modelKey(link.id);
      const name = link.model?.name || link.name || "(a model that's gone)";
      rows.set(key, {
        key, type: MODEL_TYPE, parent: pk, kids: [], depth: p.depth + 1, own: noStatus(), sum: noStatus(),
        ref: {
          name, link, position_id: pk, family: link.model?.family || "life", many: list.length > 1,
          search: [name, link.model?.kind, link.source_text, forText(link)].filter(Boolean).join(" ").toLowerCase(),
        },
      });
      const saved = strategies?.[link.id] || [];
      if (saved.length) {
        const sk = strategyKey(link.id);
        rows.get(key).kids = [sk];
        rows.set(sk, {
          key: sk, type: MODEL_TYPE, parent: key, kids: [], depth: p.depth + 2, own: noStatus(), sum: noStatus(),
          ref: {
            name: "Strategy", strategy: true, saved, link, position_id: pk, family: "strategy", many: false,
            search: ["strategy", ...saved.map((a) => `${a.name} ${a.headline || ""}`)].join(" ").toLowerCase(),
          },
        });
      }
      keys.push(key);
      p.lsum.n += 1;
      if (link.stale) p.lsum.stale += 1;
      if (!link.model) p.lsum.missing += 1;
    }
    p.kids = [...keys, ...p.kids];
    p.modelKids = keys.length;
  }
  const total = (k) => {
    const r = rows.get(k);
    if (r.lallDone) return r.lall;
    const t = { ...r.lsum };
    for (const c of r.kids) {
      if (rows.get(c)?.type === "pos") {
        const s = total(c);
        t.n += s.n;
        t.stale += s.stale;
        t.missing += s.missing;
      }
    }
    r.lall = t;
    r.lallDone = true;
    return t;
  };
  for (const r of rows.values()) if (r.type === "pos") total(r.key);
  for (const r of rows.values()) delete r.lallDone;
  return out;
}

// A position row's roll-up: its own rows when open, everything inside it when closed
// ("3 models · 1 stale"); "" with none.
export function rollupText(r, open = false) {
  const s = open ? r.lsum : r.lall;
  if (!s?.n) return "";
  const parts = [`${formatCount(s.n)} model${s.n === 1 ? "" : "s"}`];
  if (s.stale) parts.push(`${formatCount(s.stale)} stale`);
  if (s.missing) parts.push(`${formatCount(s.missing)} missing`);
  // The model in use, where a position has several (its own life model, its RBD, its prediction).
  if (open && r.inUse && (r.lsum?.n || 0) > 1) parts.push(`in use: ${inUseWords(r.inUse)}`);
  return parts.join(" · ");
}

// A position with no model of its own whose class has a fitted one (`classModels`: the
// position-models read's {class name: {failures, failures_now, out_of_date}}): "Its class has a
// model: From the class…", and when the class's records differ from those the model was fitted on
// (more or fewer failures or suspensions, changed dates: `out_of_date`, or failures_now above
// failures from an older read) "(out of date: fitted on 8 failures, 5 suspensions; records now
// 5 failures, 4 suspensions: refit it)"; "" otherwise. The class's model isn't the position's until
// it's attached, so the roll-up never counts it.
export function classModelHint(r, classModels, { short = false } = {}) {
  if (!r || r.type !== "pos" || (r.lsum?.n || 0) > 0) return "";
  // Keyed by the class's key: a built position's is its design position's ("design:<id>").
  const name = classKey(r.ref);
  const cm = name && classModels ? classModels[name] : null;
  if (!cm) return "";
  const fresh = Number.isFinite(cm.failures_now) && Number.isFinite(cm.failures) ? cm.failures_now - cm.failures : 0;
  const ood = cm.out_of_date?.text
    || (fresh > 0 ? `${formatCount(fresh)} new failure${fresh === 1 ? "" : "s"} since it was fitted` : "");
  if (short) return ood ? "class model · out of date" : "class model to attach";
  const since = ood ? ` (out of date: ${ood.charAt(0).toLowerCase()}${ood.slice(1)}: refit it)` : "";
  return `No model here yet. Its class (${name}) has one: Life model › From the class…${since}`;
}

// The model in use in a few words: "RBD", "Prediction", or the life model's kind.
export function inUseWords(link) {
  if (!link) return "";
  if (link.model_type === "rbd") return "RBD";
  if (link.role === "prediction") return "prediction";
  return link.model?.kind || link.name || "life model";
}

// A row's ⋯: Open, Open in Models, Use this one (where the position has several rows), Refit… /
// Rebuild from what's inside… / Refresh…, Replace with…, Unlink…. An RBD's opens in the builder in
// the table area (Open in the pane) or on its own page (Open full page).
export function rowActions(r, { viewOnly = null } = {}) {
  const link = r.ref.link;
  const off = viewOnly ? { disabled: true, reason: viewOnly, title: viewOnly } : {};
  // A model's Strategy row: open it (the pane: its saved strategies and the tools that fit).
  if (r.ref.strategy) return [{ id: "model-strategy-open", label: "Open" }];
  // Strategy is optional (Derryn, 16 Nov 2026): offered quietly on a model a strategy tool takes.
  const strategy = strategiesFor(link).choices.length
    ? { id: "model-strategy-add", label: (r.kids || []).length ? "Add another strategy…" : "Add a strategy…" } : null;
  const rbd = link.model_type === "rbd";
  return [
    opensInPane(link) ? { id: "model-rbd-pane", label: "Open in the pane" } : { id: "model-open", label: "Open" },
    link.model?.path ? { id: "model-page", label: rbd ? "Open full page" : "Open in Models" } : null,
    // Typed-in parameters (Assumed): its unit and numbers edited as a new version, without unlinking
    // and entering them again; near the top, so it isn't folded under More.
    link.model?.entered ? { id: "model-params-edit", label: "Edit unit and parameters…", ...off } : null,
    r.ref.many && !link.in_use ? { id: "model-use", label: "Use this one", ...off,
      title: viewOnly || "Make this the position's model in use: what its roll-up, the RCM and a parent's RBD take" } : null,
    rbd && link.source?.built_from != null ? { id: "model-rebuild", label: "Rebuild from what's inside…", ...off } : null,
    link.role === "fitted" ? { id: "model-refit", label: "Refit…", ...off } : null,
    link.role === "prediction" ? { id: "model-predict", label: "Refresh the prediction…", ...off } : null,
    // A Bayesian update takes the position's new failures; a plain Weibull, exponential or
    // lognormal model can be the prior of a new one. Both open the fit pane (fitDialog.priorFrom).
    link.role === "bayesian" ? { id: "model-bayes", label: "Update with new failures…", ...off }
      : link.model && /^(Weibull|Exponential|Lognormal)$/.test(link.model.kind || "") ? { id: "model-bayes", label: "Update with this position's history…", ...off } : null,
    // A covariate model (NSWC-11, ALT, PH): which covariates are fixed here, the rest set in an RBD.
    bindingOf(link) ? { id: "model-bind", label: "Fix covariates at this position…", ...off } : null,
    // A single-distribution life model for the conditions here: a new model with a hazard ratio, in the pane.
    link.model_type === "model" && link.model?.adjustable ? { id: "model-adjust", label: "Adjust for conditions…", ...off } : null,
    // A life model (not an RBD or a prediction) can be snapshotted into one of the user's data libraries.
    isLifeModelLink(link) ? { id: "model-to-library", label: "Add to library…", pro: true, ...off } : null,
    // One saved life on many like positions (eight motors, #1011): the same model attached to each.
    isLifeModelLink(link) ? { id: "model-use-on", label: "Use on several positions…", ...off } : null,
    strategy,
    rbd ? null : { id: "model-replace", label: "Replace with…", ...off },
    { id: "model-unlink", label: "Unlink…", danger: true, ...off },
  ].filter(Boolean);
}

// What a stale row's details say, and the button that puts it right: {text, action: {id, label} or null}. A class's
// model is refitted on the class, so that one only says so; so does a row nobody here may change.
export function staleSaid(link, { canEdit = true } = {}) {
  if (!link?.stale) return null;
  const action = !canEdit ? null : link.role === "fitted" ? { id: "model-refit", label: "Refit it…" }
    : link.role === "bayesian" ? { id: "model-bayes", label: "Update it…" } : null;
  // The button says what to do, so the words needn't.
  return { text: action ? link.stale.replace(/(\. Refit it|: update it with (them|it))$/, "") : link.stale, action };
}

// A row whose model takes covariates that can be fixed at the position: {source, ref}, or null. An
// NSWC-11 record (or one saved with all its covariates fixed), an accelerated life model, or a
// covariate (proportional-hazards) model.
export function bindingOf(link) {
  if (!link) return null;
  const b = link.source?.binding;
  if (b?.source && b?.ref) return { source: b.source, ref: b.ref };
  if (link.model_type === "covariate_record") return { source: "nswc", ref: link.model_id };
  if (link.model_type === "alt_model") return { source: "alt", ref: link.model_id };
  if (link.model_type === "model" && (link.model?.covariates || []).length) return { source: "ph", ref: link.model_id };
  return null;
}

// An RBD row whose diagram is there: opening it (a double-click, Enter, Open in the pane) shows the
// RBD builder in the table area (?rbd=); a missing one opens its details, which say so.
export function opensInPane(link) {
  return !!link && link.model_type === "rbd" && !!link.model_id && !!link.model;
}

// A link to a saved life model (a parametric non-repairable one): what a data library record is made from.
export function isLifeModelLink(link) {
  return !!link && !!link.model_id && !!link.model && link.model_type !== "rbd" && link.role !== "prediction";
}

// The position's life model to add to a library: the one in use, else its first life model.
export function lifeModelOf(links, positionId) {
  const mine = (links || []).filter((l) => l.position_id === positionId && isLifeModelLink(l));
  return mine.find((l) => l.in_use) || mine[0] || null;
}

// The tab's chip: models behind their history or gone.
export const MODEL_CHIPS = [
  { id: "stale", label: "Stale", rcmOnly: true, tab: "models",
    title: "Models fitted on other records than today's (out of date), and models that are gone", test: (r) => isModelRow(r) && !r.ref.strategy && (!!r.ref.link.stale || !r.ref.link.model) },
];

// The positions to open when the tab opens: the way down to the one picked.
export function openForModels(display, positionKey) {
  const out = [];
  for (let k = positionKey; k != null; k = display.rows.get(k)?.parent) out.push(k);
  return out;
}

// The models on a position, as the RCM's evidence picker offers them first: those
// named for the failure mode at the top, then those for every failure there; each
// with the evidence type a decision links ({type, id}) and why it's offered.
// `links`: GET /api/maintenance/position-models's for the position.
const EVIDENCE = { model: "model", degradation_model: "degradation_model" };
export function attachedFor(links = [], { modeId = null, expectedType = null } = {}) {
  const out = [];
  for (const l of links) {
    const type = EVIDENCE[l.model_type];
    if (!type || (expectedType && type !== expectedType)) continue;
    const forMode = !!modeId && (l.failure_modes || []).some((f) => f.id === modeId);
    const forAll = !(l.failure_modes || []).length;
    if (!forMode && !forAll) continue;
    out.push({ type, id: l.model_id, label: l.model?.name || l.name, rank: (forMode ? 0 : 2) + (l.in_use ? 0 : 1),
      meta: [forMode ? "On this position, for this failure mode" : "On this position", l.in_use ? "in use" : ""].filter(Boolean).join(" · ") });
  }
  out.sort((a, b) => a.rank - b.rank);
  const seen = new Set();
  return out.filter((o) => (seen.has(o.id) ? false : seen.add(o.id)));
}

// "Add a prediction…" (a parts count from the position's parts list): the part types chosen
// in the dialog as the server takes them, {part number (or part id): {record_id, quality_factor?}},
// {rate_per_million_hours} (a rate of the user's own: the handbook has no batteries) or
// {excluded: true} (not an electronic part: left out, and the result says so). A line with none
// of them is sent as {record_id: null}, so a part type cleared here isn't taken back from the
// last prediction; it's left out of the total, as the parts count says.
export function predictionAssign(lines = []) {
  const out = {};
  for (const l of lines) {
    const key = l.reference || l.part_id;
    if (!key) continue;
    if (l.excluded) {
      out[key] = { excluded: true };
      continue;
    }
    const record = l.record?.id || l.record_id;
    const rate = Number(l.rate_per_million_hours);
    if (!record && String(l.rate_per_million_hours ?? "").trim() !== "" && Number.isFinite(rate) && rate > 0) {
      out[key] = { rate_per_million_hours: rate };
      continue;
    }
    if (!record) {
      out[key] = { record_id: null };
      continue;
    }
    if (isCovariateId(record) || l.record?.kind === "covariate_model") {
      out[key] = { record_id: record, ...lineConditions(l) }; // NSWC-11: its conditions, no quality factor
      continue;
    }
    const qs = String(l.quality_factor ?? "").trim();
    const q = Number(qs);
    out[key] = { record_id: record, ...(qs !== "" && Number.isFinite(q) && q > 0 ? { quality_factor: q } : {}), ...handbookCovariates(l) };
  }
  return out;
}

// A prediction row's numbers in words: "12.3 failures per million hours · MTBF 81,300 hours".
export function predictionWords(source = {}) {
  const rate = source.rate_per_million_hours;
  if (!rate) return "No part types chosen yet";
  return `${fmt(rate)} failures per million hours · MTBF ${fmt(source.mtbf_hours)} hours`;
}

// The Modelling tab's menus for a position (its row's ⋯ and the heading's "…"), two levels
// (Derryn, 9 Nov 2026: "two levels with logical groups"): Life model ›, RBD ›, Prediction ›.
// Ids start "model-attach-" (the kind of dialog after it) or "model-refresh-predict".
// `positionClass`: its class (From the class… needs one); `hasPrediction`: Refresh is offered;
// `hasLifeModel`: the position has a life model to add to one of the user's data libraries;
// `builtRbd`: it already has an RBD built from what's inside (builtRbdLink), so the RBD group
// opens that one and offers Rebuild instead of Build: a position has one built diagram, however
// often the menu is used.
// `hasInside`: positions inside it to build from (a leaf has none: Build is greyed and New blank
// RBD… is the way in). New blank RBD… is offered on every position (Derryn, 12 Nov 2026).
export function attachGroups({ positionClass = "", hasPrediction = false, hasLifeModel = false, builtRbd = false, viewOnly = null,
  hasInside = true } = {}) {
  const off = viewOnly ? { disabled: true, reason: viewOnly } : {};
  return [
    { id: "model-group-life", label: "Life model", items: [
      // One dialog for every fit from history: this position's, the class's or both; plain or with a prior.
      { id: "model-attach-fit-life", label: "Fit a life model…", ...off },
      { id: "model-attach-assign", label: "Assign a saved model…", ...off },
      { id: "model-attach-library", label: "From the data library…", ...off },
      { id: "model-attach-class", label: "From the class…", ...off,
        ...(positionClass || viewOnly ? {} : { disabled: true, reason: "This position has no class" }) },
      { id: "model-attach-params", label: "Enter parameters…", ...off },
      // The position's life model (the one in use) snapshotted into one of the user's own libraries.
      { id: "model-attach-to-library", label: "Add to library…", pro: true, ...off,
        ...(hasLifeModel || viewOnly ? {} : { disabled: true, reason: "This position has no life model yet" }) },
    ] },
    { id: "model-group-rbd", label: "RBD", items: [
      ...(builtRbd
        ? [{ id: "model-attach-rbd-open", label: "Open the RBD" },
           { id: "model-attach-rbd-rebuild", label: "Rebuild from what's inside…", ...off }]
        : [{ id: "model-attach-rbd-build", label: "Build from what's inside…", ...off,
             ...(hasInside || viewOnly ? {} : { disabled: true, reason: "Nothing inside to build from: start a new blank RBD" }) }]),
      // Which positions inside back each other up (Derryn, 12 Nov 2026): what Build wires as redundancy.
      { id: "model-attach-redundancy", label: "Redundancy inside…", ...off,
        ...(hasInside || viewOnly ? {} : { disabled: true, reason: "Nothing inside: redundancy is between the positions inside one" }) },
      { id: "model-attach-rbd-new", label: "New blank RBD…", ...off },
      { id: "model-attach-rbd-link", label: "Link an existing RBD…", ...off },
    ] },
    { id: "model-group-prediction", label: "Prediction", items: [
      { id: "model-attach-predict", label: "Add a prediction (parts count)…", ...off },
      ...(hasPrediction ? [{ id: "model-refresh-predict", label: "Refresh the prediction…", ...off }] : []),
    ] },
  ];
}

// Of a position's model rows, its own RBD: built from what's inside or started blank there (New
// blank RBD…), the one in use first; or null.
// The same pick as the backend's (position_models.built_rbd_link), which never builds a second.
export function builtRbdLink(links, positionId) {
  const built = (links || []).filter((l) => l.position_id === positionId && l.model_type === "rbd"
    && (l.source?.built_from != null || l.source?.new));
  return built.find((l) => l.in_use) || built[0] || null;
}

// The position items that make sense on the Modelling tab, after the groups: Rename… only
// (Focus › and Pin this branch are added by the page); the rest stay on Summary and RCM.
export const MODEL_POSITION_ITEMS = ["tree-rename"];

// Enter parameters › Exponential: given as an MTBF (what a handbook or data sheet gives) or as a
// failure rate, in the model's unit. A handbook MTBF typed where a rate was asked for (90,000 as
// 90,000 failures an hour) made a part that fails every 0.04 s.
const ONE = { hours: "hour", days: "day", weeks: "week", months: "month", years: "year", cycles: "cycle" };
export const unitOne = (unit) => ONE[String(unit || "").trim().toLowerCase()] || String(unit || "unit").trim().replace(/s$/, "");

export function exponentialLabel(expAs, unit) {
  return expAs === "rate" ? `Failure rate (failures per ${unitOne(unit)})` : `MTBF (mean ${unit || "time"} between failures)`;
}

// The parameters saved, by name (SurPyval's): an exponential's MTBF turned into its failure rate.
export function enteredParams(distribution, names, values, expAs = "mtbf", unit = "") {
  return names.map(([k]) => {
    if (distribution === "exponential" && k === "failure_rate") {
      const rate = exponentialRate(expAs, values[k], unit);
      return { name: k, value: Number.isFinite(rate) ? rate : Number(values[k]) };
    }
    const v = Number(values[k]);
    return { name: k, value: v };
  });
}

// The other figure, shown under the one typed (#1005): an MTBF's failure rate ("Failure rate 0.000125
// per hour"), or a rate's MTBF ("MTBF 8,000 hours"); "" until a number above 0 is typed.
export function exponentialOther(expAs, value, unit) {
  const v = typedFigure(expAs, value, unit);
  if (!(v > 0) || !Number.isFinite(v)) return "";
  const sig = (x) => formatPlain(x, { sig: 4 });
  return expAs === "rate" ? `MTBF ${sig(1 / v)}${unit ? ` ${unit}` : ""}` : `Failure rate ${sig(1 / v)} per ${unitOne(unit)}`;
}

// Hours in one of a unit of time ("days" 24), or null for a unit of use (cycles, km, landings).
const HOURS_IN = {
  second: 1 / 3600, seconds: 1 / 3600, minute: 1 / 60, minutes: 1 / 60, h: 1, hr: 1, hrs: 1, hour: 1, hours: 1,
  "flight hours": 1, "operating hours": 1, "running hours": 1, day: 24, days: 24, week: 168, weeks: 168,
  month: 730.5, months: 730.5, year: 8766, years: 8766,
};
export function hoursIn(unit) {
  return HOURS_IN[String(unit || "").trim().toLowerCase()] ?? null;
}

// The figure as typed, in the unit: a number, or one with its own words ("412 FIT", "35 per million hours",
// "12 years"); NaN while it isn't one.
const typedFigure = (expAs, value, unit) => readEntry(value, unit, expAs === "rate" ? "rate" : "mean")?.value ?? NaN;

// The failure rate an exponential's typed figure means: 1 ÷ an MTBF, or the rate as typed; NaN until
// a number above 0 is typed.
export function exponentialRate(expAs, value, unit = "") {
  const v = typedFigure(expAs, value, unit);
  if (!(v > 0) || !Number.isFinite(v)) return NaN;
  return expAs === "rate" ? v : 1 / v;
}

// A typed-in exponential that can't be what was meant (#1010): an MTBF under about an hour (a 2,500
// typed as a rate is a failure every 1.4 s), or under one unit for a unit of use. Words, or null.
export function implausibleExponential(expAs, value, unit) {
  const v = typedFigure(expAs, value, unit);
  if (!(v > 0) || !Number.isFinite(v)) return null;
  const mtbf = expAs === "rate" ? 1 / v : v;
  const h = hoursIn(unit);
  if (h != null ? mtbf * h >= 1 : mtbf >= 1) return null;
  const one = unitOne(unit);
  const fmtN = (x) => formatPlain(x);
  const inHours = h != null && h !== 1 ? ` (about ${fmtN(mtbf * h)} hours)` : "";
  const often = h != null ? "more than once an hour" : `more than once every ${one}`;
  if (expAs === "rate") {
    return `${fmtN(v)} failures every ${one} is an MTBF of ${fmtN(mtbf)} ${unit || "units"}${inHours}: it fails ${often}. If ${fmtN(v)} is the MTBF, give it as the MTBF.`;
  }
  return `An MTBF of ${fmtN(v)} ${unit || "units"}${inHours} means it fails ${often}. If ${fmtN(v)} is a failure rate, give it as a failure rate.`;
}

// Edit parameters…: the form's starting values from a row's entered model (an exponential shown as
// its MTBF).
export function enteredStart(entered) {
  const values = Object.fromEntries(Object.entries(entered?.params || {}).map(([k, v]) => [k, v == null ? "" : String(v)]));
  if (entered?.distribution === "exponential" && Number(values.failure_rate) > 0) {
    values.failure_rate = String(roundSig(1 / Number(values.failure_rate), 6));
  }
  return values;
}

// A model page's "Edit parameters": the numbers a model saved from parameters alone holds, in the
// shape the Explorer's Edit parameters form starts from ({distribution, unit, params}), or null for
// a model fitted to data, a per-demand model or a distribution the form doesn't take.
const EDITABLE = ["weibull", "exponential", "lognormal", "normal", "gamma"];
export function enteredOfModel(model) {
  const spec = model?.spec || {};
  const dist = model?.distribution_id || spec.distribution_id;
  if (!model || model.read_only || model.dataset_id || !spec.params_only || spec.per_demand || model.kind !== "distribution"
      || !EDITABLE.includes(dist)) return null;
  const params = Object.fromEntries((model.results?.params || []).map((p) => [String(p.name), p.value]));
  return { distribution: dist, unit: spec.unit || model.results?.unit || "", params };
}

// "Assign a saved model…": the kinds of saved model it lists. `type` is the store a link names
// (a condition-and-life model is saved with the non-repairable ones, so it links as "model").
export const ASSIGN_KINDS = [
  { value: "model", type: "model", label: "Non-repairable" },
  { value: "recurrent_model", type: "recurrent_model", label: "Repairable" },
  { value: "degradation_model", type: "degradation_model", label: "Degradation" },
  { value: "alt_model", type: "alt_model", label: "Accelerated life" },
  { value: "joint", type: "model", label: "Condition and life" },
];

// Where a model is used, in words: "on Motor 1 and Motor 2", "on Pump 3 (Dredge 2) and 2 more".
function whereWords(uses, withTop) {
  const names = [...new Set(uses.map((u) => (withTop && u.top_name && u.top_name !== u.position_name
    ? `${u.position_name} (${u.top_name})` : u.position_name)).filter(Boolean))];
  if (!names.length) return "";
  if (names.length <= 2) return `on ${names.join(" and ")}`;
  return `on ${names.slice(0, 2).join(", ")} and ${names.length - 2} more`;
}

// The Assign list's groups: this tree's models first ("On Drone X"), then those used on other
// assets or products (saying where), then the user's models on no position yet, then the samples.
// `uses` and `top` come from getPositionModelUses; `type` is the store the list's kind links as.
// Each model gets `where` (its line under the name). Groups with nothing are left out.
// `uses` null: not read yet, so nothing is said to be on no position (a model just attached to Pump A
// was listed under "Not on any position yet" while the uses were still coming): one plain group.
export function assignGroups(list, { uses = [], top = null, type = "model" } = {}) {
  if (uses == null) {
    const mine = (list || []).filter((m) => !m.is_sample).map((m) => ({ ...m, where: "" }));
    const samples = (list || []).filter((m) => m.is_sample).map((m) => ({ ...m, where: "" }));
    return [["Your models", mine], ["Samples", samples]].filter(([, g]) => g.length);
  }
  const byModel = new Map();
  for (const u of uses || []) {
    if ((u.model_type || "model") !== type) continue;
    const at = byModel.get(u.model_id) || [];
    at.push(u);
    byModel.set(u.model_id, at);
  }
  const here = [];
  const elsewhere = [];
  const unused = [];
  const samples = [];
  for (const m of list || []) {
    const at = byModel.get(m.id) || [];
    const mine = at.filter((u) => u.here);
    if (mine.length) here.push({ ...m, where: whereWords(mine, false) });
    else if (at.length) elsewhere.push({ ...m, where: whereWords(at, true) });
    else if (m.is_sample) samples.push({ ...m, where: "" });
    else unused.push({ ...m, where: m.shared_by ? `shared by ${m.shared_by}` : "" });
  }
  return [
    [top?.name ? `On ${top.name}` : "On this asset", here],
    ["Used elsewhere", elsewhere],
    ["Not on any position yet", unused],
    ["Samples", samples],
  ].filter(([, g]) => g.length);
}

// A saved model with the same name as one about to be saved (case and spaces ignored), or null:
// the Add a life model panel offers it rather than saving a second one silently.
export function sameNamed(list, name) {
  const key = String(name || "").trim().replace(/\s+/g, " ").toLowerCase();
  if (!key) return null;
  return (list || []).find((m) => !m.is_sample && String(m.name || "").trim().replace(/\s+/g, " ").toLowerCase() === key) || null;
}
