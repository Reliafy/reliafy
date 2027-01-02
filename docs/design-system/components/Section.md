# Section

A section of a panel or form: a 14/20 heading (`psec-title`, the `heading-xs` style, whatever its heading level or the page around it), a count pill, and one small action at the right ("+ Add", "Change…"). Sections sit 16px (`space-4`) apart with a quiet `border-subtle` between them.

## Props

- `title`, `count` (a number or null), `headingLevel` (3 by default).
- `action` — `{label, onClick, ariaLabel?, plus?: true, quiet?: true, disabled?, ref?}`: `plus` makes it a ghost "+ Add"; `quiet` a ghost with no "+", for an optional tool beside the heading (a task's Optimise… beside How often); else a small secondary.
- `tip` — a few words of guidance behind a small "?" by the heading, shown on press: the shared `Tip` (see `Tip.md`), the same one `Panel.Section` draws.
- `aside` — a node between heading and action (a sort, "✓ Saved").
- `label`, `id`, `className`, children. `label` names the region when `title` isn't plain text. Any other attribute (`data-testid`, `onBlur`) goes on the `<section>`.
- `className="ruled"` draws the quiet line above a section that follows other content (a table, a paragraph) rather than another section.

`AddRow` (same file) is the dashed "+ Add …" row that ends a list.

## In a Panel

Inside the shared detail `Panel`, use `Panel.Section` (see `panel.md`): the same props, drawn as its own bordered card with a ruled head, and it folds, saying what's inside while folded (`summary`). `Section` stays for forms and pages that aren't a record's details.
