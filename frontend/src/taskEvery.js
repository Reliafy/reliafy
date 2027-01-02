import { intervalText } from "./rcmWorksheet.js";

// A scheduled task's Every cell: "1 month", "2,000 hours", a pattern's own words
// ("the first Saturday of every month"), or what an event waits for, and both
// when its interval runs too. Units are stored as typed (usually plural), so an
// interval of exactly 1 is singular.
export function taskEveryText(t) {
  const event = t.trigger?.text ? `on event: ${t.trigger.text}` : "";
  if (event && !t.trigger.with_interval) return event;
  const first = t.rule_text || intervalText({ interval: t.interval, interval_unit: t.unit });
  const also = t.also_interval ? intervalText({ interval: t.also_interval, interval_unit: t.also_unit }) : "";
  const timed = also ? `${first} or ${also}` : first;
  return event ? `${timed} or ${event}` : timed;
}
