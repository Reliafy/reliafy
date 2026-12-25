import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getAlreadyReported, getMaintenanceTree, makeRequest, sendRequestPhoto } from "../api.js";
import { placeOptions } from "../approvals.js";
import { newRunToken } from "../jobCancel.js";
import { MY_WORK_PATH, PRIORITIES } from "../maintenancePeople.js";
import { MAX_PHOTOS, TELL_SOMEBODY, anyAlready, jobStep, reportMissing, requestPath, sentText, waitingText, withPhotos } from "../maintenanceRequests.js";
import { LONG_TEXT, tooLong } from "../maintenanceText.js";
import { workOrderPath } from "../maintenanceOrders.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { useRoles } from "../RolesProvider.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import usePhone from "../usePhone.js";
import { requestsChanged } from "../useRequestCount.js";
import { Field, fmtDate } from "./MaintenanceParts.jsx";
import Select from "./Select.jsx";
import Button from "./ui/Button.jsx";
import Callout from "./ui/Callout.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import { TextArea } from "./ui/Controls.jsx";
import FormModal from "./ui/FormModal.jsx";
import IconButton from "./ui/IconButton.jsx";
import Toast from "./ui/Toast.jsx";
import "./ReportProblem.css";

// Report a problem (docs/design-system/components/ReportProblem.md): the button, and the form it opens. Anyone
// who can open the workspace may, view only too; what they send waits in Requests for somebody to take up.
//   on        the asset, item or place it's about ({id, name}); without one the form asks, and it can be left out
//   onSent    told the request once it has gone
//   desktop   only there: on a phone the page has it at the top (PhoneAsset.jsx)
//   the rest  Button's own (variant, size, className)
export default function ReportProblem({ on = null, onSent, desktop = false, variant = "secondary", ...button }) {
  const { access, has } = useRoles();
  const team = useWorkspace().workspace !== "personal";
  const navigate = useNavigate();
  const phone = usePhone();
  const [open, setOpen] = useState(false);
  const [sent, setSent] = useState(null);
  if (!has.maintenance || (desktop && phone)) return null;
  const done = (r) => {
    setOpen(false);
    setSent(r);
    requestsChanged();
    onSent?.(r);
  };
  return (
    <>
      <Button variant={variant} disabled={!access.report} onClick={() => setOpen(true)} {...button}>Report a problem</Button>
      {open && <ReportProblemModal on={on} onClose={() => setOpen(false)} onDone={done} />}
      {/* An urgent one stays until it's read: whoever sent it may be waiting for somebody to come. */}
      {sent && <Toast key={sent.id} message={sent.said} duration={!team ? 8000 : sent.priority === "urgent" ? null : 15000} onClose={() => setSent(null)}
                      action={team ? { label: "My work", onSelect: () => navigate(MY_WORK_PATH) } : null} />}
    </>
  );
}

export function ReportProblemModal({ on = null, onClose, onDone }) {
  const [key] = useState(newRunToken); // this form's own: sent again, it's the same request
  const [words, setWords] = useState("");
  const [about, setAbout] = useState(on?.id || "");
  const [priority, setPriority] = useState("normal");
  const [photos, setPhotos] = useState([]); // [{key, file, sent}]
  const [note, setNote] = useState("");
  const [made, setMade] = useState(null); // gone, with a photo that hasn't
  const places = usePlaces(!on);
  const team = useWorkspace().workspace !== "personal";
  const missing = reportMissing(words, LONG_TEXT);

  const add = (files) => {
    const next = withPhotos(photos, [...files].map((file) => ({ key: newRunToken(), file })));
    setPhotos(next.files);
    setNote(next.note);
  };
  const send = async () => {
    const request = made || await makeRequest({ key, words, on_id: about || null, priority });
    setMade(request);
    const gone = new Set(photos.filter((p) => p.sent).map((p) => p.key));
    let why = null;
    for (const p of photos.filter((x) => !x.sent)) {
      try {
        await sendRequestPhoto(request.id, p.key, p.file);
        gone.add(p.key);
      } catch (e) {
        why = e;
      }
    }
    if (!why) return onDone({ ...request, said: sentText(request.number, photos.length, { team, priority }) });
    setPhotos((all) => all.map((p) => ({ ...p, sent: gone.has(p.key) })));
    throw new Error(`Your report has been sent as request #${request.number}, without ${photos.length - gone.size === 1 ? "one of its photos" : "some of its photos"}: ${why.message} Try again, or take the photo off.`);
  };
  const close = () => (made ? onDone({ ...made, said: sentText(made.number, photos.filter((p) => p.sent).length, { failed: photos.filter((p) => !p.sent).length, team, priority }) }) : onClose());

  return (
    <FormModal title="Report a problem" submitLabel={made ? "Send the rest" : "Send"} pendingLabel="Sending…" canSubmit={!missing} missing={missing}
               cancelLabel={made ? "Close" : "Cancel"} onClose={close} onSubmit={send}>
      {on ? <p className="m-0 wrap-anywhere">On <strong>{on.name}</strong></p> : (
        <Field label="On which asset or place?" optional>
          <Select value={about} onChange={setAbout} searchable disabled={!!made} options={[{ value: "", label: places ? "Not sure, or none of these" : "Loading…" }, ...(places || [])]} />
        </Field>
      )}
      <Field label="What's wrong?" text={words} max={LONG_TEXT} help="What you saw or heard, and where on it.">
        <TextArea rows={3} autoFocus value={words} disabled={!!made} onChange={(e) => setWords(e.target.value)}
                  aria-invalid={tooLong(words, LONG_TEXT) || undefined} />
      </Field>
      {about && <AlreadyReported onId={about} name={on?.name || places?.find((p) => p.value === about)?.name} />}
      <Field label="How urgent is it?" help={team && priority === "urgent" ? TELL_SOMEBODY : null}>
        <ChoiceChips label="How urgent is it?" className="report-urgency" options={PRIORITIES} value={priority} onChange={setPriority} disabled={!!made} />
      </Field>
      <PhotosToSend photos={photos} note={note} onAdd={add} onRemove={(k) => { setPhotos((all) => all.filter((p) => p.key !== k)); setNote(""); }} />
    </FormModal>
  );
}

// Every place and asset to choose from, with the way down to each; null until it's in.
export function usePlaces(wanted = true) {
  const [tree, setTree] = useState(null);
  useEffect(() => {
    if (!wanted) return undefined;
    let live = true;
    getMaintenanceTree().then((d) => live && setTree(d), () => live && setTree({}));
    return () => { live = false; };
  }, [wanted]);
  return useMemo(() => tree && placeOptions(tree), [tree]);
}

// What's open on the asset already, so the same thing isn't reported twice: nothing where there's nothing.
function AlreadyReported({ onId, name }) {
  const workOrders = useWorkManagementOn();
  const [found, setFound] = useState(null);
  useEffect(() => {
    let live = true;
    setFound(null);
    getAlreadyReported(onId).then((d) => live && setFound(d)).catch(() => {}); // a help: the form works without it
    return () => { live = false; };
  }, [onId]);
  if (!anyAlready(found)) return null;
  return (
    <Callout tone="info" role="status">
      <p className="m-0"><strong>Already open{name ? ` on ${found.waiting.some((r) => r.where === "around") ? "or around " : ""}${name}` : ""}.</strong> If it&apos;s one of these, it doesn&apos;t need reporting again.</p>
      <ul className="report-already">
        {found.jobs.map((j) => (
          <li key={j.id}>{workOrders ? <Link to={workOrderPath(j.id)} target="_blank">#{j.number} {j.title}</Link> : `#${j.number} ${j.title}`}
            {" "}<span className="sm">({[jobStep(j, fmtDate), !j.here && j.on.name].filter(Boolean).join(", on ")})</span></li>
        ))}
        {found.more_jobs > 0 && <li>{found.more_jobs} more</li>}
        {found.waiting.map((r) => (
          <li key={r.id}><Link to={requestPath(r.id)} target="_blank">{r.title}</Link>
            {" "}<span className="sm">({waitingText(r, fmtDate)}, not answered yet)</span></li>
        ))}
        {found.more_waiting > 0 && <li>{found.more_waiting} more reported</li>}
      </ul>
    </Callout>
  );
}

// The photos picked, each with a way to take it off, and the button that picks them: a phone offers its camera.
function PhotosToSend({ photos, note, onAdd, onRemove }) {
  const input = useRef(null);
  return (
    <Field label="Photos" as="fieldset" optional help={note || null}>
      <div className="stack">
        {photos.length > 0 && (
          <ul className="report-photos">
            {photos.map((p, i) => <PhotoToSend key={p.key} photo={p} n={i + 1} onRemove={() => onRemove(p.key)} />)}
          </ul>
        )}
        <div>
          <Button variant="secondary" disabled={photos.length >= MAX_PHOTOS} onClick={() => input.current?.click()}>
            {photos.length ? "Add another" : "Add a photo"}
          </Button>
          <input ref={input} type="file" accept="image/*,.heic,.heif" multiple hidden aria-label="Photos"
                 onChange={(e) => { onAdd(e.target.files); e.target.value = ""; }} />
        </div>
      </div>
    </Field>
  );
}

function PhotoToSend({ photo, n, onRemove }) {
  const [src, setSrc] = useState(null);
  const [shown, setShown] = useState(true); // a kind of photo this browser can't draw is named instead
  useEffect(() => {
    const url = URL.createObjectURL(photo.file);
    setSrc(url);
    return () => URL.revokeObjectURL(url);
  }, [photo.file]);
  return (
    <li>
      {src && shown ? <img src={src} alt={`Photo ${n}: ${photo.file.name}`} onError={() => setShown(false)} />
        : <span className="report-photo-name sm">{photo.file.name}</span>}
      {!photo.sent && <IconButton label={`Take photo ${n} off`} variant="secondary" size="sm" onClick={onRemove}>×</IconButton>}
    </li>
  );
}
