import PeopleList from "./PeopleList.jsx";
import Select from "../Select.jsx";
import { whoOptions } from "../../approvals.js";

// Who a step asks: a group, or people by name (then ticked below).
//   value     { who: "" | "group:<id>" | "people", people: [uid] }
//   empty     what the drop-down says with nothing chosen
//   label     its name for a screen reader ("Step 1 asks")
export default function ApprovalWho({ value, onChange, groups, people, label, empty = "Choose a group or people…" }) {
  return (
    <>
      <Select value={value.who} options={whoOptions(groups, empty)} ariaLabel={label} onChange={(who) => onChange({ ...value, who })} />
      {value.who === "people" && (
        <PeopleList people={people} value={value.people} label={`${label}: people`}
                    onChange={(chosen) => onChange({ ...value, people: chosen })} />
      )}
    </>
  );
}
