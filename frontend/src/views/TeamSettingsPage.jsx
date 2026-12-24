import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../AuthProvider.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import { useAppConfig } from "../ConfigProvider.jsx";
import {
  getTeam,
  renameTeam,
  setTeamCurrency,
  setTeamTimeZone,
  deleteTeam,
  inviteTeamMember,
  removeTeamMember,
  removeTeamInvite,
  leaveTeam,
} from "../api.js";
import TeamInvites from "../components/TeamInvites.jsx";
import WorkOrdersSetting from "../components/WorkOrdersSetting.jsx";
import UsualRates from "../components/UsualRates.jsx";
import TeamOfferStanding from "../components/TeamOfferStanding.jsx";
import useMakeOwner from "../components/useMakeOwner.js";
import TimeZonePicker from "../components/TimeZonePicker.jsx";
import CurrencyPicker from "../components/CurrencyPicker.jsx";
import { WorkingDaysCard } from "../components/WorkingDays.jsx";
import { CreateTeamModal } from "../components/NavBar.jsx";
import Button from "../components/ui/Button.jsx";
import Chip from "../components/ui/Chip.jsx";
import Card, { CardHeader } from "../components/ui/Card.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import { useAskText, useConfirm } from "../components/ConfirmProvider.jsx";
import { changedText, renamePrompt } from "../confirm.js";
import { leaveTeamConfirm, removeMemberConfirm, whoEdits } from "../teamOffers.js";
import LoadFailed from "../components/LoadFailed.jsx";
import Loading from "../components/ui/Loading.jsx";
import Callout from "../components/ui/Callout.jsx";
import ProPrompt from "../components/ui/ProPrompt.jsx";
import Field from "../components/ui/Field.jsx";
import { TextInput } from "../components/ui/Controls.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import { Cluster } from "../components/ui/Layout.jsx";
import { RowActions } from "../components/LibRows.jsx";
import ApprovalSettings from "../components/approvals/ApprovalSettings.jsx";

const CRUMBS = [{ label: "Settings", to: "/settings" }];

// /team in the personal workspace: switch to a team, or create one.
function NoTeam() {
  const { teams, setWorkspaceId, refreshTeams } = useWorkspace();
  const [creating, setCreating] = useState(false);
  return (
    <div className="app">
      <PageHeader crumbs={CRUMBS} title="Team" />
      <TeamInvites style={{ marginBottom: "1rem" }} />
      {teams.length === 0 ? (
        <EmptyState title="No team yet" body="A team shares one workspace: everyone sees everything in it."
                    actions={[{ id: "team-create", label: "Create a team", primary: true, onSelect: () => setCreating(true) }]} />
      ) : (
        <Card className="team-pick">
          <p>You're in your personal workspace. Switch to a team to manage it.</p>
          <div className="row team-switch">
            {teams.map((t) => (
              <Button key={t.id} variant="secondary" onClick={() => setWorkspaceId(t.id)}>{t.name}</Button>
            ))}
          </div>
          <Button variant="link" onClick={() => setCreating(true)}>
            Create a team
          </Button>
        </Card>
      )}
      <ApprovalSettings />
      {creating && (
        <CreateTeamModal
          onClose={() => setCreating(false)}
          onCreated={(team) => {
            setCreating(false);
            refreshTeams().then(() => setWorkspaceId(team.id));
          }}
        />
      )}
    </div>
  );
}

// Settings for the active team workspace: members, invites, rename,
// leave/delete. In the personal workspace, a way to a team instead.
export default function TeamSettingsPage() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { workspace, setWorkspaceId, refreshTeams, activeTeam } = useWorkspace();
  const [team, setTeam] = useState(null);
  const [error, setError] = useState(null);
  const [email, setEmail] = useState("");
  const [inviting, setInviting] = useState(false);
  const [inviteNote, setInviteNote] = useState(null);

  const refresh = useCallback(() => {
    if (workspace === "personal") return;
    getTeam(workspace)
      .then(setTeam)
      .catch((e) => setError(e.message));
  }, [workspace]);
  useEffect(() => refresh(), [refresh]);
  const confirm = useConfirm();
  const askText = useAskText();
  const makeOwner = useMakeOwner(team, setTeam);
  const config = useAppConfig();

  if (workspace === "personal") return <NoTeam />;
  if (error && !team) return <div className="app"><LoadFailed what="Couldn't load the team." error={error} header /></div>;
  if (!team) return <div className="app"><Loading card /></div>;

  const isOwner = team.role === "owner";

  const onInvite = async () => {
    if (!email.trim()) return;
    setInviting(true);
    setError(null);
    setInviteNote(null);
    try {
      await inviteTeamMember(team.id, email.trim());
      setInviteNote(
        `Invitation sent to ${email.trim()}. They join the team when they accept it, ` +
        "signed in to Reliafy with that address (or once they create an account with it)."
      );
      setEmail("");
      refresh();
      refreshTeams();
    } catch (err) {
      setError(err.message);
    } finally {
      setInviting(false);
    }
  };

  const onRename = async () => {
    const name = changedText(await askText(renamePrompt({ kind: "team", name: team.name })), team.name);
    if (!name) return;
    try {
      await renameTeam(team.id, name);
      refresh();
      refreshTeams();
    } catch (err) {
      setError(err.message);
    }
  };

  const onCancelInvite = async (i) => {
    if (!(await confirm({ title: "Cancel the invitation?", body: `${i.email} can't use their invitation to join any more. You can invite them again later.`, confirmLabel: "Cancel invitation", cancelLabel: "Keep it" }))) return;
    try {
      await removeTeamInvite(team.id, i.email);
      refresh();
    } catch (err) {
      setError(err.message);
    }
  };
  const onRemoveMember = async (m) => {
    if (!(await confirm(removeMemberConfirm(team, m)))) return;
    try {
      await removeTeamMember(team.id, m.uid);
      refresh();
    } catch (err) {
      setError(err.message);
    }
  };

  const onLeave = async () => {
    if (!(await confirm(leaveTeamConfirm(team)))) return;
    try {
      await leaveTeam(team.id);
      setWorkspaceId("personal");
      refreshTeams();
      navigate("/home");
    } catch (err) {
      setError(err.message);
    }
  };

  // The whole workspace goes for everyone: the button waits for the team's name, typed.
  const onDelete = async () => {
    const done = await confirm({
      title: "Delete team?",
      body: "This permanently deletes the team and every artifact in its workspace (datasets, models, RBDs, "
        + "degradation models, tracked items, analyses and forecasts) for all members. This can't be undone.",
      typeToConfirm: { label: "Type the team name to confirm", value: team.name },
      confirmLabel: "Delete everything",
      pendingLabel: "Deleting…",
      failedWhat: "delete the team",
      run: async () => { await deleteTeam(team.id); return true; },
    });
    if (!done) return;
    setWorkspaceId("personal");
    refreshTeams();
    navigate("/home");
  };

  return (
    <div className="app">
      <PageHeader
        crumbs={CRUMBS}
        title={team.name}
        meta={`${team.members.length} member${team.members.length === 1 ? "" : "s"} · everyone sees everything in this workspace; editing needs a Pro plan`}
        actions={isOwner && <Button variant="secondary" onClick={onRename}>Rename</Button>}
        menu={isOwner ? (
          <>
            <button className="ovm-item" disabled>
              Leave team
              <span className="ovm-why">
                {team.organisation ? "People join and leave the organisation on the Organisation page" : "Make another member the owner first, in the ⋯ on their row"}
              </span>
            </button>
            <button className="ovm-item danger" onClick={onDelete}>
              Delete team
            </button>
          </>
        ) : (
          <button className="ovm-item danger" onClick={onLeave}>Leave team</button>
        )}
      />

      {team.frozen && (isOwner ? (
        <ProPrompt role={null}>
          This team is read-only for everyone until you have Pro. Nothing in it is lost.
        </ProPrompt>
      ) : (
        <Callout tone="warning" role={null}>
          This team is read-only until its owner has Pro. Nothing in it is lost.
        </Callout>
      ))}
      {!team.frozen && activeTeam?.can_edit === false && (
        <ProPrompt role={null}>You can view everything in this team. Changing or adding to it needs Pro on your own account.</ProPrompt>
      )}

      {error && <Callout tone="danger">{error}</Callout>}

      <TeamOfferStanding team={team} onChanged={refresh} onError={setError} />
      <Card>
        <CardHeader title="Members" />
        {isOwner && (
          <div className="row" style={{ gap: "0.6rem", alignItems: "flex-end", marginBottom: "0.6rem" }}>
            <div style={{ flex: 1, minWidth: 0, maxWidth: 420 }}>
              <Field label="Invite by email">
                <TextInput
                  type="email"
                  value={email}
                  placeholder="colleague@company.com"
                  onChange={(e) => setEmail(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && onInvite()}
                />
              </Field>
            </div>
            <button onClick={onInvite} disabled={inviting || !email.trim()}>
              {inviting ? "Inviting…" : "Invite"}
            </button>
          </div>
        )}
        {inviteNote && <p className="text-muted">{inviteNote}</p>}
        <p className="text-muted sm">
          {isOwner && "Invite sends an email, and they join when they accept it. "}
          {whoEdits(config)} Items in your personal workspace stay there.{" "}
          <Link className="link" to="/guides/work-as-a-team">Work as a team</Link>
        </p>

        <table className="table">
          <thead>
            <tr>
              <th>Member</th>
              <th>Email</th>
              <th style={{ width: 100 }}>Role</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {team.members.map((m) => (
              <tr key={m.uid} className="is-clickable">
                <td><div className="lib-name">{m.name || "—"}{m.uid === user?.uid ? " (you)" : ""}</div></td>
                <td className="text-muted sm">{m.email || "—"}</td>
                <td className="text-muted sm">
                  <Cluster gap={1}>
                    {m.role}
                    {m.can_edit === false && (
                      <Chip title="Free account — can view the workspace; editing needs Pro.">View only</Chip>
                    )}
                    {team.offer?.to === m.uid && <Chip>Asked to be owner</Chip>}
                  </Cluster>
                </td>
                {isOwner && m.role !== "owner" ? (
                  <RowActions name={m.name || m.email} actions={makeOwner(m)} deleteLabel="Remove from team…" onDelete={() => onRemoveMember(m)} />
                ) : <td />}
              </tr>
            ))}
            {team.invites.map((i) => (
              <tr key={i.email} className="is-clickable">
                <td><div className="lib-name" style={{ fontStyle: "italic" }}>Invited</div></td>
                <td className="text-muted sm">{i.email}</td>
                <td className="text-muted sm">
                  <Chip title="They join when they accept the invitation.">Pending</Chip>
                </td>
                {isOwner ? (
                  <RowActions name={i.email} deleteLabel="Cancel invitation…" onDelete={() => onCancelInvite(i)} />
                ) : <td />}
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <ApprovalSettings key={team.id} />

      <Card className="mt-4">
        <CardHeader
          title="Time zone"
          subtitle="Where the team's workspace is. Today, due dates and overdue follow its calendar for everyone in the team; not set, they follow UTC."
        />
        <TimeZonePicker
          value={team.time_zone}
          readOnly={!isOwner}
          onSave={(zone) => setTeamTimeZone(team.id, zone).then(() => { refresh(); refreshTeams(); })}
        />
      </Card>

      <Card className="mt-4">
        <CardHeader
          title="Currency"
          subtitle="The symbol in front of costs in the team's workspace. It's only a label: nothing is converted."
        />
        <CurrencyPicker
          value={team.currency_symbol}
          readOnly={!isOwner}
          onSave={(sym) => setTeamCurrency(team.id, sym).then(() => { refresh(); refreshTeams(); })}
        />
      </Card>

      <WorkOrdersSetting team={team} className="mt-4" />

      <UsualRates className="mt-4" />

      <WorkingDaysCard team={team.id} />

    </div>
  );
}
