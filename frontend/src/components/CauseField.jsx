import { ROOT_CAUSES } from "../failureReports.js";
import { Field } from "./MaintenanceParts.jsx";
import { Select } from "./ui/Controls.jsx";

// Why something failed, asked where a job records what was done: a failure report's own list of root causes.
export default function CauseField({ value, onChange }) {
  return (
    <Field label="Cause (optional)">
      <Select value={value || ""} onChange={(e) => onChange(e.target.value)}>
        <option value="">Not said</option>
        {ROOT_CAUSES.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
      </Select>
    </Field>
  );
}
