// The answer a calculated diagram leads with, as it is shown: { value, over, method, range }, all words and
// already formatted, so the same line can be kept beside the next one (rbdBefore.js). Null while the page has no
// figure to lead with (a diagram only the simulation can answer, before it runs).
import { formatNumber } from "../../../format.js";
import { answerAtTime, reliabilityMethod, reliabilityPct } from "../../../rbdCalcText.js";
import { exactAt } from "./calcInputs.js";
import { headline, pctOf } from "./availabilityText.js";

// ``windowLabel``: the horizon a repairable diagram was calculated over, null for the long run. ``t`` and
// ``survived``: the time a reliability is read at, and the age the system had survived.
export function shownAnswer(result, { unit = "", windowLabel = null, t = null, survived = 0 } = {}) {
  if (!result) return null;
  if (result.kind === "repairable") {
    const pfd = result.safety?.pfd_avg;
    if (pfd != null) return { value: formatNumber(pfd), over: `PFDavg${result.safety.sil ? `, SIL ${result.safety.sil}` : ""}`, method: null, range: null };
    const { a, over, method, range } = headline(result, unit, windowLabel);
    return a == null || !Number.isFinite(a) ? null : { value: pctOf(a), over, method, range };
  }
  const sf = result.system?.sf;
  if (!sf) return null;
  const method = result.first_failure ? (result.first_failure.exact ? "exact" : "simulated") : reliabilityMethod(result)?.method || null;
  if (result.any_time) return { value: reliabilityPct(sf[0]), over: "", method, range: null };
  const r = t == null ? null : exactAt(result.time, sf, t);
  const said = answerAtTime({ r, t, unit, now: !!result.current_state, survived });
  return said ? { value: reliabilityPct(r), over: `over ${said.over}`, method, range: null } : null;
}
