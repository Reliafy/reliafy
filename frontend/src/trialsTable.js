// Success or failure trials typed or pasted one block a row (a version of a design, a lot, a campaign), and
// what a repairable fit reads from them: the trials so far and the failures in each block. Pure, tested in
// trialsTable.test.js.
import { toCsv } from "./csv.js";

export const blankTrials = () => ({ name: "", trials: "", count: "" });

const isBlank = (r) => ![r?.name, r?.trials, r?.count].some((v) => String(v ?? "").trim());
const whole = (v) => {
  const s = String(v ?? "").trim();
  return s !== "" && Number.isInteger(Number(s)) ? Number(s) : null;
};
// "1,200" as a number; anything else as it is.
const plain = (cell) => {
  const s = String(cell ?? "").trim().replace(/^"(.*)"$/, "$1").trim();
  return /^\d{1,3}(,\d{3})+$/.test(s) ? s.replace(/,/g, "") : s;
};
const isNumber = (s) => s !== "" && Number.isFinite(Number(s));

const FAILED = /\b(fail(ed|ures?|s)?|misfires?|duds?|no[- ]?go|lost|defects?)\b/i;
const WORKED = /\b(success(es|ful)?|succeeded|work(ed|s)?|pass(ed|es)?|ok|good|go|survived|survivors?)\b/i;
const TRIED = /\b(trials?|firings?|fired|launch(es)?|attempts?|demands?|shots?|tests?|tested|starts?|units?|n)\b/i;
const RUNNING = /\b(cumulative|cum|so far|running|to date)\b/i;

function cells(line) {
  if (line.includes("\t")) return line.split("\t").map(plain);
  if (line.includes(";")) return line.split(";").map(plain);
  if (line.includes(",")) return line.split(",").map(plain);
  return line.trim().split(/\s{2,}|\s+(?=\d+$)|(?<=\d)\s+(?=\d)/).map(plain);
}

// Rows copied from a spreadsheet, or a CSV file's text: { rows, counted } with ``counted`` "failures" or
// "successes" where a heading says which the counts are, else null (the page's own choice stands). null when
// the text isn't a table of blocks (one value, or no numbers where the counts go).
export function readTrialsTable(text) {
  const lines = String(text || "").replace(/\r/g, "").split("\n").filter((l) => l.trim());
  const table = lines.map(cells);
  if (!table.length || Math.max(...table.map((c) => c.length)) < 2) return null;
  const head = table[0].slice(1).every((c) => !isNumber(c)) ? table.shift() : null;
  if (!table.length) return null;
  const width = Math.max(...table.map((c) => c.length));
  let col = width >= 3 ? { name: 0, trials: 1, count: 2 } : { name: -1, trials: 0, count: 1 };
  let counted = null;
  let running = false;
  if (head) {
    const failed = head.findIndex((h) => FAILED.test(h));
    const worked = head.findIndex((h, i) => i !== failed && WORKED.test(h));
    const tried = head.findIndex((h, i) => i !== failed && i !== worked && TRIED.test(h));
    const count = failed >= 0 ? failed : worked;
    if (count >= 0 && tried >= 0) {
      col = { name: head.findIndex((_, i) => i !== count && i !== tried), trials: tried, count };
      counted = failed >= 0 ? "failures" : "successes";
      running = RUNNING.test(head[tried]);
    }
  }
  if (!table.some((c) => isNumber(c[col.trials] ?? "") && isNumber(c[col.count] ?? ""))) return null;
  let before = 0;
  const rows = table.map((c) => {
    let trials = c[col.trials] ?? "";
    if (running && isNumber(trials)) {
      const so = Number(trials);
      trials = String(so - before);
      before = so;
    }
    return { name: col.name >= 0 ? c[col.name] ?? "" : "", trials, count: c[col.count] ?? "" };
  });
  return { rows, counted };
}

// The typed rows as numbers: [{ name, trials, failures }], a block with no name numbered. Blank rows are skipped.
export function trialsBlocks(rows, counted = "failures") {
  return (rows || []).filter((r) => !isBlank(r)).map((r, i) => {
    const trials = whole(r.trials);
    const n = whole(r.count);
    return { name: String(r.name || "").trim() || `Block ${i + 1}`, trials,
             failures: trials == null || n == null ? null : counted === "successes" ? trials - n : n };
  });
}

// What stops a fit, in words, or null.
export function trialsProblem(rows, counted = "failures") {
  const blocks = trialsBlocks(rows, counted);
  const what = counted === "successes" ? "successes" : "failures";
  for (const b of blocks) {
    if (!(b.trials > 0)) return `${b.name}: give its trials, a whole number above 0.`;
    if (b.failures == null) return `${b.name}: give its ${what}, a whole number (0 if none).`;
    if (b.failures < 0 || b.failures > b.trials) return `${b.name}: ${what} can't be more than its ${b.trials} trials, or below 0.`;
  }
  if (blocks.length < 2) return "Give at least two blocks of trials.";
  return blocks.some((b) => b.failures > 0) ? null : "No block has a failure, so there is no growth to fit.";
}

// A block's own share that worked, or null until its row can be read.
export function seenReliability(row, counted = "failures") {
  const [b] = trialsBlocks([row], counted);
  return b && b.trials > 0 && b.failures != null && b.failures >= 0 && b.failures <= b.trials ? 1 - b.failures / b.trials : null;
}

// What the fit is sent: the blocks as a file (kept as the model's dataset on saving) and how its columns read.
export const TRIALS_MAPPING = { i: "", x: "Cumulative trials", n: "Failures", one_stream: true, panel: true, block: "Block" };
export function trialsCsv(blocks) {
  let so = 0;
  return toCsv([["Block", "Cumulative trials", "Failures"],
    ...blocks.map((b) => { so += b.trials; return [b.name, so, b.failures]; })]);
}
