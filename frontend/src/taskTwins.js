// The same task on identical positions (GET /api/maintenance/tasks/{id}/twins): after a task's
// interval changes, the page offers to give the same interval to the twins that still have
// another one (Pump B keeping 12,000 hours after Pump A went to 14,800). Pure functions, tested
// in taskTwins.test.js.
import { formatCount, formatDecimals } from "./format.js";

const plural = (n, one, many = `${one}s`) => `${formatCount(n)} ${n === 1 ? one : many}`;
const every = (interval, unit) => `${formatDecimals(interval)} ${unit || ""}`.trim();

// The twins whose interval or unit differs from the new one.
export function twinsToOffer(out, interval, unit) {
  return (out?.twins || []).filter((t) => !(Number(t.interval) === Number(interval) && (t.unit || "") === (unit || "")));
}

// A twin by name, with the built item it's on where it's on one (PLN-HND-01): "Plate heat exchanger
// on HX-0451", so a design's own position of the same name is never mistaken for it.
export function twinLabel(t) {
  const item = t?.built ? (t.built.serial || t.built.name) : "";
  return item ? `${t.position.name} on ${item}` : t.position.name;
}

// The offer in words: "Pump B has “Replace the seal” every 12,000 hours. Give it 14,800 hours too?"
export function twinOfferText(name, twins, interval, unit) {
  if (!twins.length) return "";
  const where = twins.length === 1
    ? `${twinLabel(twins[0])} has “${name}” every ${every(twins[0].interval, twins[0].unit)}.`
    : `${plural(twins.length, "identical position")} have “${name}” at another interval (${twins.map((t) => `${twinLabel(t)}: ${every(t.interval, t.unit)}`).join("; ")}).`;
  return `${where} Give ${twins.length === 1 ? "it" : "them"} every ${every(interval, unit)} too?`;
}

// The button: "Apply to Plate heat exchanger on HX-0451", or "Apply to all 3".
export function twinApplyLabel(twins) {
  return twins.length === 1 ? `Apply to ${twinLabel(twins[0])}` : `Apply to all ${formatCount(twins.length)}`;
}

// The PATCH bodies, one per twin.
export function twinWrites(twins, interval, unit) {
  return twins.map((t) => ({ id: t.id, body: { interval: Number(interval), unit } }));
}
