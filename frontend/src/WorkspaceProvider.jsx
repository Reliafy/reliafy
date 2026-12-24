import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useAuth } from "./AuthProvider.jsx";
import {
  getMyCurrency, getMyTimeZone, getWorkspace, setWorkspace as persistWorkspace, listTeams, listTeamInvites, shellRead,
  setMyCurrency, setMyTimeZone,
} from "./api.js";
import { setWorkspaceTimeZone } from "./workspaceDate.js";
import { LOCAL_AUTH } from "./firebase.js";

// Whether this browser has a workspace choice stored (api.js keeps it).
function workspaceChosen() {
  try {
    return localStorage.getItem("reliafy.workspace") !== null;
  } catch {
    return false;
  }
}
import { asIssued } from "./asIssued.js";
import { setWorkspaceCurrency } from "./money.js";

const WorkspaceContext = createContext({
  workspace: "personal",
  setWorkspaceId: () => {},
  teams: [],
  activeTeam: null,
  refreshTeams: () => {},
  invites: [],
  offers: [],
  refreshInvites: () => {},
  timeZone: null,
  timeZoneLoaded: false,
  personalTimeZone: null,
  savePersonalTimeZone: () => Promise.resolve(),
  currency: "$",
  personalCurrency: "$",
  savePersonalCurrency: () => Promise.resolve(),
});

// Active workspace (Personal or a team) + the user's team list. The chosen
// workspace persists in localStorage (via api.js, which also stamps it on
// every request) and is validated against the team list on load so a stale
// id can't strand the user in a 403ing workspace.
export function WorkspaceProvider({ children }) {
  const { user } = useAuth();
  const [workspace, setWorkspaceState] = useState(getWorkspace());
  // null = not fetched yet; [] = fetched, no teams. The distinction matters:
  // a stored workspace must be dropped even when the user has NO teams left
  // (e.g. the team was deleted, or a fresh local database forgot it).
  const [teams, setTeams] = useState(null);

  // Resolves once the list is in, so a caller can switch to a team it just
  // created (switching first would be undone by the check below).
  const refreshTeams = useCallback(() => {
    if (!user) return Promise.resolve();
    return shellRead("teams", listTeams)
      .then((d) => setTeams(d.teams || []))
      .catch(() => setTeams([]));
  }, [user]);
  useEffect(() => {
    refreshTeams();
  }, [refreshTeams]);

  // Team invitations, and teams whose owner asks this user to be the owner,
  // waiting for their answer (accept or decline).
  const [{ invites, offers }, setWaiting] = useState({ invites: [], offers: [] });
  const refreshInvites = useCallback(() => {
    if (!user) return Promise.resolve();
    return shellRead("invites", listTeamInvites)
      .then((d) => setWaiting({ invites: d.invites || [], offers: d.offers || [] }))
      .catch(() => setWaiting({ invites: [], offers: [] }));
  }, [user]);
  useEffect(() => {
    refreshInvites();
  }, [refreshInvites]);

  // The personal workspace's time zone (a team's comes with the team list).
  // undefined = not fetched yet.
  const [personalTimeZone, setPersonalTimeZone] = useState(undefined);
  useEffect(() => {
    if (!user) return;
    shellRead("time_zone", getMyTimeZone)
      .then((d) => setPersonalTimeZone(d.time_zone || null))
      .catch(() => setPersonalTimeZone(null));
  }, [user]);
  const savePersonalTimeZone = useCallback(
    (zone) => setMyTimeZone(zone).then((d) => setPersonalTimeZone(d.time_zone || null)),
    [],
  );

  // The personal workspace's currency symbol (a team's comes with the team
  // list): the label in front of costs, "$" unless set.
  const [personalCurrency, setPersonalCurrency] = useState("$");
  useEffect(() => {
    if (!user) return;
    shellRead("currency", getMyCurrency)
      .then((d) => setPersonalCurrency(d.currency_symbol || "$"))
      .catch(() => {});
  }, [user]);
  const savePersonalCurrency = useCallback(
    (symbol) => setMyCurrency(symbol).then((d) => setPersonalCurrency(d.currency_symbol || "$")),
    [],
  );

  // Local accounts: everyone works in the organisation's shared workspace, so
  // it's where a person starts until they pick another one themselves.
  useEffect(() => {
    if (!LOCAL_AUTH || !user || teams === null || workspaceChosen()) return;
    const org = teams.find((t) => t.organisation);
    if (org && workspace !== org.id) {
      persistWorkspace(org.id);
      setWorkspaceState(org.id);
    }
  }, [user, teams, workspace]);

  // Drop a stored workspace the user no longer belongs to.
  useEffect(() => {
    if (!user || teams === null || workspace === "personal") return;
    if (!teams.some((t) => t.id === workspace)) {
      persistWorkspace("personal");
      setWorkspaceState("personal");
    }
  }, [user, teams, workspace]);

  const setWorkspaceId = useCallback((id) => {
    persistWorkspace(id);
    setWorkspaceState(id || "personal");
  }, []);

  const value = useMemo(() => {
    const activeTeam = (teams || []).find((t) => t.id === workspace) || null;
    const timeZone = (workspace === "personal" ? personalTimeZone : activeTeam?.time_zone) || null;
    // Forms that pre-fill today read it (workspaceDate.js): set before the
    // pages below render with it.
    setWorkspaceTimeZone(timeZone);
    const currency = (workspace === "personal" ? personalCurrency : activeTeam?.currency_symbol) || "$";
    setWorkspaceCurrency(currency);
    return {
      workspace,
      setWorkspaceId,
      teams: teams || [],
      activeTeam,
      refreshTeams,
      invites,
      offers,
      refreshInvites,
      timeZone,
      timeZoneLoaded: workspace === "personal" ? personalTimeZone !== undefined : teams !== null,
      personalTimeZone: personalTimeZone || null,
      savePersonalTimeZone,
      currency,
      personalCurrency,
      savePersonalCurrency,
    };
  }, [workspace, setWorkspaceId, teams, refreshTeams, invites, offers, refreshInvites, personalTimeZone,
    savePersonalTimeZone, personalCurrency, savePersonalCurrency]);

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}

export function useWorkspace() {
  return useContext(WorkspaceContext);
}

// The active workspace's currency symbol, for labelling costs (money.js); in an issue of a report, the issue's.
export function useCurrency() {
  const { currency } = useContext(WorkspaceContext);
  return asIssued()?.currency || currency || "$";
}
