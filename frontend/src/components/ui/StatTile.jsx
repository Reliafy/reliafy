// One key figure: a short label, its value (unit and bound included) and an optional hint
// (docs/design-system/components/StatTile.md). ResultSummary lays several out in a row.
//
//   label   "B10 life", "Optimal replacement age"
//   value   already formatted through format.js ("4,340 h")
//   hint    optional, one line under the value (a bound, a basis: "90% one-sided: at least 3,810 h")
//   title   optional, the exact value when the shown one is shortened ("< 0.0001": expectedTitle)
//   tone    optional, only for a test against a target the user set or a figure that rests on a
//           placeholder: "good" (✓) | "caveat" (!) | "bad" (✕); the glyph says it as well as the colour
const GLYPH = { good: "✓", caveat: "!", bad: "✕" };

export default function StatTile({ label, value, hint, tone, title, className }) {
  const g = GLYPH[tone];
  return (
    <div className={"stat" + (g ? ` stat-${tone}` : "") + (className ? ` ${className}` : "")}>
      <div className="k">{label}</div>
      <div className="v" title={title || undefined}>{g && <span className="stat-glyph" aria-hidden="true">{g}</span>}{value}</div>
      {hint && <div className="rs-hint">{hint}</div>}
    </div>
  );
}
