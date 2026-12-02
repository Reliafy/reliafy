# SavedRecordList

**Planned: not built yet.** See `consolidation.md` (role 17).

Pick one saved record (a model, a dataset, a study) from a searchable, grouped list, inside a form or panel: a radio list with each record's kind and a line of detail.

## Intended props

`groups` (`[{id, label, items: [{id, name, kind?, detail?, disabled?, reason?}]}]`, e.g. "On this position" and "Elsewhere"), `value`, `onChange(id)`, `search` (shows a `ListSearch` above when the list is long), `empty` (an `EmptyState inline` when there's nothing to pick), `label` (the group's accessible name), `className`. A `role="radiogroup"`; ↑ ↓ move, the chosen row is `accent-subtle` with a ✓.

## Replaces

The `evidence-picker` radio list re-made in ModelTable (three places), RcmStudyEvidencePicker and EvidencePicker.
