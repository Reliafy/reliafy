import { forwardRef } from "react";
import { Link } from "react-router-dom";
import "./Breadcrumbs.css";

// The one breadcrumb (design system role 8, components/Breadcrumbs.md): the
// way up to where you are, each step a link or a button, "/" between them.
// PageHeader draws it above a page's title; a pane that has no page header
// (the Explorer's panel heading, the RCM worksheet's details) draws it alone.
//
//   items  [{ key?, label, to?, onClick?, title?, ariaLabel?, className? }]: a
//          step with `to` is a link, with `onClick` a button, else plain text
//   label  the navigation's name ("Breadcrumb"; "Inside" for a row's way up)
//   lead   a node before the first step, with no "/" after it (the RCM
//          worksheet's "in" and its "…")
//   size   "sm": 12px, for a pane's heading (13px otherwise)
//   fit    "wrap" (default) wraps onto more lines; "shrink" keeps one line and
//          shortens each step with an ellipsis, the nearest last (its whole
//          name in its tooltip), so every step stays on show and clickable;
//          "fold" keeps one line with whole names (the nearest cut short),
//          clipped, for a caller that folds the steps above into "…"
//   title  the navigation's tooltip (the whole way up)
const Breadcrumbs = forwardRef(function Breadcrumbs(
  { items = [], label = "Breadcrumb", lead = null, size, fit = "wrap", title, className },
  ref,
) {
  const steps = items.filter(Boolean);
  if (!steps.length && !lead) return null;
  const cls = ["crumb", size === "sm" ? "crumb-sm" : "", fit === "shrink" ? "crumb-shrink" : fit === "fold" ? "crumb-fold" : "", className || ""]
    .filter(Boolean).join(" ");
  return (
    <nav ref={ref} className={cls} aria-label={label} title={title}>
      <ol className="crumb-list">
        {lead && <li className="crumb-lead">{lead}</li>}
        {steps.map((c, i) => {
          const stepCls = "plain crumb-link" + (c.className ? " " + c.className : "");
          return (
            <li key={c.key ?? i} className="crumb-step">
              {i > 0 && <span className="crumb-sep" aria-hidden="true">/</span>}
              {c.to ? (
                <Link className={stepCls} to={c.to} title={c.title} aria-label={c.ariaLabel}>{c.label}</Link>
              ) : c.onClick ? (
                <button type="button" className={stepCls} title={c.title} aria-label={c.ariaLabel} onClick={c.onClick}>{c.label}</button>
              ) : (
                <span className="crumb-here" title={c.title}>{c.label}</span>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
});

export default Breadcrumbs;
