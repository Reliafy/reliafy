# PeopleParts

Who does the work and how urgent it is, wherever a work order, a task or a package says so: one way to name a person, one set of priorities, the same words. Pieces: `PeopleField`, `PriorityField`, `PriorityChip`, `AssignedTo` and `usePeople` (`PeopleParts.jsx`), `UsualWork` (`UsualWork.jsx`), `LabourFields` (`LabourFields.jsx`). The words and the filters are in `maintenancePeople.js`.

## PeopleField

`<PeopleField value={people} onChange={setPeople} members={members} />`

The lead first, then up to nine others: each is a `PersonField` (the one on a failure report's **With**), a member of the team picked by name or, with **Someone not in this workspace…**, a name typed.

- `members` come from `usePeople()`; null in a workspace of one's own, where a name is typed.
- A typed name is never taken for a member, however alike they read (`exact`).
- Somebody who has left the team stays listed, with "(left the team)" after their name, until somebody else is chosen.
- **Add somebody else** (`Button` link, `sm`) shows once there's a lead. **Take off** beside each of the others.
- `one`: a single person (who to give somebody's work to). `optional={false}` where somebody has to be chosen.
- Taking everybody off several work orders at once is a `Checkbox` ("Assign them to nobody"), never what an empty form does.

What's sent is `peopleToSend(people)`; blank boxes are left out. Send it only when `samePeople` says it changed, so saving a form never rewrites who a job is with.

## Priority

`PriorityField` is a `Select`: None, Urgent, High, Normal, Low. `PriorityChip` is a `Chip` after the title: Urgent `danger`, High `warning`, Normal and Low `neutral`. Nothing set draws nothing, anywhere.

## In a list

- The **Assigned to** column shows once somebody on the list is assigned: the lead and how many others ("Sam Lee +2"), everyone in the cell's title. On a phone it joins the row's meta line.
- The person and priority filters show once a work order on the list has one (or the address asks), and live in the address (`?person=`, `?priority=`).
- Several at once: [`PickBar`](PickBar.md).

## UsualWork

One line and **Change…**: who usually does a task or a package, and its jobs' priority. It reads and saves itself, so a page adds one line; `wrap` gives it the section it sits in, and nothing is drawn until it's read, or with work orders off. A task in a package links to the package instead. The dialog lists the open jobs that haven't started and changes them only when ticked.

## LabourFields

Hours, who and the hourly rate. A usual rate fills the box for whoever may see it. For anyone else there's no box, only that it's used. A line whose rate isn't theirs to see says **Private** where its cost would be, and the total says how many lines it leaves out. The server never sends the figure.
