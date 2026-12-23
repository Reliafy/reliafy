// Whether a life dataset's rows cover one period only: a year's failures and what's in service at its end. Units that
// failed before the period aren't in it, so counted from new the ones that lasted make the life too long. The words
// and the rules for the Model step's question and the note beside the life (OnePeriod.jsx). Pure.
import { formatNumber } from "./format.js";

export const PERIOD_QUESTION = "Do the rows cover one period only, such as a year’s failures and what’s in service now?";

const AGES = "Give each unit’s age at the start of the period (0 for one installed since) in a column, and read it as Observed from (tl).";

// Whether the rows could be one period's: at least as many units still running as failed, each counted from new (no
// age it was first watched at). ``s``: the reading's counts (statusSummary).
export function couldBeOnePeriod(mapping, s) {
  if (!s || !mapping?.x || mapping.xl || mapping.xr || mapping.tl) return false;
  return s.running > 0 && s.running >= (s.failed || 0) + (s.left || 0) + (s.interval || 0);
}

// The rows' total against what all the units ran in the one period they cover: { over, title, text }, or null until
// both are known. Well past it, units had already lasted that long before the period began.
export function onePeriodWords(total, run, unit = "") {
  const ran = Number(run);
  if (!(total > 0) || !(ran > 0)) return null;
  const amount = (v) => `${formatNumber(v, { sig: 6 })}${unit ? ` ${unit}` : ""}`;
  if (total <= ran * 1.05) {
    return { over: false, text: `The rows add up to ${amount(total)}, no more than the period’s ${amount(ran)}.` };
  }
  return {
    over: true,
    title: `The rows add up to ${amount(total)}; ${amount(ran)} were run in the period.`,
    text: `The other ${amount(total - ran)} were run before it, by units that had lasted. The ones that failed then aren’t in the data, so counting `
      + `every unit from new makes the life too long. ${AGES}`,
  };
}

// What goes with a fit and its saved model: "unanswered" (the question stood open), "yes" (one period, and nothing
// says each unit's age at its start), or null where there's nothing to say. ``asked``: couldBeOnePeriod.
export function periodState(asked, value, total) {
  if (value?.said === "no") return null;
  if (value?.said === "yes") return onePeriodWords(total, value.run)?.over === false ? null : "yes";
  return asked ? "unanswered" : null;
}

export function onePeriodNote(state) {
  if (state === "yes") {
    return { tone: "warning", title: "The rows cover one period, and every unit is counted from new.", action: "Change the reading",
      text: `Units that failed before the period aren’t in the data, so the life is too long. ${AGES}` };
  }
  if (state === "unanswered") {
    return { tone: "info", title: "Not answered: do the rows cover one period only?", action: "Answer it",
      text: "Every unit is counted from new. If the rows are one period’s failures and what was in service at its end, the units "
        + "that failed before it aren’t in the data, and the life is too long." };
  }
  return null;
}
