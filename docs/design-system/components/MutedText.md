# Muted text

The one look for quieter words: a line under a heading or a result, a meta line (a date, a count, "saved 2 days ago"), a table cell's sub-line, a modal footer's note beside its buttons. It is a class, not a component: `text-muted` in `frontend/src/text.css`, in `text-secondary` at regular weight, at one of the type scale's sizes. No other class sets muted text. See `../consolidation.md` (role 7).

## Sizes

| Class | Size / line | Use |
| --- | --- | --- |
| `text-muted` | 14/20 (`body`) | The default: a sentence under a heading, a result or a form that explains it ("Planning values are your best guess before the test…"). |
| `text-muted sm` | 13/20 (`small`) | Meta and dense spots: dates, counts, "saved 2 days ago", a table's sub-line, a panel or Explorer side line, a modal footer's note, a model frame panel's notes. |
| `text-muted xs` | 12/16 (`help`) | Chip-sized captions only: a line under a chip or a small figure, a cell's second line in a dense table. Never a sentence someone has to read. |
| `text-muted lg` | 16/24 (`body-lg`) | Marketing and public-page intro lines under a large headline only, never in the app (the landing hero and spotlights, the pricing head, the blog, Learn, Reference, Guides and What's new heads). |

Pick the size for the spot, not the words: the same sentence is `sm` inside a dense side panel and the default in a page's body.

## Use

- Put it on the element itself: `<p className="text-muted">`, `<span className="text-muted sm">`. It sets colour, weight, size and line height only, never a margin, so a `<p>` keeps a paragraph's margins; add `m-0` (or `mt-1`, …) from `utilities.css` for a one-off, or a layout class of the spot's own.
- A spot's own class beside it carries layout only (margin, padding, flex, max-width), never colour or size: `text-muted sm mf-pad` (a model frame panel's padded slot), `text-muted ft-note`. A rule round `.text-muted` in another stylesheet may set its margin or flex, nothing else; the guard checks.
- `wrap-anywhere` (a utility) lets a long name or path break inside a narrow pane.
- A code sample or field name in a muted line (`<code>`) breaks rather than widening a phone.
- **Not muted text:** a field's help is `Field`'s `help`; "nothing here" is `EmptyState inline`; a wait line is `Loading`; an error beside an action is `InlineError`; a warning or a note that needs reading is a `Callout`. Never put a warning class (a `warning-text` colour) on `text-muted`: a warning is `InlineError warning` or a warning `Callout`.
- In a `.table` cell (or a cell's sub-line), `text-muted` keeps tabular digits (`table.css`), so dates and counts down a column line up.

## Retired

`muted-line`, `hint`, `rim-tquiet`, `td-quiet`, `mf-note`, `rs-note`, `ds-hint`, `muted` and `lib-date` (December 2026), and their CSS. `frontend/src/components/mutedTextGuard.test.js` fails on any of them in a component or a stylesheet, on a rule round `.text-muted` that sets its colour or size, and on a grey text colour (`color: var(--text-secondary)` or `var(--text-tertiary)`) in any stylesheet that isn't on the component allow-list in `mutedTextGuard.baseline.json`, or above its count there. The list holds component stylesheets whose own parts are grey (a table header, a field label, a fact key, a tab, a chip, an icon, a disabled or dimmed state), each with its reason; grey words anywhere else are `text-muted` on the element.

Source: `frontend/src/text.css`.
