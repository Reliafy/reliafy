import { useEffect, useRef, useState } from "react";
import { ComputeWait } from "./StrategyTool.jsx";
import { Link, useLocation } from "react-router-dom";
import ModelPicker from "./ModelPicker.jsx";
import Select from "./Select.jsx";
import CalendarReplacementResult from "./CalendarReplacementResult.jsx";
import SaveAnalysisButton from "./SaveAnalysisButton.jsx";
import { analysisName } from "../modelNext.js";
import { savedInputs } from "../analysisInputs.js";
import { calendarNext, calendarReplacement, cancelRbdJob, getRbdJob } from "../api.js";
import { CANCELLED_TEXT, createRunGuard } from "../jobCancel.js";
import { modelFromSearch } from "../modelNext.js";
import { formatNumber, formatPercent } from "../format.js";
import { unitInText } from "./unitText.js";
import { useCurrency } from "../WorkspaceProvider.jsx";
import { costLabel, formatCost } from "../money.js";
import {
  EVERY_UNITS, METHODS, TIME_UNITS, buildRequest, formatDate, localToday, newShut, timeUnit,
} from "../calendarReplacement.js";
import "./CalendarReplacement.css";
import { useProTags } from "./ProTag.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import Fold from "./ui/Fold.jsx";
import Callout from "./ui/Callout.jsx";

const POLL_FIRST_MS = 1500;
const POLL_MAX_MS = 6000;

// Strategy › Replacement, "Shutdown calendar": when replacing costs less at the
// shuts than between them, the long-run best rule (replace at a shut if the
// part is older than a threshold age), what simpler rules cost, and the next
// months by date; then one unit in service: now, at the next shut, or later.
// Today is time 0; the server turns the dates into model time.
// In the Explorer's table pane: `modelId` the position's saved model, `failure` its class's failure cost
// where known, `extraInputs` kept with a Save (the model's row on the position).
export default function CalendarReplacement({ modelId = null, failure = null, extraInputs = null } = {}) {
  const currency = useCurrency();
  const today0 = useRef(localToday()).current;
  const fromLink = modelFromSearch(useLocation().search);
  const wanted = modelId || fromLink;
  const [model, setModel] = useState(null);
  const [unit, setUnit] = useState("");
  const [today, setToday] = useState(today0);
  const [shuts, setShuts] = useState(() => [newShut(today0)]);
  const [failureCost, setFailureCost] = useState(failure == null ? "" : String(failure));
  const [anytimeCost, setAnytimeCost] = useState("");
  const [maxAge, setMaxAge] = useState("");
  const [method, setMethod] = useState("dp");
  const [result, setResult] = useState(null);
  const [body, setBody] = useState(null); // what produced the result
  const [ranWith, setRanWith] = useState(null); // the model it was for
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [needsPro, setNeedsPro] = useState(false);
  const proTags = useProTags();
  const [job, setJob] = useState(null);
  const [cancelNote, setCancelNote] = useState(null);
  const runGuard = useRef(null);
  if (!runGuard.current) runGuard.current = createRunGuard();

  const pickModel = (m) => {
    setModel(m);
    if (m?.unit && timeUnit(m.unit)) setUnit(timeUnit(m.unit));
  };
  const setShut = (i, patch) => setShuts((list) => list.map((s, j) => (j === i ? { ...s, ...patch } : s)));
  const u = unitInText(unit || "");

  const run = async () => {
    const built = buildRequest({ model, unit, today, shuts, failureCost, anytimeCost, maxAge, method });
    // From a position: its running hours meet the shut dates at its duty (else all the time).
    if (built.body && extraInputs?.position_id) built.body = { ...built.body, position_id: extraInputs.position_id };
    setNeedsPro(false);
    setJob(null);
    setCancelNote(null);
    if (built.error) { setError(built.error); return; }
    setLoading(true);
    setError(null);
    const token = runGuard.current.start();
    try {
      const out = await calendarReplacement(built.body);
      if (!runGuard.current.isCurrent(token)) return; // cancelled while it ran
      runGuard.current.finish(token);
      setRanWith(model);
      if (out.job) { setJob(out.job); setBody(built.body); return; }
      setResult(out);
      setBody(built.body);
      setLoading(false);
    } catch (err) {
      if (!runGuard.current.isCurrent(token)) return;
      runGuard.current.finish(token);
      setLoading(false);
      setResult(null);
      if (err.status === 402 && err.code === "pro_required") setNeedsPro(true);
      else setError(err.message);
    }
  };

  // Stop waiting; a queued or running job is cancelled on the server too.
  const cancel = () => {
    runGuard.current.cancel();
    if (job?.job_id) cancelRbdJob(job.job_id).catch(() => {});
    setJob(null);
    setLoading(false);
    setCancelNote(CANCELLED_TEXT);
  };

  // Poll a queued (sampled) run until it's done.
  const jobId = job?.job_id;
  useEffect(() => {
    if (!jobId) return undefined;
    let cancelled = false;
    let timer = null;
    let delay = POLL_FIRST_MS;
    let failures = 0;
    const poll = async () => {
      try {
        const view = await getRbdJob(jobId);
        if (cancelled) return;
        failures = 0;
        if (view.status === "done") { setJob(null); setResult(view.result); setLoading(false); return; }
        if (view.status === "failed") {
          setJob(null); setLoading(false); setError(view.error || "The calculation failed.");
          return;
        }
        if (view.status === "cancelled") { setJob(null); setLoading(false); setCancelNote(CANCELLED_TEXT); return; }
        setJob((prev) => (prev && prev.job_id === jobId ? { ...prev, ...view } : prev));
      } catch (err) {
        if (cancelled) return;
        if (err.status === 404 || ++failures >= 6) {
          setJob(null); setLoading(false);
          setError(err.status === 404 ? "The calculation was lost — run it again." : err.message);
          return;
        }
      }
      delay = Math.min(delay * 1.3, POLL_MAX_MS);
      timer = setTimeout(poll, delay);
    };
    timer = setTimeout(poll, POLL_FIRST_MS);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [jobId]);

  return (
    <div className="strategy-tool">
      <div className="strategy-form cal-form">
        <ModelPicker key={wanted || ""} label="Life model (non-repairable or degradation)" value={model} onChange={pickModel} preferSaved degradationModels
                     wanted={wanted} />
        <div className="strategy-costs">
          <label className="calc-t">
            <span>Model time unit</span>
            <Select value={unit} onChange={setUnit} ariaLabel="Model time unit" placeholder="Choose…"
                    options={TIME_UNITS.map((t) => ({ value: t, label: t }))} />
          </label>
          <label className="calc-t">
            <span>Today (time 0)</span>
            <DateInput value={today} onChange={(e) => setToday(e.target.value || today0)} />
          </label>
        </div>

        <h3 className="cal-h">Shuts</h3>
        <p className="muted-line">Times when replacing the part is cheaper: shutdowns, turnarounds, weekly stops.</p>
        <div className="cal-shuts">
          {shuts.map((s, i) => (
            <fieldset key={i} className="cal-shut" aria-label={`Shut ${i + 1}`}>
              <label className="calc-t">
                <span>Name</span>
                <input type="text" value={s.name} onChange={(e) => setShut(i, { name: e.target.value })} />
              </label>
              <label className="calc-t">
                <span>{costLabel("Replacing at it costs", currency)}</span>
                <input type="number" inputMode="decimal" min="0" step="any" value={s.cost}
                       onChange={(e) => setShut(i, { cost: e.target.value })} />
              </label>
              <label className="calc-t">
                <span>When</span>
                <Select value={s.how} onChange={(v) => setShut(i, { how: v })} ariaLabel={`When ${s.name} comes`}
                        options={[{ value: "every", label: "Repeats" }, { value: "dates", label: "On dates" }]} />
              </label>
              {s.how === "dates" ? (
                <label className="calc-t cal-dates">
                  <span>Dates (YYYY-MM-DD, one per line)</span>
                  <textarea rows={3} value={s.dates} onChange={(e) => setShut(i, { dates: e.target.value })} />
                </label>
              ) : (
                <>
                  <label className="calc-t cal-every">
                    <span>Every</span>
                    <span className="cal-every-row">
                      <input type="number" inputMode="decimal" min="0" step="any" value={s.every}
                             aria-label={`Every how many ${s.everyUnit}`}
                             onChange={(e) => setShut(i, { every: e.target.value })} />
                      <Select value={s.everyUnit} onChange={(v) => setShut(i, { everyUnit: v })}
                              ariaLabel="Every unit" options={EVERY_UNITS.map((x) => ({ value: x, label: x }))} />
                    </span>
                  </label>
                  <label className="calc-t">
                    <span>Starting</span>
                    <DateInput value={s.start} onChange={(e) => setShut(i, { start: e.target.value })} />
                  </label>
                </>
              )}
              {shuts.length > 1 && (
                <button type="button" className="link sm cal-remove"
                        onClick={() => setShuts((list) => list.filter((_, j) => j !== i))}>Remove</button>
              )}
            </fieldset>
          ))}
        </div>
        {shuts.length < 8 && (
          <button type="button" className="secondary sm"
                  onClick={() => setShuts((list) => [...list, newShut(today, list.length)])}>Add a shut</button>
        )}

        <div className="strategy-costs">
          <label className="calc-t">
            <span>{costLabel("Failure (unplanned) cost", currency)}</span>
            <input type="number" inputMode="decimal" min="0" step="any" value={failureCost}
                   onChange={(e) => setFailureCost(e.target.value)} />
          </label>
          <label className="calc-t">
            <span>{costLabel("Replacing between shuts costs", currency)}</span>
            <input type="number" inputMode="decimal" min="0" step="any" value={anytimeCost} placeholder="not allowed"
                   onChange={(e) => setAnytimeCost(e.target.value)} />
          </label>
        </div>
        <Fold className="cal-advanced" title="Method and limits"
              summary={[METHODS.find((m) => m.value === method)?.label, maxAge !== "" && maxAge != null ? `oldest age ${maxAge}${u ? ` ${u}` : ""}` : null]
                .filter(Boolean).join(" · ")}>
          <div className="strategy-costs">
            <label className="calc-t">
              <span>Method</span>
              <Select value={method} onChange={setMethod} ariaLabel="Method"
                      options={METHODS.map((m) => ({ value: m.value, label: m.pro && proTags ? `${m.label} · Pro` : m.label, hint: m.hint }))} />
            </label>
            <label className="calc-t">
              <span>Oldest age to consider{u ? ` (${u})` : ""}</span>
              <input type="number" inputMode="decimal" min="0" step="any" value={maxAge} placeholder="automatic"
                     onChange={(e) => setMaxAge(e.target.value)} />
            </label>
          </div>
        </Fold>
        <p className="muted-line">
          {result?.clock ? result.convention : (
            <>
              Today ({formatDate(today)}) is time 0. Dates become model time at 24 hours, 7 days, an average month
              (365.25/12 days) or 365.25 days per unit.
              {extraInputs?.position_id ? " A model in hours runs at this position's duty (all the time where it has none)." : ""}
            </>
          )}
        </p>
        <div className="strategy-costs">
          <button onClick={run} disabled={loading}>{loading ? "Computing…" : "Compute"}</button>
          {loading && <button type="button" className="secondary" onClick={cancel}>Cancel</button>}
        </div>
      </div>

      <ComputeWait running={loading && !job} doing="Working out the best rule over the calendar, exactly" />
      {cancelNote && !loading && <p className="hint" role="status">{cancelNote}</p>}
      {loading && job && (
        <p className="hint" role="status" aria-live="polite">
          {job.status === "running" ? "Sampling the calendar: this usually takes about a minute…"
            : job.queue_position ? `Queued for the calculation service (${job.queue_position} ahead)…`
              : "Queued for the calculation service…"}
        </p>
      )}
      {needsPro && (
        <div className="card note" role="status">
          <p className="m-0">
            <b>Sampling is part of Pro.</b> It runs the calendar many times on Reliafy's calculation service. The
            exact methods are free.
          </p>
          <div className="rbd-upgrade-actions"><Link className="cta cta-solid" to="/billing">Upgrade to Pro</Link></div>
        </div>
      )}
      {error && <Callout tone="danger">{error}</Callout>}

      {result && (
        <>
          <CalendarReplacementResult
            result={result}
            wt="cal-result"
            actions={body && result.method !== "sampling" && (
              // Saved with today's date, so the plan's dates stay as they were; the server recomputes it.
              <SaveAnalysisButton
                kind="calendar_replacement"
                inputs={{ ...body, today: result.today, ...savedInputs(ranWith), ...(extraInputs || {}) }}
                defaultName={analysisName("Shutdown calendar", ranWith, result.distribution)}
              />
            )}
          />
          {body && <UnitNow body={body} unit={result.unit} />}
        </>
      )}
    </div>
  );
}

// One unit in service: its age today → replace now, at the next shut, between
// shuts, or run it to failure (always the exact method: free).
function UnitNow({ body, unit }) {
  const currency = useCurrency();
  const [age, setAge] = useState("");
  const [nowCost, setNowCost] = useState("");
  const [out, setOut] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const u = unitInText(unit);

  const check = async () => {
    if (age === "" || !(Number(age) >= 0)) { setError("Enter the unit's age."); return; }
    setBusy(true); setError(null);
    try {
      const { method, ...rest } = body; // eslint-disable-line no-unused-vars
      setOut(await calendarNext({ ...rest, age: Number(age), now_cost: nowCost === "" ? null : Number(nowCost) }));
    } catch (err) { setError(err.message); setOut(null); } finally { setBusy(false); }
  };

  return (
    <section className="cal-block cal-now cal-form" data-testid="calendar-unit-now">
      <h3>One unit now</h3>
      <p className="muted-line">The unit in service: replace it now, at the next shut, the one after, or later?</p>
      <div className="strategy-costs">
        <label className="calc-t">
          <span>Its age today ({u})</span>
          <input type="number" inputMode="decimal" min="0" step="any" value={age}
                 onChange={(e) => setAge(e.target.value)} />
        </label>
        <label className="calc-t">
          <span>{costLabel("Replacing it now costs", currency)}</span>
          <input type="number" inputMode="decimal" min="0" step="any" value={nowCost} placeholder="default"
                 onChange={(e) => setNowCost(e.target.value)} />
        </label>
        <button className="secondary" onClick={check} disabled={busy}>{busy ? "Checking…" : "Check this unit"}</button>
      </div>
      <ComputeWait running={busy} doing="Pricing each choice for this unit" />
      {error && <Callout tone="danger">{error}</Callout>}
      {out && (
        <>
          <p className="cal-now-answer"><b>{out.recommendation}</b></p>
          {/* Said before the table: a net cost below the price reads as an error otherwise. */}
          <p className="muted-line" data-testid="cal-now-net-note">
            Net cost = the price (or the failure cost, if it fails first, weighted by that chance), less the value of
            the time the unit keeps serving, at the calendar's long-run rate of {formatCost(out.cost_per_year, currency)} a
            year. That credit for the time served is why a net cost can be below the price. Lower is better; compare
            the rows, not the price.
          </p>
          <div className="table-scroll">
            <table className="table table-compact table-numbers">
              <thead><tr><th>Choice</th><th>Price</th><th>Chance it fails first</th><th>Net cost (against the long-run rate)</th><th>Replace now instead once older than</th></tr></thead>
              <tbody>
                {out.choices.map((c, i) => (
                  <tr key={i} className={c === out.best || (c.kind === out.best.kind && c.time === out.best.time) ? "cal-best" : ""}>
                    <td>{c.label}</td>
                    <td>{formatCost(c.price, currency)}</td>
                    <td>{c.fail_chance == null ? "—" : formatPercent(c.fail_chance)}</td>
                    <td>{formatCost(c.cost, currency, { sig: 4 })}</td>
                    <td>{c.kind === "now" ? "—" : c.break_even_age == null ? "never" : `${formatNumber(c.break_even_age)} ${u}`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {out.policy_next && <p className="muted-line">{out.policy_next.text}</p>}
        </>
      )}
    </section>
  );
}
