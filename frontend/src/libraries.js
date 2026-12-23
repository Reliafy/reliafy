// Libraries (Derryn, 13 Nov 2026): a user's own libraries of datasets and models (snapshots),
// kept private, shared with other workspaces by their IDs, or published, beside the built-in
// handbooks. The words, the grouping and the filtering behind the pages (views/Libraries.jsx,
// views/PublicLibraryPage.jsx and components/LibraryEntries.jsx).

import { formatBound, formatPlain } from "./format.js";

export const LIBRARIES_PATH = "/libraries";
export const libraryPath = (id) => `${LIBRARIES_PATH}/${encodeURIComponent(id)}`;
// An entry's place on its library's page: the row's anchor.
export const entryAnchor = (entryId) => `entry-${String(entryId).replace(/[^A-Za-z0-9_-]/g, "-")}`;
export const entryPath = (libraryId, entryId) => `${libraryPath(libraryId)}#${entryAnchor(entryId)}`;

// The addresses under /libraries that are pages of their own, not a library.
const STATIC = new Set(["data", "models"]);

// The library a signed-out visitor (or "Preview as public") may open: /libraries/<id> only.
export function publicLibraryId(pathname) {
  const m = /^\/libraries\/([^/]+)\/?$/.exec(pathname || "");
  if (!m || STATIC.has(m[1])) return null;
  try {
    return decodeURIComponent(m[1]);
  } catch {
    return null;
  }
}

// Whether App.jsx shows the standalone public page instead of the app: nobody signed in, or the
// owner's "Preview as public" (?as=public), on a library's own address.
export function showsPublicLibrary(pathname, search, signedIn) {
  if (!publicLibraryId(pathname)) return false;
  if (!signedIn) return true;
  return new URLSearchParams(search || "").get("as") === "public";
}

export const VISIBILITY_LABEL = { private: "Private", workspaces: "Shared", public: "Public" };
export const VISIBILITY_WORDS = {
  private: "Only your workspace can see it.",
  workspaces: "The workspaces you name can view and copy it; only you can change it.",
  public: "Anyone, signed out too, can view it; anyone signed in can copy from it.",
};

const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

// The line under an entry's data preview. The table shows about five rows and scrolls inside its
// card, so a longer preview says so rather than "All 14 rows" beside five.
export const PREVIEW_ROWS_SHOWN = 5;
export function previewRowsText(shown, total) {
  const all = !(total > shown);
  const lead = all ? `${plural(shown, "row")}` : `The first ${shown} of ${total} rows`;
  if (shown <= PREVIEW_ROWS_SHOWN) return `${lead}.`;
  return `${lead}: scroll the table to see ${all ? "them all" : "them"}.`;
}

// "3 datasets · 2 models"; a handbook's records are its models.
export function countsText(card) {
  const c = card?.counts || {};
  if (card?.builtin) return plural(c.model || c.total || 0, "record");
  return `${plural(c.data || 0, "dataset")} · ${plural(c.model || 0, "model")}`;
}

// The libraries page's three sections, in the server's order within each.
export function groupLibraries(cards = []) {
  const out = { yours: [], shared: [], public: [] };
  for (const c of cards || []) (out[c.relation] || out.public).push(c);
  return out;
}

// Which of your other workspaces a library was made in ("Client A pumps", "Personal"), or null for this
// one's own and for someone else's. ``madeIn``: a card's made_in; ``workspace``: the active one's id.
export function otherWorkspaceOf(madeIn, { workspace = "personal", teams = [] } = {}) {
  if (!madeIn) return null;
  const team = teams.find((t) => String(t.id) === String(madeIn));
  if (team) return String(team.id) === String(workspace) ? null : team.name;
  return workspace === "personal" ? null : "Personal";
}

// The libraries that aren't "yours", split: made in another of your workspaces, and shared with you by
// somebody else. A client's library, its name and figures, isn't put on another client's page unasked.
// ``madeIn``: where a card keeps it (an entry: on its library).
export function splitShared(cards = [], here, madeIn = (c) => c.made_in) {
  const elsewhere = cards.filter((c) => otherWorkspaceOf(madeIn(c), here));
  return { elsewhere, shared: cards.filter((c) => !elsewhere.includes(c)) };
}

const norm = (s) => String(s ?? "").toLowerCase();

// A card matches a search by its name, purpose, source or citation.
export function libraryMatches(card, q) {
  const t = norm(q).trim();
  if (!t) return true;
  return [card.name, card.description, card.source, card.citation, card.licence?.name].some((x) => norm(x).includes(t));
}

// Every tag the entries carry, sorted, once each.
export function entryTags(entries = []) {
  return [...new Set((entries || []).flatMap((e) => e.tags || []))].sort((a, b) => a.localeCompare(b));
}

// What a search reads on an entry: its name, tags, and the words shown with it.
function entryText(e) {
  return [e.name, ...(e.tags || []), e.data?.reading_summary, e.model?.distribution, e.model?.headline?.text,
    e.model?.basis_text, e.model?.kind_label, e.library?.name].map(norm).join(" ");
}

// The entries a library's page shows: kind "" | "data" | "model", a tag, and words.
export function filterEntries(entries = [], { kind = "", tag = "", q = "" } = {}) {
  const t = norm(q).trim();
  return (entries || []).filter((e) => (!kind || e.type === kind)
    && (!tag || (e.tags || []).includes(tag))
    && (!t || entryText(e).includes(t)));
}

// A model entry's headline: its own quantity, unit and interval as stored, rounded and worded as the
// model's own page says it. A B-life with its one-sided lower bound ("B10 5,980 hours (at least 4,830,
// 90% one-sided)"); a rate with a two-sided interval ("Rate 0.196 per year (0.000772 to 0.754, 90%
// two-sided)"), the side the entry states (``bound``: "lower", "upper" or "two-sided"); else the
// server's sentence; else its distribution and unit. A rate's unit is per that unit of time.
const SIDES = { lower: "lower", upper: "upper", "two-sided": "two", two: "two" };
const isRate = (label) => /\brate\b/i.test(String(label || ""));
const singular = (unit) => {
  const u = String(unit).toLowerCase();
  return u.length > 1 && u.endsWith("s") ? u.slice(0, -1) : u;
};

export function modelHeadline(model) {
  if (!model) return "";
  const h = model.headline;
  if (h && Number.isFinite(Number(h.value)) && h.label) {
    const hasUnit = h.unit && h.unit !== "units";
    const unit = !hasUnit ? "" : isRate(h.label) ? `per ${singular(h.unit)}` : String(h.unit).toLowerCase();
    const side = SIDES[h.bound] || "lower";
    const end = (v) => (v != null && Number.isFinite(Number(v)) ? Number(v) : null);
    const lower = end(h.lower);
    const upper = end(h.upper);
    const bounded = side === "two" ? lower != null && upper != null : side === "upper" ? upper != null : lower != null;
    if (bounded) {
      return `${h.label} ${formatBound(h.value, { lower, upper }, { side, level: h.confidence || 0.9, unit, form: "sentence", fmt: formatPlain })}`;
    }
    if (side !== "lower" && h.text) return h.text;
    return `${h.label} ${formatPlain(h.value)}${unit ? ` ${unit}` : ""} (no confidence bound: not fitted to data)`;
  }
  if (h?.text) return h.text;
  return [model.distribution, model.unit && `in ${model.unit}`].filter(Boolean).join(", ");
}

// Where a model came from, said once: "fitted on ↑ <dataset>" when that dataset is in the library
// (a link to it), else the server's words ("From parameters", "From MIL-HDBK-217F"...).
export function modelBasis(model) {
  if (!model) return null;
  if (model.fitted_on?.entry_id) return { fittedOn: model.fitted_on };
  return model.basis_text ? { text: model.basis_text } : null;
}

// Whether a copy of an entry brings failure times with it: a model fitted to data keeps them.
export const carriesTimes = (entry) => entry?.type === "model" && (!!entry.model?.fitted_on?.entry_id || /^Fitted to/.test(entry.model?.basis_text || ""));

// What its owner said it came from, unless the line above (modelBasis) says it already.
export function entrySource(entry) {
  if (!entry?.source) return null;
  const said = entry.type === "model" ? modelBasis(entry.model)?.text : null;
  return said?.includes(entry.source) ? null : entry.source;
}

// A data entry's line: its columns read as, and its size.
export function dataLine(data) {
  if (!data) return "";
  const rows = data.n_rows == null ? null : plural(data.n_rows, "row");
  return [data.reading_summary, rows].filter(Boolean).join(" · ");
}

// The Sharing panel's choice to save: what's still missing, in words (none: ready).
export function sharingProblems({ visibility, workspaces = [], licence = "", citation = "", rights = false }) {
  const out = [];
  if (visibility === "workspaces" && !workspaces.length) out.push("Add at least one workspace ID.");
  if (visibility === "public") {
    if (!licence) out.push("Choose a licence.");
    if (!String(citation).trim()) out.push("Give the source or citation.");
    if (!rights) out.push("Tick that you have the right to publish it.");
  }
  return out;
}

// A workspace ID added to the list: trimmed, once.
export function addWorkspaceId(list = [], id = "") {
  const t = String(id).trim();
  if (!t || list.includes(t)) return list;
  return [...list, t];
}

// A library's workspaces with the names of the ones that are the person's own teams, and those teams
// not yet on the list (offered by name: nobody has to look up their own team's ID).
export function namedWorkspaces(ids = [], teams = []) {
  const names = new Map(teams.map((t) => [String(t.id), t.name]));
  return {
    shared: ids.map((id) => ({ id, name: names.get(String(id)) || null })),
    teams: teams.filter((t) => !ids.includes(String(t.id))),
  };
}

// The body PUT /api/libraries/:id/visibility takes for the panel's choice.
export function visibilityBody({ visibility, workspaces = [], licence = "", source = "", citation = "", rights = false }) {
  if (visibility === "workspaces") return { visibility, workspaces };
  if (visibility === "public") {
    return { visibility, licence, source: String(source).trim(), citation: String(citation).trim(), rights_confirmed: !!rights };
  }
  return { visibility: "private" };
}

// After "Use this data" / "Use this model": what was made, as links.
export function usedLinks(result) {
  const out = [];
  if (result?.model) out.push({ label: result.model.name || "the model", to: result.model.url, what: "model" });
  if (result?.dataset) {
    out.push({ label: result.dataset.name || "the data", to: result.dataset.url, what: "dataset", reused: !!result.dataset.reused });
  }
  return out;
}

// New dataset's "Also add to library": {libraryId, newName}. Ready unless New library… has no name yet.
export const libraryChoiceReady = (value) => value?.libraryId !== "new" || !!String(value?.newName || "").trim();

// The words after an upload that also went into a library (the answer's ``library``): what was added and
// what was in it already.
export function addedToLibraryWords(library) {
  const n = library?.added?.length || 0;
  const already = library?.already?.length || 0;
  const lead = n === 0 ? "Already in" : n === 1 ? "Added it to" : `Added all ${n} to`;
  const tail = n > 0 && already > 0 ? ` ${already} ${already === 1 ? "was" : "were"} in it already.` : "";
  return { lead, tail };
}

// Where Data's New dataset sends you after one dataset is saved: its page, told whether the data was
// already yours (reused), or the same rows were already yours under another name or reading
// (sameRows), and which library it went into.
export function createdState(ds, typedName = null) {
  const state = {
    ...(ds?.reused ? { reused: true, name: typedName || null } : {}),
    ...(ds?.same_rows_as ? { sameRows: ds.same_rows_as } : {}),
    ...(ds?.library ? { library: ds.library } : {}),
  };
  return Object.keys(state).length ? { state } : undefined;
}

// The models fitted to a dataset that a library can take with it (non-repairable, repairable and
// accelerated life; not samples), offered as ticked choices in the dataset's Add to library…
const LIBRARY_MODEL_COLLECTIONS = new Set(["models", "recurrent_models", "alt_models"]);
export function datasetModelsForLibrary(ds) {
  if (!ds) return [];
  const own = (ds.models || []).filter((m) => m.kind !== "joint").map((m) => ({ id: m.id, name: m.name, collection: "models", is_sample: m.is_sample }));
  const others = (ds.other_models || []).map((m) => ({ id: m.id, name: m.name, collection: m.collection, is_sample: m.is_sample }));
  return [...own, ...others].filter((m) => LIBRARY_MODEL_COLLECTIONS.has(m.collection) && !m.is_sample)
    .map(({ id, name, collection }) => ({ id, name, collection }));
}
