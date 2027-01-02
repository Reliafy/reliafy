import { useMemo, useState } from "react";
import { ageMeanings, readAsRanges, sayAges } from "../wholeAges.js";
import Button from "./ui/Button.jsx";
import Card, { CardHeader } from "./ui/Card.jsx";
import { Select } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";

// New dataset, failures heaped on a few whole ages (wholeAges.js): asks what an age means, and reads each
// failure as a range when it stands for a whole month (week, year). Left alone, the ages stay exact.
//   text, noHeader, reading   the file or paste as CSV, and how its columns are read
//   found                     wholeAges(...)'s answer
//   onRead(out)               the file with the two columns added ({ text, xl, xr, n })
export default function WholeAges({ text, noHeader = false, reading, found, disabled = false, onRead }) {
  const options = useMemo(() => ageMeanings(found), [found]);
  const [meaning, setMeaning] = useState("exact");
  const age = Math.min(Math.max(found.first, 3), found.last);
  return (
    <Card as="section" size="inner" pad="sm" className="stack gap-3" aria-labelledby="wa-title">
      <CardHeader id="wa-title" level={3} title={`Whole ${found.step}s: exact ages, or ranges?`}
                  subtitle={`This file has ${sayAges(found)}. Counts by ${found.step} usually mean “some time during that ${found.step}”, and the two readings give different lives.`} />
      <div className="cluster items-end gap-3">
        <Field label={`An age of ${age} means`}>
          <Select value={meaning} disabled={disabled} onChange={(e) => setMeaning(e.target.value)}>
            {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </Select>
        </Field>
        <Button variant="secondary" disabled={disabled || meaning === "exact"}
                reason={meaning === "exact" ? "Exact is how it's read now" : null}
                onClick={() => onRead(readAsRanges(text, reading, meaning, noHeader))}>
          Read as ranges
        </Button>
      </div>
    </Card>
  );
}
