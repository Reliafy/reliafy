// The model pages' shared frame: the header (breadcrumb, name, the answer
// line, the actions top right), one row of tabs on the page under it, and the
// tab's body in a card filling the height left (Tabs.md, "Where tabs go"), so no tab scrolls the page on a desktop screen. Long
// things (tables, lists) scroll inside their own card. On a phone the page
// scrolls as usual, with the answer and the chart on the first screen.
//
// A model page uses it in two parts, so the tabs can stay with the result
// they belong to:
//
//   <ModelFrame crumbs title badges answer actions share menu id>   the page
//     <ModelTabs tabs value onChange>{the tab's body}</ModelTabs>   the result
//   </ModelFrame>
//
// and each tab's body is one of the layouts in ModelLayouts.jsx (plot and
// panel, checks grid, calculator, table and panel, numbers sheet).
//
// ``embedded``: a frame inside another page (the fit wizard's result): a
// height of its own instead of the screen's.
import { Fragment, useEffect, useLayoutEffect, useRef } from "react";
import PageHeader from "../ui/PageHeader.jsx";
import Tabs, { panelId, tabId } from "../ui/Tabs.jsx";
import Card from "../ui/Card.jsx";
import { answerFigure } from "../../modelFrame.js";
import { installPrintFit } from "../../printFit.js";
import "./ModelFrame.css";

const PHONE = "(max-width: 720px)";

// Size the frame to the window below its own top (the app bar, a banner,
// a share page's bar), so the tab body knows its height.
function useFillHeight(ref, enabled) {
  useLayoutEffect(() => {
    const el = ref.current;
    if (!enabled || !el || typeof window === "undefined") return undefined;
    let last = "";
    const set = () => {
      if (window.matchMedia?.(PHONE).matches) {
        if (last) { el.style.removeProperty("--mf-h"); last = ""; }
        return;
      }
      const top = el.getBoundingClientRect().top + window.scrollY;
      let px = Math.max(480, Math.floor(window.innerHeight - top));
      let h = `${px}px`;
      if (h !== last) { el.style.setProperty("--mf-h", h); last = h; }
      // Padding below the frame (a share page's column) would still scroll
      // the page: take it off too.
      const over = document.documentElement.scrollHeight - window.innerHeight;
      if (over > 0 && px - over >= 480) {
        px -= over;
        h = `${px}px`;
        el.style.setProperty("--mf-h", h);
        last = h;
      }
    };
    set();
    window.addEventListener("resize", set);
    // A banner or bar above that appears later moves the frame down.
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(set) : null;
    ro?.observe(document.body);
    return () => { window.removeEventListener("resize", set); ro?.disconnect(); };
  }, [ref, enabled]);
}

// The answer line: short phrases (modelFrame.js answerParts), each figure in bold with its range under it.
export function AnswerLine({ parts, children }) {
  const list = (parts || []).filter(Boolean);
  if (!list.length && !children) return null;
  return (
    <p className="mf-answer cluster items-start" aria-label="The answer">
      {/* The dots and brackets are for a copy, a print and a screen reader; the layout says the same by eye. */}
      {list.map((p, i) => {
        const figure = typeof p === "string" ? answerFigure(p) : null;
        return (
          <Fragment key={i}>
            {i > 0 && <span className="sr-only"> · </span>}
            {figure ? (
              <span className="mf-answer-part stack gap-0">
                <b>{figure[0]}</b><span className="mf-answer-range text-muted xs"><span className="sr-only"> (</span>{figure[1]}<span className="sr-only">)</span>{figure[2]}</span>
              </span>
            ) : <span className="mf-answer-part">{p}</span>}
          </Fragment>
        );
      })}
      {children}
    </p>
  );
}

// On paper a model's own page is laid out as its shared page is: the charts drawn at the paper's width,
// over what goes with them. A shared page and a report do it for themselves.
function usePrintFit(ref, enabled) {
  useEffect(() => {
    if (!enabled || ref.current?.closest(".public-page, .rc-view")) return undefined;
    let off = null;
    let live = true;
    import("../../chartRedraw.js").then(({ drawChartAt }) => { if (live) off = installPrintFit(".model-frame", drawChartAt); }).catch(() => {});
    return () => { live = false; off?.(); };
  }, [ref, enabled]);
}

export default function ModelFrame({
  crumbs, title, badges, answer, primary, actions, menu, id, embedded = false, className, children, notice,
}) {
  const ref = useRef(null);
  useFillHeight(ref, !embedded);
  usePrintFit(ref, !embedded);
  return (
    <div ref={ref} className={"app model-frame" + (embedded ? " mf-embedded" : "") + (className ? " " + className : "")}>
      {(title || crumbs) && (
        <PageHeader
          className="mf-header"
          crumbs={crumbs}
          title={title}
          badges={badges}
          primary={primary}
          actions={actions}
          menu={menu}
          id={id}
        >
          {Array.isArray(answer) ? <AnswerLine parts={answer} /> : answer}
        </PageHeader>
      )}
      {notice}
      <div className="mf-content">{children}</div>
    </div>
  );
}

// The tab row, on the page, and the active tab's body in the card under it.
// ``before`` sits between them (a notice that belongs to every tab). With no
// tabs (a one-view model) the body alone, in its card.
export function ModelTabs({ tabs, value, onChange, idPrefix = "mf", label = "Model views", before, children }) {
  if (!tabs?.length) return <div className="mf-result"><Card className="mf-card mf-body mf-single">{children}</Card></div>;
  return (
    <div className="mf-result">
      <Tabs tabs={tabs} value={value} onChange={onChange} label={label} idPrefix={idPrefix} className="mf-tabs" />
      {before}
      <Card
        className={`mf-card mf-body mf-body-${value}`}
        role="tabpanel"
        id={panelId(idPrefix)}
        aria-labelledby={tabId(idPrefix, value)}
      >
        {children}
      </Card>
    </div>
  );
}
