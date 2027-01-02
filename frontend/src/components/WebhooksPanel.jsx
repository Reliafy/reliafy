import { Fragment, useCallback, useEffect, useState } from "react";
import {
  createWebhook, deleteWebhook, listWebhookDeliveries, listWebhooks, pauseWebhook, replaceWebhookSecret,
  resumeWebhook, testWebhook, updateWebhook,
} from "../api.js";
import { useAppConfig, useWorkManagementOn } from "../ConfigProvider.jsx";
import { formatDateTime } from "../dates.js";
import { relativeTime } from "../instrument.js";
import {
  deliveryName, deliveryState, eventsText, lastTry, missingWebhook, testResult, tryLine, webhookState,
} from "../webhooks.js";
import { useConfirm } from "./ConfirmProvider.jsx";
import { useCopyId } from "./CopyId.jsx";
import { RowActions } from "./LibRows.jsx";
import LoadFailed from "./LoadFailed.jsx";
import Button from "./ui/Button.jsx";
import Callout from "./ui/Callout.jsx";
import Card, { CardHeader } from "./ui/Card.jsx";
import Chip from "./ui/Chip.jsx";
import { Checkbox, Radio, TextInput } from "./ui/Controls.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import Field from "./ui/Field.jsx";
import Fold from "./ui/Fold.jsx";
import FormModal from "./ui/FormModal.jsx";
import Loading from "./ui/Loading.jsx";
import ProPrompt from "./ui/ProPrompt.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import "./WebhooksPanel.css";

// Settings > Webhooks: the addresses another system gives to be told when maintenance work
// changes, the state of each, and the log of what was sent. The signing secret is shown once,
// when it's made. Only whoever runs the workspace changes them; anyone else sees which hosts
// are told what.
export default function WebhooksPanel() {
  const { billing } = useAppConfig();
  const workOrders = useWorkManagementOn();
  const [data, setData] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [form, setForm] = useState(null);     // {} for a new one, or the webhook being changed
  const [turnOn, setTurnOn] = useState(null); // the webhook being turned back on
  const [made, setMade] = useState(null);     // {host, secret, replaced}: shown once
  const [openId, setOpenId] = useState(null); // whose log is open
  const [note, setNote] = useState(null);     // {tone, text}: what an action came to
  const [logTurn, setLogTurn] = useState(0);  // up by one when there's something new in the log
  const confirm = useConfirm();

  const refresh = useCallback(() => {
    setLoadError(null);
    return listWebhooks().then(setData).catch((e) => setLoadError(e.message));
  }, []);
  useEffect(() => { refresh(); }, [refresh]);

  if (loadError && !data) return <div className="set-section"><LoadFailed error={loadError} onRetry={refresh} /></div>;
  if (!data) return <div className="set-section"><Loading /></div>;

  const { webhooks, events: all, can_manage: canManage, plan } = data;
  const opened = webhooks.find((w) => w.id === openId) || null;

  const act = async (what, done) => {
    setNote(null);
    try {
      const answer = await what();
      await refresh();
      if (done) setNote(done(answer));
    } catch (e) {
      setNote({ tone: "danger", text: e.message });
    }
    setLogTurn((n) => n + 1);
  };
  const onTest = (w) => { setOpenId(w.id); act(() => testWebhook(w.id), testResult); };
  const onPause = (w) => act(() => pauseWebhook(w.id));
  const onReplace = async (w) => {
    if (!(await confirm({
      title: "Replace the signing secret?",
      body: `What's sent to ${w.host} from now is signed with a new secret, so its check fails until you give it the new one.`,
      confirmLabel: "Replace secret",
    }))) return;
    act(async () => {
      const { secret } = await replaceWebhookSecret(w.id);
      setMade({ host: w.host, secret, replaced: true });
    });
  };
  const onDelete = async (w) => {
    if (!(await confirm({
      title: "Delete this webhook?",
      body: `Nothing more is sent to ${w.host}, and its log goes with it. This can't be undone.`,
      confirmLabel: "Delete webhook",
    }))) return;
    setOpenId(null);
    act(() => deleteWebhook(w.id));
  };

  const actionsOf = (w) => (canManage ? [
    { id: "log", label: "What was sent", onSelect: () => setOpenId(w.id) },
    { id: "test", label: "Send a test", onSelect: () => onTest(w) },
    { id: "change", label: "Change…", onSelect: () => setForm(w) },
    w.status === "on" ? { id: "pause", label: "Pause", onSelect: () => onPause(w) }
      : { id: "on", label: "Turn back on…", onSelect: () => setTurnOn(w) },
    { id: "secret", label: "Replace the secret…", onSelect: () => onReplace(w) },
  ] : []);

  return (
    <div className="set-section">
      <p className="text-muted mt-0">
        Have another system told when maintenance work changes: a ticketing system, a chat channel, a script of
        your own. Reliafy sends each event to the address you give, a moment after it happens.
      </p>
      {!workOrders && <p className="text-muted">Work orders are off here, so only proposed changes to tasks are sent.</p>}

      {!plan && (
        <ProPrompt role={null} link={!!billing} title="Webhooks are part of Pro.">
          Pro sends work orders, alarms and proposed changes to your other systems as they happen.
        </ProPrompt>
      )}

      {made && <SecretCard made={made} onDone={() => setMade(null)} />}

      {(plan || webhooks.length > 0) && (
        <Card>
          <CardHeader
            title="Webhooks"
            actions={canManage && webhooks.length < data.limit && (
              <Button variant={webhooks.length ? "secondary" : "primary"} size="sm" onClick={() => setForm({})}>
                New webhook
              </Button>
            )}
          />
          {webhooks.length === 0 ? (
            <EmptyState inline>
              {canManage ? "None yet." : "None yet. The workspace's owner or an administrator can add one."}
            </EmptyState>
          ) : (
            <ScrollCue className="usage-table-wrap wh-scroll">
              <table className="table">
                <thead>
                  <tr>
                    <th>Sends to</th>
                    <th>State</th>
                    <th>Events</th>
                    <th>Last delivered</th>
                    <th className="wh-acts"><span className="sr-only">Actions</span></th>
                  </tr>
                </thead>
                <tbody>
                  {webhooks.map((w) => {
                    const state = webhookState(w);
                    return (
                      <tr key={w.id} className={canManage ? "is-clickable" : undefined} aria-current={w.id === openId || undefined}
                          onClick={canManage ? () => setOpenId(w.id === openId ? null : w.id) : undefined}>
                        <td title={w.url || undefined}>
                          {canManage ? <button type="button" className="link" aria-expanded={w.id === openId}>{w.host}</button> : w.host}
                        </td>
                        <td>
                          <Chip tone={state.tone}>{state.label}</Chip>
                          {state.note && w.status === "on" && <span className="text-muted xs wh-note">{state.note}</span>}
                        </td>
                        <td className="text-muted sm">{eventsText(w.events, all)}</td>
                        <td className="text-muted sm">{w.last_delivered_at ? relativeTime(w.last_delivered_at) : "never"}</td>
                        <RowActions name={w.host} actions={actionsOf(w)} deleteLabel="Delete…"
                                    onDelete={canManage || w.url ? () => onDelete(w) : undefined} />
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </ScrollCue>
          )}
          {!canManage && plan && webhooks.length > 0 && (
            <p className="text-muted sm mb-0">Only the workspace's owner or an administrator can change these.</p>
          )}
          {note && <Callout tone={note.tone} className="mt-2" role="status">{note.text}</Callout>}
        </Card>
      )}

      {canManage && opened && (
        <Log key={opened.id} webhook={opened} all={all} turn={logTurn} onTest={() => onTest(opened)}
             onTurnOn={() => setTurnOn(opened)} onClose={() => setOpenId(null)} />
      )}

      {canManage && <HowToCheck />}

      {form && (
        <WebhookForm webhook={form.id ? form : null} all={all} onClose={() => setForm(null)}
                     onSaved={async (answer) => {
                       if (answer.secret) setMade({ host: answer.webhook.host, secret: answer.secret });
                       setNote(null);
                       setForm(null);
                       await refresh();
                     }} />
      )}
      {turnOn && (
        <TurnOn webhook={turnOn} onClose={() => setTurnOn(null)}
                onDone={async () => { setTurnOn(null); setNote(null); await refresh(); setLogTurn((n) => n + 1); }} />
      )}
    </div>
  );
}

function SecretCard({ made, onDone }) {
  const [copied, copy] = useCopyId(made.secret);
  return (
    <Card className="token-minted">
      <CardHeader
        title={made.replaced ? `New signing secret for ${made.host}` : `The webhook to ${made.host} is on`}
        subtitle="Copy its signing secret now; it won't be shown again. Your system uses it to check a message came from Reliafy."
        actions={<Button variant="ghost" size="sm" onClick={onDone}>Done</Button>}
      />
      <div className="pl-link-url">
        <TextInput readOnly value={made.secret} aria-label="Signing secret" onFocus={(e) => e.target.select()} />
        <button type="button" onClick={copy}>{copied ? "Copied ✓" : "Copy"}</button>
      </div>
    </Card>
  );
}

function WebhookForm({ webhook, all, onClose, onSaved }) {
  const [url, setUrl] = useState(webhook?.url || "");
  const [events, setEvents] = useState(webhook?.events || all.map((e) => e.type));
  const missing = missingWebhook(url, events);
  const save = async () => onSaved(webhook
    ? await updateWebhook(webhook.id, { url: url.trim(), events })
    : await createWebhook(url.trim(), events));
  return (
    <FormModal title={webhook ? `Change the webhook to ${webhook.host}` : "New webhook"} submitLabel={webhook ? "Save changes" : "Add webhook"}
               onClose={onClose} onSubmit={save} canSubmit={!missing} missing={missing} submitOnEnter>
      <Field label="Address" help="An https address your other system gives you. It must be reachable from the internet.">
        <TextInput autoFocus={!webhook} type="url" inputMode="url" value={url} placeholder="https://example.com/hooks/reliafy"
                   onChange={(e) => setUrl(e.target.value)} />
      </Field>
      <fieldset className="token-scopes">
        <legend>Tell it when</legend>
        {all.map((e) => (
          <Checkbox key={e.type} className="token-scope" checked={events.includes(e.type)} label={e.label}
                    onChange={(ev) => setEvents((cur) => (ev.target.checked ? [...cur, e.type] : cur.filter((x) => x !== e.type)))} />
        ))}
      </fieldset>
    </FormModal>
  );
}

function TurnOn({ webhook, onClose, onDone }) {
  const [from, setFrom] = useState("last");
  return (
    <FormModal title={`Turn the webhook to ${webhook.host} back on`} submitLabel="Turn on" pendingLabel="Turning on…"
               onClose={onClose} onSubmit={async () => { await resumeWebhook(webhook.id, from); await onDone(); }}>
      <fieldset className="token-scopes">
        <legend>What happened while it was {webhook.status === "off" ? "off" : "paused"}</legend>
        <Radio className="token-scope" name="wh-from" checked={from === "last"} onChange={() => setFrom("last")}
               label={<><b>Send it now</b>: carry on from where it stopped, in order</>} />
        <Radio className="token-scope" name="wh-from" checked={from === "now"} onChange={() => setFrom("now")}
               label={<><b>Pass over it</b>: send only what happens from now</>} />
      </fieldset>
    </FormModal>
  );
}

// What was sent to one address, newest first. A row opens to every try and the start of the answer.
function Log({ webhook, all, turn, onTest, onTurnOn, onClose }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState(null);
  const [openRow, setOpenRow] = useState(null);
  const load = useCallback(() => {
    setError(null);
    listWebhookDeliveries(webhook.id).then((d) => setRows(d.deliveries)).catch((e) => setError(e.message));
  }, [webhook.id]);
  useEffect(() => load(), [load, turn]);
  const off = webhook.status === "off";
  return (
    <Card>
      <CardHeader
        title={`Sent to ${webhook.host}`}
        subtitle="Newest first, kept for 30 days."
        actions={(
          <span className="actions">
            <Button variant="secondary" size="sm" onClick={onTest}>Send a test</Button>
            <Button variant="ghost" size="sm" onClick={onClose}>Close</Button>
          </span>
        )}
      />
      {off && (
        <Callout tone="danger" role={null} title="This webhook is off."
                 actions={<Button variant="secondary" size="sm" onClick={onTurnOn}>Turn back on…</Button>}>
          {webhook.reason}
        </Callout>
      )}
      {error ? <LoadFailed error={error} onRetry={load} /> : rows === null ? <Loading /> : rows.length === 0 ? (
        <EmptyState inline>Nothing sent yet. Send a test to check the address answers.</EmptyState>
      ) : (
        <ScrollCue className="usage-table-wrap wh-scroll">
          <table className="table">
            <thead><tr><th>Event</th><th>Result</th><th>Last try</th><th className="num">Tries</th><th>When</th></tr></thead>
            <tbody>
              {rows.map((d) => {
                const state = deliveryState(d);
                const open = d.id === openRow;
                return (
                  <Fragment key={d.id}>
                    <tr className="is-clickable" onClick={() => setOpenRow(open ? null : d.id)}>
                      <td><button type="button" className="link" aria-expanded={open}>{deliveryName(d, all)}</button></td>
                      <td><Chip tone={state.tone}>{state.label}</Chip></td>
                      <td className="text-muted sm">{lastTry(d)}</td>
                      <td className="num">{d.attempts.length}</td>
                      <td className="text-muted sm wh-when">{formatDateTime(d.happened_at)}</td>
                    </tr>
                    {open && (
                      <tr>
                        <td colSpan={5}>
                          <ul className="wh-tries stack gap-1 text-muted sm">
                            {d.attempts.map((a, i) => (
                              <li key={i}>{tryLine(a)}{a.answer && <code className="wh-answer">{a.answer}</code>}</li>
                            ))}
                            <li>Event id <code>{d.id}</code></li>
                          </ul>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </ScrollCue>
      )}
    </Card>
  );
}

const CHECK = `import hashlib, hmac, time

def from_reliafy(secret, headers, body):
    stamp = headers["Reliafy-Timestamp"]
    if abs(time.time() - int(stamp)) > 300:
        return False
    signed = stamp.encode() + b"." + body
    want = "v1=" + hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, headers["Reliafy-Signature"])`;

function HowToCheck() {
  return (
    <Card>
      <Fold title="What your system receives, and how to check it">
        <ul className="wh-how stack gap-1 text-muted sm">
          <li>Each event is a JSON <code>POST</code> with its <code>id</code>, <code>type</code>, <code>created_at</code>, the workspace, and the record in <code>data</code>.</li>
          <li>Answer with a 2xx status within 5 seconds, then do the work. Events come in order, one at a time.</li>
          <li>An event can arrive more than once. Keep the ids you've handled and ignore a repeat.</li>
          <li>What isn't answered is tried again for about 22 hours. After 8 tries the webhook goes off and the workspace's owner is emailed.</li>
          <li>Check the signature on the body exactly as it arrived, before reading it:</li>
        </ul>
        <pre className="token-curl"><code>{CHECK}</code></pre>
      </Fold>
    </Card>
  );
}
