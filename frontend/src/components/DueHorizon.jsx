import Horizon from "./ui/Horizon.jsx";
import { DUE_MAX, DUE_MAX_WHY, DUE_PRESETS, DUE_UNITS } from "../maintenanceOrders.js";

// How far ahead "due" looks, the same Horizon on Orders' Due soon, Home's "Due and at risk" and the
// Assets list: 7, 30 or 90 days as shortcuts, or any number of days or weeks up to the server's
// limit (366 days), said in the control when it's passed.
export default function DueHorizon({ value, onChange, size = "compact", label = "Look ahead", className }) {
  return (
    <Horizon label={label} value={value} onChange={onChange} presets={DUE_PRESETS} units={DUE_UNITS} whole
             max={DUE_MAX} maxWhy={DUE_MAX_WHY} size={size} className={className} />
  );
}
