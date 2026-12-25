# Calendar

Days with what's on them: Maintenance › Calendar (`views/MaintenanceCalendar.jsx`, `components/calendar/`). A new thing with a day on it goes on this grid as an entry; don't draw a second one.

## The grid

`<CalendarDays days={days} view="month" list={list} board={board} onMore={openDay} />`

- Whole weeks from Monday, `view` `"month"` or `"week"`. `days` is a list of `{on, off, shutdowns, count, entries}`, one for each day in order. A month leaves out its weeks before this one: nothing is left on them.
- A day that isn't worked is `bg-subtle` with its reason in words: the holiday's name, or "Not worked". Today says "Today" and has its number in `accent-text`. A planned shutdown is a `Chip`. Colour is never the only sign.
- A month lists the first few entries of a day, then "12 more" (`Button` link, `sm`), which opens the whole day in a `Modal`. A week lists more.
- Under 700 px of its own width (`list`, from `useNarrow`) it's a list of the days with something on them, each a `Section`. Never seven columns that scroll sideways.
- Work on no day (late, or with no date) is a strip above the days: a `Section` with its count, "Late" in the overdue colour.

## An entry

`<CalendarEntry entry={e} board={board} line={list} />`

- A record that exists (a job) has a solid border and its number. One that's only planned (a visit with no job yet) has a dashed border. A key under the grid says so.
- Its name is the link, and the whole entry is its target. Under it, what it's on, who has it ("Sam Lee +1", `leadText`), its trade, its hours and the parts the stores won't have by its day ("S-100 short by 1") in `text-muted xs`. In the month grid each is one line (`small`); in a week and a list nothing is cut short.
- A priority is a `PriorityChip` under the rest, in a week and a list, and beside it a neutral `Chip` "Required by law" on one a law requires ([LegalParts](LegalParts.md)) and a danger `Chip` "Short of parts" on one the stores won't have the parts for, as on My work. A month's cell has no room for chips: the urgent ones come first there, and everywhere, and pointing at an entry there says all of it, its chips too.
- Its actions are behind ⋯ (`RowMore`) and a right-click (`RowMenu`), as a table row's. On a wide screen the ⋯ shows on hover or focus; on a touch screen always.

## Moving one

Every drag has a way to do the same from the ⋯ menu ("Plan for…", "Defer…") and from the keyboard: Space on its name picks it up, the arrow keys choose the day, Enter puts it there, Escape leaves it. Each step is read out.

- The day under it has the accent border and `accent-subtle`; a day it can't go to has the danger border. Let go there, a `Toast` says why.
- A move that only plans is saved as it lands, with **Undo** in its `Toast`. One that needs a reason or a check opens its own dialog with the day filled in, and nothing moves until that's saved.
- A phone's list has no drag: the menu does it.
