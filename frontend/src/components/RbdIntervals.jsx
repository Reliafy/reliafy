import { useMemo, useRef, useState } from "react";
import { analyzeRbd, getRbdJob, optimiseIntervals } from "../api.js";
import { waitForJob } from "../jobPolling.js";
import { graphSignature } from "./RbdValidation.jsx";
import { fmtMoney } from "./AvailabilityCosts.jsx";
import { workspaceCurrency } from "../money.js";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import Chip from "./ui/Chip.jsx";
import PercentField from "./PercentField.jsx";
import { readPercents } from "../percentForms.js";
import { intervalBasis } from "../rbdMaintenancePlan.js";
import { applyIntervals, drawnApart, maintainedBlocks, savedOn, setElsewhere, unfinishedAge, unitCount, unitsRunning, unplannedBlocks, withPlannedJobs } from "../rbdIntervals.js";
import "./RbdIntervals.css";
import ScrollCue from "./ui/ScrollCue.jsx";
import ProTag from "./ProTag.jsx";
import { Checkbox, Select, TextInput } from "./ui/Controls.jsx";
import { formatCount, formatDecimals, formatNumber, formatPercentDecimals, roundSig } from "../format.js";
import Callout from "./ui/Callout.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import ProPrompt from "./ui/ProPrompt.jsx";

import Card from "./ui/Card.jsx";
// Maintenance and proof-test intervals chosen together (#172, #228), on the
// Design tab of a repairable diagram: RePyability's
// optimal_replacement_intervals / optimal_inspection_intervals, scored by the
// exact long-run values (free). Proof tests choose from a calendar and may be
// staggered (the first tests' times chosen too), with the best plan with every
// test at once beside it, so the effect on the PFDavg and cost shows. With
// fewer repair crews than jobs the intervals are chosen as if no repair waits;
// "Simulate with your crews" runs the availability simulation (Pro, or a free
// quick estimate) of the diagram with the plan on it, to show what the
// waiting costs. "Apply to diagram" writes the intervals on the blocks,
// unsaved, as the cheapest design does. Chips pick which blocks' intervals
// are chosen (#257; the rest are kept as drawn), and a block whose tests miss
// some failures (coverage below 1, #323) is chosen among the intervals that
// divide its full test's, with what its untested fraction costs said.

const UNITS_PER_YEAR = { hour: 8760, hours: 8760, h: 8760, day: 365, days: 365, week: 365 / 7, weeks: 365 / 7,
  month: 12, months: 12, year: 1, years: 1 };
const MONTHS = [1, 3, 6, 12, 24, 36, 48];

const pct = (v) => (v == null || !Number.isFinite(v) ? "—" : formatPercentDecimals(v, { decimals: 4 }));
const sci = (v) => (v == null || !Number.isFinite(v) ? "—" : v >= 0.01 ? formatDecimals(v, { min: 4, max: 4 }) : v.toExponential(2));
const per = (unit) => (unit ? ` /${unit.toLowerCase().replace(/s$/, "")}` : " per unit time");

// The default proof-test calendar in the diagram's unit (as the backend's).
function calendar(unit) {
  const perYear = UNITS_PER_YEAR[String(unit || "").trim().toLowerCase()];
  return perYear ? MONTHS.map((m) => roundSig((m * perYear) / 12, 6)) : null;
}

const names = (blocks) => blocks.map((n) => n.data?.label || n.id).join(", ");

// A test coverage below 1, or null.
const partialCoverage = (n) => {
  const c = n.data?.inspection?.coverage;
  return c !== undefined && c !== null && c !== "" && Number(c) < 1 ? Number(c) : null;
};

// The job's answer, or null once another run has started. A failed job stops
// the polling and its error is shown.
const poll = (jobId, live, ticket) => waitForJob(() => getRbdJob(jobId), { isLive: () => live.current === ticket });

// A block's interval in its task's own unit: running hours for a task counted in them (#365).
function Interval({ row, unit, schedule, basis = row.basis }) {
  if (row.never) return <>never (run to failure)</>;
  const u = basis === "operating" ? ` running ${unit ? unit.toLowerCase() : "time"}` : unit ? ` ${unit.toLowerCase()}` : "";
  return (
    <>
      {formatNumber(row.interval, { sig: 4 })}{u}
      {schedule === "proof_test" && row.offset ? <div className="text-muted xs">first at {formatNumber(row.offset, { sig: 4 })}{u}</div> : null}
    </>
  );
}

// The planned job of each block that has none: its time and cost are all the choice needs, so nobody
// has to type an age to be told one.
function PlannedJobs({ blocks, jobs, onChange, unit }) {
  const set = (id, key) => (v) => onChange({ ...jobs, [id]: { ...jobs[id], [key]: v } });
  const time = unit ? unit.toLowerCase() : null;
  return (
    <div className="rbd-intervals-blocks">
      <span className="rbd-intervals-blocks-label" id="rbd-intervals-jobs">Blocks with no planned work</span>
      <p className="text-muted sm m-0">
        Fill in what replacing a block before it fails would take and cost, and its age is chosen. A row left blank runs to
        failure.
      </p>
      <ScrollCue className="rbd-avail-imp-scroll">
        <table className="table" aria-labelledby="rbd-intervals-jobs">
          <thead><tr><th scope="col">Block</th><th scope="col">Planned job takes</th><th scope="col">Planned job costs</th></tr></thead>
          <tbody>
            {blocks.map((n) => {
              const name = n.data?.label || n.id;
              return (
                <tr key={n.id}>
                  <td>
                    {name}{unitCount(n) > 1 && <div className="text-muted xs">each of its {unitCount(n)} units</div>}
                    {unfinishedAge(n.data) && <div className="text-muted xs">set to Replace at age, no figures yet</div>}
                  </td>
                  <td><QuantityInput label={`What replacing ${name} takes`} unit={time} min="0" chars={6}
                                     value={jobs[n.id]?.duration ?? ""} onChange={set(n.id, "duration")} /></td>
                  <td><QuantityInput label={`What replacing ${name} costs`} unit={workspaceCurrency()} min="0" chars={6}
                                     value={jobs[n.id]?.cost ?? ""} onChange={set(n.id, "cost")} /></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </ScrollCue>
    </div>
  );
}

export default function RbdIntervals({ graph: drawn, onApply, onView }) {
  const [jobs, setJobs] = useState({}); // {id: {duration, cost}}, for the blocks with no planned work
  const unplanned = useMemo(() => unplannedBlocks(drawn), [drawn]);
  const { graph, ids: starting } = useMemo(() => withPlannedJobs(drawn, jobs), [drawn, jobs]);
  const found = useMemo(() => maintainedBlocks(drawn), [drawn]);
  const kinds = ["proof_test", "replacement"].filter((k) => found[k].length || (k === "replacement" && unplanned.length));
  const safety = !!graph.safety_function;
  const [schedule, setSchedule] = useState(null);
  const kind = schedule && kinds.includes(schedule) ? schedule : kinds[0];
  const [target, setTarget] = useState(safety ? (graph.target_sil ? "sil" : "pfd") : "cost"); // cost | availability | pfd | sil | budget
  const [value, setValue] = useState(safety ? (graph.target_sil ? String(graph.target_sil) : "0.001") : "");
  const [allowedText, setAllowedText] = useState("");
  const [stagger, setStagger] = useState(true);
  const [phase, setPhase] = useState("idle");
  const [error, setError] = useState(null);
  const [job, setJob] = useState(null);
  const [run, setRun] = useState(null); // {result, sig}
  const [crewSim, setCrewSim] = useState(null); // {state, result?, message?, quick?}
  const [applied, setApplied] = useState(null); // {prev, sig}
  const [unticked, setUnticked] = useState(() => new Set()); // blocks kept as drawn (#257)
  const live = useRef(0);
  const sig = graphSignature(graph);
  const unit = graph.unit || "";
  const cal = calendar(unit);
  const candidates = kind ? found[kind] : [];
  const picked = candidates.filter((n) => !unticked.has(n.id));
  const started = kind === "replacement" ? starting : [];
  const tested = (kind === "proof_test" ? picked : found.proof_test).reduce((n, b) => n + unitCount(b), 0);
  const toggle = (id) => setUnticked((prev) => {
    const next = new Set(prev);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });

  if (!kinds.length) {
    return (
      <div className="rbd-design rbd-intervals stack">
        <div className="ds-section-h">Maintenance and proof-test intervals</div>
        <p className="text-muted m-0">
          Give blocks <b>age replacement</b> or <b>proof tests</b> (double-click a block on the Builder tab → Cost
          &amp; maintenance) to choose their intervals together here — the cheapest, or the cheapest that keeps the
          availability (or a safety function's PFDavg) on target.
        </p>
      </div>
    );
  }

  // A minimum availability is a percentage (99.9), sent as a fraction.
  const availPct = readPercents("rbdIntervals", { availability: value });
  const targetBody = () => {
    const v = value === "" ? null : Number(value);
    if (target === "availability") return { minAvailability: availPct.fractions.availability };
    if (target === "pfd") return { maxPfd: v };
    if (target === "sil") return { targetSil: v };
    if (target === "budget") return { maxCostRate: v };
    return {};
  };

  const choose = async () => {
    const ticket = ++live.current;
    setPhase("working");
    setError(null);
    setJob(null);
    setCrewSim(null);
    try {
      const allowed = allowedText.trim()
        ? allowedText.split(/[\s,;]+/).filter(Boolean).map(Number)
        : null;
      let res = await optimiseIntervals({
        graph: kind === "replacement" ? graph : drawn,
        schedule: kind,
        blocks: picked.length < candidates.length ? [...picked.map((n) => n.id), ...started] : null,
        ...targetBody(),
        allowed: kind === "proof_test" ? allowed : null,
        stagger: kind === "proof_test" && stagger && tested > 1,
        assumeUnlimitedCrews: true,
      });
      if (live.current !== ticket) return;
      if (res.job) {
        setJob(res.job);
        res = await poll(res.job.job_id, live, ticket);
        if (res == null) return;
        setJob(null);
      }
      setRun({ result: res, sig });
    } catch (e) {
      if (live.current !== ticket) return;
      setJob(null);
      setRun(null);
      setError(e.message);
    } finally {
      if (live.current === ticket) setPhase("idle");
    }
  };

  const result = run?.result;
  const fixedRows = result?.fixed || [];
  const untested = result?.untested || [];
  const appliedCurrent = applied && applied.sig === sig;
  const stale = run != null && run.sig !== sig && !appliedCurrent;
  const rows = result?.blocks || [];
  const elsewhere = setElsewhere(rows);
  const apart = drawnApart(rows);
  const canWrite = result?.changed && rows.some((r) => r.changed && !r.inside);
  const crews = result?.crews;
  const together = result?.together;

  const apply = () => {
    const prev = { nodes: drawn.nodes, edges: drawn.edges };
    // A block whose row was left blank stays as it was drawn, its unfinished task too.
    const was = Object.fromEntries(drawn.nodes.map((n) => [n.id, n]));
    const kept = new Set(unplanned.filter((n) => !starting.includes(n.id)).map((n) => n.id));
    const written = applyIntervals(graph, rows);
    const next = { ...written, nodes: written.nodes.map((n) => (kept.has(n.id) ? was[n.id] : n)) };
    onApply(next);
    setApplied({ prev, jobs, sig: graphSignature(next) });
    setJobs({}); // on the blocks now
  };
  const undo = () => {
    onApply(applied.prev);
    setJobs(applied.jobs);
    setApplied(null);
  };

  // The plan simulated with the diagram's own crews: what the waiting costs.
  const simulateCrews = async (quick = false) => {
    const ticket = ++live.current;
    setCrewSim({ state: "running" });
    try {
      let res;
      try {
        res = await analyzeRbd(applyIntervals(graph, rows), null, {}, null, quick ? { quick: true } : { simulate: true });
      } catch (e) {
        if (e.status === 402) {
          setCrewSim({ state: "pro", quick: e.data?.quick || null });
          return;
        }
        if (e.status === 429) {
          setCrewSim({ state: "error", message: e.message });
          return;
        }
        throw e;
      }
      if (live.current !== ticket) return;
      if (res.job) {
        setCrewSim({ state: "running", job: res.job });
        res = await poll(res.job.job_id, live, ticket);
        if (res == null) return;
      }
      if (!res.has_simulation) {
        const status = res.simulation_status || {};
        setCrewSim({ state: "pro", quick: status.quick || null });
        return;
      }
      setCrewSim({ state: "done", result: res });
    } catch (e) {
      if (live.current === ticket) setCrewSim({ state: "error", message: e.message });
    }
  };

  const sim = crewSim?.state === "done" ? crewSim.result : null;
  const simFig = sim && {
    availability: sim.precision?.window_availability,
    lower: sim.precision?.lower,
    upper: sim.precision?.upper,
    pfd: sim.safety?.pfd_avg,
    sil: sim.safety?.sil,
    cost: sim.costs?.cost_rate,
  };
  const showTogether = together && kind === "proof_test";
  const perYear = UNITS_PER_YEAR[String(unit).trim().toLowerCase()];
  // Nothing drawn has an age: as drawn is run to failure, one column.
  const bare = rows.length > 0 && rows.every((r) => r.never_now) && !fixedRows.length;
  const cols = [
    ...(result?.run_to_failure ? [{ key: "never", label: "Run to failure", fig: result.run_to_failure }] : []),
    ...(bare ? [] : [{ key: "now", label: "As drawn", fig: result?.current }]),
    ...(showTogether ? [{ key: "together", label: "Best, tests together", fig: together.met ? together : null }] : []),
    { key: "plan", label: result?.stagger ? "Best, staggered" : "Chosen", fig: result?.plan },
  ];
  const waits = crews?.waits;

  return (
    <div className="rbd-design rbd-intervals stack">
      <div className="ds-section-h">Maintenance and proof-test intervals</div>
      <p className="text-muted mt-0">
        Every block's interval chosen together. Each depends on how the block wears out, what its failures cost and
        whether another block covers for it. Plans are compared by the diagram's long-run cost and
        availability{safety ? " (PFDavg, with its common-cause groups)" : ""}, calculated rather than simulated.
      </p>

      {kinds.length > 1 && (
        <SegmentedControl
          label="Intervals"
          value={kind}
          onChange={setSchedule}
          options={[
            { value: "proof_test", label: "Proof tests" },
            { value: "replacement", label: "Replacement ages" },
          ]}
        />
      )}

      {candidates.length > 1 && (
        <div className="rbd-intervals-blocks">
          <span className="rbd-intervals-blocks-label" id="rbd-intervals-blocks">Blocks to choose for</span>
          <div className="chip-row" role="group" aria-labelledby="rbd-intervals-blocks">
            {candidates.map((n) => {
              const on = !unticked.has(n.id);
              const cov = partialCoverage(n);
              return (
                <Chip key={n.id} tone={on ? "accent" : "neutral"} onClick={() => toggle(n.id)} aria-pressed={on}
                      title={on ? "Chosen: click to keep its interval as drawn" : "Kept as drawn: click to choose it"}>
                  {on ? "✓ " : ""}{n.data?.label || n.id}{unitCount(n) > 1 ? ` · ${unitCount(n)} units` : ""}{cov != null ? ` · finds ${Math.round(cov * 100)}%` : ""}
                </Chip>
              );
            })}
          </div>
        </div>
      )}

      {kind === "replacement" && unplanned.length > 0 && (
        <PlannedJobs blocks={unplanned} jobs={jobs} onChange={setJobs} unit={unit} />
      )}

      <div className="param-fields rbd-cheapest-inputs">
        <Field label="Choose for" size="compact">
          <Select value={target} onChange={(e) => {
            const t = e.target.value;
            setTarget(t);
            setValue(t === "pfd" ? "0.001" : t === "sil" ? String(graph.target_sil || 2) : t === "availability" ? "99.9" : "");
          }}>
            <option value="cost">Lowest cost</option>
            <option value="availability">Lowest cost, availability at least</option>
            {safety && <option value="pfd">Lowest cost, PFDavg at most</option>}
            {safety && <option value="sil">Lowest cost, reaching SIL</option>}
            <option value="budget">Most available within a cost rate</option>
          </Select>
        </Field>
        {target === "availability" && (
          <PercentField size="compact" label="Minimum availability" value={value}
            onChange={setValue} check={availPct.checks.availability} hint="e.g. 99.9" />
        )}
        {target !== "cost" && target !== "availability" && (
          <Field label={{ availability: "Minimum availability", pfd: "Maximum PFDavg", sil: "Target SIL", budget: "Maximum cost rate" }[target]}
                 help={{ availability: "% (e.g. 99.9)", pfd: "e.g. 0.001", sil: "PFDavg below the band's top", budget: `${per(unit).trim()}` }[target]}
                 size="compact">
            {target === "sil" ? (
              <Select value={value} onChange={(e) => setValue(e.target.value)}>
                {[1, 2, 3, 4].map((s) => <option key={s} value={String(s)}>SIL {s}</option>)}
              </Select>
            ) : (
              <TextInput type="number" inputMode="decimal" step="any" min="0" value={value} onChange={(e) => setValue(e.target.value)} />
            )}
          </Field>
        )}
        {kind === "proof_test" && (
          <Field label="Intervals to choose from" className="rbd-intervals-allowed" size="compact"
                 title="The test intervals each block chooses from, separated by commas."
                 help={<>{cal ? `${unit || "time"} · blank: ${cal.map((v) => formatNumber(v, { sig: 4 })).join(", ")} and each block's own` : unit || "time"}
                   {found.proof_test.some((n) => intervalBasis(n.data) === "operating")
                     ? " · a test counted in running hours reads these as running hours (blank: the same calendar at its Runs share)" : ""}</>}>
            <TextInput type="text" value={allowedText} onChange={(e) => setAllowedText(e.target.value)}
                       placeholder={cal ? "monthly … four-yearly" : "e.g. 100, 250, 500"} />
          </Field>
        )}
      </div>
      {kind === "proof_test" && tested > 1 && (
        <Checkbox className="rbd-intervals-check" checked={stagger} onChange={(e) => setStagger(e.target.checked)}
                  label={<span>
                    Stagger the tests — choose when each block is first tested too, so redundant channels are tested apart
                    and a common-cause failure is found sooner
                  </span>} />
      )}
      <div className="rbd-calc-actions">
        <button type="button" onClick={choose}
                disabled={phase === "working" || picked.length + started.length === 0 || (target !== "cost" && value === "") || (target === "availability" && !availPct.ready) || (kind === "proof_test" && !cal && !allowedText.trim() && tested > 1)}>
          {phase === "working" ? "Choosing…" : "Choose intervals"}
        </button>
        <span className="text-muted">
          {picked.length + started.length === 0
            ? (candidates.length ? "Tick at least one block." : "Fill in a planned job for at least one block.")
            : picked.length + started.length === 1
            ? names([...picked, ...unplanned.filter((n) => started.includes(n.id))])
            : `${picked.length + started.length} blocks${picked.length < candidates.length ? "; the others drawn with an interval keep it" : ""}`}
        </span>
      </div>
      {job && (
        <p className="rbd-job-status text-muted sm" role="status" aria-live="polite">
          {job.status === "running" ? "Searching the intervals…" : job.queue_position > 0 ? `Queued — ${job.queue_position} ahead of you…` : "Queued — you're next…"}
        </p>
      )}
      {error && <Callout tone="danger">{error}</Callout>}

      {result && result.status === "ok" && (
        <div className={"rbd-cheapest-result" + (stale ? " stale" : "")}>
          {stale && <p className="text-muted">The diagram changed since these intervals were chosen — choose them again.</p>}
          <p className={`rbd-compare-verdict ${result.changed ? "b_higher" : ""}`}>
            {!result.changed
              ? <>Chosen intervals: as drawn{result.current?.cost_rate != null && <> · running cost <b>{fmtMoney(result.current.cost_rate)}</b>{per(unit)}</>}.</>
              : <>
                  {result.plan.cost_rate != null && result.current?.cost_rate != null && (
                    <>Running cost {fmtMoney(result.current.cost_rate)} → <b>{fmtMoney(result.plan.cost_rate)}</b>{per(unit)}</>
                  )}
                  {safety && result.plan.pfd_avg != null && (
                    <>; PFDavg {sci(result.current?.pfd_avg)} → <b>{sci(result.plan.pfd_avg)}</b> (SIL {result.plan.sil ?? "—"})</>
                  )}
                  {!safety && result.plan.availability != null && (
                    <>; availability {pct(result.current?.availability)} → <b>{pct(result.plan.availability)}</b></>
                  )}
                  .
                </>}
            {showTogether && together.met && together.cost_rate > 0 && result.plan.cost_rate != null && (
              <> Every test at once: running cost {fmtMoney(together.cost_rate)}{per(unit)}.</>
            )}
            {showTogether && !together.met && <> Every test at once: no intervals meet the target.</>}
            {untested.map((u) => (
              <span key={u.id}>
                {" "}The {Math.round((1 - u.coverage) * 100)}% of {u.label}'s failures its tests miss{" "}
                {safety
                  ? <>add <b>{sci(u.pfd_cost)}</b> to the PFDavg{result.plan.pfd_avg ? ` (${formatNumber((u.pfd_cost / result.plan.pfd_avg) * 100, { sig: 2 })}% of it)` : ""}.</>
                  : <>cost <b>{formatNumber(u.availability_cost * 100, { sig: 2 })}</b> points of availability.</>}
              </span>
            ))}
          </p>
          <ScrollCue className="rbd-avail-imp-scroll">
            <table className="table table-numbers">
              <thead>
                <tr>
                  <th>Block</th>
                  <th>Now</th>
                  {showTogether && <th>Tests together</th>}
                  <th>{result.stagger ? "Staggered" : "Chosen"}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => {
                  const t = showTogether && together.met ? together.blocks.find((b) => b.id === r.id) : null;
                  return (
                    <tr key={r.id} className={r.changed ? "changed" : ""}>
                      <td>
                        {r.label}
                        {r.n > 1 && <div className="text-muted xs">each of its {r.n} units</div>}
                        {r.inside && <div className="text-muted xs">in the sub-system {r.inside}</div>}
                        {r.coverage != null && <div className="text-muted xs">tests find {Math.round(r.coverage * 100)}%</div>}
                      </td>
                      <td><Interval row={{ never: r.never_now, interval: r.interval_now, offset: r.offset_now }} unit={unit} schedule={kind} basis={r.basis} /></td>
                      {showTogether && <td>{t ? <Interval row={t} unit={unit} schedule={kind} basis={r.basis} /> : "—"}</td>}
                      <td><Interval row={r} unit={unit} schedule={kind} /></td>
                    </tr>
                  );
                })}
                {fixedRows.map((r) => (
                  <tr key={r.id} className="is-fixed">
                    <td>{r.label}<div className="text-muted xs">{r.n > 1 ? `${r.n} units, ` : ""}kept as drawn</div></td>
                    <td><Interval row={r} unit={unit} schedule={kind} /></td>
                    {showTogether && <td className="text-muted sm">kept</td>}
                    <td className="text-muted sm">kept</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollCue>
          <ScrollCue className="rbd-avail-imp-scroll">
            <table className="table table-numbers">
              <thead>
                <tr>
                  <th></th>
                  {cols.map((c) => <th key={c.key}>{c.label}</th>)}
                  {waits && <th>Chosen, with your {crews.crews} crew{crews.crews === 1 ? "" : "s"}</th>}
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>Running cost{per(unit)}</td>
                  {cols.map((c) => <td key={c.key}>{c.fig?.cost_rate != null ? fmtMoney(c.fig.cost_rate) : "—"}</td>)}
                  {waits && <td>{simFig?.cost != null ? fmtMoney(simFig.cost) : "—"}</td>}
                </tr>
                {perYear > 1 && cols.some((c) => c.fig?.cost_rate > 0) && (
                  <tr>
                    <td>Running cost /year</td>
                    {cols.map((c) => <td key={c.key}>{c.fig?.cost_rate != null ? fmtMoney(c.fig.cost_rate * perYear) : "—"}</td>)}
                    {waits && <td>{simFig?.cost != null ? fmtMoney(simFig.cost * perYear) : "—"}</td>}
                  </tr>
                )}
                {result.run_to_failure && cols.some((c) => c.key !== "never" && savedOn(result.run_to_failure, c.fig)) && (
                  <tr>
                    <td>Saved on running to failure{perYear > 1 ? " /year" : per(unit)}</td>
                    {cols.map((c) => {
                      const saved = c.key === "never" ? null : savedOn(result.run_to_failure, c.fig);
                      return (
                        <td key={c.key}>
                          {saved ? <>{fmtMoney(saved.rate * (perYear > 1 ? perYear : 1))}<div className="text-muted xs">{formatPercentDecimals(saved.share, { decimals: 0 })}</div></> : "—"}
                        </td>
                      );
                    })}
                    {waits && <td>—</td>}
                  </tr>
                )}
                {safety ? (
                  <>
                    <tr>
                      <td>PFDavg</td>
                      {cols.map((c) => <td key={c.key}>{sci(c.fig?.pfd_avg)}</td>)}
                      {waits && <td>{simFig ? sci(simFig.pfd) : "—"}</td>}
                    </tr>
                    <tr>
                      <td>SIL band</td>
                      {cols.map((c) => <td key={c.key}>{c.fig ? (c.fig.sil ? `SIL ${c.fig.sil}` : "none") : "—"}</td>)}
                      {waits && <td>{simFig ? (simFig.sil ? `SIL ${simFig.sil}` : "none") : "—"}</td>}
                    </tr>
                  </>
                ) : (
                  <tr>
                    <td>Availability</td>
                    {cols.map((c) => <td key={c.key}>{pct(c.fig?.availability)}</td>)}
                    {waits && (
                      <td>
                        {pct(simFig?.availability)}
                        {simFig?.lower != null && <div className="text-muted xs">{pct(simFig.lower)} – {pct(simFig.upper)}</div>}
                      </td>
                    )}
                  </tr>
                )}
                {result.target?.type !== "lowest_cost" && (
                  <tr>
                    <td>Meets the target</td>
                    {cols.map((c) => <td key={c.key}>{c.fig?.meets_target == null ? "—" : c.fig.meets_target ? "yes" : "no"}</td>)}
                    {waits && <td>—</td>}
                  </tr>
                )}
              </tbody>
            </table>
          </ScrollCue>
          <p className="text-muted sm m-0">
            {[`Lost production: ${graph.costs?.downtime_rate != null ? `${fmtMoney(Number(graph.costs.downtime_rate))}${per(unit)} the whole system is down` : "no cost set"}`,
              ...unitsRunning(graph)].join(" · ")}
          </p>
          {showTogether && !together.met && <p className="text-muted m-0">Tests together: {together.message}</p>}
          {result.current == null && result.current_note && (
            <p className="text-muted m-0">As drawn: {result.current_note}</p>
          )}

          {waits && (
            <Card className="note" role="status">
              <p className="m-0">
                {crews.note} These intervals are chosen as if every repair started at once.
              </p>
              {crewSim?.state === "done" ? (
                <p style={{ margin: "6px 0 0" }}>
                  With your {crews.crews} crew{crews.crews === 1 ? "" : "s"}, simulated
                  {sim.quick ? " (a quick estimate)" : ""} over {formatNumber(sim.t_simulation, { sig: 4 })}{unit ? ` ${unit.toLowerCase()}` : ""} from
                  new ({formatCount(sim.n_simulations || 0)} runs):{" "}
                  {safety
                    ? <>PFDavg <b>{sci(simFig.pfd)}</b> against {sci(result.plan.pfd_avg)} with no waiting.</>
                    : <>availability <b>{pct(simFig.availability)}</b> against {pct(result.plan.availability)} with no waiting.</>}
                </p>
              ) : crewSim?.state === "pro" ? (
                <ProPrompt className="mt-2" actions={crewSim.quick?.remaining_today > 0 && (
                  <button type="button" onClick={() => simulateCrews(true)}>
                    Quick estimate ({crewSim.quick.remaining_today} left today)
                  </button>
                )}>
                  Simulating the plan with your crews is part of Pro.
                </ProPrompt>
              ) : (
                <div className="rbd-upgrade-actions">
                  <button type="button" disabled={crewSim?.state === "running" || stale} onClick={() => simulateCrews(false)}>
                    {crewSim?.state === "running" ? "Simulating…" : <>{`Simulate with your ${crews.crews} crew${crews.crews === 1 ? "" : "s"}`}<ProTag /></>}
                  </button>
                </div>
              )}
              {crewSim?.state === "error" && <p className="text-muted" style={{ margin: "6px 0 0" }}>{crewSim.message}</p>}
            </Card>
          )}
          {result.common_cause?.note && <p className="text-muted m-0">{result.common_cause.note}</p>}
          {(result.notes || []).map((n) => <p key={n} className="text-muted m-0">{n}</p>)}

          {elsewhere.some((r) => r.changed) && (
            <p className="text-muted m-0">
              {elsewhere.filter((r) => r.changed).map((r) => r.label).join(", ")}: set {elsewhere.length > 1 ? "these" : "this"} in
              the sub-system's own diagram.
            </p>
          )}
          {canWrite && (!stale || appliedCurrent) && (
            <div className="rbd-calc-actions">
              {appliedCurrent ? (
                <>
                  <button type="button" onClick={() => onView?.()}>View on canvas</button>
                  <button type="button" className="secondary" onClick={undo}>Undo</button>
                  <span className="text-muted">Written on the blocks — review and save when you're happy.</span>
                </>
              ) : (
                <>
                  <button type="button" onClick={apply} title="Write these intervals on the blocks — nothing is saved until you save">
                    Apply to diagram
                  </button>
                  <span className="text-muted">Writes the intervals{kind === "proof_test" ? " and first tests" : ""} on the blocks; nothing is saved until you press Save.{apart.length > 0
                    ? ` ${apart.map((b) => b.label).join(", ")} ${apart.length > 1 ? "are" : "is"} drawn as separate units, tested at different times.` : ""}</span>
                </>
              )}
            </div>
          )}
          <p className="text-muted m-0">
            RePyability {result.repyability_version} ·{" "}
            {kind === "replacement"
              ? "optimal_replacement_intervals: a gradient search over the exact long-run values, shown to four significant figures."
              : `optimal_inspection_intervals${result.stagger ? " with offset_shares=\"stagger\" (first tests at even shares of the interval)" : ""}: every combination of the intervals to choose from, up to 2,000 (a local search beyond).`}
            {" "}Figures are {result.basis === "numerical" ? "numerical (deterministic)" : "exact"} long-run values{waits ? ", with no repair waiting for a crew" : ""}.
          </p>
        </div>
      )}
    </div>
  );
}
