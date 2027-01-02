import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { getMaintenanceTree } from "../api.js";
import { useAppConfig } from "../ConfigProvider.jsx";
import { assetOf, toolLink } from "../sparesForecast.js";
import { positionChoices } from "../positionChoices.js";
import { PositionPicker } from "./MaintenanceParts.jsx";
import Field from "./ui/Field.jsx";

// Over the quick forecast's inputs (ForecastTool.jsx): pick a position, and the same view opens on its own
// records instead. The Explorer's Forecast buttons go there too, but the menu's blank form gave no sign of it.
// Nothing shows where there's no position to pick.
export default function ForecastFromPosition({ view }) {
  const { maintenance } = useAppConfig();
  const navigate = useNavigate();
  const [rows, setRows] = useState([]);
  useEffect(() => {
    if (!maintenance) return undefined;
    let live = true;
    getMaintenanceTree().then((d) => live && setRows(d.positions || []), () => {});
    return () => { live = false; };
  }, [maintenance]);
  const positions = useMemo(() => positionChoices(rows), [rows]);
  if (!positions.length) return null;
  return (
    <div className="ft-pick">
      <Field label="From a position in your assets" help="Its records fill it in: its life model and age, how it runs, its tasks and costs. Or type the inputs below.">
        <PositionPicker positions={positions} value={null} emptyLabel={null} aria-label="From a position in your assets"
                        onChange={(id) => id && navigate(toolLink(view, { kind: "position", id, root: assetOf(rows, id) }))} />
      </Field>
    </div>
  );
}
