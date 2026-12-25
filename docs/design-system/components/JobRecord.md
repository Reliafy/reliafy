# JobRecord

A job's record on its page: who did what, everything that happened, and a wrong close put right (`components/JobRecord.jsx`, `components/CorrectClose.jsx`; the words are in `jobRecord.js`).

## Who did it

- The page's meta line says "closed 5 Dec 2026 by Sam Lee". `LineBy` puts "Sam Lee, 5 Dec 2026" beside a checklist's line, and a package's line and each piece of a note have the same: muted `sm` text, never a chip.
- Nobody named is nothing shown. Never "unknown" or a dash beside a line.

## JobHistory

`<JobHistory wo={wo} />`

The last `Panel.Section` on the page, folded to start with and read when it's opened. A `table` with **When**, **What** and **Who**, newest first. A close is one row, with what was done, its readings and its parts as muted lines under it. A close that was put right is a second row, "Close corrected: it was repaired, not replaced", with "Why: …" first.

## CloseCorrections

`<CloseCorrections wo={wo} />`

A muted line for each time the close was put right, at the top of **What was done**, or under the page's head once the job is open again.

## CorrectClose

`<CorrectClose wo={wo} onClose={fn} onDone={fn} />`

**Correct this close…** in the page's ⋯, on a closed job, for whoever may change it. A `FormModal`:

- **What's wrong with it?** is `ChoiceChips`: **Something in it is wrong**, or **It isn't done: open it again**.
- The first has the fields the job was closed with (`WorkActions`, shared with the form that closes one), filled in as it was. The second says what is undone.
- On a job with work required by law, who inspected it, the result and the certificate are there too (`LegalFields`, [LegalParts](LegalParts.md)).
- **Why** is asked for each time, and the button waits for it.
- When something recorded since rests on the close, a warning `Callout` lists it, each with a link to its job, and only the closing notes, and what's said of work required by law, are there.
- What else changed (a job cancelled, one left, an item retired) is a `Callout` on the page once it's saved.

Words: "correct", "put right" and "open again". Never "revert", "amend" or "void".
