# Swatch and Legend

The one colour key. `Swatch` is the small dot, square, bar or line that ties words to a colour on a chart, diagram or heat map; `Legend` is a row of swatches with their words, outside a chart. Files: `frontend/src/components/ui/Swatch.jsx`, `Legend.jsx`, `Swatch.css`.

## Swatch

```jsx
<Swatch color={COLORWAY[i % COLORWAY.length]} />                 // a dot on its own (in a flex row)
<Swatch color={causeColor(i)}>{name}</Swatch>                    // a dot and its words, one inline row
<Swatch shape="square" size="lg" color="var(--danger-bg)" border="var(--danger)" />
<Swatch shape="line" dashed color="var(--text)" />
```

### Props

- `color` — any CSS colour. **Pass it in from where it already comes from:** a `plotTheme.js` helper (`COLORWAY`, `ACCENT`, a chart's own colour function such as `causeColor`), a record's colour (a data-model kind's), or a token as `var(--…)`. Swatch never picks a colour and never takes a raw hex. Without one it uses `currentColor`.
- `border` — an outline colour, for a toned square that matches a heat-map cell (`--danger-bg` with a `--danger` edge).
- `shape` — `dot` (default), `square`, `bar` (16 × 12, a strip's cell) or `line` (a chart line; `dashed` for a dashed one).
- `size` — `sm` (6px: inside a chip or a status line), `md` (10px, default: a series or kind beside its name), `lg` (12px: a key in a legend that sits beside a bigger mark, a square key). The `swatch-*` size tokens; a line is `swatch-line` long and `swatch-stroke` thick.
- `children` — optional words. The swatch and its words become one inline row (`swatch-label`, gap `space-1-5`), the words wrapping beside the swatch. Use this in table cells and list rows instead of a bare span next to text.
- `className` — layout only, or a fill CSS can't express as a colour (the operating plan's hatching, the data model's open ring); write it as `.swatch.your-class` in your stylesheet.

The swatch is `aria-hidden`: **the words carry the meaning**, never the colour alone.

## Legend

```jsx
<Legend label="Key to the strip" items={[
  { label: "set runs", shape: "bar", color: "var(--accent)" },
  rate && { label: "a rate, spread over the day", shape: "bar", className: "op-spread-key" },
]} note="Columns are severity classes." />
```

- `items` — `[{ label, color, border, shape, size, dashed, className, key? }]`; falsy entries are skipped, so a conditional item is `cond && {…}`.
- `note` — words for the whole key, on their own line after it.
- `label` — the list's accessible name. Pass `aria-hidden` instead when the key only repeats what each cell already says in words (the criticality matrix).
- `children` — your own `<li>`s after the items, for an interactive entry (the vibration spectrum's removable snapshot chips each hold a `Swatch shape="line"`).
- `className` — the legend's place (margins) only.

A Legend is a `<ul>` that wraps: `space-1` between rows, `space-3` between keys, 12/16 text in `text-secondary`. It has no margin of its own.

## Rules

- **One key, one component.** No new `*-dot`, `*-swatch` or `*-key` classes for a colour key; `swatchGuard.test.js` fails on the retired ones and on any new `-dot`/`-swatch` class (the few that aren't colour keys are listed there with why).
- **Plotly's own legend stays inside its chart** (`plotTheme.js` places it). Use `Legend` for a key under a table, a strip, a heat map or a diagram, and `Swatch` where a table or panel names a chart's series.
- **The colour matches the mark exactly**: take it from the same helper or token the chart or cell uses, so the key can't drift from what it explains.
- Status dots that pulse or follow a row's state (the chat's tool calls, the RBD's save status) aren't colour keys and keep their own small rules.
