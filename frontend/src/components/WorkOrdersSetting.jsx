import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getMaintenanceSettings, setMaintenanceSettings } from "../api.js";
import { useRoles } from "../RolesProvider.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import { keptText } from "../maintenanceAccess.js";
import Card, { CardHeader } from "./ui/Card.jsx";
import { InlineError } from "./ui/Callout.jsx";
import Reason from "./ui/Reason.jsx";
import Switch from "./ui/Switch.jsx";

const WHAT = "Raise work orders for the maintenance that comes due, and record the work against them. "
  + "Off: they're hidden and none is raised; your tasks, packages, due dates and forecasts stay.";

// Work orders on or off for the active workspace, in Settings (the personal workspace's) and on the Team
// page (`team`: that team's). Nothing where Maintenance isn't open here, or where the whole deployment
// runs without work orders. The switch saves at once, and the menu and pages follow it.
export default function WorkOrdersSetting({ team = null, className = "" }) {
  const { access, refreshAccess } = useRoles();
  const { workspace, activeTeam } = useWorkspace();
  const [settings, setSettings] = useState(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  // Settings is about the personal workspace: with a team open, its card says where to go.
  const elsewhere = !team && workspace !== "personal";
  useEffect(() => {
    let live = true;
    setSettings(null);
    if (!access?.allowed) return undefined;
    getMaintenanceSettings().then((s) => live && setSettings(s)).catch(() => {});
    return () => { live = false; };
  }, [workspace, access?.allowed]);
  if (!settings?.work_orders_available) return null;

  const change = async (on) => {
    setSaving(true);
    setError(null);
    try {
      setSettings(await setMaintenanceSettings({ work_orders: on }));
      await refreshAccess();
    } catch (e) {
      setError(e.message);
    }
    setSaving(false);
  };
  // A member's page says how it's set, as with the team's time zone; an owner who can't change it, why.
  const member = !!team && team.role !== "owner";
  const why = settings.can_set_work_orders ? null : access.why;
  return (
    <Card className={className}>
      <CardHeader title="Work orders"
                  subtitle={team ? WHAT : <>{WHAT} A team&apos;s is on its <Link to="/team">Team page</Link>.</>} />
      {elsewhere ? (
        <p className="text-muted m-0">You&apos;re in {activeTeam?.name || "a team"}. Switch to your personal workspace to change this.</p>
      ) : member ? (
        <p className="text-muted m-0">{settings.work_orders ? "On" : "Off"} · the team owner sets it.</p>
      ) : (
        <>
          <div className="cluster">
            <Switch checked={settings.work_orders} onChange={change} disabled={saving || !!why} label="Use work orders" />
            {why && <Reason>{why}</Reason>}
          </div>
          {!settings.work_orders && settings.open_work_orders > 0 && (
            <p className="text-muted">{keptText(settings.open_work_orders)}</p>
          )}
          {error && <InlineError>{error}</InlineError>}
        </>
      )}
    </Card>
  );
}
