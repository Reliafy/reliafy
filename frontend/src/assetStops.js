// When an asset was stopped: a stop is from and to, or how many hours on a day, planned or not
// (backend/maintenance/stops.py). The list on a job, a failure report and the Explorer's Downtime view, and
// the form behind them. Pure functions, tested in assetStops.test.js.
import { dayText } from "./measuringPoint.js";
import { formatDecimals } from "./format.js";

export const PLANNED = [{ value: "no", label: "Not planned" }, { value: "yes", label: "Planned" }];
export const HOW = [{ value: "times", label: "From and to" }, { value: "hours", label: "Just the hours" }];

// To the minute (15 minutes is 0.25 h), as Performance gives them: a list adds up by eye.
export const hoursText = (h) => `${formatDecimals(h || 0, { max: 2 })} h`;
// The server gives a stop's times on the workspace's clock already ("2026-11-02T13:20").
const moment = (local) => { const [day, time] = local.split("T"); return `${dayText(day)} ${time}`; };

// When a stop was: "2 Nov 2026 13:20 to 18:00", "2 Nov 2026 13:20 to 3 Nov 2026 08:00", "Since 2 Nov 2026
// 13:20, still stopped", "On 2 Nov 2026".
export function whenText(s) {
  if (!s.started) return `On ${dayText(s.day)}`;
  if (s.going) return `Since ${moment(s.started_local)}, still stopped`;
  const [day, time] = s.ended_local.split("T");
  return `${moment(s.started_local)} to ${s.started_local.startsWith(`${day}T`) ? time : moment(s.ended_local)}`;
}

// How long, and whether it was planned: "4.7 h, planned", "2 h so far, not planned". Time out of service in it
// isn't downtime, and says so.
export function lengthText(s) {
  const words = [`${hoursText(s.hours)}${s.going ? " so far" : ""}, ${s.planned ? "planned" : "not planned"}`];
  if (s.counted_hours < s.hours) {
    words.push(s.counted_hours > 0 ? `${hoursText(s.counted_hours)} counted: the rest was while it was out of service`
      : "not counted: it was out of service");
  }
  return words.join(" · ");
}

// Where else a stop came from, when it isn't on this page: {text, kind, id} or null.
export function recordedOn(s, of) {
  if (s.work_order && s.work_order.id !== of?.work_order_id) return { kind: "work_order", ...s.work_order };
  if (s.report && s.report.id !== of?.report_id) return { kind: "report", ...s.report };
  return null;
}

// The form for a new stop, or one being changed. `today`: the workspace's day.
export function stopForm(stop, starts, today) {
  if (!stop) {
    return {
      how: "times", started: "", ended: "", hours: "", on: today, note: "", planned: starts?.planned ? "yes" : "no",
      position_id: starts?.position_id || (starts?.above?.length === 1 ? starts.above[0].id : ""),
    };
  }
  return {
    how: stop.started ? "times" : "hours", started: stop.started_local || "", ended: stop.ended_local || "",
    hours: stop.started ? "" : String(stop.hours), on: stop.day || (stop.started_local || today).split("T")[0],
    note: stop.note || "", planned: stop.planned ? "yes" : "no", position_id: stop.position.id,
  };
}

// What's missing before it can be saved ("" when nothing is). ISO local times compare as text.
export function stopProblem(f) {
  if (!f.position_id) return "Choose what stopped.";
  if (f.how === "hours") {
    const h = Number(f.hours);
    if (String(f.hours).trim() === "" || !(h > 0)) return "Say how many hours it was stopped.";
    return f.on ? "" : "Give the day it stopped.";
  }
  if (!f.started) return "Give the day and time it stopped.";
  if (f.ended && f.ended <= f.started) return "It ran again after it stopped: check the two times.";
  return "";
}

// The form as sent: a new stop (`of`: {work_order_id} | {report_id} | {}), or the changes to one.
export function stopBody(f, of = null) {
  const when = f.how === "hours" ? { hours: Number(f.hours), on: f.on } : { started: f.started, ended: f.ended || null };
  return { ...(of || {}), position_id: f.position_id, ...when, planned: f.planned === "yes", note: f.note.trim() };
}

// The Downtime view's figures, as tiles.
export const downtimeStats = (d) => [
  { label: "Not planned", value: hoursText(d.unplanned_hours) },
  { label: "Planned", value: hoursText(d.planned_hours) },
  { label: "Total", value: hoursText(d.total_hours) },
];

// A folded card's line: "None recorded", "4.7 h, not planned", "3 stops".
export function stopsSummary(stops) {
  if (!stops?.length) return "None recorded";
  return stops.length === 1 ? lengthText(stops[0]) : `${stops.length} stops`;
}
