// Settings › Webhooks: the words for an endpoint's state, its events and its log (no React).
import { formatDateTime } from "./dates.js";
import { formatCount, formatDecimals } from "./format.js";

export const WEBHOOKS_PATH = "/settings?tab=webhooks";

// An endpoint's state as a chip, and a line under it when there's more to say.
export function webhookState(w, now = Date.now()) {
  if (w.status === "off") return { tone: "danger", label: "Off", note: w.reason || "" };
  if (w.status === "paused") return { tone: "neutral", label: "Paused", note: "" };
  if (w.failed_tries > 0) {
    const tries = w.failed_tries === 1 ? "1 try failed" : `${formatCount(w.failed_tries)} tries failed`;
    return { tone: "warning", label: "Trying again", note: [tries, nextTry(w.next_attempt_at, now)].filter(Boolean).join(", ") };
  }
  return { tone: "success", label: "On", note: "" };
}

export function nextTry(iso, now = Date.now()) {
  if (!iso) return "";
  const minutes = Math.ceil((Date.parse(iso) - now) / 60000);
  if (Number.isNaN(minutes)) return "";
  if (minutes <= 0) return "next any moment";
  if (minutes < 90) return `next in ${formatCount(minutes)} min`;
  return `next in ${formatCount(Math.round(minutes / 60))} h`;
}

// Which events, in a few words: "All events", one or two by name, else how many.
export function eventsText(events, all) {
  const label = Object.fromEntries(all.map((e) => [e.type, e.label]));
  if (events.length === all.length) return "All events";
  if (events.length <= 2) return events.map((e, i) => (i ? lowerFirst(label[e] || e) : label[e] || e)).join(" and ");
  return `${formatCount(events.length)} events`;
}
const lowerFirst = (s) => s.charAt(0).toLowerCase() + s.slice(1);

const DELIVERY = {
  delivered: { tone: "success", label: "Delivered" },
  waiting: { tone: "warning", label: "Trying again" },
  failed: { tone: "danger", label: "Not delivered" },
  skipped: { tone: "neutral", label: "Passed over" },
};
export const deliveryState = (d) => DELIVERY[d.status] || { tone: "neutral", label: d.status };

// A delivery's event by name, with its record ("Work order opened #1042").
export function deliveryName(d, all) {
  if (d.test) return "Test";
  const label = all.find((e) => e.type === d.type)?.label || d.type;
  return d.record ? `${label} ${d.record}` : label;
}

// The last try in words: "200 in 0.2 s", "No answer within 5 seconds."
export function lastTry(d) {
  const a = d.attempts?.[d.attempts.length - 1];
  if (!a) return "";
  if (a.error) return a.error;
  return `${a.status} in ${secondsText(a.ms)}`;
}
export const secondsText = (ms) => (ms < 1000 ? `${formatCount(Math.round(ms))} ms` : `${formatDecimals(ms / 1000, { max: 1 })} s`);

// Every try, oldest first, for the row opened: "14 Mar 2026, 10:02 · 500 in 120 ms · The address answered 500."
export function tryLine(a) {
  return [formatDateTime(a.at), a.status ? `${a.status} in ${secondsText(a.ms)}` : secondsText(a.ms), a.error].filter(Boolean).join(" · ");
}

// Why the form can't be sent yet, or null.
export function missingWebhook(url, events) {
  const text = url.trim();
  if (!text) return "Give the address to send to.";
  if (!/^https:\/\//i.test(text)) return "The address must start https://.";
  return events.length ? null : "Pick at least one event.";
}

// What a test came to, for the callout.
export function testResult(r) {
  return r.delivered
    ? { tone: "info", text: `The test arrived: ${r.status} in ${secondsText(r.ms)}.` }
    : { tone: "danger", text: `The test didn't arrive. ${r.error}` };
}
