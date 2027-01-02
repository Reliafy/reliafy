// The answer cards of a repairable diagram: the card itself (rows of label and value), a safety
// function's PFDavg and SIL, and the answer at a time.
import { unitInText } from "../../../components/unitText.js";
import Chip from "../../../components/ui/Chip.jsx";
import Fold from "../../../components/ui/Fold.jsx";
import { expectedTitle, formatExpected, formatNumber, formatPercent } from "../../../format.js";
import { pfdText } from "../../../rbdOwnership.js";
import { AT_TIME_NOTE, atTimeLabel, peakPastLimit, peakPfdText, pfdAtLabel } from "../../../rbdAtTime.js";
import { chanceText, chanceTitle, pctOf } from "./availabilityText.js";

const Rows = ({ rows }) => (
  <dl className="rbd-answer-rows">
    {rows.map((r) => (
      <div key={r.label}>
        <dt>{r.asked ? <><span>{r.label}</span><span className="rbd-answer-asked">{r.asked}</span></> : r.label}</dt>
        <dd>{r.value}</dd>
      </div>
    ))}
  </dl>
);

// The answer card (#311): rows of label and value (no interpreting sentence; ``asked``, under a label, is what the
// figure is in the diagram's own terms: "At least 28 of 32 up"),
// toned only by a method caveat or a target test, with an optional note and action. Built on ResultSummary's classes.
// A row marked ``aside`` is kept under "More figures", with ``asideText`` (their main values) beside it while folded.
export function AnswerCard({ tone = "neutral", rows = [], asideText = "", note, action, className = "" }) {
  const shown = rows.filter((r) => r && !r.aside);
  const more = rows.filter((r) => r && r.aside);
  return (
    <section className={`result-summary rs-${tone} rbd-answer ${className}`} aria-label="Result">
      <div className="rs-answer">
        <div className="rbd-answer-body">
          {shown.length > 0 && <Rows rows={shown} />}
          {more.length > 0 && <Fold title="More figures" summary={asideText}><Rows rows={more} /></Fold>}
          {note && <div className="text-muted sm mt-1">{note}</div>}
          {action}
        </div>
      </div>
    </section>
  );
}

// The SIL band a PFDavg falls in (low demand, IEC 61508): SIL n is
// [10^-(n+1), 10^-n).
const silLimit = (n) => 10 ** -n;

// A safety function's answer (#298, #311): PFDavg with its SIL, the target,
// the margin to the band limit and the risk reduction factor (``before``: the row of the answer it had before its
// last change). Amber when the
// PFDavg leaves something out (#305); red when the target isn't met.
export function SifAnswer({ safety, peak = null, before = null }) {
  const met = safety.meets_target;
  const noTests = safety.proof_tests === "none";
  const ccfLeftOut = safety.common_cause_included === false || (safety.common_cause && !safety.common_cause.included);
  const optimistic = !!safety.sil_optimistic || noTests || ccfLeftOut;
  const chipTone = !safety.sil ? "danger" : optimistic || safety.sil === 1 ? "warning" : "success";
  const pfd = safety.pfd_avg;
  const hft = safety.fault_tolerance || null;
  const hasTarget = safety.target_sil != null;
  const tone = hasTarget && !met ? "bad" : optimistic ? "caveat" : hasTarget && met ? "good" : "neutral";
  // Margin to the target's limit, or (no target) to the achieved band's: the
  // PFDavg's, as worked out with it (#322); a result saved before says it here.
  const ref = safety.margin?.sil ?? (hasTarget ? safety.target_sil : safety.sil);
  const ratio = safety.margin ? safety.margin.ratio : ref && pfd != null ? pfd / silLimit(ref) : null;
  const margin = ratio == null
    ? null
    : ratio <= 1
    ? `${formatPercent(ratio)} of the SIL ${ref} limit (${formatNumber(silLimit(ref))})`
    : `${formatNumber(ratio, { sig: 2 })}× the SIL ${ref} limit (${formatNumber(silLimit(ref))})`;
  const past = peak && peakPastLimit(peak.pfd, ref);
  const rows = [
    {
      label: "PFDavg",
      value: (
        <span className="rbd-answer-big cluster inline-flex items-baseline">
          <b>{pfdText(pfd)}</b>
          <Chip tone={chipTone} title={safety.sil_optimistic ? safety.sil_note : undefined}>
            {safety.sil ? `SIL ${safety.sil}` : "No SIL"}{safety.sil && optimistic ? " (optimistic)" : ""}
          </Chip>
        </span>
      ),
    },
    before,
    hasTarget && {
      label: "Target",
      value: <>SIL {safety.target_sil}: <b>{!met ? "not met" : optimistic ? "met, but optimistic" : "met"}</b></>,
    },
    margin && { label: "Against the limit", value: margin },
    pfd > 0 && { label: "Risk reduction", value: <>RRF <b>{formatNumber(1 / pfd)}</b></> },
    // The highest PFD(t) in a test cycle, just before a test (FSE-J01).
    peak && {
      label: "Peak PFD",
      value: <><b>{peak.value}</b><span className="text-muted sm"> {peak.where}{past ? `; ${past}` : ""}</span></>,
    },
    hft && { label: "Fault tolerance (HFT)", value: <HftValue hft={hft} /> },
  ];
  const note = (noTests || ccfLeftOut || safety.untested?.length > 0) && (
    <>
      {/* Some blocks tested, others not: named, as "met" alone read as though they had been counted. */}
      {safety.untested?.length > 0 && <p>{safety.warning}</p>}
      {noTests && (
        <p>
          No block is proof-tested, so this PFDavg treats every failure as revealed and repaired at once. Give
          the blocks with hidden failures proof tests (double-click a block → Proof test).
        </p>
      )}
      {ccfLeftOut && (
        <p>
          Common cause is not included in this PFDavg, so it is optimistic by the groups&rsquo; contribution.
          {safety.common_cause?.note ? ` ${safety.common_cause.note}` : ""}
        </p>
      )}
    </>
  );
  return <AnswerCard tone={tone} rows={rows} note={note} className="rbd-sif-answer" />;
}

// Hardware fault tolerance (IEC 61508-2): how many dangerous failures each part
// of the function can take and still trip, read from the diagram (architecture
// only: no rates, no common cause). Safe failure fraction and the spurious trip
// rate need each block's safe and detected failure rates, which blocks don't
// take, so the line says so rather than leaving them out silently.
function HftValue({ hft }) {
  const n = (s) => `${s.hft}${s.at_least ? "+" : ""}`;
  return (
    <>
      <b>{n({ hft: hft.function, at_least: hft.at_least })}</b> for the function
      {hft.subsystems.length > 1 && (
        <span className="text-muted">
          {" "}({hft.subsystems.map((s) => `${s.blocks.join(" + ")}: ${n(s)}`).join(" · ")})
        </span>
      )}
      <div className="text-muted sm rbd-hft-note">
        Failures each part can take and still trip, from the diagram. Safe failure fraction and spurious trip
        rate need each block&rsquo;s safe and detected failure rates, which the blocks don&rsquo;t take yet.
      </div>
    </>
  );
}

// "Availability at a time": the answer to the time the user typed, in words first. Point
// availability A(t) is the chance the system is up at that moment; the average over 0 to t and
// the failures and downtime by t come with it. Exact (RePyability, no simulation), so there is no
// sampling range; the models are taken as given.
export function AtTimeAnswer({ at, unit, fromNow, safety = false }) {
  const u = unit ? ` ${unitInText(unit)}` : "";
  if (at.status !== "ok") {
    return <AnswerCard tone="caveat" note={at.message} />;
  }
  if (safety) {
    // A safety function: PFD(t) at each time asked about, and the highest PFD(t), just before a test.
    const peak = peakPfdText(at.peak_pfd, unit ? unitInText(unit) : "");
    return (
      <>
        {at.rows.map((r) => (
          <AnswerCard
            key={r.t}
            className="rbd-at-time"
            rows={[
              { label: pfdAtLabel(r, unit ? unitInText(unit) : "", fromNow), value: <b>{formatNumber(r.pfd, { sig: 4 })}</b> },
              peak && {
                label: `Peak PFD, 0 to ${formatNumber(at.peak_pfd.until, { sig: 6 })}${u}`,
                value: <><b>{peak.value}</b><span className="text-muted sm"> {peak.where}</span></>,
              },
            ]}
            note={
              <p>
                {AT_TIME_NOTE} At a proof test&rsquo;s time, PFD(t) is read just after the test.
                {at.common_cause_included === false ? " The common-cause groups aren\u2019t in these figures." : ""}
              </p>
            }
          />
        ))}
      </>
    );
  }
  return (
    <>
      {at.rows.map((r) => (
        <AnswerCard
          key={r.t}
          className="rbd-at-time"
          rows={[
            { label: atTimeLabel(r, unit ? unitInText(unit) : "", fromNow), value: <b>{pctOf(r.availability)}</b> },
            r.no_stoppage != null && {
              label: `No stoppage by ${formatNumber(r.t, { sig: 4 })}${u}`,
              value: <><b title={chanceTitle(r.no_stoppage)}>{chanceText(r.no_stoppage)}</b> chance of no system failure</>,
            },
            r.mission_availability != null && {
              label: `Average over 0 to ${formatNumber(r.t, { sig: 4 })}${u}`,
              value: <b>{pctOf(r.mission_availability)}</b>,
            },
            r.expected_failures != null && {
              label: `Times the system fails by ${formatNumber(r.t, { sig: 4 })}${u}`,
              value: <><b title={expectedTitle(r.expected_failures)}>{formatExpected(r.expected_failures)}</b> expected</>,
            },
            r.downtime != null && {
              label: `Downtime by ${formatNumber(r.t, { sig: 4 })}${u}`,
              value: <><b>{formatNumber(r.downtime, { sig: 3 })}{u}</b> expected</>,
            },
          ]}
          note={<p>{AT_TIME_NOTE}</p>}
        />
      ))}
    </>
  );
}
