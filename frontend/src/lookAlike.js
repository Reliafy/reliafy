// Look-alike positions (Dec 2026, record SYS-J02): positions that may be units of one job, so the
// app asks whether they back each other up instead of assuming every one is needed. One rule, used
// by the tree's question when a position is added, the Summary's "alike inside" line and Add a
// backup…; the backend's rbd_derive.look_alike follows the same rule for the question asked before
// an RBD is built (and the names as the Calculator's series check reads labels, _label_stem).
//
// Two positions look alike when any one of these holds:
//   * their names differ only by a trailing number or letter: "Controller" / "Controller 2",
//     "Pump A" / "Pump B", "Motor 1" / "Motor 2" (also i / ii, left / right, port / starboard…);
//   * they have the same position class;
//   * the same catalogue part is fitted to both.
// Pure, for the tests.

const WORDS = /\b(duty|stand-?by|spare|back-?up|redundant)\b/gi;
const UNIT = /^(?:[a-h]|\d+|i{1,3}|iv|left|right|port|starboard|north|south|east|west|primary|secondary|upper|lower)$/;
const SEPS = "-_#/.";
const isSep = (ch) => /\s/.test(ch) || SEPS.includes(ch);
const stemEnd = (ch) => /[a-z0-9]/.test(ch);
const trim = (s) => s.replace(/^[\s\-_#/.]+|[\s\-_#/.]+$/g, "");

// "Pump B (standby)" -> ["pump", "b"]; "Controller" -> ["controller", null].
export function nameParts(name) {
  let s = String(name || "").toLowerCase().replace(/\([^)]*\)/g, " ");
  s = trim(s.replace(WORDS, " ").replace(/\s+/g, " "));
  const n = s.length;
  let found = null;
  let j = n;
  while (j > 0 && !isSep(s[j - 1])) j--;
  let i = j;
  while (i > 0 && isSep(s[i - 1])) i--;
  if (j < n && i < j && i > 0 && stemEnd(s[i - 1]) && UNIT.test(s.slice(j))) found = i;
  let d = n;
  while (d > 0 && /[0-9]/.test(s[d - 1])) d--;
  for (let k = Math.max(d, 1); k < n; k++) {
    if (found != null && k >= found) break;
    if (stemEnd(s[k - 1])) { found = k; break; }
  }
  if (found == null) return [s, null];
  const unit = found === i ? s.slice(j) : s.slice(found);
  return [trim(s.slice(0, found)), unit];
}

// Whether two names differ only by a trailing unit (a bare name and the same name numbered count).
export function namesAlike(a, b) {
  const [sa, ta] = nameParts(a);
  const [sb, tb] = nameParts(b);
  return !!sa && sa === sb && ta !== tb;
}

const norm = (x) => String(x || "").trim().toLowerCase();

// Why two positions look alike: "name", "class" or "part", or null.
//   a, b: {name, position_class?, part_id?}
export function lookAlike(a, b) {
  if (!a || !b) return null;
  if (namesAlike(a.name, b.name)) return "name";
  if (norm(a.position_class) && norm(a.position_class) === norm(b.position_class)) return "class";
  if (a.part_id && a.part_id === b.part_id) return "part";
  return null;
}

// The look-alikes among `kids` ([{id?, name, position_class?, part_id?}]), joined pair by pair:
// groups of two or more, each a list of the kids in their order, biggest first.
export function lookAlikeGroups(kids) {
  const list = kids || [];
  const head = list.map((_, i) => i);
  const find = (x) => { while (head[x] !== x) { head[x] = head[head[x]]; x = head[x]; } return x; };
  for (let i = 0; i < list.length; i++) {
    for (let j = i + 1; j < list.length; j++) if (lookAlike(list[i], list[j])) head[find(i)] = find(j);
  }
  const groups = new Map();
  list.forEach((k, i) => { const r = find(i); groups.set(r, [...(groups.get(r) || []), k]); });
  return [...groups.values()].filter((g) => g.length >= 2).sort((x, y) => y.length - x.length);
}

// The siblings a newly added position looks alike, of those not in a redundancy set: the question
// the tree asks on the new row ("Backs up Controller?"). [] when there's nothing to ask.
//   row {id, name, position_class?, part_id?, redundancy?}   siblings: the others inside its parent
export function lookAlikesOf(row, siblings) {
  if (!row || row.redundancy) return [];
  const free = (siblings || []).filter((s) => s.id !== row.id && !s.redundancy);
  const group = lookAlikeGroups([row, ...free]).find((g) => g.includes(row));
  return group ? group.filter((s) => s !== row) : [];
}
