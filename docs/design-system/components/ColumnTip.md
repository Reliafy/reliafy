# ColumnTip

A column heading's help: the one "?" `Tip` after the heading's words, its guidance shown **on press** as a help line under them, inside the heading cell. A `title` on a `<th>` never reaches a phone or a keyboard.

## Use

```jsx
<th>Parameters <ColumnTip about="Parameters">Number of parameters fitted</ColumnTip></th>
<th className="num">Failure rate <ColumnTip about="Failure rate">…</ColumnTip><span className="th-unit">per million hours</span></th>
```

- Children are the words (a string). With none, nothing renders, so a column list can pass `c.help` whether or not a column has any.
- `about` names the column for a screen reader ("About parameters"); pass the heading's words.
- Put it after the heading's words and before a `th-unit` line.
- It's `Tip` underneath (`TipButton` and `TipText`, `components/Tip.md`): the same 20px disc (a 40px target on a phone), closed the same ways (the "?" again, or Escape, which leaves the pane or dialog the table is in open), the words as its hover title too, the help line in `field-help`. In a heading it wraps (a header cell is otherwise one line) between about 12 and 24 characters' width (from 7 on a phone, so opening it doesn't push the last column off the screen).

## When

- Help that says what a column means or how it's worked out ("Probability that every event in the cut set has occurred").
- **Not** for a heading cut short or shortened: there a `title` with the whole name is right (`<th title="Fussell-Vesely">FV</th>`, a phase name cut to fit). An abbreviation can also use `abbr`.

Source: `frontend/src/components/ui/ColumnTip.jsx`, `ColumnTip.css`. Guard: `reasonGuard.test.js` counts `<th>`s with a `title` per file (`reasonGuard.baseline.json`, shrink only).
