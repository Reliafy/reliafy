// Pieces Maintenance's pages share: the time-zone line, what a row is on, and
// the New position and Import from a spreadsheet forms. (Maintenance's own page
// is now its sub-pages: Orders, MaintenanceOrders.jsx, and Packages.)
import PositionClassInput from "../components/PositionClassInput.jsx";
import { useState } from "react";
import { Link } from "react-router-dom";
import { createMaintenancePosition, importMaintenanceSheet, setTeamTimeZone } from "../api.js";
import { Field, PositionPicker } from "../components/MaintenanceParts.jsx";
import FormModal from "../components/ui/FormModal.jsx";
import { TreeCapNotice, useTreeFull } from "../components/StorageCap.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import { browserTimeZone, shouldSuggestTimeZone } from "../workspaceDate.js";
import { itemAtText, subjectBadge, subjectPath } from "../maintenanceSubjects.js";
import "./Maintenance.css";
import { explorerCmms } from "../explorerTabs.js";
import { DESCRIPTION_HINT, nameMissing } from "../maintenanceText.js";
import { locationChoices } from "../maintenanceAssets.js";
import { Select, TextInput } from "../components/ui/Controls.jsx";

// One quiet line when the workspace has no time zone and this device isn't on
// UTC: the dates here follow UTC until it's set. One button sets this device's
// zone (the same call as Settings, or Team settings for a team's owner).
export function TimeZoneNudge({ zone, onSet }) {
  const { workspace, activeTeam, savePersonalTimeZone, refreshTeams } = useWorkspace();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  const browser = browserTimeZone();
  if (!shouldSuggestTimeZone(zone, browser)) return null;
  const team = workspace !== "personal";
  if (team && activeTeam?.role !== "owner") return null;
  const place = browser.replaceAll("_", " ");
  const use = async () => {
    setBusy(true);
    setFailed(null);
    try {
      if (team) {
        await setTeamTimeZone(activeTeam.id, browser);
        refreshTeams();
      } else {
        await savePersonalTimeZone(browser);
      }
      onSet?.();
    } catch (e) {
      setFailed(e.message);
      setBusy(false);
    }
  };
  return (
    <div className="text-muted cluster">
      <span>Dates here follow UTC: today ends at midnight UTC, not where you are.</span>{" "}
      <button type="button" className="secondary sm" onClick={use} disabled={busy}>
        {busy ? "Saving…" : `Use ${place}`}
      </button>{" "}
      <Link className="link quiet" to={team ? "/team" : "/settings"}>Choose another time zone</Link>
      {failed && <span className="field-error" role="alert"> {failed}</span>}
    </div>
  );
}

// What a due task or open work order is on: its position, or an item (and where
// it is now) or a location, marked.
export function SubjectCell({ subject, at, link = true }) {
  if (!subject) return null;
  const name = link ? <Link to={subjectPath(subject)}>{subject.name}</Link> : subject.name;
  const badge = subjectBadge(subject);
  return (
    <>
      {subject.within && <span className="text-muted sm" title={`Inside ${subject.within}`}>{subject.within} › </span>}
      {name}{badge && <> <span className="maint-badge">{badge}</span></>}
      {at && <div className="text-muted sm">{itemAtText(at)}</div>}
    </>
  );
}

// A new position. `locations` ([{id, name, parent_id}]): the places it can be at,
// shown as a Location box (left out when none are given); `locationId` fills it
// with the place you came from, so a position made at a place is at that place.
// Left empty, a position inside another is wherever that one is.
// `positions` null: still being read. `parentName`: the parent's name, shown while they are.
// `emptyLabel`: what "inside nothing" means here (at a place: straight at that place).
export function NewPositionModal({ positions, parentId = null, parentName = "", locations = null, locationId = null,
  emptyLabel = "None (top level)", onClose, onCreated }) {
  const [name, setName] = useState("");
  const [tag, setTag] = useState("");
  const [positionClass, setPositionClass] = useState("");
  const [parent, setParent] = useState(parentId);
  const [location, setLocation] = useState(locationId || "");
  const places = locations ? locationChoices(locations) : [];
  const full = useTreeFull();
  return (
    <FormModal
      title="New position"
      submitLabel="Create position"
      submitOnEnter
      pendingLabel="Adding…"
      canSubmit={!full.why && !nameMissing(name)}
      missing={full.why || nameMissing(name, "the position")}
      onClose={onClose}
      onSubmit={async () => onCreated(await createMaintenancePosition({
        name, tag, position_class: positionClass, parent_id: parent, ...(location ? { location_id: location } : {}),
      }), { parentId: parent || null, locationId: location || null })}
    >
      <TreeCapNotice hit={full.hit} />
      <Field label="Name" text={name} hint={DESCRIPTION_HINT} help="What it does, such as Hot water system or Pump A.">
        <TextInput autoFocus value={name} onChange={(e) => setName(e.target.value)} />
      </Field>
      <Field label="Inside" help="The position it's part of: the escalator a handrail drive sits in.">
        <PositionPicker positions={positions} value={parent} onChange={setParent} emptyLabel={emptyLabel}
                        current={parentId && parentName ? { id: parentId, name: parentName } : null} />
      </Field>
      {places.length > 0 && (
        <Field label="Location (where it physically is; what's inside follows)">
          <Select value={location} onChange={(e) => setLocation(e.target.value)}>
            <option value="">{parent ? "Where the position it's inside is" : "Not at a place yet"}</option>
            {places.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
          </Select>
        </Field>
      )}
      <Field label="Tag (optional)" help="Its code on drawings, such as =HOUSE.HWS or P-201.">
        <TextInput value={tag} onChange={(e) => setTag(e.target.value)} />
      </Field>
      <Field label="Class (optional, to compare like positions)" help={explorerCmms()
        ? "Pick one or type a new one, such as Electric storage water heater. Like positions share its costs."
        : "The kind of job it does, such as Electric storage water heater. Give like positions the same one."}>
        <PositionClassInput value={positionClass} onChange={setPositionClass} placeholder="" />
      </Field>
    </FormModal>
  );
}

export function ImportModal({ onClose, onDone }) {
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const check = async () => setPreview(await importMaintenanceSheet(file, true));
  return (
    <FormModal title="Import from a spreadsheet" submitLabel={preview ? "Import" : "Check it"} canSubmit={!!file}
               onClose={onClose} onSubmit={async () => (preview ? onDone(await importMaintenanceSheet(file, false)) : check())}>
      <p className="text-muted">
        A CSV or Excel sheet, one row per item per position. Columns: position (a path like House &gt; Pool &gt; Pump),
        and optionally class, item, serial, manufacturer, model, fitted, removed, failed (yes/no) and failure mode.
        Every row is checked first; if any is wrong, nothing is imported.
      </p>
      <Field label="File"><input type="file" accept=".csv,.xlsx,.xlsm" onChange={(e) => { setFile(e.target.files[0] || null); setPreview(null); }} /></Field>
      {preview && (
        <p>It will make {preview.positions_created} position{preview.positions_created === 1 ? "" : "s"},{" "}
          {preview.items_created} item{preview.items_created === 1 ? "" : "s"} and {preview.fitments} fitments,
          {" "}{preview.failures} of them ending in a failure.</p>
      )}
    </FormModal>
  );
}
