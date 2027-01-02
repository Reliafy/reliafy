// The How often control (components/HowOften.jsx), wherever it is: "Every [n] [unit]". Its type comes first
// (running hours, or days, weeks or months), then the number and the unit.
import { choose } from "./select.js";

const CALENDAR = new Set(["days", "weeks", "months", "years"]);

export async function setEvery(scope, n, unit) {
  const types = scope.getByRole("radiogroup", { name: "Type of schedule" });
  await types.getByRole("radio", { name: CALENDAR.has(unit) ? "Days, weeks or months" : "Running hours" }).click();
  await scope.getByRole("spinbutton", { name: "How many" }).fill(String(n));
  await choose(scope.getByRole("combobox", { name: "Unit", exact: true }), unit);
}
