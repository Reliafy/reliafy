import { useEffect, useState } from "react";
import Switch from "../components/ui/Switch.jsx";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../AuthProvider.jsx";
import { useAppConfig } from "../ConfigProvider.jsx";
import ApiAccessPanel from "../components/ApiAccessPanel.jsx";
import ConnectedAppsPanel from "../components/ConnectedAppsPanel.jsx";
import MaintenanceExport from "../components/MaintenanceExport.jsx";
import WebhooksPanel from "../components/WebhooksPanel.jsx";
import McpOnRequest from "../components/McpOnRequest.jsx";
import TeamInvites from "../components/TeamInvites.jsx";
import TimeZonePicker from "../components/TimeZonePicker.jsx";
import { RolesCard } from "../components/RolePicker.jsx";
import CurrencyPicker from "../components/CurrencyPicker.jsx";
import WorkOrdersSetting from "../components/WorkOrdersSetting.jsx";
import { WorkingDaysCard } from "../components/WorkingDays.jsx";
import { useRoles } from "../RolesProvider.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import { initials } from "../components/Sidebar.jsx";
import Button from "../components/ui/Button.jsx";
import Card, { CardHeader } from "../components/ui/Card.jsx";
import Chip from "../components/ui/Chip.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import {
  getBilling,
  restoreSamples,
  removeSamples,
  getEmailPreferences,
  setEmailPreferences,
} from "../api.js";
import { SELF_HOSTED } from "../firebase.js";
import Tabs from "../components/ui/Tabs.jsx";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import Loading from "../components/ui/Loading.jsx";
import { saveEditorPrefs, useEditorPrefs } from "../editorPrefs.js";
import { formatCount } from "../format.js";
import Callout from "../components/ui/Callout.jsx";
import { ProLink } from "../components/ui/ProPrompt.jsx";

const TABS = [
  { id: "general", label: "General" },
  { id: "api", label: "API access" },
  { id: "apps", label: "Connected apps" },
  { id: "webhooks", label: "Webhooks", needs: "maintenance" },
];

const PLAN_NAME = { free: "Free", agent: "Agent", pro: "Pro" };

// The plan at a glance: which plan, MCP calls against this period's
// allowance (or, while the MCP connector is off, how to ask for it), and the
// way up. Only where this deployment has plans.
function PlanCard() {
  const { mcp: mcpOn } = useAppConfig();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let alive = true;
    getBilling()
      .then((d) => alive && setData(d))
      .catch(() => alive && setError("Couldn't load your plan."));
    return () => {
      alive = false;
    };
  }, []);

  const plan = data?.plan || "free";
  const mcp = data?.mcp || {};
  const n = (v) => formatCount(v ?? 0);
  const quota = mcp.quota != null ? ` / ${n(mcp.quota)}` : "";
  return (
    <Card style={{ marginTop: "1rem" }}>
      <CardHeader
        title="Plan"
        actions={data && (
          <span className="chip-row">
            {data.admin && <Chip>Operator</Chip>}
            <Chip tone={plan === "free" ? "neutral" : "accent"}>{PLAN_NAME[plan] || plan}</Chip>
          </span>
        )}
      />
      {error ? (
        <p className="text-muted">{error}</p>
      ) : !data ? (
        <Loading />
      ) : (
        <>
          {mcpOn ? (
            <ul className="bill-usage">
              <li>
                <span>MCP calls {mcp.period === "day" ? "today" : "this month"}</span>
                <span className="bill-usage-n text-muted">{n(mcp.calls_used)}{quota}</span>
              </li>
            </ul>
          ) : (
            <McpOnRequest />
          )}
          <div className="row set-plan-acts">
            {plan !== "pro" && !data.admin && (
              <ProLink look="secondary" />
            )}
            <Link className="link quiet" to="/billing">Usage, limits and billing</Link>
          </div>
        </>
      )}
    </Card>
  );
}

// Product-update email opt-out. Optimistic: the checkbox flips immediately and
// reverts if the save fails. Hidden on self-hosted builds, which send no email.
function EmailPreferences() {
  const [updates, setUpdates] = useState(null); // null until loaded
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    getEmailPreferences()
      .then((p) => alive && setUpdates(!!p.updates))
      .catch(() => alive && setError("Couldn't load your email preferences."));
    return () => {
      alive = false;
    };
  }, []);

  const onToggle = async (next) => {
    const prev = updates;
    setUpdates(next);
    setError("");
    setSaving(true);
    try {
      const p = await setEmailPreferences({ updates: next });
      setUpdates(!!p.updates);
    } catch {
      setUpdates(prev);
      setError("Couldn't save that change — please try again.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card style={{ marginTop: "1rem" }}>
      <CardHeader title="Emails" />
      <Switch
        checked={!!updates}
        onChange={onToggle}
        disabled={updates === null || saving}
        label={<span>
          <b>Product update emails</b> — a short monthly note on what's new, and a couple of getting-started tips when you join.
        </span>}
      />
      <p className="text-muted mb-0">
        Emails you trigger yourself, like team invites and shares, aren't affected.
      </p>
      {error && <Callout tone="danger" className="mb-0">{error}</Callout>}
    </Card>
  );
}

// How the editors behave: the RBD builder saves each change by itself unless this is off
// (it's also in the builder's ⋯ menu). Optimistic, like the emails switch.
function EditingPreferences() {
  const { autosave } = useEditorPrefs();
  const [error, setError] = useState("");
  const onToggle = (next) => {
    setError("");
    saveEditorPrefs({ autosave: next }).catch(() => setError("Couldn't save that change. Try again in a moment."));
  };
  return (
    <Card style={{ marginTop: "1rem" }}>
      <CardHeader title="Editing" />
      <Switch
        checked={!!autosave}
        onChange={onToggle}
        label={<span>
          <b>Autosave diagrams</b> — an RBD you've saved keeps each change a moment after you make it. Undo (Ctrl+Z) takes a change back.
        </span>}
      />
      <p className="text-muted mb-0">
        Off: the builder shows Save and asks before you leave with changes not saved.
      </p>
      {error && <Callout tone="danger" className="mb-0">{error}</Callout>}
    </Card>
  );
}

// Account settings — profile, sample data, and the ingestion API. The single
// home for account-level details that aren't billing (which stays on /billing).
export default function SettingsPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const { user } = useAuth();
  const { billing } = useAppConfig();
  const { rolesOn, has } = useRoles();
  const { personalTimeZone, savePersonalTimeZone, personalCurrency, savePersonalCurrency } = useWorkspace();

  const initial = new URLSearchParams(location.search).get("tab");
  const [picked, setTab] = useState(TABS.some((t) => t.id === initial) ? initial : "general");
  const tabs = TABS.filter((t) => !t.needs || has[t.needs]);
  const tab = tabs.some((t) => t.id === picked) ? picked : "general";

  const [samplesBusy, setSamplesBusy] = useState("");
  const onRestore = async () => {
    setSamplesBusy("restore");
    try {
      await restoreSamples();
      window.location.reload();
    } finally {
      setSamplesBusy("");
    }
  };
  const confirm = useConfirm();
  const onRemoveAll = async () => {
    if (!(await confirm({ title: "Remove all sample data?", body: "The sample datasets, models, diagrams and studies leave your workspace. Your own work isn't touched, and Restore sample data brings them back any time.", confirmLabel: "Remove samples" }))) return;
    setSamplesBusy("remove");
    try {
      await removeSamples();
      window.location.reload();
    } finally {
      setSamplesBusy("");
    }
  };

  const selectTab = (id) => {
    setTab(id);
    navigate(id === "general" ? "/settings" : `/settings?tab=${id}`, { replace: true });
  };

  return (
    <div className="app">
      <PageHeader title="Settings" />

      <Tabs tabs={tabs} value={tab} onChange={selectTab} label="Settings sections" />

      {tab === "general" && (
        <div className="set-section">
          <Card>
            <CardHeader title="Profile" />
            <div className="set-profile cluster flex-nowrap gap-3">
              <span className="ava lg">{initials(user)}</span>
              <div>
                <div className="set-name">{user?.displayName || "—"}</div>
                <div className="text-muted">{user?.email || ""}</div>
              </div>
            </div>
          </Card>

          {/* What do you do: shapes the menu's order and what Home leads with.
              Only where the deployment turns the roles on. */}
          {rolesOn && <RolesCard style={{ marginTop: "1rem" }} />}

          <Card style={{ marginTop: "1rem" }}>
            <CardHeader
              title="Time zone"
              subtitle={<>Where your personal workspace is. Today, due dates and overdue follow its calendar; not set, they follow UTC. A team's is on its <Link to="/team">Team page</Link>.</>}
            />
            <TimeZonePicker value={personalTimeZone} onSave={savePersonalTimeZone} />
          </Card>

          <Card style={{ marginTop: "1rem" }}>
            <CardHeader
              title="Currency"
              subtitle={<>The symbol in front of costs in your personal workspace (replacement costs, the shutdown calendar, RBD costs, spares). It&apos;s only a label: nothing is converted. A team&apos;s is on its <Link to="/team">Team page</Link>.</>}
            />
            <CurrencyPicker value={personalCurrency} onSave={savePersonalCurrency} />
          </Card>

          <WorkOrdersSetting className="mt-4" />

          <WorkingDaysCard />

          <TeamInvites style={{ marginTop: "1rem" }} />

          {billing && <PlanCard />}

          <Card style={{ marginTop: "1rem" }}>
            <CardHeader
              title="Sample data"
              subtitle="A fresh workspace comes with sample datasets, models, RBDs and studies to explore. Hiding them only changes your view; restore them any time."
            />
            <div className="row gap-2">
              <Button variant="secondary" onClick={onRestore} disabled={!!samplesBusy}>
                {samplesBusy === "restore" ? "Restoring…" : "Restore sample data"}
              </Button>
              <Button variant="secondary" onClick={onRemoveAll} disabled={!!samplesBusy}>
                {samplesBusy === "remove" ? "Removing…" : "Remove all samples"}
              </Button>
            </div>
          </Card>

          {has.tree && <MaintenanceExport />}

          <EditingPreferences />

          {!SELF_HOSTED && <EmailPreferences />}
        </div>
      )}

      {tab === "api" && <ApiAccessPanel />}
      {tab === "apps" && <ConnectedAppsPanel />}
      {tab === "webhooks" && <WebhooksPanel />}
    </div>
  );
}
