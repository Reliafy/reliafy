import { useCallback, useEffect, useRef, useState } from "react";
import PageHeader from "../components/ui/PageHeader.jsx";
import Chip from "../components/ui/Chip.jsx";
import Field from "../components/ui/Field.jsx";
import Loading from "../components/ui/Loading.jsx";
import MoreMenu from "../components/ui/MoreMenu.jsx";
import SegmentedControl from "../components/ui/SegmentedControl.jsx";
import { Select, TextInput } from "../components/ui/Controls.jsx";
import TablePane from "../components/TablePane.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import { useAuth } from "../AuthProvider.jsx";
import usePhone from "../usePhone.js";
import { relativeTime } from "../instrument.js";
import { addOrgUser, listOrgUsers, resetOrgUser, updateOrgUser } from "../localAuth.js";
import { downloadDiagnostics } from "../api.js";
import { statusOf, ROLE_HELP, credentialText } from "../organisation.js";
import "./OrganisationPage.css";
import Callout from "../components/ui/Callout.jsx";

import Button from "../components/ui/Button.jsx";
import Card, { CardHeader } from "../components/ui/Card.jsx";
import { Cluster } from "../components/ui/Layout.jsx";
import ApprovalSettings from "../components/approvals/ApprovalSettings.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";
const HOW = [
  { value: "link", label: "Sign-in link" },
  { value: "password", label: "Temporary password" },
];

// The organisation's people (local accounts, administrators only): who can
// sign in, their role, and adding, disabling or re-enabling them. Everyone
// shares the organisation's workspace. Adding someone (or a new sign-in for
// them) is work in the table's room (TablePane), never a dialog; its result,
// a one-time link or temporary password, is shown there once.
export default function OrganisationPage() {
  const { user } = useAuth();
  // Its approvals are the organisation's, whichever workspace is open.
  const orgTeam = useWorkspace().teams.find((t) => t.organisation);
  const confirm = useConfirm();
  const phone = usePhone();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [rowError, setRowError] = useState(null);
  // null: the table; {kind: "add"} or {kind: "issued", ...}: the pane.
  const [pane, setPane] = useState(null);

  const load = useCallback(() => {
    setError(null);
    return listOrgUsers().then(setData).catch((e) => setError(e));
  }, []);
  useEffect(() => { load(); }, [load]);
  // Esc goes back to the table, as × does (unless a menu or dialog has it).
  useEffect(() => {
    if (!pane) return undefined;
    const onKey = (e) => {
      if (e.key === "Escape" && !e.defaultPrevented && !document.querySelector(".overlay")) setPane(null);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [pane]);

  const users = data?.users || [];
  const org = data?.organisation || "Organisation";
  const roles = data?.roles || [];

  const change = async (u, fields) => {
    setRowError(null);
    try {
      await updateOrgUser(u.uid, fields);
      await load();
    } catch (e) {
      setRowError(e.message);
    }
  };

  const onDisable = async (u) => {
    const ok = await confirm({
      title: `Disable ${u.name || u.email}?`,
      body: "They're signed out at once and can't sign in, and their API tokens stop working. Their work stays in the organisation's workspace. You can enable them again later.",
      confirmLabel: "Disable",
    });
    if (ok) change(u, { disabled: true });
  };

  const newSignIn = async (u, method) => {
    setRowError(null);
    try {
      const r = await resetOrgUser(u.uid, method);
      setPane({ kind: "issued", user: r.user, result: r, fresh: false });
    } catch (e) {
      setRowError(e.message);
    }
  };

  const addButton = (
    <button type="button" onClick={() => setPane({ kind: "add" })} disabled={!!data?.limit}>
      Add a person
    </button>
  );

  return (
    <div className="app org-page">
      <PageHeader
        title="Organisation"
        meta={`Who can sign in to ${org}. Everyone works in the shared ${org} workspace.`}
        primary={addButton}
      />
      {data?.limit && <Card className="org-limit" role="status">{data.limit}</Card>}
      {error && <LoadFailed error={error} onRetry={load} what="Couldn't load the people in this organisation." />}

      {pane ? (
        <TablePane
          title={pane.kind === "add" ? "Add a person" : "Their sign-in"}
          subject={pane.kind === "add" ? org : pane.user.name || pane.user.email}
          phone={phone}
          onClose={() => setPane(null)}
        >
          {pane.kind === "add" ? (
            <AddPerson roles={roles} org={org}
              onDone={(r) => { load(); setPane({ kind: "issued", user: r.user, result: r, fresh: true }); }} />
          ) : (
            <Issued user={pane.user} result={pane.result} fresh={pane.fresh} onBack={() => setPane(null)} />
          )}
        </TablePane>
      ) : data === null && !error ? (
        <Loading card />
      ) : (
        <>
          {rowError && <Callout tone="danger">{rowError}</Callout>}
          <div className="lib maint-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>Person</th>
                  <th>Role</th>
                  <th className="lib-opt">Last signed in</th>
                  <th><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => {
                  const status = statusOf(u);
                  const me = u.uid === user?.uid;
                  return (
                    <tr key={u.uid} className={u.disabled ? "org-off" : undefined}>
                      <td>
                        <div className="org-name">{u.name || u.email}{me && <span className="text-muted sm"> (you)</span>}</div>
                        <div className="org-email text-muted sm">{u.email}</div>
                        {status && <div className="org-status"><Chip tone={status.tone}>{status.label}</Chip></div>}
                      </td>
                      <td>
                        <Select aria-label={`Role of ${u.name || u.email}`} value={u.role} disabled={u.disabled}
                                onChange={(e) => change(u, { role: e.target.value })} className="org-role">
                          {roles.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
                        </Select>
                      </td>
                      <td className="lib-opt text-muted sm">{u.last_login ? relativeTime(u.last_login) : "Never"}</td>
                      <td className="lib-actions">
                        <div className="lib-acts">
                          <MoreMenu label={`Actions for ${u.name || u.email}`} items={[
                            { id: "link", label: "New sign-in link", disabled: u.disabled, onSelect: () => newSignIn(u, "link") },
                            { id: "temp", label: "New temporary password", disabled: u.disabled, onSelect: () => newSignIn(u, "password") },
                            { separator: true },
                            u.disabled
                              ? { id: "enable", label: "Enable", onSelect: () => change(u, { disabled: false }) }
                              : { id: "disable", label: "Disable…", danger: true, disabled: me,
                                  reason: me ? "You can't disable yourself" : undefined, onSelect: () => onDisable(u) },
                          ]} />
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="org-roles-help text-muted sm">{ROLE_HELP}</p>
          {orgTeam && <ApprovalSettings workspace={orgTeam.id} />}
          <DownloadLogs />
        </>
      )}
    </div>
  );
}

const LOG_DAYS = [
  { value: 1, label: "Last day" },
  { value: 7, label: "Last 7 days" },
  { value: 30, label: "Last 30 days" },
  { value: 90, label: "Last 90 days" },
];

// The install's logs as one file, for an administrator to read and pass on.
function DownloadLogs() {
  const [days, setDays] = useState(7);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const onDownload = async () => {
    setBusy(true);
    setError(null);
    try {
      await downloadDiagnostics(days);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card as="section" aria-labelledby="org-logs">
      <CardHeader id="org-logs" title="Logs"
        subtitle="One file to send to support when something goes wrong: the errors, versions and health checks. It holds none of your data and no one's name or email address, and nothing is sent for you. Its README lists what's inside." />
      <Cluster>
        <Select aria-label="Period" value={days} onChange={(e) => setDays(Number(e.target.value))}>
          {LOG_DAYS.map((d) => <option key={d.value} value={d.value}>{d.label}</option>)}
        </Select>
        <Button variant="secondary" onClick={onDownload} disabled={busy}>{busy ? "Preparing…" : "Download logs"}</Button>
      </Cluster>
      {error && <Callout tone="danger">{error}</Callout>}
    </Card>
  );
}

function AddPerson({ roles, org, onDone }) {
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState("member");
  const [how, setHow] = useState("link");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const first = useRef(null);
  useEffect(() => { first.current?.focus(); }, []);

  const onSubmit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onDone(await addOrgUser({ email, name, role, method: how }));
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <form className="org-form" onSubmit={onSubmit}>
      <Field label="Email">
        <TextInput ref={first} type="email" value={email} required autoComplete="off"
                   onChange={(e) => setEmail(e.target.value)} placeholder="name@company.com" />
      </Field>
      <Field label="Name" optional>
        <TextInput value={name} autoComplete="off" onChange={(e) => setName(e.target.value)} />
      </Field>
      <Field label="Role" help={roles.length ? ROLE_HELP : null}>
        <Select value={role} onChange={(e) => setRole(e.target.value)}>
          {roles.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
        </Select>
      </Field>
      <Field label="How they sign in the first time" as="fieldset"
             help={how === "link"
               ? `A link that works once, for 3 days, to choose their own password. It's emailed to them if ${org}'s mail is set up; you can copy it too.`
               : "A password you pass on to them. They choose their own the first time they sign in."}>
        <SegmentedControl options={HOW} value={how} onChange={setHow} label="How they sign in the first time" />
      </Field>
      {error && <Callout tone="danger">{error}</Callout>}
      <div className="actions items-stretch justify-end">
        <button type="submit" disabled={busy}>{busy ? "Adding…" : "Add person"}</button>
      </div>
    </form>
  );
}

function Issued({ user, result, fresh, onBack }) {
  const { label, value, note } = credentialText(result);
  const [copied, setCopied] = useState(false);
  const copy = () => {
    navigator.clipboard?.writeText(value).then(() => setCopied(true), () => {});
  };
  return (
    <div className="org-issued">
      <p className="org-issued-lead">
        {fresh ? <>{user.name || user.email} can sign in now.</> : <>A new sign-in for {user.name || user.email}.</>}{" "}
        Give them this {label.toLowerCase()}: <strong>it isn't shown again.</strong>
      </p>
      <Field label={label} help={note}>
        <TextInput readOnly value={value} className="org-secret" onFocus={(e) => e.target.select()} />
      </Field>
      <div className="actions items-stretch justify-end">
        <button type="button" className="secondary" onClick={copy}>{copied ? "✓ Copied" : "Copy"}</button>
        <button type="button" onClick={onBack}>Done</button>
      </div>
    </div>
  );
}
