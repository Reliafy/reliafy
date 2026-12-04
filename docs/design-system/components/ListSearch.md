# ListSearch

The one search box: a magnifier and a search input in one `control-md` box (`control-lg` on a phone), `border-control` outline, `radius-md`, `bg-surface`, `fs-13` text. The box draws the field and its focus ring (`accent` border plus `focus-ring`); the input inside draws neither. A click anywhere in the box, the magnifier included, focuses the input.

Use it for every filter or search over something already loaded: a section page's list, a tree pane, a table pane's bar, a picker in a dialog, a library. Filtering happens in the browser as you type (`matches(query, ...fields)` is the shared case-insensitive match). The only other search inputs are the top bar's `GlobalSearch` (its own larger box and dialog) and `Select`'s type-to-filter inside its popover.

## Props

- `value`, `onChange(text)` — called with the text, not the event.
- `placeholder` — what you can search by ("Name, tag or column"). Default "Search…".
- `label` — its accessible name ("Search the entries"). Defaults to the placeholder; give one whenever the placeholder is a field list, so it isn't read as a field name.
- `size` — `"md"` (default) or `"sm"` (`control-sm`, for a dense bar such as a table pane's filter row). A phone always gets `control-lg`.
- `className` — layout only: where it sits in its row (`flex`, `width`, `max-width`, margin). Never its look.
- `autoFocus`, `disabled`, `inputRef` (a ref to the input, to focus it), `onKeyDown`, and any `aria-*` or `role` (e.g. `role="combobox"` with `aria-activedescendant` for a picker whose list is driven from the box) go on the input.

## In a form

Inside a `Field` the field's label names it (no `aria-label` unless `label` is given), and it takes the field's id and help (`aria-describedby`): `<Field label="Find a position"><ListSearch … /></Field>`. Use `labelHidden` on the Field when the label would only repeat the placeholder.

## Width

It is as wide as its parent gives it (a block-level flex box). In a list's bar (`SectionToolbar`, see [`ListPage.md`](ListPage.md)) it is 200px, and the full width on a phone. A parent sets its share with `className`, e.g. `flex: 1 1 160px` in a filter row or `max-width: 24rem` above a picker list.

## Don't

- Build a box by hand (`<label className="…-filter"><svg/><input type="search"/></label>`) or use `TextInput type="search"`. `guardSearch.test.js` fails on a raw `type="search"` outside the allowed files, and on the retired `tp-filter` class.
- Style its input from a parent (`.my-bar .search input { padding … }`): change `ListSearch.css` instead, or pass `size`.

Source: `frontend/src/components/ListSearch.jsx`, `ListSearch.css`.
