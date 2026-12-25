import { Fragment, useId, useState } from "react";
import MoreMenu from "./ui/MoreMenu.jsx";
import { TipButton, TipText, useTip } from "./ui/Tip.jsx";
import { CloseIcon, ExpandIcon, ShrinkIcon } from "./icons.jsx";
import cx from "../cx.js";
import { ESC_FIELDS, escapeAction, panelTools, sectionSummary, visibleFacts } from "./panel.js";
import "./Panel.css";

// One Panel for every place that shows one record, or groups a record's figures. Four parts, in
// this order, each left out when not needed: the head (kind line with ⤢ ⋯ ×; the name, a status,
// the answer in one sentence, one primary action), the key facts (ruled rows, value over its
// bound), the sections (bordered cards that fold) and the footer (the record's own actions, a save
// status, one destructive action last). Guideline: docs/design-system/components/panel.md.
//
// Its modes (panel.js): side, wide, inline, sheet. Never a modal.

// The head alone, for a form that wraps head, body and footer itself (a task's form).
//   kind, kindIcon, where      the kind line: "Failure mode", "Life model · Weibull"
//   title / heading            the name (an h2 with headingRef), or a node of the caller's own
//   path                       a line between the kind line and the name (the way up)
//   sub                        a quiet line under the name (where it's from)
//   status                     chips beside each other
//   answer                     the answer in one sentence
//   actions                    one primary (and at most one secondary)
//   more                       [{id, label, onSelect, …}] for the ⋯ menu; moreLabel names it
//   onExpand / onCollapse      both, to offer ⤢ and ⤡ (never on a phone)
//   onClose, closeLabel        × (‹ Back on a sheet)
//   aside                      a node at the right of the title row (inline: a CSV button)
//   closeDisabled              × (‹ Back) greyed: a form in the panel is saving (Panel's `locked`)
export function PanelHead({
  mode = "side", kind = null, kindIcon = null, where = "", kindTitle,
  title = null, heading = null, headingRef, headingLevel, titleTip,
  path = null, sub = null, status = null, answer = null, actions = null, aside = null,
  more = null, moreLabel = "More", onExpand = null, onCollapse = null, onClose = null, closeLabel = "Close the details",
  closeDisabled = false, className,
}) {
  const tools = panelTools({ mode, canExpand: !!(onExpand && onCollapse), more: !!more?.length, canClose: !!onClose });
  const H = `h${headingLevel || (mode === "inline" ? 3 : 2)}`;
  const back = tools.includes("back");
  const kindLine = mode !== "inline" && (kind || tools.some((t) => t !== "back"));
  const toolButtons = tools.map((t) => {
    switch (t) {
      case "expand":
        return <button key={t} type="button" className="ghost sm pnl-tool" onClick={onExpand}
                       title="Show these details across the table, the tree kept beside them" aria-label="Expand the details"><ExpandIcon /></button>;
      case "collapse":
        return <button key={t} type="button" className="ghost sm pnl-tool" onClick={onCollapse}
                       title="Show the table again, with these details beside it (Esc)" aria-label="Back to table"><ShrinkIcon /></button>;
      case "more":
        return <MoreMenu key={t} label={moreLabel} items={more} className="pnl-tool" />;
      case "back":
        return null; // on its own row, first (below)
      case "close":
        return <button key={t} type="button" className="ghost sm pnl-tool" onClick={onClose} aria-label={closeLabel} title="Close (Esc)"
                       disabled={closeDisabled}><CloseIcon /></button>;
      default:
        return null;
    }
  });
  return (
    <header className={cx("pnl-head", className)}>
      {/* A phone: the way out first, where a phone's back sits. Its name says what it does. */}
      {back && (
        <button type="button" className="ghost pnl-back" onClick={onClose} aria-label={`Back (${closeLabel.toLowerCase()})`} title="Close (Esc)"
                disabled={closeDisabled}>
          <span aria-hidden="true">‹</span> Back
        </button>
      )}
      {kindLine && (
        <div className="pnl-kindrow">
          {kind ? (
            <div className="pnl-kind" title={kindTitle || (where ? `${typeof kind === "string" ? kind : ""} · ${where}` : undefined)}>
              {kindIcon}
              <span className="pnl-kind-name">{kind}</span>
              {where ? <span className="pnl-where"> · {where}</span> : null}
            </div>
          ) : <span />}
          {tools.some((t) => t !== "back") && <div className="pnl-tools">{toolButtons}</div>}
        </div>
      )}
      {path}
      {(heading || title != null || aside || (mode === "inline" && more?.length)) && (
        <div className="pnl-titlerow">
          {heading || (title != null && <H className="pnl-title" tabIndex={-1} ref={headingRef} title={titleTip}>{title}</H>)}
          {(aside || (mode === "inline" && more?.length > 0)) && (
            <div className="pnl-titleaside">
              {aside}
              {mode === "inline" && more?.length > 0 && <MoreMenu label={moreLabel} items={more} className="pnl-tool" />}
            </div>
          )}
        </div>
      )}
      {sub && <p className="pnl-sub text-muted sm">{sub}</p>}
      {status && <div className="pnl-status cluster gap-1-5">{status}</div>}
      {answer && <p className="pnl-answer text-muted sm">{answer}</p>}
      {actions && <div className="pnl-actions actions items-stretch">{actions}</div>}
    </header>
  );
}

// A bound string split at its " · " so each half stays whole when the line wraps.
function boundParts(bound) {
  if (typeof bound !== "string" || !bound.includes(" · ")) return bound;
  const parts = bound.split(" · ");
  return parts.map((p, i) => <Fragment key={i}>{i > 0 ? " · " : null}<span className="pnl-b-part">{p}</span></Fragment>);
}

// One key fact: the label left in secondary text, the value right in tabular numerals, its bound
// under it in smaller grey type. With onClick the value is a button whose hit area covers the row:
// the way deeper sits on the row itself ("AIC 412.6 ›"). `text`: sentences somebody wrote, not a figure:
// they read from the left at the row's full width under their label, in the text's own weight.
export function PanelFact({ label, value, bound = null, text = false, onClick = null, ariaLabel, title, className, ariaHaspopup }) {
  return (
    <div className={cx("pnl-fact", onClick && "is-link", text && "is-text", className)}>
      <dt className="pnl-fact-k">{label}</dt>
      <dd className="pnl-fact-v">
        {onClick ? (
          <button type="button" className="plain pnl-v pnl-fact-go" onClick={onClick} aria-label={ariaLabel} aria-haspopup={ariaHaspopup}>
            {value} ›
          </button>
        ) : <span className="pnl-v">{value}</span>}
        {bound && <span className="pnl-b text-muted xs" title={title}>{boundParts(bound)}</span>}
      </dd>
    </div>
  );
}

// The key facts as one ruled box of rows (across, inline). `facts`: [{key?, label, value, bound?,
// text?, onClick?, ariaLabel?, title?}]; blanks drop out. `children`: more rows of the caller's own.
export function PanelFacts({ facts = [], label = "Key facts", className, children }) {
  const shown = visibleFacts(facts);
  if (!shown.length && !children) return null;
  return (
    <dl className={cx("pnl-facts", className)} aria-label={label}>
      {shown.map((f) => {
        const { key, ...rest } = f;
        return <PanelFact key={key || (typeof f.label === "string" ? f.label : undefined)} {...rest} />;
      })}
      {children}
    </dl>
  );
}

// A section: its own bordered card with a ruled head (title, count, an optional "?", one small
// action). It folds when `fold` is on (the default with a title): folded, it says what's inside
// (`summary`). With no title it's a plain card for a body that has its own structure.
// The props are Section's (ui/Section.jsx), plus summary, fold, defaultOpen, open / onToggle.
export function PanelSection({
  title = null, count = null, action = null, tip = null, aside = null, summary = "", label, id,
  headingLevel = 3, fold = true, defaultOpen = true, open: controlled, onToggle, page = false, className, bodyClassName, children,
}) {
  const [own, setOwn] = useState(defaultOpen);
  const tipState = useTip();
  const bodyId = useId();
  if (title == null) {
    return <div id={id} className={cx("pnl-sec pnl-sec-bare", className)} aria-label={label}>{children}</div>;
  }
  const folds = fold;
  const open = !folds || (controlled ?? own);
  const toggle = () => (onToggle ? onToggle(!open) : setOwn((o) => !o));
  const H = `h${headingLevel}`;
  const said = folds ? sectionSummary({ open, summary }) : null;
  return (
    <section id={id} className={cx("pnl-sec", page && "pnl-sec-page", open ? "is-open" : "is-folded", className)} aria-label={label || (typeof title === "string" ? title : undefined)}>
      <div className="pnl-sec-head">
        {/* The heading holds the button (a button's content isn't read as a heading), so the
            section keeps its heading for screen readers and the fold its expanded state. */}
        <div className="pnl-sec-label" onClick={folds ? (e) => { if (!e.target.closest("button")) toggle(); } : undefined}>
          <H className="pnl-sec-title">
            {folds ? (
              <button type="button" className="plain pnl-sec-toggle" aria-expanded={open} aria-controls={bodyId} onClick={toggle}>
                <span className="pnl-chev" aria-hidden="true">›</span>{title}
              </button>
            ) : title}
          </H>
          {count != null && <span className="pnl-count">{count}</span>}
          {said && <span className="pnl-sec-sum text-muted xs">{said}</span>}
        </div>
        {tip && <TipButton tip={tip} about={title} state={tipState} />}
        {aside}
        {action && (
          <button ref={action.ref} type="button" className="ghost sm pnl-sec-act" disabled={action.disabled}
                  aria-label={action.ariaLabel} title={action.title} onClick={(e) => { if (e.detail < 2) action.onClick(e); }}>
            {action.label}
          </button>
        )}
      </div>
      {tip && <TipText tip={tip} state={tipState} className="pnl-sec-tiptext" />}
      {open && <div id={bodyId} className={cx("pnl-sec-body", bodyClassName)}>{children}</div>}
    </section>
  );
}

// The footer: the record's own actions at the left, a save status where it autosaves, and one
// destructive action last (`danger`: {label, onClick, disabled?}), in outline.
export function PanelFooter({ children, status = null, danger = null, className }) {
  return (
    <div className={cx("pnl-foot", className)}>
      <div className="pnl-foot-main">{children}</div>
      {(status || danger) && (
        <div className="pnl-foot-end">
          {status && <span className="text-muted sm" role="status">{status}</span>}
          {danger && (
            <button type="button" className="secondary sm pnl-danger" disabled={danger.disabled}
                    onClick={(e) => { if (e.detail < 2) danger.onClick(e); }}>{danger.label}</button>
          )}
        </div>
      )}
    </div>
  );
}

// The whole Panel. Head props as PanelHead's; plus
//   mode          side | wide | inline | sheet (panel.js panelMode)
//   facts         the key facts (PanelFacts)
//   footer        a node (PanelFooter), last
//   ariaLabel     the region's name ("Details" beside a table)
//   escIgnore     the fields whose Esc is their own (default: inputs and selects); "" for none
//   compact       inline only: the facts flush in the card, no box of their own (the model page)
//   legacyClass   the Explorer frame's layout hook ("rw-panel"), until TablePane moves over
//   bodyClassName on the body
//   bare          the children are the whole panel: a form that draws its own PanelHead, body
//                 (pnl-body) and PanelFooter (a task's form); Panel keeps the frame and Esc
//   locked        a form in it is saving: × and ‹ Back are greyed and Esc doesn't close it
export default function Panel({
  mode = "side", facts = null, footer = null, ariaLabel, escIgnore = ESC_FIELDS, compact = false, bare = false, locked = false,
  className, bodyClassName, legacyClass = mode === "inline" ? "" : "rw-panel", busy, children, ...head
}) {
  const { onExpand, onCollapse, onClose } = head;
  const Tag = mode === "inline" ? "section" : "aside";
  const onKeyDown = mode === "inline" ? undefined : (e) => {
    const act = escapeAction({
      key: e.key, defaultPrevented: e.defaultPrevented, inside: e.currentTarget.contains(e.target),
      inField: !!(escIgnore && e.target.closest?.(escIgnore)), mode,
      canCollapse: !!(onExpand && onCollapse), canClose: !!onClose,
    });
    if (!act) return;
    e.stopPropagation();
    if (locked) return;
    if (act === "collapse") onCollapse(); else onClose();
  };
  return (
    <Tag className={cx("pnl", `pnl-${mode}`, compact && "pnl-compact", legacyClass,
                       mode === "wide" && "is-expanded", mode === "sheet" && "sheet", className)}
         aria-label={ariaLabel || (typeof head.title === "string" ? head.title : undefined)}
         aria-busy={busy || undefined} onKeyDown={onKeyDown}>
      {bare ? children : (
        <>
          <PanelHead mode={mode} closeDisabled={locked} {...head} />
          {facts && <PanelFacts facts={facts} />}
          {children != null && children !== false && <div className={cx("pnl-body", bodyClassName)}>{children}</div>}
          {footer}
        </>
      )}
    </Tag>
  );
}

Panel.Head = PanelHead;
Panel.Facts = PanelFacts;
Panel.Fact = PanelFact;
Panel.Section = PanelSection;
Panel.Footer = PanelFooter;
