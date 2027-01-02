# LabelDrawing

A printed label: a QR code, a name and a code, at its true size in mm. The Labels page shows one beside the choices, and draws every one on the sheets it prints.

```jsx
<LabelDrawing label={{ name: "Pump 1", code: "P-101" }} size={{ w: 63.5, h: 38.1 }} address={scanAddress(origin, id)} />
```

- **Paper, not the app.** Black on white in either theme, in mm. The only raw colours in it are those two, and its type goes by the label's size (`labelLayout`), not the app's scale. On a page it sits in a hairline frame.
- **The code comes first.** It takes the label's height, then the words get what's left: beside it where the label is wider than it's tall, else under it. Never put a logo on it or colour it.
- The name takes up to three lines and is cut there; the code under it isn't.
- **The address says nothing** but an id (`/a/<id>`). Nothing about the asset goes in it, or in anything shown before a sign-in.

## Sheets

`sheetsOf` fills them in order, after the labels already used. Every row of a sheet is laid out, so one that's part filled still starts at the top. Each size is a sheet people can buy: a new one goes in `LABEL_SIZES` with its real measurements, never a guess. Paper is a named `@page`, because the app keeps a stylesheet once it's loaded.

Source: `frontend/src/components/LabelDrawing.jsx`, `Labels.css`, `frontend/src/labels.js`, `frontend/src/qr.js`.
