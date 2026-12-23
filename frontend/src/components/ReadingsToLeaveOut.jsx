import { useState } from "react";
import { Checkbox } from "./ui/Controls.jsx";
import Button from "./ui/Button.jsx";
import { awayWords, readingAway, readingKey } from "../degradation.js";

const FEW = 8;

// The degradation form's row of readings that move away from the threshold (a wall that reads thicker at a
// later survey), each with the reading it goes against and a tick to fit without it. ``check``: the server's
// look at the readings (getDegradationReadings); ``out``: the keys ticked; ``units``: { time, value }.
// The dataset is never changed.
export default function ReadingsToLeaveOut({ check, out, onChange, units }) {
  const [every, setEvery] = useState(false);
  const rows = check?.moving_away || [];
  if (!check?.n_moving_away) return null;
  const shown = every || rows.length <= FEW + 1 ? rows : rows.slice(0, FEW);
  const toggle = (key, on) => onChange(on ? [...out, key] : out.filter((k) => k !== key));
  return (
    <div className="xcn-row">
      <span className="xcn-key">
        <span className="xcn-name">Readings to check</span>
        <span className="text-muted sm">further from failure than the item was before</span>
      </span>
      <div className="stack gap-1" role="group" aria-label="Readings to leave out of this fit">
        <p className="m-0">
          {awayWords(check)}
          {rows.length > 0 && <span className="text-muted"> Tick a reading to leave it out of this fit; the dataset keeps it.</span>}
        </p>
        {shown.map((r) => (
          <Checkbox key={readingKey(r)} checked={out.includes(readingKey(r))}
                    onChange={(e) => toggle(readingKey(r), e.target.checked)} label={readingAway(r, units)} />
        ))}
        {rows.length > 0 && (
          <div className="cluster gap-3">
            {shown.length < rows.length && (
              <Button variant="link" size="sm" onClick={() => setEvery(true)}>Show all {rows.length}</Button>
            )}
            {rows.length > 1 && out.length < rows.length && (
              <Button variant="link" size="sm" onClick={() => onChange(rows.map(readingKey))}>Leave out all {rows.length}</Button>
            )}
            {out.length > 0 && <Button variant="link" size="sm" onClick={() => onChange([])}>Keep them all</Button>}
          </div>
        )}
        {rows.length > 0 && (
          <p className="text-muted sm m-0" role="status">{out.length ? `${out.length} left out of this fit.` : "All are in this fit."}</p>
        )}
      </div>
    </div>
  );
}
