import Swatch from "./Swatch.jsx";
import "./Swatch.css";

// A legend outside a chart or diagram: a row of swatches with their words that
// wraps on a narrow screen (docs/design-system/components/Swatch.md). Plotly's
// own legend stays inside its chart; this is for a key under a table, a strip,
// a heat map or a diagram.
//
//   items     [{ key?, label, color, border, shape, size, dashed, className }]:
//             each a Swatch and its words
//   note      optional words for the whole key, on their own line after it
//   label     the list's accessible name ("Legend", "Snapshots on the chart")
//   children  extra <li>s of your own (an interactive entry), after the items
//   className layout only (margins)
// Other props (aria-hidden, onMouseLeave) go on the <ul>.
export default function Legend({ items = [], note, label, className, children, ...rest }) {
  return (
    <ul className={"legend" + (className ? " " + className : "")} aria-label={label} {...rest}>
      {items.filter(Boolean).map(({ key, label: words, ...sw }, i) => (
        <li key={key ?? (typeof words === "string" ? words : i)} className="legend-item">
          <Swatch {...sw} />
          <span>{words}</span>
        </li>
      ))}
      {children}
      {note && <li className="legend-note">{note}</li>}
    </ul>
  );
}
