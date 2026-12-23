import { Fragment, useEffect, useRef, useState } from "react";
import { urlAsk } from "../urlAsks.js";
import { capReason } from "../plan.js";
import { copyAsked } from "../calcMemory.js";
import { useCapReached } from "./StorageCap.jsx";
import { useLocation, useNavigate } from "react-router-dom";
import Select from "./Select.jsx";
import { compareRbds, listRbds, saveRbd } from "../api.js";
import { pctAt, pctDigits, pointsAt, pointsText } from "./availabilityPrecision.js";
import { fmtMoney } from "./AvailabilityCosts.jsx";
import { unitInText } from "./unitText.js";
import ScrollCue from "./ui/ScrollCue.jsx";
import { useProTags } from "./ProTag.jsx";
import { formatCount, formatNumber } from "../format.js";
import { pfdText } from "../rbdOwnership.js";
import Callout from "./ui/Callout.jsx";
import Fold from "./ui/Fold.jsx";
import ProPrompt from "./ui/ProPrompt.jsx";
import Reason from "./ui/Reason.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";
import { downtimeSplitRows } from "../rbdCompareSplit.js";
import { lessWords, thisLessOther } from "../rbdCompareSides.js";
import RbdCompareOutput from "./RbdCompareOutput.jsx";
import RbdPfdCompare from "./RbdPfdCompare.jsx";

// "Compare with…" on a repairable diagram's availability results (#104): pick
// another saved repairable diagram — typically a copy of this one with one
// change, or the saved version of what's being edited — and see how much more
// (or less) available it is, with a confidence interval. Both designs are
// simulated with common random numbers, so blocks with the same id share their
// failures and repairs and the interval reflects the design change, not chance.
//
// Since #321 the difference is exact (``method: "exact"``, no interval) where
// both designs have exact values over the window, and simulated only where
// they don't.
//
// Each compared quantity is one entry of QUANTITIES, read from
// ``result.differences[key]``: availability, and cost (#99) when both designs
// are priced — what owning each for the window costs, purchases included. ``digits`` sizes the rounding to the interval, ``value`` formats
// a design's figure, ``diff`` a signed difference.
const signed = (v, f) => (v == null || !Number.isFinite(v) ? "—" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${f(Math.abs(v))}`);
const QUANTITIES = [
  {
    key: "availability",
    label: "Availability",
    longRun: "Long-run availability",
    window: "Over the window",
    diffUnit: ", points",
    designValue: (d) => d.steady_state_availability,
    windowValue: (d) => d.window_availability,
    digits: (spread) => pctDigits(spread),
    value: (v, d) => pctAt(v, d),
    exactValue: (v, d) => pctAt(v, Math.max(d, 3)),
    diff: (v, d) => pointsAt(v, d),
    exactDiff: (v, d) => pointsAt(v, Math.max(d, 3)),
  },
  {
    key: "cost",
    label: "Cost",
    longRun: "Running cost per unit time",
    window: "Owning it for the window",
    designValue: (d) => d.cost_rate,
    windowValue: (d) => d.window_cost,
    digits: () => 0,
    value: (v) => fmtMoney(v),
    exactValue: (v) => fmtMoney(v),
    diff: (v) => signed(v, fmtMoney),
    exactDiff: (v) => signed(v, fmtMoney),
  },
];

// Design A: whatever is in the builder, saved or not.
const THIS = "This diagram";

// Safety functions side by side: the figures the diagram's own page leads with, a row each, so both designs and
// the difference are in sight on a phone too.
function SafetyTable({ designs, nameA, nameB, unit }) {
  const a = designs.a.safety;
  const b = designs.b.safety;
  const num = (v) => (v == null ? "—" : formatNumber(v));
  const pfd = (v) => (v == null ? "—" : pfdText(v));
  const less = (x, y, text = (v) => formatNumber(v)) => (x == null || y == null ? "—" : signed(x - y, text));
  const rrf = (s) => (s?.pfd_avg > 0 ? 1 / s.pfd_avg : null);
  const sil = (s) => (!s ? "—" : s.sil ? `SIL ${s.sil}` : "No SIL");
  const peak = (s) => (s?.peak_pfd ? (
    <>{pfdText(s.peak_pfd.value)}<span className="text-muted sm cell-range">at {formatNumber(s.peak_pfd.t, { sig: 5 })}{unit ? ` ${unitInText(unit)}` : ""}</span></>
  ) : "—");
  const rows = [
    ["PFDavg", pfd(a?.pfd_avg), pfd(b?.pfd_avg), less(a?.pfd_avg, b?.pfd_avg, pfdText)],
    ["SIL", sil(a), sil(b), ""],
    ["Risk reduction (RRF)", num(rrf(a)), num(rrf(b)), less(rrf(a), rrf(b))],
    ...(a?.peak_pfd || b?.peak_pfd ? [["Peak PFD", peak(a), peak(b), less(a?.peak_pfd?.value, b?.peak_pfd?.value, pfdText)]] : []),
  ];
  return (
    <>
    <RbdPfdCompare designs={designs} />
    <ScrollCue className="rbd-avail-imp-scroll" arrows arrowLabel="Scroll the comparison">
      <table className="table table-numbers">
        <thead>
          <tr>
            <th>Design</th>
            {[["A", nameA], ["B", nameB]].map(([tag, name]) => (
              <th key={tag} className="wrap-anywhere"><span className="rbd-compare-tag">{tag}</span>{name}</th>
            ))}
            <th className="wrap-anywhere">{lessWords(nameA, nameB)}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([name, x, y, diff]) => (
            <tr key={name}>
              <th scope="row">{name}{name === "Peak PFD" && <ColumnTip about="Peak PFD">The highest it gets between tests, just before one</ColumnTip>}</th>
              <td>{x}</td><td>{y}</td><td>{diff}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </ScrollCue>
    </>
  );
}

// ``tMax`` is the window the Calculator used (null: the long run, when the
// comparison picks its own simulated window); ``windowLabel`` names it ("1 year").
export default function AvailabilityCompare({ graph, rbdId, result: availability, tMax = null, windowLabel = null }) {
  const [rbds, setRbds] = useState(null); // saved repairable diagrams
  // A copy made by "Duplicate and change one thing" (#290) opens with the
  // diagram it was copied from ready to compare.
  const location = useLocation();
  const navigate = useNavigate();
  // ?compare=<rbd id> (urlAsks.js): that diagram picked and compared once the answer is in.
  const asked = useRef(urlAsk("compare"));
  const [otherId, setOtherId] = useState(location.state?.compareWith || asked.current || "");
  const [copying, setCopying] = useState(false);
  const full = capReason("rbds", useCapReached("rbds")) || null; // no room for a copy: greyed, with why
  const [phase, setPhase] = useState("idle"); // idle | running
  const [comparison, setComparison] = useState(null);
  const [error, setError] = useState(null);
  const [refused, setRefused] = useState(false);
  const needsPro = useProTags() || refused; // said before a diagram is picked, not after

  useEffect(() => {
    let live = true;
    listRbds()
      .then((r) => live && setRbds((r.rbds || []).filter((d) => d.repairable)))
      .catch(() => live && setRbds([]));
    return () => { live = false; };
  }, []);

  // A new availability run (the diagram or the window changed) makes an old comparison stale.
  useEffect(() => {
    setComparison(null);
    setError(null);
  }, [availability, tMax]);

  const options = (rbds || []).map((d) => ({
    value: d.id,
    label: d.id === rbdId ? `${d.name} (saved version)` : d.name,
    hint: d.is_sample ? "sample" : undefined,
  }));
  const other = (rbds || []).find((d) => d.id === otherId);

  const run = async () => {
    if (!otherId) return;
    setPhase("running");
    setError(null);
    setRefused(false);
    try {
      const nameB = other?.id === rbdId ? `${other.name} (saved version)` : other?.name;
      setComparison(thisLessOther(await compareRbds(graph, otherId, { name: THIS, otherName: nameB, tMax,
        periods: availability?.contract?.output?.n_simulations })));
    } catch (err) {
      setComparison(null);
      if (err.status === 402 && err.code === "pro_required") setRefused(true);
      else setError(err.message);
    }
    setPhase("idle");
  };

  useEffect(() => {
    if (!asked.current || !availability || !rbds || phase !== "idle") return;
    const there = rbds.some((d) => d.id === asked.current);
    asked.current = null;
    if (there) run();
  }, [availability, rbds]); // eslint-disable-line react-hooks/exhaustive-deps

  // Save this diagram as it is now under "<name> (copy)" and open the copy,
  // to change one thing in it and compare it with this one.
  const duplicate = async () => {
    if (!rbdId || copying) return;
    setCopying(true);
    setError(null);
    try {
      const name = (rbds || []).find((d) => d.id === rbdId)?.name || "Diagram";
      const saved = await saveRbd(`${name.replace(/\s*\(sample\)\s*$/i, "")} (copy)`, graph, null, null);
      copyAsked(`rbd:${rbdId}`, `rbd:${saved.id}`);
      navigate(`/systems/b/${saved.id}`, { state: { compareWith: rbdId } });
    } catch (err) {
      setError(err.message);
      setCopying(false);
    }
  };

  const u = graph.unit ? ` ${unitInText(graph.unit)}` : "";
  const c = comparison;
  const nameA = c?.designs?.a?.name || THIS;
  const nameB = c?.designs?.b?.name || "the other diagram";
  // The window in words: the Calculator's ("the first 1 year") when it was
  // compared over it, else the length simulated.
  const sameAsCalc = c && tMax != null && Math.abs(c.t_simulation - tMax) <= 1e-9 * tMax;
  // Two safety functions are compared on their PFDavg; the availability and downtime it comes from fold away under it.
  const bothSafety = !!(c?.designs.a.safety && c.designs.b.safety);
  const Rest = bothSafety ? Fold : Fragment;
  const windowText = c ? (sameAsCalc && windowLabel ? `the first ${windowLabel}` : `the first ${formatNumber(c.t_simulation, { sig: 5 })}${u}`) : "";

  return (
    <div className="rbd-compare">
      <div className="ds-section-h">Compare with…</div>
      {needsPro ? (
        <ProPrompt role={refused ? "status" : null}>
          Comparing designs is part of Pro. It works out how much more or less available another saved diagram is than this one.
        </ProPrompt>
      ) : (
      <div className="rbd-compare-bar cluster">
        <Select
          value={otherId}
          onChange={(v) => { setOtherId(v); setComparison(null); }}
          options={options}
          placeholder={rbds == null ? "Loading diagrams…" : options.length ? "Choose a saved repairable diagram…" : "No saved repairable diagrams"}
          disabled={!options.length}
          title="Another saved repairable diagram to compare this one with"
        />
        <button type="button" onClick={run} disabled={!otherId || phase === "running"}>
          {phase === "running" ? "Comparing…" : "Compare"}
        </button>
        {!otherId && options.length > 0 && <Reason>Choose the diagram to compare with first</Reason>}
      </div>
      )}
      {!c && !error && (
        <p className="text-muted m-0">
          {!needsPro && <>
            Compare this diagram with a copy that has one change — {graph.safety_function ? "a longer proof-test interval, another valve, a rate from your own tests" : "a faster repair, a spare"}.
            The difference is exact where both designs allow it; otherwise blocks with the same id are
            simulated with the same random numbers, so the interval measures the change itself.{" "}
          </>}
          <button
            type="button"
            className="link"
            onClick={duplicate}
            disabled={!rbdId || copying || !!full}
            title={rbdId ? "Save a copy of this diagram as it is now and open it" : undefined}
          >
            {copying ? "Duplicating…" : "Duplicate and change one thing →"}
          </button>
          {(!rbdId || full) && <> <Reason>{rbdId ? full : "Save this diagram first"}</Reason></>}
        </p>
      )}
      {error && <Callout tone="danger">{error}</Callout>}
      {c?.cost_note && <p className="text-muted m-0">{c.cost_note}</p>}

      {c && (c.designs.a.safety || c.designs.b.safety) && <SafetyTable designs={c.designs} nameA={nameA} nameB={nameB} unit={graph.unit} />}
      {c && <Rest {...(bothSafety ? { title: "Availability and downtime" } : {})}>
      <RbdCompareOutput comparison={c} nameA={nameA} nameB={nameB} unit={graph.unit} windowText={windowText} />
      <DowntimeSplitTable comparison={c} nameA={nameA} nameB={nameB} unit={graph.unit} />
      {QUANTITIES.filter((q) => c.differences?.[q.key]).map((q) => {
        const diff = c.differences[q.key];
        const d = q.digits(diff.half_width || diff.tolerance);
        const a = c.designs.a;
        const b = c.designs.b;
        // Long-run values only where they were worked out: a diagram with no
        // exact route (a cold standby with a crew limit, say) has none, and
        // the column then goes rather than showing "—".
        const longRunA = q.designValue(a);
        const longRunB = q.designValue(b);
        const longRun = longRunA != null || longRunB != null;
        const longRunBoth = longRunA != null && longRunB != null;
        // With capacities the output table comes first: say what this one counts.
        const longRunLabel = c.output && q.key === "availability" ? "Long-run availability, any output" : q.longRun;
        return (
          <div className="stack" key={q.key}>
            <ScrollCue className="rbd-avail-imp-scroll" arrows arrowLabel="Scroll the comparison">
              <table className="table table-numbers">
                <thead>
                  <tr>
                    <th>Design</th>
                    {longRun && <th>{longRunLabel} <ColumnTip about={longRunLabel}>Exact long-run (steady-state) value</ColumnTip></th>}
                    <th>
                      {q.key === "cost" ? `Owning it for ${windowText}` : `Over ${windowText}`}
                    <ColumnTip about={q.key === "cost" ? `Owning it for ${windowText}` : `Over ${windowText}`}>{`${diff.method === "exact" ? "Exact" : "Simulated"} mean over ${windowText} from new`}</ColumnTip></th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td className="rbd-compare-name"><span className="rbd-compare-tag">A</span>{nameA}</td>
                    {longRun && <td>{q.exactValue(longRunA, d)}</td>}
                    <td>{q.value(q.windowValue(a), d)}</td>
                  </tr>
                  <tr>
                    <td className="rbd-compare-name"><span className="rbd-compare-tag">B</span>{nameB}</td>
                    {longRun && <td>{q.exactValue(longRunB, d)}</td>}
                    <td>{q.value(q.windowValue(b), d)}</td>
                  </tr>
                  <tr className="rbd-compare-diff">
                    <td className="rbd-compare-name">{lessWords(nameA, nameB)}{q.diffUnit}</td>
                    {longRun && <td>{q.exactDiff(diff.exact, d)}</td>}
                    <td>
                      {q.diff(diff.estimate, d)}
                      {diff.method !== "exact" && (
                        <> <span className="text-muted sm">({q.diff(diff.lower, d)} to {q.diff(diff.upper, d)})</span></>
                      )}
                    </td>
                  </tr>
                </tbody>
              </table>
            </ScrollCue>
            {q.key === "cost" ? (
              <p className="text-muted m-0">
                Owning each design for {windowText} from new: its purchase prices
                {diff.acquisition ? ` (${signed(diff.acquisition, fmtMoney)} for ${nameA})` : ""} plus its running
                costs{diff.method === "exact"
                  ? ", exact"
                  : `, from the same paired simulations as the availability${c.common_random_numbers ? " (common random numbers)" : ""}`}.
                {longRun
                  ? " The running cost per unit time is the long-run rate, exact where RePyability has it. "
                  : ""}
                Costs aren&rsquo;t discounted.
              </p>
            ) : diff.method === "exact" ? (
              <p className="text-muted m-0">
                Exact: RePyability works out both designs&rsquo; expected availability over {windowText} from new,
                so the difference has no simulation noise and nothing is simulated.
                {longRunBoth ? " The long-run values are exact too." : ` ${longRun ? "One design has" : "Neither design has"} an exact long-run value.`}
              </p>
            ) : (
            <p className="text-muted m-0">
              {formatCount(c.n_simulations)} simulations of each design over {windowText}
              {c.common_random_numbers
                ? `, with common random numbers (${c.shared_blocks} block${c.shared_blocks === 1 ? "" : "s"} paired by id)`
                : ", run independently (a block's model can't be replayed for common random numbers)"}
              .{" "}
              {diff.reached
                ? `The difference is pinned to within ±${pointsText(diff.tolerance)} points.`
                : "The precision target wasn't reached within the time budget; the interval shows the precision achieved."}
              {c.horizon_shortened && " The window was shortened to keep the simulation quick."}
              {longRunBoth ? " The long-run values are exact and don't depend on the simulation." : longRunWords(longRun)}
            </p>
            )}
          </div>
        );
      })}
      </Rest>}
    </div>
  );
}

// Why a long-run column is missing or part-filled: no exact long-run value.
const longRunWords = (some) => (some
  ? " A design with no exact long-run value (a cold standby with limited crews, say) shows “—” there; its figures are the simulated ones over the window."
  : " There are no long-run values: neither design has an exact route to them (a cold standby with limited crews, say), so every figure here is simulated over the window.");

// Each design's long-run downtime split (MNE-AVL-01): unplanned (failures) and planned
// (maintenance and test time), each a share of the time with its hours a year, exact.
function DowntimeSplitTable({ comparison, nameA, nameB, unit }) {
  const rows = downtimeSplitRows(comparison, unit);
  if (!rows) return null;
  return (
    <div className="stack">
      <ScrollCue className="rbd-avail-imp-scroll" arrows arrowLabel="Scroll the comparison">
        <table className="table table-numbers">
          <thead>
            <tr>
              <th>Design</th>
              <th>Unplanned downtime <ColumnTip about="Unplanned downtime">Long-run share of the time the system is down from failures{rows.yearly ? ", and its time a year" : ""}</ColumnTip></th>
              <th>Planned downtime <ColumnTip about="Planned downtime">Long-run share of the time the system is down for maintenance and test work{rows.yearly ? ", and its time a year" : ""}</ColumnTip></th>
              <th>Total downtime</th>
            </tr>
          </thead>
          <tbody>
            {[["A", nameA, rows.a], ["B", nameB, rows.b]].map(([tag, name, r]) => (
              <tr key={tag}>
                <td className="rbd-compare-name"><span className="rbd-compare-tag">{tag}</span>{name}</td>
                <td>{r.unplanned}</td>
                <td>{r.planned}</td>
                <td>{r.total}</td>
              </tr>
            ))}
            <tr className="rbd-compare-diff">
              <td className="rbd-compare-name">{lessWords(nameA, nameB)}</td>
              <td>{rows.diff.unplanned}</td>
              <td>{rows.diff.planned}</td>
              <td>{rows.diff.total}</td>
            </tr>
          </tbody>
        </table>
      </ScrollCue>
      <p className="text-muted m-0">
        Planned vs unplanned, exact in the long run: downtime is unplanned when the system would still be down with every
        block in planned work counted as up, planned otherwise.
      </p>
    </div>
  );
}
