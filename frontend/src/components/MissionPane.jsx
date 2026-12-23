import { Suspense, lazy, useEffect, useMemo, useRef, useState } from "react";
import { calculateMission, createRedundancyGroup, generatePositionRbd, getMission, getMissionMeasures, getRbd, missionAnswers, missionBuiltItems, refreshPositionMission, updateMission } from "../api.js";
import RedundancyAsk from "./RedundancyAsk.jsx";
import { arrangementsFrom, askProblem, groupBodiesFrom } from "../redundancyAsk.js";
import MissionSetup from "./MissionSetup.jsx";
import MissionAnswers, { OutOfDate } from "./MissionAnswers.jsx";
import { builtOrder, builtStartLabel, builtToo, DEFAULT_SETUP, NEW_LENGTH, phaseShown, phaseStored, runsOnBody, sameButStartingState, sameSetup, missionStale, setupBody, setupErrors, setupForm, startBlocks, togetherLabel, whatIfBody, whatIfToSend } from "../missionSetup.js";
import Field from "./ui/Field.jsx";
import PhaseCovValue from "./PhaseCovValue.jsx";
import TablePane from "./TablePane.jsx";
import CovariateInputs, { TemperatureInput } from "./CovariateInputs.jsx";
import MissionBlockGrid from "./MissionBlockGrid.jsx";
import MissionCurve, { MissionProNote, driversText } from "./MissionCurve.jsx";
import { ItemRisk, PartRisk } from "./MissionRisk.jsx";
import { keepFigure } from "../missionFigures.js";
import ResultSummary from "./ui/ResultSummary.jsx";
import Chip from "./ui/Chip.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import { saveErrorText } from "../confirm.js";
import { ShowMe } from "./SectionPage.jsx";
import {
  SOURCE_WORDS, answerText, cleanPhases, editablePhase, fadedIn, feedsText, fmt, leaveOut, lengthText, movePhase, newPhase, pct, phaseCompletes,
  phaseCovariates, phaseLine, phaseNeeds, placeholderWarning, unitWord, weakestParts, withBlockValue, withValue, isSchedule, covValueText, missionHref,
} from "../explorerMissions.js";
import { Link } from "react-router-dom";
import "./CovariateCalculator.css";
import { levelPct } from "../levels.js";
import "./RbdMission.css";
import "./MissionPane.css";
import { Select, TextInput } from "./ui/Controls.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { formatRange, roundSig } from "../format.js";
import Loading from "./ui/Loading.jsx";
import { InlineError } from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import Section from "./ui/Section.jsx";
import Fold from "./ui/Fold.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";
import Reason from "./ui/Reason.jsx";

// The diagram loads only when "Show the RBD" asks for it (React Flow is large).
const RbdDiagramView = lazy(() => import("./RbdDiagramView.jsx"));

// A mission in the Explorer's table area (?mission=<RBD id>:<mission id>&on=<position id>,
// tablePane.js), the tree kept beside it: the RBD flown through its phases (Derryn, 9 Nov 2026).
// Each phase is a row with its name, duration, the chance of completing it once started and the
// chance the mission is still going at its end; opening a phase shows every Use and Environment
// covariate its blocks left open (from the RBD's NSWC-11, accelerated life and proportional-
// hazards blocks), grouped Use / Environment with the blocks each feeds. A value is set once for
// the phase and every block using it takes it; a block can have its own for the phase. A block
// still without a value says "needs a value", and that phase's result waits. Under the covariates:
// the blocks the phase doesn't need, vote counts for the phase, and "Show the RBD" with the blocks
// it doesn't need faded. The covariate fields are the one shared component (CovariateInputs.jsx).
//
//   rbdId, missionId     position {id, name}
//   phase                the phase to open on (its index, from a phase row in the tree): opened,
//                        its name field focused; else the first phase is opened
//   onSaved(text)        onDeleted(text)      onDirty(changed)
//   onOpenRbd()          the mission's RBD opened in the shared RBD builder, in this table area
//   phone, headingRef, onClose: TablePane's

// A built item's copy of its product design's mission (#967, #994): linked to the design's, and says
// whether it still follows it. The design's own mission lists its built items in a section (BuiltItems).
function DesignLinks({ detail }) {
  const d = detail?.design;
  if (d) {
    const href = d.rbd_id ? missionHref({ top: d.top_position_id, position: d.position_id, rbdId: d.rbd_id }) : null;
    return (
      <p className="text-muted sm mission-on wrap-anywhere">
        From the design&apos;s mission{d.product ? <> on <b>{d.product}</b></> : null}
        {href ? <> (<Link to={href}>open it</Link>)</> : " (since deleted)"}.{" "}
        {detail.follows_design
          ? "It follows the design's: a change there reaches it until you edit it here."
          : "Edited here, so it's this item's own: changes to the design's don't reach it."}
      </p>
    );
  }
  return null;
}

// The part behind most of the failures (and any level with it), each with its share of them.
function Weakest({ of }) {
  const parts = weakestParts(of);
  return parts.length ? parts.map((p, i) => <span key={p.label}>{i ? ", " : ""}{p.label} <span className="text-muted sm">{fmt(p.share * 100)}%</span></span>) : "—";
}

// A product design's mission on each item built from it (#909): each item's chance of completing from
// its own starting state, the design's from-new figure, and all of them together (independent). Labelled
// numbers only; each item's row opens its own copy of the mission. `onAged(yes)`: whether any item flies it
// from ages of its own; the design's from-new row then comes after them.
function BuiltItems({ detail, onAged = null }) {
  const [got, setGot] = useState({ data: null, error: null, busy: true });
  const rbdId = detail.rbd?.id;
  const missionId = detail.mission?.id;
  useEffect(() => {
    let live = true;
    setGot({ data: null, error: null, busy: true });
    missionBuiltItems(rbdId, missionId).then((data) => {
      if (!live) return;
      setGot({ data, error: null, busy: false });
      onAged?.(anyAged(data));
      if (anyAged(data)) keepFigure(rbdId, missionId, { items: data.items });
    },
      (e) => live && setGot({ data: null, error: e.message, busy: false }));
    return () => { live = false; };
  }, [rbdId, missionId, detail.rbd?.updated_at, onAged]);
  const data = got.data;
  const weak = !!data?.items?.some((r) => r.weakest);
  const designRow = data && (
    <tr key="design">
      <td>The design</td>
      <td className={anyAged(data) ? "text-muted" : undefined}>{data.design?.chance != null ? pct(data.design.chance) : "—"}</td>
      {weak && <td className="lbl"><Weakest of={data.design} /></td>}
      <td className="lbl">New</td>
    </tr>
  );
  return (
    <Section className="mission-sec" title="Built items">
      {got.busy && <Loading inline as="p" label="Working out each built item's mission…" />}
      {got.error && <InlineError>{got.error}</InlineError>}
      {data && (
        <>
          <ItemRisk items={data.items} name={detail.mission?.name} />
          <div className="table-scroll">
            <table className="table table-numbers table-compact">
              <thead>
                <tr>
                  <th>Item</th>
                  <th>Chance of completing</th>
                  {weak && <th className="lbl">Weakest part, its share <ColumnTip about="Weakest part, its share">The part whose failure is likeliest to stop the item completing, and its share of the chance of not completing</ColumnTip></th>}
                  <th className="lbl">Starting state</th>
                </tr>
              </thead>
              <tbody>
                {!anyAged(data) && designRow}
                {builtOrder(data.items).map((r) => (
                  <tr key={r.rbd_id}>
                    <td><Link to={missionHref({ top: r.top_position_id, position: r.position_id, rbdId: r.rbd_id })}>{r.serial || r.name}</Link></td>
                    <td className={r.no_ages ? "text-muted" : undefined}>{r.chance != null ? pct(r.chance) : "—"}</td>
                    {weak && <td className="lbl">{r.no_ages ? "—" : <Weakest of={r} />}</td>}
                    <td className="lbl wrap-anywhere">
                      {r.taken_as_new?.length ? <Chip tone="warning">{builtStartLabel(r)}</Chip> : builtStartLabel(r)}
                      {r.renewed?.length ? `, renewed: ${r.renewed.join(", ")}` : ""}
                    </td>
                  </tr>
                ))}
                {anyAged(data) && designRow}
              </tbody>
              {data.all_together && (
                <tfoot>
                  <tr>
                    <td>All {data.items.length} together</td>
                    <td>{pct(data.all_together.chance)}</td>
                    {weak && <td />}
                    <td className={data.all_together.taken_as_new?.length ? "lbl wrap-anywhere" : "lbl nowrap"}>{togetherLabel(data.all_together)}</td>
                  </tr>
                </tfoot>
              )}
            </table>
          </div>
          <ul className="mission-assumed text-muted sm">
            {[...(data.notes || []), ...(data.all_together ? [data.all_together.note] : [])].map((n) => <li key={n}>{n}</li>)}
          </ul>
        </>
      )}
    </Section>
  );
}

// Whether any built item flies the mission from an age of its own (not all from new for want of one).
const anyAged = (data) => (data?.items || []).some((r) => r.start === "today" && !r.no_ages && r.chance != null);

// A phase's duration on the mission's clock: typed in operating units, or on calendar time in its
// calendar unit (kept as typed while editing; stored in operating time).
function PhaseDuration({ duration, conv, disabled, onChange }) {
  const first = phaseShown(duration, conv);
  const [text, setText] = useState(() => (first.value == null ? String(duration ?? "") : String(roundSig(first.value, 6))));
  return (
    <QuantityInput label={`Duration (${first.unit})`} suffix={first.unit} min="0" placeholder="e.g. 8" disabled={disabled} value={text}
                   onChange={(x) => { setText(x); onChange(phaseStored(x, conv)); }} />
  );
}

// A value a block uses, with its unit; a schedule in words ("follows a table of 2 steps"), never "[object Object]".
const valueText = (v, unit) => (v == null ? "—" : isSchedule(v) ? `the schedule (${covValueText(v, unit).replace(/^follows /, "")})`
  : `${typeof v === "number" ? fmt(v) : v}${unit ? (unit === "%" ? "%" : ` ${unit}`) : ""}`);

// `answersMode` (the Missions tab, Derryn 23 Nov 2026: "a mission and a phase need their own
// details screen", a panel filling the table area): two views of the one mission, switched in place.
//   The mission's: its name and where it lives; Set-up (runs on, start, length, calendar, starting
//   state); Answers (the two cards and what was assumed); Phases (a compact table: order, name,
//   duration, completes, weakest block; add, move, remove; a row opens that phase).
//   A phase's: "Phase 2 of 3 · Hot" in the heading, with "‹ Back to <mission>" beside it; Set-up (name, duration, what runs
//   in it: each block's state); Covariates in this phase (constants and schedules); Result
//   (completes, still going, weakest block and its share); Previous and Next phase.
// Both edit the same records and save together (Save); the numbers are the same calls as before.
// `jump` ({phase, n}): the tree picked a row of this mission (a phase, or the mission: phase null).
export default function MissionPane({ rbdId, missionId, position, phase = null, phone = false, headingRef = null, onClose, onSaved, onDirty, onDelete, onOpenRbd, answersMode = false, jump = null }) {
  const [detail, setDetail] = useState(null);
  const [error, setError] = useState(null);
  const [name, setName] = useState("");
  const [rows, setRows] = useState([]);
  const [open, setOpen] = useState(() => new Set());
  const [dirty, setDirty] = useState(false);
  const [tried, setTried] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState(null);
  // The Missions tab: which view fills the panel, the mission's (null) or a phase's (its index).
  const [at, setAt] = useState(answersMode ? phase : null);
  useEffect(() => { if (answersMode && jump) setAt(jump.phase ?? null); }, [jump?.n]); // eslint-disable-line react-hooks/exhaustive-deps
  const [result, setResult] = useState(null);
  const [calc, setCalc] = useState({ busy: false, error: null, stale: false });
  const [shown, setShown] = useState(null); // the phase key whose RBD is shown
  const [graph, setGraph] = useState(null);
  const [focusOn, setFocusOn] = useState(null); // the phase key whose name takes focus, once
  // A plain life model's mission (no covariates): its starting age, "new", "now" or "age" (with `age`).
  const [start, setStart] = useState({ mode: "new", age: "" });
  const [startDirty, setStartDirty] = useState(false);
  // The Missions tab: its setup, as saved and as edited, and its two answers.
  const [setup, setSetup] = useState(() => setupForm(null));
  const [savedSetup, setSavedSetup] = useState(() => setupForm(null));
  const [ans, setAns] = useState({ data: null, busy: false, error: null });
  // A Stress so far typed and not yet worked out: the answers wait for Calculate (nothing is saved).
  const [whatIfWaiting, setWhatIfWaiting] = useState(false);
  // A design's mission: its built items have ages, so its own from-new figure is written smaller.
  const [itemsAged, setItemsAged] = useState(false);

  const load = () => getMission(rbdId, missionId).then((d) => {
    setDetail(d);
    setName(d.mission.name);
    const eds = (d.mission.phases || []).map(editablePhase);
    setRows(eds);
    const at = eds[phase ?? 0] || eds[0];
    setOpen(new Set(at ? [at.key] : []));
    if (phase != null && eds[phase]) setFocusOn(eds[phase].key);
    const st = d.summary?.start || {};
    setStart(st.now ? { mode: "now", age: "" } : st.age != null ? { mode: "age", age: String(st.age) } : { mode: "new", age: "" });
    setStartDirty(false);
    setSetup(setupForm(d.summary?.setup));
    setSavedSetup(setupForm(d.summary?.setup));
    setWhatIfWaiting(false);
    setError(null);
  }, (e) => setError(e));
  // The two answers, for the mission as saved (the Missions tab).
  const loadAnswers = (from = null, whatIf = null) => {
    if (!answersMode) return Promise.resolve();
    setAns((a) => ({ ...a, busy: true, error: null }));
    const body = { ...(from ? { from } : {}), ...(whatIf ? { what_if: whatIf } : {}) };
    return missionAnswers(rbdId, missionId, Object.keys(body).length ? body : null).then((data) => {
      setAns({ data, busy: false, error: null });
      // As saved, from today's ages: the list shows it until the day is out (missionFigures.js).
      if (!Object.keys(body).length && data.setup?.from === "today" && !data.setup.no_ages) keepFigure(rbdId, missionId, { chance: data.chance?.value ?? null });
    },
      (e) => setAns({ data: null, busy: false, error: e.message }));
  };
  useEffect(() => { load(); }, [rbdId, missionId]); // eslint-disable-line react-hooks/exhaustive-deps

  // Opened on a phase (from the tree): its name field focused, ready to be named.
  useEffect(() => {
    if (focusOn == null) return;
    const el = document.getElementById(`mission-phase-name-${focusOn}`);
    if (el) {
      el.focus();
      el.select?.();
    }
    setFocusOn(null);
  }, [focusOn, detail]);

  const blocks = detail?.blocks || [];
  const votes = detail?.votes || [];
  // The measures besides time (landings, starts) its blocks count: each phase has a box for each.
  const measures = detail?.measures || [];
  const unit = detail?.unit || "";
  const readOnly = !!detail?.rbd?.read_only;
  // A mission on a life model with no covariates is its length from a starting age: with one phase
  // (or none yet), the phases control adds nothing and is hidden (several, as named segments, stay).
  const simple = !!detail?.summary?.simple;
  const lengthOnly = simple && rows.length <= 1;
  const { phases, errors: phaseErrors } = useMemo(() => cleanPhases(rows, { blocks, votes }), [rows, blocks, votes]);
  const ageNum = Number(start.age);
  const startBad = simple && start.mode === "age" && !(String(start.age).trim() !== "" && Number.isFinite(ageNum) && ageNum >= 0);
  const startBody = !simple ? undefined : start.mode === "now" ? "now" : start.mode === "age" && !startBad ? { age: ageNum } : "new";
  const errors = startBad ? [...phaseErrors, "Enter the age it starts the mission at: 0 or more."] : phaseErrors;
  const covRows = detail?.covariates || [];
  const byPhase = useMemo(() => rows.map((r) => phaseCovariates(covRows, r)), [rows, covRows]);
  const total = phases.reduce((t, p) => t + (Number.isFinite(p.duration) ? p.duration : 0), 0);
  // A mission with an RBD of its own takes a setup (start, calendar, starting state).
  const ownRbd = !!detail?.rbd?.mission_rbd;
  const setupOn = answersMode && ownRbd;
  const setupChanged = setupOn && !sameSetup(setup, savedSetup);
  const setupBad = setupOn && Object.keys(setupErrors(setup)).length > 0;
  // The starting state shown (New or As today): the Phases table and curve are worked out from it,
  // as the headline is, saved or not.
  const fromShown = setupOn && !simple && setup.from === "today" ? "today" : null;
  const editSetup = (next) => {
    // Only the starting state changed (New / As today, Renew, Stress so far): it's worked out without
    // saving it, as Calculate works out unsaved phases (#990). New / As today and Renew at once; a
    // Stress so far being typed waits for Calculate. Anything else waits for Save.
    if (!dirty && sameButStartingState(next, savedSetup)) {
      setSetup(next);
      const typed = next.from === setup.from && JSON.stringify(whatIfBody(next).renew) === JSON.stringify(whatIfBody(setup).renew);
      if (typed) {
        setWhatIfWaiting(true);
        setCalc((c) => ({ ...c, stale: true }));
        return;
      }
      setWhatIfWaiting(false);
      loadAnswers(next.from === savedSetup.from ? null : next.from, whatIfToSend(next, savedSetup));
      if (phases.length && !errors.length) calculate(next.from === "today" ? "today" : null, next);
      return;
    }
    setSetup(next);
    setDirty(true);
    onDirty?.(true);
  };

  const change = (fn) => {
    setRows(fn);
    setDirty(true);
    onDirty?.(true);
    setCalc((c) => ({ ...c, stale: true }));
  };
  const patch = (key, p) => change((rs) => rs.map((r) => (r.key === key ? { ...r, ...p } : r)));
  const toggle = (key) => setOpen((s) => {
    const next = new Set(s);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    return next;
  });

  // Worked out with what's on screen (saved or not); a saved mission's result is kept for the table.
  // The Starting state's what-ifs on screen (Renew, Stress so far) are used unsaved.
  const calculate = async (from = fromShown, shownSetup = setup) => {
    setTried(true);
    if (errors.length || !phases.length) return;
    setCalc({ busy: true, error: null, stale: false });
    const whatIf = setupOn && !simple ? whatIfToSend(shownSetup, savedSetup) : null;
    try {
      const got = await calculateMission(rbdId, missionId, dirty ? phases : null, { ...(startDirty ? { start: startBody } : {}), from, whatIf });
      setResult(got);
      setCalc({ busy: false, error: null, stale: false });
      if (whatIfWaiting && !dirty) {
        setWhatIfWaiting(false);
        loadAnswers(shownSetup.from === savedSetup.from ? null : shownSetup.from, whatIf);
      }
      if (!dirty) onSaved?.(null);
    } catch (e) {
      setCalc({ busy: false, error: e.message, pro: e.code === "pro_required", needs: e.data?.needs_model || null, stale: false });
    }
  };
  // Opening a mission with phases works it out straight away.
  const first = useRef(true);
  useEffect(() => {
    if (!detail || !first.current) return;
    first.current = false;
    if ((detail.mission.phases || []).length) calculate();
    loadAnswers();
  }, [detail]); // eslint-disable-line react-hooks/exhaustive-deps

  const save = async () => {
    setTried(true);
    if (errors.length || setupBad) return;
    setSaving(true);
    setSaveError(null);
    try {
      await updateMission(rbdId, missionId, { name: name.trim() || detail.mission.name, phases, expected_updated_at: detail.rbd.updated_at,
        ...(simple ? { start: startBody } : {}), ...(setupChanged ? { setup: setupBody(setup) } : {}) });
      setSavedSetup(setup);
      setWhatIfWaiting(false);
      setDirty(false);
      setStartDirty(false);
      onDirty?.(false);
      const fresh = await getMission(rbdId, missionId);
      setDetail(fresh);
      onSaved?.(`Saved ${name.trim() || detail.mission.name}.`);
      // The saved mission worked out, its result kept for the table: the table is told again once
      // it's there (its read after the save can come back before this has finished).
      await calculateMission(rbdId, missionId, null, { from: fromShown }).then((got) => {
        setResult(got);
        onSaved?.(null);
      }, () => {});
      await loadAnswers();
    } catch (e) {
      setSaveError(saveErrorText(e, { offline: navigator.onLine === false }));
    } finally {
      setSaving(false);
    }
  };

  // A position's model in use changed since the mission was built: each such block takes the model
  // in use now (the phases kept), then it's read and worked out again.
  const [refreshing, setRefreshing] = useState(false);
  const refresh = async () => {
    const pid = missionStale({ result, answers: ans.data, detail })?.position_id;
    if (!pid) return;
    setRefreshing(true);
    setSaveError(null);
    try {
      const got = await refreshPositionMission(pid, rbdId);
      await load();
      await calculateMission(rbdId, missionId, null, { from: fromShown }).then((r) => setResult(r), () => {});
      await loadAnswers();
      onSaved?.(`Refreshed: ${(got.refreshed || []).map((b) => `${b.label} now uses ${b.now}`).join("; ") || "already up to date"}.`);
    } catch (e) {
      setSaveError(saveErrorText(e, { offline: navigator.onLine === false }));
    } finally {
      setRefreshing(false);
    }
  };

  // Readings entered under the answers: the mission is worked out again from the ages they give.
  const readingsIn = async (text) => {
    const whatIf = setupOn && !simple ? whatIfToSend(setup, savedSetup) : null;
    await Promise.all([loadAnswers(setup.from === savedSetup.from ? null : setup.from, whatIf), calculate()]);
    onSaved?.(text);
  };

  const showRbd = async (key) => {
    if (shown === key) return setShown(null);
    setShown(key);
    if (!graph) getRbd(rbdId).then((d) => setGraph(d.graph), () => setGraph({ nodes: [], edges: [] }));
  };

  const resultRow = (i) => (result && !calc.stale ? result.phases?.[i] : null);
  // The one length of a plain mission: its single phase's duration (a new phase when it has none).
  const setLength = (v) => change((rs) => (rs.length ? rs.map((r, i) => (i === 0 ? { ...r, duration: v } : r))
    : [{ ...newPhase(0, []), name: "Mission", duration: v }]));
  const pickStart = (patchStart) => {
    setStart((st) => ({ ...st, ...patchStart }));
    setStartDirty(true);
    setDirty(true);
    onDirty?.(true);
    setCalc((c) => ({ ...c, stale: true }));
  };
  const fitted = detail?.age_now?.age != null;
  const u = unitWord(unit);
  const title = detail ? `Mission: ${detail.mission.name}` : "Mission";
  // The phase view's phase (null: the mission's view, or a phase that's gone).
  const atRow = answersMode && at != null ? rows[at] || null : null;
  // A new phase opens for its name and duration, and what it still needs is said only at the next
  // Save or Calculate, not the moment it's added (a blank row with a red error).
  const addPhase = () => {
    setTried(false);
    if (answersMode) setAt(rows.length);
    change((rs) => {
      const p = newPhase(rs.length, rs);
      setOpen((st) => new Set([...st, p.key]));
      return [...rs, p];
    });
  };
  const removePhase = (key) => change((rs) => rs.filter((r) => r.key !== key));
  // The mission's clock (operating or calendar time): its phases' durations follow it. On calendar
  // time they're shown and typed in its calendar unit, through its duty (the answers' per_day); the
  // records keep operating time, as before.
  const ansClock = ans.data?.clock || null;
  const conv = {
    clock: setupOn ? setup.clock : "operating",
    perDay: ansClock?.per_day ?? null,
    calUnit: ansClock?.calendar_length?.unit || "days",
    unit,
    label: (setupOn && setup.clock !== "calendar" && String(setup.label || "").trim()) || ansClock?.label || u,
  };
  const shownLength = (v) => {
    const p = phaseShown(v, conv);
    return p.value == null ? "—" : `${fmt(p.value)} ${p.unit}`;
  };
  // The answers under their table of built items are the design's own: folded to its figure where the items fly
  // it from their own ages and nothing here waits to be done.
  const own = ans.data;
  const foldOwn = itemsAged && !dirty && !whatIfWaiting && !calc.needs?.length && !ans.error
    && own?.chance?.value != null && !own.blocked?.length && !own.out_of_date?.length;
  const answers = calc.needs?.length && !calc.stale ? (
    <MissionNeedsModels blocks={calc.needs} readOnly={readOnly} onOpenRbd={onOpenRbd}
                        onLeaveOut={(ids) => change((rs) => leaveOut(rs, ids))} />
  ) : (
    <MissionAnswers answers={dirty || whatIfWaiting ? null : ans.data} busy={ans.busy} error={dirty ? null : ans.error} onOpenRbd={onOpenRbd}
                    waiting={whatIfWaiting && !dirty ? "starting" : "phases"}
                    onRefresh={readOnly ? null : refresh} refreshing={refreshing} builtCopies={detail?.built_copies} quiet={itemsAged}
                    position={position} onReadings={readOnly ? null : readingsIn}>
      {!itemsAged && result && !calc.stale && <PartRisk result={result} name={title} />}
    </MissionAnswers>
  );
  const missionView = answersMode && detail && !atRow ? (
    <>
      <div className="stack gap-1-5">
        <Field label="Mission name" className="mission-name-field">
          <TextInput value={name} maxLength={80} disabled={readOnly}
                     onChange={(e) => { setName(e.target.value); setDirty(true); onDirty?.(true); }} />
        </Field>
        <p className="text-muted sm mission-on wrap-anywhere">
          Covers <b>{position.name}</b> and what&apos;s inside it, nothing above it. Runs on <b>{detail.rbd.name}</b>
          {onOpenRbd ? <> (<button type="button" className="link" onClick={onOpenRbd}>open it</button>)</> : null}
          : {rows.length} phase{rows.length === 1 ? "" : "s"}, {shownLength(total)} in all
          {conv.clock === "calendar" && conv.perDay ? ` (${fmt(total)} ${ansClock?.label || u})` : ""}.{" "}
          <ShowMe help={{ guide: "missions" }}>Read the guide</ShowMe>
        </p>
        <DesignLinks detail={detail} />
      </div>
      {/* The answers over the set-up they come from. A design's items first: their figures are what's asked for, and
          the design's own is a row there. */}
      {detail.built_copies?.length > 0 && <BuiltItems detail={detail} onAged={setItemsAged} />}
      {foldOwn ? <Fold title="Answers for the design" summary={`${pct(own.chance.value)}, from new`}>{answers}</Fold> : (
        <Section className="mission-sec" id="mission-answers-h" title={detail.built_copies?.length ? "Answers for the design" : "Answers"}>{answers}</Section>
      )}
      <Section className="mission-sec" id="mission-setup-h" title="Set-up">
        {setupOn && <MissionSetup value={setup} onChange={editSetup} withFrom={!simple} tried={tried} disabled={readOnly}
                                  conversion={setup.clock === "calendar" && !dirty ? ansClock?.words : ""}
                                  blocks={startBlocks(ans.data?.start_ages, covRows)} />}
        {simple && (
          <div className="mission-simple-start">
            <ChoiceChips label="Starts at" disabled={readOnly} value={start.mode} onChange={(v) => v && pickStart({ mode: v })}
                         options={[
                           { value: "new", label: "New", title: "The item starts the mission new (age 0)" },
                           ...(fitted || start.mode === "now" ? [{ value: "now", label: fitted ? `Its age now (${lengthText(detail.age_now.age, unit)})` : "Its age now" }] : []),
                           { value: "age", label: "An age", title: "An age you give, in the model's unit" },
                         ]} />
            {start.mode === "age" && (
              <QuantityInput label={`Age it starts at${u ? ` (${u})` : ""}`} suffix={u} min="0" placeholder="Age" disabled={readOnly}
                             invalid={!!(startBad && tried)} value={start.age} onChange={(x) => pickStart({ age: x })} />
            )}
          </div>
        )}
        {!setupOn && !simple && <p className="text-muted sm wrap-anywhere m-0">This mission is stored on a shared RBD: its start and calendar are set on missions with an RBD of their own.</p>}
      </Section>
      <Section className="mission-sec" id="mission-phases-h" title="Phases">
        {rows.length === 0 ? <EmptyState inline>No phases yet. Add the first: a start-up, steady running, a peak…</EmptyState> : (
          <div className="maint-scroll mission-phase-scroll">
            <table className="table table-compact">
              <thead>
                <tr><th scope="col">#</th><th scope="col">Phase</th><th scope="col" className="num">Duration</th>
                  <th scope="col" className="num">Completes</th><th scope="col">Weakest block <ColumnTip about="Weakest block">The block behind most of the phase's failures, and its share of them (not its chance of failing)</ColumnTip></th>{!readOnly && <th scope="col"><span className="sr-only">Move or remove</span></th>}</tr>
              </thead>
              <tbody>
                {rows.map((row, i) => {
                  const res = resultRow(i);
                  const needs = phaseNeeds(byPhase[i] || []);
                  return (
                    <tr key={row.key}>
                      <td className="num mission-phase-at">{i + 1}</td>
                      <td><button type="button" className="link mission-phase-open" onClick={() => setAt(i)}>{row.name || "(no name)"}</button></td>
                      <td className="num" data-label="Duration">{row.duration === "" || row.duration == null ? "—" : shownLength(row.duration)}</td>
                      <td className="num" data-label="Completes">{res?.waiting || (needs.length && !res) ? <Chip tone="warning" title={`Needs a value: ${needs.join(", ")}`}>Needs values</Chip>
                        : res ? pct(phaseCompletes(res)) : <span className="rw-blank">—</span>}</td>
                      <td data-label="Weakest block">{res?.weakest ? <><Weakest of={res} /> <span className="text-muted sm">of the phase&apos;s failures</span></> : <span className="rw-blank">—</span>}</td>
                      {!readOnly && (
                        <td className="mission-phase-tools">
                          <button type="button" className="ghost sm" onClick={() => change((rs) => movePhase(rs, i, -1))} disabled={i === 0}
                                  aria-label={`Move ${row.name || `phase ${i + 1}`} earlier`} title="Earlier">↑</button>
                          <button type="button" className="ghost sm" onClick={() => change((rs) => movePhase(rs, i, 1))} disabled={i === rows.length - 1}
                                  aria-label={`Move ${row.name || `phase ${i + 1}`} later`} title="Later">↓</button>
                          <button type="button" className="ghost sm" onClick={() => removePhase(row.key)}
                                  aria-label={`Remove ${row.name || `phase ${i + 1}`}`} title="Remove">×</button>
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {!readOnly && <button type="button" className="secondary sm" disabled={rows.length >= 50} onClick={addPhase}>Add a phase</button>}
      </Section>
      {!dirty && result && !calc.stale && <MissionCurve result={result} unit={unit} name={title} />}
    </>
  ) : null;
  const ai = atRow ? rows.indexOf(atRow) : -1;
  const atRes = atRow ? resultRow(ai) : null;
  const atCovs = atRow ? byPhase[ai] || [] : [];
  const phaseView = atRow ? (
    <>
      <Section className="mission-sec" id="phase-setup-h" title="Set-up">
        <div className="mission-phase-fields">
          <Field label="Phase name" id={`mission-phase-name-${atRow.key}`}>
            <TextInput value={atRow.name} placeholder="e.g. Cruise" maxLength={80} disabled={readOnly}
                       onChange={(e) => patch(atRow.key, { name: e.target.value })} />
          </Field>
          <Field label="Duration">
            <PhaseDuration key={`${atRow.key}:${conv.clock}:${conv.perDay}`} duration={atRow.duration} conv={conv} disabled={readOnly}
                           onChange={(d) => patch(atRow.key, { duration: d })} />
          </Field>
          {measures.map((ms) => (
            <Field key={ms} label={ms} help={`Blocks with a life in ${ms.toLowerCase()} wear by this count, not the duration.`}>
              <QuantityInput label={`${ms} in ${atRow.name || "this phase"}`} suffix={ms.toLowerCase()} min="0" disabled={readOnly} placeholder="0"
                             value={atRow.usage?.[ms] ?? ""} onChange={(x) => patch(atRow.key, { usage: { ...(atRow.usage || {}), [ms]: x } })} />
            </Field>
          ))}
        </div>
        <p className="mission-phase-line text-muted xs">{phaseLine(atRow, { blocks, votes })}</p>
        <MissionBlockGrid blocks={blocks} phases={[atRow]} readOnly={readOnly} onChange={patch} title="What runs in this phase" />
        {votes.map((v) => (
          <Field key={v.id} label={`${v.label}: working inputs needed`}>
            <QuantityInput label={`${v.label}: working inputs needed`} suffix={`of ${v.inputs}`} chars={3} min="1" max={v.inputs || undefined}
                           step="1" inputMode="numeric" disabled={readOnly} placeholder={String(v.n)}
                           value={atRow.votes[v.id]} onChange={(x) => patch(atRow.key, { votes: { ...atRow.votes, [v.id]: x } })} />
          </Field>
        ))}
      </Section>
      <Section className="mission-sec" id="phase-covs-h" title="Covariates in this phase">
        {atCovs.length === 0 ? (
          <p className="text-muted sm wrap-anywhere m-0">No block in this RBD has use or environment covariates left open: each block keeps one life model.</p>
        ) : (
          <PhaseCovariateList key={atRow.key} rows={atCovs} phase={atRow} idPrefix={`mp-${atRow.key}`} readOnly={readOnly} unit={unit}
                              onChange={(next) => patch(atRow.key, next)} />
        )}
      </Section>
      <Section className="mission-sec" id="phase-result-h" title="Result">
        {dirty ? <p className="text-muted sm wrap-anywhere m-0" role="status"><Chip tone="warning">Not yet worked out with your phases</Chip> Save (or Calculate) to work it out with your changes.</p>
          : atRes?.waiting ? <Chip tone="warning">Needs values: {phaseNeeds(atCovs).join(", ")}</Chip>
          : atRes ? (
            <dl className="mission-phase-result-list">
              <div><dt>Completes</dt><dd><b>{pct(phaseCompletes(atRes))}</b> <span className="text-muted">once this phase has started</span></dd></div>
              <div><dt>Still going</dt><dd><b>{pct(atRes.reliability_at_end)}</b> <span className="text-muted">at its end, from the mission's start</span></dd></div>
              {atRes.weakest && <div><dt>Weakest block</dt><dd><b>{atRes.weakest.label}</b> <span className="text-muted">{fmt(atRes.weakest.share * 100)}% of this phase's failures{driversText(atRes) ? `; also ${driversText(atRes)}` : ""}</span></dd></div>}
            </dl>
          ) : <p className="text-muted sm wrap-anywhere m-0">{calc.busy ? "Calculating…" : "Calculate to work it out."}</p>}
      </Section>
      <nav className="mission-phase-nav cluster flex-nowrap items-stretch justify-between" aria-label="Phases">
        <button type="button" className="secondary sm" disabled={ai <= 0} onClick={() => setAt(ai - 1)}>‹ Previous phase</button>
        <button type="button" className="secondary sm" disabled={ai >= rows.length - 1} onClick={() => setAt(ai + 1)}>Next phase ›</button>
      </nav>
    </>
  ) : null;

  return (
    <TablePane title={atRow ? `Phase ${rows.indexOf(atRow) + 1} of ${rows.length}` : "Mission"}
               subject={atRow ? atRow.name || "(no name)" : `${detail?.mission?.name || "…"} · ${position.name}`} phone={phone} busy={saving}
               actions={atRow ? (
                 <button type="button" className="link mission-back" onClick={() => setAt(null)} aria-label={`Back to ${name || detail?.mission?.name}`}
                         title={`Back to ${name || detail?.mission?.name}`}>
                   {phone ? "‹ Mission" : `‹ Back to ${name || detail?.mission?.name}`}
                 </button>
               ) : null}
               headingRef={headingRef} onClose={onClose} className="mission-pane">
      <div className="mission">
        {error && (
          <InlineError>
            {error.status === 404 ? "This mission isn't there any more: it was deleted, or its RBD was." : `The mission didn't load: ${error.message}`}
          </InlineError>
        )}
        {!detail && !error && <Loading inline as="p" label="Opening the mission…" />}
        {detail && answersMode && (
          <>
            {missionView}
            {phaseView}
            {tried && errors.length > 0 && <InlineError as="ul">{errors.map((e) => <li key={e}>{e}</li>)}</InlineError>}
            {saveError && <p className="field-error" role="alert">{saveError}</p>}
            <div className="actions">
              <span className="mission-foot-gap" />
              {!readOnly && onDelete && !atRow && (
                <button type="button" className="secondary danger" onClick={onDelete} disabled={saving}>Delete…</button>
              )}
              <button type="button" className={dirty && !readOnly ? "secondary" : ""} onClick={() => calculate()}
                      disabled={calc.busy || !rows.length} aria-busy={calc.busy || undefined} data-wt="mission-calculate">
                {calc.busy ? "Calculating…" : "Calculate"}
              </button>
              {!readOnly && (
                <button type="button" onClick={save} disabled={!(dirty || setupChanged) || saving} aria-busy={saving || undefined}>
                  {saving ? "Saving…" : "Save"}
                </button>
              )}
            </div>
            {readOnly && <p className="text-muted sm wrap-anywhere m-0">This RBD isn't yours to change: you can work its missions out, not edit them.</p>}
          </>
        )}
        {detail && !answersMode && (
          <>
            <div className="stack gap-1-5">
              <Field label="Mission name" className="mission-name-field">
                <TextInput value={name} maxLength={80} disabled={readOnly}
                           onChange={(e) => { setName(e.target.value); setDirty(true); onDirty?.(true); }} />
              </Field>
              {lengthOnly ? (
                <p className="text-muted sm mission-on wrap-anywhere">
                  Runs on <b>{detail.rbd.name}</b>{u ? `, in ${u}` : ""}: the chance its item lasts the mission&apos;s length from the age it starts at.{" "}
                  <ShowMe help={{ guide: "missions-and-phases" }}>Read the guide</ShowMe>
                </p>
              ) : (
              <p className="text-muted sm mission-on wrap-anywhere">
                Runs on <b>{detail.rbd.name}</b>{onOpenRbd ? <> (<button type="button" className="link" onClick={onOpenRbd}>open it</button>)</> : null}{u ? `, in ${u}` : ""}: {rows.length} phase{rows.length === 1 ? "" : "s"},{" "}
                {lengthText(total, unit)} in all. The blocks age through the whole mission (a spare idle on standby only as fast as its setting): wear in one phase stays for the next.{" "}
                <ShowMe help={{ guide: "missions-and-phases" }}>Read the guide</ShowMe>
              </p>
              )}
            </div>
            {simple && (
              <section className="mission-simple" aria-label="Length and starting age">
                {lengthOnly && (
                  <Field label="Length" size="compact">
                    <QuantityInput label="Length" unit={u || null} chars={8} min="0" value={rows[0]?.duration ?? ""} placeholder="e.g. 200"
                                   disabled={readOnly} invalid={tried && phaseErrors.length ? true : undefined}
                                   onChange={(text) => setLength(text)} />
                  </Field>
                )}
                <div className="mission-simple-start">
                  <ChoiceChips label="Starts at" disabled={readOnly} value={start.mode}
                               onChange={(v) => v && pickStart({ mode: v })}
                               options={[
                                 { value: "new", label: "New", title: "The item starts the mission new (age 0)" },
                                 ...(fitted || start.mode === "now" ? [{ value: "now", label: fitted ? `Its age now (${lengthText(detail.age_now.age, unit)})` : "Its age now",
                                   title: `The fitted item's age now, read each time it's worked out${detail?.age_now?.note ? `: ${detail.age_now.note}` : ""}` }] : []),
                                 { value: "age", label: "An age", title: "An age you give, in the model's unit" },
                               ]} />
                  {start.mode === "age" && (
                    <QuantityInput label={`Age it starts at${u ? ` (${u})` : ""}`} unit={u || null} chars={8} min="0" size="compact"
                                   value={start.age} placeholder="Age" disabled={readOnly}
                                   invalid={startBad && tried ? true : undefined} onChange={(text) => pickStart({ age: text })} />
                  )}
                  {start.mode === "now" && !fitted && (
                    <span className="text-muted sm wrap-anywhere">{detail?.age_now?.reason ? `Its age can't be read (${detail.age_now.reason}), so it's worked out from new.` : "Its age can't be read here, so it's worked out from new."}</span>
                  )}
                </div>
              </section>
            )}

            {(detail.series_warning || result?.series_warning) && (
              <section className="mission-ph mission-series" role="note" aria-label="Blocks placed in series">
                <p>
                  <b>Check the wiring:</b> {result?.series_warning || detail.series_warning}{" "}
                  {onOpenRbd && <button type="button" className="secondary sm" onClick={onOpenRbd}>Open the RBD</button>}
                </p>
              </section>
            )}
            <OutOfDate stale={missionStale({ result, answers: ans.data, detail })} onRefresh={readOnly ? null : refresh} busy={refreshing} />
            {calc.needs?.length && !calc.stale ? (
              <MissionNeedsModels blocks={calc.needs} readOnly={readOnly} onOpenRbd={onOpenRbd}
                                  onLeaveOut={(ids) => change((rs) => leaveOut(rs, ids))} />
            ) : (
              <MissionAnswer result={calc.stale ? null : result} busy={calc.busy} error={calc.error} pro={calc.pro}
                             stale={calc.stale} total={total} unit={unit} name={title} simple={simple} />
            )}
            {!calc.stale && !calc.error && (
              <MissionPlaceholders result={result} readOnly={readOnly} onOpenRbd={onOpenRbd}
                                   onLeaveOut={(ids) => change((rs) => leaveOut(rs, ids))} />
            )}

            {!lengthOnly && <MissionBlockGrid blocks={blocks} phases={rows} readOnly={readOnly} onChange={patch} />}

            {detail.problems?.length > 0 && (
              <p className="field-error">{detail.problems.map((p) => `${p.label}: ${p.problem}`).join(" · ")}</p>
            )}

            {!lengthOnly && (
            <ol className="mission-phases" aria-label={`${title}: phases`}>
              {rows.map((row, i) => {
                const covs = byPhase[i] || [];
                const needs = phaseNeeds(covs);
                const isOpen = open.has(row.key);
                const res = resultRow(i);
                const done = phaseCompletes(res);
                const bodyId = `mission-phase-${row.key}`;
                return (
                  <li key={row.key} className={"mission-phase" + (isOpen ? " is-open" : "")}>
                    <div className="mission-phase-head">
                      <button type="button" className="ghost sm mission-phase-toggle" aria-expanded={isOpen} aria-controls={bodyId}
                              onClick={() => toggle(row.key)} aria-label={`${isOpen ? "Close" : "Open"} phase ${i + 1}, ${row.name || "no name"}`}>
                        <span aria-hidden="true">{isOpen ? "▾" : "▸"}</span> <span className="mission-phase-n">{i + 1}</span>
                      </button>
                      <Field label={`Name of phase ${i + 1}`} labelHidden size="compact" id={`mission-phase-name-${row.key}`}
                             className="mission-phase-name">
                        <TextInput value={row.name} placeholder="Name" maxLength={80} disabled={readOnly}
                                   onChange={(e) => patch(row.key, { name: e.target.value })} />
                      </Field>
                      <QuantityInput label={`Duration of phase ${i + 1}${u ? ` (${u})` : ""}`} unit={u || null} min="0" size="compact"
                                     value={row.duration} placeholder="Duration" disabled={readOnly}
                                     onChange={(text) => patch(row.key, { duration: text })} />
                      {measures.map((ms) => (
                        <QuantityInput key={ms} label={`${ms} in ${row.name || `phase ${i + 1}`}`} unit={ms.toLowerCase()} min="0" size="compact"
                                       value={row.usage?.[ms] ?? ""} placeholder="0" disabled={readOnly}
                                       onChange={(text) => patch(row.key, { usage: { ...(row.usage || {}), [ms]: text } })} />
                      ))}
                      <span className="mission-phase-result">
                        {res?.waiting || (needs.length && !res) ? (
                          <Chip tone="warning" title={`Needs a value: ${needs.join(", ")}`}>Needs values</Chip>
                        ) : res ? (
                          <span title="The chance the mission gets through this phase once it has started; then the chance it's still going at the phase's end">
                            Completes <b>{pct(done)}</b><span className="text-muted sm"> · {pct(res.reliability_at_end)} still going</span>
                          </span>
                        ) : <span className="rw-blank">—</span>}
                      </span>
                      {!readOnly && (
                        <span className="mission-phase-tools">
                          <button type="button" className="ghost sm" onClick={() => change((rs) => movePhase(rs, i, -1))} disabled={i === 0}
                                  aria-label={`Move phase ${i + 1} earlier`} title="Earlier">↑</button>
                          <button type="button" className="ghost sm" onClick={() => change((rs) => movePhase(rs, i, 1))} disabled={i === rows.length - 1}
                                  aria-label={`Move phase ${i + 1} later`} title="Later">↓</button>
                          <button type="button" className="ghost sm" onClick={() => change((rs) => rs.filter((r) => r.key !== row.key))}
                                  aria-label={`Remove phase ${i + 1}`} title="Remove">×</button>
                        </span>
                      )}
                    </div>
                    <p className="mission-phase-line text-muted xs">{phaseLine(row, { blocks, votes })}
                      {res?.weakest ? <> · {result?.placeholders?.length ? "Weakest with a model" : "Weakest"}: <b>{res.weakest.label}</b> ({fmt(res.weakest.share * 100)}% of this phase's failures){driversText(res) ? `; also ${driversText(res)}` : ""}</> : null}
                    </p>
                    {isOpen && (
                      <div className="mission-phase-body" id={bodyId}>
                        <Section headingLevel={4} label={`Covariates in ${row.name || `phase ${i + 1}`}`} title="Covariates in this phase">
                          {covs.length === 0 ? (
                            <p className="text-muted sm wrap-anywhere m-0">No block in this RBD has use or environment covariates left open: each block keeps one life model.</p>
                          ) : (
                            <PhaseCovariates rows={covs} phase={row} idPrefix={`mp-${row.key}`} readOnly={readOnly}
                                             onChange={(next) => patch(row.key, next)} />
                          )}
                        </Section>
                        {votes.map((v) => (
                          <Field key={v.id} label={`${v.label}: working inputs needed`} size="compact">
                            <QuantityInput inputMode="numeric" min="1" max={v.inputs || undefined} step="1" chars={3} disabled={readOnly}
                                           unit={`of ${v.inputs}`} value={row.votes[v.id] ?? ""} placeholder={String(v.n)}
                                           onChange={(text) => patch(row.key, { votes: { ...row.votes, [v.id]: text } })} />
                          </Field>
                        ))}
                        <button type="button" className="secondary sm" onClick={() => showRbd(row.key)} aria-expanded={shown === row.key}>
                          {shown === row.key ? "Hide the RBD" : "Show the RBD"}
                        </button>
                        {shown === row.key && (
                          graph ? (
                            <figure className="mission-rbd">
                              <Suspense fallback={<p className="text-muted sm wrap-anywhere m-0">Drawing the RBD…</p>}>
                                <RbdDiagramView graph={graph} dim={fadedIn(row)} label={`The RBD in ${row.name}: faded blocks aren't needed or are standing by`} />
                              </Suspense>
                              <figcaption className="text-muted sm wrap-anywhere m-0">
                                {fadedIn(row).size ? "Faded blocks aren't needed in this phase (they still age) or stand by (they don't)." : "Every block runs in this phase."}
                              </figcaption>
                            </figure>
                          ) : <p className="text-muted sm wrap-anywhere m-0">Drawing the RBD…</p>
                        )}
                      </div>
                    )}
                  </li>
                );
              })}
            </ol>
            )}
            {rows.length === 0 && !lengthOnly && <EmptyState inline>No phases yet. Add the first: a start-up, steady running, a peak…</EmptyState>}

            {tried && errors.length > 0 && (
              <InlineError as="ul">{errors.map((e) => <li key={e}>{e}</li>)}</InlineError>
            )}
            {saveError && <p className="field-error" role="alert">{saveError}</p>}
            <div className="actions">
              {!readOnly && !lengthOnly && (
                <button type="button" className="secondary" disabled={rows.length >= 50} onClick={addPhase}>
                  Add a phase
                </button>
              )}
              <span className="mission-foot-gap" />
              {!readOnly && onDelete && (
                <button type="button" className="secondary danger" onClick={onDelete} disabled={saving}>Delete…</button>
              )}
              <button type="button" className={dirty && !readOnly ? "secondary" : ""} onClick={() => calculate()}
                      disabled={calc.busy || !rows.length} aria-busy={calc.busy || undefined} data-wt="mission-calculate">
                {calc.busy ? "Calculating…" : "Calculate"}
              </button>
              {!readOnly && (
                <button type="button" onClick={save} disabled={!(dirty || setupChanged) || saving} aria-busy={saving || undefined}>
                  {saving ? "Saving…" : "Save"}
                </button>
              )}
            </div>
            {readOnly && <p className="text-muted sm wrap-anywhere m-0">This RBD isn't yours to change: you can work its missions out, not edit them.</p>}
          </>
        )}
      </div>
    </TablePane>
  );
}

// A new mission's name, asked first in the table pane (Add a mission): nothing is saved, and no RBD
// made, until it's named. Its RBD is then built and saved as "<position> — <name>", so the RBDs list
// never fills with "Mission 1"s. `taken`: the position's mission names (a clash is said as typed).
//   position {id, name}   onCreate(name) a promise (a refusal's message shows here)   onClose()
// `on`: the model it's flown on, when added from a model row's menu (that RBD's name, or the model in use).
//   scopes [{id, name}]: the position and each one above it, top first; onScope(id) opens the form there.
export function NewMissionPane({ position, taken = [], on = null, phone = false, headingRef = null, onCreate, onClose, runsOn = null, fitted = false,
  scopes = null, onScope = null }) {
  // `runsOn` (the Missions tab): what it can run on (missionSetup.js runsOnOptions); with it, the
  // form asks for the setup too: start, length (its first phase), calendar and starting state.
  const full = Array.isArray(runsOn);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  const [tried, setTried] = useState(false);
  const [pick, setPick] = useState(() => (full && runsOn.length ? runsOn[0].value : ""));
  // An asset with items fitted starts "As today" (each block at its item's age), and so does a design whose
  // built items count their use (`as_today` with the measures); any other design, new.
  const [setup, setSetup] = useState(() => ({ ...DEFAULT_SETUP, ...(fitted ? { from: "today" } : {}), length: { ...NEW_LENGTH } }));
  const chosen = useRef(false); // the setup was changed by hand: the design's own start no longer sets it
  // What its phases would count besides time (landings, starts): a box each beside the length (#999).
  const [measures, setMeasures] = useState([]);
  const [built, setBuilt] = useState([]); // a design's: the serials of the items that get this mission too
  const [counts, setCounts] = useState({});
  useEffect(() => {
    if (!full) return undefined;
    let live = true;
    getMissionMeasures(position.id, runsOnBody(pick)).then((d) => {
      if (!live) return;
      setMeasures(d.measures || []);
      setBuilt(d.built || []);
      if (d.as_today && !chosen.current) setSetup((s) => ({ ...s, from: "today" }));
    }, () => live && setMeasures([]));
    return () => { live = false; };
  }, [full, position.id, pick]);
  // Built from its positions: unmarked look-alikes inside are asked about first, as Make an RBD asks
  // (RedundancyAsk, rbd_derive's look-alike rule); the answers are saved as sets on the tree.
  const [askSets, setAskSets] = useState([]);
  const [askAnswers, setAskAnswers] = useState({});
  const fromTree = full && pick === "tree";
  useEffect(() => {
    if (!fromTree) { setAskSets([]); return undefined; }
    let live = true;
    generatePositionRbd(position.id, { check: true }).then((r) => live && setAskSets(r.ask || []), () => live && setAskSets([]));
    return () => { live = false; };
  }, [fromTree, position.id]);
  const askWhy = fromTree ? askProblem(askSets, askAnswers) : null;
  const countsBody = Object.fromEntries(measures.filter((k) => String(counts[k] ?? "").trim() !== "").map((k) => [k, Number(counts[k])]));
  const countsBad = Object.values(countsBody).some((v) => !Number.isFinite(v) || v < 0);
  const clean = name.trim().replace(/\s+/g, " ");
  const clash = clean && taken.some((t) => String(t || "").trim().toLowerCase() === clean.toLowerCase());
  const setupErrs = full ? setupErrors(setup, { withLength: true }) : {};
  const nameWhy = !clean ? "Give the mission a name." : clash ? `${position.name} already has a mission named “${clean}”.` : null;
  const runsWhy = full && !runsOn.length ? `${position.name} has nothing a mission can run on: give it a model, an RBD or positions inside.` : null;
  const why = nameWhy || runsWhy;
  // Why the greyed button is greyed, a muted line beside it (Reason.md, TablePane.md): the first thing
  // to do. The fields' own errors turn red only once the user tries to add it, never as the pane opens.
  const blocked = why || askWhy || setupErrs.start || setupErrs.length || setupErrs.calendar || (countsBad ? "Enter each count as 0 or more." : null);
  const save = async (e) => {
    e?.preventDefault();
    setTried(true);
    if (blocked || busy) return;
    setBusy(true);
    setFailed(null);
    try {
      for (const g of fromTree ? groupBodiesFrom(arrangementsFrom(askSets, askAnswers)) : []) await createRedundancyGroup(g);
      if (fromTree && askSets.length) setAskSets([]);
      await onCreate(clean, full ? { ...runsOnBody(pick), setup: setupBody(setup), length: { value: Number(setup.length.value), unit: setup.length.unit },
        counts: countsBody } : undefined);
    } catch (err) {
      setFailed(err.message);
      setBusy(false);
    }
  };
  const picked = full ? runsOn.find((o) => o.value === pick) : null;
  return (
    <TablePane title="New mission" subject={position.name} phone={phone} busy={busy} headingRef={headingRef} onClose={onClose}
               className="mission-pane">
      <form className="mission mission-new" onSubmit={save} noValidate
            // Enter in a one-line field with the button greyed (no submit fires): the problems turn red.
            onKeyDown={(e) => { if (e.key === "Enter" && blocked && e.target.tagName === "INPUT") setTried(true); }}>
        <div className="mission-form">
          <Field label="Mission name" error={tried && nameWhy ? nameWhy : null}>
            <TextInput value={name} maxLength={80} autoFocus disabled={busy} placeholder="e.g. Summer peak, Survey run"
                       onChange={(e) => setName(e.target.value)} />
          </Field>
          {full && (
            // What it covers, said before it's made: a mission covers the position it's added on and
            // what's inside it, so one added with a part picked in the tree covers that part alone.
            <Field label="For" help={scopes && scopes.length > 1 && scopes[0].id !== position.id
              ? `Only ${position.name} and what's inside it. Pick ${scopes[0].name} to cover all of it.`
              : [`${position.name} and everything inside it.`, builtToo(built)].filter(Boolean).join(" ")}>
              {scopes && scopes.length > 1 && onScope ? (
                <Select value={position.id} disabled={busy} onChange={(e) => onScope(e.target.value)}>
                  {scopes.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
                </Select>
              ) : <TextInput value={position.name} readOnly disabled />}
            </Field>
          )}
          {full ? (
            <>
              <MissionSetup value={setup} onChange={(next) => { chosen.current = true; setSetup(next); }} withLength tried={tried} disabled={busy} sections
                            counts={{ measures, values: counts, onChange: setCounts }}
                            runsOn={(
                              <Field label="Runs on" error={tried && runsWhy ? runsWhy : null}
                                     help={picked?.value === "tree" ? `${picked.hint}.`
                                       : picked ? `${picked.hint}. It gets its own copy, so the original never changes.` : null}>
                                <Select value={pick} disabled={busy || !runsOn.length} onChange={(e) => setPick(e.target.value)}>
                                  {runsOn.map((o) => <option key={o.value} value={o.value}>{o.label}{o.value.startsWith("rbd:") ? ` (${o.hint.toLowerCase()})` : ""}</option>)}
                                </Select>
                              </Field>
                            )} />
              {fromTree && <RedundancyAsk sets={askSets} answers={askAnswers} onChange={setAskAnswers} tried={tried} disabled={busy} />}
              <p className="text-muted sm mission-form-note wrap-anywhere">
                A mission is a saved what-if: this system run through phases. It starts as one phase of this length; add phases,
                their covariates and the blocks each needs once it&apos;s made. It uses the current maintenance plan.{" "}
                <ShowMe help={{ guide: "missions" }}>Read the guide</ShowMe>
              </p>
            </>
          ) : (
          <p className="text-muted sm wrap-anywhere m-0">
            A mission is the system run through phases, each with its own length and the blocks it needs.{" "}
            {on ? <>Adding it makes an RBD of its own from {on}, named after the mission; you then give it its phases.</>
              : <>Adding it builds an RBD of its own from what&apos;s inside {position.name}, named after the mission; you then give it its phases.</>}{" "}
            <ShowMe help={{ guide: "missions-and-phases" }}>Read the guide</ShowMe>
          </p>
          )}
          {failed && <p className="field-error" role="alert">{failed}</p>}
          <div className="actions mission-form-foot">
            <Reason className="mission-foot-why">{busy ? null : blocked}</Reason>
            <span className="mission-foot-gap" />
            <button type="button" className="ghost" onClick={onClose} disabled={busy}>Cancel</button>
            <button type="submit" disabled={busy || !!blocked} aria-busy={busy || undefined}>{busy ? "Adding…" : "Add the mission"}</button>
          </div>
        </div>
      </form>
    </TablePane>
  );
}

// The mission's figures: the chance it completes, its bound and length, as labelled tiles.
function MissionAnswer({ result, busy, error, pro, stale, total, unit, name, simple = false }) {
  if (error && pro) return <MissionProNote message={error} />;
  if (error) return <p className="field-error" role="alert">{error}</p>;
  if (!result) {
    return <p className="text-muted sm mission-wait wrap-anywhere" role="status">{busy ? "Working the mission out…" : stale ? <><Chip tone="warning">Not yet worked out with your phases</Chip> Calculate to work it out with your changes.</>
      : simple && !total ? "Give the mission its length, then Calculate." : "Calculate to work out the chance the mission completes."}</p>;
  }
  const lb = result.lower_bound;
  const waiting = result.reliability == null;
  const risky = result.riskiest;
  const ph = placeholderWarning(result);
  return (
    <>
    <ResultSummary tone={waiting || ph ? "caveat" : "neutral"} className="mission-answer"
                   stats={waiting ? [] : [
                     { label: ph ? "With placeholders" : "Completes", value: pct(result.reliability), hint: ph ? "not a real figure" : undefined },
                     ph ? (ph.without != null ? { label: `Without ${ph.n === 1 ? "it" : "them"}`, value: pct(ph.without), hint: "the blocks with models" } : null)
                       : result.start ? null : { label: "Fails", value: pct(result.unreliability) },
                     lb ? { label: `Lower bound (${levelPct(lb.confidence)} one-sided)`, value: pct(lb.lower), hint: "at least this chance" } : null,
                     { label: "Mission length", value: lengthText(total, unit) },
                     result.start ? { label: "Starts at", value: result.start.age > 0 ? lengthText(result.start.age, unit) : "New" } : null,
                     result.interval ? { label: `Range (${levelPct(result.interval.confidence)})`, value: formatRange(result.interval.lower, result.interval.upper, pct), hint: "the simulation's precision" } : null,
                     risky && (result.phases || []).length > 1 ? { label: "Riskiest phase", value: risky.name } : null,
                   ]}>
      {answerText(result) ? `${answerText(result)} ` : null}
      {waiting && result.needs?.length ? result.needs.map((n) => `${n.phase}: ${n.lines.join("; ")}`).join(" · ") : null}
      {!waiting ? `${result.method === "exact" ? "Worked out exactly." : result.method === "out_of_date" ? "Out of date: from the models it was built with, not the ones its positions use now." : (result.method_reason || "Simulated.")} ${result.bound_note ? `${result.bound_note} ` : ""}${(result.notes || []).filter((n) => n !== result.series_warning).join(" ")}` : null}
    </ResultSummary>
    {!waiting && <MissionCurve result={result} unit={unit} name={name} />}
    </>
  );
}

// Blocks a phase needs with no life model: no answer, since no life is invented for them. Which
// they are, and what can be done: give them models in the RBD, or leave them out of the mission.
function MissionNeedsModels({ blocks, readOnly, onOpenRbd, onLeaveOut }) {
  const n = blocks.length;
  const them = n === 1 ? "it" : "them";
  return (
    <section className="mission-ph mission-ph-most" role="note" aria-label="Blocks with no model">
      <p className="mission-ph-what">
        <b>Not worked out yet:</b> {blocks.map((b) => b.label).join(", ")} {n === 1 ? "needs" : "need"} a life
        model. Reliafy doesn&rsquo;t invent one, so the mission has no answer until {n === 1 ? "it has" : "each has"} one.
      </p>
      <ul className="mission-ph-do">
        <li>
          <b>Give {them} a model:</b> set each block&rsquo;s model in the mission&rsquo;s RBD, or mark a block that never
          fails as Working there.{" "}
          {onOpenRbd && <button type="button" className="secondary sm" onClick={onOpenRbd}>Open the RBD</button>}
        </li>
        <li>
          <b>Leave {them} out:</b> mark {them} Not needed in every phase.{" "}
          {!readOnly && (
            <button type="button" className="secondary sm" onClick={() => onLeaveOut(blocks.map((b) => b.id))}>
              Leave {n === 1 ? "it" : `all ${n}`} out
            </button>
          )}
        </li>
      </ul>
    </section>
  );
}

// The blocks with no model, said plainly under the answer: which they are, what the answer is
// without them, and what can be done (give them models in the RBD, or leave them out of the
// mission: Not needed in every phase, which is also each block's own choice in the grid below).
function MissionPlaceholders({ result, readOnly, onOpenRbd, onLeaveOut }) {
  const ph = placeholderWarning(result);
  const out = (result?.placeholders_left_out || []).map((p) => p.label);
  if (!ph) {
    if (!out.length) return null;
    return (
      <p className="text-muted sm mission-ph-out wrap-anywhere" role="note">
        {out.join(", ")} {out.length === 1 ? "has" : "have"} no model and {out.length === 1 ? "is" : "are"} left out of this mission (Not needed in every phase), so the result doesn't rest on {out.length === 1 ? "it" : "them"}.
      </p>
    );
  }
  const them = ph.n === 1 ? "it" : "them";
  return (
    <section className={`mission-ph${ph.mostly ? " mission-ph-most" : ""}`} role="note" aria-label="Blocks with no model">
      {ph.n > 0 ? (
        <p className="mission-ph-what">
          <b>{ph.count.charAt(0).toUpperCase() + ph.count.slice(1)}:</b> {ph.list}. A placeholder life stands in for {ph.n === 1 ? "it" : "each"}, and the answer depends on {them}
          {ph.without != null ? <>: <b>{pct(result.reliability)}</b> with {them}, <b>{pct(ph.without)}</b> from the blocks with models alone.</> : "."}
          {ph.mostly ? " Most of the answer rests on invented lives, so don't use it for decisions yet." : ""}
          {result.phases?.some((p) => p.weakest) ? " The weakest block in each phase is picked from the blocks with models." : ""}
        </p>
      ) : (
        <p className="mission-ph-what">
          <b>{ph.count.charAt(0).toUpperCase() + ph.count.slice(1)}.</b> A placeholder life stands in for the blocks inside with no model, so the answer isn't a real figure until they have one.
        </p>
      )}
      <ul className="mission-ph-do">
        <li>
          <b>Give {them} a model:</b> set each block's model in the mission's RBD.{" "}
          {onOpenRbd && <button type="button" className="secondary sm" onClick={onOpenRbd}>Open the RBD</button>}
        </li>
        {ph.canLeaveOut && (
          <li>
            <b>Leave {them} out:</b> mark {them} Not needed in every phase, so the mission is worked out from the blocks with models.{" "}
            {!readOnly && ph.canLeaveOut && (
              <button type="button" className="secondary sm" onClick={() => onLeaveOut(result.placeholders.map((p) => p.id))}>
                Leave {ph.n === 1 ? "it" : `all ${ph.n}`} out
              </button>
            )}
          </li>
        )}
        <li><b>Or one at a time:</b> set a block Not needed in the phases that don't use it, in the grid below.</li>
      </ul>
      {out.length > 0 && <p className="mission-ph-also text-muted">Already left out: {out.join(", ")}.</p>}
    </section>
  );
}

// A phase's covariates with the one covariate input component: a value set once for the phase,
// and under each, the blocks it feeds with the value each uses, where it comes from, and a field
// for a block's own value in this phase.
// A covariate's input for CovariateInputs, from a phase's covariate row (its default only where
// every block it feeds has the same one: else the phase needs a value).
function covInput(r) {
  const ds = r.blocks.map((b) => b.default);
  const shared = ds.length && ds.every((d) => d != null && d === ds[0]) ? ds[0] : null;
  return { key: r.name, label: r.name, unit: r.unit, role: r.role, kind: r.kind, choices: r.choices,
    limits: r.limits, help: r.help, symbol: null, default: shared,
    ...(r.temperature ? { temperature: true, units: r.units, entered_unit: r.entered_unit } : {}) };
}

// What a phase's covariate feeds, and each block's own value in the phase (set with "Set a block's
// own…"): under the phase's value, in the mission editor and in a phase's own details alike.
function CovFeeds({ row, input, phase, own, setOwn, idPrefix, readOnly, onChange }) {
  // Blocks that take the phase's value (or the RBD's, or the default) are one line; a block with
  // its own value, or none, gets its own line; "Set a block's own…" adds one for this phase.
  const shown = row.blocks.filter((b) => b.missing || b.source === "override" || b.source === "own"
    || own.has(`${b.id}:${b.key}`));
  const rest = row.blocks.filter((b) => !shown.includes(b));
  const common = rest.length ? rest[0] : null;
  const same = common && rest.every((b) => b.source === common.source && b.used === common.used);
  const pickable = row.blocks.filter((b) => !shown.includes(b));
  return (
    <div className="mission-feeds">
      <span className="text-muted xs">{feedsText(row)}</span>
      <ul>
        {rest.length > 0 && same && (
          <li>
            <span className="mission-feed-uses">
              {rest.length === row.blocks.length ? (row.blocks.length > 1 ? "Each uses " : "Uses ") : `The other${rest.length > 1 ? "s use" : " uses"} `}
              {valueText(common.used, row.unit)}<span className="text-muted xs"> ({SOURCE_WORDS[common.source]})</span>
            </span>
          </li>
        )}
        {rest.length > 0 && !same && rest.map((b) => (
          <li key={`${b.id}:${b.key}`}>
            <span className="mission-feed-label">{b.label}</span>
            <span className="mission-feed-uses">uses {valueText(b.used, row.unit)}<span className="text-muted xs"> ({SOURCE_WORDS[b.source]})</span></span>
          </li>
        ))}
        {shown.map((b) => (
          <li key={`${b.id}:${b.key}`} className={b.missing ? "is-missing" : ""}>
            <span className="mission-feed-label">{b.label}</span>
            {b.missing ? (
              <span className="field-error mission-needs">needs a value</span>
            ) : b.source === "override" ? null : b.source === "own" ? (
              <span className="mission-feed-uses">uses {valueText(b.used, row.unit)}<span className="text-muted xs"> ({SOURCE_WORDS.own})</span></span>
            ) : null}
            {(b.source === "override" || own.has(`${b.id}:${b.key}`)) && (
              <CovariateInputs bare readOnly={readOnly} idPrefix={`${idPrefix}-${b.id}`}
                               inputs={[{ ...input, key: b.key, label: `${b.label}'s own in this phase` }]}
                               values={{ [b.key]: phase.block_values?.[b.id]?.[b.key] ?? "" }}
                               sources={{ [b.key]: { value: row.value ?? row.diagram ?? b.default, words: "this phase" } }}
                               onChange={(v) => onChange(withBlockValue(phase, b.id, b.key, v[b.key]))} />
            )}
          </li>
        ))}
      </ul>
      {!readOnly && pickable.length > 0 && (
        <Select className="mission-own-pick" aria-label={`Set a block's own ${row.name} in this phase`} value=""
                onChange={(e) => {
                  const v = e.target.value;
                  if (v) setOwn((st) => new Set([...st, v]));
                }}>
          <option value="">Set a block's own…</option>
          {pickable.map((b) => <option key={`${b.id}:${b.key}`} value={`${b.id}:${b.key}`}>{b.label}</option>)}
        </Select>
      )}
      {row.missing.length > 0 && (
        <p className="field-error mission-row-needs">Needs a value for {row.missing.join(", ")}: set it for the phase, or on each block.</p>
      )}
    </div>
  );
}

// A phase's covariates in its own details (the Missions tab): each one's value for the phase, one
// value or a schedule over the phase (PhaseCovValue, the editor the tree's covariate details use),
// then what it feeds and each block's own value in the phase.
function PhaseCovariateList({ rows, phase, idPrefix, readOnly, onChange, unit }) {
  const [own, setOwn] = useState(() => new Set());
  return (
    <div className="mission-cov-list stack gap-4">
      {rows.map((r) => {
        const value = phase.values?.[r.name] ?? "";
        const sched = isSchedule(value);
        const choice = r.kind === "choice" && (r.choices || []).length;
        const set = (v) => onChange(withValue(phase, r.name, v)); // typed on save (cleanPhases), as the mission editor's
        const ru = String(r.unit || "").trim();
        return (
          <div key={r.name} className="mission-cov-item">
            <Field label={`${r.name}${ru && !r.temperature ? ` (${ru})` : ""}`}
                   help={sched ? "It follows this schedule through the phase: every block it feeds takes it." : "Set once for the phase: every block it feeds takes it."}>
              <PhaseCovValue cov={r} value={value} onChange={set} unit={unit} duration={Number(phase.duration) || null} disabled={readOnly}
                             constant={choice ? (
                               <Select value={sched ? "" : value} disabled={readOnly} onChange={(e) => set(e.target.value)}>
                                 <option value="">Not set</option>
                                 {r.choices.map((c) => <option key={c.code} value={c.code}>{c.label}</option>)}
                               </Select>
                             ) : r.temperature ? (
                               <TemperatureInput input={{ ...covInput(r), label: r.name }} value={sched ? "" : value} disabled={readOnly}
                                                 placeholder={covInput(r).default != null ? String(covInput(r).default) : "—"}
                                                 onChange={set} />
                             ) : (
                               <TextInput type="number" inputMode="decimal" step="any" value={sched ? "" : value} disabled={readOnly}
                                          placeholder={covInput(r).default != null ? String(covInput(r).default) : "—"}
                                          onChange={(e) => set(e.target.value)} />
                             )} />
            </Field>
            <CovFeeds row={r} input={covInput(r)} phase={phase} own={own} setOwn={setOwn} idPrefix={`${idPrefix}-${r.name}`}
                      readOnly={readOnly} onChange={onChange} />
          </div>
        );
      })}
    </div>
  );
}

function PhaseCovariates({ rows, phase, idPrefix, readOnly, onChange }) {
  const [own, setOwn] = useState(() => new Set());
  const inputs = rows.map(covInput);
  const values = Object.fromEntries(rows.map((r) => [r.name, phase.values?.[r.name] ?? ""]));
  const sources = Object.fromEntries(rows.filter((r) => r.value == null && r.diagram != null && r.diagram !== "")
    .map((r) => [r.name, { value: r.diagram, words: "the RBD's value" }]));
  const extra = (input) => {
    const row = rows.find((r) => r.name === input.key);
    if (!row) return null;
    return <CovFeeds row={row} input={input} phase={phase} own={own} setOwn={setOwn} idPrefix={idPrefix} readOnly={readOnly} onChange={onChange} />;
  };
  return (
    <CovariateInputs inputs={inputs} values={values} idPrefix={idPrefix} sources={sources} readOnly={readOnly} extra={extra}
                     onChange={(v) => {
                       let next = phase;
                       for (const r of rows) if ((v[r.name] ?? "") !== (values[r.name] ?? "")) next = withValue(next, r.name, v[r.name]);
                       onChange({ values: next.values });
                     }} />
  );
}
