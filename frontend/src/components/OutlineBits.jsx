import "./Outline.css";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import IconButton from "./ui/IconButton.jsx";

// Small pieces every outline shares (the asset tree pane, the RCM worksheet):
// the open/close arrow, the filter's text marked in a name, and the level
// buttons (1 · 2 · 3 · All, then Close everything).

export const Chevron = () => (
  <svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true">
    <path d="M6 3.5 10.5 8 6 12.5" stroke="currentColor" strokeWidth="1.8" fill="none" strokeLinecap="round" />
  </svg>
);

// The text with the filter's words marked.
// A push pin: a branch of the tree pinned (only it shown).
export const PinIcon = ({ size = 14 }) => (
  <svg viewBox="0 0 16 16" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.5"
       strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M9.5 2 14 6.5l-1.6.6-2.6 2.6-.4 3L8 11.3 4.7 14.6M5.6 8l-1-1.4 3-.4 2.6-2.6.6-1.6M4.7 11.3 2 14" />
  </svg>
);

export function Highlight({ text, query }) {
  const q = query.trim();
  const i = q ? text.toLowerCase().indexOf(q.toLowerCase()) : -1;
  if (i < 0) return text;
  return <>{text.slice(0, i)}<mark>{text.slice(i, i + q.length)}</mark>{text.slice(i + q.length)}</>;
}

// Open the outline to a level, everything, or close everything. `names`
// (optional) says what each level is, for the buttons' titles; `value` is the
// level the outline is open to (openLevel in outlineTree.js), null once a row
// is opened or closed by hand.
export function LevelButtons({ levels, value = null, onLevel, onCloseAll, names, className = "tp-levels cluster flex-nowrap gap-1-5" }) {
  const options = [
    ...levels.map((n) => ({
      value: n, label: String(n), ariaLabel: `Open to level ${n}`,
      title: names?.[n - 1] ? `Open to level ${n}: ${names[n - 1]}` : `Open to level ${n}`,
    })),
    { value: Infinity, label: "All", ariaLabel: "Open everything", title: "Open everything" },
  ];
  return (
    <div className={className}>
      <span className="tp-levels-label" aria-hidden="true">Levels</span>
      <SegmentedControl size="sm" label="Open the tree to a level" value={value} options={options} onChange={onLevel} />
      <IconButton variant="secondary" size="sm" onClick={onCloseAll} label="Close everything">
        <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><rect x="2.5" y="2.5" width="11" height="11" rx="2" stroke="currentColor" strokeWidth="1.4" fill="none" /><path d="M5.5 8h5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" /></svg>
      </IconButton>
    </div>
  );
}
