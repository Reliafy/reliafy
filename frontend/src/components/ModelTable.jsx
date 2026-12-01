import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import TwoClockLife from "./TwoClockLife.jsx";
import { clockWords } from "../twoClocks.js";
import { Link, useLocation } from "react-router-dom";
import {
  createModelFromParams, createWearProcessFromParams, getMaintenancePosition, getPositionModel, getPositionModelUses, linkPositionModel,
  listAltModels, listDegradationModels, listJointModels, listModels,
  setPositionModelUsageRate,
  listMeasurementPoints, listPositionModels, listRbds, listRecurrentModels, unlinkPositionModel, updateModelParams,
} from "../api.js";
import Chip from "./ui/Chip.jsx";
import Field from "./ui/Field.jsx";
import { Checkbox, Radio, Select, TextInput } from "./ui/Controls.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import Modal from "./Modal.jsx";
import ExponentialLifeField from "./ExponentialLifeField.jsx";
import WearFields from "./WearFields.jsx";
import Plot from "./Plot.jsx";
import PredictionResult from "./PredictionResult.jsx";
import { predictionPath } from "../predictions.js";
import { CloseIcon, ExpandIcon, ShrinkIcon } from "./icons.jsx";
import { ACCENT, BAND_FILL } from "../plotTheme.js";
import { saveErrorText } from "../confirm.js";
import { optimisePath, setsLine } from "../taskOptimise.js";
import { explorerHere } from "../products.js";
import {
  MODEL_COLUMNS, b10Text, boundsLabel, countsText, enteredParams, enteredStart, fmt, forText, headline,
  isLifeModelLink, meanText, rowActions, unitWord, usedText, withBounds, ASSIGN_KINDS, assignGroups, sameNamed,
} from "../explorerModels.js";
import { strategyHeadline } from "../positionStrategy.js";
import "./MeasurementTable.css";
import "./ModelTable.css";
import LibraryRecordPicker, { PickedRecord } from "./LibraryRecordPicker.jsx";
import ClassCosts from "./ClassCosts.jsx";
import { adjustRequest } from "../modelAdjust.js";
import { CALENDAR_LIFE_UNITS, LIFE_UNITS, counterClock, listedUnit, unitChoices, unitWordsOf } from "../lifeUnits.js";
import { paramLabel } from "../paramLabels.js";
import { ENTERED_SOURCES, enteredNotes, paramsMissing } from "../enteredSource.js";

// The Explorer's Modelling tab is the tree with each position's life models in it
// (explorerModels.js), like the RCM and Measurements tabs. This file has what the page
// needs for it: the read of every attached model; each row's cells; its phone line;
// the details beside the table for a row picked (the plot, the parameters with bounds,
// the data behind it, what uses it, notes); and the dialogs that attach a model (assign a saved
// one, the class's) and take one off. Fitting is the fit pane (FitLifeModel.jsx).

export { MODEL_COLUMNS } from "../explorerModels.js";
export { MODEL_TREE_HEAD } from "../explorerModels.js";

// Every attached model, read when the tab is on (and again on `load`); `within`: one asset's only.
// load(positionId): read every link again; given the position just changed (a model attached or
// taken off), its own rows are read first and put in at once (the whole asset's read can take
// seconds), and until they are, `pending` has it, so the tab says it's updating rather than "No
// model … yet". An older read that lands after a newer one is dropped.
export function useTreeModels({ on, within = null }) {
  const [state, setState] = useState({ links: null, classModels: null, error: null });
  const [pending, setPending] = useState(() => new Set());
  const seq = useRef(0);
  const load = useCallback((positionId = null) => {
    const n = ++seq.current;
    const pid = typeof positionId === "string" && positionId ? positionId : null;
    if (pid) {
      setPending((s) => new Set(s).add(pid));
      listPositionModels([pid])
        .then((d) => setState((s) => (s.links ? {
          ...s, links: [...s.links.filter((l) => l.position_id !== pid), ...(d.links || []).filter((l) => l.position_id === pid)],
        } : s)), () => {})
        .finally(() => setPending((s) => { const x = new Set(s); x.delete(pid); return x; }));
    }
    return listPositionModels(null, { within })
      .then((d) => { if (n === seq.current) setState({ links: d.links || [], classModels: d.class_models || {}, error: null }); })
      .catch((e) => { if (n === seq.current) setState((s) => ({ ...s, error: e.message })); });
  }, [within]);
  useEffect(() => { if (on) load(); }, [on, load]);
  // classModels: {class name: {model_id, failures, failures_now}}, the classes with a fitted model.
  return { links: state.links, classModels: state.classModels, error: state.error, load, pending };
}

const QUALITY_TONE = { success: "success", warning: "warning", danger: "danger", neutral: "neutral" };

// One cell of a model row (the tree row `r`, its link r.ref.link).
export function ModelCell({ r, col }) {
  const link = r.ref.link;
  // A model's Strategy row: what was saved for it there.
  if (r.ref.strategy) {
    if (col.id === "kind") return <Chip tone="neutral" className="pk-kind">Strategy</Chip>;
    if (col.id === "numbers") {
      const text = strategyHeadline(r.ref.saved);
      return <span className="ml-num" title={text}>{text}</span>;
    }
    if (col.id === "source") return <span className="ml-src">{r.ref.saved.length} saved</span>;
    return <span className="rw-blank" />;
  }
  const model = link.model;
  if (!model) {
    return col.id === "kind" ? <Chip tone="warning" title="The saved model was deleted, or isn't yours to open any more">Missing</Chip>
      : col.id === "source" ? <span className="ml-src" title={link.source_text}>{link.source_text}</span> : <span className="rw-blank">—</span>;
  }
  switch (col.id) {
    case "kind":
      return (
        <span className="ml-kind">
          <Chip tone={model.family === "life" ? "accent" : "neutral"} className="pk-kind">{model.kind || "Model"}</Chip>
          {link.in_use && r.ref.many && <Chip tone="success" className="ml-inuse" title="The position's model in use: what its roll-up, the RCM and a parent's RBD take">In use</Chip>}
        </span>
      );
    case "source":
      return (
        <span className="ml-src" title={`${link.source_text}. For: ${forText(link)}.`}>
          {link.source_text}
          {link.failure_modes?.length > 0 && <span className="rw-sum">For: {forText(link)}</span>}
        </span>
      );
    case "numbers": {
      const text = headline(model);
      return text ? <span className="ml-num" title={text}>{text}</span> : <span className="rw-blank">—</span>;
    }
    case "mean": return <span className="ml-num">{meanText(model)}</span>;
    case "b10": return <span className="ml-num" title={(model.numbers || []).find((n) => n.id === "b10")?.note || undefined}>{b10Text(model)}</span>;
    case "quality":
      return (
        <span className="ml-q">
          {link.stale ? <Chip tone="warning" title={link.stale}>Stale</Chip>
            : link.unit_check ? <Chip tone="warning" title={link.unit_check}>Check unit</Chip>
            : model.quality?.word ? <Chip tone={QUALITY_TONE[model.quality.tone] || "neutral"} title={model.quality.why}>{model.quality.word}</Chip> : null}
          <span className="rw-sum">{countsText(model)}</span>
        </span>
      );
    case "used": {
      const text = usedText(link);
      return text ? <span>{text}</span> : <span className="rw-blank">—</span>;
    }
    default: return null;
  }
}

// A row's second line on a phone: its kind and headline; the quality as its chip.
export function modelPhoneRow(r, rollup) {
  if (r.type !== "pmodel") return { line: rollup || "", status: null };
  if (r.ref.strategy) return { line: strategyHeadline(r.ref.saved), status: null };
  const link = r.ref.link;
  const model = link.model;
  if (!model) return { line: link.source_text, status: <Chip tone="warning">Missing</Chip> };
  return {
    line: [model.kind, headline(model) || meanText(model)].filter((x) => x && x !== "—").join(" · "),
    status: link.stale ? <Chip tone="warning" title={link.stale}>Stale</Chip>
      : link.unit_check ? <Chip tone="warning" title={link.unit_check}>Check unit</Chip>
      : model.quality?.word ? <Chip tone={QUALITY_TONE[model.quality.tone] || "neutral"} title={model.quality.why}>{model.quality.word}</Chip> : null,
  };
}

export const modelRowActions = (r, opts) => rowActions(r, opts);

// The plot: reliability (with its 90% bounds, or a Bayesian update's credible band) or hazard over age, or a repairable
// model's expected failures so far.
function ModelPlot({ curves, unit, name }) {
  const [on, setOn] = useState("sf");
  if (!curves) return <p className="rim-tquiet">No plot for this kind of model here: open it in Models.</p>;
  const u = unitWord(unit);
  const xTitle = `Age${u ? ` (${u})` : ""}`;
  if (curves.mcf) {
    return (
      <Plot data={[{ x: curves.x, y: curves.mcf, mode: "lines", line: { color: ACCENT, width: 2 }, name: "Expected failures" }]}
            layout={{ height: 240, xaxis: { title: { text: xTitle } }, yaxis: { title: { text: "Expected failures so far" }, rangemode: "tozero" } }}
            download={`${name} — expected failures`} />
    );
  }
  const hazard = on === "hf" && curves.hf;
  const traces = [];
  if (!hazard && curves.sf_lower && curves.sf_upper) {
    traces.push({ x: curves.x, y: curves.sf_upper, mode: "lines", line: { width: 0 }, hoverinfo: "skip", showlegend: false });
    const band = curves.band?.kind === "credible" ? `${Math.round(curves.band.level * 100)}% credible band`
      : `${Math.round((curves.band?.level ?? 0.9) * 100)}% bounds`;
    traces.push({ x: curves.x, y: curves.sf_lower, mode: "lines", line: { width: 0 }, fill: "tonexty", fillcolor: BAND_FILL, name: band, hoverinfo: "skip" });
  }
  traces.push({ x: curves.x, y: hazard ? curves.hf : curves.sf, mode: "lines", line: { color: ACCENT, width: 2 }, name: hazard ? "Hazard rate" : curves.what || "Reliability" });
  return (
    <>
      {curves.hf && (
        <SegmentedControl size="sm" label="What to plot" value={on} onChange={setOn}
                          options={[{ value: "sf", label: "Reliability" }, { value: "hf", label: "Hazard" }]} />
      )}
      <Plot data={traces}
            layout={{ height: 240, xaxis: { title: { text: xTitle } },
              yaxis: hazard ? { title: { text: `Failures per ${u ? u.replace(/s$/, "") : "unit of time"}` }, rangemode: "tozero" }
                : { title: { text: "Reliability" }, range: [0, 1.02] } }}
            download={`${name} — ${hazard ? "hazard" : "reliability"}`} />
    </>
  );
}

// The details beside the table for a model row picked: what it says, where it came
// from, the plot, its parameters with bounds, the data behind it, what uses it and
// notes. Its actions go in the heading's "…" (onMenu).
export function ModelSide({ r, phone, expanded, onExpand, onCollapse, onClose, headingRef, onMenu, onAction, canEdit = true }) {
  const link = r.ref.link;
  const location = useLocation();
  const [state, setState] = useState({ id: null, data: null, error: null });
  const [age, setAge] = useState("");
  const askAge = link.model_type === "rbd" && Number(age) > 0 ? Number(age) : null;
  // Read again after the row's usage rate changes (a life on two clocks).
  const [nonce, setNonce] = useState(0);
  const [rateBusy, setRateBusy] = useState(false);
  useEffect(() => {
    let live = true;
    const t = setTimeout(() => getPositionModel(link.id, { age: askAge }).then((data) => live && setState({ id: link.id, data, error: null }),
      (e) => live && setState({ id: link.id, data: null, error: e.message })), askAge ? 300 : 0);
    return () => { live = false; clearTimeout(t); };
  }, [link.id, askAge, nonce]);
  const setRate = async (rate) => {
    setRateBusy(true);
    try { await setPositionModelUsageRate(link.id, rate); setNonce((n) => n + 1); } finally { setRateBusy(false); }
  };
  useEffect(() => {
    onMenu?.(rowActions(r).filter((a) => a.id !== "model-open").map((a) => ({
      ...a, id: `side-${a.id}`, onSelect: () => onAction(r, a.id),
    })));
    return () => onMenu?.(null);
  }, [link.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const d = state.id === link.id ? state.data : null;
  const model = link.model;
  const unit = model?.unit || "";
  return (
    <aside className={"rw-panel mt-panel ml-panel" + (phone ? " sheet" : "") + (expanded ? " is-expanded" : "")} aria-label="Details"
           onKeyDown={(e) => {
             if (e.key !== "Escape" || e.defaultPrevented || e.target.closest("input, textarea, select, .sel-trigger, .sel-menu")) return;
             e.stopPropagation();
             if (expanded) onCollapse(); else onClose();
           }}>
      <div className="rw-panel-top">
        <div className="rw-panel-head">
          <div className="rw-panel-kind">{model ? `Life model · ${model.kind}` : "Life model"}</div>
          <div className="rw-panel-btns">
            {!phone && (expanded ? (
              <button type="button" className="ghost sm rw-x" onClick={onCollapse} title="Show the table again, with these details beside it (Esc)" aria-label="Back to table"><ShrinkIcon /></button>
            ) : (
              <button type="button" className="ghost sm rw-x" onClick={onExpand} title="Show these details across the table, the tree kept beside them" aria-label="Expand the details"><ExpandIcon /></button>
            ))}
            <button type="button" className="ghost sm rw-x" onClick={onClose} aria-label="Close the details" title="Close (Esc)"><CloseIcon /></button>
          </div>
        </div>
        <h2 className="rw-panel-title" tabIndex={-1} ref={headingRef}>{r.ref.name}</h2>
      </div>
      <div className="rw-pbody mt-pbody ml-pbody">
        {!model ? (
          <p className="field-error">The saved model behind this is gone (deleted, or not yours to open any more). Replace it with another, or unlink it.</p>
        ) : (
          <>
            <p className="ml-lead">
              <strong>{headline(model) || meanText(model)}</strong>
              {model.quality?.word && <> · <Chip tone={QUALITY_TONE[model.quality.tone] || "neutral"} title={model.quality.why}>{model.quality.word}</Chip></>}
            </p>
            {link.stale && <p className="ml-stale" role="note">{link.stale}.</p>}
            {link.unit_check && <p className="ml-stale" role="note">{link.unit_check}</p>}
            {model.edited && <p className="rim-tquiet">{model.edited.text}.</p>}
            {canEdit && isLifeModelLink(link) && (
              // Kept on the model's panel (the offer after saving goes with the message): the same
              // model on the other motors, legs or pumps, one model kept once.
              <p className="rim-tquiet">
                <button type="button" className="link sm" onClick={() => onAction(r, "model-use-on")}>Use it on other positions too…</button>
              </p>
            )}
            <p className="rim-tquiet">{link.source_text}. For: {forText(link)}.{" "}
              {link.model_type === "rbd" ? (
                // The diagram in the RBD builder: in the table area, or on its own page.
                <>
                  <button type="button" className="link sm" onClick={() => onAction(r, "model-rbd-pane")}>Open in the pane</button>
                  {model.path && <> · <Link to={model.path}>Open full page</Link></>}
                </>
              ) : model.path && <Link to={model.path}>Open in Models</Link>}</p>
            {state.error && <p className="field-error">Couldn't read it: {state.error}</p>}
            {!d && !state.error && <p className="rim-tquiet">Reading the model…</p>}
            {d?.stress_note && <p className="rim-tquiet ml-stress">{d.stress_note}</p>}
            {link.model_type === "rbd" && <RbdDetails d={d} model={model} age={age} onAge={setAge} />}
            {d?.two_clock && (() => {
              // Two clocks: the life at this position's usage rate (its operating plan's when the plan can
              // say it, i.e. starts or runs; else set here, or the fleet's typical rate).
              const tc = d.two_clock;
              const words = clockWords(tc.at_rate?.clocks || tc.clocks || tc.usage_rate?.clocks, unit);
              const title = `At this position's ${words.rate_unit}`;
              const resetLabel = tc.usage_rate?.plan ? "Use the operating plan's rate" : "Use the fleet's typical rate";
              return (
                <section aria-label={title}>
                  <h3 className="ml-h">{title}</h3>
                  {tc.at_rate ? (
                    <TwoClockLife compact atRate={tc.at_rate} unit={unit} busy={rateBusy} clocks={words}
                                  source={{ text: tc.usage_rate?.text, kind: tc.usage_rate?.source }}
                                  onRate={setRate} onReset={() => setRate(null)} resetLabel={resetLabel} />
                  ) : (
                    <TwoClockLife compact atRate={null} unit={unit} busy={rateBusy} clocks={words}
                                  source={{ text: tc.usage_rate?.text }} onRate={setRate} />
                  )}
                </section>
              );
            })()}
            {d && !d.two_clock && <ModelPlot curves={d.curves} unit={unit} name={r.ref.name} />}
            {d?.prediction && (
              <section aria-label="The parts count">
                <h3 className="ml-h">The parts count <Link className="rw-sum" to={predictionPath(d.prediction.id)}>Open in Predictions</Link></h3>
                <PredictionResult results={d.prediction.results} name={d.prediction.name} />
              </section>
            )}
            {d?.params?.length > 0 && (
              <section aria-label="Parameters">
                <h3 className="ml-h">Parameters</h3>
                <div className="maint-scroll">
                  <table className="ml-params">
                    <thead><tr><th>Parameter</th><th className="num">{model.credible ? "Median" : "Value"}</th><th className="num">{boundsLabel(model)}</th></tr></thead>
                    <tbody>
                      {d.params.map((p) => (
                        <tr key={`${p.label}:${p.name}`} title={p.meaning || undefined}>
                          <td>{p.label ? `${p.label}: ` : ""}{p.name}</td>
                          <td className="num">{fmt(p.value)}</td>
                          <td className="num">{p.lower != null && p.upper != null ? `${fmt(p.lower)}–${fmt(p.upper)}` : "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            )}
            <section aria-label="The data behind it">
              <h3 className="ml-h">The data behind it</h3>
              <dl className="ml-dl">
                <dt>Data</dt><dd>{countsText(model) || "—"}</dd>
                <dt>Unit</dt><dd>{unit || "—"}</dd>
                <dt>Time starts</dt><dd>{d?.origin || "…"}</dd>
                {(model.numbers || []).filter((n) => n.id === "mean" || n.id === "b10").map((n) => (
                  <span key={n.id} className="ml-dlrow"><dt>{n.label}</dt><dd>{withBounds(n, model.credible_level)}
                    {n.note && <span className="rw-sum"> · {n.note}</span>}</dd></span>
                ))}
              </dl>
            </section>
          </>
        )}
        {link.position_id && (
          <section aria-label="Costs">
            <h3 className="ml-h">Costs</h3>
            <ClassCosts positionId={link.position_id} />
          </section>
        )}
        <section aria-label="Used by">
          <h3 className="ml-h">Used by</h3>
          {!link.used_by?.decisions?.length && !link.used_by?.rbds?.length && !link.used_by?.tasks?.length ? (
            <p className="rim-tquiet">Nothing links it yet. Link it as a failure mode's evidence on the RCM tab (“Based on:”).</p>
          ) : (
            <ul className="ml-used">
              {(link.used_by?.decisions || []).map((x) => (
                <li key={x.failure_mode_id}>
                  <Link to={explorerHere(location.pathname, location.search, { sel: x.failure_mode_id, tab: "rcm" })}>{x.text}</Link>
                  <span className="rw-sum"> · decision on {x.position}</span>
                </li>
              ))}
              {(link.used_by?.rbds || []).map((x) => (
                <li key={x.id}><Link to={`/systems/b/${x.id}`}>{x.name}</Link><span className="rw-sum"> · RBD block</span></li>
              ))}
              {(link.used_by?.tasks || []).map((x) => (
                <li key={`t:${x.task_id}`}>
                  <span className="rw-sum">Sets the interval of </span>
                  <Link to={optimisePath(x, location)}>{setsLine(x)}</Link>
                  {x.moved && <span className="rw-sum"> · ! refitted since: re-optimise</span>}
                </li>
              ))}
            </ul>
          )}
        </section>
        {(link.note || d?.model_notes) && (
          <section aria-label="Notes">
            <h3 className="ml-h">Notes</h3>
            {link.note && <p className="ml-note">{link.note}</p>}
            {d?.model_notes && <p className="ml-note rim-tquiet">{d.model_notes}</p>}
          </section>
        )}
      </div>
    </aside>
  );
}

// An RBD row's details: the system figures (and its reliability at an age you name), the
// placeholder warning, and every block with its model and the position it came from.
function RbdDetails({ d, model, age, onAge }) {
  const u = (model?.unit || "").toLowerCase();
  const blocks = d?.blocks || [];
  return (
    <section aria-label="The diagram" className="ml-rbd">
      {model?.placeholders?.length > 0 && (
        <p className={`ml-stale${model.placeholder_blocks?.mostly ? " is-most" : ""}`} role="note">
          {model.placeholder_blocks?.words ? `${model.placeholder_blocks.words.charAt(0).toUpperCase()}${model.placeholder_blocks.words.slice(1)}: ` : "No real life model yet: "}
          {model.placeholders.slice(0, 8).join(", ")}{model.placeholders.length > 8 ? ` and ${model.placeholders.length - 8} more` : ""}.
          The figures aren&rsquo;t real until each has one.
        </p>
      )}
      {model?.repairable && <p className="rim-tquiet">A repairable diagram: its availability is simulated on its own page.</p>}
      <Field label={`System reliability at an age${u ? ` (${u})` : ""}`} optional>
        <TextInput inputMode="decimal" value={age} onChange={(e) => onAge(e.target.value)} placeholder={u ? `An age in ${u}` : "An age"} />
      </Field>
      {d?.model?.at_age && <p className="ml-lead">{Math.round(d.model.at_age.reliability * 1000) / 10}% chance the system survives {fmt(d.model.at_age.age)} {u}.</p>}
      <h3 className="ml-h">Blocks</h3>
      <div className="maint-scroll">
        <table className="ml-params ml-blocks">
          {/* Two columns (block, model) so the narrow panel doesn't wrap each cell onto five lines;
              where the model came from and the position are on hover and for screen readers. */}
          <thead><tr><th>Block</th><th>Model</th></tr></thead>
          <tbody>
            {blocks.map((b) => {
              const where = b.placeholder ? (b.inside ? "Every block inside it is a placeholder" : "No model in use, from its class or inside it")
                : b.inside?.placeholders ? `${b.inside.placeholders} of ${b.inside.basic} blocks inside it are placeholders` : b.source || "";
              const from = b.position && b.position.name !== b.label ? `position ${b.position.name}` : "";
              const hover = [where, from].filter(Boolean).join(" · ");
              return (
                <tr key={b.id} title={hover || undefined}>
                  <td>{b.label}</td>
                  <td>
                    {b.placeholder ? <Chip tone="warning" title={b.inside ? "No block inside this sub-system has a real life model yet" : "No real life model for this position yet"}>{b.inside ? `No model (${b.inside.placeholders} of ${b.inside.basic})` : "No model"}</Chip>
                      : b.inside?.placeholders ? <>{b.model} <Chip tone="warning">{b.inside.placeholders} of {b.inside.basic} placeholders</Chip></> : b.model}
                    {hover && <span className="sr-only">. {hover}</span>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

// "Link an existing RBD…": the user's diagrams and the samples. Linked, it opens in the table area.
export function RbdLinkModal({ position, onClose, onDone }) {
  const [list, setList] = useState(null);
  const [chosen, setChosen] = useState(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  useEffect(() => { listRbds().then((d) => setList(d.rbds || d.items || []), () => setList([])); }, []);
  const save = async () => {
    setBusy(true);
    try {
      const made = await linkPositionModel(position.id, { rbd_id: chosen });
      onDone(made, `Linked ${made.name} to ${position.name}.`);
    } catch (e) {
      setBusy(false);
      setFailed(saveErrorText(e, { offline: navigator.onLine === false }));
    }
  };
  const groups = [["Yours", (list || []).filter((x) => !x.is_sample)], ["Samples", (list || []).filter((x) => x.is_sample)]];
  return (
    <Modal title="Link an existing RBD" onClose={onClose} locked={busy} className="ml-dialog"
           footer={(
             <>
               <button type="button" className="secondary" onClick={onClose} disabled={busy}>Cancel</button>
               <button type="button" onClick={save} disabled={busy || !chosen} aria-busy={busy || undefined}>{busy ? "Linking…" : "Link"}</button>
             </>
           )}>
      <p className="rw-fhelp">Links a diagram to {position.name} as it is: it isn’t copied, so edits to it show here.</p>
      {list === null ? <p className="rim-tquiet">Loading diagrams…</p> : !list.length ? <p className="rim-tquiet">No RBDs yet.</p> : (
        <div className="evidence-picker" role="radiogroup" aria-label="RBDs">
          {groups.filter(([, g]) => g.length).map(([title, g]) => (
            <div key={title}>
              <div className="ml-group">{title}</div>
              {g.map((x) => (
                <Radio key={x.id} className={"evidence-option" + (chosen === x.id ? " selected" : "")}
                       name="ml-rbd" checked={chosen === x.id} onChange={() => setChosen(x.id)}
                       label={<span className="evidence-name">{x.name}</span>} />
              ))}
            </div>
          ))}
        </div>
      )}
      {failed && <p className="field-error" role="alert">{failed}</p>}
    </Modal>
  );
}

// "New blank RBD…" (RBD ›): a diagram of the position's own, any position (a leaf included),
// linked here as its RBD (as a built one is) and opened in the table area. Which kind (default
// non-repairable), and what it starts with: empty, or one block for the position itself with its
// life model in use (the obvious start for a leaf; a placeholder, flagged, where it has none).
export function NewRbdModal({ position, hasInside = false, hasModel = false, onClose, onDone }) {
  const [repairable, setRepairable] = useState(false);
  const [start, setStart] = useState(!hasInside ? "self" : "blank");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  const save = async () => {
    setBusy(true);
    try {
      const made = await linkPositionModel(position.id, { new_rbd: { repairable, start } });
      onDone(made, `Started ${made.name}.${made.placeholders?.length ? " Its block is a placeholder until the position has a life model." : ""}`);
    } catch (e) {
      setBusy(false);
      setFailed(saveErrorText(e, { offline: navigator.onLine === false }));
    }
  };
  return (
    <Modal title="New blank RBD" onClose={onClose} locked={busy} className="ml-dialog"
           footer={(
             <>
               <button type="button" className="secondary" onClick={onClose} disabled={busy}>Cancel</button>
               <button type="button" onClick={save} disabled={busy} aria-busy={busy || undefined}>{busy ? "Starting…" : "Start the RBD"}</button>
             </>
           )}>
      <p className="rw-fhelp">A new diagram for {position.name}, saved in your RBDs and linked here as its RBD. It opens beside the tree.</p>
      <Field label="Kind">
        <SegmentedControl label="Kind of RBD" value={repairable ? "repairable" : "non"} onChange={(v) => setRepairable(v === "repairable")}
                          options={[{ value: "non", label: "Non-repairable" }, { value: "repairable", label: "Repairable" }]} />
      </Field>
      <p className="rw-fhelp">{repairable
        ? "Repairable: blocks are repaired when they fail, and the answer is availability (with maintenance read from the tree)."
        : "Non-repairable: the answer is the system's reliability and life."}</p>
      <div className="evidence-picker" role="radiogroup" aria-label="Start with">
        <Radio className={"evidence-option" + (start === "self" ? " selected" : "")}
               name="nr-start" checked={start === "self"} onChange={() => setStart("self")}
               label={<>
                 <span className="evidence-name">One block for {position.name}</span>
                 <span className="rim-tquiet"> {hasModel ? "its life model in use" : "a placeholder until it has a life model"}</span>
               </>} />
        <Radio className={"evidence-option" + (start === "blank" ? " selected" : "")}
               name="nr-start" checked={start === "blank"} onChange={() => setStart("blank")}
               label={<>
                 <span className="evidence-name">Empty</span>
                 <span className="rim-tquiet"> just In and Out: draw the blocks yourself</span>
               </>} />
      </div>
      {failed && <p className="field-error" role="alert">{failed}</p>}
    </Modal>
  );
}

// "Enter parameters…" (Life model ›): a model from numbers you have (a data sheet, a handbook,
// a vendor's figures), saved to Models through the usual save from parameters and attached here.
// An exponential is given as an MTBF (a handbook's figure) or a failure rate, the unit shown, and a
// figure that can't be what was meant says so. With `link` (Edit parameters… on a row whose model
// was typed in), the same form changes that model's numbers in place.
const PARAMS = Object.fromEntries(Object.entries({
  weibull: ["alpha", "beta"], exponential: ["failure_rate"], lognormal: ["mu", "sigma"], normal: ["mu", "sigma"], gamma: ["alpha", "beta"],
}).map(([d, ks]) => [d, ks.map((k) => [k, paramLabel(d, k)])]));
// The form's state and save, shared by the dialog (Edit parameters…, the row menu's Enter
// parameters…) and the panel beside the table (Add a life model…, #1005).
const defaultModelName = (position) => String(position?.name || "").trim() || "Life model";
function useParamsForm(position, link, onDone) {
  const entered = link?.model?.entered || null;
  const [distribution, setDistribution] = useState(entered?.distribution && PARAMS[entered.distribution] ? entered.distribution : "weibull");
  const [values, setValues] = useState(() => (entered ? enteredStart(entered) : {}));
  // A saved unit the list doesn't have (typed over the API) stays offered, never silently hours.
  const saved = String(entered?.unit || "").trim();
  const [unit, setUnitRaw] = useState(() => listedUnit(saved) || saved || "hours");
  const units = LIFE_UNITS.includes(unit) || !unit || !saved || listedUnit(saved) ? LIFE_UNITS : [...LIFE_UNITS, saved];
  // A new life on a position: its unit from the counters that age it (on it or above it, `position.above`),
  // never a silent "hours". One counter unit (landings): that; several (hours and landings): no default,
  // a choice asked for; none: hours. A unit picked by hand stays.
  const picked = useRef(false);
  const setUnit = (u) => { picked.current = true; setUnitRaw(u); };
  const [counterUnits, setCounterUnits] = useState([]);
  const aboveKey = (position?.above || []).map((x) => `${x.type}:${x.id}`).join(",");
  useEffect(() => {
    if (link || !position?.above?.length) return undefined;
    let live = true;
    const ids = (t) => position.above.filter((x) => x.type === t).map((x) => x.id);
    listMeasurementPoints({ positionIds: ids("pos"), locationIds: ids("loc") }).then((p) => {
      if (!live) return;
      const found = [...new Set((p.points || []).filter((x) => x.kind === "counter").map(counterClock).filter(Boolean))];
      setCounterUnits(found);
      if (!picked.current && found.length) setUnitRaw(found.length === 1 ? found[0] : "");
    }, () => {});
    return () => { live = false; };
  }, [link, aboveKey]); // eslint-disable-line react-hooks/exhaustive-deps
  // An exponential's figure: an MTBF (what handbooks give) or a failure rate.
  const [expAs, setExpAs] = useState("mtbf");
  // Named for what it is, the part it's for ("Motor 5"), never "Motor 5 (entered)":
  // where it came from is in the model's record, not its name.
  const [name, setName] = useState(link ? (link.model?.name || link.name || "") : defaultModelName(position));
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  // Where the numbers come from (#1013): kept with the model, shown as its Source.
  const [source, setSource] = useState("");
  const [sourceRef, setSourceRef] = useState("");
  // A wear process (gamma or Wiener) typed in: a degradation model, from WearFields.
  const [wear, setWear] = useState(null);
  const isWear = distribution === "wear";
  const names = PARAMS[distribution] || [];
  // The saved models of this kind, so a name already used offers that model instead of a second one.
  const [savedModels, setSavedModels] = useState([]);
  useEffect(() => {
    if (link) return undefined;
    let live = true;
    (isWear ? listDegradationModels : listModels)().then((out) => live && setSavedModels(out.models || []), () => {});
    return () => { live = false; };
  }, [link, isWear]);
  const existing = link ? null : sameNamed(savedModels, name);
  // Why Save is off, said under it: the figures missing, then the name.
  const missing = (isWear ? (wear ? "" : "Fill in how it wears and its wear limit.")
    : !unit ? `Pick the unit its life is counted in: ${position?.name || "it"} is counted in ${counterUnits.join(" and ")}.`
      : paramsMissing(distribution, names, values, expAs, unit)) || (!link && !name.trim() ? "Give the model a name." : "");
  const ok = !missing;
  const useExisting = async () => {
    if (!existing) return;
    setBusy(true);
    setFailed(null);
    try {
      const made = await linkPositionModel(position.id, { model_id: existing.id, model_type: isWear ? "degradation_model" : "model" });
      onDone(made, `Attached ${existing.name} to ${position.name}.`);
    } catch (e) {
      setBusy(false);
      setFailed(saveErrorText(e, { offline: navigator.onLine === false }));
    }
  };
  const save = async () => {
    setBusy(true);
    setFailed(null);
    try {
      if (isWear) {
        const { process } = wear;
        const params = process === "wiener" ? { mu: wear.mu, sigma: wear.sigma } : { alpha: wear.alpha, beta: wear.beta };
        const model = await createWearProcessFromParams({ name: name.trim(), process, params, threshold: wear.threshold,
          y0: wear.y0 ?? null, unit, measurement_unit: wear.level_unit || "",
          notes: enteredNotes(source, sourceRef) || null });
        const made = await linkPositionModel(position.id, { model_id: model.id, model_type: "degradation_model" });
        onDone(made, `Saved ${model.name} and attached it to ${position.name}.`);
        return;
      }
      const params = enteredParams(distribution, names, values, expAs);
      if (link) {
        const model = await updateModelParams(link.model_id, { distribution, params, unit });
        const v = model?.spec?.version;
        onDone(null, `Saved ${v ? `version ${v} of ` : ""}${model.name}: everything using it takes the new numbers, and the earlier version is kept.`);
        return;
      }
      const model = await createModelFromParams(name.trim(), distribution, params, { unit, notes: enteredNotes(source, sourceRef) });
      const made = await linkPositionModel(position.id, { model_id: model.id, model_type: "model" });
      onDone(made, `Saved ${model.name} and attached it to ${position.name}.`);
    } catch (e) {
      setBusy(false);
      setFailed(saveErrorText(e, { offline: navigator.onLine === false }));
    }
  };
  return { position, link, distribution, setDistribution, values, setValues, unit, setUnit, units, expAs, setExpAs, counterUnits,
    name, setName, busy, failed, names, ok, missing, save, source, setSource, sourceRef, setSourceRef,
    isWear, wear, setWear, existing, useExisting };
}

// The Unit field's help: where its unit came from, or (a unit no counter ageing it counts: an engine's
// life in running hours on an aircraft whose counters count flight hours) a check, said before saving.
function unitHelp(f, link, unit) {
  const units = f.counterUnits;
  if (!units.length) return null;
  const words = units.map(unitWordsOf).join(" and ");
  if (!unit) return !link && units.length > 1 ? `Its counters count ${words}: pick the one its life is in.` : null;
  if (!units.includes(unit) && !CALENDAR_LIFE_UNITS.includes(unit)) {
    return `Check the unit: the counters that age it count ${words}, not ${unitWordsOf(unit)}.`;
  }
  if (link) return null;
  if (units.length === 1) return `From its ${unitWordsOf(unit)} counter.`;
  return `Its counters count ${words}: pick the one its life is in.`;
}

function ParamsFields({ f }) {
  const { link, distribution, values, unit, expAs, names } = f;
  return (
    <>
      <div className="ml-row">
        <Field label="Distribution">
          <Select value={distribution} onChange={(e) => { f.setDistribution(e.target.value); f.setValues({}); }}>
            <option value="weibull">Weibull</option><option value="exponential">Exponential</option>
            <option value="lognormal">Lognormal</option><option value="normal">Normal</option><option value="gamma">Gamma</option>
            {!link && <option value="wear">Wear process (wears to a limit)</option>}
          </Select>
        </Field>
        <Field label="Unit" help={unitHelp(f, link, unit)}>
          <Select value={unit} onChange={(e) => f.setUnit(e.target.value)}>
            {!unit && <option value="">Pick its unit…</option>}
            {unitChoices(f.units).map((x) => <option key={x.value} value={x.value}>{x.label}</option>)}
          </Select>
        </Field>
      </div>
      {f.isWear ? (
        // Wear that builds up to a limit (a liner worn to 12 mm): gamma (only grows) or Wiener (can dip),
        // saved as a degradation model and attached here.
        <WearFields value={f.wear} onChange={f.setWear} unit={unit} onPosition />
      ) : distribution === "exponential" ? (
        // MTBF first, the failure rate it means under it, an MTBF under about an hour warned (#1010).
        <ExponentialLifeField value={values.failure_rate || ""} as={expAs} unit={unit}
                              onChange={({ value, as }) => { f.setExpAs(as); f.setValues({ failure_rate: value }); }} />
      ) : (
        <div className="ml-row">
          {names.map(([k, label]) => (
            // With its unit once one is picked ("Scale η (running hours)"), as the fit pages give it.
            <Field key={k} label={unit ? paramLabel(distribution, k, unitWordsOf(unit)) : label}>
              <TextInput inputMode="decimal" value={values[k] || ""} onChange={(e) => f.setValues((v) => ({ ...v, [k]: e.target.value }))} />
            </Field>
          ))}
        </div>
      )}
      {!link && <Field label="Name"><TextInput value={f.name} onChange={(e) => f.setName(e.target.value)} /></Field>}
      {f.existing && (
        // A name already in Models: offer that model rather than saving a second one with the same name.
        <p className="ml-existing" role="status">
          Models already has “{f.existing.name}”{[f.existing.distribution || f.existing.path_model, f.existing.unit].filter(Boolean).length
            ? ` (${[f.existing.distribution || f.existing.path_model, f.existing.unit].filter(Boolean).join(", ")})` : ""}.{" "}
          <button type="button" className="link" onClick={f.useExisting} disabled={f.busy}>Use it here</button>
          {" "}instead of saving a second model, or change the name.
        </p>
      )}
      {!link && (
        <Field label="Where the numbers come from" as="fieldset" optional>
          <ChoiceChips label="Where the numbers come from" options={ENTERED_SOURCES} value={f.source} clearable
                       onChange={(v) => f.setSource(v || "")} />
        </Field>
      )}
      {!link && f.source && (
        <Field label="Reference" optional help="The data sheet, handbook table or note it's from, e.g. Data sheet DS-200 rev C">
          <TextInput value={f.sourceRef} maxLength={200} onChange={(e) => f.setSourceRef(e.target.value)} />
        </Field>
      )}
      {f.failed && <p className="field-error" role="alert">{f.failed}</p>}
    </>
  );
}

export function ParamsModal({ position, link = null, onClose, onDone }) {
  const f = useParamsForm(position, link, onDone);
  const { busy, ok, save, name } = f;
  return (
    <Modal title={link ? `Edit ${name || "the model"}'s unit and parameters` : `Enter parameters for ${position.name}`} onClose={onClose} locked={busy} className="ml-dialog"
           footer={(
             <>
               <button type="button" className="secondary" onClick={onClose} disabled={busy}>Cancel</button>
               {f.missing && !busy && <span className="ml-why">{f.missing}</span>}
               <button type="button" onClick={save} disabled={busy || !ok} aria-busy={busy || undefined}>
                 {busy ? "Saving…" : link ? "Save" : "Save and attach"}
               </button>
             </>
           )}>
      <p className="rw-fhelp">
        {link
          ? `${name || "This model"}'s parameters were typed in. Change its unit or numbers here: saving makes a new version (the earlier one is kept), which every position, RBD block and calculation that uses it takes; a mission worked out before says so until it's worked out again.`
          : `A life model from numbers you have: a data sheet, a handbook or the vendor’s figures. It’s saved to Models (with no data behind it, so its row says where the numbers came from) and attached to ${position.name}.`}
      </p>
      <ParamsFields f={f} />
    </Modal>
  );
}

// Add a life model… (#1005): the same form beside the table, where the Models tab's empty state was
// (a sheet on a phone), never a dialog. Numbers from a data sheet first; `onFit` offers fitting one
// from the position's failure history instead.
export function ParamsPanel({ position, onCancel, onDone, onFit = null }) {
  const f = useParamsForm(position, null, onDone);
  const { busy, ok, save } = f;
  return (
    <section className="card tab-landing ml-add-life" aria-label={`Add a life model to ${position.name}`}>
      <h3>Add a life model to {position.name}</h3>
      <p>
        How it fails over time, from numbers you have: a data sheet, a handbook or the vendor’s figures. It’s saved to
        Models (its row says where the numbers came from: no data behind it) and attached here.
        {onFit && <> Have its failure history? <button type="button" className="link" onClick={onFit}>Fit one from it instead</button>.</>}
      </p>
      <div className="ml-add-life-form">
        <ParamsFields f={f} />
      </div>
      <div className="tab-landing-actions">
        <button type="button" onClick={save} disabled={busy || !ok} aria-busy={busy || undefined}>
          {busy ? "Saving…" : "Save and attach"}
        </button>
        <button type="button" className="secondary" onClick={onCancel} disabled={busy}>Cancel</button>
      </div>
      {f.missing && !busy && <p className="ml-why">{f.missing}</p>}
    </section>
  );
}

// Life model › From the data library…: a record attached as the position's model. A published record
// goes on to the fix-covariates pane (its covariates fixed here, the rest set in the RBD); a life
// record from a library of your own is attached as it is. The record comes from "Pick a library
// record" (a modal over this one, opened at once), which lists only the records that can be a model.
export function LibraryAttachModal({ position, onClose, onDone, onBind = null }) {
  const [rec, setRec] = useState(null);
  // Adjust for conditions (model_adjust.py): optional, a hazard ratio for the conditions here.
  const [hr, setHr] = useState("");
  const hrAsk = hr.trim() ? adjustRequest("hr", hr) : {};
  const [picking, setPicking] = useState(false);
  // Opened once this dialog is up, so the picker stacks above it (Escape closes the picker first).
  useEffect(() => setPicking(true), []);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  const save = async () => {
    setBusy(true);
    try {
      const made = await linkPositionModel(position.id, { library_record_id: rec.id,
                                                          ...(hrAsk.hazardRatio ? { hazard_ratio: hrAsk.hazardRatio } : {}) });
      onDone(made, hrAsk.hazardRatio ? `Attached ${rec.label} (${rec.source}) to ${position.name}, at ${hrAsk.hazardRatio} times its hazard.`
        : `Attached ${rec.label} (${rec.source}) to ${position.name}.`);
    } catch (e) {
      setBusy(false);
      setFailed(saveErrorText(e, { offline: navigator.onLine === false }));
    }
  };
  return (
    <Modal title="From the data library" onClose={onClose} locked={busy} className="ml-dialog"
           footer={(
             <>
               <button type="button" className="secondary" onClick={onClose} disabled={busy}>Cancel</button>
               <button type="button" onClick={save} disabled={busy || !rec || !!hrAsk.error} aria-busy={busy || undefined}>{busy ? "Attaching…" : "Attach"}</button>
             </>
           )}>
      <p className="rw-fhelp">A published failure rate as {position.name}’s model: an exponential at the record’s mean rate, its 5–95% range as the source’s uncertainty, and the record cited.</p>
      <PickedRecord record={rec} onPick={() => setPicking(true)} />
      {rec && (
        <Field label="Adjust for conditions here" optional error={hrAsk.error || null}
               help="A hazard ratio: 1.5 is 1.5 times the record's hazard (harsher conditions), 0.8 milder. Saved as a new model with it.">
          <TextInput inputMode="decimal" value={hr} placeholder="1" onChange={(e) => setHr(e.target.value)} />
        </Field>
      )}
      {failed && <p className="field-error" role="alert">{failed}</p>}
      {picking && (
        <LibraryRecordPicker use={onBind ? "attach" : "model"} selectedId={rec?.id} onClose={() => setPicking(false)}
                             onPick={(r) => {
                               setPicking(false);
                               // A record with covariates (every published one but a life model): which are
                               // fixed at the position, and which are set in the RBD, next.
                               if (r.kind !== "life" && onBind) onBind(r);
                               else setRec(r);
                             }} />
      )}
    </Modal>
  );
}

// The position's failure modes, read for the dialogs' "What is it for?" choice.
export function useModes(positionId) {
  const [modes, setModes] = useState(null);
  useEffect(() => {
    let live = true;
    getMaintenancePosition(positionId).then((p) => live && setModes(p.failure_modes || []), () => live && setModes([]));
    return () => { live = false; };
  }, [positionId]);
  return modes;
}

// "What is it for?": every failure of the position (none ticked), or the failure modes ticked.
export function ModesField({ modes, value, onChange }) {
  if (modes === null) return <p className="rim-tquiet">Reading its failure modes…</p>;
  return (
    <Field label="What is it for?" as="fieldset" help="Leave all unticked for every failure of this position.">
      {modes.length === 0 ? <p className="rim-tquiet">No failure modes yet: it's for every failure of this position.</p> : (
        <div className="ml-modes">
          {modes.map((m) => (
            <Checkbox key={m.id} className="ml-mode" checked={value.includes(m.id)}
                      onChange={(e) => onChange(e.target.checked ? [...value, m.id] : value.filter((x) => x !== m.id))}
                      label={m.text} />
          ))}
        </div>
      )}
    </Field>
  );
}

const LOADERS = { model: listModels, recurrent_model: listRecurrentModels, degradation_model: listDegradationModels,
  alt_model: listAltModels, joint: listJointModels };
const assignType = (kind) => ASSIGN_KINDS.find((k) => k.value === kind)?.type || "model";

// The model library of one kind, grouped by where each model is used: this asset's or product's
// models first, then those used elsewhere (saying where), then the user's unused ones, then samples.
function ModelPicker({ kind, onKind, value, onChange, positionId }) {
  const [list, setList] = useState(null);
  // Where each model is used: null until read (assignGroups then claims nothing about it).
  const [where, setWhere] = useState({ uses: null, top: null });
  const [q, setQ] = useState("");
  useEffect(() => {
    let live = true;
    setList(null);
    (LOADERS[kind] || listModels)()
      .then((out) => live && setList(out.models || []), () => live && setList([]));
    return () => { live = false; };
  }, [kind]);
  useEffect(() => {
    let live = true;
    setWhere({ uses: null, top: null });
    if (positionId) getPositionModelUses(positionId).then((out) => live && setWhere(out), () => live && setWhere({ uses: null, top: null }));
    return () => { live = false; };
  }, [positionId]);
  const shown = useMemo(() => (list || []).filter((m) => !q.trim() || m.name.toLowerCase().includes(q.trim().toLowerCase())), [list, q]);
  const groups = assignGroups(shown, { ...where, type: assignType(kind) });
  return (
    <div className="ml-picker">
      <SegmentedControl size="sm" label="Kind of model" value={kind} onChange={(v) => { onKind(v); onChange(null); }}
                        options={ASSIGN_KINDS.map((k) => ({ value: k.value, label: k.label }))} />
      <TextInput type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search models" aria-label="Search models" />
      {list === null ? <p className="rim-tquiet">Loading models…</p> : shown.length === 0 ? (
        <p className="rim-tquiet">No models of this kind{q.trim() ? ` matching “${q.trim()}”` : ""}. Fit one under Models first.</p>
      ) : (
        <div className="evidence-picker" role="radiogroup" aria-label="Saved models">
          {groups.map(([title, g]) => (
            <div key={title}>
              <div className="ml-group">{title}</div>
              {g.map((m) => (
                <Radio key={m.id} className={"evidence-option" + (value === m.id ? " selected" : "")}
                       name="ml-model" checked={value === m.id} onChange={() => onChange(m.id)}
                       label={<>
                         <span className="evidence-name">{m.name}</span>
                         <span className="evidence-meta">{[m.distribution || m.path_model, m.unit, m.where].filter(Boolean).join(" · ")}</span>
                       </>} />
              ))}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// The dialogs: {kind: "assign" | "class", position: {id, name}, link?: the model row's link
// (Replace with… takes its place)}.
export function ModelDialogs({ modal, onClose, onDone }) {
  if (!modal) return null;
  return <AttachModal key={`${modal.kind}:${modal.position.id}:${modal.link?.id || ""}`} modal={modal} onClose={onClose} onDone={onDone} />;
}

const TITLES = { assign: "Assign a saved model", class: "Assign the class's model" };

function AttachModal({ modal, onClose, onDone }) {
  const { kind, position, link } = modal;
  const modes = useModes(position.id);
  const [chosen, setChosen] = useState(() => (link?.failure_modes || []).map((f) => f.id));
  const [mkind, setMkind] = useState(link?.model?.family === "condition" ? "joint" : link?.model_type || "model");
  const [modelId, setModelId] = useState(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  const title = link && kind === "assign" ? "Replace with another model" : TITLES[kind];
  const save = async () => {
    setBusy(true);
    setFailed(null);
    const body = { failure_mode_ids: chosen, ...(link ? { replace_link_id: link.id } : {}),
      ...(kind === "class" ? { from_class: true } : { model_id: modelId, model_type: assignType(mkind) }) };
    try {
      const made = await linkPositionModel(position.id, body);
      onDone(made, `Attached ${made.name} to ${position.name}.`);
    } catch (e) {
      setBusy(false);
      setFailed(saveErrorText(e, { offline: navigator.onLine === false }));
    }
  };
  return (
    <Modal title={title} onClose={onClose} locked={busy} className="ml-dialog"
           footer={(
             <>
               <button type="button" className="secondary" onClick={onClose} disabled={busy}>Cancel</button>
               <button type="button" onClick={save} disabled={busy || (kind === "assign" && !modelId)} aria-busy={busy || undefined}>
                 {busy ? "Saving…" : link ? "Replace" : "Attach"}
               </button>
             </>
           )}>
      <p className="rw-fhelp">
        {kind === "assign" && <>Links a model from your library (or a sample) to {position.name}. It isn’t copied: a change in Models shows here.</>}
        {kind === "class" && <>Links the model fitted to {position.name}’s position class, pooled from every position of that class.</>}
      </p>
      {kind === "assign" && <ModelPicker kind={mkind} onKind={setMkind} value={modelId} onChange={setModelId} positionId={position.id} />}
      <ModesField modes={modes} value={chosen} onChange={setChosen} />
      {failed && <p className="field-error" role="alert">{failed}</p>}
    </Modal>
  );
}

// Unlink… on a row: the model stays in Models.
export function unlinkModel(confirm, link, onDone) {
  const used = usedText(link);
  return confirm({
    title: `Unlink ${link.model?.name || link.name || "this model"}?`,
    body: `It comes off this position. The model stays in Models${used ? `; ${used} still use it there` : ""}.`,
    confirmLabel: "Unlink", pendingLabel: "Unlinking…", failedWhat: "unlink it",
    run: () => unlinkPositionModel(link.id).then(() => { onDone(`Unlinked ${link.model?.name || link.name}.`); return true; }),
  });
}
