import { useCallback, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { setApprovalDialog } from "../../approvalAsk.js";
import { approvalPath, moreText } from "../../approvals.js";
import { planDraftPath } from "../../maintenancePlans.js";
import { approvalsChanged } from "../../useApprovalCount.js";
import Modal from "../Modal.jsx";
import Button from "../ui/Button.jsx";
import Callout from "../ui/Callout.jsx";
import ChoiceChips from "../ui/ChoiceChips.jsx";
import { TextArea } from "../ui/Controls.jsx";
import Field from "../ui/Field.jsx";
import FormModal from "../ui/FormModal.jsx";
import "./Approvals.css";

// What a save becomes when a team's rule holds it: "This needs approval", over
// whatever is open, once for the whole app (approvalAsk.js calls it). Guideline:
// docs/design-system/components/NeedsApproval.md.
//   onChanged()  the page behind is to be read again: what it was saving waits,
//                or has been made since it was drawn
export default function NeedsApproval({ onChanged }) {
  const [shown, setShown] = useState(null); // {id, held, resolve, from}
  const [outcome, setOutcome] = useState(null); // {request} or {why, draftId}
  const now = useRef(null);
  const queue = useRef([]);
  const count = useRef(0);
  const navigate = useNavigate();
  const location = useLocation();
  const live = useRef({});
  live.current = { navigate, onChanged, at: { path: location.pathname + location.search + location.hash, state: location.state } };

  const show = useCallback((item) => {
    now.current?.release?.();
    now.current = item;
    setShown(item);
  }, []);
  const close = useCallback(() => {
    const was = now.current;
    show(queue.current.shift() || null);
    return was;
  }, [show]);
  useEffect(() => setApprovalDialog({
    ask: (held) => new Promise((resolve) => {
      count.current += 1;
      const item = { id: count.current, held, resolve, from: now.current?.from || live.current.at };
      // Already answered and being sent: this is that one asked again.
      if (!now.current || now.current.answered) show(item);
      else queue.current.push(item);
    }),
    done: () => { close(); },
    // Made at once: the form ends as after any save, then the page is read again (what it read while
    // saving was from before). Not under a form with a next step: that would throw the step away with the
    // form still open. The step reads the page again itself, as after a save no rule holds.
    made: (next) => { close(); approvalsChanged(); if (!next) setTimeout(() => live.current.onChanged()); },
    sent: (request) => end({ request }),
    failed: (why, draftId) => end({ why, draftId }),
  }), [close]); // eslint-disable-line react-hooks/exhaustive-deps
  // Nothing was made: back to where it was asked for, if saving closed that or went on to a new record's
  // page. The browser's own address says so: it can be ahead of what's drawn. At once, so nothing the page
  // behind was still waiting for closes what it goes back to.
  const end = (what) => {
    const { from } = close() || {};
    const { pathname, search, hash } = window.location;
    flushSync(() => {
      setOutcome(what);
      if (from && from.path !== pathname + search + hash) live.current.navigate(from.path, { replace: true, state: from.state });
      live.current.onChanged();
    });
    approvalsChanged();
  };

  return (
    <>
      {shown && (
        <Ask key={shown.id} held={shown.held}
             onCancel={() => { const { resolve } = close(); resolve(null); }}
             onAnswer={(answer) => new Promise((release) => {
               Object.assign(shown, { answered: true, release });
               shown.resolve(answer);
             })} />
      )}
      {outcome?.request && <SentModal request={outcome.request} onClose={() => setOutcome(null)} />}
      {outcome?.why && <NotSentModal {...outcome} onClose={() => setOutcome(null)} />}
    </>
  );
}

const SHOWN = 6;

function Ask({ held, onCancel, onAnswer }) {
  const [reason, setReason] = useState(held.reason || "");
  const [how, setHow] = useState("send");
  const already = held.waiting;
  return (
    <FormModal title="This needs approval" submitLabel={how === "now" ? "Do it now" : "Send for approval"}
               pendingLabel={how === "now" ? "Saving…" : "Sending…"} canSubmit={!already}
               missing={already ? "One change at a time: withdraw that request to send another." : null}
               onClose={onCancel} onSubmit={() => onAnswer({ how, reason: reason.trim() })}>
      <p className="m-0"><strong>{held.who}</strong> must approve it first. Nothing has been changed yet.</p>
      {already && (
        <Callout tone="warning" title="A change to this waits already">
          <Link className="link" to={approvalPath(already.id)} onClick={onCancel}>{already.kind_label}, sent by {already.asked_by.name}</Link>
        </Callout>
      )}
      {held.says.length > 0 && (
        <div><p className="field-label m-0">What changes</p><Says says={held.says} /></div>
      )}
      <p className="text-muted sm m-0">{held.rules.length > 1 ? "Your team's rules" : "Your team's rule"}: {held.rules.map((r) => r.title).join(" · ")}</p>
      {held.cost_note && <p className="text-muted sm m-0">{held.cost_note}</p>}
      {!already && (
        <Field label="Reason" optional help="Shown to whoever approves it.">
          <TextArea autoFocus rows={2} maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
      )}
      {!already && held.now && (
        <Field label="When" as="fieldset" help={how === "now" ? "It's done straight away. If it's rejected, that's recorded, and nothing is undone." : null}>
          <ChoiceChips label="When" value={how} onChange={(v) => setHow(v || "send")}
                       options={[{ value: "send", label: "Once it's approved" }, { value: "now", label: "Now, approve it after" }]} />
        </Field>
      )}
    </FormModal>
  );
}

function Says({ says }) {
  return (
    <ul className="appr-says">
      {says.slice(0, SHOWN).map((x, i) => <li key={i} className="appr-said">{x}</li>)}
      {says.length > SHOWN && <li className="text-muted">{moreText(says.length - SHOWN)}</li>}
    </ul>
  );
}

function SentModal({ request, onClose }) {
  return (
    <Modal title="Sent for approval" onClose={onClose} footer={<Button onClick={onClose}>Done</Button>}>
      <div className="rcm-form">
        <p className="m-0">It waits for <strong>{request.waiting_for}</strong>. Nothing changes until it's approved.</p>
        {request.says.length > 0 && <Says says={request.says} />}
        <p className="m-0"><Link className="link" to={approvalPath(request.id)} onClick={onClose}>See the request</Link></p>
      </div>
    </Modal>
  );
}

// The save is over and its form is gone, so what it held is kept as a draft.
function NotSentModal({ why, draftId, onClose }) {
  return (
    <Modal title="It wasn't sent for approval" onClose={onClose} footer={<Button onClick={onClose}>Done</Button>}>
      <Callout tone="danger">{why}</Callout>
      <p>Nothing has been changed. What you were saving is kept as a draft: <Link className="link" to={planDraftPath(draftId)} onClick={onClose}>open the draft</Link> to
        send it.</p>
    </Modal>
  );
}
