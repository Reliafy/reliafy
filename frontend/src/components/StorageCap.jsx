import { forwardRef, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { getBilling, getWorkspace } from "../api.js";
import { useAppConfig } from "../ConfigProvider.jsx";
import Callout, { InlineError } from "./ui/Callout.jsx";
import ProPrompt, { ProLink } from "./ui/ProPrompt.jsx";
import Button from "./ui/Button.jsx";
import Modal from "./Modal.jsx";
import { isRetryable, plainLoadError } from "./loadFailed.js";
import { viewOnlyReason } from "../treeRowMenu.js";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import { CAPPED_KINDS, capPhrase, capReason, deleteCount, errorText, isCapRefusal, lastPlaceNote, overCapText, storageCapReached } from "../plan.js";

// The Free plan's places for ``kind``: ``hit`` ({used, cap}) when they're all taken, and ``last``, the
// words to say before the save that takes the last one (LastPlaceNote). Both null on Pro,
// self-hosted, not read yet, or in a team's workspace, which has no limits. What was last read is what
// a dialog opens on, so one opened at the limit never shows its form first; ``known`` stays false until
// it's read again, for a page that takes a place without being asked to. In a team this person can only view
// there's no place either: ``hit`` is {viewOnly: why}, so whatever greys a save at the limit greys it
// here too, with that reason (capReason).
const NO_LIMIT = { hit: null, last: null, known: false };
const placesIn = (billing, kind) => (billing
  ? { hit: storageCapReached(billing, kind), last: lastPlaceNote(billing, kind), known: false } : NO_LIMIT);
let lastRead = null;
export function usePlaces(kind, refreshKey = 0) {
  const config = useAppConfig();
  const [places, setPlaces] = useState(() => (config.billing && getWorkspace() === "personal" ? placesIn(lastRead, kind) : NO_LIMIT));
  const viewOnly = viewOnlyReason(useWorkspace()?.activeTeam);
  useEffect(() => {
    if (!config.loaded) return undefined;
    if (!config.billing || getWorkspace() !== "personal") {
      setPlaces({ ...NO_LIMIT, known: true });
      return undefined;
    }
    let alive = true;
    let full = false;
    const read = () => getBilling().then((b) => {
      if (!alive) return;
      lastRead = b;
      const now = placesIn(b, kind);
      full = !!now.hit;
      setPlaces({ ...now, known: true });
    }).catch(() => {});
    read();
    // Back from another tab with Pro taken, or one deleted: a greyed Save comes back by itself.
    const again = () => { if (full) read(); };
    window.addEventListener("focus", again);
    return () => { alive = false; window.removeEventListener("focus", again); };
  }, [config.loaded, config.billing, kind, refreshKey]);
  return useMemo(() => (viewOnly ? { hit: { viewOnly }, last: null, known: true } : places), [viewOnly, places]);
}

// {used, cap} when the plan's storage limit for ``kind`` is used up, else null.
export const useCapReached = (kind, refreshKey = 0) => usePlaces(kind, refreshKey).hit;

// The asset tree's limit in a form that adds a line: ``hit`` for its TreeCapNotice, and ``why`` its
// submit is greyed (null with room).
export function useTreeFull() {
  const hit = useCapReached("tree_lines");
  return { hit, why: capReason("tree_lines", hit) || null };
}

// The asset tree's limit, where a line would be added (a position, an item to fit, a location): said
// before the form is filled in, not after. ``hit``: useCapReached("tree_lines"), when the caller has
// it (to grey its button); else it's read here.
export function TreeCapNotice({ hit = undefined, refreshKey = 0 }) {
  if (hit?.viewOnly) return <Callout tone="info" role="status">{hit.viewOnly} Nothing can be added to the asset tree here.</Callout>;
  return hit === undefined ? <ReadTreeCap refreshKey={refreshKey} /> : hit ? (
    <ProPrompt>
      The Free plan keeps {hit.cap} lines in the asset tree (positions, items and locations together), and you have{" "}
      {hit.used}. Pro has no limit on them, or delete {deleteCount(hit)} you no longer need to add another.
    </ProPrompt>
  ) : null;
}
// The same limit on every page of the tree, where the box would outweigh the page: one muted line
// in place of its add rows. The box stays in the forms.
export function TreeFullLine({ hit }) {
  return (
    <p className="text-muted sm m-0">
      The Free plan&rsquo;s {hit.cap} tree lines are all in use, so nothing can be added. Delete {deleteCount(hit)} you no longer need, or{" "}
      <ProLink>see what Pro adds</ProLink>.
    </p>
  );
}
function ReadTreeCap({ refreshKey }) {
  return <TreeCapNotice hit={useCapReached("tree_lines", refreshKey)} />;
}

// A list page's note when the Free plan's storage limit for ``kind`` is used
// up: what the limit is, that Pro removes it, and the Pro link (ProPrompt). ``one`` and
// ``many`` name the item ("saved reliability prediction"). ``rows``: the list,
// which re-reads the count when it changes (a delete); the samples among them are said not to
// count only when there are some. ``children(hit)``: what to do about it here, in place of the usual
// "Pro has unlimited…, or delete one". Shows nothing on Pro or self-hosted.
export function StorageCapNotice({ kind, one, many, rows = null, children = null }) {
  const hit = useCapReached(kind, rows);
  if (!hit || hit.viewOnly) return null;
  return (
    <ProPrompt>
      You've reached the free-plan limit of {hit.cap} {hit.cap === 1 ? one : many}.{" "}
      {children ? children(hit) : <>
        Pro has unlimited {many.replace(/^saved /, "")}, or {overCapText(hit)}.{rows?.some((r) => r.is_sample) && " Shared samples don't count."}
      </>}
    </ProPrompt>
  );
}

// Where something new is started (New model, New diagram, New forecast): the limit said before the
// work, not at the save. ``can``: what still works without saving ("fit one and see its results
// here"); left out where saving is the whole of it. ``hit``: useCapReached, when the caller has it (a
// dialog that greys its submit with capReason). ``sayLast``: with one place left, that this takes it.
export function NewCapNotice({ kind, can = null, hit = undefined, sayLast = false }) {
  return hit === undefined ? <ReadNewCap kind={kind} can={can} sayLast={sayLast} /> : <NewCapText kind={kind} can={can} hit={hit} />;
}
function ReadNewCap({ kind, can, sayLast }) {
  const { hit, last } = usePlaces(kind);
  return <NewCapText kind={kind} can={can} hit={hit} last={sayLast ? last : null} />;
}
function NewCapText({ kind, can, hit, last = null }) {
  // The same moment in a team's workspace this person can only view (no limits there, but no saves). Only a
  // team's: after someone's own plan ends these are still saved, within the Free plan's limits (Maintenance's
  // own reason, useViewOnly in MaintenanceDoor.jsx, would say they aren't).
  const viewOnly = viewOnlyReason(useWorkspace().activeTeam);
  if (viewOnly) {
    return (
      <Callout tone="info" role="status">
        {viewOnly} A new one can't be saved here{can ? `, but you can ${can}` : ""}. To keep one, switch to your personal workspace first.
      </Callout>
    );
  }
  if (!hit) return last && <p className="text-muted sm mt-0">{last}</p>;
  return (
    <ProPrompt>
      You've reached the free-plan limit of {capPhrase(kind, { [kind]: hit.cap })}, so a new one can't be saved.{" "}
      {can && `You can still ${can}. `}
      Pro has unlimited {CAPPED_KINDS.find(([k]) => k === kind)[3]}, or {overCapText(hit)}.
    </ProPrompt>
  );
}

// The Free plan's last place, said before it's taken (``last``: usePlaces): first in the dialog that
// saves, where the limit's own notice goes, or above a page's Save. No Pro mark: it's about a save that works.
export function LastPlaceNote({ last, className = "" }) {
  return last ? <ProPrompt role={null} mark={false} className={className}>{last}</ProPrompt> : null;
}

// A dialog for something new when there's no place for it: the limit and the ways on, in place of a
// form that can't be sent. ``children``: its notice (NewCapNotice, UploadCapNotice). ``list``
// ({to, label}): where one can be deleted, when that isn't the page behind. ``actions``: what still works
// (a download). ``closeLabel``: what closing goes back to ("Keep working").
export function CapDialog({ title, onClose, children, list = null, actions = null, closeLabel = "Close" }) {
  return (
    <Modal title={title} className="modal-sm" onClose={onClose}
           footer={<div className="row">{actions}<Button variant="secondary" onClick={onClose}>{closeLabel}</Button></div>}>
      {children}
      {list && <p className="m-0"><Link to={list.to} data-new-tab="">{list.label}</Link></p>}
    </Modal>
  );
}

// The same limit where a file or pasted values are about to be saved as a dataset (a fit's source
// step, the New dataset dialog): said before a file is picked and its columns are set, not after.
// ``fit``: on a fit's page, where a saved dataset still works. ``onNavigate``: closes the dialog it's
// in, which may be over that very list.
export function UploadCapNotice({ fit = false, onNavigate = null }) {
  const viewOnly = viewOnlyReason(useWorkspace().activeTeam);
  if (viewOnly) {
    return (
      <Callout tone="info" role="status">
        {viewOnly} {fit ? "A file or pasted values are saved as a dataset first, so a new one can't be added here. "
          + "You can still fit a dataset under Saved data." : "A new dataset can't be added here. Switch to your personal workspace first."}
      </Callout>
    );
  }
  return (
    <StorageCapNotice kind="datasets" one="saved dataset" many="saved datasets">
      {(hit) => <>
        {fit && "A file or pasted values are saved as a dataset first, so a new one can't be added now. You can still fit "
          + "a dataset under Saved data. "}
        To add a new one, delete {deleteCount(hit)} you no longer need in{" "}
        <Link to="/data" data-new-tab="" onClick={onNavigate || undefined}>your datasets</Link>, or see Pro, which has no limit on them.
      </>}
    </StorageCapNotice>
  );
}

// A refused save past the cap (the server's 402 ``code: "cap"``): its message
// as a ProPrompt (role="alert"). Anything else renders nothing. ``className``
// is for layout; a ``ref`` reaches the box (to scroll it into view).
export const CapRefusal = forwardRef(function CapRefusal({ error, className = "" }, ref) {
  if (!isCapRefusal(error)) return null;
  return <ProPrompt ref={ref} role="alert" className={className}>{error.message}</ProPrompt>;
});

// A page's or dialog's error that turns a refused save past the cap into the
// upgrade card (CapRefusal) and shows anything else as a danger Callout, or as
// one line of InlineError with ``inline`` (beside the button that failed).
// ``error`` is an Error (keep the object: its ``code`` says which) or a
// string; ``className`` and ``style`` are for layout only. ``onRetry`` (a fit, a run): when the
// request never got an answer or the server failed ("Failed to fetch", a 500), the plain words
// plainLoadError gives and a Try again button that runs it again (greyed while ``busy``); a refusal
// the server wrote for people is shown as it is, with no Try again (SWR-J08).
export function ErrorNotice({ error, inline = false, className = "", style, onRetry = null, busy = false }) {
  const refusal = useRef(null);
  // A long page scrolls: a refused save that showed below the fold looked like a dead button.
  useEffect(() => { if (isCapRefusal(error)) refusal.current?.scrollIntoView?.({ block: "nearest" }); }, [error]);
  if (!error) return null;
  if (isCapRefusal(error)) return <CapRefusal ref={refusal} error={error} />;
  if (onRetry && isRetryable(error)) {
    return (
      <Callout tone="danger" className={className} style={style}
               actions={<Button variant="secondary" onClick={onRetry} disabled={busy}>Try again</Button>}>
        {plainLoadError(error)}
      </Callout>
    );
  }
  if (inline) return <InlineError className={className} style={style}>{errorText(error)}</InlineError>;
  return <Callout tone="danger" className={className} style={style}>{errorText(error)}</Callout>;
}
