import { useEffect, useState } from "react";
import { getWorkingDays, setWorkingDays } from "../api.js";
import { viewOnlyReason } from "../treeRowMenu.js";
import { NON_WORKING } from "../visitMoves.js";
import {
  WEEK, holidayProblem, newHoliday, takenText, workingDaysBody, workingDaysForm, workingDaysProblem, workingDaysText,
} from "../workingDays.js";
import { useCmms } from "../RolesProvider.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import LoadFailed from "./LoadFailed.jsx";
import Button from "./ui/Button.jsx";
import Card, { CardHeader } from "./ui/Card.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import Field from "./ui/Field.jsx";
import FormModal from "./ui/FormModal.jsx";
import { Actions, Cluster, Stack } from "./ui/Layout.jsx";
import Loading from "./ui/Loading.jsx";
import Section, { AddRow } from "./ui/Section.jsx";

// Working days and holidays: the workspace's (Settings, a team's page), or a place's own (its page), in
// one line with Change…, and the dialog that sets them. The words are workingDays.js's; the server moves
// the visits (backend/maintenance/working_days.py). Guideline: docs/design-system/components/VisitMoves.md.

// The card on Settings (your personal workspace) and on a team's page (`team`: its id): the working days
// are the workspace's that's open, so it shows only for that one, and only with Maintenance on.
export function WorkingDaysCard({ team = null }) {
  const cmms = useCmms();
  const { activeTeam } = useWorkspace() || {};
  if (!cmms || (activeTeam?.id || null) !== team) return null;
  return (
    <Card>
      <CardHeader title="Working days and holidays"
                  subtitle="A visit that falls on another day can move to a working day. It isn't late for moving, and the next one counts from its own date. A place can have its own, on its page." />
      <WorkingDays />
    </Card>
  );
}

// `locationId`: a place's (its own, or whose it takes); without one, the workspace's.
export default function WorkingDays({ locationId = null }) {
  const viewOnly = viewOnlyReason(useWorkspace()?.activeTeam);
  const [read, setRead] = useState({ view: null, error: null });
  const [attempt, setAttempt] = useState(0);
  const [editing, setEditing] = useState(false);
  useEffect(() => {
    let live = true;
    getWorkingDays(locationId).then((view) => live && setRead({ view, error: null }),
      (error) => live && setRead({ view: null, error }));
    return () => { live = false; };
  }, [locationId, attempt]);
  const { view } = read;
  if (read.error) return <LoadFailed what="Couldn't load the working days." error={read.error} onRetry={() => setAttempt((n) => n + 1)} />;
  if (!view) return <Loading inline as="p" />;
  const taken = locationId && !view.set;
  return (
    <Stack>
      <p className="m-0">{taken ? takenText(view) : workingDaysText(view)}</p>
      {!locationId && view.places.length > 0 && (
        <p className="text-muted sm m-0">Set separately at {view.places.map((p) => p.name).join(", ")}.</p>
      )}
      <Actions>
        <Button variant="secondary" size="sm" disabled={!!viewOnly} reason={viewOnly} onClick={() => setEditing(true)}>
          {taken ? "Set its own…" : view.set ? "Change…" : "Set working days…"}</Button>
      </Actions>
      {editing && (
        <WorkingDaysDialog view={view} locationId={locationId} onClose={() => setEditing(false)}
                           onDone={(next) => { setEditing(false); setRead({ view: next, error: null }); }} />
      )}
    </Stack>
  );
}

function WorkingDaysDialog({ view, locationId, onClose, onDone }) {
  const [f, setF] = useState(() => workingDaysForm(view));
  const [clear, setClear] = useState(false);
  const problem = clear ? null : workingDaysProblem(f);
  const flip = (d) => setF({ ...f, days: f.days.includes(d) ? f.days.filter((x) => x !== d) : [...f.days, d] });
  const holiday = (i, patch) => setF({ ...f, holidays: f.holidays.map((h, k) => (k === i ? { ...h, ...patch } : h)) });
  return (
    <FormModal title={locationId ? `Working days at ${view.location?.name || "this place"}` : "Working days and holidays"} submitLabel="Save"
               canSubmit={!problem} missing={problem} onClose={onClose}
               onSubmit={async () => onDone(await setWorkingDays(clear ? { clear: true, ...(locationId ? { location_id: locationId } : {}) }
                 : workingDaysBody(f, locationId)))}>
      {view.set && (
        <Checkbox checked={clear} onChange={(e) => setClear(e.target.checked)}
                  label={locationId ? "Use the days of what it's inside instead" : "Have none: every day is a working day"} />
      )}
      {!clear && (
        <>
          <Field label="Working days" as="fieldset">
            <Cluster gap={3}>{WEEK.map((d) => <Checkbox key={d} checked={f.days.includes(d)} onChange={() => flip(d)} label={d} />)}</Cluster>
          </Field>
          <Field label="A visit on another day" help="A task or a package can say otherwise for itself. One required by law, a regulation or a standard never moves later.">
            <ChoiceChips label="A visit on another day" value={f.moves} options={NON_WORKING} onChange={(moves) => setF({ ...f, moves })} />
          </Field>
          <Section title="Holidays" count={f.holidays.length || null}>
            <Stack gap={3}>
              {f.holidays.map((h, i) => (
                <Field key={i} as="fieldset" label={h.name || `Holiday ${i + 1}`} error={h.from ? holidayProblem(h) : null}>
                  <Cluster>
                    <DateInput value={h.from} aria-label={`Holiday ${i + 1}: date`} onChange={(e) => holiday(i, { from: e.target.value })} />
                    <span>to</span>
                    <DateInput value={h.to} aria-label={`Holiday ${i + 1}: last day (optional)`} onChange={(e) => holiday(i, { to: e.target.value })} />
                    <TextInput value={h.name} maxLength={80} aria-label={`Holiday ${i + 1}: name (optional)`} placeholder="Name"
                               onChange={(e) => holiday(i, { name: e.target.value })} />
                    <Button variant="link" size="sm" aria-label={`Remove holiday ${i + 1}`}
                            onClick={() => setF({ ...f, holidays: f.holidays.filter((_, k) => k !== i) })}>Remove</Button>
                  </Cluster>
                </Field>
              ))}
              <AddRow onClick={() => setF({ ...f, holidays: [...f.holidays, newHoliday()] })}>Add a holiday</AddRow>
            </Stack>
          </Section>
        </>
      )}
    </FormModal>
  );
}
