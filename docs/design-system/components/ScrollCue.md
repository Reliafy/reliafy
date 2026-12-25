# ScrollCue

A strip that scrolls sideways and says so: the edge that hides content fades out, and with `arrows` a chevron at that edge scrolls it a page. Wide tables and tab rows use it, so a reader on a phone can see there's more. File: `frontend/src/components/ui/ScrollCue.jsx` (the edge maths in `src/scrollCue.js`); its rules are `.scroll-cue` in `styles/tabs.css`. On paper nothing fades.

## Props

- `className` — classes for the scrolling element (a caller's own wrapper, such as `fleet-items-scroll`); `wrapClassName` — classes for the outer frame.
- `arrows` — a chevron button at each faded edge; `arrowLabel` — what the arrows scroll, for their names ("Scroll tabs left").
- `reveal` — a selector for a child kept in view (the active tab, `.tab.active`), checked again when `revealKey` changes; `wholeItems` — a selector for the strip's items, so a reveal starts on a whole one.
- Anything else goes on the scrolling element.

## Rules

- Use it wherever something can be wider than its box: a wide table (instead of a bare `table-scroll` when the edge isn't obvious) and `Tabs` with more tabs than fit. The page itself never scrolls sideways at 400px.
- **A wide table on a phone** is one of two things. A list of records (tasks, packages, orders: each row is a thing with a name) is a `list-rows` list, never scrolled sideways (`ListPage.md`). A table of figures, or one people type in, keeps its columns and goes in a `ScrollCue className="maint-scroll"`, with `table-pin` on the table where its first column is short (a month, a person), so each row keeps its name while the figures move. What isn't part of the table (a count, a button under it) stays outside the `ScrollCue`. `phonewidth.spec.js` fails on a table that scrolls at 400px with neither.
- The fade uses the `scroll-shade` role; don't draw another edge shadow.
- The arrows are out of the Tab order (`tabIndex -1`): the strip itself scrolls with the keyboard and the active child is kept in view.
