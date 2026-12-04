// The class list for Stack, Cluster and Actions (Layout.jsx): the base class and the
// utilities.css modifiers. Kept apart from the JSX so it can be tested with node --test.
export const GAPS = [0, 0.5, 1, 1.5, 2, 3, 4, 5, 6, 8];
const ALIGN = { start: "items-start", center: "items-center", end: "items-end", baseline: "items-baseline", stretch: "items-stretch" };
const JUSTIFY = { end: "justify-end", between: "justify-between", center: "justify-center" };

export function layoutClass(base, { gap, align, justify, wrap = true, inline = false, className } = {}) {
  const out = [base];
  if (inline) out.push("inline-flex");
  if (!wrap && base !== "stack") out.push("flex-nowrap");
  if (align) {
    if (!ALIGN[align]) throw new Error(`${base}: align "${align}" isn't one of ${Object.keys(ALIGN).join(", ")}`);
    // A row is centred and a stack stretched already: say nothing for the default.
    if (!(base !== "stack" && align === "center") && !(base === "stack" && align === "stretch")) out.push(ALIGN[align]);
  }
  if (justify) {
    if (!JUSTIFY[justify]) throw new Error(`${base}: justify "${justify}" isn't one of ${Object.keys(JUSTIFY).join(", ")}`);
    out.push(JUSTIFY[justify]);
  }
  if (gap != null && gap !== 2) {
    if (!GAPS.includes(gap)) throw new Error(`${base}: gap ${gap} isn't a space step (${GAPS.join(", ")})`);
    out.push(`gap-${String(gap).replace(".", "-")}`);
  }
  if (className) out.push(className);
  return out.join(" ");
}
