// Percentage fields: every probability, availability, reliability and
// confidence the app asks for is typed as a percentage (95, not 0.95) and
// converted to a fraction here, before it reaches the API.
//
// A value of 1 or less in such a field is usually a fraction typed by habit
// (0.99 meaning 99%), and taking it at face value gives a wrong answer that
// looks right ("test every 1,130 days to keep availability at 0.99%"). So
// checkPercent asks instead: "Did you mean 99%?". Typing the % sign
// ("0.99%") says the small value is meant, and PercentField's "Keep" button
// does exactly that.
//
// Pure logic, tested in percent.test.js; PercentField.jsx shows it.

import { ungroup } from "./typedNumber.js";
import { roundSig } from "./format.js";

const trimNum = (n) => String(roundSig(n, 6));

export const RANGE_MESSAGE = "Enter a percentage above 0 and below 100, e.g. 95.";
// 100% where it can't be reached (a reliability or a confidence no finite test can show): the default,
// and the test plans' own (``fullMessage``) that says why.
export const FULL_MESSAGE = "100% can't be used here: enter a percentage below 100, e.g. 99.9.";
export const FULL_TEST_MESSAGE = "No finite test can show 100% (it would need endless testing): enter a percentage below 100, e.g. 99.9.";

// The state of one percentage field's text:
//   { state: "ok", fraction, percent }       usable
//   { state: "empty" }                        blank and optional
//   { state: "error", message }               can't be used; message says why
//   { state: "confirm", message, suggestion } ≤ 1: probably a fraction; the
//                                             suggestion is the text to use
// Options:
//   optional       blank is allowed (otherwise blank is an error)
//   fractionCheck  ask about values ≤ 1 (default true; off for fields where a
//                  small percentage is normal, like a B-life's "% failed")
//   allowMax       100 itself is allowed (a share that can be all of them)
//   example        the example in messages (default 95)
//   fullMessage    what to say for 100 when it isn't allowed (default FULL_MESSAGE)
export function checkPercent(text, { optional = false, fractionCheck = true, allowMax = false, example = 95, fullMessage = FULL_MESSAGE } = {}) {
  const raw = String(text ?? "").trim();
  const explicit = raw.endsWith("%");
  const body = ungroup((explicit ? raw.slice(0, -1) : raw).trim());
  const range = allowMax ? `Enter a percentage above 0, up to 100, e.g. ${example}.`
    : example === 95 ? RANGE_MESSAGE : `Enter a percentage above 0 and below 100, e.g. ${example}.`;
  if (body === "") {
    return optional ? { state: "empty" } : { state: "error", message: `Enter a percentage, e.g. ${example}.` };
  }
  const v = Number(body);
  if (!Number.isFinite(v)) return { state: "error", message: `Enter a number, e.g. ${example}.` };
  if (v === 100 && !allowMax) return { state: "error", message: fullMessage };
  if (v <= 0 || v > 100) return { state: "error", message: range };
  if (fractionCheck && !explicit && v <= 1) {
    const meant = v * 100;
    if (meant < 100 || (allowMax && meant === 100)) {
      const s = trimNum(meant);
      return { state: "confirm", message: `Did you mean ${s}%?`, suggestion: s };
    }
    return { state: "confirm", message: `Is ${trimNum(v)}% right? This field is a percentage.`, suggestion: null };
  }
  return { state: "ok", fraction: roundSig(v / 100, 12), percent: v };
}

// The fraction for a field's text, or null when it isn't usable yet (blank,
// out of range, or waiting for "Did you mean…?").
export function percentFraction(text, opts) {
  const c = checkPercent(text, opts);
  return c.state === "ok" ? c.fraction : null;
}

// Whether a form can run: every check is ok (or blank-and-optional).
export const percentsReady = (...checks) => checks.every((c) => c && (c.state === "ok" || c.state === "empty"));

// The text that keeps a small value as typed: "0.99" → "0.99%".
export const keepAsTyped = (text) => {
  const s = String(text ?? "").trim();
  return s.endsWith("%") ? s : `${s}%`;
};

// A backend message about a fraction ("must be strictly between 0 and 1
// (e.g. 0.95); got 1.5"), reworded for a form that takes percentages. Other
// messages pass through unchanged.
export function percentApiMessage(message) {
  const m = String(message ?? "");
  if (/between 0 and 1\b/i.test(m) || /\(e\.g\. 0\.\d+\)/.test(m)) return RANGE_MESSAGE;
  return m;
}

// What a value under 1 in a percentage box was read as (NET-J06): shown under the box, so a 0–1
// number pasted from a spreadsheet is never taken silently: 0.5 is 0.5%, not 50%. For a box with its
// own checks (a CCF shock chance, a target unavailability); PercentField asks instead. 1 is plainly
// 1% (a common target), so it says nothing; nor for a blank, above 1, or a value typed with its %.
export function percentReadAs(text) {
  const raw = String(text ?? "").trim();
  if (raw === "" || raw.endsWith("%")) return null;
  const v = Number(ungroup(raw));
  if (!Number.isFinite(v) || v <= 0 || v >= 1) return null;
  return `Read as ${trimNum(v)}%, not ${trimNum(v * 100)}%.`;
}
