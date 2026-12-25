# Plot

The one chart. Every chart in the app is `components/Plot.jsx` (Plotly's basic build) wearing the shared theme (`frontend/src/plotTheme.js`), so a call site sets only what is particular to its chart: its traces, axis titles and any fixed range. Colours and roles follow **Charts** in the README.

Every trace takes its colour and style from the role helpers in `plotTheme.js`; never a raw trace, a hand-built `tonexty` band, a legend placed by hand or a bar chart drawn in CSS. See `../consolidation.md` (role 15).

## Props

`data`, `layout`, `config` (merged over the theme's), `download` (the chart's name: adds PNG and SVG buttons), `caption` (lines of text under the title of the saved picture only: the figures the page shows beside the chart), `csv` (`{ rows, filename }`: adds a CSV button), `fill` (take the container's height, for the model pages), `label` (what the chart is, for a screen reader, when neither its `download` name nor its axis titles say it), `className`, and Plotly's own events (`onUpdate`, `onRelayout`, `onClick`, …).

## Its name

Every chart is one thing to a screen reader, named by `Plot.jsx`: `label`, else `download`, else its axis titles ("Reliability, R(t) against t (Hours)"), then its lines. A chart whose axes don't say what it shows passes `label`.

## Its numbers, without a mouse

- A chart whose points a pointer can read is one stop for Tab. Left and right go along a line, up and down change line, Page up and Page down take a tenth of it, Home and End go to its ends and Escape puts the label away. The label shown is the pointer's own, and it is read out. While the keyboard is on the chart, its bottom right corner says which keys do this.
- **Table**, first of the buttons at its corner, lists the numbers drawn in a dialog, a column a line, with a CSV of them all. It comes with `download`, so give every chart a `download` name. A trace whose drawn numbers aren't its own (probability paper; a bar on a date axis, whose length is in milliseconds) says them in `meta.columns`: `[{ name, sub, cells, tickformat }]`, a cell a point, with the unit in the name. The table, its CSV and the arrow keys read those.
- Both are read out of the traces (`chartNumbers.js`). A line whose hover is turned off (a guide line, a limit) is left out. On probability paper, where a point's place isn't its value, a point needs `text`: "18 hours · 25% failed".
- A `label` says what the chart is; don't write a table of a chart's own numbers beside it unless they are the answer.

## Downloads

- A download icon with Table, PNG, SVG (and CSV when given), over the chart's top right corner. With a mouse the icon alone shows until the pointer is on the chart or the keyboard reaches the buttons; on a touch screen they always show, icon first.
- They never cover what is drawn. When legend text, a bar, a point, an error bar, a line or written words reach that corner, or on a narrow or touch screen, they take a slim row of their own above the chart; the chart gives up that height, so the frame is no taller. The chart measures this itself, so don't leave a top margin for the buttons. While it is zoomed they stay where they were.
- The saved image is on white, 1000 px wide, titled with the chart's name, and its `caption` under the title: a probability plot carries its parameters, B10 life, data, fit method and where its points sit, so it can go straight into a report.
- Every downloaded file, CSV or picture, is named one way (`csvFileName` in `src/csv.js`): what it's of, then what it is, in plain words: "Pump life probability plot.png", "Pump life parameters.csv". A chart's `download` name splits at its last " — ". The generated Python script is the exception: its name must be importable.
- The drawn fault tree isn't a chart, but it takes the same icon and quiet PNG and SVG buttons, always shown, at the right of its tools. Its picture is built from the tree's own layout (`faultTreePicture.js`).
- A block diagram's picture (⋯ › Download picture) is read off the canvas as drawn and saved the same way (`diagramPicture.js`): the diagram's name, its kind and unit above it, and its outlines dark enough to print.

## Zoom and reset

Every chart can be zoomed (drag a box over it) and panned. A zoomed chart must always have a way back that a user can see:

- **"Reset zoom"** shows in the plot area's top right corner whenever any axis is off the range the chart was drawn with, and only then. It is always visible, never on hover only, so nobody is left stuck on a zoomed chart.
- It is a real button: Tab reaches it, Enter or Space presses it, and it has the focus ring. Its tooltip names the other way back: **double-click the chart**, which does exactly the same reset (Plot.jsx sets Plotly's `doubleClick: false` and handles it, because Plotly's own autoranged an axis drawn with a fixed range).
- Reset puts each axis back as drawn: an autoranged axis autoranges again; an axis drawn with a fixed `range` (a 0–1 probability axis) gets that range back.
- Look: a secondary button on the chart's ground (`bg-surface`, `border`, `radius-md`, `shadow-sm`, `fs-12`, a reset icon then the words), `control-sm` high on a desktop and `control-lg` (40px) on a touch screen or at 720px and under. Hover is `accent-subtle` with `accent-text`. It isn't printed.
- The chart is always inside a `plot-frame`, so the button comes and goes without remounting the chart (a remount would drop the zoom).
- **A finger scrolls the page, never zooms.** On a touch screen a swipe that starts on a chart scrolls as it does anywhere else, and a tap reads the point under it. The zoom is for a mouse or a trackpad. A chart made to be dragged on (the Signals spectrum, where a drag picks a frequency range) sets a `dragmode` in its layout and keeps the finger.
- Don't add a reset control of your own to a chart, and don't turn zoom off (`fixedrange`) to avoid the question.

## Behaviour

- A chart is never drawn narrower (or, filling, shorter) than its margins plus a plot area (`minPlotSize`).
- A list of names up the side (a `category` y-axis) stands a little clear of the plot, so a mark at 0 isn't drawn over its own name. The theme does it; don't start the axis below 0 for room.
- On a phone an x-axis title over about 40 characters goes on to more lines (`wrapTitle`), so its end isn't cut off; over about 26 when the y-axis is a list of names.
- On a phone, percentages fixed up the side of probability paper that would run into the one below are left out (`spacedPercents`); the top one stays.
- Numbers are written in full ("12,000") and dates day first ("1 Nov 2026"). An axis whose values all sit below 0.001 (a fault tree's 2 × 10⁻⁷) instead takes three significant figures in powers of ten (`smallValueAxes`, `plotTheme.js`), unless the chart sets its own `tickformat` or `exponentformat`, or the axis is log, date or category: written in full, Plotly shows float noise ("4.004999999").
- A chart whose layout prop changes is redrawn as drawn, which also clears a zoom. Give a layout a `uirevision` where a zoom should survive new data (the Signals chart does).

Source: `frontend/src/components/Plot.jsx`, `frontend/src/plotTheme.js`, `.plot-frame`/`.plot-dl`/`.plot-reset` in `frontend/src/index.css`.
