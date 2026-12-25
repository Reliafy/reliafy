# NeedsApproval

What a save becomes when one of the team's approval rules covers it. One dialog for the whole app, over whatever is open. A page never draws its own, and doesn't check for rules: any request that comes back held opens it (`approvalAsk.js`, called by `request()` in `api/core.js`).

## What it shows

**This needs approval**, a [`FormModal`](FormModal.md):

- Who must say yes, in order, and that nothing has been changed yet.
- What would change, a line each: six, then "and 4 more".
- The team's rule or rules, quietly. Where one starts at a cost and a job is being closed, the job's cost under it, and that with any labour at private rates it reaches the rule's amount: the sentence the server gives (`cost_note`), the same whether there is such labour or not. Never work out or show the full figure.
- A reason, optional, already holding the one the change came with (a deferral's "Why"). It's shown to whoever approves.
- Only where the rules allow it, when to do it, as [`ChoiceChips`](ChoiceChips.md): **Once it's approved**, or **Now, approve it after**. The one submit follows the choice: "Send for approval" or "Do it now".
- A change to the same thing waiting already: a warning `Callout` with a link to that request. The submit is greyed, and says why.

**Cancel** goes back to the form as it was, with the refusal in its usual error place. **Send** ends on **Sent for approval**: who it waits for, and a link to the request. The page behind is read again, so the form closes, the old values show, and [`ApprovalLine`](#approvalline) says what waits.

## What a page has to do

Nothing, when its save is one request, or goes through `FormModal`, `useSendOnce` or `useConfirm`'s `run`. Everything sent between the start and end of those is one save: it's asked about once, and goes as one request, however many calls it takes.

A save of several requests that goes through none of them says where it starts and ends:

```jsx
await asOneSave(async () => {
  for (const w of writes) await updateMaintenanceTask(w.id, w.body);
});
```

A panel that says "Saved" or offers the next step puts that in a function its submit resolves to (`useSendOnce`): it runs when the save is over, and not when it went for approval instead. After **Do it now** the page is read again, except under a form with such a function: drawing the page afresh would throw its next step away. That step reads the page again when it ends, as it does after any save.

Once it has been sent, `asOneSave` throws `SentForApproval`, so "Saved" isn't said and the new record isn't opened.

## ApprovalLine

`<ApprovalLine about={task.id} at={task} />`, at the top of a task, a package, a job or a request: what waits (an info `Callout`, linked to the request), then how the latest request ended ("Approved by Eli Fox, 4 Jan 2027: …"), with the earlier ones a press away. It draws nothing for a record nobody was ever asked about, and reads nothing for a team with no approvals. It has `space-3` above and below, as a `Callout` has, and in a pane the pane's own gap.

One that closed by itself, as something else settled what it asked for, says so in the same line: "Approval withdrawn: request #12 was declined by Sam Lee, 4 Jan 2027." One somebody took back stays "Withdrawn". Both come from `requestLine` (`approvals.js`): don't word it again.

Where only one such change can ever be made (a request's job), its button is greyed while one waits, with a `Reason`. Any other answer withdraws the one waiting, so its dialog (or a confirm, for an answer with no form) says so first.

## Don't

- Catch a held change in a page, or say "needs approval" beside a button before it's pressed: whether a rule covers it depends on what changed. A draft is the exception. Its page has worked that out already, and says who will be asked.
- Say "saved" or "done" of something that waits.

Source: `frontend/src/components/approvals/NeedsApproval.jsx`, `ApprovalLine.jsx`, `frontend/src/approvalAsk.js`.
