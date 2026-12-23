import { Suspense, lazy, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { getClassForecasts, getPositionClasses } from "../api.js";
import { useRoles } from "../RolesProvider.jsx";
import { formatExpected } from "../format.js";
import { EXPLORER_PARTS_CLASSES_TABS, tabPlace } from "../explorerTabs.js";
import { classesPath } from "../redirects.js";
import Loading from "./ui/Loading.jsx";
import Section from "./ui/Section.jsx";
import SectionToolbar, { countText } from "./SectionToolbar.jsx";
import { RowActions } from "./LibRows.jsx";
import "./ClassForecastList.css";
import EmptyState from "./ui/EmptyState.jsx";
import { familyName } from "../libraryModels.js";
// The class's whole forecast (the class page's own card), read only when a row is opened.
const ForecastCard = lazy(() => import("../views/MaintenanceLists.jsx").then((mod) => ({ default: mod.ForecastCard })));

// The position classes with a fitted life model, each with its expected
// failures over the next 12 months, under Forecasts. A row opens the class's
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
        const fitted = (d.classes || []).filter((c) => c.model);
        if (!alive) return;
        setClasses(fitted);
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
          <SectionToolbar count={countText(classes.length, classes.length, ["class with a fitted model", "classes with a fitted model"])} />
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
                    <td className="lib-n">{cell(c.class_key || c.position_class)}</td>
                    <td className="text-muted sm lib-opt">{familyName(c.model.distribution) || "—"}</td>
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
              Close {classes.find((c) => (c.class_key || c.position_class) === open)?.position_class || open}
            </button>
          </div>
          <Suspense fallback={<Loading card />}>
            <ForecastCard key={open} name={open} label={classes.find((c) => (c.class_key || c.position_class) === open)?.position_class || open} />
          </Suspense>
        </div>
      )}
    </Section>
  );
}
