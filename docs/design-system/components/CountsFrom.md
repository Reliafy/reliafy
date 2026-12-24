# CountsFrom

What the next one counts from: the day it was done, or the plan's dates. One setting with the same words on a task, a work package and an RCM decision's task, so the choice reads the same wherever it's made.

`<CountsFrom value="plan" onChange={setCounts} example={countsExample({ … })} />`

A `Field` ("The next one counts from") holding two `ChoiceChips`, **The day it was done** and **The plan's dates**, with one line of help under them.

- `value`, `onChange`: `done` or `plan`. A package keeps it as its timing (`countsOfTiming`, `timingOfCounts`).
- `example`: the help line, always with the task's or the package's own dates or readings, never made-up ones: "Done 31 Dec: next 2 Jan 2028." It changes with the choice, so the two can be compared by choosing. `countsExample` works it out, a little early, or today for one that's already due. For a task a law, a regulation or a standard requires, it adds how long after it was done that is.
- `follows`: a task in a package has no choice of its own. The field says which its package has and links to it, in a sentence: "The plan's dates, as set on its package: Weekly inspection."
- `why`: any other task with no choice, in a sentence. In the RCM's panel, someone who may only read it gets the choice as a sentence too; on a page, it's greyed with the rest ([`ViewOnly.md`](ViewOnly.md)).

Leave it out where there's nothing to choose: a calendar pattern has its own dates, and a task done at shutdowns or raised by an event counts from the day it was done.

Where it goes: on a task, inside **More scheduling options**, before **When the item is replaced**; its summary line says when it's the plan's dates. On a package, straight under **How often**. In the RCM, under the task's interval. In a draft of changes (Maintenance › Plans), under How often, in the dialog that changes or adds a task or a package.

## LaterNote

`<LaterNote later={later} chosen={false} after="Next due …" onChoose={…} />`

For a task required by law on the plan's dates, when its next one falls more than an interval after the day it was done: an info `Callout` ("Next due 2 Jan 2028: 12 months and 2 days after it was done.") with one link button under it, **Count from the day it was done instead** (a link, so it wraps in a narrow panel). Once chosen it says what happens, and the button is **Keep the plan's dates**.

It informs. It's never a warning or an error, it never greys a button, and it needs no tick. It shows on the task and on the close form, before the button that closes the job: for the job's own tasks (`AfterClosing`) and for one ticked under This also did (`CloseRestarts`). For a task in a package it links to the package, whose setting it is.

## Words

- "The day it was done" and "The plan's dates", in full, everywhere: screens, guides, a spreadsheet's column. Never "floating", "fixed", "cadence" or "reset".
- "Next due", never "next occurrence".

Source: `frontend/src/components/CountsFrom.jsx` and `AfterClosing.jsx`; the words and the example are in `frontend/src/countsFrom.js`, tested beside it.
