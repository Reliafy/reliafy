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
// which can still be changed after a plan ends. `keepReports`: on keeping or deleting a field report,
// which can too.
export function useViewOnly({ tree = false, keepReports = false } = {}) {
  const { access } = useRoles();
  const { activeTeam } = useWorkspace();
  return viewOnlyText(access, activeTeam, { tree, keepReports });
}

// Said once under a page's heading while its buttons are greyed: why, and Pro where that's what would
// change it. Nothing for someone who may change the page. Inside it: what they can still do on the page; `report`,
// on a page with Report a problem, says that, where they can.
export function ViewOnlyNote({ tree = false, report = false, children: more = null }) {
  const { access } = useRoles();
  const { activeTeam } = useWorkspace();
  const why = useViewOnly({ tree });
  if (!why) return null;
  const children = more || (report && access.report ? "You can still report a problem." : null);
  if (activeTeam?.frozen && activeTeam.role !== "owner") return <Callout tone="info" role={null}>{why}{children && <> {children}</>}</Callout>;
  return <ProPrompt role={null}>{access.code === "maintenance_ended" ? access.why : why}{children && <> {children}</>}</ProPrompt>;
}

// Under the heading of a page everyone has (Assets), one notice: why it can only be read, where that's so
// (ViewOnlyNote); else `limit`, the Free plan's limit when it's reached; else what Pro adds to the page.
export function MaintenanceNote({ limit = null }) {
  const { access } = useRoles();
  const why = useViewOnly();
  if (why) return <ViewOnlyNote />;
  return limit || (doorOf(access) === "pro" ? <ProPrompt role={null}>{PRO_ADDS}</ProPrompt> : null);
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
