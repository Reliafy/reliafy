# JobSheet

A job on paper: one sheet per job, and with several a page in front that lists them by day. `components/jobsheet/JobSheet.jsx` is a sheet, `views/JobSheets.jsx` the page (`/maintenance/work-orders/:id/print`, `/maintenance/work-orders/print?ids=…` or `?start=&end=`), `jobSheet.js` what a sheet says. Printed by the browser, which also saves the PDF.

## On screen

`PageHeader` with **Back** (to where it was opened from) and **Print**, then the paper itself, at the width of A4 and light in either theme (`data-theme="light"` on each sheet). A week from the calendar adds one `Checkbox`: the open jobs whose day has gone, or not.

## On paper

- **Black on white, borders only.** Browsers leave backgrounds out, so a box, a blank and a rule are borders, never a fill, a tone or a glyph from a font. Nothing is said by colour alone: "(late)" is a word.
- **What stops somebody getting hurt comes first,** in the one heavy box: permits, isolation, what the law asks, what it waits for.
- **A tick box for each step,** Pass and Fail for a check, a blank with its unit and limits for a number, a box for each choice. What was answered already is ticked or written in.
- **Room for a pen:** a line to write on is `--space-8` high (about 8 mm). Tables here are the shared `table table-compact` with a line round every cell.
- **The code** is 26 mm wide, black on white (`qr.js`), and holds the job page's address alone. Nothing about the job is in it. A job with photos says so under the code ("2 photos: open the job to see them"): they aren't printed.
- A closed or cancelled job prints as a record: what was done, and nothing to fill in. It says who closed it, who did each line and who wrote each note, after a " · " in muted text, and each time its close was put right.

## Pages

- Each sheet starts a page. The strip that names the job is the first row of a layout table (`role="presentation"`), which a browser prints again at the top of every page the sheet runs to.
- A step, a table's row, the box at the top and the part to fill in never split over two pages (`break-inside: avoid`). A heading stays with what's under it, and a package's line goes over the page only between its steps.
- The margins and "Page 2 of 5" belong to a named page (`@page job-sheet`), so no other page's print changes.

Add a row to a sheet in `jobSheet.js`, with a test, and look at the PDF: `smoke/jobsheets.spec.js` saves one of each kind when `SMOKE_SHOTS_DIR` is set.
