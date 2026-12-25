---
title: "Show an auditor that work required by law was done"
task: "Which work does a law require, when was it last done, by whom, with what result, where is the proof, and what's overdue?"
category: "Maintenance strategy"
prerequisites: "A task whose source is Law, regulation or standard."
order: 31
# Reliafy Maintenance is operators-only for now: this guide is linked from the
# Maintenance pages themselves and stays out of the index until Maintenance opens.
hidden: true
---

**Maintenance › Required by law** lists every task a law, a regulation or a
standard requires, on every asset and place. Each row says which law, how often,
when it was last done and by whom, the result, the proof, and when it's next due.

A task is on the list when **Where it comes from** says **Law, regulation or
standard**. Say which one under **Reference**: it's shown on the list, on the
job and on the printed sheet. Retired tasks, and tasks on something retired, are
left out.

## Read the list

Overdue tasks come first, then the ones that failed, then certificates that have
run out, then the rest by when they're next due. The line above the list counts
each. Narrow it to a place with **In**, to one kind of trouble with **Show**, or
search for a task, a law, an asset, an inspector or a certificate's number.

- **Failed** stays until a later inspection passes. A later job closed with no
  result doesn't clear it.
- **No proof yet** means the last job has no file, no link and no certificate
  number.
- **Not said** means the job was closed without who inspected it or the result.
  That happens when it's closed from a phone, a script or an import that doesn't
  ask, or before December 2026.
- **No work order** means the task was marked as done some other way, such as an
  import, so there's nowhere to keep the result. Raise a job, give it the day
  the work was really done, and close it with the result.

A task on something out of service, or in a paused package, stays on the list
and isn't overdue.

**Export to Excel** downloads every task that matches, not only the ones shown,
with the jobs' numbers and the names of the files.

## Close a job that a law requires

The job says **Required by law** beside its title. When you close it, it asks:

1. **Who inspected or did it.** A person or a company, such as an outside
   inspector.
2. **Result**: **Passed**, **Passed with conditions** or **Failed**.
3. **Certificate or report number**, and when the **certificate runs out**. Both
   can be left empty.
4. **Certificate or report**: a PDF or a link. It can be added after the job is
   closed.

On a package's visit with several of these, one inspector and one certificate go
on every line, and each line has its own result. Where one line had somebody
else, choose **Different inspector or certificate** beside it. A line marked
**Not done** isn't asked about.

## When it failed

A failed inspection was still done, so the next date moves on as usual. The list
says **Failed**, and the closed job offers **Raise a corrective work order**.

If it's inspected again once the repair is done, tick **was inspected again** as
you close the repair's job, and give the new result. When it passes, the list
stops saying Failed. The task's dates don't move.

## When the certificate comes later

Open the job from the list. Add the PDF or the link under **Documents**, or
choose **Add certificate details…** beside **Required by law** for its number
and the day it runs out. **Add what's missing…** also takes who inspected it and
the result, if nobody said.

To change something the job already says, use **Correct this close…** in its ⋯
menu and say why. The first version stays in the job's **History**. Opening a job
again takes its result off the list.
