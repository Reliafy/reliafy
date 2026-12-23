import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useLocation } from "react-router-dom";
import { dismissRolesOffer, getMaintenanceAccess, getMyRoles, setMyRoles, shellRead } from "./api.js";
import { useAppConfig, useWorkManagementOn } from "./ConfigProvider.jsx";
import { useWorkspace } from "./WorkspaceProvider.jsx";
import { buildMenu, crumbsFor, liveEntries, rolesInUse } from "./navigation.js";
import { setExplorerCmms } from "./explorerTabs.js";
import useApprovalCount from "./useApprovalCount.js";

const RolesContext = createContext({
  roles: [],
  loaded: false,
  offer: false,
  rolesOn: false,
  saveRoles: () => Promise.resolve(),
  dismissOffer: () => Promise.resolve(),
  has: {},
  waiting: 0,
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
  // Reliafy Maintenance is for its operators only: the same check its pages make.
  // Graph access (the Data model page) comes with the same answer.
  const [maintenanceAllowed, setMaintenanceAllowed] = useState(false);
  // The asset tree and failure reports: every signed-in account (Derryn, 12 Dec 2026).
  const [treeAllowed, setTreeAllowed] = useState(false);
  const [graphAllowed, setGraphAllowed] = useState(false);
  // The access answer is in (or there is none to wait for): what `has` says is settled.
  const [accessAnswered, setAccessAnswered] = useState(false);
  useEffect(() => {
    if (!maintenanceEnabled) return undefined;
    let alive = true;
    getMaintenanceAccess()
      .then((a) => {
        if (!alive) return;
        setMaintenanceAllowed(!!a.allowed);
        setTreeAllowed(!!(a.allowed || a.tree));
        // The Explorer offers the rest of Maintenance's tabs only with it (explorerTabs.js).
        setExplorerCmms(!!a.allowed);
        setGraphAllowed(!!(a.allowed && a.graph));
      })
      .catch(() => {})
      .finally(() => alive && setAccessAnswered(true));
    return () => {
      alive = false;
    };
  }, [maintenanceEnabled]);

  // The requests for approval waiting for this person (a team that uses approvals only).
  const approvals = useApprovalCount({ allowed: !!(maintenanceEnabled && maintenanceAllowed), workspace });

  const saveRoles = useCallback(
    (roles) => setMyRoles(roles).then((d) => setState({ roles: d.roles || [], offer: false, loaded: true })),
    [],
  );
  const dismissOffer = useCallback(() => {
    setState((s) => ({ ...s, offer: false }));
    return dismissRolesOffer().catch(() => {});
  }, []);

  const value = useMemo(() => {
    const has = {
      maintenance: !!(maintenanceEnabled && maintenanceAllowed), agent: !!agentEnabled, preview: !!previewOn,
      tree: !!(maintenanceEnabled && treeAllowed),
      risk: !!(uses.risk || previewOn),
      graph: !!(maintenanceEnabled && graphAllowed),
      work_orders: !!(maintenanceEnabled && maintenanceAllowed && workOrders),
      approvals: !!(maintenanceEnabled && maintenanceAllowed && (approvals.on || uses.approvals)),
    };
    const inUse = rolesInUse(state, !!rolesOn);
    return {
      ...state, ...inUse, saveRoles, dismissOffer, has, noteUse, waiting: approvals.count,
      accessLoaded: accessAnswered || (!!configLoaded && !maintenanceEnabled),
      live: liveEntries(has),
      menu: buildMenu({ roles: inUse.roles, has }),
    };
  }, [state, saveRoles, dismissOffer, noteUse, uses, maintenanceEnabled, maintenanceAllowed, treeAllowed, graphAllowed, agentEnabled,
    accessAnswered, configLoaded, previewOn, rolesOn, workOrders, approvals.on, approvals.count]);
  return <RolesContext.Provider value={value}>{children}</RolesContext.Provider>;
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
