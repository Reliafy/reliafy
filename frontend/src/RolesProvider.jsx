import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useLocation } from "react-router-dom";
import { dismissRolesOffer, getMaintenanceAccess, getMyRoles, setMyRoles, shellRead } from "./api.js";
import { WorkspaceWorkOrders, useAppConfig, useWorkManagementOn } from "./ConfigProvider.jsx";
import { useWorkspace } from "./WorkspaceProvider.jsx";
import { buildMenu, crumbsFor, liveEntries, rolesInUse } from "./navigation.js";
import { setExplorerCmms } from "./explorerTabs.js";
import useApprovalCount from "./useApprovalCount.js";
import useRequestCount from "./useRequestCount.js";
import { NO_ANSWER, accessFrom } from "./maintenanceAccess.js";

const RolesContext = createContext({
  roles: [],
  loaded: false,
  offer: false,
  rolesOn: false,
  saveRoles: () => Promise.resolve(),
  dismissOffer: () => Promise.resolve(),
  has: {},
  waiting: 0,
  newRequests: 0,
  access: NO_ANSWER,
  refreshAccess: () => Promise.resolve(),
  accessLoaded: false,
  noteUse: () => {},
  live: liveEntries({}),
  menu: { main: liveEntries({}), more: [] },
});

// The user's roles, saved on their profile, and the menu they make: shared by
// the sidebar, section headers, Home and the Settings picker. `has` is what
// this workspace has (navigation.js `needs`); `live` is every entry it has,
// whatever the roles (for breadcrumbs and in-page tabs).
//
// The roles are a deployment's choice (`menu_roles`; `rolesOn` here). Off,
// `roles` is empty and `offer` false whatever the profile holds, so everything
// that reads them shows the full menu and asks nothing (navigation.js
// `rolesInUse`). The read still happens: `uses` comes with it.
//
// `uses` is what the active workspace has used, for entries it sees only then
// (Risk: tracked items, degradation or condition-and-life models); it comes
// with the roles and is fetched again on a workspace switch. A page that
// makes the first such thing calls `noteUse("risk")` so the entry appears
// without a reload.
export function RolesProvider({ children }) {
  const { workspace } = useWorkspace();
  const [state, setState] = useState({ roles: [], offer: false, loaded: false });
  const [uses, setUses] = useState({});
  useEffect(() => {
    let alive = true;
    shellRead("roles", getMyRoles)
      .then((d) => {
        if (!alive) return;
        setState({ roles: d.roles || [], offer: !!d.offer, loaded: true });
        setUses(d.uses || {});
      })
      .catch(() => alive && setState({ roles: [], offer: false, loaded: true }));
    return () => {
      alive = false;
    };
  }, [workspace]);
  const noteUse = useCallback((key) => setUses((u) => (u[key] ? u : { ...u, [key]: true })), []);

  const {
    reliability_agent: agentEnabled, maintenance: maintenanceEnabled, menu_preview: previewOn, menu_roles: rolesOn, loaded: configLoaded,
  } = useAppConfig();
  const workOrders = useWorkManagementOn();
  // What this person may do with Maintenance in the active workspace (maintenanceAccess.js): all of it,
  // the asset tree and failure reports alone, or to read; asked again on every change of workspace.
  // The answer before stands until then (`loaded` false), so the menu doesn't blink.
  const [access, setAccess] = useState(NO_ANSWER);
  const readAccess = useCallback((again) => getMaintenanceAccess({ again }).then(accessFrom), []);
  const applyAccess = useCallback((a) => {
    // The Explorer offers the rest of Maintenance's tabs only with it (explorerTabs.js).
    setExplorerCmms(a.allowed);
    setAccess(a);
  }, []);
  useEffect(() => {
    if (!maintenanceEnabled) return undefined;
    let alive = true;
    setAccess((a) => ({ ...a, loaded: false }));
    readAccess(false).then((a) => alive && applyAccess(a)).catch(() => {});
    return () => {
      alive = false;
    };
  }, [maintenanceEnabled, workspace, readAccess, applyAccess]);
  const refreshAccess = useCallback(() => readAccess(true).then(applyAccess), [readAccess, applyAccess]);

  // The requests for approval waiting for this person (a team that uses approvals only).
  const approvals = useApprovalCount({ allowed: !!(maintenanceEnabled && access.allowed), workspace });
  // The problems reported that nobody has answered, for whoever can.
  const newRequests = useRequestCount({ on: !!(maintenanceEnabled && access.allowed && access.edit), workspace });

  const saveRoles = useCallback(
    (roles) => setMyRoles(roles).then((d) => setState({ roles: d.roles || [], offer: false, loaded: true })),
    [],
  );
  const dismissOffer = useCallback(() => {
    setState((s) => ({ ...s, offer: false }));
    return dismissRolesOffer().catch(() => {});
  }, []);

  const value = useMemo(() => {
    const orders = !!(maintenanceEnabled && access.allowed && access.workOrders && workOrders);
    const has = {
      maintenance: !!(maintenanceEnabled && access.allowed), agent: !!agentEnabled, preview: !!previewOn,
      tree: !!(maintenanceEnabled && access.tree),
      risk: !!(uses.risk || previewOn),
      graph: !!(maintenanceEnabled && access.graph),
      approvals: !!(maintenanceEnabled && access.allowed && (approvals.on || uses.approvals)),
      work_orders: orders,
      my_work: orders && !!workspace && workspace !== "personal",
    };
    const inUse = rolesInUse(state, !!rolesOn);
    return {
      ...state, ...inUse, saveRoles, dismissOffer, has, access, refreshAccess, noteUse,
      waiting: approvals.count, newRequests,
      accessLoaded: access.loaded || (!!configLoaded && !maintenanceEnabled),
      live: liveEntries(has),
      menu: buildMenu({ roles: inUse.roles, has }),
    };
  }, [state, saveRoles, dismissOffer, noteUse, uses, maintenanceEnabled, access, refreshAccess, agentEnabled, configLoaded,
    previewOn, rolesOn, workOrders, workspace, approvals.on, approvals.count, newRequests]);
  return (
    <RolesContext.Provider value={value}>
      <WorkspaceWorkOrders on={access.workOrders}>{children}</WorkspaceWorkOrders>
    </RolesContext.Provider>
  );
}

export function useRoles() {
  return useContext(RolesContext);
}

// Does this account have all of Maintenance (tasks, work orders, parts, measurements, conditions,
// photos, documents), or the asset tree and failure reports alone (backend/maintenance/access.py)?
// The Assets, place, position and item pages show only what the server lets it do. False until the
// answer comes, so an account without it never sees a button it can't use.
export function useCmms() {
  return !!useContext(RolesContext).has?.maintenance;
}

// The breadcrumbs for the page shown: its menu entry, and (`childTo`) the
// entry's child it sits under, each linked; nothing for the entry's own
// landing page. From the live menu, so the labels match it and every link is
// a page this user has.
export function useNavCrumbs(entryId, childTo = null) {
  const { live } = useRoles();
  const { pathname } = useLocation();
  return crumbsFor(live, entryId, pathname, childTo);
}
