import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { approvals } from "../../api.js";
import { APPROVALS_PATH, STATUS_TONES, answerAs, approvalPath, overtakenText, requestLine, stepText, subjectLink, withdrawText } from "../../approvals.js";
import { dayText } from "../../dates.js";
import { planDraftPath } from "../../maintenancePlans.js";
import { APPROVALS_LABEL } from "../../navigation.js";
import { sentence } from "../../plotTheme.js";
import { useNavCrumbs } from "../../RolesProvider.jsx";
import { approvalsChanged } from "../../useApprovalCount.js";
import { useAskText, useConfirm } from "../ConfirmProvider.jsx";
import LoadFailed from "../LoadFailed.jsx";
import Panel from "../Panel.jsx";
import Button from "../ui/Button.jsx";
import Callout from "../ui/Callout.jsx";
import Card, { CardHeader } from "../ui/Card.jsx";
import Chip from "../ui/Chip.jsx";
import ChoiceChips from "../ui/ChoiceChips.jsx";
import { TextArea } from "../ui/Controls.jsx";
import Field from "../ui/Field.jsx";
import Loading from "../ui/Loading.jsx";
import PageHeader from "../ui/PageHeader.jsx";
import ApprovalSteps from "./ApprovalSteps.jsx";
import "./Approvals.css";

// One request: what was asked, who answers and who has, and what you can do
// with it. Answering is as whoever is signed in; the server checks it.
export default function ApprovalRequest({ id }) {
  const [r, setR] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const crumbs = useNavCrumbs("maintenance");
  const load = useCallback(() => {
    setLoadError(null);
    approvals.get(id).then(setR).catch(setLoadError);
  }, [id]);
  useEffect(() => { setR(null); load(); }, [load]);
  const changed = (fresh) => { setR(fresh); approvalsChanged(); };

  if (loadError) return <div className="app"><LoadFailed what="Couldn't load this request." error={loadError} onRetry={load} header /></div>;
  if (!r) return <div className="app"><Loading card /></div>;
  const to = subjectLink(r.subject);
  return (
    <div className="app">
      <PageHeader crumbs={[...crumbs, { label: APPROVALS_LABEL, to: APPROVALS_PATH }]} title={r.subject.name}
                  badges={<Chip tone={STATUS_TONES[r.status] || "neutral"}>{r.status_label}</Chip>}
                  meta={`${r.kind_label} · sent ${dayText(r.on)} by ${r.asked_by.name}`} />
      <p className="maint-answer">{requestLine(r, { sent: false })}</p>
      {r.why_not_done && <Callout tone="warning" title="Approved, but the change isn't made yet">{r.why_not_done}</Callout>}
      {r.stuck.length > 0 && <Callout tone="warning" title="This waits for someone who can't answer">{r.stuck.join(" ")}</Callout>}

      <div className="stack gap-6">
        <Card as="section" aria-label="What was asked">
          <CardHeader title="What was asked" />
          <dl className="maint-dl">
            <dt>Change</dt><dd>{r.kind_label}{r.done ? " (made)" : r.after ? " (made already, approved after)" : ""}</dd>
            {/* Something new has no record yet: it's titled by what changes, said next. */}
            {(to || !r.says.some((x) => r.subject.name.startsWith(x))) && <><dt>To</dt><dd>{to ? <Link className="link quiet" to={to}>{r.subject.name}</Link> : r.subject.name}</dd></>}
            {r.says.length > 0 && <><dt>What changes</dt><dd>{r.says.map((x, i) => <div key={i} className="appr-said">{x}</div>)}</dd></>}
            {r.draft_id && !r.done && <><dt>What it does</dt><dd><Link className="link quiet" to={planDraftPath(r.draft_id)}>The next 12 months, before and after</Link></dd></>}
            {r.reason && <><dt>Reason</dt><dd className="appr-said">{r.reason}</dd></>}
            {r.facts.length > 0 && <><dt>About it</dt><dd>{sentence(r.facts.join(" · "))}</dd></>}
            <dt>Rules it met</dt><dd>{r.rules.map((x) => x.title).join(" · ")}</dd>
          </dl>
        </Card>
        {r.can.answer.length > 0 && <Answer r={r} onDone={changed} />}
        <Panel.Section page title="Who approves" fold={false} aside={stepText(r) ? <span className="text-muted sm">{stepText(r)}</span> : null}>
          <ApprovalSteps steps={r.steps} />
        </Panel.Section>
        <SoFar r={r} />
        <Sender r={r} onDone={changed} />
      </div>
    </div>
  );
}

// Approve, reject with a reason, or send back with a comment.
function Answer({ r, onDone }) {
  const ways = answerAs(r.can.answer);
  const [as, setAs] = useState(ways[0].value);
  const [text, setText] = useState("");
  const [need, setNeed] = useState(null); // what the comment is needed for
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(null);
  const send = async (answer) => {
    if (answer !== "approve" && !text.trim()) {
      setNeed(answer === "reject" ? "Say why you're rejecting it, so whoever sent it knows what to do."
        : "Say what should change, so whoever sent it knows what to do.");
      return;
    }
    setBusy(answer);
    setError(null);
    try {
      onDone(await approvals.answer(r.id, { answer, text: text.trim(), forPerson: as || undefined }));
    } catch (e) {
      setError(e.message);
      setBusy(null);
    }
  };
  return (
    <Card as="section" aria-label="Your answer">
      <CardHeader title="Your answer" />
      <div className="stack gap-3">
        {ways.length > 1 ? (
          <Field label="Answer" as="fieldset"><ChoiceChips options={ways} value={as} onChange={setAs} label="Answer as" /></Field>
        ) : ways[0].value && <p className="m-0">{ways[0].label}, while they're away.</p>}
        <Field label="Comment" optional error={need} help={r.can.send_back ? "Needed to reject it or send it back." : "Needed to reject it."}>
          <TextArea rows={2} maxLength={2000} value={text} onChange={(e) => { setText(e.target.value); setNeed(null); }} />
        </Field>
        {error && <Callout tone="danger">{error}</Callout>}
        <div className="actions">
          <Button onClick={() => send("approve")} disabled={!!busy}>{busy === "approve" ? "Approving…" : "Approve"}</Button>
          {r.can.send_back && <Button variant="secondary" onClick={() => send("send_back")} disabled={!!busy}>{busy === "send_back" ? "Sending…" : "Send back"}</Button>}
          <Button variant="danger" onClick={() => send("reject")} disabled={!!busy}>{busy === "reject" ? "Rejecting…" : "Reject"}</Button>
        </div>
      </div>
    </Card>
  );
}

// The answers given and the reminders, in the order they came.
function SoFar({ r }) {
  const lines = [
    ...r.answers.map((a) => ({ on: a.on, at: a.at, text: `${a.said} by ${a.by.name}${a.for ? ` for ${a.for.name}` : ""}`,
      more: [a.text, a.late && "This came after it was decided, so it changed nothing."].filter(Boolean).join(" ") })),
    ...r.reminders.map((x) => ({ on: x.on, at: `${x.on}T00`, text: `Reminder due for ${x.people.join(", ")}` })),
    ...(r.withdrawn ? [{ on: r.withdrawn.on, at: r.withdrawn.at, ...(r.withdrawn.itself
      ? { text: "Withdrawn", more: `${sentence(overtakenText(r))}, so what it asked for can't be done any more.` }
      : { text: `Withdrawn by ${r.withdrawn.by.name}`, more: r.withdrawn.reason }) }] : []),
  ].sort((a, b) => (a.at < b.at ? -1 : a.at > b.at ? 1 : 0));
  if (!lines.length) return null;
  return (
    <Panel.Section page title="So far" fold={false}>
      <ul className="appr-rules">
        {lines.map((l, i) => (
          <li key={i} className="appr-rule"><div className="appr-rule-text">
            <span>{l.text}, {dayText(l.on)}</span>
            {l.more && <span className="text-muted sm appr-said">{l.more}</span>}
          </div></li>
        ))}
      </ul>
    </Panel.Section>
  );
}

// What whoever sent it (or an administrator) can do.
function Sender({ r, onDone }) {
  const confirm = useConfirm();
  const askText = useAskText();
  const navigate = useNavigate();
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const { withdraw, ask_again: again, retry } = r.can;
  if (!withdraw && !again && !retry && !r.why_not_again) return null;
  const run = async (what) => {
    setBusy(true);
    setError(null);
    try { onDone(await what()); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const onWithdraw = async () => {
    if (await confirm({ title: "Withdraw this request?", body: withdrawText(r),
      confirmLabel: "Withdraw", cancelLabel: "Keep it" })) run(() => approvals.withdraw(r.id, ""));
  };
  const onAgain = async () => {
    const reason = await askText({ title: "Send it again", label: "Reason", value: r.reason, confirmLabel: "Send",
      body: "It starts again from the first step, with the rules as they are today." });
    // It's a new request, with an address of its own.
    if (reason != null) run(async () => { const sent = await approvals.askAgain(r.id, reason); navigate(approvalPath(sent.id)); return sent; });
  };
  return (
    <div className="stack gap-2">
      {error && <Callout tone="danger">{error}</Callout>}
      {r.why_not_again && <p className="m-0">{r.why_not_again}</p>}
      {(withdraw || again || retry) && <div className="actions">
        {retry && <Button onClick={() => run(() => approvals.retry(r.id))} disabled={busy}>Try the change again</Button>}
        {again && <Button variant="secondary" onClick={onAgain} disabled={busy}>Send again…</Button>}
        {withdraw && <Button variant="secondary" onClick={onWithdraw} disabled={busy}>Withdraw…</Button>}
      </div>}
    </div>
  );
}
