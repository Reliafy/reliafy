// Maintenance › Performance: one figure on its card, and the tables by asset and by person. Every number is a link to the
// jobs, visits or stops it counts (PerformanceList.jsx).
import { useState } from "react";
import { Link } from "react-router-dom";
import { ASSET_COLUMNS, PERSON_COLUMNS, UP_COLUMNS, amountText, answerText, money, moneySaid, monthChart, partRows, otherNotes, plural } from "../maintenancePerformance.js";
import { formatCount, formatDecimals } from "../format.js";
import usePhone from "../usePhone.js";
import Plot from "./Plot.jsx";
import Button from "./ui/Button.jsx";
import Card, { CardHeader } from "./ui/Card.jsx";
import Fold from "./ui/Fold.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import { TipButton, TipText, useTip } from "./ui/Tip.jsx";

// A number that opens what's behind it; a plain one (or a dash) where there's nothing to open.
function Behind({ to, label, children }) {
  if (!children || children === "0") return children || <span title="Nothing in this period">—</span>;
  return <Link to={to} aria-label={`${label}: ${children}. See the list`}>{children}</Link>;
}

//   x        the figure, as the server gives it; months, the period's
//   listTo   (figure, {part, month, asset_id, key, person}) → the address of its list
export function FigureCard({ x, months, listTo, children }) {
  const tip = useTip();
  const phone = usePhone();
  const chart = monthChart(x, months, { phone });
  const rows = children ? null : partRows(x);
  const id = `perf-${x.key}`;
  return (
    <Card as="section" className="perf-card" aria-labelledby={id} data-testid={id}>
      <CardHeader id={id} title={x.title} subtitle={x.how}
                  actions={<>
                    {x.count > 0 && <Link className="link quiet sm" to={listTo(x.key)}>{`See ${x.count === 1 ? "it" : `all ${formatCount(x.count)}`} →`}</Link>}
                    <TipButton tip={x.more} about={`how ${x.title.toLowerCase()} is counted`} state={tip} />
                  </>} />
      <TipText tip={x.more} state={tip} />
      <p className="perf-answer">{answerText(x)}</p>
      {(x.count > 0 || x.key === "people") && (children || (
        <div className={"perf-body" + (chart ? " has-chart" : "")}>
          <table className="table table-numbers table-compact">
            <thead><tr><th>{x.key === "overdue" ? "Late for" : "In the period"}</th><th>{UNIT[x.key] || "Number"}</th>
              {rows.some((r) => r.share) && <th>Share</th>}</tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.key}>
                  <td>{r.label}</td>
                  <td><Behind to={listTo(x.key, { part: r.key })} label={r.label}>{r.value ? r.text : "0"}</Behind></td>
                  {rows.some((q) => q.share) && <td>{r.share}</td>}
                </tr>
              ))}
            </tbody>
            {x.key === "cost" && <tfoot><tr><td>In all</td><td>{money(x.total)}</td></tr></tfoot>}
          </table>
          {chart && (
            <div className="perf-chart">
              <Plot data={chart.data} layout={chart.layout} label={`${x.title} by month`} download={`${x.title} by month`} />
              {chart.caption && <p className="text-muted xs m-0">{chart.caption}</p>}
            </div>
          )}
        </div>
      ))}
      {x.unjudged?.length > 0 && (
        <p className="text-muted sm m-0">Couldn&apos;t be judged: {x.unjudged.map((u, i) => (
          <span key={u.reason}>{i > 0 && "; "}{u.reason.charAt(0).toLowerCase() + u.reason.slice(1)} (<Link to={listTo(x.key, { key: u.reason })}>{formatCount(u.visits)}</Link>)</span>
        ))}.</p>
      )}
      {x.left_out && (
        <p className="text-muted sm m-0"><Link to={listTo(x.key, { part: "unnamed" })}>{x.left_out.what}</Link>{x.left_out.rest}</p>
      )}
      {otherNotes(x).filter((n) => !(x.unjudged?.length && n.includes("couldn't be judged"))).map((n) => <p key={n} className="text-muted sm m-0">{moneySaid(x.key, n)}</p>)}
      {x.ranking && x.count > 0 && <p className="text-muted sm m-0">{x.ranking.text}</p>}
      {chart && <Fold title="Month by month"><MonthTable x={x} months={months} listTo={listTo} /></Fold>}
    </Card>
  );
}

const UNIT = { visits: "Visits", overdue: "Number", work: "Work orders", repair: "In all", downtime: "Stopped", cost: "Cost" };

function MonthTable({ x, months, listTo }) {
  const parts = x.parts.filter((p) => p.value);
  return (
    <ScrollCue className="maint-scroll">
      <table className="table table-numbers table-compact table-pin">
        <thead><tr><th>Month</th>{parts.map((p) => <th key={p.key}>{p.label}</th>)}</tr></thead>
        <tbody>
          {months.map((m) => (
            <tr key={m.key}>
              <td className="perf-date">{m.label}{!m.whole && <span className="text-muted sm"> so far</span>}</td>
              {parts.map((p) => {
                const v = x.months[m.key]?.[p.key] || 0;
                return <td key={p.key}><Behind to={listTo(x.key, { part: p.key, month: m.key })} label={`${p.label}, ${m.label}`}>{v ? amountText(x.key, p.key, v) : "0"}</Behind></td>;
              })}
            </tr>
          ))}
        </tbody>
        <tfoot><tr><td>In all</td>{parts.map((p) => <td key={p.key}>{amountText(x.key, p.key, p.value)}</td>)}</tr></tfoot>
      </table>
    </ScrollCue>
  );
}

const FIRST = 10; // rows of a long table before "Show all"

function useFirst(rows) {
  const [all, setAll] = useState(false);
  const more = rows.length > FIRST && !all
    ? <Button variant="link" size="sm" className="quiet" onClick={() => setAll(true)}>{`Show all ${formatCount(rows.length)}`}</Button> : null;
  return [all ? rows : rows.slice(0, FIRST), more];
}

// Deferred and skipped: each reason as it was given, with how many of each.
export function Reasons({ x, listTo }) {
  const [rows, more] = useFirst(x.reasons);
  const parts = x.parts.filter((p) => p.value);
  return (
    <>
      <ScrollCue className="maint-scroll">
        <table className="table table-numbers table-compact">
          <thead><tr><th>Reason</th>{parts.map((p) => <th key={p.key}>{p.label}</th>)}</tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key}>
                <td className="perf-words">{r.reason}</td>
                {parts.map((p) => <td key={p.key}><Behind to={listTo("deferred", { part: p.key, key: r.key })} label={`${r.reason}, ${p.label}`}>{formatCount(r[p.key])}</Behind></td>)}
              </tr>
            ))}
          </tbody>
          <tfoot><tr><td>In all</td>{parts.map((p) => <td key={p.key}><Behind to={listTo("deferred", { part: p.key })} label={p.label}>{formatCount(p.value)}</Behind></td>)}</tr></tfoot>
        </table>
      </ScrollCue>
      {more}
    </>
  );
}

export function PartsUsed({ x, listTo }) {
  const [rows, more] = useFirst(x.listed);
  return (
    <>
      <ScrollCue className="maint-scroll">
        <table className="table table-numbers table-compact">
          <thead><tr><th>Part</th><th>Used</th><th>Work orders</th><th>Cost</th></tr></thead>
          <tbody>
            {rows.map((p) => (
              <tr key={p.key}>
                <td className="perf-words">{p.name}{p.number ? <span className="text-muted sm"> {p.number}</span> : null}</td>
                <td><Behind to={listTo("parts", { key: p.key })} label={`${p.name}, used`}>{formatDecimals(p.quantity, { max: 2 })}</Behind></td>
                <td>{formatCount(p.jobs)}</td>
                <td>{p.no_price ? <>{p.cost ? money(p.cost) : "No price"}{p.cost ? <span className="cell-range text-muted sm">{plural(p.no_price, "line")} with no price</span> : null}</> : money(p.cost)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot><tr><td>In all</td><td /><td /><td>{money(x.total)}</td></tr></tfoot>
        </table>
      </ScrollCue>
      {more}
    </>
  );
}

// How much of the time each asset wasn't stopped, and how often it failed; its name opens it on its own.
export function AvailabilityTable({ x, within, listTo, placeTo }) {
  const [rows, more] = useFirst(x.listed);
  return (
    <>
      <ScrollCue className="maint-scroll">
        <table className="table table-numbers table-pin">
          <thead><tr><th>Asset</th>{UP_COLUMNS.map((c) => <th key={c.key}>{c.label}<span className="th-unit">{c.unit}</span></th>)}</tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td title={r.path}>{r.id === within?.id ? r.name : <Link className="lib-name" to={placeTo({ kind: r.kind, id: r.id })}>{r.name}</Link>}
                  {r.retired && <span className="text-muted sm"> (retired)</span>}
                  {r.path !== r.name && <span className="cell-range text-muted sm">{r.path.slice(0, -r.name.length - 3)}</span>}</td>
                {UP_COLUMNS.map((c) => {
                  const text = c.text(r, x.fewest);
                  return <td key={c.key}>{c.part && text ? <Behind to={listTo(x.key, { part: c.part, key: r.id })} label={`${r.name}, ${c.label.toLowerCase()}`}>{text}</Behind>
                    : /^\D/.test(text) && !text.startsWith(">") ? <span className="text-muted sm">{text}</span> : text || <span title="None in this period">—</span>}</td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollCue>
      {more}
    </>
  );
}

// Who did the work: each person's hours, and the work orders they lead. Work with nobody named comes last.
export function PeopleTable({ people, listTo }) {
  const [rows, more] = useFirst(people);
  return (
    <>
      <ScrollCue className="maint-scroll">
        <table className="table table-numbers table-pin">
          <thead><tr><th>Person</th>{PERSON_COLUMNS.map((c) => <th key={c.key}>{c.label}<span className="th-unit">{c.unit}</span></th>)}</tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key}>
                <td>{r.key === "nobody" ? <span className="text-muted sm">{r.name}</span> : r.name}
                  {r.note && <span className="text-muted sm"> ({r.note})</span>}</td>
                {PERSON_COLUMNS.map((c) => <td key={c.key}><Behind to={listTo(c.key, { part: c.part, person: r.key })} label={`${r.name}, ${c.label.toLowerCase()}`}>{c.text(r)}</Behind></td>)}
              </tr>
            ))}
          </tbody>
          <tfoot><tr><td>In all</td>{PERSON_COLUMNS.map((c) => <td key={c.key}>{c.sum(people)}</td>)}</tr></tfoot>
        </table>
      </ScrollCue>
      {more}
    </>
  );
}

// The same figures for each asset or place just under the one asked about; its name opens it on its own.
//   within   what's asked about ({id, name}), whose own row isn't a way further down
export function AssetTable({ assets, total, within, listTo, placeTo }) {
  const [rows, more] = useFirst(assets);
  return (
    <>
      <ScrollCue className="maint-scroll">
        <table className="table table-numbers table-pin">
          <thead><tr><th>Asset or place</th>{ASSET_COLUMNS.map((c) => <th key={c.key}>{c.label}<span className="th-unit">{c.unit}</span></th>)}</tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td>
                  {r.id === within?.id ? <>{r.name} <span className="text-muted sm">itself</span></>
                    : r.kind === "item" ? <Link className="lib-name" to={`/asset-register/items/${r.id}`}>{r.name}</Link>
                      : <Link className="lib-name" to={placeTo({ kind: r.kind, id: r.id })}>{r.name}</Link>}
                  {r.retired && <span className="text-muted sm"> (retired)</span>}
                </td>
                {ASSET_COLUMNS.map((c) => <td key={c.key}><Behind to={listTo(c.key, { part: c.part, asset_id: r.id })} label={`${r.name}, ${c.label.toLowerCase()}`}>{c.text(r)}</Behind></td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollCue>
      {more}
      {!more && total > assets.length && <p className="text-muted sm m-0">The first {formatCount(assets.length)} of {formatCount(total)}. The Excel export has the same; ask about one place to see the rest.</p>}
    </>
  );
}
