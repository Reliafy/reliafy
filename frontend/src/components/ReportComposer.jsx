import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import Chip from "./ui/Chip.jsx";
import { useAskText, useConfirm } from "./ConfirmProvider.jsx";
import { useAppConfig } from "../ConfigProvider.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import {
  createReport, deleteReport, draftReportNotes, listPublicLinks, listReportIssues, listReportItems, listReports, renameAltModel, renameDataset,
  renameDegradationModel, renameFaultTree, renameFleet, renameMaintainabilityPrediction, renameModel, renameRbd,
  renameRecurrentModel, renameStrategyAnalysis, updatePrediction, updateReport,
} from "../api.js";
import { changedText, renamePrompt } from "../confirm.js";
import { formatDate, formatDateTime } from "../dates.js";
import { relativeTime } from "../instrument.js";
import {
  MAX_SECTIONS, RENAMABLE, addSection, applyDraft, duplicateNames, isDuplicate, moveSection, pickerKinds,
  pickerRows, readAtHint, removeSection, renameItem, reportBody, setAt, setNote,
} from "../reportComposer.js";
import { deleteReportText, savingText } from "../reportIssues.js";
import { onSharedChanged } from "../sharedChanged.js";
import "./ReportComposer.css";
import { Select, TextArea, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import Loading from "./ui/Loading.jsx";
import ListSearch from "./ListSearch.jsx";
import Callout from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import { RowMore } from "./LibRows.jsx";

import Card from "./ui/Card.jsx";
// How each kind of item is renamed (the picker's Rename).
const RENAME = {
  models: renameModel,
  recurrent_models: renameRecurrentModel,
  alt_models: renameAltModel,
  degradation_models: renameDegradationModel,
  rbds: renameRbd,
  fault_trees: renameFaultTree,
  reliability_predictions: (id, name) => updatePrediction(id, { name }),
  maintainability_predictions: renameMaintainabilityPrediction,
  strategy_analyses: renameStrategyAnalysis,
  fleets: renameFleet,
  datasets: renameDataset,
};

// When an item was saved: "3 days ago", with the date itself on hover; to
// the minute ("12 Nov 2026, 14:05") when another item has the same name.
function Saved({ iso, exact = false }) {
  if (!iso) return null;
  const d = new Date(iso);
  if (exact) return <span>saved {formatDateTime(d)}</span>;
  return <span title={formatDate(d, { long: true })}>saved {relativeTime(iso)}</span>;
}

// The items to add: a search box and a kind filter over one short list, each
// row with its kind and when it was saved (so two items with one name can be
// told apart), Add, and Rename for the workspace's own items.
function ItemPicker({ items, sections, full, onAdd, onRename, disabled }) {
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState("");
  const kinds = useMemo(() => pickerKinds(items), [items]);
  const rows = useMemo(() => pickerRows(items, sections, { query, kind }), [items, sections, query, kind]);
  const dupes = useMemo(() => duplicateNames(items), [items]);
  if (!items) return <Loading inline as="p" label="Loading items…" className="rc-line" />;
  if (full) return <EmptyState inline className="rc-line">A report holds up to {MAX_SECTIONS} items.</EmptyState>;
  return (
    <div className="stack">
      <div className="rc-picker-tools cluster items-stretch">
        <ListSearch value={query} onChange={setQuery} placeholder="Find an item by name or kind" label="Find an item"
                    className="rc-picker-search" />
        <label className="rc-picker-kind">
          <span className="sr-only">Kind</span>
          <Select value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">All kinds</option>
            {kinds.map((k) => <option key={k} value={k}>{k}</option>)}
          </Select>
        </label>
      </div>
      {rows.length === 0 ? (
        <EmptyState inline className="rc-line">{query || kind ? "Nothing matches. Try other words or All kinds." : "Nothing left to add."}</EmptyState>
      ) : (
        <ul className="rc-picker-list" aria-label="Items you can add">
          {rows.map((it) => (
            <li key={`${it.collection}:${it.artifact_id}`} className="rc-pick">
              <div className="rc-pick-text">
                <span className="rc-pick-name">
                  {it.name}
                  {it.is_sample && <Chip>Sample</Chip>}
                </span>
                <span className="text-muted xs">
                  {it.kind}
                  {(isDuplicate(dupes, it) || !it.is_sample) && (
                    <> · <Saved iso={it.created_at || it.updated_at} exact={isDuplicate(dupes, it)} /></>
                  )}
                </span>
              </div>
              <span className="rc-pick-acts">
                {/* Add is what a row here is for, so it stays a button; Rename goes in the ⋯. */}
                <button type="button" className="secondary sm" disabled={disabled}
                  aria-label={`Add ${it.name}`} onClick={() => onAdd(it)}>Add</button>
                {!it.is_sample && RENAMABLE.has(it.collection) && (
                  <RowMore name={it.name} actions={[{ id: "rename", label: "Rename…", disabled, reason: disabled ? "Busy" : undefined, onSelect: () => onRename(it) }]} />
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// The report composer (#30): a section of the Reports page (not a dialog),
// opened by New report, a report's Edit, or an item's Share › "Add to a
// report…": pick saved items, give the report a title, an author line and
// notes, save it, then publish it with a public link: Share, beside Print on
// the report's page (ReportsPage), which hears of unsaved changes by `onDirty`.
// "Draft notes" (#41) asks the assistant to word the items' saved figures;
// the draft only fills the boxes, for the owner to edit. Saving publishes
// nothing: the link is a separate step.

const ArrowIcon = ({ up }) => (
  <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.6"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {up ? <path d="M8 13V3M4 7l4-4 4 4" /> : <path d="M8 3v10M4 9l4 4 4-4" />}
  </svg>
);
const CloseIcon = () => (
  <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.6"
    strokeLinecap="round" aria-hidden="true">
    <path d="M4 4l8 8M12 4l-8 8" />
  </svg>
);

const unitWords = (item) => (item.reads_at?.unit || "time units").toLowerCase();

const EMPTY = { title: "", author: "", introduction: "", sections: [] };

function fromReport(r) {
  return {
    title: r.title || "",
    author: r.author || "",
    introduction: r.introduction || "",
    sections: (r.sections || []).map((s) => ({ ...s, name: s.name || "Unavailable item" })),
  };
}

// `initial`: the item it was opened from (Share › Send it with a note, in a report…); `openId`:
// a report of the workspace's to edit. `onClose` goes back (asking first if
// there are unsaved changes), `onSaved(id)` hears each save and `onDeleted`
// the delete.
export default function ReportComposer({ initial = null, openId = "", onClose, onSaved = null, onDeleted = null, onDirty = null }) {
  const { ai } = useAppConfig();
  const { workspace, activeTeam } = useWorkspace() || {};
  const inTeam = Boolean(workspace && workspace !== "personal");
  const askText = useAskText();
  const confirm = useConfirm();
  const [reports, setReports] = useState(null);
  const [items, setItems] = useState(null);
  const [reportId, setReportId] = useState(""); // "" = a new report
  const [form, setForm] = useState(() => ({ ...EMPTY, sections: addSection([], initial) }));
  const [dirty, setDirty] = useState(true);
  const [busy, setBusy] = useState(null); // "save" | "draft" | "delete"
  const [error, setError] = useState(null);
  const [draft, setDraft] = useState(null); // { unverified, undo: form }

  useEffect(() => {
    listReports().then((d) => setReports(d.reports || [])).catch(() => setReports([]));
    listReportItems().then((d) => setItems(d.items || [])).catch((e) => setError(e.message));
  }, []);

  useEffect(() => { onDirty?.(Boolean(reportId) && dirty); }, [onDirty, reportId, dirty]);

  // How many links open the live report, for what saving changes; read again when the Share box over this
  // changes them or makes an issue.
  const [links, setLinks] = useState(null);
  useEffect(() => {
    if (!reportId || inTeam) return undefined;
    let live = true;
    const read = () => listPublicLinks("reports", reportId).then((d) => { if (live) setLinks((d.links || []).length); }).catch(() => {});
    read();
    const off = onSharedChanged(() => {
      read();
      listReports().then((d) => { if (live) setReports(d.reports || []); }).catch(() => {});
    });
    return () => { live = false; off(); };
  }, [reportId, inTeam]);

  const change = (patch) => {
    setForm((f) => ({ ...f, ...patch }));
    setDirty(true);
  };
  const setSections = (fn) => {
    setForm((f) => ({ ...f, sections: fn(f.sections) }));
    setDirty(true);
  };

  // Switch between a new report and one of the user's reports; the item the
  // composer was opened from joins whichever is chosen.
  const choose = (id) => {
    setReportId(id);
    setDraft(null);
    setError(null);
    const base = id ? fromReport(reports.find((r) => r.id === id)) : EMPTY;
    const sections = addSection(base.sections, initial);
    setForm({ ...base, sections });
    setDirty(!id || sections.length !== base.sections.length);
  };

  // Opened on one of the user's reports: choose it once the list is in.
  useEffect(() => {
    if (openId && reports?.some((r) => r.id === openId)) choose(openId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openId, reports === null]);

  const byKey = useMemo(
    () => new Map((items || []).map((it) => [`${it.collection}:${it.artifact_id}`, it])),
    [items]
  );
  const full = form.sections.length >= MAX_SECTIONS;

  const onSave = async () => {
    setBusy("save");
    setError(null);
    try {
      const body = reportBody(form);
      const saved = reportId ? await updateReport(reportId, body) : await createReport(body);
      setReportId(saved.id);
      // The answer to a save has no issues in it: the list's stay.
      setReports((rs) => [{ issues: rs?.find((r) => r.id === saved.id)?.issues, ...saved }, ...(rs || []).filter((r) => r.id !== saved.id)]);
      setDirty(false);
      onSaved?.(saved.id);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  };

  const onDraft = async () => {
    setBusy("draft");
    setError(null);
    try {
      const out = await draftReportNotes(form.title, reportBody(form).sections);
      const next = applyDraft(form.introduction, form.sections, out);
      setDraft({ unverified: out.unverified || [], undo: form });
      change(next);
    } catch (e) {
      setError(e.code === "no_credits" || e.status === 402 ? { credits: e.message } : e.message);
    } finally {
      setBusy(null);
    }
  };

  const onUndoDraft = () => {
    change(draft.undo);
    setDraft(null);
  };

  const onDelete = async () => {
    const gone = await confirm({
      title: "Delete this report?",
      confirmLabel: "Delete report",
      pendingLabel: "Deleting…",
      failedWhat: "delete it",
      // Its issues go with it, so they're counted as it's asked: a colleague may have made one since this opened.
      load: async () => ({ body: deleteReportText((await listReportIssues(reportId)).issues.length) }),
      run: async () => { await deleteReport(reportId); return true; },
    });
    if (gone) (onDeleted || onClose)();
  };

  // Rename an item of the workspace's own, from the picker or a section.
  const onRename = async (it) => {
    const name = changedText(await askText(renamePrompt({ kind: "item", name: it.name })), it.name);
    if (!name) return;
    setError(null);
    try {
      await RENAME[it.collection](it.artifact_id, name);
      setItems((list) => renameItem(list, it, name));
      setForm((f) => ({ ...f, sections: renameItem(f.sections, it, name) }));
    } catch (e) {
      setError(e.message);
    }
  };

  // A team member without edit rights (or a frozen team) reads the team's reports.
  const current = reportId ? (reports || []).find((r) => r.id === reportId) : null;
  const readOnly = Boolean(current?.read_only);
  const canSave = form.title.trim() && form.sections.length > 0 && dirty && !busy && !readOnly;
  const saved = reportId && !dirty;
  // Nothing typed yet is nothing to lose.
  const blankNew = !reportId && !form.title.trim() && !form.introduction.trim() && form.sections.length <= (initial ? 1 : 0);
  const leave = async () => {
    if (busy) return;
    if (dirty && !blankNew && !readOnly && !(await confirm({
      title: "Leave without saving?",
      body: "Your changes to this report aren't saved yet.",
      confirmLabel: "Leave without saving",
      destructive: true,
    }))) return;
    onClose();
  };

  const footer = (
        <>
          <div>
            {reportId && !readOnly && (
              <button type="button" className="secondary danger sm" onClick={onDelete} disabled={!!busy}>
                Delete report…
              </button>
            )}
          </div>
          <div className="rc-foot-actions actions flex-nowrap items-stretch">
            <button type="button" className="secondary" onClick={leave} disabled={!!busy}>
              {saved || readOnly ? "Done" : "Cancel"}
            </button>
            {!readOnly && (
              <button type="button" onClick={onSave} disabled={!canSave}>
                {busy === "save" ? "Saving…" : reportId ? (dirty ? "Save changes" : "Saved") : "Save report"}
              </button>
            )}
          </div>
        </>
  );

  // Editing a report: nothing to type into until it's in, or its own words would replace what was typed.
  if (openId && !reportId && (reports === null || reports.some((r) => r.id === openId))) return <Loading card />;

  return (
    <Card as="section" className="report-composer" aria-labelledby="rc-heading">
      <h2 id="rc-heading" className="sr-only">{reportId ? "Edit the report" : "New report"}</h2>
      <p className="text-muted sm rc-lede">
        Put several items on one page with a title and notes, ready to print.{" "}
        {inTeam
          ? <>This report belongs to {activeTeam?.name ? <b>{activeTeam.name}</b> : "this team"}: every member sees it.</>
          : "Nothing is public until you create a link."}
      </p>
      {readOnly && (
        <Callout tone="warning" className="rc-draft">
          <p className="m-0">You can read this team's reports; editing them needs a Pro plan (or the team owner's plan to be active).</p>
        </Callout>
      )}

      {initial && reports?.length > 0 && (
        <Field label="Add it to">
          <Select value={reportId} onChange={(e) => choose(e.target.value)} disabled={!!busy}>
            <option value="">New report</option>
            {reports.map((r) => <option key={r.id} value={r.id}>{r.title}</option>)}
          </Select>
        </Field>
      )}

      <div className="cluster items-stretch gap-3">
        <Field label="Title" className="rc-title">
          <TextInput value={form.title} maxLength={160} placeholder="e.g. Pump station review, Q3"
            onChange={(e) => change({ title: e.target.value })} />
        </Field>
        <Field label="Author or organisation" className="rc-author">
          <TextInput value={form.author} maxLength={160} placeholder="e.g. Jane Doe, Acme Mining"
            onChange={(e) => change({ author: e.target.value })} />
        </Field>
      </div>

      {/* The Draft button sits at the label's right end, outside the label (it's a control of its own). */}
      <div className="rc-intro">
        {ai && (
          <button type="button" className="secondary sm rc-intro-draft" onClick={onDraft}
            disabled={!!busy || form.sections.length === 0}
            title="The assistant words the items' saved figures. Uses AI credits.">
            {busy === "draft" ? "Drafting…" : "Draft notes"}
          </button>
        )}
        <Field label="Introduction">
          <TextArea rows={4} value={form.introduction} maxLength={5000}
            placeholder="What the report covers and what it found (optional)"
            onChange={(e) => change({ introduction: e.target.value })} />
        </Field>
      </div>

      {draft && (
        draft.unverified.length > 0 ? (
          <Callout tone="warning" className="rc-draft">
            <p className="m-0">
              Check {draft.unverified.length === 1 ? "this figure" : "these figures"} before
              publishing — {draft.unverified.length === 1 ? "it isn't" : "they aren't"} in the
              items' saved results: <b>{draft.unverified.join(", ")}</b>.{" "}
              <button type="button" className="link" onClick={onUndoDraft}>Undo draft</button>
            </p>
          </Callout>
        ) : (
          <div className="rc-draft text-muted sm" role="status">
            Drafted from the items' saved results. Read it through and edit it before publishing.{" "}
            <button type="button" className="link" onClick={onUndoDraft}>Undo draft</button>
          </div>
        )
      )}

      <div className="rc-sections">
        <span className="field-label">Sections</span>
        {form.sections.length === 0 && <EmptyState inline className="rc-line">Add an item below.</EmptyState>}
        <ol>
          {form.sections.map((s, i) => {
            const known = byKey.get(`${s.collection}:${s.artifact_id}`);
            const title = s.name || known?.name || "this item";
            return (
              <li key={`${s.collection}:${s.artifact_id}`} className="rc-section">
                <div className="rc-section-head cluster flex-nowrap justify-between">
                  <span className="rc-section-name">
                    {title}
                    <span className="text-muted xs">{s.kind || known?.kind}</span>
                  </span>
                  <span className="rc-section-acts">
                    <button type="button" className="ghost sm" aria-label={`Move ${title} up`}
                      disabled={i === 0} onClick={() => setSections((x) => moveSection(x, i, -1))}>
                      <ArrowIcon up />
                    </button>
                    <button type="button" className="ghost sm" aria-label={`Move ${title} down`}
                      disabled={i === form.sections.length - 1}
                      onClick={() => setSections((x) => moveSection(x, i, 1))}>
                      <ArrowIcon />
                    </button>
                    <button type="button" className="ghost sm" aria-label={`Remove ${title}`}
                      onClick={() => setSections((x) => removeSection(x, i))}>
                      <CloseIcon />
                    </button>
                  </span>
                </div>
                <Field label={`Note for ${title}`} labelHidden>
                  <TextArea rows={2} value={s.note} maxLength={3000}
                    placeholder="Note (optional)"
                    onChange={(e) => setSections((x) => setNote(x, i, e.target.value))} />
                </Field>
                {known?.reads_at && !known.reads_at.any_time && (
                  <Field label="Show its reliability at" optional={!!known.reads_at.t} help={readAtHint(known.reads_at, unitWords(known))}>
                    <QuantityInput label={`Time ${title} is shown at`} unit={unitWords(known)} min="0" chars={8} value={s.at ?? ""}
                      onChange={(v) => setSections((x) => setAt(x, i, v))} disabled={readOnly} />
                  </Field>
                )}
              </li>
            );
          })}
        </ol>
        {!readOnly && (
          <>
            <span className="field-label rc-add-label">Add an item</span>
            <ItemPicker items={items} sections={form.sections} full={full} disabled={!!busy}
              onAdd={(it) => setSections((x) => addSection(x, it))} onRename={onRename} />
          </>
        )}
      </div>

      {error && (
        <Callout tone="danger">
          {error.credits ? (
            <>{error.credits} <Link to="/billing">Top up credits</Link></>
          ) : error}
        </Callout>
      )}

      {reportId && !inTeam && (
        <p className="text-muted sm rc-hint">
          {savingText({ dirty, links, issues: current?.issues })}
        </p>
      )}
      {reportId && inTeam && (
        <p className="text-muted sm rc-hint">
          Public links are for Personal-workspace items for now, so a team report is read here in
          Reliafy by the team's members.
        </p>
      )}
      <div className="rc-foot">{footer}</div>
    </Card>
  );
}
