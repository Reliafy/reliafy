import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import {
  createMaintenancePhotoLink,
  getMaintenanceOverview,
  getMaintenanceTree,
  getMaintenancePhotoBlob,
  linkMaintenancePhoto,
  listMaintenanceItems,
  listMaintenanceLocations,
  listMaintenanceWorkOrders,
  moveMaintenancePhoto,
  removeMaintenancePhoto,
  setMaintenanceCoordinates,
  unlinkMaintenancePhoto,
  uploadMaintenancePhoto,
} from "../api.js";
import {
  PLACE_KINDS, alsoOnText, assetLists, inAsset, photoLabel, photoStep, placeKindWord, placeOptions, placePath, suggestions,
} from "../maintenancePhotoPlaces.js";
import Modal from "./Modal.jsx";
import { Field, flatten, fmtDate } from "./MaintenanceParts.jsx";
import FormModal from "./ui/FormModal.jsx";
import { useConfirm } from "./ConfirmProvider.jsx";
import { EXPLORER_PATH } from "../navigation.js";
import { Checkbox, Radio, Select, TextInput } from "./ui/Controls.jsx";
import Panel from "./Panel.jsx";

import { formatDecimals } from "../format.js";
import Callout from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import { useViewOnly } from "./MaintenanceDoor.jsx";
// What the picker can choose from, loaded once per kind when it's first asked for.
const LOADERS = {
  Position: () => getMaintenanceOverview().then((d) => ({ positions: flatten(d.tree) })),
  Location: () => listMaintenanceLocations().then((d) => ({ locations: d.locations || [] })),
  Item: () => listMaintenanceItems().then((d) => ({ items: d.items || [] })),
  WorkOrder: () => listMaintenanceWorkOrders().then((d) => ({ workOrders: d.work_orders || [] })),
};

// The same, inside one asset (the Explorer opened on it): nothing of another asset is offered
// unless "Any asset" is ticked.
function assetLoader(kind, within) {
  const tree = getMaintenanceTree({ within }).then(assetLists);
  if (kind === "WorkOrder") {
    return Promise.all([tree, listMaintenanceWorkOrders()])
      .then(([a, d]) => ({ workOrders: (d.work_orders || []).filter((w) => inAsset(w, a.ids)) }));
  }
  return tree.then((a) => ({ positions: a.positions, locations: a.locations, items: a.items }));
}

// "Link or move" a photo: show it on another position, location, item or work
// order too, or move it there (off this one). Suggestions first: what this page
// is related to (a work order's position and location, say).
function PhotoPlaceModal({ photo, here, hereLabel, related, onClose, onDone }) {
  // In the Explorer opened on one asset (?root=), the choices are that asset's.
  const { pathname, search } = useLocation();
  const within = pathname === EXPLORER_PATH ? new URLSearchParams(search).get("root") : null;
  const [anyAsset, setAnyAsset] = useState(false);
  const scope = within && !anyAsset ? within : null;
  const hints = suggestions(related, here.id, photo.also_on);
  const [mode, setMode] = useState("link");
  const [kind, setKind] = useState(hints[0]?.kind || "Position");
  const [to, setTo] = useState(hints[0]?.id || "");
  const [lists, setLists] = useState({});
  const [loading, setLoading] = useState(false);

  const listKey = `${kind}:${scope || ""}`;
  useEffect(() => {
    if (lists[listKey] !== undefined) return;
    let alive = true;
    setLoading(true);
    (scope ? assetLoader(kind, scope) : LOADERS[kind]())
      .then((d) => alive && setLists((l) => ({ ...l, [listKey]: d })))
      .catch(() => alive && setLists((l) => ({ ...l, [listKey]: {} })))
      .finally(() => alive && setLoading(false));
    return () => { alive = false; };
  }, [kind, scope, listKey, lists]);

  const options = placeOptions(kind, lists[listKey]).filter((o) => o.id !== here.id);
  const word = placeKindWord(kind);
  const submit = async () => {
    onDone(mode === "move" ? await moveMaintenancePhoto(photo.id, to, here.id)
      : await linkMaintenancePhoto(photo.id, to));
  };
  return (
    <FormModal title="Link or move this photo" submitLabel={mode === "move" ? "Move" : "Link"} canSubmit={!!to}
               missing={to ? null : mode === "move" ? "Choose where to move it." : "Choose where else to show it."} onClose={onClose} onSubmit={submit}>
      <div className="stack gap-1-5" role="radiogroup" aria-label="Link or move">
        <Radio name="photo-place-mode" checked={mode === "link"} onChange={() => setMode("link")}
               label={<>Also show it there <span className="text-muted">(it stays here too)</span></>} />
        <Radio name="photo-place-mode" checked={mode === "move"} onChange={() => setMode("move")}
               label={<>Move it there <span className="text-muted">(off {hereLabel})</span></>} />
      </div>
      {hints.length > 0 && (
        <div>
          <span className="text-muted">Suggested</span>
          <div className="maint-place-hints cluster items-stretch gap-1-5">
            {hints.map((h) => (
              <button key={h.id} type="button" className={to === h.id ? "" : "secondary"}
                      onClick={() => { setKind(h.kind); setTo(h.id); }}>
                {h.name} <span className="maint-place-kind">· {placeKindWord(h.kind)}</span>
              </button>
            ))}
          </div>
        </div>
      )}
      <Field label="Kind">
        <Select value={kind} onChange={(e) => { setKind(e.target.value); setTo(""); }}>
          {PLACE_KINDS.map((k) => <option key={k} value={k}>{placeKindWord(k).replace(/^./, (c) => c.toUpperCase())}</option>)}
        </Select>
      </Field>
      <Field label={word.replace(/^./, (c) => c.toUpperCase())}>
        <Select value={to} onChange={(e) => setTo(e.target.value)} aria-label={`Which ${word}`}>
          <option value="">{loading ? "Loading…" : options.length ? "Choose…" : `No ${word}s yet`}</option>
          {options.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
        </Select>
      </Field>
      {within && (
        <Checkbox className="maint-place-any" checked={anyAsset} onChange={(e) => { setAnyAsset(e.target.checked); setTo(""); }}
                  label={<>Any asset <span className="text-muted">(not only the one open)</span></>} />
      )}
    </FormModal>
  );
}

// A photo from the authenticated endpoint, shown through an object URL.
function AuthImage({ photoId, size = "thumb", alt, className, onClick }) {
  const [src, setSrc] = useState(null);
  useEffect(() => {
    let url = null;
    let alive = true;
    getMaintenancePhotoBlob(photoId, size)
      .then((blob) => {
        url = URL.createObjectURL(blob);
        if (alive) setSrc(url);
      })
      .catch(() => {});
    return () => {
      alive = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [photoId, size]);
  return src ? <img src={src} alt={alt} className={className} onClick={onClick} />
    : <div className={`${className || ""} maint-photo-blank`} />;
}

// Photos of one node (a position, its fitted item, a work order): a gallery,
// "Add photos" (several at once; the phone's camera on a phone), a link for
// another phone, and the question when a photo carries a location. A photo
// can show in several places: each says where else it is, and "Link or move"
// puts it on another one. targetKind: Position, Location, Item or WorkOrder;
// related: places to suggest ({id, kind, name}).
export default function MaintenancePhotos({ title = "Photos", targetId, targetName, targetKind, photos, onChanged,
  related }) {
  const viewOnly = useViewOnly();
  const hereLabel = targetKind ? `this ${placeKindWord(targetKind)}` : "this page";
  const input = useRef(null);
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const [offer, setOffer] = useState(null); // {lat, lon}
  const [asked, setAsked] = useState(false);
  const [open, setOpen] = useState(null);
  const [link, setLink] = useState(null);
  const [placing, setPlacing] = useState(null);
  // The thumbnail buttons, so closing the viewer puts focus back where it was.
  const thumbs = useRef({});
  const openIndex = open ? photos.findIndex((x) => x.id === open.id) : -1;
  const close = () => {
    const id = open?.id;
    setOpen(null);
    if (id) setTimeout(() => thumbs.current[id]?.focus(), 0);
  };
  const step = (key) => {
    const next = photoStep(openIndex, photos.length, key);
    if (next != null) setOpen(photos[next]);
  };
  // ← and → step through the photos while the viewer is open (not while
  // typing in a field or with the "Link or move" picker on top).
  useEffect(() => {
    if (!open || placing) return undefined;
    const onKey = (e) => {
      if (e.target.closest?.("input, textarea, select, .sel-trigger, .sel-menu")) return;
      const next = photoStep(openIndex, photos.length, e.key);
      if (next != null) { e.preventDefault(); setOpen(photos[next]); }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, openIndex, photos, placing]);

  const onFiles = async (files) => {
    setError(null);
    let first = null;
    let n = 0;
    for (const file of files) {
      n += 1;
      setBusy(`Uploading ${n} of ${files.length}…`);
      try {
        const r = await uploadMaintenancePhoto(targetId, file);
        if (r.location_offer && !first) first = r.location_offer;
      } catch (e) {
        setError(`${file.name}: ${e.message}`);
      }
    }
    setBusy(null);
    if (first && !asked) setOffer(first);
    onChanged?.();
  };

  const answer = async (save) => {
    setAsked(true);
    const o = offer;
    setOffer(null);
    if (save) {
      try {
        await setMaintenanceCoordinates(targetId, o.lat, o.lon, "photo");
        onChanged?.();
      } catch (e) {
        setError(e.message);
      }
    }
  };

  const confirm = useConfirm();
  const remove = async (p) => {
    if (!(await confirm({ title: "Remove this photo?", body: "It comes off everywhere it's shown. This can't be undone.", confirmLabel: "Remove photo" }))) return;
    await removeMaintenancePhoto(p.id).catch((e) => setError(e.message));
    setOpen(null);
    onChanged?.();
  };

  const unlink = async (p, place) => {
    if (!(await confirm({ title: "Take this photo off here?", body: `It comes off ${place.name || "this place"} but stays everywhere else it's shown.`, confirmLabel: "Take photo off" }))) return;
    try {
      await unlinkMaintenancePhoto(p.id, place.id);
      setOpen(place.id === targetId ? null : { ...p, also_on: p.also_on.filter((x) => x.id !== place.id) });
      onChanged?.();
    } catch (e) {
      setError(e.message);
    }
  };

  const phoneLink = async () => {
    try {
      setLink(await createMaintenancePhotoLink(targetId));
    } catch (e) {
      setError(e.message);
    }
  };

  return (
    <Panel.Section title={title} headingLevel={2} page aside={<><div className="maint-row mt-0">
          <button disabled={!!viewOnly} className="secondary" onClick={phoneLink}>Link for a phone</button>
          <button className="secondary" onClick={() => input.current?.click()} disabled={!!viewOnly || !!busy}>{busy || "Add photos"}</button>
        </div>
        <input ref={input} type="file" accept="image/*,.heic,.heif" multiple hidden
               onChange={(e) => { onFiles([...e.target.files]); e.target.value = ""; }} /></>}>
      {error && <Callout tone="danger">{error}</Callout>}
      {offer && (
        <Callout tone="info" role={null} actions={<>
          <button onClick={() => answer(true)}>Save location</button>
          <button className="secondary" onClick={() => answer(false)}>No thanks</button>
        </>}>
          A photo has a location ({formatDecimals(offer.lat, { min: 5, max: 5 })}, {formatDecimals(offer.lon, { min: 5, max: 5 })}). Save it as where{" "}
          {targetName || "this equipment"} is?
        </Callout>
      )}
      {photos.length === 0 ? (
        <EmptyState inline>No photos yet. Nameplates are the most useful: make, model and serial.</EmptyState>
      ) : (
        <div className="maint-photos">
          {photos.map((p, i) => (
            <figure key={p.id}>
              {/* A real button, so the keyboard reaches it (Tab, then Enter or Space). */}
              <button type="button" className="plain maint-photo-btn" aria-label={photoLabel(i, photos.length, p.caption)}
                      ref={(el) => { thumbs.current[p.id] = el; }} onClick={() => setOpen(p)}>
                <AuthImage photoId={p.id} className="maint-photo" alt="" />
              </button>
              <figcaption className="text-muted">
                {p.caption || fmtDate(p.taken_on || p.uploaded_on)}
                {p.also_on?.length > 0 && <span className="maint-photo-also">{alsoOnText(p.also_on)}</span>}
              </figcaption>
            </figure>
          ))}
        </div>
      )}
      <p className="text-muted">Photos are stored without their location or camera details.</p>

      {open && (
        <Modal title={`${open.caption || "Photo"}${photos.length > 1 && openIndex >= 0 ? ` (${openIndex + 1} of ${photos.length})` : ""}`}
               onClose={close}
               footer={<>
                 {photos.length > 1 && <>
                   <button className="secondary" onClick={() => step("ArrowLeft")} aria-label="Previous photo">←</button>
                   <button className="secondary" onClick={() => step("ArrowRight")} aria-label="Next photo">→</button>
                 </>}
                 <button disabled={!!viewOnly} className="secondary" onClick={() => remove(open)}>Remove</button>
                 <button disabled={!!viewOnly} className="secondary" onClick={() => setPlacing(open)}>Link or move…</button>
                 <button onClick={close} autoFocus>Close</button>
               </>}>
          <AuthImage photoId={open.id} size="full" className="maint-photo-full" alt={open.caption || "Photo"} />
          <p className="text-muted">
            {open.taken_on ? `Taken ${fmtDate(open.taken_on)} · ` : ""}added {fmtDate(open.uploaded_on)}
          </p>
          {open.also_on?.length > 0 && (
            <div className="maint-photo-places">
              <span className="text-muted">Shows on</span>
              <ul>
                <li>
                  <span>{hereLabel.replace(/^./, (c) => c.toUpperCase())}</span>
                  <button disabled={!!viewOnly} className="secondary maint-chip-small" onClick={() => unlink(open, { id: targetId, name: hereLabel })}>
                    Take off
                  </button>
                </li>
                {open.also_on.map((x) => (
                  <li key={x.id}>
                    {placePath(x) ? <Link to={placePath(x)} onClick={() => setOpen(null)}>{x.name}</Link> : x.name}
                    <span className="text-muted"> · {placeKindWord(x.kind)}</span>
                    <button disabled={!!viewOnly} className="secondary maint-chip-small" onClick={() => unlink(open, x)}>Take off</button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Modal>
      )}
      {placing && (
        <PhotoPlaceModal photo={placing} here={{ id: targetId, name: targetName }} hereLabel={hereLabel} related={related}
                         onClose={() => setPlacing(null)}
                         onDone={() => { setPlacing(null); setOpen(null); onChanged?.(); }} />
      )}
      {link && (
        <Modal title="Add photos from a phone" onClose={() => setLink(null)}
               footer={<button onClick={() => setLink(null)}>Done</button>}>
          <p>Open this link on the phone (no sign-in needed). It takes up to {link.max_photos} photos and
            expires in 30 minutes.</p>
          <Field label="Link for the phone">
            <TextInput readOnly value={link.url} onFocus={(e) => e.target.select()} />
          </Field>
        </Modal>
      )}
    </Panel.Section>
  );
}
