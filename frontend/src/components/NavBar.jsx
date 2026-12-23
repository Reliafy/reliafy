import { useState } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import Logo from "./Logo.jsx";
import FormModal from "./ui/FormModal.jsx";
import Select from "./Select.jsx";
import HelpButton, { openGuide } from "./HelpButton.jsx";
import GlobalSearch from "./GlobalSearch.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import { askToLeave } from "../useLeaveGuard.js";
import { nameEnds, placeAfterSwitch } from "../workspaceSwitch.js";
import { createTeam } from "../api.js";
import Chip from "./ui/Chip.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { PRO_HREF, PRO_LINK_LABEL } from "./ui/ProPrompt.jsx";

// Instrument top bar: cobalt mark + wordmark on the left, the workspace
// (Personal/team) selector on the right. Section navigation lives in the
// sidebar.
const GearIcon = () => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <circle cx="12" cy="12" r="3.2" />
    <path d="M19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1.03 1.56V21a2 2 0 1 1-4 0v-.09A1.7 1.7 0 0 0 8.98 19.3a1.7 1.7 0 0 0-1.87.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.7 1.7 0 0 0 .34-1.87 1.7 1.7 0 0 0-1.56-1.03H3a2 2 0 1 1 0-4h.09A1.7 1.7 0 0 0 4.7 8.98a1.7 1.7 0 0 0-.34-1.87l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.7 1.7 0 0 0 1.87.34H9a1.7 1.7 0 0 0 1.03-1.56V3a2 2 0 1 1 4 0v.09c0 .68.4 1.3 1.03 1.56a1.7 1.7 0 0 0 1.87-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.7 1.7 0 0 0-.34 1.87V9c.26.63.88 1.03 1.56 1.03H21a2 2 0 1 1 0 4h-.09c-.68 0-1.3.4-1.51.97Z" />
  </svg>
);

// Modal to create a team. Pro-gating happens server-side: a 402 turns the
// dialog into an upgrade nudge instead of the generic error.
export function CreateTeamModal({ onClose, onCreated }) {
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [needsPro, setNeedsPro] = useState(false);

  // Any other refusal shows in the dialog (FormModal), the name as typed.
  const onCreate = async () => {
    try {
      onCreated(await createTeam(name.trim()));
    } catch (err) {
      if (err.code !== "pro_required") throw err;
      setNeedsPro(true);
    }
  };
  const upgrade = async () => { onClose(); navigate(PRO_HREF); };

  return (
    <FormModal title="New team" className="modal-sm" onClose={onClose} submitOnEnter
               submitLabel={needsPro ? PRO_LINK_LABEL : "Create team"} pendingLabel="Creating…"
               canSubmit={needsPro || !!name.trim()} missing={needsPro || name.trim() ? null : "Give the team a name to create it."}
               onSubmit={needsPro ? upgrade : onCreate}>
      {needsPro ? (
        <p className="text-muted m-0">
          Teams are a Pro feature: creating a team and editing in its
          workspace need a Pro plan. Free accounts can join and view
          everything.
        </p>
      ) : (
        <>
          <Field label="Team name">
            <TextInput
              autoFocus
              value={name}
              placeholder="e.g. Reliability squad"
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          <p className="text-muted m-0">
            Everyone you invite can view everything in the team workspace —
            editing needs their own Pro plan. Your personal workspace stays
            private.
          </p>
          <p className="text-muted m-0">
            You&rsquo;ll be its owner. An owner can&rsquo;t leave a team or pass it on, and if your Pro plan
            lapses the team is read-only for everyone. For work somebody else will own, ask them to create the
            team and invite you.{" "}
            <button type="button" className="link" onClick={() => openGuide("work-as-a-team", "work-that-will-belong-to-someone-else")}>Work that will belong to someone else</button>
          </p>
        </>
      )}
    </FormModal>
  );
}

const MenuIcon = () => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M4 7h16M4 12h16M4 17h16" />
  </svg>
);

// A workspace's long name, cut in its middle where the bar has no room for it.
const CutName = ({ start, end }) => <span className="nav-cut"><span className="nav-cut-start">{start}</span><span className="nav-cut-end">{end}</span></span>;

export default function NavBar({ menuOpen = false, onMenu, menuButtonRef }) {
  const { workspace, setWorkspaceId, teams, activeTeam, refreshTeams, invites } = useWorkspace();
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const [creatingTeam, setCreatingTeam] = useState(false);

  const onSwitch = async (value) => {
    if (value === workspace) return;
    // Changing workspace takes the page down, with what's typed on it.
    if (!(await askToLeave())) return;
    if (value === "__create__") {
      setCreatingTeam(true);
      return;
    }
    const to = placeAfterSwitch(pathname, value);
    // The other workspace's item isn't left behind this page's Back either.
    if (to !== pathname || search) navigate(to, { replace: true });
    setWorkspaceId(value);
  };

  return (
    <nav className={"navbar" + (activeTeam || invites.length > 0 ? " needs-room" : "")}>
      <div className="navbar-inner">
        {/* Phone only (CSS): opens the sidebar as an off-canvas drawer. */}
        {onMenu && (
          <button
            ref={menuButtonRef}
            type="button"
            className="plain nav-menu-btn"
            onClick={onMenu}
            aria-label="Menu"
            aria-expanded={menuOpen}
            aria-controls="app-sidebar"
            title="Menu"
          >
            <MenuIcon />
          </button>
        )}
        <NavLink className="brand" to="/home">
          <Logo size={30} />
          <span className="brand-name">Reliafy</span>
        </NavLink>
        <div className="nav-workspace">
          <GlobalSearch />
          <HelpButton />
          {invites.length > 0 && (
            <Chip
              tone="accent"
              onClick={() => navigate("/home")}
              title="Team invitations waiting for your answer: accept or decline them on Home."
            >
              {invites.length === 1 ? "Team invitation" : `${invites.length} team invitations`}
            </Chip>
          )}
          {activeTeam && (activeTeam.frozen || activeTeam.can_edit === false) && (
            <Chip
              tone="warning"
              onClick={() => navigate("/team")}
              title={activeTeam.frozen
                ? "The team owner's Pro plan has lapsed — the workspace is read-only until it's renewed."
                : "You can view everything in this team. Editing needs a Pro plan."}
            >
              View only
            </Chip>
          )}
          <Select
            className="nav-workspace-select"
            value={workspace}
            onChange={onSwitch}
            title={`Workspace: ${activeTeam?.name || "Personal"}`}
            options={[
              { value: "personal", label: "Personal" },
              ...teams.map((t) => ({ value: t.id, label: t.name, shown: <CutName {...nameEnds(t.name)} /> })),
              { value: "__create__", label: "＋ New team…" },
            ]}
          />
          {activeTeam && (
            <NavLink
              to="/team"
              className={({ isActive }) => "nav-team-settings" + (isActive ? " active" : "")}
              title="Team settings"
            >
              <GearIcon />
            </NavLink>
          )}
        </div>
      </div>

      {creatingTeam && (
        <CreateTeamModal
          onClose={() => setCreatingTeam(false)}
          onCreated={(team) => {
            setCreatingTeam(false);
            refreshTeams().then(() => {
              setWorkspaceId(team.id);
              navigate("/team");
            });
          }}
        />
      )}
    </nav>
  );
}
