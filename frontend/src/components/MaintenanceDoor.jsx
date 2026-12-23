import { Link, Navigate } from "react-router-dom";
import { useAppConfig, useWorkManagementOn } from "../ConfigProvider.jsx";
import { useRoles } from "../RolesProvider.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import { PRO_ADDS, doorOf, viewOnlyText } from "../maintenanceAccess.js";
import { PACKAGES_PATH } from "../maintenanceOrders.js";
import { SectionHeader } from "./SectionPage.jsx";
import Callout from "./ui/Callout.jsx";
import Loading from "./ui/Loading.jsx";
import ProPrompt from "./ui/ProPrompt.jsx";
import "./MaintenanceDoor.css";

// Why this workspace can't be changed by this person, or null (maintenanceAccess.js): what every
// button that would be refused is greyed by. `tree`: on the asset tree and its failure reports,
// which can still be changed after a plan ends.
export function useViewOnly({ tree = false } = {}) {
  const { access } = useRoles();
  const { activeTeam } = useWorkspace();
  return viewOnlyText(access, activeTeam, { tree });
}

// Said once under a page's heading while its buttons are greyed: why, and Pro where that's what would
// change it. Nothing for someone who may change the page.
export function ViewOnlyNote({ tree = false }) {
  const { access } = useRoles();
  const { activeTeam } = useWorkspace();
  const why = useViewOnly({ tree });
  if (!why) return null;
  if (activeTeam?.frozen && activeTeam.role !== "owner") return <Callout tone="info" role={null}>{why}</Callout>;
  return <ProPrompt role={null}>{access.code === "maintenance_ended" ? access.why : why}</ProPrompt>;
}

// Under the heading of a page everyone has (Assets): what Pro adds to it for someone Pro would open the rest
// to; else why it can only be read, where that's so (ViewOnlyNote). `proSaid`: another notice on the page
// already leads to Pro (the tree's limit), so this one isn't a second.
export function MaintenanceNote({ proSaid = false }) {
  const { access } = useRoles();
  if (doorOf(access) === "pro") return proSaid ? null : <ProPrompt role={null}>{PRO_ADDS}</ProPrompt>;
  return <ViewOnlyNote />;
}

// A part of a page that only makes changes (a form, a checklist, a work order's costs): greyed as a whole
// for someone who may only read the page. Links in it still open. Put nothing in it that only reads.
export function ViewOnlyFields({ tree = false, children }) {
  return useViewOnly({ tree }) ? <fieldset className="view-only-fields" disabled>{children}</fieldset> : children;
}

// A page of the rest of Maintenance (work orders, packages, parts…): for someone Pro would open it to,
// what Pro adds in its place, and the way to what they have. `workOrders`: a page of work orders, whose
// address opens the plan (Packages) where they're turned off, on this deployment or in this workspace.
export default function MaintenanceDoor({ title, workOrders = false, children }) {
  const { access } = useRoles();
  const { loaded: configLoaded } = useAppConfig();
  const ordersOn = useWorkManagementOn();
  const door = doorOf(access);
  if (door === "wait" || !configLoaded) return <Loading card />;
  if (door === "pro") {
    return (
      <div className="app">
        <SectionHeader title={title} />
        <ProPrompt role={null}>{PRO_ADDS}</ProPrompt>
        <p><Link className="link quiet" to="/asset-register">Open your assets</Link></p>
      </div>
    );
  }
  if (workOrders && !ordersOn) return <Navigate to={PACKAGES_PATH} replace />;
  return children;
}
