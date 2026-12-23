import { Suspense, lazy, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { getClassForecast, getPositionClasses } from "../api.js";
import { expectedTitle, formatExpected, formatNumber, formatPercent } from "../format.js";
import { classForecastGroups, horizonText, scopedForecast } from "../maintenanceForecast.js";
import { partForecastLink, sparesForecastLink } from "../explorerTabs.js";
import ResultSummary from "./ui/ResultSummary.jsx";
import Loading from "./ui/Loading.jsx";
import Callout from "./ui/Callout.jsx";
import ClassOwnLives from "./ClassOwnLives.jsx";

import Card from "./ui/Card.jsx";
// An item class's Forecast and Spares tabs, beside the Explorer's tree arranged by Classes.
// A forecast is a position class's (its fitted life model, from its own history: the
// class forecast, GET /api/maintenance/classes/forecast), so both tabs work through the
// position classes of this class's positions in the tree on show (an asset opened: its own).
//
// Forecast: the failures expected at this class's positions, added up from each position's
// own expected failures (expectations add), with each position as a row and the ones that
// can't be forecast said with why. Nothing from positions outside the tree on show.
// Spares: the class page's spares card (MaintenanceLists ForecastCard, show "spares") for each
// position class. Stock is shared across the register, so the demand is the position class's
// and the card says so.

const ForecastCard = lazy(() => import("../views/MaintenanceLists.jsx").then((m) => ({ default: m.ForecastCard })));
const loading = <Loading />;
const forecastsPath = (key) => `/forecasts?class=${encodeURIComponent(key)}`;

// The positions not forecast, one line per reason: [[reason, names]].
function byReason(missing) {
  const out = new Map();
  for (const m of missing) {
    const r = /[.!?]$/.test(m.reason) ? m.reason : `${m.reason.charAt(0).toUpperCase()}${m.reason.slice(1)}.`;
    if (!out.has(r)) out.set(r, []);
    out.get(r).push(m.position.name || "(no name)");
  }
  return [...out];
}

// A class with no model of its own still has its positions' models counted, on the Spares forecast of
// the asset opened (`within`; none while that's a place rather than a position).
function AssetSpares({ display, within }) {
  const asset = display?.rows?.get(within);
  if (asset?.type !== "pos") return null;
  return <p>From the positions&apos; own models: <Link to={sparesForecastLink({ position: within, root: within })}>Spares forecast of {asset.ref?.name || "this asset"}</Link></p>;
}

// With an MTBF or a data-sheet life and no fitted model: the part worked out on the quick Spares forecast, its name
// and how many are fitted taken along.
function TypedLife({ part, units, which = "fitted" }) {
  return <p>From an MTBF or a data-sheet life: <Link to={partForecastLink(part, units)}>Spares forecast for {part}</Link> ({formatNumber(units)} {which})</p>;
}

// Where the parts' stock is kept, for a class the forecast has no stock figures for: a part's stock, lead time and
// least to keep are its own, opened from the Parts list of a position that uses it.
function StockPlace({ positions }) {
  const at = positions[0];
  if (!at) return null;
  return <p>Stock, lead time and how many to keep are set on the part, from a position&apos;s Parts list:{" "}
    <Link to={`/asset-register/positions/${at.id}#parts`}>Parts of {at.name || "this position"}</Link>
    {positions.length > 1 && ` (the first of ${formatNumber(positions.length)} positions)`}</p>;
}

function useGroups(display, row) {
  return useMemo(() => classForecastGroups(display, row), [display, row]);
}

export function ClassForecastTab({ row, display, onSelect, within = null }) {
  const { groups, none, count } = useGroups(display, row);
  const [reads, setReads] = useState({});
  const keys = groups.map((g) => g.key).join("\n");
  useEffect(() => {
    let live = true;
    setReads({});
    for (const key of keys ? keys.split("\n") : []) {
      getClassForecast(key)
        .then((f) => live && setReads((s) => ({ ...s, [key]: f })))
        // The reason in words, as the server writes it for people ("… has no fitted life model yet …").
        .catch((e) => live && setReads((s) => ({ ...s, [key]: { error: String(e?.message || "") || true } })));
    }
    return () => { live = false; };
  }, [keys]);
  const f = scopedForecast(groups, reads);
  const name = row.ref?.name || "this class";

  if (!count) return <p className="text-muted">No position here has an item of this class fitted.</p>;
  if (!groups.length) {
    return (
      <p className="text-muted">None of these {formatNumber(count)} positions has a position class, so there's nothing to forecast them from.
        Give each a position class (what duty it does) when you edit it, then fit the class's life model.</p>
    );
  }
  if (f.pending) return <p className="text-muted">Working out the forecast…</p>;

  const horizon = f.period ? horizonText(f.periods, f.period) : "";
  const missing = [...f.missing, ...none.map((p) => ({ position: p, reason: "no position class" }))];
  const stats = [
    f.rows.length > 0 && { label: `Expected failures, next ${horizon}`, value: formatExpected(f.expected, { approx: true }), title: expectedTitle(f.expected) },
    { label: `${name} positions forecast`, value: f.rows.length < count ? `${formatNumber(f.rows.length)} of ${formatNumber(count)}` : formatNumber(count) },
  ];

  // A position class whose model was fitted on other records than today's: said beside its numbers.
  const outOfDate = groups.filter((g) => reads[g.key]?.model?.out_of_date);
  return (
    <div className="cf">
      {outOfDate.map((g) => (
        <Callout key={g.key} tone="warning" title={`${g.label}: model out of date`}>
          {reads[g.key].model.out_of_date.text}. Refit the class's model to forecast from today's records.
        </Callout>
      ))}
      <ResultSummary stats={stats}>
        Each position's expected failures come from its position class's life model, fitted to that class's own history,
        and are added up here. The whole position class, with its likely range and budget, is on Forecasts.
      </ResultSummary>
      {f.rows.length > 0 && (
        <Card as="section" className="cf-card" aria-label="Positions forecast">
          <div className="maint-scroll"><table className="table">
            <thead><tr><th>Position</th><th>Position class</th><th>Item</th><th className="num">Chance it fails next {f.period}</th><th className="num">Failures in {horizon}</th></tr></thead>
            <tbody>
              {f.rows.map((r) => (
                <tr key={r.position.id}>
                  <td><button type="button" className="link quiet cf-pos" title="Show this position in the tree"
                              onClick={() => onSelect?.(r.position.id)}>{r.position.name || "(no name)"}</button></td>
                  <td className="text-muted sm">{r.label}</td>
                  <td>{r.item?.name || "—"}</td>
                  <td className="num">{formatPercent(r.prob_next_period)}</td>
                  <td className="num" title={expectedTitle(r.expected_failures)}>{formatExpected(r.expected_failures, { sig: 2, approx: true })}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        </Card>
      )}
      {missing.length > 0 && (
        <div className="text-muted">
          {byReason(missing).map(([reason, names]) => (
            <p key={reason}>Not forecast: {names.slice(0, 8).join(", ")}{names.length > 8 ? ` and ${names.length - 8} more` : ""}. {reason}</p>
          ))}
        </div>
      )}
      {groups.some((g) => reads[g.key]?.error) && <AssetSpares display={display} within={within} />}
      {/* Forecasts lists the position classes with a fitted model: link those alone. */}
      {groups.some((g) => reads[g.key]?.n_forecast) && <p className="text-muted">
        On Forecasts:{" "}
        {groups.filter((g) => reads[g.key]?.n_forecast).map((g, i) => (
          <span key={g.key}>{i > 0 && " · "}<Link to={forecastsPath(g.key)}>{g.label}</Link></span>
        ))}
      </p>}
    </div>
  );
}

export function ClassSparesTab({ row, display, within = null }) {
  const { groups, none, count } = useGroups(display, row);
  const name = row.ref?.name || "this class";
  // The classes with no fitted model whose positions carry lives of their own: forecast from the asset, not refused.
  const [own, setOwn] = useState(null);
  const any = groups.length > 0;
  useEffect(() => {
    if (!any) return undefined;
    let live = true;
    getPositionClasses()
      .then((d) => live && setOwn(new Map((d.classes || []).filter((c) => c.own_lives && !c.model).map((c) => [c.class_key || c.position_class, c]))))
      .catch(() => live && setOwn(new Map())); // each card then says its own reason
    return () => { live = false; };
  }, [any]);
  if (!count) return <p className="text-muted">No position here has an item of this class fitted.</p>;
  if (!groups.length) {
    return (
      <>
        <p className="text-muted">None of these positions has a position class, and the forecast here comes from a position class&apos;s life model. Set one
          with a position&apos;s Edit, or in an import&apos;s Position class column.</p>
        <TypedLife part={name} units={none.length} />
        <StockPlace positions={none} />
      </>
    );
  }
  if (!own) return loading;
  const rest = groups.filter((g) => !own.has(g.key));
  // Their forecast is the asset's on show, where one is open (a place has none).
  const open = display?.rows?.get(within);
  const asset = open?.type === "pos" ? { id: within, name: open.ref?.name || "this asset" } : null;
  return (
    <div className="cf">
      {groups.filter((g) => own.has(g.key)).map((g) => {
        const cls = own.get(g.key);
        const bare = (cls.positions || 0) - cls.own_lives.positions;
        return (
          <ClassOwnLives key={g.key} cls={cls} label={g.label} spares at={asset}>
            {bare > 0 && <TypedLife part={g.label} units={bare} which="with no life model" />}
            <StockPlace positions={g.positions} />
          </ClassOwnLives>
        );
      })}
      {rest.length > 0 && <p className="cf-answer">The spare parts on the parts lists of the {name} positions, by position class: what's usable in stock,
        what will be needed and whether stock covers it. It needs a life model fitted to the position class's own history. With an MTBF
        or a data-sheet life instead, use the <Link to="/forecasts/spares">Spares forecast</Link>: it takes one, with your lead time.</p>}
      <Suspense fallback={loading}>
        {rest.map((g) => (
          <ForecastCard key={g.key} name={g.key} label={g.label} show="spares" refused={<><TypedLife part={g.label} units={g.positions.length} /><StockPlace positions={g.positions} /></>}
                        note={`Stock is shared across the register, so the demand counts every “${g.label}” position, not only the ${formatNumber(g.positions.length)} here.`} />
        ))}
      </Suspense>
      {none.length > 0 && (
        <p className="text-muted">Left out, with no position class: {none.slice(0, 12).map((p) => p.name || "(no name)").join(", ")}
          {none.length > 12 ? ` and ${none.length - 12} more` : ""}.</p>
      )}
    </div>
  );
}
