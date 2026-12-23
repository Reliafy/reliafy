import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { reportHref } from "../reportComposer.js";
import Modal from "./Modal.jsx";
import Button from "./ui/Button.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import {
  createShare, listShares, revokeShare,
  createPublicLink, listPublicLinks, updatePublicLink, revokePublicLink, getRbd, getRbdCalc, setRbdCalc, viewReport,
} from "../api.js";
import Chip from "./ui/Chip.jsx";
import { reportTimeText } from "../features/rbd/calculator/calcInputs.js";
import { sharedChanged } from "../sharedChanged.js";
import { noTimeChosen } from "../rbdCalcText.js";
import { unitInText } from "./unitText.js";
import QuantityInput from "./ui/QuantityInput.jsx";
import { formatDate } from "../dates.js";
import { issueName } from "../reportIssues.js";
import { useConfirm } from "./ConfirmProvider.jsx";
import { RowMore } from "./LibRows.jsx";
import { Checkbox, Select, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import Callout from "./ui/Callout.jsx";


import Card from "./ui/Card.jsx";
// Collections with a public read-only renderer at /p/:token.
const PUBLIC_LINKABLE = new Set([
  "models", "datasets", "degradation_models", "strategy_analyses", "fleets", "rbds",
  "recurrent_models",
]);

// Expiry choices for a new public link ("" = until revoked).
const EXPIRY_OPTIONS = [
  ["", "Never"],
  ["1", "1 day"],
  ["7", "7 days"],
  ["30", "30 days"],
  ["90", "90 days"],
  ["365", "1 year"],
];

const LockIcon = () => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <rect x="5" y="11" width="14" height="9" rx="2" />
    <path d="M8 11V8a4 4 0 0 1 8 0v3" />
  </svg>
);

const fmtDate = (iso) => formatDate(iso);

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false; // clipboard can be unavailable; the text is selectable
  }
}

// A generated passphrase, shown once (only its hash is stored).
function PassphraseNote({ phrase, onDismiss }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="pl-phrase" role="status">
      <div className="pl-phrase-row cluster">
        <code>{phrase}</code>
        <button
          type="button"
          className="secondary"
          onClick={async () => setCopied(await copyText(phrase))}
        >
          {copied ? "Copied ✓" : "Copy"}
        </button>
      </div>
      <p className="text-muted sm">
        Shown only now. Send the password separately from the link (say, the
        link by email and the password by message).{" "}
        <button type="button" className="link" onClick={onDismiss}>Done</button>
      </p>
    </div>
  );
}

// What a model's own page shows besides the model: the data in its charts and its Data tab. Said before a link is made.
const DATA_SHOWN = {
  models: "the failure times it was fitted to", recurrent_models: "the failure times it was fitted to",
  alt_models: "the test results it was fitted to", degradation_models: "the readings it was fitted to",
};

// One existing public link: its URL, label, expiry and password state, with
// copy, password changes and revoke. ``of``: what it opens, where that isn't the item alone ("Live report", "Issue 2").
function LinkRow({ link, of = null, phrase, busy, onCopy, copied, onChange, onRevoke, onDismissPhrase, openable }) {
  const url = `${window.location.origin}${link.path}`;
  return (
    <Card size="inner" pad="sm" className="pl-link">
      <div className="pl-link-head">
        <span className="pl-link-label">{link.label || "Public link"}</span>
        {of && <Chip>{of}</Chip>}
        {link.protected && (
          <Chip tone="accent" title="Viewers need the password">
            <LockIcon /> Password
          </Chip>
        )}
        <Chip>{link.expires_at ? `Expires ${fmtDate(link.expires_at)}` : "No expiry"}</Chip>
        <RowMore
          name={link.label || "public link"}
          actions={[
            openable && { id: "open", label: "Open page", onSelect: () => window.open(link.path, "_blank", "noopener") },
            ...(link.protected
              ? [{ id: "newpw", label: "New password", disabled: busy, onSelect: () => onChange(link, { generate_password: true }) },
                 { id: "nopw", label: "Remove password", disabled: busy, onSelect: () => onChange(link, { remove_password: true }) }]
              : [{ id: "addpw", label: "Add a password", disabled: busy, onSelect: () => onChange(link, { generate_password: true }) }]),
          ]}
          deleteLabel="Revoke…"
          onDelete={() => onRevoke(link)}
        />
      </div>
      <div className="pl-link-url">
        <TextInput readOnly value={url} onFocus={(e) => e.target.select()} aria-label="Link URL" />
        <button type="button" onClick={() => onCopy(link, url)}>{copied ? "Copied ✓" : "Copy"}</button>
      </div>
      {phrase && <PassphraseNote phrase={phrase} onDismiss={onDismissPhrase} />}
    </Card>
  );
}

// A diagram's shared page reads its reliability at one time (features/rbd/calculator/ReportTime.jsx keeps
// it): which one, before the link is sent, and changed here too. A link showed 1,000 hours, the last time
// tried, when the question was a year. An availability diagram has none: its page shows the
// figures last calculated for it, so with none that match it as it is now, that's said here too.
const NO_FIGURES = {
  none: "The page shows the diagram without results: its availability hasn't been calculated yet.",
  changed: "The page shows the diagram without results: it has changed since its availability was last calculated.",
};
function DiagramTime({ rbdId, saveRef }) {
  const [found, setFound] = useState(null); // { graph, kept }
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => {
    let live = true;
    Promise.all([getRbd(rbdId), getRbdCalc(rbdId)]).then(([rbd, kept]) => {
      if (!live) return;
      setFound({ graph: rbd.graph || {}, kept });
      setTyped(kept.evaluate_at ? String(kept.evaluate_at) : "");
    }).catch(() => {});
    return () => { live = false; };
  }, [rbdId]);
  if (!found) return null;
  const { graph, kept } = found;
  if (graph.repairable) {
    return NO_FIGURES[kept.availability]
      && <p className="text-muted">{NO_FIGURES[kept.availability]} Press Calculate on the Calculator tab and the page shows them.</p>;
  }
  const said = reportTimeText(kept, graph.unit, formatDate, !!graph.network);
  // A network's is the time typed on its Calculator, saved with it.
  if (graph.network) return <p className="text-muted">{said} To change it, type another time on the Calculator tab and save.</p>;
  const t = Number(typed);
  const ok = typed.trim() !== "" && Number.isFinite(t) && t > 0;
  // Whether the page shows what's in the box: false when it couldn't be kept.
  const use = async () => {
    if (typed.trim() === "" || t === kept.evaluate_at) return true;
    if (!ok) { setError("Type a time above 0."); return false; }
    setBusy(true);
    setError(null);
    try {
      setFound({ graph, kept: await setRbdCalc(rbdId, t, kept.band) });
      sharedChanged();
      return true;
    } catch (err) {
      setError(err.message);
      return false;
    } finally {
      setBusy(false);
    }
  };
  saveRef.current = use;
  return (
    <Field label="Running time on the shared page" help={said} error={error}>
      <div className="cluster">
        <QuantityInput unit={unitInText(graph.unit || "") || null} min="0" chars={8} value={typed} onChange={(v) => { setTyped(v); setError(null); }}
                       invalid={typed.trim() !== "" && !ok} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); use(); } }} />
        <Button variant="secondary" onClick={use} disabled={!ok || busy || t === kept.evaluate_at}>Show this time</Button>
      </div>
    </Field>
  );
}

// Public links: anyone with the URL can view, no account needed. An
// artifact can have several (one per recipient), each with an optional
// label, expiry and password, each revocable on its own. A report's Share
// uses it too (`openable` adds an "Open page" link to each). `onReport`: put it in a report instead, where it
// can have a title and a note. `about`: what's said about the links in place of the usual words, and `of`, what each
// one opens (a report's are to the live report; an issue's to that issue).
export function PublicLinks({ collection, artifactId, onError, onReport = null, openable = false, about = null, of = null }) {
  const [links, setLinks] = useState(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(null); // token
  const [phrase, setPhrase] = useState(null); // { token, passphrase }
  const [label, setLabel] = useState("");
  const [expires, setExpires] = useState("");
  const [requirePassword, setRequirePassword] = useState(false);
  const [ownPassword, setOwnPassword] = useState("");
  const saveTime = useRef(null);

  const refresh = useCallback(() => {
    listPublicLinks(collection, artifactId).then((d) => setLinks(d.links || [])).catch(() => setLinks([]));
  }, [collection, artifactId]);
  useEffect(() => refresh(), [refresh]);

  const run = async (fn) => {
    setBusy(true);
    onError(null);
    try {
      await fn();
    } catch (err) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const onCreate = () =>
    run(async () => {
      // A running time typed but not pressed goes with the link it was typed for.
      if (saveTime.current && !(await saveTime.current())) return;
      const typed = ownPassword.trim();
      const link = await createPublicLink(collection, artifactId, {
        label: label.trim() || null,
        expires_in_days: expires ? Number(expires) : null,
        ...(requirePassword ? (typed ? { password: typed } : { generate_password: true }) : {}),
      });
      setPhrase(link.passphrase ? { token: link.token, passphrase: link.passphrase } : null);
      setLabel("");
      setExpires("");
      setRequirePassword(false);
      setOwnPassword("");
      refresh();
      sharedChanged();
    });

  const onChange = (link, changes) =>
    run(async () => {
      const updated = await updatePublicLink(link.token, changes);
      setPhrase(updated.passphrase ? { token: link.token, passphrase: updated.passphrase } : null);
      refresh();
    });

  const confirm = useConfirm();
  const onRevoke = async (link) => {
    if (!(await confirm({ title: "Revoke this link?", body: `Anyone holding ${link.label ? `“${link.label}”` : `the link ending ${link.token.slice(-5)}`} can't open it any more. You can make a new link later.`, confirmLabel: "Revoke link" }))) return;
    await run(async () => {
      await revokePublicLink(link.token);
      if (phrase?.token === link.token) setPhrase(null);
      refresh();
      sharedChanged();
    });
  };

  const onCopy = async (link, url) => {
    if (await copyText(url)) {
      setCopied(link.token);
      setTimeout(() => setCopied((t) => (t === link.token ? null : t)), 2000);
    }
  };

  const tooShort = requirePassword && ownPassword.trim() !== "" && ownPassword.trim().length < 8;

  return (
    <div className="pl-section">
      <label className="field-label">Public links</label>
      <p className="text-muted" style={{ margin: "0.2rem 0 0.5rem" }}>
        {about || <>
        Anyone with a link can view it, no account needed, and can't change it. It shows {DATA_SHOWN[collection] ? `${DATA_SHOWN[collection]} and ` : ""}the
        analyses it relies on too, always as they are now: your later changes appear on it. You can revoke a link at any
        time.</>}
      </p>
      {collection === "rbds" && <DiagramTime rbdId={artifactId} saveRef={saveTime} />}

      {(links || []).map((link) => (
        <LinkRow
          key={link.token}
          link={link}
          of={of}
          busy={busy}
          copied={copied === link.token}
          phrase={phrase?.token === link.token ? phrase.passphrase : null}
          onCopy={onCopy}
          onChange={onChange}
          onRevoke={onRevoke}
          onDismissPhrase={() => setPhrase(null)}
          openable={openable}
        />
      ))}

      <div className="pl-new stack items-start">
        <div className="pl-new-row">
          <Field label={links?.length ? "New link · label" : "Label (optional)"} className="pl-new-label">
            <TextInput
              value={label}
              maxLength={80}
              placeholder="e.g. for the client"
              onChange={(e) => setLabel(e.target.value)}
            />
          </Field>
          <Field label="Expires" className="pl-new-expiry">
            <Select value={expires} onChange={(e) => setExpires(e.target.value)}>
              {EXPIRY_OPTIONS.map(([v, text]) => <option key={v} value={v}>{text}</option>)}
            </Select>
          </Field>
        </div>
        <Checkbox
          className="pl-check"
          checked={requirePassword}
          onChange={(e) => setRequirePassword(e.target.checked)}
          label="Require password"
        />
        {requirePassword && (
          <Field label="Password">
            <TextInput
              value={ownPassword}
              autoComplete="off"
              placeholder="Leave blank to generate one"
              onChange={(e) => setOwnPassword(e.target.value)}
            />
          </Field>
        )}
        {tooShort && <p className="text-muted xs pl-hint">Use at least 8 characters, or leave it blank.</p>}
        <div className="cluster gap-3">
          <button type="button" className="secondary" onClick={onCreate} disabled={busy || tooShort}>
            {busy ? "Working…" : links?.length ? "Create another link" : "Create public link"}
          </button>
          {/* Beside the link, before one is made: a link with a sentence on it is a report's, and finding that out
              after making the first left two. */}
          {onReport && <Button variant="link" onClick={onReport}>Send it with a note, in a report…</Button>}
        </div>
      </div>
    </div>
  );
}

// Share an artifact (view-only) with any registered user by email, and manage
// existing shares. Linked evidence/datasets are readable for recipients too,
// resolved live server-side.
// ``notice``: what on the page isn't in what's shared (a comparison open over its dataset).
export default function ShareDialog({ collection, artifactId, name, notice, onClose }) {
  const [shares, setShares] = useState(null);
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [note, setNote] = useState(null);
  const navigate = useNavigate();

  const linkable = PUBLIC_LINKABLE.has(collection);

  const refresh = useCallback(() => {
    listShares(collection, artifactId)
      .then((d) => setShares(d.shares))
      .catch((e) => setError(e.message));
  }, [collection, artifactId]);
  useEffect(() => refresh(), [refresh]);

  const onShare = async () => {
    if (!email.trim()) return;
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      await createShare(collection, artifactId, email.trim());
      setNote(
        `Shared with ${email.trim()}, read-only. If they don't have a Reliafy account yet, ` +
        "it appears once they sign up with that address and verify it."
      );
      setEmail("");
      refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const confirm = useConfirm();
  const onRevoke = async (s) => {
    if (!(await confirm({ title: "Stop sharing?", body: `${s.email} won't be able to open this any more. You can share it with them again later.`, confirmLabel: "Stop sharing" }))) return;
    await revokeShare(s.id);
    refresh();
  };

  return (
    <Modal
      title={`Share — ${name}`}
      className="modal-sm share-modal"
      locked={busy}
      onClose={onClose}
      footer={
        <>
          <span />
          <Button variant="secondary" onClick={onClose}>Done</Button>
        </>
      }
    >
      {notice && <Callout tone="info">{notice}</Callout>}
      {/* The link first: it needs no account, and is what most people come for. */}
      {error && <Callout tone="danger" className="mt-2">{error}</Callout>}
      {linkable && (
        // Opens Reports with a new report holding this item (#30).
        <PublicLinks collection={collection} artifactId={artifactId} onError={setError}
                     onReport={() => { onClose(); navigate(reportHref({ add: { collection, artifact_id: artifactId } })); }} />
      )}
      <div className="pl-section">
        <label className="field-label">By email</label>
        <p className="text-muted mt-0">
          Someone with a Reliafy account sees it in their own lists, read-only, with any linked
          analyses this one relies on. You can stop at any time.
        </p>
        <div className="row" style={{ gap: "0.6rem", alignItems: "flex-end" }}>
          <div style={{ flex: 1, minWidth: 0 }}>
            <Field label="Share with (email)">
              <TextInput
                type="email"
                value={email}
                placeholder="colleague@company.com"
                onChange={(e) => setEmail(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && onShare()}
              />
            </Field>
          </div>
          <Button onClick={onShare} disabled={busy || !email.trim()} aria-busy={busy || undefined}>
            {busy ? "Sharing…" : "Share"}
          </Button>
        </div>
        {note && <p className="text-muted mb-0">{note}</p>}

        {shares && shares.length > 0 && (
          <div className="mt-3">
            <label className="field-label">Shared with</label>
            {shares.map((s) => (
              <div key={s.id} className="share-row">
                <span>{s.email}</span>
                <RowMore name={s.email} deleteLabel="Stop sharing…" onDelete={() => onRevoke(s)} />
              </div>
            ))}
          </div>
        )}
      </div>
    </Modal>
  );
}

// A report's Share: its public links alone (a report has no sharing by email). Beside Print on the report
// and in its row's ⋯ on Reports.
export function ReportShareDialog({ reportId, title, unsaved = false, onClose }) {
  const [error, setError] = useState(null);
  // The diagrams whose readers see no reliability, said before the link is made. Without an answer, nothing is.
  const [noTime, setNoTime] = useState([]);
  useEffect(() => {
    let live = true;
    viewReport(reportId).then((r) => { if (live) setNoTime((r.sections || []).filter(noTimeChosen).map((s) => s.name)); }).catch(() => {});
    return () => { live = false; };
  }, [reportId]);
  return (
    <Modal title={`Share — ${title || "Untitled report"}`} className="modal-sm share-modal" onClose={onClose}
           footer={<><span /><Button variant="secondary" onClick={onClose}>Done</Button></>}>
      {unsaved && <Callout tone="warning">Your last changes aren't saved, so a link doesn't show them yet.</Callout>}
      {noTime.length > 0 && (
        <Callout title="No reliability among the key figures" className="mt-2">
          <p>No running time is chosen for {noTime.join(" or ")}, so the report leads with its lives there. To show its
            reliability, set the time your reader needs under Edit.</p>
        </Callout>
      )}
      {error && <Callout tone="danger" className="mt-2">{error}</Callout>}
      <PublicLinks collection="reports" artifactId={reportId} onError={setError} openable of="Live report" about={<>
        These links open the live report. Anyone with a link can view it, no account needed, and can't change it. It shows the analyses
        it relies on too, always as they are now: your later changes appear on it. For a link that always shows the same page,
        issue the report and share the issue. You can revoke a link at any time.</>} />
    </Modal>
  );
}

// An issue's own links, on its page and in its row on the report: `issue` is { id, number, date, title }.
export function IssueShareDialog({ issue, onClose }) {
  const [error, setError] = useState(null);
  const name = issueName(issue);
  return (
    <Modal title={`Share — ${issue.title || "Untitled report"}, issue ${issue.number}`} className="modal-sm share-modal" onClose={onClose}
           footer={<><span /><Button variant="secondary" onClick={onClose}>Done</Button></>}>
      {error && <Callout tone="danger" className="mt-2">{error}</Callout>}
      <PublicLinks collection="report_issues" artifactId={issue.id} onError={setError} openable of={name} about={<>
        These links open issue {issue.number}, as it was on {formatDate(issue.date)}: later changes to the report don't appear on it. Anyone with a
        link can view it, no account needed, and can't change it. You can revoke a link at any time, and deleting the issue ends them all.</>} />
    </Modal>
  );
}

// The share button that opens the dialog — render on detail pages when the
// artifact is the user's own (not read-only, personal workspace).
export function ShareButton({ collection, artifactId, name, readOnly, notice, startOpen = false, className = "secondary" }) {
  const { workspace } = useWorkspace();
  const [open, setOpen] = useState(startOpen);
  // Only your own personal artifacts are sharable (team artifacts are already
  // shared with the team; read-only means it isn't yours).
  if (readOnly || workspace !== "personal") return null;
  return (
    <>
      <button className={className} onClick={() => setOpen(true)}>Share</button>
      {open && (
        <ShareDialog
          collection={collection}
          artifactId={artifactId}
          name={name}
          notice={notice}
          onClose={() => setOpen(false)}
        />
      )}
    </>
  );
}
