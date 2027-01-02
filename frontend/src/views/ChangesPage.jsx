import { useCallback, useEffect, useRef, useState } from "react";
import { getWorkspaceChanges } from "../api.js";
import { PERIODS, changeRows, periodQuery } from "../changes.js";
import { formatCount, formatPercent } from "../format.js";
import PageHeader from "../components/ui/PageHeader.jsx";
import SegmentedControl from "../components/ui/SegmentedControl.jsx";
import ResultSummary, { ResultDetails } from "../components/ui/ResultSummary.jsx";
import { ChangeList } from "../components/WhatChanged.jsx";
import Loading from "../components/ui/Loading.jsx";
import LoadFailed from "../components/LoadFailed.jsx";

// What changed in the workspace over a period (#41): the counts as tiles,
// then every change with a link, most important first. What
// can't be compared (nothing stored to compare against) is under Details.
// The period's counts, most important first; the ones with nothing in them are left out (at most four).
function countTiles(counts = {}) {
  const moved = (counts.refits_moved || 0) + (counts.forecasts_moved || 0) + (counts.runs_moved || 0);
  return [
    counts.alerts && { label: "Fleet alerts fired", value: formatCount(counts.alerts) },
    moved && { label: "Answers moved", value: formatCount(moved) },
    counts.rcm_evidence && { label: "RCM decisions with changed evidence", value: formatCount(counts.rcm_evidence) },
    counts.failure_reports && { label: "Failure reports changed", value: formatCount(counts.failure_reports) },
    counts.new && { label: "Items added", value: formatCount(counts.new) },
    counts.changed && { label: "Items changed", value: formatCount(counts.changed) },
  ].filter(Boolean);
}

export default function ChangesPage() {
  const [period, setPeriod] = useState("30");
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const asked = useRef(0); // the last read asked for: an earlier one's answer comes too late to show
  const load = useCallback(() => {
    const mine = ++asked.current;
    setError(null);
    getWorkspaceChanges(periodQuery(period))
      .then((d) => asked.current === mine && setData(d))
      .catch((e) => asked.current === mine && setError(e));
  }, [period]);
  useEffect(() => load(), [load]);

  const rows = changeRows(data, { you: true });
  return (
    <div className="app wc-page">
      <PageHeader
        title="What changed"
        meta="Worked out from what this workspace stores. Nothing is estimated."
      />
      <div className="wc-controls">
        <SegmentedControl options={PERIODS} value={period} onChange={setPeriod} label="Period" />
      </div>
      {error && <LoadFailed what="Couldn't load what changed." error={error} onRetry={load} />}
      {!error && !data && <Loading card />}
      {!error && data && (
        <>
          <ResultSummary stats={countTiles(data.counts)}>
            {countTiles(data.counts).length ? null : `Nothing changed ${data.period?.label || ""}. `}
            {data.period?.note}
          </ResultSummary>
          {rows.length > 0 && (
            <div className="wc-card">
              <ChangeList rows={rows} />
            </div>
          )}
          <ResultDetails summary="What can't be compared">
            <ul className="wc-not-compared text-muted sm">
              {data.not_compared.map((n) => (
                <li key={n.what}>
                  <b>{n.what}.</b> {n.why}
                </li>
              ))}
              <li>
                <b>When an answer counts as moved.</b> A refit’s B10 or MTTF, or a forecast’s expected
                failures, moved by more than {formatPercent(data.thresholds.relative)}; a simulation’s
                availability by more than {data.thresholds.availability_points} percentage points.
              </li>
            </ul>
          </ResultDetails>
        </>
      )}
    </div>
  );
}
