import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import RbdEditor, { SAMPLE_SUFFIX } from "../components/RbdEditor.jsx";
import { ShareButton } from "../components/ShareDialog.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import Chip from "../components/ui/Chip.jsx";
import { PageTitle } from "../components/usePageTitle.js";
import { safetyStarter } from "../rbdSafetyStarter.js";
import { clearDraft, draftKey, readDraft, writeDraft, importNotes } from "../rbdDraft.js";
import { RBDS_LABEL, RBDS_PATH } from "../navigation.js";
import { plainLoadError } from "../components/loadFailed.js";
import { useAskText, useConfirm } from "../components/ConfirmProvider.jsx";
import { changedText, renamePrompt } from "../confirm.js";
import { PYTHON_EXPORT_TIP, deleteRbd, downloadRbdPython } from "../api.js";
import DeleteMenuItem from "../components/DeleteMenuItem.jsx";
import DownloadPythonItem from "../components/model/DownloadPythonItem.jsx";
import { RBD_EVALUATE_AT_EVENT, RBD_PICTURE_EVENT } from "../rbdBuilderOps.js";
import { keptInIssues } from "../issuesHolding.js";
import { rbdDeleteConfirm, rbdItem } from "../rbdDelete.js";
import { SAVE_AS_NEW_HINT, lastEditedText } from "../rbdSaveState.js";

import { useWorkspace } from "../WorkspaceProvider.jsx";
import Card from "../components/ui/Card.jsx";
import Callout from "../components/ui/Callout.jsx";
import { NewCapNotice } from "../components/StorageCap.jsx";
import { useViewOnly } from "../components/ViewOnlyNote.jsx";
// Design › Systems › an RBD (/systems/b/:id, /systems/b for a new one): the page around the RBD
// editor. The editor itself (components/RbdEditor.jsx) is the one the Explorer's table area shows
// for a position's RBD, so a change to the builder is a change to both. This page adds what only
// a page has: its title and header (Share, Copy ID), the notes for an imported diagram, a starter
// or a model just added, the address following a save, and "Diagram not found".

export default function RbdBuilder() {
  const { id } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  // An imported diagram, or the safety function starter (#298), opens unsaved.
  const starterKind = id ? null : location.state?.starter || null;
  const starter = useMemo(() => (starterKind === "safety" ? safetyStarter() : null),
    // A fresh copy each time the starter is opened.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [starterKind, location.key]);
  const opened = id ? null : location.state?.imported || starter;
  // An unsaved starter or import keeps its edits in this tab over a reload (rbdDraft.js); a
  // reload keeps location.key, so the same entry finds them.
  const keepKey = opened ? draftKey(location.key) : null;
  const imported = useMemo(() => {
    const draft = readDraft(keepKey);
    return draft && opened ? { ...opened, graph: draft.graph, restored: true } : opened;
  }, [opened, keepKey]);
  const onDraft = useCallback((graph) => writeDraft(keepKey, graph), [keepKey]);
  const [notesHidden, setNotesHidden] = useState(false);
  // A model's "Add to an RBD" (#294): its block, added once; the route's
  // state is dropped so a reload doesn't add it again.
  const addModel = location.state?.addModel || null;
  const [added, setAdded] = useState(null); // { name, wired }
  const onModelAdded = useCallback((name, wired) => {
    setAdded({ name, wired });
    navigate(location.pathname, { replace: true, state: null });
  }, [navigate, location.pathname]);
  // Opened from a fault tree's "Open as RBD": what the conversion noted, shown once above the diagram.
  const [fromTree] = useState(() => (id ? location.state?.fromFaultTree || null : null));
  const [fromTreeHidden, setFromTreeHidden] = useState(false);
  const [meta, setMeta] = useState({});
  const notes = importNotes(imported, meta.repairable);
  const askText = useAskText();
  const [renameError, setRenameError] = useState(null);
  // Rename… (DES-J10): the same prompt as the RBDs list row's, on the page's own ⋯ menu.
  const onRename = async () => {
    const shown = (meta.name || "").replace(SAMPLE_SUFFIX, "");
    const name = changedText(await askText(renamePrompt({ kind: "diagram", name: shown })), shown);
    if (!name || !meta.rename) return;
    setRenameError(null);
    try {
      await meta.rename(name);
    } catch (err) {
      setRenameError(err.message);
    }
  };
  // Delete… (FLT-J02): the page's own ⋯ menu, as on the RBDs list row, so a diagram that isn't on the list
  // (a mission's RBD whose position was deleted, kept so an undo can bring it back) can still be deleted.
  // The confirm is the app's own dialog; once deleted, back to the RBDs list.
  const confirm = useConfirm();
  const [deleting, setDeleting] = useState(false);
  const onDelete = async () => {
    if (!meta.id || deleting) return;
    if (!(await confirm(rbdDeleteConfirm(meta, SAMPLE_SUFFIX, keptInIssues("rbds", meta.id))))) return;
    setRenameError(null);
    setDeleting(true);
    try {
      await deleteRbd(meta.id);
      navigate(RBDS_PATH, { replace: true });
    } catch (err) {
      setRenameError(err.message);
      setDeleting(false);
    }
  };
  // The Calculator's running time, which the script ranks importance at (as the editor's own ⋯ does).
  const evaluateAt = useRef(null);
  useEffect(() => {
    const onAt = (e) => { evaluateAt.current = e.detail ?? null; };
    window.addEventListener(RBD_EVALUATE_AT_EVENT, onAt);
    return () => window.removeEventListener(RBD_EVALUATE_AT_EVENT, onAt);
  }, []);
  // Share pressed on a diagram not saved yet: it's saved first, then the Share box opens by itself.
  const { workspace } = useWorkspace();
  const viewOnly = useViewOnly();
  const [shareOnSave, setShareOnSave] = useState(false);
  const [tab, setTab] = useState("builder");
  const [loadError, setLoadError] = useState(null); // { id, missing, message }
  const onLoadError = useCallback((err) => setLoadError({
    id, missing: err?.status === 404 || err?.status === 403, message: err?.message,
  }), [id]);
  // One Builder per diagram opened: a new route gets a fresh one, but the
  // route catching up with the Builder's own save (a new diagram's first
  // save, or Save as new) keeps it, so the canvas, its view and full screen
  // carry on as they were.
  const routeKey = id || (starter ? `starter-${location.key}` : `new${location.search}`);
  const keyRef = useRef({ route: routeKey, gen: 0, savedId: null });
  const keys = keyRef.current;
  if (keys.route !== routeKey) {
    if (!(id && id === keys.savedId)) keys.gen += 1;
    keys.route = routeKey;
    keys.savedId = null;
  }
  if (loadError && loadError.id === id) {
    return (
      <div className="app">
        <PageTitle name={loadError.missing ? "Diagram not found" : "Couldn't open this diagram"} />
        <PageHeader crumbs={[{ label: RBDS_LABEL, to: RBDS_PATH }]}
                    title={loadError.missing ? "Diagram not found" : "Couldn't open this diagram"} />
        <Card className="load-failed" role="alert">
          <p className="mt-0">
            {loadError.missing
              ? "There's no diagram at this address. It may have been deleted, or the link may be mistyped."
              : `Something stopped the diagram loading. ${plainLoadError(loadError)}`}
          </p>
          <p className="mb-0">
            <Link to={RBDS_PATH}>See your RBDs</Link> · <Link to="/systems/b">Start a new diagram</Link>
          </p>
          {!loadError.missing && (
            <button type="button" className="secondary load-failed-retry" onClick={() => setLoadError(null)}>Try again</button>
          )}
        </Card>
      </div>
    );
  }
  return (
    <div className={"app rbd-app" + (tab === "builder" ? "" : " rbd-app-scroll")}>
      <PageTitle name={(meta.name || "").replace(SAMPLE_SUFFIX, "")} />
      <PageHeader
        className="rbd-header"
        crumbs={[{ label: RBDS_LABEL, to: RBDS_PATH }]}
        title={(meta.name || "").replace(SAMPLE_SUFFIX, "") || (id ? "" : "Untitled RBD")}
        badges={SAMPLE_SUFFIX.test(meta.name || "") && <Chip>Sample</Chip>}
        id={meta.id || id}
        meta={meta.id ? lastEditedText(meta.edited?.at, meta.edited?.by) || null : null}
        actions={meta.id ? (
          <ShareButton key={meta.id} collection="rbds" artifactId={meta.id} name={meta.name || "Untitled RBD"} readOnly={meta.readOnly}
                       startOpen={shareOnSave} />
        ) : meta.saveToShare && workspace === "personal" && (
          <button type="button" className="secondary" onClick={meta.saveToShare}>Share</button>
        )}
        menu={meta.id && (
          <>
            {!meta.readOnly && <button type="button" className="ovm-item" onClick={onRename}>Rename…</button>}
            <DownloadPythonItem download={() => downloadRbdPython(meta.id, evaluateAt.current)} onError={setRenameError} title={PYTHON_EXPORT_TIP} />
            <button type="button" className="ovm-item"
                    onClick={() => window.dispatchEvent(new CustomEvent(RBD_PICTURE_EVENT, { detail: "png" }))}>Download picture (PNG)</button>
            {meta.saveAsNew && (
              <button type="button" className="ovm-item" onClick={meta.saveAsNew} disabled={!!viewOnly}>
                Save as new…
                <span className="ovm-why">{viewOnly || SAVE_AS_NEW_HINT}</span>
              </button>
            )}
            <DeleteMenuItem item={rbdItem(meta, SAMPLE_SUFFIX)} onDelete={onDelete} disabled={deleting} />
          </>
        )}
      />
      {renameError && <Callout tone="danger">{renameError}</Callout>}
      {!id && !meta.id && <NewCapNotice kind="rbds" can="draw one and calculate it here" sayLast />}
      {imported && !notesHidden && (
        <Card className="note rbd-import-note">
          {imported.starter ? (
            <p>
              <b>A starter safety function</b> — not saved yet.{" "}
              {imported.restored
                ? "Your edits are back from before the reload; they stay in this browser tab until you Save."
                : "Calculate it as it is, or rename the blocks and set each one’s λDU and proof test to your loop’s, then Save. Edits stay in this browser tab until you Save."}
              {" "}<button className="link" onClick={() => setNotesHidden(true)}>Dismiss</button>
            </p>
          ) : (
            <p>
              <b>Imported from {imported.source_format || "file"}</b> — not saved yet. Check the blocks, then Save to keep it.
              {imported.restored ? " Your edits are back from before the reload." : ""}
              {" "}<button className="link" onClick={() => setNotesHidden(true)}>Dismiss</button>
            </p>
          )}
          {notes.length > 0 && (
            <ul>
              {notes.map((w, i) => <li key={i}>{w}</li>)}
            </ul>
          )}
        </Card>
      )}
      {fromTree && !fromTreeHidden && (
        <Card className="note rbd-import-note">
          <p>
            <b>Made from the fault tree “{fromTree.tree}”</b> and saved. It doesn't follow later edits to the tree.
            {" "}<button className="link" onClick={() => setFromTreeHidden(true)}>Dismiss</button>
          </p>
          {fromTree.notes?.length > 0 && <ul>{fromTree.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>}
        </Card>
      )}
      {added && (
        <Card className="note rbd-import-note">
          <p>
            <b>“{added.name}” added as a block</b> — not saved yet.{" "}
            {added.wired
              ? "Calculate it as it is, or add the rest of the system, then Save."
              : "It sits below the others: wire it in where it belongs, then Save."}
            {" "}<button className="link" onClick={() => setAdded(null)}>Dismiss</button>
          </p>
        </Card>
      )}
      <RbdEditor
        key={`builder-${keys.gen}`}
        rbdId={id}
        imported={imported}
        onDraft={keepKey ? onDraft : null}
        onSaved={(savedId, { auto = false, share = false } = {}) => {
          clearDraft(keepKey);
          setShareOnSave(share);
          // Saved: the "added as a block — not saved yet" note no longer holds.
          setAdded(null);
          // An autosave keeps the diagram already at this address.
          if (auto) return;
          keyRef.current.savedId = savedId;
          navigate(`/systems/b/${savedId}`, { replace: true });
        }}
        onMeta={setMeta}
        onTab={setTab}
        addModel={addModel}
        onModelAdded={onModelAdded}
        onLoadError={onLoadError}
      />
    </div>
  );
}
