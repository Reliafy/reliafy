import { Fragment, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getOverlapChoices, getPackage, setPackageOverlap } from "../api.js";
import Panel from "./Panel.jsx";
import Section from "./ui/Section.jsx";
import Field from "./ui/Field.jsx";
import Callout from "./ui/Callout.jsx";
import Chip from "./ui/Chip.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import IconButton from "./ui/IconButton.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import Loading from "./ui/Loading.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import LoadFailed from "./LoadFailed.jsx";
import Select from "./Select.jsx";
import { packagePath } from "../maintenanceOrders.js";
import { tabPlace } from "../explorerTabs.js";
import { formatDate } from "../dates.js";
import {
  CLOCK_OPTIONS, EDIT_ROWS, READ_ROWS, choicesFor, clockHelp, coveredByBody, earlyProblem, foldedSummary, hasSetting,
  lateNote, lateText, linkWarnings, linkedVisits, othersOnAsset, ownListBody, refName, refStatus,
} from "../packageOverlap.js";
import { useViewOnly } from "./MaintenanceDoor.jsx";

// "When visits meet" (packageOverlap.js): the window a visit may move in (days early here; the late
// side is its on-time window, changed in Edit), the packages that cover it, that it joins and that
// it needs, and what its own dates do after that. Each change saves at once, and under them are its next
// visits as they are with the links: which are covered, and which are done with another's.
//
// One component, two places:
// - the package's page (default): a page card that folds (`Panel.Section page`, h2), closed unless
//   something is set; other packages' names link to their pages; "Change in Edit" opens the page's
//   Edit pane (`onEditWindow`).
// - the Explorer's package pane (`pane`): a section like the pane's others (`Section`, h4, no
//   fold, compact fields); other packages' names open them in the same pane (`onOpen(id)`), and
//   with no `onEditWindow` the late side is shown without "Change in Edit".
export default function PackageOverlap({ pkg, onChanged, onEditWindow = null, onOpen = null, pane = false }) {
  const layer = !!pkg.parent;
  const ov = pkg.overlap;
  const body = layer ? (
    <p className="text-muted m-0">
      Set on the top package, <PackageLink id={pkg.parent.id} onOpen={onOpen}>{pkg.parent.name}</PackageLink>: a layer visits with it.
    </p>
  ) : ov ? <Settings key={pkg.id} pkg={pkg} onChanged={onChanged} onEditWindow={onEditWindow} onOpen={onOpen} pane={pane} /> : null;
  if (pane) {
    return <Section headingLevel={4} title="When visits meet" id="when-visits-meet">{body}</Section>;
  }
  return (
    <Panel.Section page headingLevel={2} title="When visits meet" id="when-visits-meet"
                   defaultOpen={!layer && hasSetting(ov)} summary={foldedSummary(pkg)}>
      {body}
    </Panel.Section>
  );
}

// Another package's name: in the pane it opens there (`onOpen`), on the page it goes to its page.
function PackageLink({ id, onOpen, quiet = false, children }) {
  const cls = quiet ? "link quiet" : "link";
  if (onOpen) return <button type="button" className={cls} onClick={() => onOpen(id)}>{children}</button>;
  return <Link className={cls} to={packagePath(id)}>{children}</Link>;
}

function Settings({ pkg, onChanged, onEditWindow, onOpen, pane }) {
  const ov = pkg.overlap;
  const viewOnly = useViewOnly();
  const retired = pkg.status === "retired";
  const live = !retired && !viewOnly;
  const asset = pkg.asset?.id || null;
  const [choices, setChoices] = useState({ data: null, error: null });
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(null);
  const [errors, setErrors] = useState({});
  const [saved, setSaved] = useState({});
  const [early, setEarly] = useState(String(ov.early_days ?? 0));
  useEffect(() => { setEarly(String(ov.early_days ?? 0)); }, [ov.early_days]);

  useEffect(() => {
    if (!asset) return undefined;
    let on = true;
    setChoices((c) => ({ data: c.data, error: null }));
    getOverlapChoices(asset).then((data) => on && setChoices({ data, error: null }),
      (e) => on && setChoices({ data: null, error: e }));
    return () => { on = false; };
  }, [asset, attempt]);

  // One change, saved at once: the fresh package goes to the page, "✓ Saved" by the field, or the
  // API's own words under it.
  const save = async (row, write) => {
    setBusy(row);
    setErrors((e) => ({ ...e, [row]: null }));
    try {
      onChanged(await write());
      setSaved((s) => ({ ...s, [row]: (s[row] || 0) + 1 }));
      if (asset) setAttempt((n) => n + 1);
    } catch (e) {
      setErrors((x) => ({ ...x, [row]: e.message }));
    } finally {
      setBusy(null);
    }
  };
  const saveOwn = (row, body) => save(row, () => setPackageOverlap(pkg.id, body));
  // Covered by is the other package's covers: read it fresh, write it there, read this one again.
  const saveCoveredBy = (otherId, add) => save("covered_by", async () => {
    const other = await getPackage(otherId);
    await setPackageOverlap(otherId, coveredByBody(other, pkg.id, add));
    return getPackage(pkg.id);
  });
  const change = (row, id, add) => (row === "covered_by" ? saveCoveredBy(id, add) : saveOwn(row, ownListBody(pkg, row, id, add)));

  const earlyBad = earlyProblem(early);
  const saveEarly = () => {
    if (earlyBad || Number(early) === Number(ov.early_days)) return;
    saveOwn("early", { early_days: Number(early) });
  };
  const note = lateNote(pkg);
  const reads = READ_ROWS.filter((r) => (ov[r.key] || []).length > 0);
  const size = pane ? "compact" : "md";

  return (
    <div className="stack gap-3">
      {retired && <p className="text-muted m-0">It&apos;s retired: restore it to change these.</p>}
      <Field label="On time from" size={size} error={errors.early || (early !== String(ov.early_days) ? earlyBad : null)} saved={saved.early}
             help={note || "How many days before its date a visit may be brought forward. The late side is its on-time window."}>
        <div className="cluster gap-2">
          <QuantityInput label="Days early" min="0" max="366" step="1" inputMode="numeric" chars={4} suffix="days early"
                         value={early} onChange={setEarly} disabled={!live || busy === "early"} onBlur={saveEarly}
                         onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); saveEarly(); } }} />
          <span>to {lateText(pkg)}</span>
          {live && onEditWindow && <button type="button" className="link" onClick={onEditWindow}>Change in Edit</button>}
        </div>
      </Field>

      {!asset ? (
        <p className="text-muted m-0">It&apos;s on a location, not on an asset&apos;s positions, so it can&apos;t be linked to other packages.</p>
      ) : choices.error ? (
        <LoadFailed what="Couldn't load the other packages on this asset." error={choices.error} onRetry={() => setAttempt((n) => n + 1)} />
      ) : !choices.data ? (
        <Loading shape="fields" rows={3} label="Loading the packages on this asset…" />
      ) : othersOnAsset(choices.data, pkg).length === 0 && !EDIT_ROWS.some((r) => (ov[r.key] || []).length) ? (
        <EmptyState inline>
          {pane
            ? "No other package on this asset yet. Package more of its tasks, then link them here."
            : <>No other package on this asset yet. Make one from the Explorer&apos;s {tabPlace("maintenance")} tab, then link it here.</>}
        </EmptyState>
      ) : (
        <>
          {EDIT_ROWS.map((row) => (
            <LinkRow key={row.key} row={row} size={size} onOpen={onOpen} refs={ov[row.key] || []} options={choicesFor(choices.data, pkg, row.key)}
                     live={live} busy={busy === row.key} error={errors[row.key]} saved={saved[row.key]}
                     onAdd={(id) => change(row.key, id, true)} onRemove={(id) => change(row.key, id, false)} />
          ))}
          {reads.length > 0 && (
            <dl className="maint-dl m-0">
              {reads.map((r) => (
                <Fragment key={r.key}>
                  <dt>{r.label}</dt>
                  <dd>{ov[r.key].map((ref, i) => <span key={ref.id}>{i > 0 && ", "}<RefName r={ref} onOpen={onOpen} /></span>)}</dd>
                </Fragment>
              ))}
            </dl>
          )}
        </>
      )}

      <Field label="After that" size={size} help={clockHelp(pkg)} error={errors.clock} saved={saved.clock}>
        <ChoiceChips label="After that" options={CLOCK_OPTIONS} value={ov.clock} disabled={!live || busy === "clock"}
                     onChange={(v) => { if (v && v !== ov.when_covered) saveOwn("clock", { when_covered: v }); }} />
      </Field>
      {live && ov.when_covered && (
        <p className="m-0">
          <button type="button" className="link" disabled={busy === "clock"} onClick={() => saveOwn("clock", { when_covered: "by_timing" })}>
            Go back to by its timing
          </button>
        </p>
      )}
      {linkWarnings(choices.data, pkg).map((text) => <Callout key={text} tone="warning" role={null} className="mt-0">{text}</Callout>)}
      <LinkedVisits rows={linkedVisits(choices.data, pkg)} />
    </div>
  );
}

// Its next visits with the links as they are now: said again after each change.
function LinkedVisits({ rows }) {
  if (!rows.length) return null;
  return (
    <dl className="maint-dl m-0" aria-live="polite">
      <dt>Next visits, with these links</dt>
      <dd className="stack gap-1">
        {rows.map((r) => <span key={r.key}>{formatDate(r.due)}{r.text && <span className="text-muted">: {r.text}</span>}</span>)}
      </dd>
    </dl>
  );
}

// A linked package's name, a link to it (PackageLink), with its status in words when it isn't active.
function RefName({ r, onOpen }) {
  const s = refStatus(r);
  const name = r.status === "missing" ? refName(r) : <PackageLink id={r.id} onOpen={onOpen} quiet>{refName(r)}</PackageLink>;
  return <>{name}{s && <> <Chip tone={s.tone}>{s.word}</Chip></>}</>;
}

// One list this package's page edits: a chip per package (its ✕ takes it off) and "+ package".
function LinkRow({ row, refs, options, live, busy, error, saved, onAdd, onRemove, size, onOpen }) {
  return (
    <Field as="fieldset" size={size} label={row.label} help={row.help} error={error} saved={saved}>
      <div className="cluster gap-2">
        {refs.map((r) => {
          const s = refStatus(r);
          return (
            <span key={r.id} className="cluster gap-0-5 flex-nowrap">
              <Chip tone={s?.tone || "neutral"}>
                {r.status === "missing" ? refName(r) : <PackageLink id={r.id} onOpen={onOpen} quiet>{refName(r)}</PackageLink>}
                {s && ` · ${s.word}`}
              </Chip>
              {live && (
                <IconButton size="sm" label={`Take ${refName(r)} off ${row.label}`} disabled={busy} onClick={() => onRemove(r.id)}>×</IconButton>
              )}
            </span>
          );
        })}
        {live && options.length > 0 && (
          <Select value="" options={options} placeholder="+ package" ariaLabel={`Add a package to ${row.label}`} disabled={busy}
                  onChange={(v) => v && onAdd(v)} />
        )}
        {refs.length === 0 && (!live || options.length === 0) && <span className="text-muted sm">None</span>}
      </div>
    </Field>
  );
}
