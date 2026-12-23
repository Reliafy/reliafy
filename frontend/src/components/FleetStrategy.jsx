// A fleet forecast's maintenance strategy (Forecasts): run to failure, or
// replace each item at an age, with the prices of a failure and of a planned
// replacement. The fields sit in the forecast's settings; the answer card
// shows failures, planned replacements, parts and cost, by year, with their
// 90% ranges, from the forecast's own simulation (backend/services/fleet_strategy.py).
import Select from "./Select.jsx";
import Card, { CardHeader } from "./ui/Card.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { TextInput } from "./ui/Controls.jsx";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import { expectedTitle, formatExpected, formatNumber, formatWithUnit } from "../format.js";
import { costLabel, formatCost, workspaceCurrency } from "../money.js";
import { unitInText } from "./unitText.js";
import { rangeLevelText } from "../levels.js";
import { firstPeriodsParts, rangeText } from "../fleetStrategy.js";
import { horizonWords, periodRange, shortYear, yearDetail } from "../fleetPeriods.js";
import { plannedFromText } from "../fleetAssumptions.js";
import { laterStart } from "../fleetUsage.js";
import { formatDate } from "../dates.js";
import usePhone from "../usePhone.js";
import { workspaceToday } from "../workspaceDate.js";

const blank = (v) => v === null || v === undefined || v === "";

const OPTIONS = [
  { value: "run_to_failure", label: "Run to failure", hint: "Each item is replaced when it fails." },
  { value: "age", label: "Replace at an age", hint: "Each item is also replaced when it reaches an age, failed or not." },
];

// The strategy fields, in the forecast's settings form.
export function FleetStrategyFields({ settings, unit, readOnly, onSetting }) {
  const kind = settings.strategy || "run_to_failure";
  const u = unit ? ` (${unit})` : "";
  // A number with a unit (the age) is a QuantityInput; a cost carries its currency in the label.
  const field = (key, text, extra = {}, suffix = null) => (
    <Field label={text} className="fleet-fld-num">
      {readOnly ? <span>{blank(settings[key]) ? "—" : formatNumber(settings[key], { sig: 6 })}</span> : suffix ? (
        <QuantityInput label={text} suffix={suffix} min="0" value={settings[key] ?? ""}
                       onChange={(text) => onSetting(key, text === "" ? null : text)} {...extra} />
      ) : (
        <TextInput type="number" inputMode="decimal" min="0" step="any" value={settings[key] ?? ""}
                   onChange={(e) => onSetting(key, e.target.value === "" ? null : e.target.value)} {...extra} />
      )}
    </Field>
  );
  return (
    <>
      <CardHeader level={3} spaced title="Maintenance strategy" />
      <div className="row" style={{ gap: "0.8rem", alignItems: "flex-end", flexWrap: "wrap", marginTop: 0 }}>
        <Field label="Strategy" className="fleet-fld-strategy">
          <Select value={kind} onChange={(v) => onSetting("strategy", v)} options={OPTIONS} disabled={readOnly} />
        </Field>
        {kind === "age" && field("replace_at", `Replace at age${u}`, { placeholder: "required" }, unit || null)}
        {field("failure_cost", costLabel("Cost of a failure", workspaceCurrency()), { placeholder: "optional" })}
        {kind === "age" && field("planned_cost", costLabel("Cost of a planned replacement", workspaceCurrency()),
                                 { placeholder: "optional" })}
      </div>
      <p className="text-muted mb-0">
        {kind === "age"
          ? `${plannedFromText({ start: settings.start_date, today: workspaceToday() })} With the costs, the forecast adds what the strategy costs a year.`
          : "With the cost of a failure, the forecast adds what failures cost a year."}
      </p>
    </>
  );
}

// The cost of a failure alone, for forecasts with no strategy to choose
// (first failures, repairable): with it the forecast adds what failures cost.
export function FailureCostField({ settings, readOnly, onSetting }) {
  const label = costLabel("Cost of a failure", workspaceCurrency());
  return (
    <Field label={label} className="fleet-fld-cost">
      {readOnly ? <span>{blank(settings.failure_cost) ? "—" : formatNumber(settings.failure_cost, { sig: 6 })}</span> : (
        <TextInput type="number" inputMode="decimal" min="0" step="any" value={settings.failure_cost ?? ""}
                   placeholder="optional" title="With it, the forecast adds what failures cost each year."
                   onChange={(e) => onSetting("failure_cost", e.target.value === "" ? null : e.target.value)} />
      )}
    </Field>
  );
}

// A year's cell: "2027–28", its months in the heading. One that isn't twelve whole months has no such name:
// "Year 1" with its dates, or over its first day on a phone.
const rangeOf = (forecast, y) => periodRange(forecast.start_date, forecast.period_label, y.from_period, y.to_period);

function YearHead({ forecast, years }) {
  const months = shortYear(rangeOf(forecast, years[0]))?.months;
  return <th>Year{months && <span className="th-unit">{months}</span>}</th>;
}

function YearCell({ forecast, year, phone }) {
  const range = rangeOf(forecast, year);
  const short = shortYear(range);
  if (short) return <td>{short.name}</td>;
  if (!phone) return <td>Year {year.year}<span className="text-muted"> ({yearDetail(forecast, year)})</span></td>;
  return <td>Year {year.year}<span className="text-muted sm cell-range">{range ? `from ${range.split(" – ")[0]}` : yearDetail(forecast, year)}</span></td>;
}

// What a phone puts under a figure (its range, the planned ones) in place of a column of its own, which was off the edge.
const Under = ({ text }) => (text ? <span className="text-muted sm cell-range">{text}</span> : null);

// A forecast that counts failures only (first failures, or every failure of
// repairable items): its years and, with the cost of a failure, the cost.
function CountsByYear({ forecast, st, note }) {
  const phone = usePhone();
  const currency = workspaceCurrency();
  const priced = !!st.total.cost;
  const years = (st.yearly || []).filter((y) => y);
  const level = rangeLevelText(forecast.interval_level);
  const count = (b) => formatExpected(b?.expected);
  const countRange = (b) => rangeText(b, formatExpected);
  const cost = (b) => (b ? formatCost(b.expected, currency, { sig: 3 }) : "—");
  const costRange = (b) => (b ? rangeText(b, (v) => formatCost(v, currency, { sig: 3 })) : null);
  if (years.length < 2 && !priced) return null;
  const repairable = st.kind === "repairable";
  return (
    <Card className="mt-4" data-testid="fleet-strategy">
      <CardHeader
        title={priced ? "Cost and failures by year" : "Failures by year"}
        subtitle={repairable ? "Every failure, repeats after repair included." : "Each item fails at most once."}
      />
      {priced && (
        <ResultSummary
          stats={[{ label: `Failure cost, ${horizonWords(forecast, workspaceToday())}`, value: `≈ ${cost(st.total.cost)}`,
                    hint: `${level}: ${costRange(st.total.cost)}` }]}
        />
      )}
      {years.length > 0 && (
        <ScrollCue className="table-scroll">
          <table className="table table-compact" data-testid="fleet-strategy-years">
            <thead>
              <tr>
                <YearHead forecast={forecast} years={years} />
                <th className="num">Failures{phone && <span className="th-unit">and {level} range</span>}</th>
                {!phone && <th className="num">Likely range ({level} two-sided)</th>}
                {priced && <th className="num">Cost{phone && <span className="th-unit">and {level} range</span>}</th>}
                {priced && !phone && <th className="num">Cost range</th>}
              </tr>
            </thead>
            <tbody>
              {years.map((y) => (
                <tr key={y.year}>
                  <YearCell forecast={forecast} year={y} phone={phone} />
                  <td className="num">{count(y.failures)}{phone && <Under text={countRange(y.failures)} />}</td>
                  {!phone && <td className="num">{countRange(y.failures)}</td>}
                  {priced && <td className="num">{cost(y.cost)}{phone && <Under text={costRange(y.cost)} />}</td>}
                  {priced && !phone && <td className="num">{costRange(y.cost)}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollCue>
      )}
      <p className="text-muted sm mt-1 mb-0">
        {repairable
          ? `Each year's count from the same model as the forecast. Ranges are ${level}.`
          : `Exact, given the model: each item's chance of failing in that year. Ranges are ${level}.`}
        {priced ? " Cost is the failures times the cost of a failure." : ""}{note ? ` ${note}` : ""}
      </p>
    </Card>
  );
}

// The strategy's answer: failures, planned replacements, parts and cost, by year. ``note``: words of the
// page it's on, after the card's own (a report's View says what the shared link leaves out).
export default function FleetStrategyCard({ forecast, note = null }) {
  const phone = usePhone();
  const st = forecast?.strategy;
  if (!st || !st.total) return null;
  if (st.kind === "first_failures" || st.kind === "repairable") return <CountsByYear forecast={forecast} st={st} note={note} />;
  const currency = workspaceCurrency();
  const age = st.kind === "age";
  const unit = unitInText(forecast.unit || "");
  const word = String(forecast.period_label || "periods").replace(/s$/, "");
  const priced = !!st.total.cost;
  const cost = (b) => (b ? formatCost(b.expected, currency, { sig: 3 }) : "—");
  const costRange = (b) => (b ? rangeText(b, (v) => formatCost(v, currency, { sig: 3 })) : null);
  const count = (b) => formatExpected(b?.expected);
  const q = firstPeriodsParts(st, forecast.period_label);
  const when = horizonWords(forecast, workspaceToday());
  // The first quarter's parts, named by its dates (from the forecast's start).
  const qDates = q ? periodRange(forecast.start_date, forecast.period_label, 1, q.periods) : null;
  const partsLabel = q ? `Parts, first ${q.periods} ${q.periods === 1 ? word : forecast.period_label}${qDates ? ` (${qDates})` : ""}` : null;
  const level = rangeLevelText(forecast.interval_level);
  const years = (st.yearly || []).filter((y) => y);
  const later = laterStart(forecast.start_date, workspaceToday());

  return (
    <Card className="mt-4" data-testid="fleet-strategy">
      <CardHeader
        title={age ? `Replace at ${formatWithUnit(st.replace_at, unit)}` : "Run to failure"}
        subtitle={age
          ? "Failures and planned replacements over the horizon, the parts they need and what they cost."
          : "Failures over the horizon and what they cost."}
      />
      <ResultSummary
        stats={[
          age && { label: `Planned replacements, ${when}`, value: formatExpected(st.total.planned?.expected, { approx: true }), title: expectedTitle(st.total.planned?.expected) },
          { label: `Failures, ${when}`, value: formatExpected(st.total.failures?.expected, { approx: true }), title: expectedTitle(st.total.failures?.expected) },
          age && { label: "Parts", value: formatExpected(st.total.parts?.expected, { approx: true }), title: expectedTitle(st.total.parts?.expected) },
          priced && { label: "Cost", value: `≈ ${cost(st.total.cost)}`, hint: `${level}: ${costRange(st.total.cost)}` },
          !age && q && { label: partsLabel,
                         value: formatExpected(q.parts, { approx: true }), title: expectedTitle(q.parts) },
        ]}
      />
      {age && (st.catch_up > 0 || q) && (
        <ResultDetails rows={[
          st.catch_up > 0 && { label: later ? `Past the age by ${formatDate(later)}, if still running (replaced in ${word} 1)`
                               : `Already past the age (replaced in ${word} 1)`, value: `${st.catch_up}` },
          q && { label: partsLabel,
                 value: formatExpected(q.parts, { approx: true }), title: expectedTitle(q.parts) },
        ]} />
      )}
      {years.length > 0 && (
        <ScrollCue className="table-scroll">
          <table className="table table-compact" data-testid="fleet-strategy-years">
            <thead>
              <tr>
                <YearHead forecast={forecast} years={years} />
                <th className="num">Failures{phone && age && <span className="th-unit">+ planned</span>}</th>
                {age && !phone && <th className="num">Planned</th>}
                {/* Not on a phone: failures and planned added up, and the horizon's total is above. */}
                {age && !phone && <th className="num">Parts</th>}
                {priced && <th className="num">Cost{phone && <span className="th-unit">and {level} range</span>}</th>}
                {priced && !phone && <th className="num">Likely range ({level} two-sided)</th>}
              </tr>
            </thead>
            <tbody>
              {years.map((y) => (
                <tr key={y.year}>
                  <YearCell forecast={forecast} year={y} phone={phone} />
                  <td className="num">
                    {count(y.failures)}{phone && age && <Under text={`+ ${count(y.planned)}`} />}
                  </td>
                  {age && !phone && <td className="num">{count(y.planned)}</td>}
                  {age && !phone && <td className="num">{count(y.parts)}</td>}
                  {priced && <td className="num">{cost(y.cost)}{phone && <Under text={costRange(y.cost)} />}</td>}
                  {priced && !phone && <td className="num">{costRange(y.cost)}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollCue>
      )}
      <p className="text-muted sm mt-1 mb-0">
        {later && age && `${plannedFromText({ start: later, today: workspaceToday() })} `}
        {forecast.constant_rate && !age ? (
          <>Exact for a constant failure rate: each item fails, on average, once per mean life of use, whatever
            its age, and the counts follow a Poisson distribution. Ranges are {level}.</>
        ) : (
          <>{forecast.interval_method !== "exact" ? "From the forecast's simulation"
            : years.length < 2 || forecast.yearly_method === "exact" ? "Exact, given the model"
              : "The total and its range are exact, given the model; each year's share of it and its range are simulated"}: each item's remaining life given its use, then new ones' lives
            {age ? `, each cut short at ${formatWithUnit(st.replace_at, unit)}` : ""}. Ranges are {level}.</>
        )}
        {forecast.fit_uncertainty && " The failure ranges also allow for the fit's own uncertainty: its parameters drawn from their covariance."}
        {note ? ` ${note}` : !priced && " Add the cost of a failure (and of a planned replacement) under Change settings for a budget."}
      </p>
    </Card>
  );
}
