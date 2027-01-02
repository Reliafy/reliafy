# ImportPane

A spreadsheet import as work in the table's room, not a dialog: a [`TablePane`](TablePane.md) with the steps under its heading and [`FormModal`](FormModal.md)'s footer at its foot. Three imports use it, and they look and behave alike:

- **Import worksheet…** and **Import maintenance plan…** (`RcmImportPane.jsx`), in the Explorer's table room on the RCM, FME(C)A or Maintenance tab, the tree kept beside it. Another tab closes it (asking first once a file is chosen).
- **An RBD from an Excel workbook** that isn't laid out like the template (`RbdExcelImportPane.jsx`), in place of the RBD list at its full width, the page header kept above it.
- **Import from a spreadsheet** (`SheetImportPane.jsx`): another system's records, in place of the work order list, or beside the tree from the Explorer's menu. Its first step asks what the sheet holds (items and failures, work orders closed or open, parts and stock, the maintenance plan) with [`ChoiceChips`](ChoiceChips.md), one line under it saying what a row is and what the import leaves alone. A kind with many columns lists them under headings (a field's `group`: "For the ones still open", "For the closed ones"). Its last step is the check: what would be made, or the problems by row and column. Nothing is written until the button there is pressed.

## What it gives

- **The heading**, TablePane's: what it does, then what for. "Import a worksheet · Conveyor C-2", "Import a maintenance plan · Pump 1", "Import an RBD · plant.xlsx". Focus goes to it when it opens.
- **The steps** (the file, the sheet and header row, the columns) in one body that scrolls under the heading; a new step (`step`) starts at its top. The column step opens with one line, `import-pane-lead`: the sheet in bold, its rows, then what to map. The column cards are `SheetColumnMapper`'s grid. When the worksheet import matched every column by name, they're in a `Fold`, **Columns**, "All 46 matched by name" ("Changed by you" once one is), so the step opens on what the import adds.
- **The footer**, FormModal's: Cancel, Back (`onBack`), then the step's action, primary last; beside them the note (`note`, what it adds) or why the action is greyed (`missing`). Sent once, with `pendingLabel` while it runs. The props are FormModal's, passed per step.
- **One error place** above the footer: the refusal in a danger `Callout`, or at the Free plan's limit the upgrade card.
- **× and Esc** go back to the table or list; Cancel does the same. Once there's something to lose (`dirty`: a file chosen) they ask first with `useConfirm` ("Discard this import?", Keep importing). While a step sends, neither closes it. Esc leaves a list, menu or dialog open over the pane to close that first.
- **What isn't brought** is said in the preview under "Not brought" (`ImportOwnPoints.jsx` `NotBrought`): each check's measuring point with its unit and alarm limits, and the evidence by name. A worksheet whose checks read points then has one last step once it's in: this position's own points, filled in, **Add 2 measuring points** or **Not now** (`cancelLabel`; × does the same, and nothing asks, as nothing would be lost).
- **A phone**: it takes the screen with ‹ Back, scrolling as one; the footer stays at its foot with full-width buttons, their words centred. Nothing scrolls sideways.

- **Layers**: the body has its own (`isolation: isolate`), so what is sticky inside a step (a preview's header row) passes under the footer and a phone's heading, never over them. A list or menu a step opens is drawn outside the pane (`Select` does), so it still opens over both.

## Props

`title`, `subject`, `phone`, `dirty`, `step`, `onClose`, `className`, and per step FormModal's `submitLabel`, `pendingLabel`, `onSubmit`, `canSubmit`, `missing`, `onBack`, `backLabel`, `cancelLabel`, `note`. Children: the step's content.

## Don't

- Put a spreadsheet import back in a dialog, or give one its own footer or heading.
- Name the heading after the file alone ("Import RBD from plant.xlsx"): the action first, the subject after the dot.

Source: `frontend/src/components/ImportPane.jsx`, `ImportPane.css`.
