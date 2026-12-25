import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  deleteLibrary, getLibrary, listLibraries, listLibraryEntries, setLibraryVisibility,
} from "../api.js";
import PageHeader from "../components/ui/PageHeader.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import Field from "../components/ui/Field.jsx";
import { Checkbox, Radio, Select, TextInput } from "../components/ui/Controls.jsx";
import { SectionHeader, SectionToolbar, countText } from "../components/SectionPage.jsx";
import ProTag from "../components/ProTag.jsx";
import { LIBRARIES_PRO_TITLE, LIBRARIES_PRO_TEXT, LibrariesProNotice } from "../components/LibrariesPro.jsx";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import { LibraryFormDialog } from "../components/LibraryParts.jsx";
import NewDatasetModal from "../components/NewDatasetModal.jsx";
import useMenuDismiss from "../components/useMenuDismiss.js";
import { AddedToLibrary } from "../components/DatasetSplit.jsx";
import "../components/Datasets.css";
import { EntryList, LibraryAbout, LibraryCard, LibraryChips, useRobots } from "../components/LibraryEntries.jsx";
import { PageTitle } from "../components/usePageTitle.js";
import { LibrarySource } from "./LibraryPages.jsx";
import {
  LIBRARIES_PATH, VISIBILITY_WORDS, addWorkspaceId, countsText, groupLibraries, namedWorkspaces, libraryMatches, otherWorkspaceOf, libraryPath, sharingProblems, splitShared,
  visibilityBody,
} from "../libraries.js";
import "./LibraryPages.css";
import Loading from "../components/ui/Loading.jsx";
import Callout from "../components/ui/Callout.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Section from "../components/ui/Section.jsx";
import Fold from "../components/ui/Fold.jsx";
import Button from "../components/ui/Button.jsx";
import Chip from "../components/ui/Chip.jsx";
import Card, { CardHeader } from "../components/ui/Card.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";

// Libraries (Derryn, 13 Nov 2026): your own libraries of datasets and models (copies, kept as they
// were when added), shared with other workspaces by their IDs or published, beside the built-in
// handbooks. All libraries (/libraries), every entry of a kind (/libraries/data, /libraries/models)
// and one library (/libraries/:id; a handbook's page is LibraryPages.jsx's LibrarySource).

const HELP = { guide: "build-and-share-a-library" };
const CRUMBS = [{ label: "Libraries", to: LIBRARIES_PATH }];
const ELSEWHERE = "From your other workspaces";
const SECTIONS = [
  { key: "yours", title: "Yours" },
  { key: "elsewhere", title: ELSEWHERE },
  { key: "shared", title: "Shared with you" },
  { key: "public", title: "Public" },
];

// "Your workspace ID: X [Copy]": what someone gives a library's owner to have it shared with them.
function WorkspaceIdLine({ id, children }) {
  const [copied, setCopied] = useState(false);
  if (!id) return null;
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(id);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };
  return (
    <p className="libs-row libs-ws-line cluster text-muted sm">
      <span>Your workspace ID: <code>{id}</code></span>
      <button type="button" className="secondary sm" onClick={copy}>{copied ? "Copied" : "Copy"}</button>
      {children && <span>{children}</span>}
    </p>
  );
}

// /libraries: one card per library you can see, in three sections, with a search.
export default function LibrariesHome() {
  const here = useWorkspace();
  const [d, setD] = useState(null);
  const [error, setError] = useState(null);
  const [q, setQ] = useState("");
  const [making, setMaking] = useState(false);
  const navigate = useNavigate();
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setError(null);
    listLibraries().then((x) => live && setD(x), (e) => live && setError(e));
    return () => { live = false; };
  }, [attempt]);
  const groups = useMemo(() => {
    const g = groupLibraries((d?.libraries || []).filter((l) => libraryMatches(l, q)));
    return { ...g, ...splitShared(g.shared, here) };
  }, [d, q, here]);
  const shownCount = groups.yours.length + groups.elsewhere.length + groups.shared.length + groups.public.length;
  // Making a library is Pro (public libraries are free to use): without it New library… carries the
  // Pro tag and opens the upgrade prompt.
  const locked = d?.signed_in === true && d?.can_make === false;
  const newButton = <button type="button" onClick={() => setMaking(true)}>New library…{locked && <> <ProTag always /></>}</button>;
  const anyYours = (d?.libraries || []).some((l) => l.relation === "yours");
  return (
    <div className="app">
      <PageTitle name="All libraries" />
      <SectionHeader title="All libraries" help={HELP} primary={newButton}
                     purpose="Collections of data and models to keep, share with other workspaces or publish, and the built-in handbooks." />
      {error && <LoadFailed what="Couldn't load your libraries." error={error} onRetry={() => setAttempt((n) => n + 1)} />}
      {d === null && !error && <Loading card />}
      {d && (
        <>
          <SectionToolbar count={countText(shownCount, (d.libraries || []).length, ["library", "libraries"])}
                          search={{ value: q, onChange: setQ, placeholder: "Search the libraries…", label: "Search the libraries by name, purpose, source or citation" }} />
          {SECTIONS.map(({ key, title }) => {
            const cards = groups[key];
            if (key === "yours" && !anyYours && !q) {
              return (
                <Section key={key} id={`lib-${key}`} className="libs-section" headingLevel={2} title={title}>
                  <EmptyState title={locked ? LIBRARIES_PRO_TITLE : "No libraries of your own yet"}
                              body={locked ? LIBRARIES_PRO_TEXT
                                : "A library keeps copies of your datasets and models together, to share with your team or publish."}
                              action={newButton} help={HELP} />
                </Section>
              );
            }
            if (!cards.length) return null;
            const list = (
              <div className="lib-sources">
                {cards.map((l) => <LibraryCard key={l.id} lib={l} to={l.url || libraryPath(l.id)} from={otherWorkspaceOf(l.made_in, here)} />)}
              </div>
            );
            // On a team's page they're folded: one client's names don't stand on another's screen.
            if (key === "elsewhere" && here.activeTeam) {
              return (
                <Fold key={key} id={`lib-${key}`} className="libs-section" title={title}
                      summary={`${cards.length === 1 ? "1 library" : `${cards.length} libraries`}. Others in ${here.activeTeam.name} see one only if it's shared with them.`}>
                  {list}
                </Fold>
              );
            }
            return (
              <Section key={key} id={`lib-${key}`} className="libs-section" headingLevel={2} title={title}>
                {list}
              </Section>
            );
          })}
          <WorkspaceIdLine id={d.workspace_id}>Give it to a library’s owner to have it shared with you.</WorkspaceIdLine>
          {q && !shownCount && (
            <EmptyState inline>No library matches “{q}”.</EmptyState>
          )}
        </>
      )}
      {making && (
        <LibraryFormDialog onClose={() => setMaking(false)}
                           onDone={(lib) => { setMaking(false); navigate(libraryPath(lib.id)); }} />
      )}
    </div>
  );
}

// /libraries/data and /libraries/models: every entry of that kind in any library you can see.
export function LibraryEntriesPage({ type }) {
  const [d, setD] = useState(null);
  const [error, setError] = useState(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setD(null);
    setError(null);
    listLibraryEntries(type).then((x) => live && setD(x), (e) => live && setError(e));
    return () => { live = false; };
  }, [type, attempt]);
  const isModel = type === "model";
  const title = isModel ? "Models" : "Data";
  const here = useWorkspace();
  // On a team's page the entries of your other workspaces' libraries are folded, as All libraries has them:
  // one client's names and figures don't stand on another's screen.
  const { elsewhere, shared: entries } = useMemo(() => (here.activeTeam
    ? splitShared(d?.entries || [], here, (e) => e.library?.made_in) : { elsewhere: [], shared: d?.entries || [] }), [d, here]);
  const where = elsewhere.length ? "this workspace’s libraries" : "any library you can see";
  const kind = elsewhere.length === 1 ? (isModel ? "model" : "dataset") : (isModel ? "models" : "datasets");
  return (
    <div className="app">
      <PageTitle name={`${title} in libraries`} />
      <SectionHeader section="libraries" title={title} help={HELP}
                     purpose={isModel
                       ? "Every model in the libraries you can see: yours, shared with you and public."
                       : "Every dataset in the libraries you can see: yours, shared with you and public."} />
      {error && <LoadFailed what={`Couldn't load the ${isModel ? "models" : "data"} in your libraries.`} error={error}
                            onRetry={() => setAttempt((n) => n + 1)} />}
      <Card as="section">
        {isModel && d?.builtin?.length > 0 && (
          <p className="lib-builtin-links">
            Plus the published handbooks’ rates:{" "}
            {d.builtin.map((b, i) => (
              <span key={b.id}>{i > 0 && " · "}<Link to={b.url || libraryPath(b.id)}>{b.name}</Link></span>
            ))}
          </p>
        )}
        {d === null && !error ? <Loading /> : d && (
          <EntryList entries={entries} showLibrary showKind={false}
                     emptyText={isModel
                       ? `No models in ${where} yet. Add one with Add to library… in a model’s ⋯ menu.`
                       : `No data in ${where} yet. Add one with Add to library… on a dataset’s own page.`} />
        )}
      </Card>
      {elsewhere.length > 0 && (
        <Fold id="lib-elsewhere" className="libs-section" title={ELSEWHERE}
              summary={`${elsewhere.length} ${kind}. Others in ${here.activeTeam.name} see one only if its library is shared with them.`}>
          <Card as="section"><EntryList entries={elsewhere} showLibrary showKind={false} /></Card>
        </Fold>
      )}
    </div>
  );
}

// The owner's Sharing panel, in the page: Private, Shared with workspaces (their IDs), or Public
// (a licence, a citation and the right to publish).
function SharingPanel({ lib, onSaved, onClose }) {
  const { teams } = useWorkspace();
  const [meta, setMeta] = useState(null);
  const [visibility, setVisibility] = useState(lib.visibility || "private");
  const [workspaces, setWorkspaces] = useState(lib.shared_with || []);
  const [adding, setAdding] = useState("");
  const [licence, setLicence] = useState(lib.licence?.id || "");
  const [source, setSource] = useState(lib.source || "");
  const [citation, setCitation] = useState(lib.citation || "");
  const [rights, setRights] = useState(!!lib.rights_confirmed);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  const [tried, setTried] = useState(false);
  useEffect(() => {
    let live = true;
    listLibraries().then((x) => live && setMeta(x), () => live && setMeta({ licences: [], workspace_id: null }));
    return () => { live = false; };
  }, []);
  const state = { visibility, workspaces, licence, source, citation, rights };
  const problems = sharingProblems(state);
  const add = () => { setWorkspaces((w) => addWorkspaceId(w, adding)); setAdding(""); };
  const named = namedWorkspaces(workspaces, teams);
  const save = async () => {
    setTried(true);
    if (problems.length) return;
    setBusy(true);
    setFailed(null);
    try {
      onSaved(await setLibraryVisibility(lib.id, visibilityBody(state)));
    } catch (e) {
      setFailed(e.message);
    } finally {
      setBusy(false);
    }
  };
  const choice = (value, label, words) => (
    <Radio className="lib-share-choice" name="lib-visibility" value={value} checked={visibility === value} onChange={() => setVisibility(value)}
           label={<><strong>{label}</strong><br /><span className="text-muted sm">{words}</span></>} />
  );
  return (
    <Card as="section" className="lib-share stack" aria-labelledby="lib-share-h">
      <CardHeader id="lib-share-h" title="Sharing" />
      <fieldset>
        <legend className="sr-only">Who can see this library</legend>
        {choice("private", "Private", VISIBILITY_WORDS.private)}
        {choice("workspaces", "Shared with workspaces", VISIBILITY_WORDS.workspaces)}
        {choice("public", "Public", VISIBILITY_WORDS.public)}
      </fieldset>
      {visibility === "workspaces" && <WorkspaceIdLine id={meta?.workspace_id}>Others find theirs on their All libraries page.</WorkspaceIdLine>}
      {visibility === "workspaces" && (
        <div className="lib-share stack">
          {named.teams.length > 0 && (
            <div className="libs-row cluster">
              <span>Your teams:</span>
              {named.teams.map((t) => (
                <Button key={t.id} variant="secondary" size="sm" onClick={() => setWorkspaces((w) => addWorkspaceId(w, t.id))}>Add {t.name}</Button>
              ))}
            </div>
          )}
          <p className="lib-preview-note">Ask any other workspace for its ID: it shows on their All libraries page.</p>
          <div className="libs-row cluster">
            <TextInput value={adding} onChange={(e) => setAdding(e.target.value)} placeholder="A workspace ID" aria-label="Workspace ID to add"
                       onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }} />
            <button type="button" className="secondary" onClick={add} disabled={!adding.trim()}>Add</button>
          </div>
          {workspaces.length > 0 ? (
            <ul className="lib-ws" aria-label="Shared with">
              {named.shared.map(({ id: w, name }) => (
                <li key={w}>
                  {name ? <span>{name}</span> : <code>{w}</code>}
                  <button type="button" className="ghost sm" title="Remove" aria-label={`Remove ${name || w}`} onClick={() => setWorkspaces((xs) => xs.filter((x) => x !== w))}>×</button>
                </li>
              ))}
            </ul>
          ) : <EmptyState inline>No workspaces yet.</EmptyState>}
        </div>
      )}
      {visibility === "public" && (
        <div className="lib-share stack">
          <p className="lib-preview-note">Only public-domain, open or CC BY data may be published, each cited.</p>
          <Field label="Licence">
            <Select value={licence} onChange={(e) => setLicence(e.target.value)}>
              <option value="">Choose a licence</option>
              {(meta?.licences || []).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
            </Select>
          </Field>
          <Field label="Source" optional help="Where the data comes from, e.g. a site, a test programme or a report.">
            <TextInput value={source} onChange={(e) => setSource(e.target.value)} maxLength={300} />
          </Field>
          <Field label="Citation" help="How people should cite it.">
            <TextInput value={citation} onChange={(e) => setCitation(e.target.value)} maxLength={1000} />
          </Field>
          <Checkbox className="lib-share-choice" checked={rights} onChange={(e) => setRights(e.target.checked)}
                    label="I have the right to publish this" />
        </div>
      )}
      {tried && problems.length > 0 && <ul className="field-error" role="alert">{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
      {failed && <p className="field-error" role="alert">{failed}</p>}
      <div className="libs-row cluster">
        <button type="button" onClick={save} disabled={busy} aria-busy={busy || undefined}>{busy ? "Saving…" : "Save"}</button>
        <button type="button" className="secondary" onClick={onClose} disabled={busy}>Close</button>
      </div>
    </Card>
  );
}

// /libraries/:id: one library. A built-in handbook shows its records (LibrarySource); any other
// shows what it is, its entries, and the owner's Edit…, Sharing… and Delete….
// The owner's Add…: upload data straight into the library (New dataset, this library chosen), or the
// way to add something already saved.
function AddMenu({ onUpload, onOpen }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  const close = useCallback(() => setOpen(false), []);
  useMenuDismiss(open, close, ref);
  return (
    <div className="lib-add" ref={ref}>
      <button type="button" aria-haspopup="menu" aria-expanded={open} onClick={() => { onOpen?.(); setOpen((o) => !o); }}>
        Add…
      </button>
      {open && (
        <div className="ds-menu" role="menu">
          <button type="button" role="menuitem" className="plain" onClick={() => { setOpen(false); onUpload(); }}>Upload data…</button>
          <div className="ds-menu-sep" />
          <div className="ds-menu-h text-muted xs">Already saved? Open the dataset or model and choose Add to library…</div>
          <Link role="menuitem" className="lib-add-link" to="/data" onClick={close}>Your data</Link>
          <Link role="menuitem" className="lib-add-link" to="/models" onClick={close}>Your models</Link>
        </div>
      )}
    </div>
  );
}

export function LibraryPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const confirm = useConfirm();
  const [lib, setLib] = useState(null);
  const [error, setError] = useState(null);
  const [missing, setMissing] = useState(false);
  const [editing, setEditing] = useState(false);
  const [sharing, setSharing] = useState(false);
  // Upload data…: New dataset over the page, this library chosen; then the page shows the new entries.
  const [uploading, setUploading] = useState(false);
  // "Added all 3 to …" after an upload: shown until the next thing the user does here. Cleared on
  // click, not pointer-down: clearing on the press moved the list up under the pointer, so the
  // first click on an entry missed it.
  const [added, setAdded] = useState(null);
  const clearAdded = () => setAdded(null);
  const [tick, setTick] = useState(0);
  const [loadError, setLoadError] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const uploaded = (library) => {
    setUploading(false);
    if (library) setAdded(library);
    setTick((t) => t + 1);
  };
  useEffect(() => {
    let live = true;
    if (tick) {
      getLibrary(id).then((x) => live && setLib(x), () => {});
      return () => { live = false; };
    }
    setLib(null);
    setError(null);
    setLoadError(null);
    setMissing(false);
    getLibrary(id).then((x) => live && setLib(x), (e) => {
      if (!live) return;
      if (e.status === 404) setMissing(true); else setLoadError(e);
    });
    return () => { live = false; };
  }, [id, tick, attempt]);
  const here = useWorkspace();
  useEffect(() => setAdded(null), [id]);
  useEffect(() => {
    if (!added) return undefined;
    const next = (e) => { if (!e.target.closest?.(".ds-added-lib")) setAdded(null); };
    document.addEventListener("click", next);
    return () => document.removeEventListener("click", next);
  }, [added]);
  useRobots(!!lib?.indexable);
  const from = otherWorkspaceOf(lib?.made_in, here);
  if (lib?.builtin) return <LibrarySource sourceId={lib.id} />;
  if (missing) {
    return (
      <div className="app">
        <PageHeader crumbs={CRUMBS} title="Library not found" />
        <Card role="alert">
          <p className="mt-0">We couldn’t find this library. It may have been deleted or made private, or the link may be mistyped.</p>
          <p className="mb-0"><Link to={LIBRARIES_PATH}>All libraries</Link></p>
        </Card>
      </div>
    );
  }
  const canEdit = !!lib?.can_edit;
  const onDelete = async () => {
    const n = lib.counts?.total || 0;
    const ok = await confirm({
      title: `Delete ${lib.name}?`,
      body: `${n === 1 ? "Its 1 entry goes" : `Its ${n} entries go`} with it. The datasets and models in your workspace stay, and so do copies others made.`,
      confirmLabel: "Delete the library", destructive: true,
    });
    if (!ok) return;
    try {
      await deleteLibrary(lib.id);
      navigate(LIBRARIES_PATH);
    } catch (e) {
      setError(e.message);
    }
  };
  // Without Pro the owner can still take back what they shared.
  const makePrivate = async () => {
    try {
      const x = await setLibraryVisibility(lib.id, { visibility: "private" });
      setLib((l) => ({ ...l, ...x, entries: x.entries || l.entries }));
    } catch (e) {
      setError(e.message);
    }
  };
  const setEntries = (fn) => setLib((l) => {
    const entries = fn(l.entries || []);
    const data = entries.filter((e) => e.type === "data").length;
    return { ...l, entries, counts: { data, model: entries.length - data, total: entries.length } };
  });
  return (
    <div className="app">
      <PageTitle name={lib?.name} />
      <PageHeader crumbs={CRUMBS} title={lib?.name || "Library"} badges={<><LibraryChips lib={lib} />{from && <Chip>In {from}</Chip>}</>}
                  meta={lib && [lib.description, countsText(lib)].filter(Boolean).join(" · ")}
                  primary={canEdit && <AddMenu onOpen={clearAdded} onUpload={() => setUploading(true)} />}
                  actions={lib && (
                    <>
                      {canEdit && lib.visibility === "public" && (
                        <Link className="lib-signin" to={`${libraryPath(lib.id)}?as=public`}>Preview as public</Link>
                      )}
                      {canEdit && <button type="button" className="secondary" onClick={() => { clearAdded(); setEditing(true); }}>Edit…</button>}
                      {lib.pro_needed && lib.visibility !== "private" && (
                        <button type="button" className="secondary" onClick={makePrivate}>Make private</button>
                      )}
                      {canEdit && (
                        <button type="button" className="secondary" onClick={() => { clearAdded(); setSharing((s) => !s); }}
                                aria-expanded={sharing}>Sharing…</button>
                      )}
                    </>
                  )}
                  menu={(canEdit || lib?.can_delete) && <button type="button" className="ovm-item danger" onClick={onDelete}>Delete…</button>}
                  id={lib?.id} />
      {error && <Callout tone="danger">{error}</Callout>}
      {!lib && loadError && <LoadFailed what="Couldn't open this library." error={loadError} to="/libraries" label="See all libraries"
                                        onRetry={() => setAttempt((n) => n + 1)} />}
      {!lib && !error && !loadError && <Loading card />}
      {lib && (
        <>
          {sharing && canEdit && (
            <SharingPanel lib={lib} onClose={() => setSharing(false)}
                          onSaved={(x) => { setLib((l) => ({ ...l, ...x, entries: x.entries || l.entries })); setSharing(false); }} />
          )}
          {added && <AddedToLibrary library={added} />}
          {lib.pro_needed && (
            <LibrariesProNotice>
              This library stays yours to read, copy from, make private or delete. Adding to it, editing and sharing it
              need Pro.
            </LibrariesProNotice>
          )}
          <LibraryAbout lib={lib} />
          <Card as="section" aria-labelledby="lib-entries-h">
            <CardHeader id="lib-entries-h" title="Entries" />
            {canEdit && !(lib.entries || []).length ? (
              <EmptyState inline>
                Nothing in this library yet. Choose <strong>Add…</strong> › <strong>Upload data…</strong>, or open a{" "}
                <Link to="/data">dataset</Link> or a <Link to="/models">model</Link> and choose <strong>Add to library…</strong>
                there. The library keeps a copy as it is then.
              </EmptyState>
            ) : (
              <EntryList libraryId={lib.id} entries={lib.entries || []} canEdit={canEdit}
                         onChanged={(entry) => entry && setEntries((xs) => xs.map((e) => (e.id === entry.id ? { ...e, ...entry } : e)))}
                         onRemoved={(entryId) => setEntries((xs) => xs.filter((e) => e.id !== entryId))} />
            )}
          </Card>
        </>
      )}
      {uploading && lib && (
        <NewDatasetModal title={`Upload data to ${lib.name}`} libraryChoice libraryId={lib.id} withMeasurements={false}
                         onClose={() => setUploading(false)}
                         onCreated={(ds) => uploaded(ds.library || null)}
                         onSplit={(out) => uploaded(out?.library || null)} />
      )}
      {editing && lib && (
        <LibraryFormDialog library={lib} onClose={() => setEditing(false)}
                           onDone={(x) => { setEditing(false); setLib((l) => ({ ...l, ...x, entries: x.entries || l.entries })); }} />
      )}
    </div>
  );
}
