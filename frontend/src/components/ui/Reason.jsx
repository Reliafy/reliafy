import "./Reason.css";

// Why a greyed control can't be used, said on the page (docs/design-system/
// components/Reason.md): a short muted line beside or under the control, like
// FormModal's `missing` note. A hover title is never the only place a reason
// lives: a phone has no hover and a keyboard user never sees one.
//
//   <button disabled={!picked}>Fit</button>
//   {!picked && <Reason>Pick a dataset first</Reason>}
//
// Or let Button draw it: <Button disabled={!picked} reason="Pick a dataset first">.
// `under` puts it on its own line below; the default sits beside, in the row the
// control is in. Always a <span>, so it's allowed inside a label or a button.
// Nothing renders for an empty reason. `title`: only where the line is cut short
// (the whole reason in its tooltip); it never replaces the words on the page.
export default function Reason({ children, id, title, under = false, className = "" }) {
  if (children == null || children === false || children === "") return null;
  const cls = "text-muted sm reason" + (under ? " reason-under" : "") + (className ? ` ${className}` : "");
  return <span id={id} className={cls} title={title || undefined}>{children}</span>;
}
