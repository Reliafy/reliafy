import { Suspense, lazy, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { getClassForecasts, getPositionClasses } from "../api.js";
import { useRoles } from "../RolesProvider.jsx";
import { formatCount, formatExpected } from "../format.js";
import { EXPLORER_PARTS_CLASSES_TABS, tabPlace } from "../explorerTabs.js";
import { classesPath } from "../redirects.js";
import Loading from "./ui/Loading.jsx";
import Section from "./ui/Section.jsx";
import SectionToolbar, { countText } from "./SectionToolbar.jsx";
import { RowActions } from "./LibRows.jsx";
import "./ClassForecastList.css";
import EmptyState from "./ui/EmptyState.jsx";
import { familyName } from "../libraryModels.js";
import Panel from "./Panel.jsx";
// The class's whole forecast (the class page's own card), read only when a row is opened.
const ForecastCard = lazy(() => import("../views/MaintenanceLists.jsx").then((mod) => ({ default: mod.ForecastCard })));

// The position classes with a fitted life model, each with its expected
// failures over the next 12 months, under Forecasts. A class with no model of its own whose positions
// each carry a saved life (own_lives: 512 door engines on one data-sheet life) is listed too, and its row
// opens those positions' forecast, from the asset they're in. A row opens the class's
// whole forecast under the list (?class=<key>: the periods, the positions most at
// risk, the spares and the budget), and the forecast can be changed there; the
// same row again, or Close, puts it away. Nothing without Reliafy Maintenance.
// While the Explorer's Classes tab is switched off (EXPLORER_PARTS_CLASSES_TABS),
// a class address lands on an Explorer with no Classes tab, so nothing here
// links to one.
export default function ClassForecastList() {
  const { has } = useRoles();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const open = params.get("class") || "";
  const openRef = useRef(null);
  const setOpen = (key) => {
    const next = new URLSearchParams(params);
    if (key && key !== open) next.set("class", key);
    else next.delete("class");
    setParams(next, { replace: true });
  };
  useEffect(() => {
    if (open) openRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [open]);
  const [classes, setClasses] = useState(null);
  const [forecasts, setForecasts] = useState({});
  useEffect(() => {
    if (!has.maintenance) return undefined;
    let alive = true;
    getPositionClasses()
      .then((d) => {
        const listed = (d.classes || []).filter((c) => c.model || c.own_lives);
        const fitted = listed.filter((c) => c.model);
        if (!alive) return;
        setClasses(listed);
        if (!fitted.length) return;
        // By its key: a design class's label (product › … › position) can change.
        // One read for every class: the server reads the register once for them all.
        const keys = fitted.map((c) => c.class_key || c.position_class);
        getClassForecasts(keys)
          .then((d) => alive && setForecasts(Object.fromEntries(keys.map((k) => [k, d?.forecasts?.[k] || { error: true }]))))
          .catch(() => alive && setForecasts(Object.fromEntries(keys.map((k) => [k, { error: true }]))));
      })
      .catch(() => alive && setClasses([]));
    return () => {
      alive = false;
    };
  }, [has.maintenance]);
  if (!has.maintenance) return null;
  const linked = EXPLORER_PARTS_CLASSES_TABS;

  const opened = classes?.find((c) => (c.class_key || c.position_class) === open);
  const nFitted = (classes || []).filter((c) => c.model).length;
  const cell = (name) => {
    const f = forecasts[name];
    if (!f) return <Loading inline label="Calculating…" />;
    if (f.error) return <span className="text-muted sm">Couldn't work it out: open it to see why</span>;
    if (!f.n_forecast) return <span className="text-muted sm">{f.headline}</span>;
    return `${formatExpected(f.expected, { approx: true })} in 12 months`;
  };

  return (
    <Section className="ruled section-more" headingLevel={2} title="Position classes"
             aside={linked && <Link className="link quiet sm section-all" to={classesPath()}>All classes →</Link>}>
        {classes === null ? (
          <Loading />
        ) : classes.length === 0 ? (
          <EmptyState inline>
            No class has a fitted life model yet. {linked
              ? <>Fit one from a class&apos;s pooled life data on its <Link to={classesPath()}>Classes</Link> page.</>
              : <>Fit one from a class&apos;s pooled life data in the Explorer&apos;s {tabPlace("models")}.</>}
          </EmptyState>
        ) : (
          <>
          <SectionToolbar count={countText(classes.length, classes.length, nFitted === classes.length
            ? ["class with a fitted model", "classes with a fitted model"] : ["class with a life model", "classes with a life model"])} />
          <div className="lib list-rows">
            <table className="table">
              <thead>
                <tr>
                  <th style={{ width: "34%" }}>Class</th>
                  <th className="lib-opt" style={{ width: 90 }}>Positions</th>
                  <th>Expected failures</th>
                  <th className="lib-opt">Model</th>
                  <th><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {classes.map((c) => (
                  <tr key={c.class_key || c.position_class} className="is-clickable"
                      aria-current={(c.class_key || c.position_class) === open ? "true" : undefined}
                      onClick={() => setOpen(c.class_key || c.position_class)}>
                    <td>
                      <button type="button" className="link quiet lib-name" aria-expanded={(c.class_key || c.position_class) === open}
                              onClick={(e) => { e.stopPropagation(); setOpen(c.class_key || c.position_class); }}>
                        {c.position_class}
                      </button>
                    </td>
                    <td className="lib-n lib-opt">{c.positions}</td>
                    <td className="lib-n">{c.model ? cell(c.class_key || c.position_class)
                      : <span className="text-muted sm">On its positions, not the class</span>}</td>
                    <td className="text-muted sm lib-opt">{c.model ? familyName(c.model.distribution) || "—" : c.own_lives.lives[0].name || "—"}</td>
                    <RowActions name={c.position_class}
                                onOpen={() => setOpen(c.class_key || c.position_class)}
                                actions={linked ? [{ id: "class", label: "Open its class page", onSelect: () => navigate(classesPath()) }] : []} />
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          </>
        )}
      {/* A class with no fitted model isn't in the list: opened by its address, its card says why. */}
      {open && classes && (
        <div ref={openRef} className="class-forecast-open">
          <div className="maint-row">
            <button type="button" className="secondary sm" onClick={() => setOpen(null)}>
              Close {opened?.position_class || open}
            </button>
          </div>
          {opened && !opened.model ? <OwnLives cls={opened} /> : (
            <Suspense fallback={<Loading card />}>
              <ForecastCard key={open} name={open} label={opened?.position_class || open} />
            </Suspense>
          )}
        </div>
      )}
    </Section>
  );
}

// A class with no model fitted to its pooled history, whose positions each carry a saved life: which, on how
// many, and the way to their forecast (failures and spares), from the asset that holds them.
function OwnLives({ cls }) {
  const { positions, lives, from, root } = cls.own_lives;
  const q = from ? `?from=position:${from.id}${root ? `&root=${root.id}` : ""}` : "";
  return (
    <Panel.Section title={`${cls.position_class}: life models on its positions`} headingLevel={2} page>
      <ul className="m-0">
        {lives.slice(0, 6).map((l) => (
          <li key={l.model_id}><Link to={`/models/${l.model_id}`}>{l.name || "A saved model"}</Link>: {formatCount(l.positions)} of {formatCount(cls.positions)} positions</li>
        ))}
        {lives.length > 6 && <li className="text-muted sm">and {formatCount(lives.length - 6)} more models</li>}
      </ul>
      {from ? (
        <p className="mt-2 mb-0">
          Forecast for {from.name} and everything in it: <Link to={`/forecasts/spares${q}`}>Failures and spares</Link>{" · "}
          <Link to={`/forecasts/hours${q}`}>Hours</Link>{" · "}<Link to={`/forecasts/costs${q}`}>Costs</Link>
        </p>
      ) : <p className="mt-2 mb-0">Its {formatCount(positions)} positions sit under no one asset: open Forecast on each asset for its failures and spares.</p>}
      <p className="text-muted sm mt-2 mb-0">No model is fitted to the class&apos;s own pooled history, so there is no forecast for the class as one.</p>
    </Panel.Section>
  );
}
