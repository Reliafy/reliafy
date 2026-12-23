import { useCallback, useEffect, useRef, useState } from "react";
import { listPositionMissions } from "../api.js";
import Chip from "./ui/Chip.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import {
  AS_TODAY_TITLE, canAddMission, noMissionWhy, completesText, worksOutWhenOpened, modelsChangedText, covStatus, feedsList, isCovRow, isPhaseRow, isRuleRow, latestOnly, missionLengthText, pct, phaseLengthText, phaseOfText, phasesText,
  placeholderTitle, placeholderTone, ruleText, newMissionLabel,
} from "../explorerMissions.js";
import { keptFigure } from "../missionFigures.js";

// The Explorer's Models tab has each position's missions in its tree, as rows under the model each
// is flown on (explorerMissions.js nestMissions): the read of every position's RBD missions, each
// mission row's cells in the Models tab's columns and its phone line. A mission opens in the table
// area (MissionPane.jsx).

// Every position's RBDs and their missions, read when the tab is on (and again on `load`). Two
// reads can be out at once (a mission saved, then its result worked out): the one asked for last
// is the one shown, whichever answers first.
export function useTreeMissions({ on, within = null }) {
  const [state, setState] = useState({ links: null, hasModel: [], otherModel: [], flyable: null, error: null });
  const asked = useRef(null);
  if (!asked.current) asked.current = latestOnly();
  const load = useCallback(() => {
    const latest = asked.current();
    return listPositionMissions(null, { within })
      .then((d) => latest() && setState({ links: d.links || [], hasModel: d.has_model || [], otherModel: d.other_model || [],
        flyable: d.flyable || null, error: null }))
      .catch((e) => latest() && setState((s) => ({ ...s, error: e.message })));
  }, [within]);
  useEffect(() => { if (on) load(); }, [on, load]);
  return { links: state.links, hasModel: state.hasModel, otherModel: state.otherModel, flyable: state.flyable, error: state.error, load };
}

// A position's roll-up on the Missions tab, with "Add a mission" a real button wherever one can be
// added (it was plain words, the action only in the row's menu). `text`: rollupText's words.
// `label`: the button's words ("New mission…" on the Missions tab).
export function MissionRollup({ text, onAdd = null, label = "Add a mission" }) {
  const tail = " · Add a mission";
  if (!String(text || "").endsWith(tail)) return text || "";
  if (!onAdd) return text.slice(0, -tail.length);
  // One span, so a flex parent (the heading's roll-up) keeps the space before the button; in the
  // heading's one-line roll-up the words give way first, then the link, each cut with an ellipsis
  // (AssetExplorer.css), never the link clipped away whole.
  return (
    <span className="mt-rollup-in">
      <span className="mt-rollup-text">{text.slice(0, -tail.length)}{" · "}</span>
      <button type="button" className="link mt-add-mission" onClick={(e) => { e.stopPropagation(); onAdd(); }}>{label}</button>
    </span>
  );
}

// The Missions tab's landing state for a position with no missions here or below, in the table area:
// says so, one line on what a mission is for, New mission… (where one can be added; else why not)
// and Read the guide.
export function MissionsLanding({ row, onAdd = null }) {
  const can = canAddMission(row);
  return (
    <EmptyState title="No missions here" guide="missions" className="missions-landing"
                actions={can && onAdd ? [{ id: "mission-new", label: newMissionLabel(row?.ref?.name), primary: true, onSelect: onAdd }] : []}
                none={!can ? `None can be added here yet: ${noMissionWhy(row, true)}.` : null}
                body="A mission is a saved what-if: this system run through phases over a stretch of time (a 10-hour sortie, a year of use), for the chance it completes and the failures to expect." />
  );
}

// A mission open in the pane with changes not yet saved or calculated: its row and
// its phases' rows say so, rather than showing the figure worked out before the changes, which
// reads as final (a one-phase 74.1% with three phases being set up).
export const UNSAVED_TITLE = "Changed in the mission and not saved: Save (or Calculate) there to work it out with your phases.";
export const isUnsavedMission = (r, unsavedId) => !!unsavedId && !isCovRow(r) && !isRuleRow(r) && r?.ref?.mission?.id === unsavedId;
export function UnsavedChip() {
  return <Chip tone="warning" title={UNSAVED_TITLE}>Not yet worked out with your phases</Chip>;
}

// One cell of a mission row (r.ref: {mission, rbd}); a phase row (r.ref.phase: {index, of,
// duration}) has its place in the mission under Phases and its own length under Length, in the
// mission's unit (the mission's row has their total). A phase's own chance is in the mission, opened.
export function MissionCell({ r, col, unsaved = null }) {
  if (col.id === "reliability" && isUnsavedMission(r, unsaved)) return <UnsavedChip />;
  // Under a phase: a covariate's value in it (flagged when unset), what it feeds; a rule's state.
  if (isCovRow(r)) {
    const st = covStatus(r.ref.cov);
    if (col.id === "phases") {
      if (st.flag === "needs") return <Chip tone="warning" title={st.title}>Needs a value</Chip>;
      if (st.flag === "unset") return <Chip tone="neutral" title={st.title}>{st.text}</Chip>;
      return <span className="ml-num" title={st.title}>{st.text}</span>;
    }
    if (col.id === "rbd") return <span className="ml-src" title={feedsList(r.ref.cov)}>{feedsList(r.ref.cov)}</span>;
    return null;
  }
  if (isRuleRow(r)) {
    if (col.id === "phases") return <span className="ml-src">{ruleText(r.ref.rule)}</span>;
    return null;
  }
  if (isPhaseRow(r)) {
    if (col.id === "phases") return <span className="ml-src">{phaseOfText(r.ref.phase)}</span>;
    if (col.id === "reliability") {
      const pr = r.ref.result;
      if (pr?.waiting) return <Chip tone="warning">Needs values</Chip>;
      return pr?.completes != null ? <span className="ml-num" title="The chance of getting through this phase, once started">{pct(pr.completes)}</span> : null;
    }
    if (col.id !== "duration") return null;
    const text = phaseLengthText(r.ref.phase, r.ref.mission.unit);
    return text ? <span className="ml-num" title={text}>{text}</span> : <span className="rw-blank">—</span>;
  }
  const m = r.ref.mission;
  switch (col.id) {
    case "phases":
      return <span className="ml-src" title={phasesText(m)}>{phasesText(m)}</span>;
    case "duration":
      return m.phases ? <span className="ml-num" title={missionLengthText(m)}>{missionLengthText(m)}</span> : <span className="rw-blank">—</span>;
    case "reliability": {
      const text = completesText(m);
      const seen = keptFigure(r.ref.rbd.id, m.id, pct);
      // A design's mission: its items' own figures, over the design's from-new one.
      if (seen?.items || (!m.result && worksOutWhenOpened(m))) {
        return seen ? <span className="ml-num" title={seen.title}>{seen.text}</span> : <span className="ml-src" title={AS_TODAY_TITLE}>{text}</span>;
      }
      if (!m.result) return <span className="rw-blank" title="Open it and Calculate">—</span>;
      if (m.result.reliability == null) return <Chip tone="warning" title={text}>Needs values</Chip>;
      // A position's model in use changed since it was built: the old figure, said to be out of date.
      if (m.out_of_date) return <Chip tone="warning" title={m.out_of_date.text}>{text} · out of date</Chip>;
      // Worked out on placeholders: the figure is shown as what it is, never alone.
      if (placeholderTone(m.result)) {
        return <Chip tone={placeholderTone(m.result)} title={placeholderTitle(m.result)}>{text} · placeholders</Chip>;
      }
      return <span className="ml-num" title={boundTitle(m.result)}>{text}</span>;
    }
    case "rbd":
      return <span className="ml-src" title={r.ref.rbd.name}>{r.ref.rbd.name}</span>;
    default:
      return null;
  }
}

// A plain mission's row says its bound in the tooltip (the Calculate pane shows it in full).
const boundTitle = (res) => (res?.lower_bound
  ? `The chance the mission completes; at least ${pct(res.lower_bound.lower)} (${Math.round(res.lower_bound.confidence * 100)}% one-sided lower bound)`
  : "The chance the mission completes");

// What a mission row is, in the Kind column: "Mission", "Phase", "Covariate", "Node status".
export function missionKindText(r) {
  if (isCovRow(r)) return "Covariate";
  if (isRuleRow(r)) return "Node status";
  if (isPhaseRow(r)) return "Phase";
  return "Mission";
}

// One cell of a mission, phase, covariate or node status row in the Models tab's columns (one
// tree-table, Derryn 22 Nov 2026): Kind says which; Source what it's made of (a mission's phases, a
// phase's place, a covariate's value, a block's state); Headline its numbers (the chance it
// completes, then its length); Used by the RBD it's flown on (a covariate: the blocks it feeds).
// The life-model columns (Mean life, B10, Confidence) have nothing for a mission.
const AS_MISSION = { source: "phases", used: "rbd" };
export function MissionModelCell({ r, col, unsaved = null }) {
  if (col.id === "kind") return <span className="ml-kind">{missionKindText(r)}</span>;
  if (col.id === "numbers") {
    if (isCovRow(r) || isRuleRow(r)) return null;
    if (isUnsavedMission(r, unsaved)) return <UnsavedChip />;
    // Not worked out yet (a mission never calculated, a phase with no result): its length alone.
    const worked = isPhaseRow(r) ? r.ref.result?.waiting || r.ref.result?.completes != null : !!r.ref.mission.result;
    const chance = worked ? MissionCell({ r, col: { id: "reliability" } }) : null;
    const length = isPhaseRow(r) ? phaseLengthText(r.ref.phase, r.ref.mission.unit)
      : r.ref.mission.phases ? missionLengthText(r.ref.mission) : "";
    if (!chance && !length) return <span className="rw-blank" title="Open it and Calculate">—</span>;
    return <span className="ml-num">{chance}{chance && length ? " · " : null}{length}</span>;
  }
  return AS_MISSION[col.id] ? <MissionCell r={r} col={{ id: AS_MISSION[col.id] }} /> : null;
}

// A row's second line on a phone.
export function missionPhoneRow(r, rollup, unsaved = null) {
  if (isUnsavedMission(r, unsaved)) {
    const line = isPhaseRow(r) ? [phaseOfText(r.ref.phase), phaseLengthText(r.ref.phase, r.ref.mission.unit)]
      : [phasesText(r.ref.mission), r.ref.mission.phases ? missionLengthText(r.ref.mission) : null];
    return { line: line.filter(Boolean).join(" · "), status: <UnsavedChip /> };
  }
  if (isCovRow(r)) {
    const st = covStatus(r.ref.cov);
    return { line: st.flag ? "" : st.text, status: st.flag === "needs" ? <Chip tone="warning">Needs a value</Chip> : st.flag ? <Chip tone="neutral">Not set</Chip> : null };
  }
  if (isRuleRow(r)) return { line: ruleText(r.ref.rule), status: null };
  if (isPhaseRow(r)) {
    const pr = r.ref.result;
    return {
      line: [phaseOfText(r.ref.phase), phaseLengthText(r.ref.phase, r.ref.mission.unit)].filter(Boolean).join(" · "),
      status: pr?.waiting ? <Chip tone="warning">Needs values</Chip>
        : pr?.completes != null ? <Chip tone="neutral" title="The chance of getting through this phase, once started">{pct(pr.completes)}</Chip> : null,
    };
  }
  if (r.type !== "mission") return { line: rollup || "", status: null };
  const m = r.ref.mission;
  const done = m.result?.reliability != null;
  const kept = keptFigure(r.ref.rbd.id, m.id, pct);
  const seen = kept?.items || worksOutWhenOpened(m) ? kept : null;
  return {
    line: [phasesText(m), m.phases ? missionLengthText(m) : null].filter(Boolean).join(" · "),
    status: seen?.items ? <Chip tone="neutral" title={seen.title}>{seen.text}</Chip>
      : done && m.out_of_date ? <Chip tone="warning" title={m.out_of_date.text}>{completesText(m)} · out of date</Chip>
      : done && m.result.models_changed ? <Chip tone="warning" title={modelsChangedText(m.result)}>{completesText(m)} · model edited</Chip>
      : done && placeholderTone(m.result) ? <Chip tone={placeholderTone(m.result)} title={placeholderTitle(m.result)}>{completesText(m)} · placeholders</Chip>
      : done ? <Chip tone="neutral" title="The chance the mission completes">{completesText(m)}</Chip>
      : seen ? <Chip tone="neutral" title={seen.title}>{seen.text}</Chip>
      : m.result ? <Chip tone="warning">Needs values</Chip> : null,
  };
}
