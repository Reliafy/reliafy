// A model of success or failure trials, block by block: what the server's ``trials`` holds (the blocks fitted, the
// next ones the size of the last, and the same blocks under the other growth models) as a chart's and a table's
// rows. Pure, tested in trialsResults.test.js.
import { growthName } from "./otherGrowth.js";

// The names of the ``k`` blocks after these: "Configuration 6" after "Configuration 5" where the names count up,
// else "Block 6".
export function aheadNames(names, k) {
  const read = (s) => /^(.*?)(\d+)$/.exec(String(s ?? "").trim());
  const last = read(names[names.length - 1]);
  const before = read(names[names.length - 2]);
  const counts = last && before && last[1] === before[1] && Number(last[2]) === Number(before[2]) + 1;
  return Array.from({ length: k }, (_, i) => (counts ? `${last[1]}${Number(last[2]) + i + 1}` : `Block ${names.length + i + 1}`));
}

// [{ name, trials, failures, observed, fitted, ci, ahead }], the data's blocks then the ones ahead; [] for any other model.
export function trialsRows(r) {
  const t = r?.trials;
  if (!t?.blocks?.length) return [];
  const names = t.blocks.map((b) => b.name || `Block ${b.block}`);
  const next = aheadNames(names, (t.ahead || []).length);
  return [...t.blocks.map((b, i) => ({ ...b, name: names[i], ahead: false })),
    ...(t.ahead || []).map((b, i) => ({ ...b, name: next[i], ahead: true }))];
}

// The chart's block axis: names that count up ("Configuration 5", "Configuration 6") as their numbers under the
// word they share, any others as they are. { title, ticks }.
export function blockAxis(rows) {
  const read = rows.map((b) => /^(.*\D)\s*(\d+)$/.exec(b.name));
  const word = read[0]?.[1];
  return word && read.every((m) => m?.[1] === word)
    ? { title: word.trim(), ticks: read.map((m) => m[2]) } : { title: "Block of trials", ticks: rows.map((b) => b.name) };
}

// This model and the others on the same data, lowest AIC first: [{ id, name, own, aic, fitted, reason }], ``fitted``
// one reliability a row of trialsRows. [] when no other was fitted.
export function trialsModels(r) {
  const t = r?.trials;
  if (!t?.others?.length) return [];
  const own = { id: r.model?.id, name: growthName(r.model?.name), own: true, reason: null,
    aic: (r.gof || []).find((g) => g.id === "aic")?.value ?? null, fitted: trialsRows(r).map((b) => b.fitted) };
  const rest = t.others.map((o) => ({ id: o.id, name: growthName(o.name), own: false, reason: o.reason || null,
    aic: o.aic ?? null, fitted: o.fitted || [] }));
  return [own, ...rest].sort((p, q) => (p.aic ?? Infinity) - (q.aic ?? Infinity));
}

// The chart's data as a table to download.
export function trialsCsvRows(r) {
  return [["Block", "Trials", "Failures", "Reliability seen", "Reliability fitted", "Fitted, lower", "Fitted, upper"],
    ...trialsRows(r).map((b) => [b.name, b.trials, b.failures ?? "", b.observed ?? "", b.fitted, b.ci?.[0] ?? "", b.ci?.[1] ?? ""])];
}
