// What a personal API token may do. Each token carries a subset; a token created before scopes existed
// carries all three. The tools say which they need: a reading or calculating one (get, list, analyse,
// guide) needs Read, a saving one (change) needs Write.
export const SCOPES = [
  { id: "read", label: "Read", hint: "read your models, datasets, diagrams and forecasts, and run any calculation, fits that save nothing included (get, list, analyse)" },
  { id: "write", label: "Write", hint: "save, change, share and delete: upload a dataset, fit and save a model, build a diagram (change)" },
  { id: "ingest", label: "Push data", hint: "the /api/ingest endpoints and model import: meter readings, measurements, new rows for a dataset (its models are refitted); it can't read anything back" },
];

// A new token starts able to read and calculate, the common start for a script; saving and the ingest
// routes are ticked on purpose (DSC-J01: Push data alone made a token that couldn't read or fit).
export const DEFAULT_SCOPES = ["read"];

export const SCOPE_LABEL = Object.fromEntries(SCOPES.map((s) => [s.id, s.label]));
