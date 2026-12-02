# DropZone

**Planned: not built yet.** See `consolidation.md` (role 13).

The one place to drop or pick a file: a dashed area that says what it takes, accepts a drag, and is a button that opens the file picker (Enter or Space), so it works by keyboard and on a phone.

## Intended props

`onFile(file)` (or `onFiles(files)` with `multiple`), `accept` (".csv,.xlsx"), `hint` (one line: what it takes and the size limit), `label` (the words in the area: "Drop a file here or choose one"), `disabled`, `busy` (shows `Loading` inline while a file is read), `error` (shown as `InlineError` under it), `className`. While dragging over, the border and fill take `accent-border` and `accent-subtle`.

## Replaces

Eight inline drag-and-drop copies (their keyboard support and drag states differ) and about 15 plain file inputs.
