import { useCallback, useEffect, useState } from "react";
import { listOrderViews, removeOrderView, saveOrderView } from "../api.js";
import { saveErrorText } from "../confirm.js";
import { filtersNow, isNarrowed, viewChoices, viewNamed, viewNow, viewPath } from "../orderViews.js";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import { useConfirm } from "./ConfirmProvider.jsx";
import { Field } from "./MaintenanceParts.jsx";
import { ListFilter } from "./SectionPage.jsx";
import Button from "./ui/Button.jsx";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import FormModal from "./ui/FormModal.jsx";
import { Cluster } from "./ui/Layout.jsx";
import MoreMenu from "./ui/MoreMenu.jsx";

// Orders: the saved views, and keeping what's on show as one. Nothing here until something is narrowed or a view
// exists. onSaid(text): a line for the page's toast.
export default function OrderViews({ tab, params, horizon, navigate, viewOnly, onSaid }) {
  const { activeTeam } = useWorkspace() || {};
  const confirm = useConfirm();
  const [views, setViews] = useState(null);
  const [form, setForm] = useState(null); // {} a new one, or the view being changed
  const read = useCallback(() => listOrderViews().then((d) => setViews(d.views)).catch(() => setViews([])), []);
  useEffect(() => { read(); }, [read, activeTeam?.id]);

  const filters = filtersNow(tab, params, horizon);
  const now = viewNow(views, tab, filters);
  const canSave = !viewOnly && !now && isNarrowed(tab, filters, horizon);
  if (!views || (!views.length && !canSave)) return null;
  const remove = async () => {
    if (!(await confirm({ title: `Delete the view “${now.name}”?`, confirmLabel: "Delete view",
      body: now.everyone && activeTeam ? "Nobody in the workspace will have it. No work order changes." : "No work order changes." }))) return;
    try {
      setViews((await removeOrderView(now.id)).views);
    } catch (e) {
      onSaid(saveErrorText(e, { offline: navigator.onLine === false }));
    }
  };
  return (
    <Cluster gap={2} className="mb-2">
      {views.length > 0 && (
        <ListFilter label="Saved views" value={now?.id || ""} options={viewChoices(views)}
                    onChange={(id) => navigate(viewPath(views.find((v) => v.id === id) || { tab, filters: {} }), { replace: true })} />
      )}
      {now && !viewOnly && (
        <MoreMenu label={`Actions for the view ${now.name}`} items={[
          { id: "change", label: activeTeam ? "Rename or share…" : "Rename…", onSelect: () => setForm(now) },
          { id: "remove", label: "Delete…", danger: true, onSelect: remove },
        ]} />
      )}
      {canSave && <Button variant="link" className="quiet" onClick={() => setForm({})}>Save this view…</Button>}
      {form && (
        <ViewForm view={form} views={views} shared={!!activeTeam} onClose={() => setForm(null)}
                  onSave={async (body, id) => {
                    const out = await saveOrderView(form.id ? body : { ...body, tab, filters }, id);
                    setViews(out.views);
                    setForm(null);
                    onSaid(`Saved the view “${body.name}”.`);
                  }} />
      )}
    </Cluster>
  );
}

// A view's name, and in a team's workspace who has it.
function ViewForm({ view, views, shared, onClose, onSave }) {
  const [name, setName] = useState(view.name || "");
  const [everyone, setEveryone] = useState(!!view.everyone);
  const there = viewNamed(views, name, everyone);
  const other = there && there.id !== view.id ? there : null;
  return (
    <FormModal title={view.id ? `The view “${view.name}”` : "Save this view"} submitOnEnter onClose={onClose}
               submitLabel={view.id ? "Save changes" : other ? "Replace it" : "Save view"}
               canSubmit={!!name.trim() && !(view.id && other)}
               missing={other ? "There's a view with that name already." : "Give the view a name."}
               note={other ? `There's a view called “${other.name}”: this takes its place.` : null}
               onSubmit={() => onSave({ name: name.trim(), everyone }, view.id || other?.id || null)}>
      <Field label="Name"><TextInput autoFocus value={name} maxLength={60} placeholder="e.g. Urgent at the pump house" onChange={(e) => setName(e.target.value)} /></Field>
      {shared && <Checkbox checked={everyone} onChange={(e) => setEveryone(e.target.checked)} label="Everyone in the workspace has it" />}
    </FormModal>
  );
}
