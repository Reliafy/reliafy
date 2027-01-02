// Rows and stacks (docs/design-system/components/Layout.md): the components behind the
// layout utilities in utilities.css (`stack`, `cluster`, `actions` and their modifiers).
// Write these, or the classes, instead of a stylesheet rule that only sets flex and a gap.
//
//   Stack     things one under another          <Stack gap={3}>…</Stack>
//   Cluster   things side by side, wrapping     <Cluster align="baseline">…</Cluster>
//   Actions   a row of buttons, primary last    <Actions end><Button>Cancel</Button><Button variant="primary">Save</Button></Actions>
//
// Props (all three): gap (a space step: 0, 0.5, 1, 1.5, 2, 3, 4, 5, 6, 8; default 2 = 8px),
// align ("start" | "center" | "end" | "baseline" | "stretch"), justify ("end" | "between" |
// "center"), inline (inline-flex), as (the element, default div), className, and any attribute.
// Cluster and Actions also take wrap (default true). Actions takes end (= justify "end"):
// the foot of a dialog or a pane.
import { layoutClass } from "./layoutClass.js";

export function Stack({ as: Tag = "div", gap, align, justify, inline, className, children, ...rest }) {
  return <Tag className={layoutClass("stack", { gap, align, justify, inline, className })} {...rest}>{children}</Tag>;
}

export function Cluster({ as: Tag = "div", gap, align, justify, wrap = true, inline, className, children, ...rest }) {
  return <Tag className={layoutClass("cluster", { gap, align, justify, wrap, inline, className })} {...rest}>{children}</Tag>;
}

export function Actions({ as: Tag = "div", gap, align, justify, end = false, wrap = true, inline, className, children, ...rest }) {
  return <Tag className={layoutClass("actions", { gap, align, justify: end ? "end" : justify, wrap, inline, className })} {...rest}>{children}</Tag>;
}
