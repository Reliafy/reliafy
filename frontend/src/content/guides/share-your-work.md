---
title: "Share models and diagrams with other people"
task: "How do I show a colleague my analysis, or work on it as a team?"
category: "Getting started"
prerequisites: "Something saved — a model, diagram, or analysis."
related_href: "/models"
related_label: "Open saved models"
order: 45
---

An analysis nobody sees doesn't change a maintenance decision. Reliafy has three
ways to get your work in front of other people, and they suit genuinely different
situations.

## A public link — for people who don't have Reliafy

Open any saved model, diagram, or analysis and choose **Share**: on a model's
page it's a button at the top right; elsewhere it's in the **⋯** menu there. Under **Public links**, give the link a label if
you like ("for the client"), choose when it **Expires**, and press **Create public
link**. You get a URL that anyone can open, with no account and no sign-in,
showing a read-only view of the result, with the analyses it relies on. A link
that expires says so at the top of the page: *Link expires on 13 Dec 2026*.

The page shows some of the data behind the result, not only the figures. A life
model's **Data** tab lists the time of each failure; a dataset's page has its
rows, up to the first 1,000; a forecast lists its items by name. The dialog says
which before you make the link.

A block diagram's Share also has **Running time on the shared page**: the time
its reliability is shown at. Type another and press **Show this time**, before or
after you make the link.

A link shows the result as it is now, not as it was when you sent it: refit the
model and the page shows the new numbers. So a shared model gives the date at the
top too, *Figures last changed 22 Dec 2026*. A new name doesn't move it. A model
saved before Reliafy kept that date shows the day it was saved. A block diagram
gives when it was last edited, to the minute, on its own page and in a report: a
report's own date doesn't move when a diagram in it does.

![The Share dialog: create a public link, or share with a colleague by email](/guides/img/share-01-dialog.png)

This is the right choice for a contractor, a vendor, a regulator, or anyone else
who is never going to create an account. It's also the answer to "can you send me
the report" — the link *is* the report, and unlike a PDF it doesn't go stale in
someone's inbox: reopen it later and it reflects the current state of the
analysis.

A shared model leads with two lives in words, the age **1 in 10 failed by** (the B10
life) and the **average life**, then opens on its **Calculator**, the reliability by age,
with the probability plot a tab away. The page also shows the data the model was fitted to.

Treat the URL as the access control. Anyone holding it can view, so share it as
deliberately as you'd share the file itself. For something sensitive, tick **Require
password** and type one, or leave it blank and Reliafy makes one and shows it
once. Send the password separately from the link (the link by email, the
password by message). Each link
can be revoked on its own, and you can make several, one per audience.

### Several items on one page: a report

When the story needs more than one item — the fitted model, the diagram built
on it and the replacement interval that follows — put them in one report. In
the Share dialog, choose **Send it with a note, in a report…** beside **Create public
link**: Reports opens on a new report with that item in it (or choose **Add it to** an existing one). Give the report a
**Title** and an **Author or organisation**, write an **Introduction**, and add
the other items under **Sections** with **Add an item**: type part of a name in
the search box or pick a kind (each item shows its kind and when it was saved),
then **Add**. **Rename** gives an item of yours a clearer name on the spot.
A report can hold models of every kind (accelerated life included), block
diagrams, fault trees, reliability and maintainability predictions, forecasts,
analyses and datasets. Give each an optional note, reorder them with the arrows, then
**Save report**. On the shared page a model leads with its answer line: its
figures and bounds, labelled. Two or more block diagrams come first side by side:
their figures, the blocks that differ and their reliability curves on one chart. A
diagram whose blocks say where their figures came from lists those sources under
its result.

Nothing is public until you create a link: once the report is saved, **Share**
beside its title (or **Share…** in its **⋯** on Reports) makes a public link the
same way, and the page is laid out ready to print. **Draft notes** has the assistant word the introduction from the
items' saved figures (it uses AI credits); read it through before publishing,
and it flags any figure it can't find in the saved results.

### An issue: a copy that doesn't change

A report and its link always show the latest version. To be able to open exactly
what you sent, issue the report: open it on [Reports](/reports), press **Issue…**,
type a note if you like and press **Issue**. Reliafy keeps the page as it reads
then, with the next issue number and today's date.

A report's issues are listed above it, each with its date, who issued it and its
note. An issue opens headed by its number, date and note, on screen and on paper.
**Share** there makes a link that always shows that issue; the report's own link
stays live. The Share box says which of the two a link opens.

Once something in the report has changed, it says **Changed since issue 2** and
names what: its words, an item added or taken out, a refitted model, an edited
dataset or diagram. Running a simulation again on the same diagram doesn't count.
Search the Reports list for an issue's title or note to find the report it came
from, whatever the report is called now.

An issue isn't an approval or a sign-off. It says who issued it, on the report and
on the issue in the app; its link and its printout don't. If somebody has to
approve or sign, have them sign the printed issue.

An issue keeps its own copy of the data, so deleting a model or a dataset doesn't
take it out of an issue. The question before one is deleted names the issues that
keep it. Deleting the issue does (**Delete…** in its **⋯**): its
links stop working and its number isn't used again. Deleting a report deletes its
issues too. Nothing in an issue is worked out again, so its Calculator reads the
curves it kept and offers no new confidence bounds.

Issuing is part of Pro. If Pro ends, the issues you've made still open, their links
still work, and you can still delete them. In a team, any member who can edit the
report can issue it. A team is read-only once its owner's Pro has ended: its issues
still open, and can be deleted when it's renewed.

### Everything you've shared, in one place

[Reports](/reports) in the menu lists your reports (open one to read it as its
readers will, with **Share** and **Print**, or switch to **Edit** to change it; **New report**
starts one there), your saved analyses, and every live
share link with what it shows, so you can see at a glance what's out there.
Read here and printed, a fleet forecast's section also has its cost and planned
replacements by year. The report's public link leaves that table out, as the
forecast's own link does.

Reading a report here, each section has **Open ›** beside its kind: it opens
the model (or diagram, analysis, dataset) the section came from, to check a
figure or work from it. The shared page and the printout leave it out.
Reports belong to the workspace they're made in: in a team workspace you see
that team's reports, which every member can read. Public links are for items
in your Personal workspace for now.

A public link to a model or a diagram also offers **Download as Python** (in the **⋯** menu on a
model), so the person you share it with can rerun it without an account.


## Reproduce a number later

For an audit, or a file you'll be asked about in two years, keep the script with the figure. On a saved
model, **Download as Python** (in the **⋯** menu) gives a file that holds the data the model was fitted to,
makes the same fit and prints the same numbers with their bounds. It also prints the reliability at the time
you last asked for in the Calculator. The first lines name the SurPyval version to install, so it can be run
again without Reliafy.

A public link isn't that record: it always shows the latest version. For a page kept as it was,
[issue the report](#an-issue-a-copy-that-doesnt-change).

## Sharing with a named person — for a specific colleague

In the same dialog, under **By email**, **Share with (email)** shares that one artifact with someone
by email address. They see it, view-only, inside their own Reliafy account.

This suits the one-off: a colleague who needs to review your bearing model, but
who shouldn't be pulled into your whole workspace. If they don't have an account
yet, creating one with that email address picks up the share automatically.

## A team workspace — for people you work with continuously

The other two are for showing finished work. A **team** is for doing work
together.

Create one from the workspace switcher at the top right (**＋ New team…**), and everything created
inside it belongs to the team rather than to you — datasets, models, diagrams,
analyses. Members see it all, and the switcher moves you between your personal
workspace and any teams you belong to.

Invite people from the [team's settings](/team) by email address. They join when they
accept the invitation, signed in with that address (the invitation waits in
their Settings, and in a new account made with that address); until then you
see the address and "Pending".

This is what you want when reliability is a shared responsibility: the models
outlive whoever built them, and the person covering next month doesn't have to
ask you to re-send anything.

A note on plans: creating a team and editing team content needs Pro, but invited
members can view team content on a free account. So a Pro engineer can bring in
as many reviewers as they like without everyone needing a plan.
[Work as a team](/guides/work-as-a-team) walks through creating a team,
inviting people and what each member can do.

## Copying an ID

Every saved artifact has an ID: **⋯ → Copy ID** on its page copies it. That's
what you use with the [API](/api-docs/tools) or the Python client to fetch a specific
model programmatically — useful when you're pulling results into a notebook, a
report, or another system. [Use Reliafy from scripts](/guides/use-the-api-and-cli)
walks through it.

## Which one to use

Roughly:

- **Public link** — someone outside your organisation, or anyone who won't sign
  in.
- **Direct share** — one named colleague, one artifact, view-only.
- **Team** — ongoing shared ownership of a body of work.

Public links and direct shares are both read-only. If you want someone to *edit*,
that's a team.
