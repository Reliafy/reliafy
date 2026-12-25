---
title: "Have maintenance changes approved first"
task: "How do we make some changes to our maintenance wait until the right people have said yes?"
category: "Maintenance strategy"
prerequisites: "A team workspace. In a personal workspace there's nobody else to ask."
order: 29
# Reliafy Maintenance is operators-only for now: this guide is linked from the
# Maintenance pages themselves and stays out of the index until Maintenance opens.
hidden: true
---

Your team decides which changes wait, and whose yes they need. Until you add a
rule, nothing waits and nobody is asked.

The rules are in the team's settings (the gear beside the workspace menu), under
**Approvals**. The team's owner sets them up; where your organisation runs its
own copy of Reliafy, an administrator does, on the **Organisation** page.
Everyone in the team can read them.

## Make a group

A **group** is a name and the people in it, such as Operations supervisors.
Choose **Add a group**, name it and tick the people. Someone can be in several.
A group is separate from what a person may change in the workspace: someone who
can only view it can still be asked to approve.

A rule can also ask people by name, without a group.

A work order can be given to a group too. It's then in the **My work** of
everyone in it, until one of them takes it.

## Add a rule

Choose **Add a rule**. A rule has four parts:

- **What waits:** changing a plan, deferring a visit, skipping a visit, going
  past a limit, changing or retiring a legal or safety task, closing a job, or raising a job from a request.
- **When:** at an asset or place and everything in it, for tasks required by
  law, for tasks that prevent a safety or environmental failure, from a cost
  up, or from a number of days deferred. All you fill in must be true. Leave it
  empty for every such change. A rule that starts at a cost doesn't hold a change
  with no known cost. A job's cost counts all its hours, those at private rates
  too, but the figure shown never has those in it. The request always says it in
  the same words: "with any labour at private rates it reaches this rule's
  $5,000".
- **Who approves:** up to five steps, in order. Each asks a group or named
  people, and needs any one of them, all of them, or as many as you say.
- **Options:** whether someone may approve their own change (no, unless you say
  so), when to remind, a second group to ask if nobody answers, and whether the
  change may be made now and approved after.

When several rules cover one change, all of them apply. A group two rules ask
is asked once.

**Try it** shows who would be asked about a made-up change, before you save the
rule. A rule nobody could ever meet isn't saved, and the message says why.

## Make a change that needs approval

Make it as you always do. If a rule covers it, saving says **This needs
approval**, with who would be asked and what would change. Nothing has been
changed at that point.

- **Send for approval**, with a reason if you like. Everything in that save goes
  as one request, and the page shows what waits.
- **Cancel** goes back to what you typed.
- Where the rule allows it, choose **Now, approve it after**. It's done straight
  away, and a rejection is recorded without undoing it.

While a deferral waits, the visit stays due on its first date, so the work goes
on. Raising a task's job yourself for a date after its visit is a deferral too:
the job is raised once it's approved. While a plan change waits, the plan stays as it was. One change to a task
waits at a time: withdraw the request to send a different one.

Closing a job can also change what the next one counts from. That part is a plan
change, so with a rule on plan changes the close waits with it. Leave it as it
is to close the job now, and change it on the task.

With a rule on closing jobs, answers on the checklist and when the asset was
stopped are saved as you give them. What was done, what failed and why wait with
the close. Correcting a close, or opening a closed job again, waits for the same
people.

A draft of plan changes works the same way. **Issue** it, and if a rule covers
anything in it, the whole draft is sent.

## Changing the rules

Changing a rule affects new requests only. One already sent keeps the steps it
was sent with, until it's sent again: that asks everyone today's rules name, for
everything in it by then. **Who changed the rules** lists every change, before and after.

## Answer a request

What waits for you is on **Home** under **Waiting for me**, and on
**Approvals** in the Maintenance menu, with a count. Open a request to see what
changes, why, and who has answered.

- **Approve** it. On the last yes the change is made, in the name of whoever sent
  it. The task, package or job shows who approved it and when.
- **Reject** it, with a reason. That ends it.
- **Send back** with a comment, so whoever sent it can change it and send it
  again.

Maintenance goes on as it was while a change waits. No answer is never a yes:
a request waits until someone answers it or whoever sent it withdraws it. A
single change to the plan goes with its request: make it again if it's still
wanted. A draft stays, to be sent again.

A request is withdrawn by itself when something else settles it: a job for a
problem somebody reported, once that's declined, marked done or added to another
job. It says so: "Withdrawn: request #12 was declined by Sam Lee".

Only a person signed in to Reliafy can answer. A script or an assistant can
send a change for approval, never approve one.

## When someone is away, or leaves

Under **While someone is away**, name a stand-in for yourself between two
dates. Their answer is recorded as theirs, for you: "Approved by Sam for Alex".
A stand-in can't approve their own change that way.

Someone who leaves the team isn't asked any more. If that leaves nobody to
answer, the request still waits, and the owner sees it under **Nobody can
answer**: add someone to the group, or send the request again with today's
rules.

## If an approved change can't be made

The plan can change while a request waits. If somebody has changed the same
thing meanwhile, the request says so and none of it is made. Open its draft to
see what changed, choose **Preview it again with these in**, then **Make it now**;
it needs no new approval. If you change what's in the draft, it does.

Approvals record who said yes to what, and when. They aren't a certified
electronic signature.
