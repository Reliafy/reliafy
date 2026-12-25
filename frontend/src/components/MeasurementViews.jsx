import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { getMaintenancePosition, getMeasurementPoint, listSignalChannels, updateMaintenanceTask, updateMeasurementPoint } from "../api.js";
import Chip from "./ui/Chip.jsx";
import Panel from "./Panel.jsx";
import Plot from "./Plot.jsx";
import ReadingsTable from "./ReadingsTable.jsx";
import { Field, today as workspaceToday } from "./MaintenanceParts.jsx";
import FormModal from "./ui/FormModal.jsx";
import { editLabel, isSetting, pointMoveItem, readingTaskChoices, withReadingTool } from "../measurementsTab.js";
import PointMoveModal from "./PointMoveModal.jsx";
import { ChannelView } from "./SignalsPanel.jsx";
import SignalStorage from "./SignalStorage.jsx";
import { usePanelMenu } from "../panelMenu.js";
import { everyText } from "../rcmWorksheet.js";
import {
  READINGS_INTRO, canEditReadings, chartData, dayText, numberText, pageState, readingValueText, pointDates, pointMeta, rangeFact, readingDate,
  settingChangeRows, settingSummary, trendText,
} from "../measuringPoint.js";
import { ACCENT, DANGER, MUTED } from "../plotTheme.js";
import { PointReadingModal } from "../views/MaintenancePosition.jsx";
import MeterReplacedDialog, { MeterHistory } from "./MeterReplaced.jsx";
import { canReplaceMeter, meterReading } from "../restarts.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import "../views/Maintenance.css";
import "./MeasurementViews.css";
import Loading from "./ui/Loading.jsx";
import { Select } from "./ui/Controls.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import Callout from "./ui/Callout.jsx";
import LoadFailed from "./LoadFailed.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import { InlineError } from "./ui/Callout.jsx";
import Button from "./ui/Button.jsx";
import { useViewOnly } from "./MaintenanceDoor.jsx";

// A measuring point, or a sensor channel, open in full inside the Explorer's
// Measurements tab (?tab=measurements&point=<id> or &channel=<id>): the tree
// stays on the left with its position picked, and the row's Panel (MeasSide: its head names it and
// gives the way back) shows what used to be the point's own page, as key-fact rows and sections:
// its latest reading against its limits with one state chip, a chart of its
// readings with the alarm limits, its rate or trend and the dates that follow,
// then every recent reading with a ⋯ menu each (Correct…, Void), and Record a reading…
// (with its date) on the chart's heading; Edit limits… and Move… are in the panel heading's "…" (`onMenu`), like
// every tab's actions; full screen works as for any tab. A channel shows its
// spectrum, watch bands and settings (SignalsPanel's ChannelView).

// Edit limits… (a condition point) or Edit… (a counter or a setting): what the
// point is (a condition point and a setting swap; a counter no task goes by can
// become either), a condition point's alarm limits and a setting's allowed
// range. Any limit may be left blank (no limit that side). A band or level
// worked out from a signal channel stays a condition point.
export function LimitsModal({ point, onClose, onDone }) {
  const str = (v) => (v == null ? "" : String(v));
  const [kind, setKind] = useState(point.kind || "condition");
  const [above, setAbove] = useState(str(point.alarm_above));
  const [below, setBelow] = useState(str(point.alarm_below));
  const [lo, setLo] = useState(str(point.range_min));
  const [hi, setHi] = useState(str(point.range_max));
  const num = (v) => (v.trim() === "" ? null : Number(v));
  const badAlarm = kind === "condition" && above.trim() !== "" && below.trim() !== "" && Number(below) >= Number(above);
  const badRange = kind === "setting" && lo.trim() !== "" && hi.trim() !== "" && Number(lo) > Number(hi);
  const u = point.unit ? ` (${point.unit})` : "";
  const submit = async () => {
    const body = kind !== point.kind ? { kind } : {};
    if (kind === "condition") Object.assign(body, { alarm_above: num(above), alarm_below: num(below) });
    if (kind === "setting") Object.assign(body, { range_min: num(lo), range_max: num(hi) });
    onDone(await updateMeasurementPoint(point.id, body));
  };
  return (
    <FormModal title={`${kind === "condition" && point.kind === "condition" ? "Limits" : "Edit"}: ${point.name}`} submitLabel="Save"
               canSubmit={!badAlarm && !badRange} missing={badAlarm ? "Fix the alarm limits above to save." : badRange ? "Fix the allowed range above to save." : null} onClose={onClose} onSubmit={submit}>
      {!point.derived && (
        <Field label="What it is">
          <Select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Kind">
            {point.kind === "counter" && <option value="counter">Counts use (run hours, cycles, km)</option>}
            <option value="condition">Condition (vibration, temperature, wear)</option>
            <option value="setting">Setting (output %, hours a day, a setpoint)</option>
          </Select>
        </Field>
      )}
      {kind === "setting" && (
        <>
          <p className="text-muted">A value someone sets. It holds until the next change: no alarm, never due. The range only catches typing mistakes.</p>
          <Field label={`Lowest allowed${u}`}><QuantityInput label={`Lowest allowed${u}`} suffix={point.unit || null} value={lo} onChange={setLo} /></Field>
          <Field label={`Highest allowed${u}`}><QuantityInput label={`Highest allowed${u}`} suffix={point.unit || null} value={hi} onChange={setHi} /></Field>
          {badRange && <InlineError>The lowest allowed must not be above the highest.</InlineError>}
        </>
      )}
      {kind === "condition" && (
        <>
          <p className="text-muted">An alarm when a reading goes past either limit. Leave one blank for no limit on that side.</p>
          <Field label={`Alarm above${u}`}><QuantityInput label={`Alarm above${u}`} suffix={point.unit || null} autoFocus value={above} onChange={setAbove} /></Field>
          <Field label={`Alarm below${u}`}><QuantityInput label={`Alarm below${u}`} suffix={point.unit || null} value={below} onChange={setBelow} /></Field>
          {badAlarm && <InlineError>The low alarm must be below the high alarm.</InlineError>}
        </>
      )}
      {kind === "counter" && <p className="text-muted">A counter counts use and only goes up. Pick another kind to change it.</p>}
    </FormModal>
  );
}

function ReadingsChart({ point }) {
  const { points, limits, step, range } = useMemo(() => chartData(point, workspaceToday()), [point]);
  if (points.length < 2) {
    return (
      <EmptyState inline>
        {points.length ? "One reading so far: the chart starts with the second." : "No readings to chart yet."}
      </EmptyState>
    );
  }
  const unit = point.unit ? ` ${point.unit}` : "";
  const data = [{
    type: "scatter", mode: "lines+markers", x: points.map((p) => p.x), y: points.map((p) => p.y),
    text: points.map((p) => p.label), name: point.name,
    line: { color: ACCENT, width: 2, ...(step ? { shape: "hv" } : {}) },
    marker: { size: points.map((p) => (p.held ? 0 : 6)), color: ACCENT },
    hovertemplate: `%{text}<br>%{y:.4g}${unit}<extra></extra>`,
  }];
  const lines = [...limits.map((l) => ({ ...l, color: DANGER })), ...range.map((l) => ({ ...l, color: MUTED }))];
  const layout = {
    height: 300,
    showlegend: false,
    margin: { l: 56, r: 16, t: 16, b: 40 },
    xaxis: { type: "date" },
    yaxis: { title: { text: point.unit || "" } },
    shapes: lines.map((l) => ({
      type: "line", xref: "paper", x0: 0, x1: 1, yref: "y", y0: l.value, y1: l.value,
      line: { color: l.color, width: 1.2, dash: "dash" },
    })),
    annotations: lines.map((l) => ({
      xref: "paper", x: 1, xanchor: "right", yref: "y", y: l.value, yanchor: "bottom", showarrow: false,
      text: `${l.label}${unit}`, font: { size: 11, color: l.color },
    })),
  };
  return <Plot data={data} layout={layout} download={`${point.name} readings`} />;
}

// What a point offers in the panel heading's "…".
// Link a reading task…: a hand-read point no task reads gets its round from a task on its
// position, picked here. The task gains a tool line that reads the point (its LSA panel's Tool
// lines › Reads, where the link can be changed later), so the point's next reading follows it.
export function canLinkReadingTask(point) {
  return !!point && point.source === "manual" && !point.derived && !point.retired && !isSetting(point)
    && !!point.position?.id && !point.read_every;
}

export function LinkReadingTaskModal({ point, onClose, onDone }) {
  const [tasks, setTasks] = useState(null);
  const [error, setError] = useState(null);
  const [taskId, setTaskId] = useState("");
  useEffect(() => {
    getMaintenancePosition(point.position.id)
      .then((p) => {
        const choices = readingTaskChoices(p.tasks);
        setTasks(choices);
        const named = choices.find((t) => t.name.toLowerCase().includes(point.name.toLowerCase().split(" ")[0] || ""));
        setTaskId((named || choices[0] || {}).id || "");
      })
      .catch((e) => setError(e.message));
  }, [point]);
  const submit = async () => {
    const task = tasks.find((t) => t.id === taskId);
    const tools = withReadingTool(task?.resources?.tools, point);
    if (tools) await updateMaintenanceTask(task.id, { resources: { tools } });
    onDone();
  };
  const none = tasks && !tasks.length;
  return (
    <FormModal title={`Link a reading task: ${point.name}`} submitLabel="Link" pendingLabel="Linking…"
               canSubmit={!!taskId} onClose={onClose} onSubmit={submit}
               missing={tasks == null || taskId ? null : "Pick the task that reads it."}>
      {error && <Callout tone="danger">{error}</Callout>}
      {tasks == null && !error && <Loading />}
      {none && (
        <p className="text-muted">
          No task on {point.position.name} repeats on the calendar. Add one on its Maintenance tab, then link it here.
        </p>
      )}
      {tasks?.length > 0 && (
        <>
          <p className="text-muted">
            Its next reading then falls due on the task&apos;s round. The link is a tool line on the task (Tool lines ›
            Reads, in its LSA), where it can be changed.
          </p>
          <Field label="Task that reads it">
            <Select value={taskId} onChange={(e) => setTaskId(e.target.value)} aria-label="Task that reads it">
              {tasks.map((t) => <option key={t.id} value={t.id}>{t.name} ({everyText(t)})</option>)}
            </Select>
          </Field>
        </>
      )}
    </FormModal>
  );
}

const recordLabel = (point) => (isSetting(point) ? "Record a change…" : "Record a reading…");

export function pointViewMenu(point, { onRead, onLimits, onMove, onLinkTask, onMeter }) {
  if (!point) return [];
  const readable = canEditReadings(point) && !point.retired;
  const why = point.derived ? "Worked out from a signal channel" : point.source === "automated"
    ? `Read by a feed${point.tag ? ` (${point.tag})` : ""}` : point.retired ? "This point is retired" : "";
  const move = pointMoveItem(point);
  return [
    { id: "point-read", label: recordLabel(point), onSelect: onRead, disabled: !readable, title: readable ? "" : why },
    onMeter && canReplaceMeter(point) && { id: "point-meter", label: "Meter replaced…", onSelect: onMeter },
    !point.retired && { id: "point-limits", label: editLabel(point), onSelect: onLimits },
    !point.retired && { id: "point-move", label: "Move…", onSelect: onMove, disabled: !!move.disabled, title: move.reason || "" },
    onLinkTask && canLinkReadingTask(point) && { id: "point-link-task", label: "Link a reading task…", onSelect: onLinkTask },
  ].filter(Boolean);
}

export function PointView({ id, onMenu = null, onChanged }) {
  // Work management off (workManagement.js): no alarm work order, no links to one.
  const workOrders = useWorkManagementOn();
  const [point, setPoint] = useState(null);
  const [error, setError] = useState(null);
  const [modal, setModal] = useState(null); // "read" | "limits" | "move" | "task" | "meter"
  const [moved, setMoved] = useState(null); // what the last Move… said
  const load = useCallback(() => {
    setError(null);
    return getMeasurementPoint(id).then(setPoint).catch((e) => setError(e.message));
  }, [id]);
  useEffect(() => { setPoint(null); load(); }, [load]);
  const viewOnly = useViewOnly();
  usePanelMenu(onMenu, viewOnly ? [] : pointViewMenu(point, {
    onRead: () => setModal("read"), onLimits: () => setModal("limits"), onMove: () => setModal("move"),
    onLinkTask: () => setModal("task"), onMeter: () => setModal("meter"),
  }));

  if (error && !point) {
    return (
      <div className="td-tab-page mv-view">
        <LoadFailed what="Couldn't load the point." error={error} notFound="Measuring point not found. It may have been deleted, or the link may be mistyped." />
      </div>
    );
  }
  if (!point) return <div className="td-tab-page mv-view"><Loading /></div>;

  const today = workspaceToday();
  const state = pageState(point, today);
  const trend = trendText(point);
  const dates = pointDates(point);
  const readable = !viewOnly && canEditReadings(point) && !point.retired;
  const unit = point.unit ? ` ${point.unit}` : "";
  const latestWhen = point.read_at
    ? readingDate({ when: point.read_when, precision: point.read_precision, at: String(point.read_at) })
    : "";
  const done = () => { setModal(null); load(); onChanged?.(); };
  const noLimits = point.alarm_below == null && point.alarm_above == null;

  return (
    <div className="td-tab-page mv-view">
      
      <p className="text-muted mv-meta">{pointMeta(point)}</p>
      {moved && <p className="text-muted" role="status">{moved}</p>}
      {error && <Callout tone="danger">{error}</Callout>}

      {/* The figures as the Panel's key-fact rows (label left, value right over its line). */}
      <Panel.Facts label="Latest reading and limits" facts={[
        { key: "latest", label: isSetting(point) ? "Set to" : "Latest",
          value: point.reading != null ? `${readingValueText(point.reading)}${unit}` : "No reading yet", bound: latestWhen || null },
        point.meter && { key: "meter", label: "The meter shows", value: `${readingValueText(meterReading(point))}${unit}`, bound: `replaced ${dayText(point.meter.since)}` },
        isSetting(point) && { key: "range", label: "Allowed range", value: rangeFact(point).text, bound: rangeFact(point).detail || null },
        point.kind === "condition" && {
          key: "limits", label: "Alarm limits",
          value: noLimits ? "None set" : `${point.alarm_below != null ? numberText(point.alarm_below) : "—"} to ${point.alarm_above != null ? numberText(point.alarm_above) : "—"}${unit}`,
          bound: noLimits ? "Set limits to be warned"
            : [point.alarm_below != null && "low", point.alarm_above != null && "high"].filter(Boolean).join(" and ") + " alarm",
        },
        { key: "state", label: "State", value: <Chip tone={state.tone}>{state.label}</Chip>, bound: state.title || null },
        trend && { key: "trend", label: trend.label, value: trend.text, bound: trend.detail || null },
        dates.reachesLimit && { key: "limit", label: "Reaches its limit", value: `about ${dayText(dates.reachesLimit)}`, bound: dates.reachesLimitRange || "at its current trend" },
        dates.nextReading && { key: "next", label: dates.nextReading.label, value: dayText(dates.nextReading.on),
          bound: !viewOnly && canLinkReadingTask(point)
            ? <>{dates.nextReading.bound} · <Button variant="link" size="sm" onClick={() => setModal("task")}>Link a reading task…</Button></>
            : dates.nextReading.bound },
        workOrders && point.alarm_work_order && {
          key: "wo", label: "Alarm work order", bound: "open",
          value: <Link to={`/maintenance/work-orders/${point.alarm_work_order.id}`}>#{point.alarm_work_order.number}</Link>,
        },
      ]} />

      <Panel.Section className="mv-section" title={isSetting(point) ? "What it's been over time" : "Readings over time"}
                     // With its date, in sight: the row's own Record box records now.
                     action={readable && point.readings?.length > 0 ? { label: recordLabel(point), onClick: () => setModal("read") } : null}>
        {isSetting(point) && settingSummary(point) && <p className="mv-summary">{settingSummary(point)}</p>}
        <ReadingsChart point={point} />
      </Panel.Section>

      {isSetting(point) && (
        <Panel.Section className="mv-section" title="Changes" count={point.changes?.length || null}>
          {point.changes?.length ? (
            <ul className="mv-changes">
              {settingChangeRows(point, today).map((c) => (
                <li key={c.key}>
                  <span className="mv-change-text">{c.text}</span>
                  {c.workOrder && !workOrders ? null
                    : c.workOrder
                    ? <> · <Link to={`/maintenance/work-orders/${c.workOrder.id}`}>WO {c.workOrder.number}</Link>{c.task && <span className="text-muted sm"> · {c.task.name}</span>}</>
                    : <span className="text-muted sm"> · by hand</span>}
                  {c.held && <span className="text-muted sm mv-held"> · {c.held}</span>}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-muted">
              Not set yet. {readable ? <Button variant="link" size="sm" onClick={() => setModal("read")}>Record the value it&apos;s set to</Button> : "Record the value it's set to"}{workOrders ? ", or record it from the work order that sets it." : "."}
            </p>
          )}
        </Panel.Section>
      )}

      <Panel.Section className="mv-section" title={isSetting(point) ? "Every recorded value" : "Readings"} count={point.readings?.length || null}>
        {point.readings?.length ? (
          <>
            <p className="text-muted mp-intro">
              {isSetting(point) ? "Each value as recorded, newest first. Correct or void one from its ⋯; a voided value stays listed, struck out."
                : canEditReadings(point) ? READINGS_INTRO : "The latest readings from its feed, newest first."}
              {!viewOnly && canReplaceMeter(point) && <> New meter? <Button variant="link" size="sm" onClick={() => setModal("meter")}>Meter replaced…</Button></>}
            </p>
            <ReadingsTable point={point} onChanged={(p) => { setPoint(p); onChanged?.(); }} />
          </>
        ) : (
          <EmptyState card={false}
                      body={readable || point.source !== "automated" ? "No readings yet."
                        : `No readings yet: they arrive from its feed${point.tag ? ` (${point.tag})` : ""}.`}
                      actions={readable ? [{ id: "reading-add", label: recordLabel(point), primary: true, onSelect: () => setModal("read") }] : []} />
        )}
      </Panel.Section>

      <MeterHistory point={point} onChanged={(p) => { setPoint(p); onChanged?.(); }} />

      {modal === "meter" && <MeterReplacedDialog point={point} onClose={() => setModal(null)} onDone={done} />}
      {modal === "read" && <PointReadingModal point={point} onClose={() => setModal(null)} onDone={done} />}
      {modal === "limits" && <LimitsModal point={point} onClose={() => setModal(null)} onDone={done} />}
      {modal === "task" && <LinkReadingTaskModal point={point} onClose={() => setModal(null)} onDone={done} />}
      {modal === "move" && (
        <PointMoveModal point={point} onClose={() => setModal(null)}
                        onDone={(r) => {
                          setMoved(`Moved to ${r.position?.name || "its new position"}.${r.note ? ` ${r.note}` : ""}`);
                          done();
                        }} />
      )}
    </div>
  );
}

// A sensor channel in full: its spectrum and player, watch bands and levels
// (#bands: a row's "Edit bands…"), level over time, and settings.
export function ChannelPane({ id, onMenu = null }) {
  const { hash } = useLocation();
  const [all, setAll] = useState(null);
  const [error, setError] = useState(null);
  const [tick, setTick] = useState(0);
  const load = useCallback(() => listSignalChannels()
    .then((d) => { setAll(d.channels || []); setError(null); })
    .catch((e) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);
  usePanelMenu(onMenu, []);
  const ch = all?.find((c) => c.id === id);
  if ((error && !all) || (all && !ch)) {
    return (
      <div className="td-tab-page mv-view">
        <LoadFailed what="Couldn't load the channel." error={error || "Not found"}
                    notFound="Sensor channel not found. It may have been deleted, or the link may be mistyped." />
      </div>
    );
  }
  if (!ch) return <div className="td-tab-page mv-view"><Loading /></div>;
  const meta = ["Sensor channel", ch.unit, ch.tag && `tag ${ch.tag}`, ch.axes?.length > 1 && `axes ${ch.axes.join(", ")}`]
    .filter(Boolean).join(" · ");
  return (
    <div className="td-tab-page mv-view">
      
      <p className="text-muted mv-meta">{meta}</p>
      <div className="sg">
        <SignalStorage refresh={tick} />
        <ChannelView key={ch.id} summary={ch} all={all} focusBands={hash === "#bands"}
                     onChanged={() => { setTick((t) => t + 1); return load(); }} />
      </div>
    </div>
  );
}
