import "./Swatch.css";

// A colour key: the small dot, square, bar or line that ties words to a colour
// on a chart or diagram (docs/design-system/components/Swatch.md). The colour is
// passed in from where it already comes from (a plotTheme helper such as
// COLORWAY or causeColor, a node's colour, or a token as var(--…)); Swatch never
// picks one itself.
//
//   color     any CSS colour or background (default currentColor)
//   border    an outline colour (a toned square that matches a heat-map cell)
//   shape     "dot" (default), "square", "bar" (wider than tall, a strip's cell)
//             or "line" (a chart line; `dashed` for a dashed one)
//   size      "sm" (6px, in a chip or status line), "md" (10px, default) or
//             "lg" (12px): the swatch-* size tokens
//   children  optional words: the swatch and its words as one inline row that
//             stays together, the words wrapping beside it
//   className layout only, or a fill CSS can't take as a colour (a pattern)
//
// The swatch is hidden from screen readers: the words carry the meaning.
const SHAPES = new Set(["dot", "square", "bar", "line"]);
const SIZES = new Set(["sm", "md", "lg"]);

export default function Swatch({ color, border, shape = "dot", size = "md", dashed = false, className, style, children }) {
  const s = SHAPES.has(shape) ? shape : "dot";
  const cls = ["swatch", `swatch-${s}`, s === "line" ? null : `swatch-${SIZES.has(size) ? size : "md"}`,
    dashed && s === "line" ? "is-dashed" : null, border ? "has-border" : null, children == null ? className : null].filter(Boolean).join(" ");
  const vars = { ...(color ? { "--swatch-color": color } : {}), ...(border ? { "--swatch-border": border } : {}), ...style };
  const mark = <span className={cls} style={Object.keys(vars).length ? vars : undefined} aria-hidden="true" />;
  if (children == null) return mark;
  return (
    <span className={"swatch-label" + (className ? " " + className : "")}>
      {mark}
      <span className="swatch-text">{children}</span>
    </span>
  );
}
