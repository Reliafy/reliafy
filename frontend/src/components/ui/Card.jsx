import { forwardRef } from "react";

// A card (#310; docs/design-system/components/Card.md). Two sizes:
//   size="page"   (default) a white card on the page: 24px padding, the hairline shadow.
//                 Forms and results sit directly on it; don't nest grey panels inside.
//   size="inner"  a box inside a card or a pane: a border, no shadow, 16px padding
//                 (pad="md", the default) or 12px (pad="sm").
// A card carries no margin: the page, a stack or a grid gives the gap between cards.
//   as   the element: "div" (default), "section", "aside", "form", "details", "fieldset", or a
//        component (a router Link)
export function cardClass({ size = "page", pad = "md", className } = {}) {
  const base = size === "inner" ? "card-inner" + (pad === "sm" ? " card-inner-sm" : "") : "card";
  return base + (className ? " " + className : "");
}

const Card = forwardRef(function Card({ as: As = "div", size = "page", pad = "md", className, children, ...rest }, ref) {
  return (
    <As ref={ref} className={cardClass({ size, pad, className })} {...rest}>
      {children}
    </As>
  );
});
export default Card;

// A card's heading row: a 16px semibold title, an optional muted 13px
// subtitle under it, and actions (buttons, a select, a figure) on the right.
//   title     node; left out when the page's own title is all it would say
//   subtitle  node (optional)
//   actions   node (optional)
//   level     heading level, 2 by default (3 inside a section)
//   id        the heading's id (for a section's aria-labelledby, a link to it)
//   headingRef  a ref on the heading, which can then take focus (a view that opens)
//   spaced    a heading that starts a later part of a card (after a chart or a table):
//             space above it, less below
export function CardHeader({ title, subtitle, actions, level = 2, id, headingRef, spaced = false, className }) {
  const H = `h${level}`;
  return (
    <div className={"card-head" + (spaced ? " spaced" : "") + (className ? " " + className : "")}>
      <div className="card-head-text">
        {title && <H id={id} ref={headingRef} tabIndex={headingRef ? -1 : undefined} className="card-title">{title}</H>}
        {subtitle && <p className="card-sub">{subtitle}</p>}
      </div>
      {actions && <div className="card-head-actions">{actions}</div>}
    </div>
  );
}
