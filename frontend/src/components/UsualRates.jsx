import { useState } from "react";
import { setUsualRate } from "../api.js";
import { workspaceCurrency } from "../money.js";
import { formatDecimals } from "../format.js";
import { Field } from "./MaintenanceParts.jsx";
import { usePeople } from "./PeopleParts.jsx";
import Button from "./ui/Button.jsx";
import Card, { CardHeader } from "./ui/Card.jsx";
import FormModal from "./ui/FormModal.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";

const rateText = (rate) => `${workspaceCurrency()}${formatDecimals(rate, { min: 2, max: 2 })} an hour`;

// The Team page: what an hour of each member's work usually costs. Only for the team's owner and
// administrators (the server says who, and sends nobody else a rate), and nothing without work orders.
export default function UsualRates({ className = "" }) {
  const { members, can_set_rates: mine, refresh } = usePeople();
  const [setting, setSetting] = useState(null);
  if (!mine || !members) return null;
  return (
    <Card className={className}>
      <CardHeader title="Usual hourly rates"
                  subtitle="Fills in the rate when somebody's hours are logged on a work order. Only the team's owner and administrators see rates, and what those hours cost." />
      <table className="table">
        <thead><tr><th>Member</th><th>Usual rate</th><th><span className="sr-only">Change it</span></th></tr></thead>
        <tbody>
          {members.map((m) => (
            <tr key={m.uid}>
              <td className="wrap-anywhere">{m.name}{m.me ? " (you)" : ""}</td>
              <td className={m.rate == null ? "text-muted sm" : undefined}>{m.rate == null ? "Not set" : rateText(m.rate)}</td>
              <td><Button variant="secondary" size="sm" onClick={() => setSetting(m)} aria-label={`Change ${m.name}'s usual rate`}>Change…</Button></td>
            </tr>
          ))}
        </tbody>
      </table>
      {setting && <RateModal member={setting} onClose={() => setSetting(null)} onDone={() => { setSetting(null); refresh(); }} />}
    </Card>
  );
}

function RateModal({ member, onClose, onDone }) {
  const [rate, setRate] = useState(member.rate ?? "");
  return (
    <FormModal title={`${member.name}'s usual rate`} submitLabel="Save" onClose={onClose} submitOnEnter
               note="Hours already logged keep the rate they have."
               onSubmit={async () => { await setUsualRate(member.uid, rate === "" ? null : Number(rate)); onDone(); }}>
      <Field label="Usual hourly rate" optional>
        <QuantityInput label="Usual hourly rate" min="0" autoFocus value={rate} suffix={`${workspaceCurrency()} an hour`} onChange={setRate} />
      </Field>
    </FormModal>
  );
}
