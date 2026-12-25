import { TipButton, TipText, useTip } from "./Tip.jsx";
import "./ColumnTip.css";

// A column heading's help (docs/design-system/components/ColumnTip.md): the one
// "?" Tip, after the heading's words, its guidance shown on press as a help line
// under them, in the heading cell. A hover title alone never reaches a phone or
// a keyboard (the disc keeps the words as its title for a mouse as well).
//
//   <th>Parameters <ColumnTip about="Parameters">Number of parameters fitted</ColumnTip></th>
//
// `about` names the column for a screen reader ("About parameters"); nothing
// renders when there are no words.
export default function ColumnTip({ about, children }) {
  const state = useTip();
  if (children == null || children === "") return null;
  const name = typeof about === "string" || typeof about === "number" ? about : "this column";
  return (
    <>
      <TipButton tip={children} about={name} state={state} />
      <TipText tip={children} state={state} className="col-tip-text" />
    </>
  );
}
