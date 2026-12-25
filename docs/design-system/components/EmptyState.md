# EmptyState

What a list, tab, panel or page shows when it has nothing yet: a heading that says so, one line on what goes here, the ways to add the first one, a sample and the guide. It is the one empty state: `TabLanding` (Explorer tabs), `SectionEmpty` (section lists) and the RBD tabs' empty state grew into it, and the old `.empty` / `card empty` class and about 40 one-off empty classes are gone. `frontend/src/components/emptyStateGuard.test.js` fails if one comes back. See `../consolidation.md` (role 4).

A failed load is never an empty state (`LoadFailed`), and nothing shows it before the answer is in (`Loading`). Words still being worked out ("Working out the spares…") are a `Loading` label, not an empty state.

## Forms

- **Block** (the default): for a whole list, tab, panel or page. A `card` of its own, or `card={false}` inside a card, panel or pane that already draws one (a Panel section, the Explorer's side, a modal).
- **Inline** (`inline`): one quiet line for a small spot: a list or search with no matches, a short card, a chart with too few points, a line inside a Home card. `as` sets the element (`p` by default; `li` inside a list, `div` where it holds a block).

## Props

| Prop | What it is |
|---|---|
| `title` | The heading: says there's nothing here ("No models yet", "No missions here"). A heading at `level` (3 by default; 2 where it stands for a page's content). |
| `body` | One line under it: what goes here, in plain words. Plain-text `children` are drawn the same way. |
| `children` | Anything more, after the line: a short list, a small form, a note. |
| `actions` | `[{id, label, onSelect, primary?, disabled?, reason?}]`: the ways to add the first one, as buttons. At most one primary (the usual way); a disabled one shows its reason beside it (`Button`'s `reason`). |
| `action` | Ready-made controls for the same row (a `Link`, a section's own New button, a menu button). |
| `none` | The words in place of the buttons when nothing can be added here, saying why ("This dataset is read-only, so none can be added here."). |
| `guide` | A guide's slug, for **Read the guide**. `help` (`{walkthrough?, guide?}`) instead offers the tour; `guideLabel` changes the link's words ("How failure reports work"). |
| `sample` | `{to, label}`: a link to a sample to open (or a ready-made node). |
| `more` | A quiet last line (`fs-13`): "Samples hidden? Restore the sample data in Settings" (`SamplesHidden`; not in a team's workspace, which has no samples), extra guides. |
| `art` | A small picture above the heading (the RBD tabs' Input–block–Output sketch). Decorative: hidden from screen readers, so never the only place something is said. |
| `card` | `false` inside something that already draws a card. |
| `status` | `role="status"`: where it appears in place of something the user was looking at (an RBD tab whose diagram lost its blocks). |
| `label` | The region's name, where it must stay the same whatever the heading says: a panel that is an empty state in one case and results in another keeps one name ("This position's risk now") for both. Without it a block `section` is named by its heading. |
| `inline`, `as` | The inline form and its element. |
| `className`, `style` | The spot's own name (for tests: `missions-landing`, `models-landing`) and layout only (a margin, centring, a pane's padding). Colour, type and spacing inside are the component's. |

`SamplesHidden({help})`, exported beside it, is the section lists' last line: hidden samples come back from Settings, then the section's guide.

## Look

- Block: left-aligned, at most 68 characters wide, `space-3` between its parts. Heading `heading-sm` (16/24, 600, `text`); the line `body` (14/20) in `text-secondary`. The block sets `body` type itself, so a form inside is never larger than its fields. In its own card: `radius-lg`, `space-6` padding (the `card`); without one, `space-4` above and below.
- The actions row wraps, `space-3` apart: buttons, then the sample link, then Read the guide as a link. A long label wraps inside the card; nothing makes a 400px phone scroll sideways.
- Inline: `fs-13` in `text-secondary`, no margin; a link in it is `accent-text`.
- Never centred text in a tall box, a dashed border, or a grey panel of its own: those were the old one-offs.

## Words

- The heading says what's missing ("No reports yet"), not "Empty" or "Nothing to show".
- The line says what goes here and how it gets here, the answer first. Name the control the user will press ("Tick tasks in What it needs, then Package selected…").
- A section's empty list links to a sample and a guide where one exists (the landing-page rule).
- Sentence case; the single ellipsis character (…).

## Behaviour

- Shown only once the answer is in: `Loading` until then, `LoadFailed` if the read failed.
- A section page's empty list, an Explorer tab's empty state and a tool's "before the first answer" state all use it, so the same situation reads the same everywhere.
- Not on a phone where the tree is the screen: the row's ⋯ menu has the same actions there.

## Left as they are

These match the guard's pattern but aren't empty states (listed in the guard with the reason): a control's own no-match row (`sel-none` in a searchable Select, `cf-none` in a column filter), a dash for a missing value in a table cell (`rt-none`, `ms-rec-none`, `ds-tu-none`), the dashed "+ Decision" chip (`chip-empty`), a tree-table cell's hint (`tt-empty-hint`), the words inside a block on the RBD canvas (`rbd-comp-empty`), RCM worksheet field values (`rim-empty`, `rw-notes-none`, `rw-basedon-none`), and the state modifiers `is-none` / `is-empty`.

Source: `frontend/src/components/ui/EmptyState.jsx` and `EmptyState.css`. Built on it: `SectionEmpty` (`SectionPage.jsx`), `RbdEmptyState` (the RBD tabs' words and sketch), the Explorer's Missions and Models tabs, and every list, panel and page that was on a one-off class.
