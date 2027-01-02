import Button from "./ui/Button.jsx";
import "./PickBar.css";

// What can be done with the rows ticked in a list (docs/design-system/components/PickBar.md).
//   count     how many are ticked: nothing shows at 0
//   children  the actions (sm buttons, compact fields) and any hint
//   onClear   unticks them all
//   foot      under a long list: it stays at the bottom of the window while the list goes past it
export default function PickBar({ count, onClear, foot = false, children, ...rest }) {
  if (!count) return null;
  return (
    <div className={"pick-bar" + (foot ? " pick-bar-foot" : "")} role="group" aria-label="With the ticked rows" {...rest}>
      <strong role="status">{count} ticked</strong>
      {children}
      <Button variant="ghost" size="sm" onClick={onClear}>Clear</Button>
    </div>
  );
}
