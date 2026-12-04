# Tip

The one "?" tip, and the rule for hover text. A few words of guidance behind a small "?" disc beside a heading, shown **on press**, as a help line under the heading, so it works on a phone and from the keyboard, where a hover title never shows.

## Use

- `Section` and `Panel.Section` draw it for their `tip` prop; that's the usual way to get one. Write `tip="…"` on the section, not your own "?".
- Anywhere else (a column heading's help, a control's guidance), use the parts directly:

```jsx
import { TipButton, TipText, useTip } from "./ui/Tip.jsx";
const tip = useTip();
<TipButton tip="What the column counts…" about="Failures" state={tip} />   // beside the heading
<TipText tip="What the column counts…" state={tip} className="my-tip-place" /> // under it
```

- `about` names what it's about: the button is "About failures" to a screen reader. The tip's words are also its hover title.
- `className` on `TipText` places the line in its context (layout only: margin, padding).

## Look

- A 20px disc (`radius-full`), a 1px `border`, a "?" in `fs-12` at 600, `text-secondary`; open, the disc and "?" turn `accent-border` / `accent-text`. On a phone it's 28px (`button.tip-btn` in `index.css`).
- The words are `field-help` (`help` style: 12/16, `text-secondary`), under the heading, and stay until the "?" is pressed again.
- Never a popover, never a modal, never hover-only.

## Which "?" is which

- **A page's guide** is `HelpLink` ("Read the guide", "Take the tour"), after the purpose in the page header. Not a "?".
- **A section's guidance** is this `Tip`.
- **A term's reference entry** (a model's "What is this model?") is `RefLink`: a "?" that opens the entry in the Help drawer. It goes somewhere; a `Tip` shows words in place.
- The top bar's "?" opens Help (the page's guide). It's the frame's own button.

## Hover text (`title`)

Hover text is invisible on a phone and to the keyboard, so it never carries something the user needs (`consolidation.md`, job 34):

- **A greyed control's reason** is a muted line beside the control (like `FormModal`'s `missing`: "Choose a model first."), not a `title` on the disabled button.
- **A column's help** is a `Tip` by its heading, not a `title` on the `<th>`.
- **`title` is for text cut short** (an ellipsis shows the whole name on hover) and as a second copy of words already on screen (a `Tip`'s own words, a segment's longer label).
- About 530 meaningful `title`s are still in the app (159 spans, 132 buttons, 94 column headers, 83 chips); they move to the rule as files are touched.

Source: `frontend/src/components/ui/Tip.jsx`; styles `button.tip-btn` in `frontend/src/index.css`. Retired: `psec-tip` (Section's own) and `pnl-sec-tip` (Panel's own, which had no border and no open state).
