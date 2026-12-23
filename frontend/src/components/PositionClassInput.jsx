import { useEffect, useId, useState } from "react";
import { getPositionClasses } from "../api.js";
import { explorerCmms } from "../explorerTabs.js";
import { classJoinText } from "../positionClass.js";
import { TextInput } from "./ui/Controls.jsx";

// A position's class, picked or made in one box (#1011): the classes the workspace has offered as
// you type, and any new name typed is a new class (nothing to set up first). Like positions share a
// class: their failure and replacement costs, a class life model, a class forecast. A product's own
// design classes aren't offered: they come with the structure. A name the workspace has already
// says so under the box, with the costs that come with it (joining is never silent).
//
//   value, onChange(text), disabled, autoFocus; inside a Field, which names it.
let cached = null; // one read for every box on the page
export function classNames(classes) {
  return [...new Set((classes || [])
    .filter((c) => !String(c.class_key || "").startsWith("design:"))
    .map((c) => String(c.position_class || "").trim()).filter(Boolean))]
    .sort((a, b) => a.localeCompare(b));
}

export default function PositionClassInput({ value, onChange, disabled = false, autoFocus = false, placeholder = "e.g. Escalator handrail" }) {
  const id = `pc-${useId()}`;
  const [classes, setClasses] = useState([]);
  useEffect(() => {
    // The list of classes is the rest of Maintenance's: with the asset tree alone, a class is typed.
    if (!explorerCmms()) return undefined;
    let live = true;
    cached = cached || getPositionClasses().then((d) => d.classes || []).catch(() => { cached = null; return []; });
    cached.then((c) => live && setClasses(c));
    return () => { live = false; };
  }, []);
  const names = classNames(classes);
  const joins = classJoinText(classes, value);
  return (
    <>
      <TextInput list={id} value={value} maxLength={120} disabled={disabled} autoFocus={autoFocus} placeholder={placeholder}
                 onChange={(e) => onChange(e.target.value)} />
      <datalist id={id}>{names.map((n) => <option key={n} value={n} />)}</datalist>
      {joins && <p className="field-help pc-joins" role="status">{joins}</p>}
    </>
  );
}

// A new class was set: read the list again next time.
export function classesChanged() { cached = null; }
