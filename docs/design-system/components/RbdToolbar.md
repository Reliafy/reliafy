# RBD editor toolbar

The one toolbar above the RBD builder's canvas, wherever the builder shows: the RBD page and the Explorer's table area beside the tree (the same `RbdEditor`). One row of `control-sm` controls (`control-lg` on a phone), tokens only.

## Layout

Left to right, in three groups. The toolbar is **one row at every width and never wraps** (see Running short):

1. **Tools**: **+ Add block ▾**, the one primary button (building is the job here); **Undo** and **Redo**, ghost icon buttons; the **Diagram settings** trigger; the common-cause chip when the diagram has groups.
2. **What an action did** ("Added Pump B alongside Pump A", "Undone."): bold `accent-text` words filling the gap, two lines at most. On a narrow builder it floats under the row while it shows, so the row never grows. It is the shared `Toast` with `placement="toolbar"` (`Toast.md`).
3. **State and the rest**, pushed right: the save status, the check's chip, the explicit **Save** (only when autosave isn't saving this diagram), **Full screen** (an icon; "Exit full screen" is spelt out), **⋯**, and × in the Explorer's pane.

There is nothing floating over the canvas except the common-cause button while blocks are selected. The diagram's name isn't in the toolbar: the page title names it, and beside the tree it is the pane's title over the tabs. In full screen (the title out of sight) it shows at the start of the right-hand group, and gives way on a narrow builder.

## Running short

By the builder's own width (`rbdEditorLayout.js`), in this order; nothing wraps:

1. **Under 660 px:** "+ Add block ▾" becomes the **+** alone, still the primary button, still opening the same menu, with the accessible name and tooltip "Add block".
2. **Under 580 px:** the save status and the check show their icon alone (the count stays on the check), and **Full screen** moves into **⋯** (Exit full screen stays on the toolbar while in it).
3. **Under 400 px (a phone):** **Undo** and **Redo** move into **⋯**.

**+ Add** and **Diagram settings** are always on the row. Wider builders keep the words.

## Diagram settings

The diagram's properties, not actions, in one popover (`role="dialog"`) off a secondary trigger that reads what they are now ("Hours · Repairable · Safety function", "Days · Repairable · 1 repair crew"; the icon alone on a narrow builder). A limit on repair crews is named there because every block shares it and no block shows it:

- **Time unit**: a `Field` with a `TextInput` (suggestions from a datalist), whose help says to pick from the list or type your own. A new diagram starts in **Hours** and asks once, in a line between the toolbar and the canvas (`.rbd-unit-ask`, never over the blocks): "Times in this diagram are in [Hours ▾]", a `Select` of the list, and a ghost **Keep hours**. Choosing or keeping closes it; an opened, imported or saved diagram never shows it.
- **Kind**: `ChoiceChips` (Non-repairable, Repairable, Network), as it's a saved value, with one line of help saying what the chosen kind analyses.
- **Safety function**: a `Switch` (applies at once), with the target SIL `Chip` beside it when on. On, one line under it says how a common-cause group is made (it belongs to the selected blocks, so it has no control here).
- **Repair crews**: on a repairable diagram, a `Chip` with the limit ("Repair crews: 1", "Repair crews: no limit") that opens Repair crews and groups, the same dialog as ⋯ › Crews and groups….
- **Show the maintenance plan**: a `Switch`, on a repairable diagram.

Only a click outside or Escape closes it, so the mouse drifting away while typing doesn't. It stays inside the window at 400 px.

## Under the canvas: how to connect

While the diagram has no lines, or any block isn't connected, one quiet line at the canvas's foot (`.rbd-hint`) says so and names the ways to connect: with a mouse, "drag from a block's dot to another's, or select two blocks and press C · or right-click › Connect to"; on a touch screen (`pointer: coarse`), "tap a block's dot, then another block's dot". It wraps on a phone rather than run off. The dots keep their small look but take a `control-sm` (28px) target round them with a mouse and `control-lg` (40px) on touch, reaching out of the block more than into it.

**+ Add block** wires in every block type the same way (`wireNewBlock` in `rbdBuilderOps.js`): after the selected block, on the selected line, between Input and Output on a new diagram, else last in series before Output; only when none applies does it land unconnected, and the toolbar's message says how to connect it. The line also says how to put blocks side by side (select a block › New block beside it; several › Voting node).

In a team the user can only view, a saved diagram takes no new block: **+ Add block** and the canvas menu's adds are greyed, and one `Reason` under the toolbar (`.rbd-view-only`) says why and that a change to a block can still be tried ("Try it, not saved" in its dialog). A new diagram keeps **+ Add block**: its page says it can't be saved there.

With one block selected, the menu opens with a quiet line naming it ("Next to Pump A:", `.rbd-menu-note`) and four items worded alike, so parallel is as easy to find as series: **New block after it (in series)**, **New block beside it (in parallel)** (a new, empty block merged with it through a junction), **Copy of it beside it (a separate unit, in parallel)** and **Repeat it elsewhere (the same unit)** (a linked copy, left unwired for the place the unit appears again; greyed with why on a repairable diagram or a network). Each item's tooltip says what it makes, and the copy's message says it fails on its own and points at Repeat for a shared part. When the check finds two blocks with the same name and model on parallel paths (not a plain side-by-side pair), its warning asks whether they're one part and carries a secondary **Make it a Repeat block** button. With several blocks joined in a line, **New block beside them**. With two or more blocks selected, the junction and vote items say what they'll do ("Junction joining the 3 selected", "Voting node over the 3 selected…"): the selected blocks become the node's branches, side by side (`gatherInto`), even when + Add block had laid them in series, and the vote's dialog counts them as its N. Where every branch of a vote is one of the same identical units (`rbdUnits.js`), its dialog asks for **units in all** beside the units needed: more adds copies wired the same way, fewer takes the last ones out, in one step of Undo. A junction the selected blocks fed and nothing else feeds (the one a copy beside a block adds) is replaced by the new node, so no 1 of 1 junction is left behind. After a block lands in series, the toolbar's message says how to put one beside it instead.

A block whose model counts in a measure of use (cycles, landings, starts) on a diagram in time takes a **usage rate** in its dialog (`UsageRateField`, a `Field` with a `TextInput`: "Cycles per hour"), which puts its life on the diagram's clock. Until it has one, the block carries the "! set cycles per hour" tag, the check is "✕ Not calculated yet" with a link to the block, and nothing is worked out.

## Identical units, drawn as one

Six or more blocks alike in everything but their names, and wired alike, are drawn as one box (`rbdFold.js`, `RbdUnitsNode.jsx`): a unit's own card on a small stack, "Unit 1 to Unit 32", "× 32", and the life and repair they share. It's a view of the builder's canvas alone: the diagram keeps every block, and what's saved, checked and calculated never changes with it.

- What's done to the box is done to all of its units: a drag, a line drawn to it, Delete, a double-click (Edit 32 blocks together). Its right-click menu has only what can be: **Edit all 32 like it together**, one more, **One fewer** (greyed with the reason when the vote needs them all), **Show all 32**, Delete….
- **Show all 32** and **Show the 32 as one** are also in ⋯ and on the canvas's own menu. The choice is kept for the browser tab, by diagram.
- Anything that names one of the blocks (a problem in the check, its row in the plan) shows them all first, then opens that one.
- A unit given a setting of its own is no longer one of them, and is drawn as its own block.

## Saving

- **Autosave** (the default): a diagram the user can write, once named, saves itself 1.2 s after the last change, one save at a time (`rbdAutosave.js`). The status reads **Saving…**, **Saved**, or **Couldn't save** with a **Retry** link (or **Save a copy…** when someone else saved it meanwhile). Closing the pane or the page saves what's waiting. Until the diagram is saved and named, ⋯ › Autosave reads **Autosave ✓ (starts after the first save)**, so the tick never sits beside **Not saved yet** unexplained.
- **A design applied from the Design tab** (Apply to diagram: copies, a cheapest design or intervals): drawn for review and not saved, as the tab says. Autosave waits: the status reads **Not saved** (its title: Save keeps it here, Save as new keeps it as a copy), **Save** shows, ⋯ › Autosave reads **Autosave ✓ (waits until you save the applied design)**, and leaving asks first. Save or Save as new ends the wait; Undo back to the saved diagram ends it too. So a kept revision is never overwritten by an applied design.
- **Not saved yet / a sample**: the status says so and **Save…** / **Save a copy…** asks for a name.
- **Autosave off** (Settings › Editing, or ⋯ › Autosave; one account setting): **Save** and **Unsaved changes** as before, and leaving asks first (the pane's discard question, a link away, or the browser's own prompt on closing the tab).
- **Save as new…** is in ⋯.
- The status is an icon and words: a cloud with a tick (saved), the dot pulsing (saving; Loading's gentle pulse, still with reduced motion), a warning triangle (couldn't save; Retry stays tappable) or a dot. Saved is never a bare tick: the check's chip beside it is ✓ when valid, and on a narrow builder, where both show their icon alone, two ticks side by side would read as the same thing twice. On a phone the words go and the icon stays, with the words as its accessible name and tooltip, so colour and shape are never the only signal.

## Undo and Redo

Every edit (blocks, connections and the diagram's settings) is a step, a drag one step where it's let go (`rbdHistory.js`, the last 100). Ctrl/⌘-Z, Ctrl/⌘-Shift-Z and Ctrl-Y, or the buttons. In a text box the box's own undo works instead. The stack is per session: it starts when the diagram opens and doesn't survive a reload (RBDs keep no saved versions).

## The check

Validation runs by itself 0.8 s after each change; there is no Validate button. Its answer is a chip toned by the worst item ("✓ Valid", "! 2 warnings", "✕ 3 problems", "Checking…" meanwhile) that opens the full list with **Check again**. On a phone only its icon shows, with the count beside it when there are issues; its accessible name and tooltip say it in words ("Diagram valid", "3 problems"). It never stops a save.

Source: `frontend/src/features/rbd/editor/` (`EditorToolbar.jsx`, `AddBlockMenu.jsx`, `MoreMenu.jsx`, `ToolbarMenu.jsx`, `DiagramSettings.jsx`, `ValidationStatus.jsx`); styles in `frontend/src/index.css` ("The RBD builder's toolbar").
