# Link

One look for every text link, whether it goes somewhere (`<a>`, `<Link>`) or runs an action (`<button className="link">`, `Button variant="link"`). The rules are the links block at the top of `frontend/src/index.css`.

## The look

- **In running text: underlined.** The `accent-text` colour, weight 500, a 1px underline 2px below the text. Colour is never the only signal (README › Accessibility). A bare `<a>` or `<Link>` with no class of its own gets this by default; anything else that reads as a link in a sentence takes `link`.
- **Standing alone: `link quiet`.** A link that sits on its own rather than in a sentence (a panel's "See all changes →", a card's "Start →", "Open in RCM ›", "Run history" beside a button, Help's "Open in a new tab"): no underline until hover or keyboard focus. Its place, the arrow or its button neighbours say it's a link.
- **Quiet by context.** Some places only hold links that stand alone, so a link there is quiet without a class:
  - a table cell (a form table's "+ type" too), a `<nav>`, a menu, a tab list or a tree: a bare link, and in a table cell a `link` as well (row names and menu entries are not underlined);
  - a Panel's fact rows (`Panel.Facts`, `pnl-facts`; the Explorer detail's `td-kv`): a part, a parent, a place;
  - a section's or a Panel's head (`Section`'s `psec-head`, `Panel.Section`'s `pnl-sec-head`, the Panel title's aside `pnl-titleaside`): "What do these mean?", "All classes →".
  
  Anywhere else, a link that stands alone takes `link quiet` by hand: a "See all →", "Change" beside a value, "Expand all", a list of record names after a sentence ("0007 · 0008"), an empty state's "Read the guide" (`ShowMe`'s `className="quiet"`), "Back to Home".
- **Its own shared class wins.** A row name (`lib-name`, `RowLink`, `nl-name`), a breadcrumb (`Breadcrumbs`), a tab (`Tabs`), a menu item, a button-like link (`a.btn`) or a card that is a link (`card lib-source`) is styled by that class, never by `link`.
- **`sm`** is the 13px size (`link sm`, `link quiet sm`, `Button variant="link" size="sm"`), for a link in a panel head, a muted note or a table row.

## Use

```jsx
<p>Fit a model first, then <Link to="/models">compare it</Link>.</p>          // bare: underlined
<p>Usage is in <Link className="link" to="/billing">Billing</Link>.</p>       // same look, explicit
<button type="button" className="link" onClick={clear}>Clear</button>         // an action in text
<Button variant="link" size="sm" onClick={edit}>Edit</Button>                 // the same, via Button
<Link className="link quiet sm" to="/changes">See all changes →</Link>        // standing alone
<td><button type="button" className="link quiet lib-name" onClick={open}>{name}</button></td>  // a row name that is a button
```

A layout class may sit beside `link` (`link quiet sm sif-card-cta` for its no-wrap and phone spacing), but it sets no colour, weight or underline of its own.

## Don't

- Write a new link class or a `text-decoration` rule for a container's links (`.my-note a { … }`): use `link` or `link quiet`.
- Use `link` on something that isn't a link or a button (a `<span>` or a `<div>`).
- Underline a row name, a menu entry, a breadcrumb or a tab.

No `LinkButton` component: `Button variant="link"` already is one, and `<button className="link">` is the same markup.

## Guard

`frontend/src/components/linkGuard.test.js` fails when a retired link class comes back (`evidence-link`, `linkish`, `lib-link`, `guide-full-link`), when a stylesheet restyles links inside a container that used to have its own look (`.saved-note a`, `.home-note a`, `.first-run-more a`, `.first-run-agent a`, `.recent-models-head a`, the RBD run-history links, `a.home-panel-all`), and when a stylesheet has more `text-decoration` (underline or none) rules than `linkGuard.baseline.json` allows it. That count may only shrink.

The rendered check is `frontend/smoke/standalonelinks.spec.js`: on the main pages at 1280px it counts the links that stand alone (their parent has no more than a few characters of text of its own; tables, navs, menus, tab lists and trees left out) and are drawn underlined. `smoke/links.allow.json` says how many each page may have (none since December 2026), and `linkGuard.test.js` keeps that file's total at the baseline's `standalone` (0), so the count can only fall.
