// The layouts a model page's tab body uses (the frame is ModelFrame.jsx).
// Each fills the body's height on a desktop screen and stacks on a phone:
//
//   PlotPanel     L1  a chart that fills the height, a panel beside it
//   (ChartPair)   L2  two charts kept wide enough to read (ChartPair.jsx)
//   ChecksGrid    L3  Diagnostics: small checks (CheckCard), a side column
//   (Calculator)  L4  the calculator keeps its own layout (Calculator.jsx)
//   TablePanel    L5  a table that scrolls inside its card, a panel beside it
//   NumbersSheet  L6  cards of figures
//
// and the pieces inside them: PlotCard (a bordered chart box), ScrollCard (a
// card whose body scrolls inside it) and CheckCard (one check: its question,
// the technical name in brackets, its test figure, what it found and a chart
// or a short table).
import Chip from "../ui/Chip.jsx";
import Panel from "../Panel.jsx";
import "./ModelLayouts.css";

const cx = (...names) => names.filter(Boolean).join(" ");

export function PlotPanel({ plot, below, side, className, sideClassName }) {
  return (
    <div className={cx("detail-panel life-panel mf-l1", className)}>
      <div className="mf-main">
        {plot}
        {below}
      </div>
      {side && <div className={cx("aside mf-side", sideClassName)}>{side}</div>}
    </div>
  );
}

// A chart in a bordered box that fills its share of the height. ``title``
// (optional) sits above it; ``controls`` (a switch) under it.
export function PlotCard({ title, children, controls, className }) {
  return (
    <div className={cx("mf-plot-card", className)}>
      {title && <h3 className="mf-plot-title">{title}</h3>}
      {children}
      {controls && <div className="mf-plot-controls">{controls}</div>}
    </div>
  );
}

// The checks grid of the Diagnostics tab: the checks (CheckCard) in a grid
// that shares the height, and a side column (fit statistics, test figures) that
// scrolls inside itself.
export function ChecksGrid({ children, side, toolbar, className }) {
  return (
    <div className={cx("detail-panel mf-l3", className)}>
      <div className="mf-l3-main">
        {toolbar && <div className="mf-l3-toolbar">{toolbar}</div>}
        <div className="mf-checks">{children}</div>
      </div>
      {side && <div className="mf-l3-side">{side}</div>}
    </div>
  );
}

// A test's figure as a neutral chip: its statistic and p-value ("χ² 3.21 · p = 0.201"), from
// checkFigure (modelChecks.js). Never a reading ("OK", "Check"): what the figure means is the
// analyst's call. Nothing for a check with no test figure.
export function CheckFigure({ figure }) {
  if (!figure) return null;
  return <Chip className="mf-check-figure">{figure}</Chip>;
}

// One check. ``question`` is its title ("Does the curve follow the data?"),
// ``term`` the technical name shown in brackets after it, ``figure`` its test's
// statistic and p-value (none for a check to read rather than a test) and
// ``finding`` the one line of figures it found. ``chart``: the children are a
// filling chart; otherwise they scroll inside the card.
export function CheckCard({ question, term, figure, finding, children, chart = false, className, footer }) {
  return (
    <section className={cx("mf-check", chart && "mf-check-chart", className)} aria-label={question}>
      <div className="mf-check-head">
        <h3 className="mf-check-q">
          {question}
          {term && <span className="text-muted"> ({term})</span>}
        </h3>
        <CheckFigure figure={figure} />
      </div>
      {finding && <p className="mf-check-finding text-muted sm">{finding}</p>}
      <div className={chart ? "mf-check-plot" : "mf-check-body"}>{children}</div>
      {footer && <div className="mf-check-foot text-muted xs">{footer}</div>}
    </section>
  );
}

export function TablePanel({ main, side, className }) {
  return (
    <div className={cx("detail-panel mf-l5", className)}>
      <div className="mf-l5-main">{main}</div>
      {side && <div className="mf-l5-side">{side}</div>}
    </div>
  );
}

export function NumbersSheet({ children, className }) {
  return <div className={cx("detail-panel mf-l6", className)}>{children}</div>;
}

// A card whose body scrolls inside it: a compact inline Panel (its title, a quiet line under it,
// an action at the right), then the content, which scrolls inside the card.
export function ScrollCard({ title, sub, actions, children, className }) {
  return (
    <Panel mode="inline" compact className={cx("mf-scroll-card", className)} bodyClassName="mf-scroll-body"
           title={title} sub={sub} aside={actions}>
      <div className="mf-scroll" tabIndex={0} role="region" aria-label={typeof title === "string" ? title : undefined}>
        {children}
      </div>
    </Panel>
  );
}
