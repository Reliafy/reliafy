// Which saved models a forecast can change to (components/FleetModelModal.jsx): plain lives, not the
// one it's on, in its unit or with none recorded. The server says no to anything else.
import { normalizeUnit } from "./unitConvert.js";

export function otherLives(models, { id, unit }) {
  const own = normalizeUnit(unit);
  return (models || []).filter((m) => {
    const its = normalizeUnit(m.unit);
    return m.id !== id && m.kind === "distribution" && m.distribution && (!own || !its || own === its);
  });
}
