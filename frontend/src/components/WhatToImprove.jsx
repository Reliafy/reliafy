import { spareSteps } from "../standbyWords.js";
import { useEffect, useMemo, useRef, useState } from "react";
import { getRbdJob, rbdSensitivity } from "../api.js";
import { pollJob } from "../jobPolling.js";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import RbdMeasure, { TABS } from "./RbdMeasures.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import { prefixCurrency, workspaceCurrency } from "../money.js";
import { formatBound, formatCount, formatNumber } from "../format.js";
import { intervalWords } from "../levels.js";
import { hasCapacity } from "../rbdCapacity.js";
import { meanMovesText } from "../rbdImportance.js";
import { plainWhy } from "../features/rbd/calculator/availabilityText.js";
import { alikeGroups, leversOnce, withTogether } from "../rbdAlike.js";
import Callout from "./ui/Callout.jsx";
import { TextInput } from "./ui/Controls.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import ProPrompt from "./ui/ProPrompt.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";

import Card from "./ui/Card.jsx";
import usePhone from "../usePhone.js";
// "What to improve" on a repairable diagram's availability results (#225):
// every lever RePyability exposes (a block's mean life and repair time, its
// other model parameters, maintenance intervals and coverage, one more crew)
// moved one step the way that helps, ranked by what that gains — or, with a
// cost to make each change, by gain per unit of cost. The backend says how
// each answer was found (exact, numerical or simulated); a numerical, windowed
// or simulated one runs on the calculation service and is polled here.
// A lever's limit ("repair time can't go below 4 h", #324) stops its step
// there. RePyability's other measures sit in tabs beside it (RbdMeasures.jsx).

const STEPS = [0.1, 0.25, 0.5];
const SHOWN = 8; // rows before "Show all"

const two = (v) => formatNumber(v, { sig: 2 });
const signed = (v, f) => (v == null || !Number.isFinite(v) ? "—" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${f(Math.abs(v))}`);
// A hundred or more in whole units, smaller amounts at three figures.
const money = (v) => prefixCurrency(Math.abs(v) >= 100 ? formatCount(v) : formatNumber(v));
const per = (unit) => (unit ? `/${unit.toLowerCase().replace(/s$/, "")}` : "/unit time");

const BASIS_TEXT = {
  exact:
    "Each effect is the diagram's exact long-run figure (and cost) recomputed with the lever moved — no simulation. " +
    "The slopes are RePyability's central differences of the same exact values.",
  numerical:
    "Each effect is RePyability's numerical (deterministic, to about 1e-7) value recomputed with the lever moved — no simulation.",
  simulation:
    "Each effect is simulated: the diagram with the lever moved against the diagram as it is, with common random numbers, " +
    `with its ${intervalWords()}.`,
};

// The method's one word, leading the line under the table.
const BASIS_WORD = { exact: "Exact: ", numerical: "Numerical: ", simulation: "Simulated: " };

const WINDOW_TEXT =
  "Each effect is RePyability's slope of the window's mean availability (numerical: each block's renewal " +
  "equation on a grid, no simulation) times the step.";

function jobText(job) {
  if (!job) return "";
  if (job.status === "running") return "Working out what to improve…";
  const ahead = job.queue_position;
  if (ahead == null || ahead <= 0) return "Queued — you're next…";
  return `Queued — ${ahead} ahead of you…`;
}

// "8.37 → 7.54 h", "720 → 648 h", "1 → 2"; a whole number in full, as it was typed ("17,520 → 15,768 h").
const whole = (v) => (Number.isInteger(v) ? formatCount(v) : formatNumber(v));
// A time lever's unit: running hours for a task counted in them (#365).
const leverUnit = (row, unit) => (row.kind === "mean" || row.kind === "time")
  ? (row.running ? `running ${unit ? unit.toLowerCase() : "time"}` : unit ? unit.toLowerCase() : "") : "";

function span(row, unit, graph) {
  if (row.shown_value == null || row.shown_to == null) return null;
  // A standby group's count is its units, running and spare: read here as the spares it holds.
  const spares = spareSteps(row, graph?.nodes);
  if (spares) return `${formatNumber(spares[0])} → ${formatNumber(spares[1])}`;
  const u = leverUnit(row, unit) ? ` ${leverUnit(row, unit)}` : "";
  return `${whole(row.shown_value)} → ${whole(row.shown_to)}${u}`;
}

// ``onTop`` hears the top lever for the calculator's answer card (#311):
// {lever, of} once ranked, {pending: true} while working, null when there's none.
export default function WhatToImprove({ graph, rbdId = null, result: availability, onTop = null }) {
  const phone = usePhone();
  const [step, setStep] = useState(0.1);
  const [rankBy, setRankBy] = useState("availability");
  const [over, setOver] = useState("long_run"); // long_run | window
  const [costs, setCosts] = useState({}); // {lever id: "cost"} as typed
  const [sentCosts, setSentCosts] = useState({});
  // "benefit": by the step's gain alone; "benefit_per_cost": costed levers first.
  const [order, setOrder] = useState("benefit");
  const [editCosts, setEditCosts] = useState(false);
  const [data, setData] = useState(null);
  const [phase, setPhase] = useState("idle"); // idle | running
  const [error, setError] = useState(null);
  const [job, setJob] = useState(null);
  const [showAll, setShowAll] = useState(false);
  const [tab, setTab] = useState("levers");
  // Limits as typed ({lever id: {side, value}}) and as sent ({id: {min|max}}).
  const [limits, setLimits] = useState({});
  const [sentLimits, setSentLimits] = useState({});
  const [editLimits, setEditLimits] = useState(false);
  // Once asked for, the simulated route stays on as the step or ranking changes.
  const [simWanted, setSimWanted] = useState(false);
  const live = useRef(0);

  const unit = graph.unit || "";
  // A safety function's gains are in its own measure: the change in PFDavg,
  // the long-run unavailability (1 − availability), not availability points.
  const safety = !!graph.safety_function;
  const windowLen = availability?.exact?.window ?? availability?.t_simulation ?? null;

  const run = async ({ simulate = simWanted, withCosts = sentCosts, withLimits = sentLimits } = {}) => {
    const ticket = ++live.current;
    setPhase("running");
    setError(null);
    setJob(null);
    try {
      const numeric = Object.fromEntries(
        Object.entries(withCosts)
          .map(([k, v]) => [k, Number(v)])
          .filter(([, v]) => Number.isFinite(v) && v > 0)
      );
      const res = await rbdSensitivity({
        graph,
        rbdId,
        step,
        rankBy,
        order,
        window: over === "window" ? windowLen : null,
        costs: Object.keys(numeric).length ? numeric : null,
        simulate,
        limits: Object.keys(withLimits).length ? withLimits : null,
      });
      if (ticket !== live.current) return;
      if (res.job) {
        setJob(res.job);
        // Nothing to rank until the job is done (an older ranking would mislead).
        setData({ status: "pending", basis: res.basis, basis_reason: res.basis_reason });
        return;
      }
      setData(res);
      setPhase("idle");
    } catch (err) {
      if (ticket !== live.current) return;
      setError(err.message);
      setPhase("idle");
    }
  };

  // Recompute when the diagram's results, the step, the ranking or the window change.
  useEffect(() => {
    run();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [availability, step, rankBy, over, order, sentCosts, sentLimits]);

  // Poll a queued job until it's done.
  const jobId = job?.job_id;
  useEffect(() => {
    if (!jobId) return undefined;
    return pollJob(() => getRbdJob(jobId), (view) => {
      if (view.status === "done") {
        setJob(null);
        setData(view.result);
        setPhase("idle");
        return true;
      }
      if (view.status === "failed") {
        setJob(null);
        setError(view.error || "The calculation failed.");
        setPhase("idle");
        return true;
      }
      setJob((prev) => (prev && prev.job_id === jobId ? { ...prev, ...view } : prev));
      return false;
    }, (err) => {
      setJob(null);
      setError(err.status === 404 ? "The calculation was lost — run it again." : err.message);
      setPhase("idle");
    });
  }, [jobId]);

  // Blocks that are alike are one row: any one of them does the same, and ranking them ranks nothing. All of them
  // moved together is a row beside it.
  const alike = useMemo(() => alikeGroups(graph), [graph]);
  const rows = useMemo(() => (data?.status === "ok" ? withTogether(leversOnce(data.levers, alike), data.together, data.order) : []), [data, alike]);
  const ranked = rows.filter((r) => r.effect);
  const visible = showAll ? rows : ranked.slice(0, SHOWN);
  const withCosts = rows.some((r) => r.cost_to_change);
  const priced = !!data?.priced;
  const costChanged = useMemo(
    () => JSON.stringify(costs) !== JSON.stringify(sentCosts),
    [costs, sentCosts]
  );
  // The typed limits as the backend takes them: {id: {min} | {max}}.
  const limitsBody = useMemo(() => {
    const out = {};
    for (const [id, l] of Object.entries(limits)) {
      const v = Number(l.value);
      if (l.value !== "" && Number.isFinite(v)) out[id] = { [l.side]: v };
    }
    return out;
  }, [limits]);
  const limitsChanged = JSON.stringify(limitsBody) !== JSON.stringify(sentLimits);
  const positive = (m) => Object.values(m).some((v) => Number(v) > 0);
  const hasSentCosts = positive(sentCosts);
  const hasTypedCosts = positive(costs);
  const basis = data?.basis;
  const windowText = `${WINDOW_TEXT}${data?.together?.length ? " Alike blocks moved together are worked out again with them moved." : ""}`;
  const sim = basis === "simulation" && data?.status === "ok";
  const topLever = ranked.find((r) => r.rank === 1) || ranked[0] || null;
  const busy = phase === "running" || !!job;
  useEffect(() => {
    if (!onTop) return;
    if (busy) onTop({ pending: true });
    else onTop(topLever ? { lever: topLever, of: data?.of || over } : null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [busy, topLever, data]);

  // With capacities a gain is in time with any output at all, not in output: the heading and the column say so.
  const byTime = !safety && hasCapacity(graph);
  const asked = TABS.find((t) => t.value === tab)?.question;
  const question = byTime && tab === "levers" ? `${asked.replace(/\?$/, "")} in time with any output?` : asked;
  const gainHead = byTime ? "Time with any output (pp)" : "Availability (pp)";
  return (
    <div className="rbd-improve">
      <div className="ds-section-h">What to improve</div>
      {/* Views of one result inside the Calculator tab: a SegmentedControl, never a second
          row of tabs (Tabs.md, "Inner views"). */}
      {/* Six views don't fit a phone's width on one line: one per row there (SegmentedControl.md,
          "When the options don't fit"). */}
      <SegmentedControl className="rbd-improve-views" label="What to improve" size="sm" stack={phone} value={tab} onChange={setTab}
                        options={TABS.map((t) => ({ value: t.value, label: t.label }))} />
      <h3 className="rbd-improve-q">{question}</h3>
      {tab !== "levers" ? (
        <RbdMeasure graph={graph} rbdId={rbdId} measure={tab} windowLen={windowLen} over={over}
                    trigger={availability} onUseSteps={() => setTab("levers")} />
      ) : (
      <>
      {/* Labelled controls; what a step and a lever are is said once, in the
          line under the table. */}
      <div className="rbd-improve-controls">
        <SegmentedControl
          label="Step"
          showLabel
          size="sm"
          value={step}
          onChange={setStep}
          options={STEPS.map((s) => ({ value: s, label: `${Math.round(s * 100)}%`, title: `Move each lever ${Math.round(s * 100)}%` }))}
        />
        <SegmentedControl
          label="Measured over"
          showLabel
          size="sm"
          value={over}
          onChange={(v) => {
            setOver(v);
            if (v === "window") setRankBy("availability");
          }}
          options={[
            { value: "long_run", label: "Long run", title: "Rank by the long-run (steady-state) availability" },
            { value: "window", label: "Window", disabled: !windowLen,
              title: "Rank by the mean availability over the results' window, from new (runs on the calculation service)" },
          ]}
        />
        {over === "long_run" && (priced || rankBy === "cost") && (
          <SegmentedControl
            label="Rank by"
            showLabel
            size="sm"
            value={rankBy}
            onChange={setRankBy}
            options={[
              { value: "availability", label: safety ? "PFDavg" : "Availability" },
              { value: "cost", label: "Cost", title: "Rank by the running cost saved per unit time" },
            ]}
          />
        )}
        {(editCosts || hasSentCosts) && rows.length > 0 && (
          <SegmentedControl
            label="Order"
            showLabel
            size="sm"
            value={order}
            onChange={(v) => {
              if (v === "benefit_per_cost" && costChanged) setSentCosts(costs);
              setOrder(v);
            }}
            options={[
              { value: "benefit", label: "Benefit",
                title: "Rank by the step's benefit alone, whether or not a lever has a cost" },
              { value: "benefit_per_cost", label: "Benefit per cost", disabled: !hasSentCosts && !hasTypedCosts,
                title: "The levers with a cost to change first, by benefit per unit spent; then the rest by benefit" },
            ]}
          />
        )}
        {rows.length > 0 && (
          <button type="button" className="secondary sm" onClick={() => setEditCosts((v) => !v)}>
            {editCosts ? "Hide costs to change" : "Add costs to change…"}
          </button>
        )}
        {rows.length > 0 && (
          <button type="button" className="secondary sm" onClick={() => setEditLimits((v) => !v)}
                  title="Say how far a lever can go: a repair time that can't go below 4 hours, say">
            {editLimits ? "Hide limits" : "Set limits…"}
          </button>
        )}
      </div>

      {error && <Callout tone="danger">{error}</Callout>}
      {job && <p className="rbd-job-status text-muted sm" role="status" aria-live="polite">{jobText(job)}</p>}
      {phase === "running" && !job && <p className="text-muted m-0" role="status">Working out what to improve…</p>}

      {data?.status === "pro_required" && (
        <ProPrompt title="This diagram's effects need the simulation.">
          {plainWhy(data.basis_reason)}{data.basis_reason ? " " : ""}Each lever's step is simulated against the diagram as it
          is — that's part of Pro.
        </ProPrompt>
      )}
      {/* Why there's no exact route is said once, under Details: here, only
          what simulating the effects takes. */}
      {data?.status === "needs_simulation" && (
        <div className="rbd-improve-sim cluster gap-3" role="status">
          <p className="text-muted">{data.message}</p>
          <button type="button" className="secondary" disabled={phase === "running"}
                  onClick={() => { setSimWanted(true); run({ simulate: true }); }}>
            {phase === "running" ? "Simulating…" : "Simulate the effects"}
          </button>
        </div>
      )}
      {data?.status === "too_large" && <Card className="note" role="status">{data.message}</Card>}

      {visible.length > 0 && (
        <ScrollCue className="rbd-avail-imp-scroll rbd-improve-scroll">
          <table className="table table-numbers">
            <thead>
              <tr>
                <th className="rbd-improve-rank">#</th>
                <th className="lbl">Lever and change</th>
                {safety ? (
                  <th>
                    <span className="rbd-improve-wide">{data.of === "window" ? "Mean PFD change" : "PFDavg change"}</span>
                    <span className="rbd-improve-narrow">PFD</span>
                    <ColumnTip about="PFD change">{`Change in the average probability of failure on demand (PFD = 1 − availability; lower is better). ${data.of === "window" && !sim ? windowText : BASIS_TEXT[basis] || ""}`}</ColumnTip>
                  </th>
                ) : (
                  <th>
                    <span className="rbd-improve-wide">{gainHead}</span>
                    <span className="rbd-improve-narrow">{byTime ? "Any output (pp)" : "Avail. (pp)"}</span>
                    <ColumnTip about="Availability change">{`Change in ${byTime ? "the share of time with any output at all" : "availability"}, in percentage points (pp). ${data.of === "window" && !sim ? windowText : BASIS_TEXT[basis] || ""}`}</ColumnTip>
                  </th>
                )}
                {priced && (
                  <th>
                    <span className="rbd-improve-wide">Cost {per(unit)}</span>
                    <span className="rbd-improve-narrow">Cost</span>
                    <ColumnTip about="Cost change">{`Change in the running cost per unit time (${per(unit)})`}</ColumnTip>
                  </th>
                )}
                {editCosts && <th>Cost to change ({workspaceCurrency()}) <ColumnTip about="Cost to change">What making this change would cost you</ColumnTip></th>}
                {withCosts && (
                  <th>
                    Per {prefixCurrency("1,000")} spent
                    <ColumnTip about="Per 1,000 spent">{rankBy === "cost" ? "Running cost saved per unit time, for every 1,000 spent"
                      : safety ? "PFDavg removed for every 1,000 spent" : "Availability points gained for every 1,000 spent"}</ColumnTip>
                  </th>
                )}
              </tr>
            </thead>
            <tbody>
              {visible.map((r) => {
                const a = r.effect?.availability;
                const c = r.effect?.cost_rate;
                const slope = r.derivative_shown?.availability;
                const iv = r.interval?.availability;
                const dTitle = slope != null
                  ? safety
                    ? `RePyability's slope: ${formatNumber(-slope)} PFD per unit of ${r.kind === "mean" ? r.name.toLowerCase() : r.lever}`
                    : `RePyability's slope: ${formatNumber(slope * 100)} points per unit of ${r.kind === "mean" ? r.name.toLowerCase() : r.lever}`
                  : undefined;
                return (
                  <tr key={r.id} className={r.kind === "shape" ? "is-shape" : ""}>
                    <td className="rbd-improve-rank">{r.rank}</td>
                    <td className="lbl rbd-improve-lever">
                      <div><b>{r.block}</b> · {spareSteps(r, graph?.nodes) ? "Spares" : r.name}</div>
                      {r.change && (
                        <div className="text-muted xs">
                          {r.change[0].toUpperCase() + r.change.slice(1)}
                          {span(r, unit, graph) ? ` (${span(r, unit, graph)})` : ""}
                          {r.mean_moves && `, which takes the mean ${meanMovesText(r, unit)}`}
                        </div>
                      )}
                      {r.unranked && <div className="text-muted xs">{r.unranked}</div>}
                      {editLimits && r.direction && <LimitInput row={r} unit={unit} limits={limits} setLimits={setLimits} />}
                      {!editLimits && r.limit && (
                        <div className="text-muted xs">
                          {r.limit.min != null ? `Can't go below ${formatNumber(r.limit.min)}` : `Can't go above ${formatNumber(r.limit.max)}`}
                          {leverUnit(r, unit) ? ` ${leverUnit(r, unit)}` : ""}
                        </div>
                      )}
                    </td>
                    <td title={dTitle}>
                      {a == null ? "—" : safety ? (
                        <>
                          {signed(-a, two)}
                          {r.effect_basis === "linear" && <span className="rbd-improve-approx text-muted sm" title="The slope times the step"> ≈</span>}
                          {sim && iv && (
                            <div className="text-muted xs rbd-improve-iv">
                              {formatBound(null, { lower: signed(-iv[1], two), upper: signed(-iv[0], two) })}
                            </div>
                          )}
                        </>
                      ) : (
                        <>
                          {signed(a * 100, two)}
                          {r.effect_basis === "linear" && <span className="rbd-improve-approx text-muted sm" title="The slope times the step"> ≈</span>}
                          {sim && iv && (
                            <div className="text-muted xs rbd-improve-iv">
                              {formatBound(null, { lower: signed(iv[0] * 100, two), upper: signed(iv[1] * 100, two) })}
                            </div>
                          )}
                        </>
                      )}
                    </td>
                    {priced && <td>{c == null ? "—" : signed(c, money)}</td>}
                    {editCosts && (
                      <td>
                        <TextInput
                          size="compact" type="number" inputMode="decimal"
                          min="0"
                          step="any"
                          className="rbd-improve-cost"
                          value={costs[r.id] ?? ""}
                          placeholder="—"
                          aria-label={`Cost of ${r.change || "this change"} for ${r.block}`}
                          onChange={(e) => setCosts((prev) => ({ ...prev, [r.id]: e.target.value }))}
                        />
                      </td>
                    )}
                    {withCosts && (
                      <td>
                        {r.benefit_per_cost == null
                          ? "—"
                          : rankBy === "cost"
                          ? money(r.benefit_per_cost * 1000)
                          : safety
                          ? `−${two(r.benefit_per_cost * 1000)}`
                          : `${two(r.benefit_per_cost * 100 * 1000)} pts`}
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </ScrollCue>
      )}

      {editCosts && rows.length > 0 && (
        <div className="rbd-improve-controls">
          <button
            type="button"
            disabled={phase === "running" || !costChanged}
            onClick={() => setSentCosts(costs)}
          >
            Apply costs
          </button>
          <span className="text-muted">
            Enter what each change would cost: each lever then shows its gain per 1,000 spent. Order by
            “Benefit per cost” to put the costed levers first, by gain per unit spent.
          </span>
        </div>
      )}

      {editLimits && rows.length > 0 && (
        <div className="rbd-improve-controls">
          <button type="button" disabled={phase === "running" || !limitsChanged} onClick={() => setSentLimits(limitsBody)}>
            Apply limits
          </button>
          <span className="text-muted">
            A lever's step stops at its limit. Each lever already stops at its own range (a coverage can't pass 100%).
          </span>
        </div>
      )}

      {rows.length > 0 && (rows.length > visible.length || showAll) && (
        <button type="button" className="secondary rbd-improve-more" onClick={() => setShowAll((v) => !v)}>
          {showAll ? "Show the top levers" : `Show all ${rows.length} levers`}
        </button>
      )}

      {/* The method, in one short line; the long form is on the column's tooltip. */}
      {data?.status === "ok" && (
        <p className="text-muted m-0">
          {BASIS_WORD[sim ? "simulation" : basis] || ""}each lever moved {Math.round(step * 100)}% the way that helps
          (longer life, shorter repair or test interval, one more crew), ranked by its gain
          {data.of === "window" ? ` over the first ${formatNumber(windowLen)}${unit ? ` ${unit.toLowerCase()}` : ""}` : " in the long run"}
          {sim && data.n_simulations ? ` (${formatCount(data.n_simulations)} simulations of each)` : ""}.
          {(data.notes || []).map((n) => ` ${n}`)}
          {data.pinned?.length ? ` Pinned blocks (${data.pinned.join(", ")}) are left out.` : ""}
          {hasCapacity(graph) && !safety ? " The gain is in time with any output; the blocks that lose the most output are listed under Production." : ""}
        </p>
      )}
      </>
      )}
    </div>
  );
}

// "Can't go below [ 4 ] hours": the limit on the side the step moves a lever.
function LimitInput({ row, unit, limits, setLimits }) {
  const side = row.direction === "decrease" ? "min" : "max";
  const typed = limits[row.id];
  const value = typed && typed.side === side ? typed.value : (row.limit?.[side] ?? "");
  const timeLike = row.kind === "mean" || row.kind === "time";
  // A sentence with a field in it ("Can't go below [4 | hours]"): the words before, the number and its unit after.
  return (
    <div className="rbd-improve-limit">
      <span className="text-muted xs" aria-hidden="true">{side === "min" ? "Can't go below" : "Can't go above"}</span>
      <QuantityInput size="compact" chars={6} value={value} placeholder="—"
                     unit={timeLike && leverUnit(row, unit) ? leverUnit(row, unit) : null}
                     label={`${side === "min" ? "Lowest" : "Highest"} ${row.name} for ${row.block}`}
                     onChange={(v) => setLimits((prev) => ({ ...prev, [row.id]: { side, value: v } }))} />
    </div>
  );
}
