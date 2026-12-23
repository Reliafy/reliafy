---
title: "Work as a team: create one, invite people, change the owner"
task: "How do I set up a shared workspace where colleagues work on the same models, or hand over a team to someone else?"
category: "Getting started"
prerequisites: "A Pro plan to create a team. The people you invite can join on a free account."
related_href: "/team"
related_label: "Open team settings"
order: 46
---

A **team** is a shared workspace. Everything made inside it belongs to the team
rather than to one person: datasets, models, diagrams, strategy analyses,
fleets and RCM studies. Everyone in the team sees all of it, so the work
outlives whoever built it, and the person covering next month doesn't have to
ask anyone to send anything.

Your **personal** workspace stays private. You move between it and your teams
with the workspace menu at the top right.

If you only want to show one finished result to someone, a team is more than
you need: send a share link instead (see
[sharing your work](/guides/share-your-work)).

## Create a team

Open the workspace menu at the top right (it reads **Personal**) and choose
**＋ New team…**. Give it a **Team name** and press **Create team**. Reliafy
switches you into the new team's workspace and opens its settings.

![The workspace menu: your personal workspace, your teams, and New team](/guides/img/team-01-switcher.png)

Creating a team needs a Pro plan. On the Free plan the dialog says so and offers
the upgrade instead.

The [team page](/team), opened while you're in your personal workspace, also
offers **Create a team**, and switches you into any team you already belong to.

<a id="invite-people"></a>

## Invite people

In the team's settings (the gear beside the workspace menu), type a colleague's
address under **Invite by email** and press **Invite**.

![The team's settings: members, a pending invitation, and the time zone](/guides/img/team-02-members.png)

The invitation shows as **Pending** until they accept it. They get an email,
and a **Team invitation** chip appears at the top of Reliafy when they sign in
with that address. It opens Home, where they accept or decline (**Settings**
has the invitation too). If they don't have an account yet, the invitation
waits for one made with that address.

Nobody joins a team without accepting. An invitation only works for the address
it was sent to, and that address must be verified. To withdraw an invitation
before it's accepted, open the **⋯** menu on its row and choose **Cancel
invitation…**.

## Roles: owner and member

A team has two roles.

| | Owner | Member |
|---|---|---|
| See everything in the team workspace | Yes | Yes |
| Create and edit in the team workspace | Yes | With their own Pro plan |
| Delete items in the team workspace | Yes | With their own Pro plan |
| Invite people, cancel invitations | Yes | No |
| Remove members | Yes | No |
| Rename the team, set its time zone | Yes | No |
| Make another member the owner | Yes, if they accept | No |
| Leave the team | Once someone else is the owner | Yes |
| Delete the team | Yes | No |

The person who creates the team is its owner, until they
[hand it to another member](#hand-a-team-to-someone-else).

**Editing needs Pro; viewing doesn't.** A member on a free account can open
everything in the team, but not change it. Their row in the member list shows a
**View only** chip, and so does the top of the page while they're in the team.
So a Pro engineer can bring in reviewers without everyone needing a plan.

**Deleting is part of editing.** Anyone who can edit in the team can delete any
item in it, whoever made it: the owner, and every member with their own Pro
plan. A deleted item is gone for everyone in the team, and there's no bin to
bring it back from. A member who should only look can stay on a free account.

While the owner has no Pro, the whole team is read-only for everyone. Nothing is
deleted, and it opens again as soon as they have Pro.

## Work in the team

Switch to the team in the workspace menu. Every list and page now shows the
team's work, not your own, and the samples aren't listed there. Anything you create there belongs to the
team.

Things a team does differently from your personal workspace:

- **No share button.** Team items are already shared with the team. To publish
  a read-only link for someone outside it, make the item in your personal
  workspace.
- **Who changed what.** Saved items say who edited them last. If two people
  edit the same diagram at once, the second save is refused rather than
  overwriting the first, and offers to reload the latest version.
- **What changed.** The **What changed** panel on Home, and its
  **[See all changes](/changes)** page, list what changed in the workspace over the last 30
  days, the last 7 days or since your last visit: new and edited items with who
  edited them, refits whose answer moved, forecasts that moved, alerts that
  fired, and RCM evidence that changed. Each figure comes from what Reliafy
  stores; nothing is estimated.
- **Time zone.** The owner sets the team's **Time zone** in its settings, so
  "today" means the same day for everyone in the team. Not set, it's UTC.

Your personal items don't move into a team, but you can copy them there:

- **A dataset or a model:** in your personal workspace, open the dataset and
  choose **Add to library…** beside its main action; **With its models** adds the
  models fitted to it too. A model on its own has **Add to library…** in its
  **⋯** menu. Switch to the team, open that
  [library](/guides/build-and-share-a-library) under **[Libraries](/libraries)**
  and choose **Use this data** or **Use this model** on it. Your own
  libraries are listed for you in every team you're in, folded under **From your
  other workspaces**. Your teammates see one only if you share it. A copied model
  brings the failure times it was fitted to with it.
- **A block diagram:** open the **⋯** menu in its toolbar and choose **Download as
  RePyability JSON**. Switch to the team and
  [import the file](/guides/import-a-diagram). Copy the saved models its blocks
  use first: a block is linked to the team's model of the same name and
  parameters, and the import notes name any block that has none.

<a id="hand-a-team-to-someone-else"></a>

## Hand a team to someone else

A team can change owner. So work that will belong to someone else in the end,
such as a client you're advising, can be built in your team and handed over. The
new owner has to be a member of the team already, and has to accept.

**If you own the team:**

1. Open the team's settings. If the person isn't in the team yet,
   [invite them](#invite-people) and wait until they've joined.
2. Open the **⋯** menu on their row and choose **Make owner…**. The box says
   what changes for each of you.
3. Press **Send the offer**. The page then says it's waiting for their answer.
   You're still the owner until they accept, and **Take the offer back** ends
   it. A team can be offered to one person at a time.
4. Once they accept, you're a member. If you've finished there, choose **Leave
   team** in the **⋯** menu at the top of the page.

**If you're asked to be the owner:**

1. You get an email, and a **Team offer** chip appears at the top of Reliafy when
   you sign in. It opens Home, where the offer says who asks you and what an
   owner does. It's on the team's page too.
2. Choose **Accept** or **Decline**. Only you can answer, and nothing changes
   unless you accept.

Everything in the team stays where it is, and invitations already sent still
work. The old owner's personal workspace and libraries stay with them.

**What Pro means here.** A team is read-only while its owner has no Pro. You can
still hand it to someone without it. You're both told first that the team will
be read-only for everyone until they have Pro, and it opens as soon as they do.
The owner's Pro covers the owner alone: each other member who edits needs their
own, and viewing is free.

Or start in a team of theirs: they create it on their own Pro plan and invite
you, and you leave it when you're done.

## Leave, remove or delete

- **Leave a team:** in its settings, open the **⋯** menu and choose **Leave
  team**. You lose access to its workspace. Everything in it stays with the
  team, what you made included. The owner can leave once
  [another member is the owner](#hand-a-team-to-someone-else).
- **Remove a member:** the owner opens the **⋯** menu on their row and chooses
  **Remove from team…**. They lose access straight away, and what they made in
  the team stays there. You can invite them again later.
- **Delete the team:** the owner opens the **⋯** menu, chooses **Delete team**,
  and types the team's name to confirm. This permanently deletes the team and
  **every item in its workspace**, for all members. It can't be undone.

## Where to go next

For the other ways to show work to people (a public link, or one item shared
with a named person), see [sharing your work](/guides/share-your-work).

A team workspace suits work that lasts: an
[RCM study](/guides/rcm-study) several engineers maintain, or a
[fleet forecast](/guides/forecast-fleet-failures-and-spares) the whole
reliability group checks each month.
