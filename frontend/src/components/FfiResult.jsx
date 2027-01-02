import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import { formatNumber, formatPercent, formatPlain, formatTarget, formatWithUnit as fmtUnit } from "../format.js";
import { unitInText } from "./unitText.js";
import { useCurrency } from "../WorkspaceProvider.jsx";
import { formatCost } from "../money.js";
import { LEVEL_TEXT } from "../levels.js";
import Callout from "./ui/Callout.jsx";
import { ffiCsvRows, optimumInterval } from "../strategyExport.js";
import { CsvButton, StrategyPythonButton } from "./StrategyExport.jsx";

// Presentational renderer for a failure-finding-interval result — used by the
// live tool, saved analyses and the public link. The test interval as tiles
// with its 90% two-sided interval from the fit's parameter uncertainty (gap 1.5; a one-parameter model's own
// bounds carried through), the MTTF behind it, then how it was worked out under Details (#313). Without that
// interval, a one-parameter model keeps its one-sided bound tile; the one-at-a-time check of several
// parameters goes under Details only, named for what it is. Download CSV (its figures) and, with ``inputs``,
// Download as Python sit with the answer.
// ``actions`` (the live tool's Save) sits with the answer. Analyses saved
// before the interval came from the model's curve keep their old reading.
// Plain figures at any size: "2.01e-7 hours" hid an MTBF typed as a rate.
const formatWithUnit = (v, unit, opts) => fmtUnit(v, unit, { ...opts, plain: true });

export default function FfiResult({ result, actions = null, stale = false, inputs = null, name = null }) {
  const currency = useCurrency();
  const unit = result?.unit ? unitInText(result.unit) : "";
  const every = formatWithUnit(result.interval, unit);
  // The target as typed: 99.5% never reads as 100%.
  const target = formatTarget(result.target_availability);
  const legacy = result.method !== "mean_unavailability";
  const ci = result.interval_ci || null;
  const bound = result.interval_bound;
  // The one-sided bound is a tile only where it isn't a sensitivity check (one parameter) and there's no interval.
  const cautious = !ci && bound && !bound.sensitivity ? formatWithUnit(bound.interval, unit) : null;
  const sensitivity = !ci && bound?.sensitivity ? formatWithUnit(bound.interval, unit) : null;
  const rough = legacy && result.target_availability < 0.9;
  // The other answer to "does a test renew the device?", side by side with this one.
  const other = !legacy && result.other_interval != null ? formatWithUnit(result.other_interval, unit) : null;
  const otherDiffers = other && Math.abs(result.other_interval - result.interval) > 0.05 * result.interval;

  return (
    <>
      <ResultSummary
        tone={stale ? "neutral" : rough || (result.warnings || []).length ? "caveat" : "neutral"}
        stats={[
          { label: `Test interval for ${target} availability`, value: `≈ ${every}`,
            hint: ci ? optimumInterval(ci, unit) : undefined },
          cautious && { label: "Test interval, lower bound", value: cautious, hint: `${LEVEL_TEXT} one-sided` },
          otherDiffers ? {
            label: result.renewed_at_test ? "If a test doesn't renew it" : "If each test renews it",
            value: `≈ ${other}`, hint: "the other answer",
          } : { label: "MTTF", value: formatWithUnit(result.mttf, unit) },
          result.tests_cost_per_year != null && {
            label: "Tests a year", value: formatCost(result.tests_cost_per_year, currency, { sig: 3 }),
            hint: `${formatPlain(result.tests_per_year, { sig: 3 })} tests`,
          },
        ]}
      >
        {stale && "The inputs changed: Calculate again to update."}
        {!stale && rough && "Below about 90% the approximation is conservative: the true interval can be longer."}
      </ResultSummary>
      <div className="rs-actions">
        {actions}
        {!stale && <CsvButton rows={() => ffiCsvRows(result)} name={name || "Failure finding"} what="test interval" />}
        {!stale && inputs && <StrategyPythonButton kind="failure-finding" inputs={inputs} />}
      </div>
      {!stale && (result.warnings || []).filter((w) => !(otherDiffers && w.startsWith("If ")))
        .map((w) => <Callout tone="warning" key={w}>{w}</Callout>)}

      <ResultDetails
        rows={legacy ? [] : [
          { label: "Each test", value: result.renewed_at_test ? "renews the device" : "leaves a working device as it was" },
          otherDiffers && { label: "MTTF", value: formatWithUnit(result.mttf, unit) },
          result.test_duration > 0 && { label: "Off-line per test", value: formatWithUnit(result.test_duration, unit) },
          sensitivity && { label: `Shortest with each parameter at its ${LEVEL_TEXT} one-sided bound, one at a time`, value: sensitivity },
          { label: "Constant-rate shortcut, 2 × (1 − A) × MTTF", value: formatWithUnit(result.shortcut_interval, unit) },
        ]}
      >
        {legacy ? (
          <p className="text-muted sm mt-1 mb-0">
            A hidden failure (a protective device) stays undetected until the function is demanded or
            checked. Testing every {every} keeps its average unavailability near{" "}
            {formatPercent(1 - result.target_availability)}. Interval = 2 × (1 − availability) × MTTF ={" "}
            2 × {formatNumber(1 - result.target_availability)} × {formatNumber(result.mttf, { sig: 4 })}, the
            standard first-order approximation (saved before the interval came from the model's curve).
          </p>
        ) : (
          <>
            <p className="text-muted sm mt-1 mb-0">
              A hidden failure stays undetected until the device is demanded or tested. The interval is the longest
              that keeps the share of time the device sits failed and unnoticed at{" "}
              {formatTarget(1 - result.target_availability)}, worked out from the model's own curve:{" "}
              {result.renewed_at_test
                ? "with each test renewing the device, that share is 1 − (1/T) ∫ R(t) dt over the interval T."
                : "with a working device left as it was, it builds up until a test finds the failure."}
              {result.test_duration > 0 && " Time off-line for the test counts as unavailable."}
            </p>
            {ci && result.interval_ci_note && <p className="text-muted sm mt-1 mb-0">{result.interval_ci_note}</p>}
            {!ci && result.bound_note && <p className="text-muted sm mt-1 mb-0">{result.bound_note}</p>}
          </>
        )}
      </ResultDetails>
    </>
  );
}
