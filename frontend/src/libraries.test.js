import { test } from "node:test";
import assert from "node:assert/strict";
import {
  addWorkspaceId, countsText, dataLine, datasetModelsForLibrary, entryAnchor, entryPath, entryTags, filterEntries, groupLibraries, libraryMatches,
  libraryPath, entrySource, modelBasis, modelHeadline, namedWorkspaces, otherWorkspaceOf, previewRowsText, publicLibraryId, sharingProblems, showsPublicLibrary, usedLinks, visibilityBody,
} from "./libraries.js";

test("a library's address, and which addresses the public page answers", () => {
  assert.equal(libraryPath("abc 1"), "/libraries/abc%201");
  assert.equal(publicLibraryId("/libraries/abc123"), "abc123");
  assert.equal(publicLibraryId("/libraries/nswc-11/"), "nswc-11");
  assert.equal(publicLibraryId("/libraries/data"), null);
  assert.equal(publicLibraryId("/libraries/models"), null);
  assert.equal(publicLibraryId("/libraries"), null);
  assert.equal(publicLibraryId("/libraries/nrc-inl-2020/mov-fto"), null);
  assert.equal(publicLibraryId("/data/abc"), null);
});

test("signed out, or Preview as public, shows the standalone page; signed in shows the app", () => {
  assert.equal(showsPublicLibrary("/libraries/abc", "", false), true);
  assert.equal(showsPublicLibrary("/libraries/abc", "", true), false);
  assert.equal(showsPublicLibrary("/libraries/abc", "?as=public", true), true);
  assert.equal(showsPublicLibrary("/libraries/data", "?as=public", false), false);
  assert.equal(showsPublicLibrary("/models/m/1", "", false), false);
});

test("a library says which of your other workspaces it was made in", () => {
  const teams = [{ id: "a1", name: "Client A" }, { id: "b2", name: "Client B" }];
  assert.equal(otherWorkspaceOf("a1", { workspace: "b2", teams }), "Client A");
  assert.equal(otherWorkspaceOf("me-uid", { workspace: "b2", teams }), "Personal");
  assert.equal(otherWorkspaceOf("b2", { workspace: "b2", teams }), null);
  assert.equal(otherWorkspaceOf("me-uid", { workspace: "personal", teams }), null);
  assert.equal(otherWorkspaceOf(null, { workspace: "b2", teams }), null);
});

test("the cards' counts and the three sections", () => {
  assert.equal(countsText({ counts: { data: 1, model: 2, total: 3 } }), "1 dataset · 2 models");
  assert.equal(countsText({ counts: {} }), "0 datasets · 0 models");
  assert.equal(countsText({ builtin: true, counts: { model: 236, total: 236 } }), "236 records");
  const g = groupLibraries([{ id: "a", relation: "yours" }, { id: "b", relation: "shared" }, { id: "c", relation: "public" },
    { id: "d", relation: "public", builtin: true }]);
  assert.deepEqual(g.yours.map((c) => c.id), ["a"]);
  assert.deepEqual(g.shared.map((c) => c.id), ["b"]);
  assert.deepEqual(g.public.map((c) => c.id), ["c", "d"]);
  assert.ok(libraryMatches({ name: "Pumps", description: "Plant A" }, "plant"));
  assert.ok(libraryMatches({ name: "Pumps", citation: "OREGON 2019" }, "oregon"));
  assert.ok(!libraryMatches({ name: "Pumps" }, "valves"));
  assert.ok(libraryMatches({ name: "Pumps" }, "  "));
});

const DATA = { id: "L:1", type: "data", name: "Bearing lives", tags: ["Non-repairable"],
  data: { n_rows: 20, reading_summary: "x = Age (hours) · c = Status" } };
const FITTED = { id: "L:2", type: "model", name: "Bearing Weibull", tags: ["Non-repairable"],
  model: { distribution: "Weibull", unit: "hours", headline: { label: "B10", value: 1234.4, lower: 978.6, confidence: 0.9, unit: "hours",
    text: "B10 1,234 hours (90% lower bound 978.6 hours)" },
    fitted_on: { entry_id: "L:1", name: "Bearing lives" }, basis_text: "Fitted to data (12 failures, 8 running)" } };
const PARAMS = { id: "L:3", type: "model", name: "Valve rate", tags: ["Non-repairable"],
  model: { distribution: "Exponential", unit: "hours", headline: null, fitted_on: null, basis_text: "From parameters" } };
const REPAIRABLE = { id: "L:4", type: "model", name: "Pump repairs", tags: ["Repairable"],
  model: { distribution: "Crow-AMSAA", unit: "days", headline: null, fitted_on: null, basis_text: "From MIL-HDBK-217F" } };
const ALL = [DATA, FITTED, PARAMS, REPAIRABLE];

test("entries filter by kind, tag and words", () => {
  assert.deepEqual(entryTags(ALL), ["Non-repairable", "Repairable"]);
  assert.deepEqual(filterEntries(ALL, { kind: "data" }).map((e) => e.id), ["L:1"]);
  assert.deepEqual(filterEntries(ALL, { kind: "model", tag: "Non-repairable" }).map((e) => e.id), ["L:2", "L:3"]);
  assert.deepEqual(filterEntries(ALL, { q: "b10" }).map((e) => e.id), ["L:2"]);
  assert.deepEqual(filterEntries(ALL, { q: "217f" }).map((e) => e.id), ["L:4"]);
  assert.deepEqual(filterEntries(ALL, { q: "age (hours)" }).map((e) => e.id), ["L:1"]);
  assert.equal(filterEntries(ALL).length, 4);
});

test("a model's headline, and where it came from: fitted on a dataset in the library, or its basis in words", () => {
  // The model page's rounding and words, whatever the stored sentence says.
  assert.equal(modelHeadline(FITTED.model), "B10 1,230 hours (at least 979, 90% one-sided)");
  assert.equal(modelHeadline({ headline: { label: "B10", value: 6322, lower: null, confidence: 0.9, unit: "hours" } }),
    "B10 6,320 hours (no confidence bound: not fitted to data)");
  assert.equal(modelHeadline({ headline: { text: "B10 5 days (no confidence bound)" } }), "B10 5 days (no confidence bound)");
  assert.equal(modelHeadline(PARAMS.model), "Exponential, in hours");
  // A rate stored with a two-sided between-site interval: its own quantity, unit and both ends, in
  // plain figures (never "years (at least 7.72e-4, 90% one-sided)").
  const rate = { label: "Rate", value: 0.196, lower: 0.000772, upper: 0.754, confidence: 0.9, bound: "two-sided",
    unit: "Years", text: "0.196 per turbine per year (90% for a site like yours: 0.000772 to 0.754)" };
  assert.equal(modelHeadline({ headline: rate }), "Rate 0.196 per year (0.000772 to 0.754, 90% two-sided)");
  // An upper bound is said as one; a two-sided one missing an end falls back to the stored sentence.
  assert.equal(modelHeadline({ headline: { ...rate, bound: "upper", lower: null } }), "Rate 0.196 per year (at most 0.754, 90% one-sided)");
  assert.equal(modelHeadline({ headline: { ...rate, upper: null } }), rate.text);
  assert.deepEqual(modelBasis(FITTED.model), { fittedOn: { entry_id: "L:1", name: "Bearing lives" } });
  // Not fitted on data: its basis, never a gap or a warning.
  assert.deepEqual(modelBasis(PARAMS.model), { text: "From parameters" });
  assert.deepEqual(modelBasis(REPAIRABLE.model), { text: "From MIL-HDBK-217F" });
  assert.equal(dataLine(DATA.data), "x = Age (hours) · c = Status · 20 rows");
  assert.equal(dataLine({ n_rows: 1 }), "1 row");
  assert.equal(entryAnchor("abc:12f"), "entry-abc-12f");
  assert.equal(entryPath("abc", "abc:12f"), "/libraries/abc#entry-abc-12f");
});

test("sharing: what's missing before saving, and the body sent", () => {
  assert.deepEqual(sharingProblems({ visibility: "private" }), []);
  assert.deepEqual(sharingProblems({ visibility: "workspaces", workspaces: [] }), ["Add at least one workspace ID."]);
  assert.deepEqual(sharingProblems({ visibility: "workspaces", workspaces: ["t1"] }), []);
  assert.equal(sharingProblems({ visibility: "public" }).length, 3);
  assert.deepEqual(sharingProblems({ visibility: "public", licence: "cc-by-4.0", citation: "Smith 2020", rights: true }), []);
  assert.deepEqual(addWorkspaceId(["a"], " b "), ["a", "b"]);
  assert.deepEqual(addWorkspaceId(["a"], "a"), ["a"]);
  assert.deepEqual(addWorkspaceId(["a"], "  "), ["a"]);
  assert.deepEqual(visibilityBody({ visibility: "private", workspaces: ["x"] }), { visibility: "private" });
  assert.deepEqual(visibilityBody({ visibility: "workspaces", workspaces: ["x"] }), { visibility: "workspaces", workspaces: ["x"] });
  assert.deepEqual(visibilityBody({ visibility: "public", licence: "cc0", source: " NRC ", citation: " Smith ", rights: true }),
    { visibility: "public", licence: "cc0", source: "NRC", citation: "Smith", rights_confirmed: true });
});

test("after Use: links to the copies made", () => {
  assert.deepEqual(usedLinks({ model: { name: "M", url: "/models/m/1" }, dataset: { name: "D", url: "/data/2", reused: true } }), [
    { label: "M", to: "/models/m/1", what: "model" },
    { label: "D", to: "/data/2", what: "dataset", reused: true },
  ]);
  assert.deepEqual(usedLinks({ dataset: null, model: null }), []);
});

test("New dataset's library choice: none, one of yours, or a new one once it's named", async () => {
  const { libraryChoiceReady } = await import("./libraries.js");
  assert.equal(libraryChoiceReady({ libraryId: "" }), true);
  assert.equal(libraryChoiceReady({ libraryId: "abc" }), true);
  assert.equal(libraryChoiceReady({ libraryId: "new", newName: "  " }), false);
  assert.equal(libraryChoiceReady({ libraryId: "new", newName: "Site pumps" }), true);
});

test("after an upload into a library: what was added, and what was there already", async () => {
  const { addedToLibraryWords } = await import("./libraries.js");
  assert.deepEqual(addedToLibraryWords({ added: ["a"], already: [] }), { lead: "Added it to", tail: "" });
  assert.deepEqual(addedToLibraryWords({ added: ["a", "b", "c"], already: ["d"] }),
    { lead: "Added all 3 to", tail: " 1 was in it already." });
  assert.deepEqual(addedToLibraryWords({ added: [], already: ["d", "e"] }), { lead: "Already in", tail: "" });
});

test("one dataset saved: its page is told it was reused and which library it went into", async () => {
  const { createdState } = await import("./libraries.js");
  assert.equal(createdState({ id: "d1" }), undefined);
  const library = { id: "L", name: "Pumps", added: ["L:1"], already: [] };
  assert.deepEqual(createdState({ id: "d1", library }), { state: { library } });
  assert.deepEqual(createdState({ id: "d1", reused: true }, "Bearings"), { state: { reused: true, name: "Bearings" } });
  const twin = { id: "d0", name: "Bearings (old)" };
  assert.deepEqual(createdState({ id: "d1", same_rows_as: twin }), { state: { sameRows: twin } });
});

test("an entry's preview line matches what the table shows", () => {
  assert.equal(previewRowsText(1, 1), "1 row.");
  assert.equal(previewRowsText(4, 4), "4 rows.");
  assert.equal(previewRowsText(14, 14), "14 rows: scroll the table to see them all.");
  assert.equal(previewRowsText(50, 120), "The first 50 of 120 rows: scroll the table to see them.");
});

test("a dataset's Add to library offers the models fitted to it that a library can hold", () => {
  const ds = {
    models: [{ id: "w", name: "Weibull", kind: "life" }, { id: "j", name: "Joint", kind: "joint" }],
    other_models: [
      { id: "r", name: "Crow-AMSAA", collection: "recurrent_models" },
      { id: "d", name: "Wear", collection: "degradation_models" },
      { id: "s", name: "Sample ALT", collection: "alt_models", is_sample: true },
    ],
  };
  assert.deepEqual(datasetModelsForLibrary(ds), [
    { id: "w", name: "Weibull", collection: "models" },
    { id: "r", name: "Crow-AMSAA", collection: "recurrent_models" },
  ]);
  assert.deepEqual(datasetModelsForLibrary(null), []);
});

test("your own teams are named, and offered until they're on the list", () => {
  const teams = [{ id: "a1", name: "Client A" }, { id: "b2", name: "Client B" }];
  const out = namedWorkspaces(["a1", "zz9"], teams);
  assert.deepEqual(out.shared, [{ id: "a1", name: "Client A" }, { id: "zz9", name: null }]);
  assert.deepEqual(out.teams, [teams[1]]);
  assert.deepEqual(namedWorkspaces(), { shared: [], teams: [] });
});

test("an entry says what it came from once", () => {
  const said = { type: "model", source: "Gate records 2025", model: { basis_text: "Fitted to data (31 failed, 29 still running): Gate records 2025" } };
  assert.equal(entrySource(said), null);
  assert.equal(entrySource({ ...said, model: { fitted_on: { entry_id: "e1", name: "Lives" } } }), "Gate records 2025");
  assert.equal(entrySource({ type: "data", source: "Gate records 2025", data: {} }), "Gate records 2025");
  assert.equal(entrySource({ type: "data", source: "", data: {} }), null);
});

test("a team's page keeps the libraries of your other workspaces apart from what's shared with you", async () => {
  const { splitShared } = await import("./libraries.js");
  const here = { workspace: "b2", teams: [{ id: "a1", name: "Client A" }, { id: "b2", name: "Client B" }] };
  const cards = [{ id: "x", made_in: "a1" }, { id: "y", made_in: null }];
  assert.deepEqual(splitShared(cards, here), { elsewhere: [cards[0]], shared: [cards[1]] });
  assert.deepEqual(splitShared([], here), { elsewhere: [], shared: [] });
  // An entry says it on its library (Libraries › Models and Data).
  const entries = [{ id: "e1", library: { made_in: "a1" } }, { id: "e2", library: { made_in: "b2" } }];
  assert.deepEqual(splitShared(entries, here, (e) => e.library.made_in), { elsewhere: [entries[0]], shared: [entries[1]] });
});

test("a copied model says when it brings the failure times it was fitted to", async () => {
  const { carriesTimes } = await import("./libraries.js");
  assert.equal(carriesTimes({ type: "model", model: { basis_text: "Fitted to data (6 failed, 2 still running)" } }), true);
  assert.equal(carriesTimes({ type: "model", model: { basis_text: "Typed in" } }), false);
  assert.equal(carriesTimes({ type: "data", data: {} }), false);
});
