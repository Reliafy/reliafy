// What was fitted at a position before what's there now (its swap history), for the Summary's
// facts: a replacement shows the part that came out as well as the one that went in (persona
// runs, Dec 2026: "fitting a new item records only its since date"). Pure; fittedHistory.test.js.

const ENDS = { failure: "failed", planned: "taken out working", other: "taken out" };

// A failure mode's words: the API sends {id, text}; older reads a plain string.
const modeText = (fm) => (typeof fm === "string" ? fm : fm?.text || fm?.name || "").trim();

// The fitments that have ended, newest out first: [{id, item, serial, from, from_precision, to,
// to_precision, ended}] (at most `n`), and how many more there are.
export function pastFitments(fitments, n = 3) {
  const past = (fitments || []).filter((f) => f && f.to)
    .sort((a, b) => String(b.to).localeCompare(String(a.to)) || String(b.from).localeCompare(String(a.from)));
  return {
    rows: past.slice(0, n).map((f) => ({
      id: f.id, item: f.item?.name || "An item", item_id: f.item?.id || null, serial: f.item?.serial || "",
      from: f.from, from_precision: f.from_precision, to: f.to, to_precision: f.to_precision,
      ended: f.end_reason === "failure" && modeText(f.failure_mode) ? `failed: ${modeText(f.failure_mode)}` : ENDS[f.end_reason] || "taken out",
    })),
    more: Math.max(0, past.length - n),
  };
}
