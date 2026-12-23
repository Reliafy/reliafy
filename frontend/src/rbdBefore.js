// The answer a diagram had just before it was changed, kept beside its new one, and what changed in a few
// words ("MTTR 1.2 d, not 2 d, on 32 blocks"). One earlier answer only, for this browser tab, never sent
// anywhere. A small summary of the diagram is kept for the words, not the diagram itself.
import { formatCount } from "./format.js";
import { unitInText } from "./components/unitText.js";
import { lifeLine, repairLine } from "./components/rbdModelText.js";
import { blockSettings } from "./rbdAlike.js";
import { inputCounts, voteNeed } from "./rbdVotes.js";

// A short stand-in for a long text, to tell whether two are the same (cyrb53).
export function shortHash(text) {
  let a = 0xdeadbeef;
  let b = 0x41c6ce57;
  for (let i = 0; i < text.length; i += 1) {
    const c = text.charCodeAt(i);
    a = Math.imul(a ^ c, 2654435761);
    b = Math.imul(b ^ c, 1597334677);
  }
  a = Math.imul(a ^ (a >>> 16), 2246822507) ^ Math.imul(b ^ (b >>> 13), 3266489909);
  b = Math.imul(b ^ (b >>> 16), 2246822507) ^ Math.imul(a ^ (a >>> 13), 3266489909);
  return (4294967296 * (2097151 & b) + (a >>> 0)).toString(36);
}
const hashOf = (value) => (value == null ? "" : shortHash(JSON.stringify(value)));

// What a diagram is, in as little as says how two of them differ. ``sig`` covers everything a calculation
// reads for the answer and nothing it doesn't (a block's name, where it's drawn, the diagram's costs).
export function diagramFacts(graph) {
  const { nodes = [], edges = [], unit = "", repairable = false, repair_crews: crewsSet, ccf_groups: ccf } = graph || {};
  const rest = ["network", "maintenance_groups", "safety_function", "target_sil", "conditions"].map((k) => graph?.[k])
    .map((v) => (Array.isArray(v) && !v.length ? null : v || null));
  const inputs = inputCounts(edges);
  const blocks = [];
  const votes = [];
  for (const n of nodes) {
    const data = n.data || {};
    if (n.type === "input" || n.type === "output") continue;
    if (n.type === "knode") {
      votes.push({ id: String(n.id), need: voteNeed(data), inputs: inputs[n.id] || 0 });
      continue;
    }
    const { model, repair, instant_repair: instant, n: units, ...other } = data;
    const identical = n.type === "series" || n.type === "parallel";
    blocks.push({
      id: String(n.id), label: data.label || String(n.id),
      life: lifeLine(model, model?.unit || unit, { repairable, short: true }), l: hashOf(model),
      repair: repairable ? (instant ? "instant repair" : repairLine(repair, unit)) : "", r: hashOf([repair, instant || null]),
      x: shortHash(`${n.type}${blockSettings(identical ? other : { ...other, n: units })}`),
      ...(identical ? { units: Number(units ?? 2) } : {}),
    });
  }
  const crews = Number(crewsSet?.crews ?? crewsSet) || null;
  const facts = {
    unit: unitInText(unit), blocks, votes, crews,
    wires: shortHash(edges.map((e) => `${e.source}>${e.target}`).sort().join("|")),
    ccf: ccf?.length ? hashOf(ccf) : "", rest: hashOf(rest),
  };
  return { ...facts, sig: shortHash(JSON.stringify({ ...facts, blocks: blocks.map(({ label, ...b }) => b) })) };
}

const kindOf = (b) => [b.x, b.l, b.r, b.units ?? ""].join(" ");
const count = (list, block) => list.filter((b) => kindOf(b) === kindOf(block)).length;
const named = (blocks, words) => (blocks.length <= 2 ? `${blocks.map((b) => b.label).join(" and ")} ${words}`
  : `${formatCount(blocks.length)} blocks ${words}`);
const on = (blocks) => (blocks.length <= 2 ? blocks.map((b) => b.label).join(" and ") : `${formatCount(blocks.length)} blocks`);

// Blocks that came or went: "33 blocks alike, not 32" when they're like the ones there, else by name.
function cameOrWent(blocks, all, words) {
  if (!blocks.length) return null;
  const same = blocks.every((b) => kindOf(b) === kindOf(blocks[0]));
  const alike = count(all, blocks[0]);
  if (!same || alike - blocks.length < 2) return named(blocks, words);
  const less = alike - blocks.length;
  return words === "added" ? `${formatCount(alike)} blocks alike, not ${formatCount(less)}`
    : `${formatCount(less)} blocks alike, not ${formatCount(alike)}`;
}

// "MTTR 1.2 d, not 2 d": one block's life or repair now, and before. The name is said once.
const NAMED = /^(MTBF|MTTF|MTTR) (.+)$/;
const LONG = 48;
function moved(noun, now, was) {
  const [a, b] = [NAMED.exec(now), NAMED.exec(was)];
  if (a && b && a[1] === b[1] && a[2] !== b[2]) return `${a[1]} ${a[2]}, not ${b[2]}`;
  // Of "η 3,000 h · β 1.8" only what differs is said.
  const [p, q] = [now.split(" · "), was.split(" · ")];
  const [x, y] = p.length === q.length ? [p, q].map((side) => side.filter((_, i) => p[i] !== q[i]).join(" · ")) : [now, was];
  if (!x || !y || x.length + y.length > LONG) return `${noun} changed`;
  return `${a ? "" : `${noun} `}${x}, not ${y}`;
}
function movedOn(noun, pairs) {
  if (!pairs.length) return null;
  const words = new Set(pairs.map(([now, was]) => moved(noun, now, was)));
  const text = words.size === 1 ? [...words][0] : `${noun} changed`;
  return `${text}${/, not /.test(text) ? "," : ""} on ${on(pairs.map(([, , block]) => block))}`;
}

const crewWords = (n) => (n == null ? "a crew for every repair" : `${formatCount(n)} repair crew${n === 1 ? "" : "s"}`);

// What changed from ``was`` to ``now`` (diagramFacts), in a few words; "" when nothing did, and
// "several changes" when a few words can't say it.
export function whatChanged(was, now) {
  if (!was || !now || was.sig === now.sig) return "";
  const before = new Map(was.blocks.map((b) => [b.id, b]));
  const after = new Set(now.blocks.map((b) => b.id));
  const added = now.blocks.filter((b) => !before.has(b.id));
  const gone = was.blocks.filter((b) => !after.has(b.id));
  const kept = now.blocks.filter((b) => before.has(b.id)).map((b) => [b, before.get(b.id)]);
  const parts = [];
  if (was.unit !== now.unit) parts.push(`in ${now.unit || "no unit"}, not ${was.unit || "no unit"}`);
  parts.push(cameOrWent(added, now.blocks, "added"), cameOrWent(gone, was.blocks, "taken out"));

  const votesWere = new Map(was.votes.map((v) => [v.id, v]));
  const votes = now.votes.filter((v) => votesWere.has(v.id) && (votesWere.get(v.id).need !== v.need || votesWere.get(v.id).inputs !== v.inputs));
  if (votes.length > 1) parts.push(`${formatCount(votes.length)} votes changed`);
  else if (votes.length) {
    const [v] = votes;
    const w = votesWere.get(v.id);
    parts.push(`${v.need} of ${v.inputs}${v.need === w.need ? "" : `, not ${w.need}${v.inputs === w.inputs ? "" : ` of ${w.inputs}`}`}`);
  }
  if (now.votes.length !== was.votes.length) parts.push(now.votes.length > was.votes.length ? "a vote added" : "a vote taken out");

  parts.push(
    movedOn("life", kept.filter(([a, b]) => a.l !== b.l).map(([a, b]) => [a.life, b.life, a])),
    movedOn("repair", kept.filter(([a, b]) => a.r !== b.r).map(([a, b]) => [a.repair, b.repair, a])),
  );
  const units = kept.filter(([a, b]) => a.units !== b.units);
  if (units.length === 1 && units[0].every((b) => b.units)) parts.push(`${units[0][0].units} units, not ${units[0][1].units}, in ${units[0][0].label}`);
  else if (units.length) parts.push(`units changed on ${on(units.map(([a]) => a))}`);
  const set = kept.filter(([a, b]) => a.x !== b.x).map(([a]) => a);
  if (set.length) parts.push(`settings changed on ${on(set)}`);
  if (was.crews !== now.crews) parts.push(was.crews == null ? crewWords(now.crews) : `${crewWords(now.crews)}, not ${formatCount(was.crews)}`);
  if (was.ccf !== now.ccf) parts.push("common-cause groups changed");
  if (was.rest !== now.rest) parts.push("the diagram's settings changed");
  if (was.wires !== now.wires && !added.length && !gone.length && !votes.length) parts.push("connections changed");
  const said = parts.filter(Boolean);
  return said.length > 3 ? "several changes" : said.join(" · ");
}

// The last answer kept, for a diagram changed since: { answer, changed }, or null.
export const lastAnswer = (kept, facts) =>
  (kept?.now ? { answer: kept.now.answer, changed: whatChanged(kept.now.facts, facts) } : null);

// The answer to show beside this diagram's own: { answer, changed }, or null. The last one kept as soon as the
// diagram differs (one only a simulation can answer has no figure of its own until it runs), else the one
// from before the last change.
export function answerBefore(kept, facts) {
  if (!kept?.now) return null;
  return kept.now.facts.sig !== facts.sig ? lastAnswer(kept, facts) : kept.before || null;
}

// What's kept: ``now`` the last answer and the diagram it was for, ``before`` the answer to show beside it. A
// new answer for the same diagram (another window) replaces ``now`` and leaves ``before``.
export function keepAnswer(kept, facts, answer) {
  if (!answer) return kept || {};
  const before = answerBefore(kept, facts);
  return { now: { facts, answer }, ...(before ? { before } : {}) };
}
