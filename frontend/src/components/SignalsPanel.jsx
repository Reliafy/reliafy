import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Fold from "./ui/Fold.jsx";
import Switch from "./ui/Switch.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import { Link } from "react-router-dom";
import Plot from "./Plot.jsx";
import { useConfirm } from "./ConfirmProvider.jsx";
import {
  addSignalBand, getSignalChannel, getSignalSpectra, listSignalChannels, previewSignalBand,
  removeSignalBand, updateSignalChannel,
} from "../api.js";
import { ACCENT, BAND_FILL, COLORWAY, DANGER, INK, REFERENCE, SURFACE, WARNING, withAlpha } from "../plotTheme.js";
import {
  DEFAULT_LOOP_MS, SPEEDS, bandLabel, convertRange, defaultPicks, dropStopped, elapsedFor, fadeWeights, fmt, fmtBytes,
  fmtWhen, frameAt, hzRange, limitLines, runningOnly, xFor,
} from "../signals.js";
import TimeToLimit from "./TimeToLimit.jsx";
import SignalSnapshotForm from "./SignalSnapshotForm.jsx";
import SignalBandEditor from "./SignalBandEditor.jsx";
import SignalStorage from "./SignalStorage.jsx";
import NewChannel from "./SignalChannelForm.jsx";
import { usePanelMenu } from "../panelMenu.js";
import { tabPlace } from "../explorerTabs.js";
import "./SignalsPanel.css";
import Loading from "./ui/Loading.jsx";
import { Select, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import { InlineError } from "./ui/Callout.jsx";
import { formatCount } from "../format.js";
import EmptyState from "./ui/EmptyState.jsx";
import Card, { CardHeader } from "./ui/Card.jsx";
import Section from "./ui/Section.jsx";
import { RowActions } from "./LibRows.jsx";
import { rowOpenProps } from "../rowLinks.js";
import Legend from "./ui/Legend.jsx";
import Swatch from "./ui/Swatch.jsx";
import { useViewOnly } from "./MaintenanceDoor.jsx";

const flag = (key, fallback = false) => {
  try {
    const v = window.localStorage.getItem(key);
    return v === null ? fallback : v === "1";
  } catch {
    return fallback;
  }
};
const saveFlag = (key, on) => {
  try { window.localStorage.setItem(key, on ? "1" : "0"); } catch { /* private window: it just won't be remembered */ }
};

// Signal channels: SignalsPanel is the Explorer's Signals tab (hidden for now,
// EXPLORER_SIGNALS_TAB); ChannelView is a channel in full, in the Measurements
// tab (&channel=, MeasurementViews.jsx ChannelPane). The
// sensors on a position or an item that send snapshots (vibration bursts,
// spectra, pressures). One spectrum chart (overlay chosen snapshots and a
// baseline; hover a legend entry to find a snapshot; drag a frequency range to
// save it as a watch band), the band's level over time, and a player that steps
// through the history. Nothing is drawn between two snapshots: the chart holds
// one until the next is due.

const GUIDE = "/guides/signal-channels";
const SPECTRA_PER_REQUEST = 40;

// A position's tab also shows the channels on the item fitted there (a fitted
// item has no row of its own in the Explorer); a loose item's row shows its own.
// "Add a channel…" is in the list's own bar and in the panel heading's "…"
// (given through `onMenu`): a channel on the row picked.
export default function SignalsPanel({ row, onMenu = null }) {
  const viewOnly = useViewOnly();
  const [storageTick, setStorageTick] = useState(0);
  const [addAsk, setAddAsk] = useState(0);
  const changed = () => setStorageTick((t) => t + 1);
  usePanelMenu(onMenu, viewOnly ? [] : [{ id: "channel-new", label: "Add a channel…", onSelect: () => setAddAsk((n) => n + 1) }]);
  const fitted = row.type === "pos" && row.ref?.item?.id ? row.ref.item : null;
  const own = row.type === "item" ? { itemId: row.key } : { positionId: row.key };
  return (
    <div className="sg">
      <SignalStorage refresh={storageTick} />
      <ChannelList key={`${row.type}:${row.key}`} target={own} what={row.type === "item" ? "item" : "position"}
                   onStored={changed} quiet={!!fitted} addAsk={addAsk} />
      {fitted && (
        <Section className="sg-fitted" id={`sg-fitted-${fitted.id}`} title={`On the fitted item ${fitted.name || "(no name)"}`}>
          <p className="sg-meta text-muted sm">Its channels go with it when it's taken off and fitted elsewhere.</p>
          <ChannelList key={`item:${fitted.id}`} target={{ itemId: fitted.id }} what="item" onStored={changed} quiet />
        </Section>
      )}
    </div>
  );
}

// The channels on one position or item: a picker, Add a channel, and the one
// picked. `quiet`: with none, a line and the Add button instead of the
// introduction card (a position with an item fitted shows two lists).
// `addAsk`: a count that goes up each time the heading's "…" asks for a new
// channel (the form opens).
function ChannelList({ target, what, onStored, quiet = false, addAsk = 0 }) {
  const viewOnly = useViewOnly();
  const [list, setList] = useState(null);
  const [error, setError] = useState(null);
  const [picked, setPicked] = useState(null); // channel id
  const [adding, setAdding] = useState(false);
  // The list is keyed by its target (a new row mounts a new list), so a reply
  // that comes back after the list is gone is dropped.
  const live = useRef(true);
  useEffect(() => {
    live.current = true;
    return () => { live.current = false; };
  }, []);

  const asked = useRef(addAsk);
  useEffect(() => {
    if (addAsk === asked.current) return;
    asked.current = addAsk;
    setAdding(true);
  }, [addAsk]);

  const load = useCallback(() => {
    setError(null);
    return listSignalChannels(target)
      .then((d) => { if (live.current) setList(d.channels); })
      .catch((e) => { if (live.current) setError(e.message); });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [target.positionId, target.itemId]);
  useEffect(() => { load(); }, [load]);

  if (error) return <InlineError className="sg-note">Couldn't load the signals: {error}</InlineError>;
  if (!list) return <Loading />;
  const channel = list.find((c) => c.id === picked) || list[0];

  return (
    <>
      {list.length === 0 && !adding && (quiet ? (
        <div className="sg-bar cluster items-end gap-3">
          <span className="sg-meta text-muted sm">No sensor channels on this {what} yet.</span>
          <button disabled={!!viewOnly} type="button" className="secondary sm" onClick={() => setAdding(true)}>Add a channel</button>
          <Link className="sg-help" to={GUIDE}>Guide</Link>
        </div>
      ) : (
        <EmptyState title="No sensor channels here yet"
          action={<>
            <button disabled={!!viewOnly} type="button" onClick={() => setAdding(true)}>Add a channel</button>
            <Link to={GUIDE}>How signal channels work</Link>
          </>}
          body={<>
            A signal channel takes snapshots from a sensor on this {what}: a
            vibration burst, a spectrum the device already made, or a pressure. Reliafy works out the spectrum,
            lets you watch a frequency band over time, and raises an inspection when a band passes its limit.
          </>} />
      ))}
      {adding && (
        <NewChannel target={target} onCancel={() => setAdding(false)}
                    onDone={(c) => { setAdding(false); setPicked(c.id); load(); }} />
      )}
      {list.length > 0 && !adding && (
        <div className="sg-bar cluster items-end gap-3">
          {list.length > 1 ? (
            <Field label="Channel" size="compact">
              <Select value={channel.id} onChange={(e) => setPicked(e.target.value)}>
                {list.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </Select>
            </Field>
          ) : <strong className="sg-name">{channel.name}</strong>}
          <button disabled={!!viewOnly} type="button" className="secondary sm" onClick={() => setAdding(true)}>Add a channel</button>
          <Link className="sg-help" to={GUIDE}>Guide</Link>
        </div>
      )}
      {channel && !adding && (
        <ChannelView key={channel.id} summary={channel} all={list}
                     onChanged={() => { onStored(); return load(); }} />
      )}
    </>
  );
}

export function ChannelView({ summary, all, onChanged, focusBands = false }) {
  const viewOnly = useViewOnly();
  const confirm = useConfirm();
  const [ch, setCh] = useState(null);
  const [error, setError] = useState(null);
  const [axis, setAxis] = useState(null);
  const [picked, setPicked] = useState([]);
  const [baseline, setBaseline] = useState(null);
  const [hot, setHot] = useState(null); // the legend entry under the pointer
  const [range, setRange] = useState(null); // { low, high } in Hz
  const [, setTick] = useState(0); // spectra arrived
  const cache = useRef(new Map()); // "axis|id" -> { freqs, amps } | "loading"
  const [bandSel, setBandSel] = useState("preview");
  const [preview, setPreview] = useState(null);
  const [notice, setNotice] = useState(null);
  const [xUnit, setXUnit] = useState("Hz"); // the chart's x axis: Hz or orders (multiples of running speed)
  const [logY, setLogY] = useState(false);
  const [runOnly, setRunOnly] = useState(() => flag(`signals.runningOnly.${summary.id}`));
  const [fade, setFade] = useState(false);
  const [blend, setBlend] = useState(0); // progress through the current hold, for the fade
  const [view, setView] = useState(null); // the zoomed x range [a, b] in the chart's unit
  const [detail, setDetail] = useState(null); // { key, data: Map id -> { freqs, amps }, full }
  const [addingSnap, setAddingSnap] = useState(false);
  const [editing, setEditing] = useState(null); // point id of the band being edited
  // The channel's page opened at its bands (#bands, a row's "Edit bands…"): scroll there once they're drawn.
  const bandsRef = useRef(null);
  const scrolled = useRef(false);
  useEffect(() => {
    if (!focusBands || scrolled.current || !ch || !bandsRef.current) return;
    scrolled.current = true;
    bandsRef.current.scrollIntoView({ block: "start" });
  });

  const reload = useCallback(() => getSignalChannel(summary.id).then((d) => {
    setCh(d);
    return d;
  }), [summary.id]);

  useEffect(() => {
    let live = true;
    reload().then((d) => {
      if (!live) return;
      const a = d.axes?.[0] || d.snapshots.index[0] && Object.keys(d.snapshots.index[0].levels || {})[0] || "value";
      setAxis(a);
      const p = defaultPicks(runningOnly(d.snapshots.index, flag(`signals.runningOnly.${summary.id}`)));
      setPicked(p.picked);
      setBaseline(p.baseline);
    }).catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [reload]);

  const allIndex = ch?.snapshots.index || [];
  const index = useMemo(() => runningOnly(allIndex, runOnly), [allIndex, runOnly]);
  const hasFlags = allIndex.some((s) => s.running === false);
  const axes = useMemo(() => {
    if (!ch) return [];
    if (ch.axes?.length) return ch.axes;
    const seen = new Set();
    for (const s of index) Object.keys(s.levels || {}).forEach((k) => seen.add(k));
    return [...seen];
  }, [ch, index]);
  const byId = useMemo(() => new Map(index.map((s) => [s.id, s])), [index]);
  const withSpectrum = useMemo(() => index.filter((s) => s.source !== "value"), [index]);
  const hasSpectra = withSpectrum.length > 0;

  // Fetch the spectra asked for (those not already in the cache).
  const need = useCallback(async (ids) => {
    if (!axis) return;
    const todo = ids.filter((id) => !cache.current.has(`${axis}|${id}`) && byId.get(id)?.source !== "value");
    for (const id of todo) cache.current.set(`${axis}|${id}`, "loading");
    for (let i = 0; i < todo.length; i += SPECTRA_PER_REQUEST) {
      const chunk = todo.slice(i, i + SPECTRA_PER_REQUEST);
      try {
        const got = await getSignalSpectra(summary.id, chunk, { axis });
        for (const sp of got.spectra) {
          const s = sp.spectrum;
          cache.current.set(`${axis}|${sp.id}`, s ? { freqs: s.freqs, amps: s.amplitudes[axis] || Object.values(s.amplitudes)[0] } : null);
        }
      } catch (e) {
        for (const id of chunk) cache.current.delete(`${axis}|${id}`);
        setNotice(e.message);
      }
      setTick((t) => t + 1);
    }
  }, [axis, byId, summary.id]);

  // The player.
  const times = useMemo(() => withSpectrum.map((s) => new Date(s.t).getTime()), [withSpectrum]);
  const [playing, setPlaying] = useState(false);
  const [head, setHead] = useState(null); // index into withSpectrum while playing or scrubbed
  const [speed, setSpeed] = useState(1);
  const [loop, setLoop] = useState(false);
  const [cue, setCue] = useState(false);
  const [loadingAll, setLoadingAll] = useState(false);
  const clock = useRef({ start: 0, from: 0 });

  const play = async () => {
    if (!withSpectrum.length) return;
    setLoadingAll(true);
    await need(withSpectrum.map((s) => s.id));
    setLoadingAll(false);
    const from = head != null && head < withSpectrum.length - 1 ? elapsedFor(times, head, DEFAULT_LOOP_MS) : 0;
    clock.current = { start: performance.now(), from, speed };
    setHead(head != null && head < withSpectrum.length - 1 ? head : 0);
    setPlaying(true);
  };
  useEffect(() => {
    if (!playing) return undefined;
    let raf = 0;
    const step = (now) => {
      const { start, from } = clock.current;
      const f = frameAt(times, from + (now - start) * speed, { loopMs: DEFAULT_LOOP_MS, loop });
      setHead(f.index);
      setBlend(f.progress || 0);
      setCue(f.wrapped);
      if (f.done) {
        setPlaying(false);
        return;
      }
      raf = requestAnimationFrame(step);
    };
    // Speed changes carry on from where the head is.
    clock.current = { start: performance.now(), from: head != null ? elapsedFor(times, head, DEFAULT_LOOP_MS) : 0 };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playing, speed, loop, times]);

  const scrub = (i) => {
    setPlaying(false);
    setCue(false);
    setBlend(0);
    setHead(i);
    need([withSpectrum[i].id]);
  };

  const toggleRunOnly = (on) => {
    setRunOnly(on);
    saveFlag(`signals.runningOnly.${summary.id}`, on);
    setPlaying(false);
    setHead(null);
    const p = defaultPicks(runningOnly(allIndex, on));
    setPicked(p.picked);
    setBaseline(p.baseline);
  };

  // The x axis unit: a picked range follows it (in orders it needs a running speed).
  const changeUnit = (u) => {
    if (u === xUnit) return;
    setRange((r) => convertRange(r, xUnit, u, ch?.rpm));
    setView(null);
    setDetail(null);
    setXUnit(u);
  };

  // Spectra for what's picked, when the axis or picks change.
  useEffect(() => {
    if (!axis || !ch) return;
    need([...picked, ...(baseline ? [baseline] : [])]);
  }, [axis, ch, picked, baseline, need]);

  // Zoomed in: ask the server for every line in the visible range (the first view is thinned).
  const speedOf = useCallback((id) => byId.get(id)?.rpm || ch?.rpm || null, [byId, ch]);
  const viewKey = view ? `${view[0]}|${view[1]}|${xUnit}|${axis}` : null;
  useEffect(() => {
    if (!view || !axis || !ch) { setDetail(null); return undefined; }
    const ids = [...new Set([...picked, ...(baseline ? [baseline] : []), ...(head != null && withSpectrum[head] ? [withSpectrum[head].id] : [])])]
      .filter((id) => byId.get(id) && byId.get(id).source !== "value");
    let live = true;
    const t = setTimeout(async () => {
      const data = new Map();
      let full = true;
      await Promise.all(ids.map(async (id) => {
        const r = hzRange(view[0], view[1], speedOf(id), xUnit);
        if (!r) return;
        try {
          const got = await getSignalSpectra(summary.id, [id], { axis, maxPoints: 4000, fMin: r.f_min, fMax: r.f_max });
          const sp = got.spectra[0]?.spectrum;
          if (sp) {
            data.set(id, { freqs: sp.freqs, amps: sp.amplitudes[axis] || Object.values(sp.amplitudes)[0] });
            if (sp.decimated) full = false;
          }
        } catch { full = false; }
      }));
      if (live) setDetail({ key: viewKey, data, full });
    }, 350);
    return () => { live = false; clearTimeout(t); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [viewKey, picked, baseline, axis]);

  // Preview the dragged range's level over time.
  useEffect(() => {
    if (!range || !axis || !hasSpectra || range.high <= range.low) { setPreview(null); return undefined; }
    let live = true;
    const t = setTimeout(() => {
      previewSignalBand(summary.id, { low: range.low, high: range.high, axis, unit: xUnit === "orders" ? "orders" : "Hz" })
        .then((d) => live && setPreview(d.series))
        .catch(() => live && setPreview(null));
    }, 300);
    return () => { live = false; clearTimeout(t); };
  }, [range, axis, hasSpectra, summary.id, xUnit]);

  if (error) return <InlineError className="sg-note">Couldn't load this channel: {error}</InlineError>;
  if (!ch || !axis) return <Loading />;

  const unit = ch.unit;
  const last = index[index.length - 1];
  const sel = (id) => {
    if (detail && detail.key === viewKey && detail.data.has(id)) return detail.data.get(id);
    const c = cache.current.get(`${axis}|${id}`);
    return c && c !== "loading" ? c : null;
  };
  const inOrders = xUnit === "orders";
  const canOrders = !!ch.rpm || allIndex.some((s) => s.rpm);
  let noSpeed = 0; // snapshots left out of the orders view for lack of a speed

  // ---- the spectrum chart
  const traces = [];
  const entries = [];
  if (baseline && byId.get(baseline)) entries.push({ id: baseline, kind: "baseline", color: REFERENCE });
  picked.forEach((id, n) => { if (byId.get(id) && id !== baseline) entries.push({ id, kind: "snapshot", color: COLORWAY[(n + 1) % COLORWAY.length] }); });
  const headId = head != null ? withSpectrum[head]?.id : null;
  const labelOf = (id) => fmtWhen(byId.get(id)?.t);
  const dim = (id) => (hot && hot !== id ? 0.15 : 1);
  const xUnitName = inOrders ? "×" : " Hz";
  const line = (id, s, extra) => {
    const x = xFor(s.freqs, speedOf(id), xUnit);
    if (!x) { noSpeed += 1; return null; }
    return {
      type: "scatter", mode: "lines", x, y: s.amps, name: labelOf(id), ...extra,
      hovertemplate: `%{x:.4g}${xUnitName}<br>%{y:.3g} ${unit}<extra>${labelOf(id)}</extra>`,
    };
  };
  for (const e of entries) {
    const s = sel(e.id);
    if (!s) continue;
    const t = line(e.id, s, { opacity: dim(e.id), line: { color: e.color, width: hot === e.id ? 2.6 : 1.3, dash: e.kind === "baseline" ? "dot" : "solid" } });
    if (t) traces.push(t);
  }
  // The head: with the optional fade, the current snapshot gives way to the next in the last part of its hold.
  const weights = fade && playing ? fadeWeights(blend) : { current: 1, next: 0 };
  const hs = headId ? sel(headId) : null;
  if (hs) {
    const t = line(headId, hs, { opacity: weights.current, line: { color: ACCENT, width: 2.2 } });
    if (t) traces.push(t);
  }
  const nextId = weights.next > 0 && head != null ? withSpectrum[head + 1]?.id : null;
  const ns = nextId ? sel(nextId) : null;
  if (ns) {
    const t = line(nextId, ns, { opacity: weights.next, line: { color: ACCENT, width: 2.2 } });
    if (t) traces.push(t);
  }
  const shapes = range && range.high > range.low
    ? [{ type: "rect", xref: "x", yref: "paper", x0: range.low, x1: range.high, y0: 0, y1: 1,
         fillcolor: BAND_FILL, line: { width: 0 }, layer: "below" }] : [];
  for (const b of ch.bands.filter((x) => !x.retired && x.rule.type === "band" && x.rule.axis === axis)) {
    // A band shows on the strip in the chart's unit: a Hz band in Hz view, an orders band in orders view.
    // (A band in the other unit is shown at the chart's current speed.)
    const k = ch.rpm ? ch.rpm / 60 : null;
    let x0 = b.rule.low;
    let x1 = b.rule.high;
    if (b.rule.in !== (inOrders ? "orders" : "Hz")) {
      if (!k) continue;
      [x0, x1] = inOrders ? [x0 / k, x1 / k] : [x0 * k, x1 * k];
    }
    shapes.push({ type: "rect", xref: "x", yref: "paper", x0, x1, y0: 0, y1: 0.04, fillcolor: withAlpha(INK, 0.35), line: { width: 0 } });
  }
  const spectrumLayout = {
    height: 320, dragmode: "select", selectdirection: "h", hovermode: "closest", showlegend: false,
    uirevision: `${xUnit}|${axis}|${runOnly}`,
    xaxis: { title: { text: inOrders ? "Order (multiples of running speed)" : "Frequency (Hz)" }, rangemode: "tozero" },
    yaxis: { title: { text: `Amplitude (${unit}, peak)${logY ? ", log scale" : ""}` }, ...(logY ? { type: "log" } : { rangemode: "tozero" }) },
    shapes, margin: { t: 8 },
  };
  const onSelected = (ev) => {
    const x = ev?.range?.x;
    if (x && x[1] > x[0]) setRange({ low: Math.max(0, Number(fmt(x[0], 4))), high: Number(fmt(x[1], 4)) });
  };
  // Zooming (the toolbar's, or double-click to reset): remember the visible range so the full detail can be fetched.
  const onRelayout = (ev) => {
    if (!ev) return;
    if (ev["xaxis.autorange"]) { setView(null); return; }
    const a = ev["xaxis.range[0]"] ?? ev["xaxis.range"]?.[0];
    const b = ev["xaxis.range[1]"] ?? ev["xaxis.range"]?.[1];
    if (Number.isFinite(a) && Number.isFinite(b) && b > a) setView([Math.max(0, a), b]);
  };

  // ---- the band chart
  const bands = ch.bands.filter((b) => !b.retired);
  const chosen = bands.find((b) => b.point_id === bandSel) || null;
  const bandSeries = dropStopped(chosen ? chosen.series : preview, allIndex, runOnly);
  const bandUnit = chosen ? chosen.unit : unit;
  const headTime = headId ? byId.get(headId)?.t : last?.t;
  const markerAt = (series) => {
    if (!series || head == null) return null;
    const t0 = new Date(headTime).getTime();
    const hit = series.find((p) => Math.abs(new Date(p.t).getTime() - t0) < 1000);
    return hit ? hit : null;
  };
  const marker = markerAt(bandSeries);
  const bandTraces = bandSeries && bandSeries.length ? [
    { type: "scatter", mode: "lines+markers", x: bandSeries.map((p) => p.t), y: bandSeries.map((p) => p.value),
      line: { color: REFERENCE, width: 1.5, shape: "hv" }, marker: { size: 4, color: REFERENCE }, name: "Band level",
      hovertemplate: `%{x|%d %b %Y %H:%M}<br>%{y:.3g} ${bandUnit}<extra></extra>` },
    ...(marker ? [{ type: "scatter", mode: "markers", x: [marker.t], y: [marker.value], name: "Now showing",
                    marker: { size: 12, color: ACCENT, line: { color: SURFACE, width: 2 } }, hoverinfo: "skip" }] : []),
  ] : [];
  // Warning (dotted, amber) and alarm (dashed, red) levels, each labelled; the band's changes of range as a marker.
  const lines = limitLines(chosen);
  const limitShapes = lines.map((l) => ({
    type: "line", xref: "paper", x0: 0, x1: 1, yref: "y", y0: l.value, y1: l.value,
    line: { color: l.kind === "alarm" ? DANGER : WARNING, width: 1.2, dash: l.kind === "alarm" ? "dash" : "dot" },
  }));
  const limitNotes = lines.map((l) => ({
    xref: "paper", x: 1, xanchor: "right", yref: "y", y: l.value, yanchor: "bottom", showarrow: false, text: l.label,
    font: { size: 11, color: l.kind === "alarm" ? DANGER : WARNING },
  }));
  const changes = (chosen?.changes || []).filter((c) => c.t);
  const changeShapes = changes.map((c) => ({ type: "line", xref: "x", x0: c.t, x1: c.t, yref: "paper", y0: 0, y1: 1, line: { color: REFERENCE, width: 1.2, dash: "dashdot" } }));
  const changeNotes = changes.map((c) => ({ xref: "x", x: c.t, yref: "paper", y: 1, yanchor: "top", xanchor: "left", showarrow: false, text: `Range changed: ${c.to}`, font: { size: 11, color: REFERENCE } }));

  const saveBand = async (form) => {
    // The picked range is in the chart's unit. In Hz view it can follow the speed instead (converted here).
    const k = ch.rpm ? ch.rpm / 60 : null;
    const toSpeed = !inOrders && form.unit === "orders";
    const body = {
      name: form.name.trim(), axis, unit: inOrders || toSpeed ? "orders" : "Hz",
      low: toSpeed ? Number(fmt(range.low / k, 4)) : range.low,
      high: toSpeed ? Number(fmt(range.high / k, 4)) : range.high,
    };
    const made = await addSignalBand(summary.id, body);
    await reload();
    setBandSel(made.point_id);
    setNotice(`Saved “${body.name}”. It now adds a level to every snapshot${made.history_written ? ` (${made.history_written} stored so far)` : ""} and is listed under Measurements.`);
    onChanged?.();
  };
  const removeBand = async (b) => {
    if (!(await confirm({
      title: `Stop watching “${b.name}”?`,
      body: "It stops adding values to its measurement point. What it has recorded stays.",
      confirmLabel: "Stop watching",
    }))) return;
    await removeSignalBand(b.point_id);
    if (bandSel === b.point_id) setBandSel("preview");
    await reload();
    onChanged?.();
  };

  const more = ch.snapshots.count > ch.snapshots.shown;
  return (
    <>
      <div className="sg-bar cluster items-end gap-3">
        <button type="button" className="secondary sm" onClick={() => setAddingSnap(true)} disabled={!!viewOnly || addingSnap}>Add a snapshot from a file</button>
        {hasFlags && (
          <Switch className="sg-check" checked={runOnly} onChange={toggleRunOnly} label="Running only" />
        )}
      </div>
      {addingSnap && (
        <SignalSnapshotForm ch={ch} onCancel={() => setAddingSnap(false)}
                            onDone={async () => {
                              const d = await reload();
                              const p = defaultPicks(runningOnly(d.snapshots.index, runOnly));
                              setPicked(p.picked);
                              setBaseline(p.baseline);
                              setHead(null);
                              onChanged?.();
                            }} />
      )}
      <p className="sg-meta text-muted sm">
        {ch.snapshots.count === 0 ? "No snapshots yet." : (
          <>Last snapshot {fmtWhen(last?.t)} · {formatCount(ch.snapshots.count)} snapshot{ch.snapshots.count === 1 ? "" : "s"}
            {ch.rpm ? <> · {fmt(ch.rpm, 4)} rpm</> : null} · {fmtBytes(ch.snapshots.bytes)} held · {unit}</>
        )}
      </p>
      {ch.snapshots.count === 0 && (
        <EmptyState title="Waiting for the first snapshot" action={<Link to={GUIDE}>How to send snapshots</Link>}
          body={<>
            Send a snapshot from the sensor{ch.tag ? <> under the tag <code>{ch.tag}</code></> : null}, with an API token
            that can ingest, to <code>POST /api/ingest/maintenance/snapshots</code>. The guide has the format and an example.
          </>} />
      )}
      {notice && <p className="sg-note text-muted sm" role="status">{notice} <button type="button" className="link" onClick={() => setNotice(null)}>Dismiss</button></p>}

      <ChannelSettings ch={ch} all={all} onSaved={async () => { await reload(); onChanged?.(); }} />

      {ch.snapshots.count > 0 && !hasSpectra && <ScalarSeries ch={ch} axis={axis} axes={axes} setAxis={setAxis} />}

      {hasSpectra && (
        <Card as="section" className="sg-card" aria-label="Spectrum">
          <CardHeader level={3} title="Spectrum" actions={<>
            {axes.length > 1 && (
              <Field label="Axis" size="compact">
                <Select value={axis} onChange={(e) => setAxis(e.target.value)}>{axes.map((a) => <option key={a}>{a}</option>)}</Select>
              </Field>
            )}
            <Field label="Add a snapshot" size="compact">
              <Select value="" onChange={(e) => e.target.value && setPicked((p) => (p.includes(e.target.value) ? p : [...p, e.target.value].slice(-8)))}>
                <option value="">Choose…</option>
                {[...withSpectrum].reverse().map((s) => <option key={s.id} value={s.id}>{fmtWhen(s.t)}{s.running === false ? " (stopped)" : ""}</option>)}
              </Select>
            </Field>
            <Field label="Baseline" size="compact">
              <Select value={baseline || ""} onChange={(e) => setBaseline(e.target.value || null)}>
                <option value="">None</option>
                {withSpectrum.map((s) => <option key={s.id} value={s.id}>{fmtWhen(s.t)}</option>)}
              </Select>
            </Field>
          </>} />
          <div className="sg-toggles">
            {canOrders && (
              <SegmentedControl size="sm" label="Frequency axis" value={inOrders ? "orders" : "Hz"} onChange={changeUnit}
                                options={[{ value: "Hz", label: "Hz" }, { value: "orders", label: "Orders" }]} />
            )}
            <SegmentedControl size="sm" label="Amplitude axis" value={logY ? "log" : "linear"} onChange={(v) => setLogY(v === "log")}
                              options={[{ value: "linear", label: "Linear" }, { value: "log", label: "Log" }]} />
          </div>
          <Legend className="sg-legend" label="Snapshots on the chart" onMouseLeave={() => setHot(null)}>
            {entries.map((e) => (
              <li key={e.id}>
                <span className="sg-chip" tabIndex={0} onMouseEnter={() => setHot(e.id)} onFocus={() => setHot(e.id)} onBlur={() => setHot(null)}>
                  <Swatch shape="line" color={e.color} />
                  {labelOf(e.id)}{e.kind === "baseline" ? " (baseline)" : ""}
                  <button type="button" className="plain sg-x" aria-label={`Remove ${labelOf(e.id)} from the chart`}
                          onClick={() => (e.kind === "baseline" ? setBaseline(null) : setPicked((p) => p.filter((x) => x !== e.id)))}>×</button>
                </span>
              </li>
            ))}
            {headId && <li><span className="sg-chip sg-chip-now"><Swatch shape="line" color={ACCENT} />Showing {labelOf(headId)}</span></li>}
          </Legend>
          <Plot data={traces} layout={spectrumLayout} onSelected={onSelected} onRelayout={onRelayout} download={`${ch.name} spectrum`} />
          {!traces.length && <Loading inline as="p" label="Loading spectra…" />}
          {inOrders && noSpeed > 0 && <p className="sg-hint text-muted xs">{noSpeed} snapshot{noSpeed === 1 ? " has" : "s have"} no running speed, so {noSpeed === 1 ? "it isn't" : "they aren't"} drawn in orders. Give the channel an rpm or a speed source below.</p>}
          {view && detail && detail.key === viewKey && (
            <p className="sg-hint text-muted xs">{detail.full ? "Zoomed: every spectrum line in view is drawn." : "Zoomed: the view is still thinned (keeping the peaks); zoom in further for every line."}</p>
          )}
          <p className="sg-hint text-muted xs">Drag across the chart to pick a {inOrders ? "range of orders" : "frequency range"}, or type it below. Use the chart's zoom to see every line in a range.</p>

          <BandForm range={range} setRange={setRange} rpm={ch.rpm} axis={axis} xUnit={xUnit}
                    onSave={saveBand} />
        </Card>
      )}

      {hasSpectra && (
        <Card as="section" className="sg-card" aria-label="Level over time">
          <CardHeader level={3} title="Level over time" actions={<>
            <Field label="Band" size="compact">
              <Select value={bandSel} onChange={(e) => setBandSel(e.target.value)}>
                <option value="preview">{range ? "The range picked above (not saved)" : "Pick a range above"}</option>
                {bands.map((b) => <option key={b.point_id} value={b.point_id}>{b.name}</option>)}
              </Select>
            </Field>
          </>} />
          {bandSeries && bandSeries.length > 0 ? (
            <Plot data={bandTraces}
                  layout={{ height: 200, showlegend: false, hovermode: "closest", margin: { t: 8 }, shapes: [...limitShapes, ...changeShapes],
                            annotations: [...limitNotes, ...changeNotes],
                            xaxis: { type: "date" }, yaxis: { title: { text: `RMS level (${bandUnit || "units"})` }, rangemode: "tozero" } }}
                  download={`${ch.name} band level`} />
          ) : (
            <p className="sg-note text-muted sm">{chosen ? "This band has no values yet." : "Drag a range on the spectrum to see how its level has changed."}</p>
          )}
          <Player
            times={times} withSpectrum={withSpectrum} head={head} playing={playing} loop={loop} setLoop={setLoop}
            speed={speed} setSpeed={setSpeed} fade={fade} setFade={setFade} cue={cue} loading={loadingAll} onPlay={play}
            onPause={() => setPlaying(false)} onScrub={scrub} />
        </Card>
      )}

      {bands.length > 0 && (
        <Card as="section" className="sg-card" aria-label="Watch bands" id="bands" ref={bandsRef}>
          <CardHeader level={3} title="Watch bands and levels" />
          <div className="maint-scroll">
            <table className="table">
              <thead><tr><th>Name</th><th>What it reads</th><th className="num">Latest</th><th>Levels</th><th><span className="sr-only">Actions</span></th></tr></thead>
              <tbody>
                {bands.map((b) => (
                  <tr key={b.point_id} {...(viewOnly ? {} : rowOpenProps(() => setEditing(b.point_id)))}>
                    <td>{b.name}</td>
                    <td>{bandLabel(b.rule)}{b.versions ? <span className="sg-hint text-muted xs"> (range changed {b.versions.length - 1} time{b.versions.length === 2 ? "" : "s"}; the trend marks when)</span> : null}</td>
                    <td className="num">{b.latest ? <>{fmt(b.latest.value)} {b.unit}{b.status !== "ok" ? <strong className="sg-bad"> ({b.status})</strong> : null}</> : "–"}</td>
                    <td>{limitLines(b).length ? limitLines(b).map((l) => l.label).join("; ") : "none"}</td>
                    <RowActions name={b.name} deleteLabel="Stop watching…" onDelete={viewOnly ? null : () => removeBand(b)}
                                actions={[!viewOnly && { id: "edit", label: "Edit…", onSelect: () => setEditing(b.point_id) }]} />
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {editing && bands.find((b) => b.point_id === editing) && (
            <SignalBandEditor band={bands.find((b) => b.point_id === editing)} rpm={ch.rpm}
                              onCancel={() => setEditing(null)}
                              onSaved={async (out) => {
                                await reload();
                                setEditing(null);
                                setBandSel(out.point_id);
                                setNotice(out.new_version
                                  ? "Saved. The band carries on with its new range from the next snapshot; what it recorded before is unchanged, and the trend marks the change."
                                  : "Saved.");
                                onChanged?.();
                              }} />
          )}
          <p className="sg-hint text-muted xs">Each band is also a measurement point (a row of the Explorer's {tabPlace("measurements")}), so its alarm limits, trend and projected alarm date work as for any other.</p>
        </Card>
      )}
      {bands.length > 0 && <TimeToLimit bands={bands} channelName={ch.name} selectedId={bandSel === "preview" ? null : bandSel} />}
      {more && <p className="sg-hint text-muted xs">Showing the latest {ch.snapshots.shown} of {formatCount(ch.snapshots.count)} snapshots.</p>}
    </>
  );
}

function BandForm({ range, setRange, rpm, onSave, axis, xUnit }) {
  const viewOnly = useViewOnly();
  const orders = xUnit === "orders";
  const [name, setName] = useState("");
  const [unit, setUnit] = useState("Hz");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const low = range?.low ?? "";
  const high = range?.high ?? "";
  const valid = range && range.high > range.low && range.low >= 0;
  const set = (k) => (e) => {
    const v = e.target.value === "" ? "" : Number(e.target.value);
    setRange((r) => ({ low: r?.low ?? 0, high: r?.high ?? 0, [k]: v }));
  };
  const suggested = valid
    ? orders ? `${fmt(range.low, 4)}–${fmt(range.high, 4)}× speed`
      : unit === "orders" && rpm ? `${fmt(range.low / (rpm / 60), 3)}–${fmt(range.high / (rpm / 60), 3)}× speed` : `${fmt(range.low, 4)}–${fmt(range.high, 4)} Hz`
    : "";
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      await onSave({ name: name || `Band ${suggested}`, unit });
      setName("");
    } catch (x) {
      setErr(x.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="sg-band" onSubmit={submit}>
      <Field label={`From (${orders ? "× speed" : "Hz"})`} size="compact"><TextInput type="number" inputMode="decimal" min="0" step="any" value={low} onChange={set("low")} /></Field>
      <Field label={`To (${orders ? "× speed" : "Hz"})`} size="compact"><TextInput type="number" inputMode="decimal" min="0" step="any" value={high} onChange={set("high")} /></Field>
      <Field label="Name" size="compact"><TextInput value={name} onChange={(e) => setName(e.target.value)} placeholder={suggested || "Band name"} maxLength={200} /></Field>
      {rpm && !orders ? (
        <Field label="Follow" size="compact">
          <Select value={unit} onChange={(e) => setUnit(e.target.value)}>
            <option value="Hz">These Hz</option>
            <option value="orders">Running speed ({fmt(rpm, 4)} rpm)</option>
          </Select>
        </Field>
      ) : null}
      <button type="submit" disabled={!!viewOnly || !valid || busy}>{busy ? "Saving…" : "Watch this range"}</button>
      {range && <button type="button" className="ghost" onClick={() => setRange(null)}>Clear</button>}
      {err && <InlineError className="sg-note">{err}</InlineError>}
      {valid && <p className="sg-hint sg-full text-muted xs">Watches the RMS level of axis {axis} in this range at every snapshot{orders || unit === "orders" ? ", moving with the speed each snapshot was taken at" : ""}.</p>}
    </form>
  );
}

function Player({ withSpectrum, head, playing, loop, setLoop, speed, setSpeed, fade, setFade, cue, loading, onPlay, onPause, onScrub }) {
  const n = withSpectrum.length;
  if (n < 2) return <p className="sg-hint text-muted xs">The player needs at least two snapshots.</p>;
  const shown = head ?? n - 1;
  return (
    <div className="sg-player" role="group" aria-label="Play through the snapshots">
      <button type="button" className="sg-play" onClick={playing ? onPause : onPlay} disabled={loading}
              aria-label={playing ? "Pause" : "Play through the snapshots"}>
        {loading ? "Loading…" : playing ? "❚❚ Pause" : "▶ Play"}
      </button>
      <input type="range" min={0} max={n - 1} value={shown} onChange={(e) => onScrub(Number(e.target.value))}
             aria-label="Snapshot" aria-valuetext={fmtWhen(withSpectrum[shown].t)} />
      <output className="sg-date" aria-live="off">{fmtWhen(withSpectrum[shown].t)}</output>
      <Field label="Speed" size="compact">
        <Select value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
          {SPEEDS.map((s) => <option key={s} value={s}>{s}×</option>)}
        </Select>
      </Field>
      <Switch className="sg-check" checked={loop} onChange={setLoop} label="Loop" />
      <Switch className="sg-check" checked={fade} onChange={setFade} label="Smooth transition (display only)" />
      {cue && <span className="sg-cue" role="status">↺ Back to the first snapshot</span>}
      <p className="sg-hint sg-full text-muted xs">
        The whole history plays in about {DEFAULT_LOOP_MS / 1000} seconds. Each snapshot is held for as long, in proportion,
        as it was until the next, so a long gap shows as a long pause. Nothing is drawn in between{fade ? ", except that the smooth transition fades one real spectrum into the next. It is a display effect, not a measurement" : ""}.
      </p>
    </div>
  );
}

// A channel whose snapshots are single values (a pressure): no spectrum, just the series.
function ScalarSeries({ ch, axis, axes, setAxis }) {
  const idx = ch.snapshots.index;
  const rows = idx.map((s) => ({ t: s.t, v: s.levels?.[axis]?.value })).filter((r) => r.v !== undefined && r.v !== null);
  return (
    <Card as="section" className="sg-card" aria-label="Readings">
      <CardHeader level={3} title="Readings" actions={<>
        {axes.length > 1 && (
          <Field label="Axis" size="compact"><Select value={axis} onChange={(e) => setAxis(e.target.value)}>{axes.map((a) => <option key={a}>{a}</option>)}</Select></Field>
        )}
      </>} />
      <Plot data={[{ type: "scatter", mode: "lines+markers", x: rows.map((r) => r.t), y: rows.map((r) => r.v),
                     line: { color: ACCENT, width: 1.5 }, marker: { size: 4 }, name: ch.name,
                     hovertemplate: `%{x|%d %b %Y %H:%M}<br>%{y:.4g} ${ch.unit}<extra></extra>` }]}
            layout={{ height: 240, showlegend: false, margin: { t: 8 }, xaxis: { type: "date" }, yaxis: { title: { text: ch.unit } } }}
            download={`${ch.name} readings`} />
      <p className="sg-hint text-muted xs">
        These are single values, with no spectrum. To trend them and set alarm limits, add a level (<code>signals.add_level</code>,
        stat <code>value</code>): it becomes a measurement point. See the <Link to={GUIDE}>guide</Link>.
      </p>
    </Card>
  );
}

// A channel's running speed and where it comes from: fixed (rpm) or the nearest reading of another channel.
function ChannelSettings({ ch, all, onSaved }) {
  const viewOnly = useViewOnly();
  const [rpm, setRpm] = useState(ch.rpm ? String(ch.rpm) : "");
  const [src, setSrc] = useState(ch.speed_channel_id || "");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const speedChannels = all.filter((c) => c.id !== ch.id && /^(rpm|r\/min|1\/min)$/i.test((c.unit || "").trim()));
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      await updateSignalChannel(ch.id, { rpm: rpm === "" ? null : Number(rpm), speed_channel_id: src });
      await onSaved();
    } catch (x) {
      setErr(x.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Fold className="sg-settings" title="Running speed"
          summary={[ch.rpm ? `${fmt(ch.rpm, 4)} rpm` : "", ch.speed_channel_id ? "from a speed channel" : ""].filter(Boolean).join(", ")}>
      <form className="sg-band" onSubmit={save}>
        <Field label="Fixed speed, rpm" size="compact">
          <TextInput type="number" inputMode="decimal" min="0" step="any" value={rpm} onChange={(e) => setRpm(e.target.value)} />
        </Field>
        <Field label="Or take the speed from" size="compact">
          <Select value={src} onChange={(e) => setSrc(e.target.value)}>
            <option value="">No speed channel</option>
            {speedChannels.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </Select>
        </Field>
        <button type="submit" disabled={!!viewOnly || busy}>{busy ? "Saving…" : "Save"}</button>
        {err && <InlineError className="sg-note">{err}</InlineError>}
        <p className="sg-hint sg-full text-muted xs">
          With a speed channel (a channel in rpm that sends single values), each new snapshot uses that channel's reading nearest
          in time, if there is one within an hour; otherwise the fixed speed. A speed reading that arrives after the snapshot is
          not applied to it, so send the speed first or together. Bands in multiples of speed and the Orders view use it.
          {speedChannels.length === 0 ? " There is no channel in rpm on this workspace yet: add one with the unit rpm." : ""}
        </p>
      </form>
    </Fold>
  );
}
