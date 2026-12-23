# PositionClassInput

The one box for a position's class: pick one the workspace has (offered as you type) or type a new name, which makes it. Nothing to set up on a Classes page first (#1011). Like positions share a class: its failure and replacement costs, a class life model, a class forecast.

- **Used in:** New position, Add several…, Fit an item (when the position has no class), and the Failure and replacement costs fold (when it has none).
- **Look:** the shared `TextInput` with a native `datalist`, inside a `Field` that names it ("Class"). Design classes (a product's own positions) aren't offered: they come with the structure.
- **Props:** `value`, `onChange(text)`, `disabled`, `autoFocus`, `placeholder` (default "e.g. Escalator handrail").
- After saving a new class, call `classesChanged()` so the next box reads the list again.
- **Joining is said:** a name the workspace already has shows one line under the box ("Joins the class Escalator handrail (1 position): failure $14,000, planned $3,000 apply here too. Type another name for a class of its own.", `classJoinText` in `positionClass.js`), so a position never takes on another's costs silently.
