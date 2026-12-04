import { forwardRef } from "react";
import "./IconButton.css";

// A button that is only an icon (docs/design-system/components/IconButton.md): a close ×, a
// heading's ⋯, the tree's « and », a toolbar tool. Square on the control heights (control-md,
// control-sm small, control-lg on a phone), the icon at icon-md, and always a name: `label` is
// its aria-label and, unless `title` says more (a shortcut, why it's greyed), its tooltip.
//
//   label     required: what it does ("Close", "More actions", "Fold the tree away")
//   children  the icon: an <svg> (aria-hidden) or a glyph ("×", "«")
//   size      "md" (default, control-md) or "sm" (control-sm)
//   variant   "ghost" (default: no outline until hovered) or "secondary" (outlined, white)
//   pressed   a toggle tool's state (aria-pressed); leave it out on a plain action
//   title     a longer tooltip than the label (a shortcut: "Fold the tree away (Ctrl+\")
//   className layout or a hook only, never its look
// Any other <button> attribute (onClick, disabled, aria-expanded, aria-haspopup…) goes on the
// button; a ref reaches it too (a menu opened under it).
export function iconButtonClass({ size = "md", variant = "ghost", className } = {}) {
  return ["icon-btn", variant === "secondary" ? "icon-btn-secondary" : "", size === "sm" ? "icon-btn-sm" : "", className || ""]
    .filter(Boolean)
    .join(" ");
}

const IconButton = forwardRef(function IconButton(
  { label, title, size = "md", variant = "ghost", pressed, className, type = "button", children, ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      className={iconButtonClass({ size, variant, className })}
      aria-label={label}
      title={title ?? label}
      aria-pressed={pressed == null ? undefined : !!pressed}
      {...rest}
    >
      {children}
    </button>
  );
});
export default IconButton;
