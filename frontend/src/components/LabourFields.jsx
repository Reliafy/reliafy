import { Field } from "./MaintenanceParts.jsx";
import { PersonField } from "./FailureReportForms.jsx";
import { rateFor } from "../maintenancePeople.js";
import { workspaceCurrency } from "../money.js";
import QuantityInput from "./ui/QuantityInput.jsx";

const NOBODY = { name: "", uid: null };

// Log labour's fields: the hours, who worked them (one of the team, or a name typed) and the hourly rate. A
// person's usual rate fills the box for whoever may see it; for anyone else there's no box, and it's used.
//   value {hours, who: {name, uid}, rate}, onChange(next); labourToSend (maintenancePeople.js) is what's sent
export default function LabourFields({ value, onChange, members }) {
  const who = value.who || NOBODY;
  const { usual, hidden } = rateFor(members, who.uid);
  const pick = (person) => {
    const next = rateFor(members, person.uid);
    // A rate that came from the person before goes with them; one typed stays.
    const typed = value.rate && Number(value.rate) !== usual ? value.rate : "";
    onChange({ ...value, who: person, rate: next.usual ?? typed });
  };
  return (
    <>
      <Field label="Hours">
        <QuantityInput label="Hours" min="0" autoFocus value={value.hours || ""} suffix="h" onChange={(hours) => onChange({ ...value, hours })} />
      </Field>
      <PersonField label="Who" value={who} onChange={pick} members={members} emptyLabel="Not said" optional exact typedHelp={null} />
      {hidden ? (
        <Field label="Hourly rate"><p className="mt-fixed">{who.name}&apos;s usual rate, which only the team&apos;s owner and administrators see.</p></Field>
      ) : (
        <Field label="Hourly rate" optional help={usual != null ? `${who.name}'s usual rate. Change it for these hours only.` : null}>
          <QuantityInput label="Hourly rate" min="0" value={value.rate ?? ""} suffix={`${workspaceCurrency()} an hour`} onChange={(rate) => onChange({ ...value, rate })} />
        </Field>
      )}
    </>
  );
}
