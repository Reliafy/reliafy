import { useCallback, useEffect, useState } from "react";
import { listOAuthGrants, revokeOAuthGrant } from "../api.js";
import { relativeTime } from "../instrument.js";
import { useAppConfig } from "../ConfigProvider.jsx";
import McpOnRequest from "./McpOnRequest.jsx";
import { useCopyId } from "./CopyId.jsx";
import Button from "./ui/Button.jsx";
import Card, { CardHeader } from "./ui/Card.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import { useConfirm } from "./ConfirmProvider.jsx";
import Loading from "./ui/Loading.jsx";
import Callout from "./ui/Callout.jsx";
import { TextInput } from "./ui/Controls.jsx";
import LoadFailed from "./LoadFailed.jsx";
import EmptyState from "./ui/EmptyState.jsx";

// No app yet: how to connect Claude, with the MCP address to copy.
function ConnectClaude() {
  const origin = (typeof window !== "undefined" && window.location.origin) || "https://reliafy.com";
  const url = `${origin}/mcp`;
  const [copied, copy] = useCopyId(url);
  return (
    <EmptyState card={false} className="connect-how">
      <p className="connect-lead">Connect Claude: add this address as a connector.</p>
      <div className="pl-link-url">
        <TextInput readOnly value={url} aria-label="MCP address" onFocus={(e) => e.target.select()} />
        <button type="button" onClick={copy}>{copied ? "Copied ✓" : "Copy"}</button>
      </div>
      <ol className="connect-steps text-muted sm">
        <li>In Claude, open Customize → Connectors → Add custom connector.</li>
        <li>Paste the address above and add it.</li>
        <li>Sign in to Reliafy when asked and approve. The app then shows here.</li>
      </ol>
    </EmptyState>
  );
}

// Settings > Connected apps: the OAuth grants a user has approved (Claude on
// the web/desktop/mobile, Claude Code, other MCP clients), each revocable.
// Revoking kills the app's access and refresh tokens immediately; it has to
// be approved again to reconnect.
export default function ConnectedAppsPanel() {
  const [grants, setGrants] = useState(null);
  const [error, setError] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [busy, setBusy] = useState("");
  const { mcp } = useAppConfig();

  const refresh = useCallback(() => {
    setLoadError(null);
    listOAuthGrants()
      .then((d) => setGrants(d.grants))
      .catch((e) => setLoadError(e.message));
  }, []);
  useEffect(() => refresh(), [refresh]);

  const confirm = useConfirm();
  const onRevoke = async (g) => {
    if (!(await confirm({ title: "Disconnect this app?", body: `“${g.client_name}” loses access to your Reliafy account straight away. You can connect it again later.`, confirmLabel: "Disconnect app" }))) return;
    setBusy(g.id);
    setError(null);
    try {
      await revokeOAuthGrant(g.id);
      refresh();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy("");
    }
  };

  return (
    <div className="set-section">
      <p className="text-muted mt-0">
        Apps you've allowed to use Reliafy on your behalf, such as Claude. They work with
        your account's access; disconnect one to cut it off straight away.
      </p>

      <Card>
        <CardHeader title="Connected apps" />
        {error && <Callout tone="danger" className="mt-0">{error}</Callout>}
        {!mcp && grants?.length > 0 && <McpOnRequest />}
        {grants === null && loadError ? (
          <LoadFailed what="Couldn't list your connected apps." error={loadError} onRetry={refresh} className="mt-0" />
        ) : grants === null ? (
          <Loading />
        ) : grants.length === 0 ? (
          mcp ? <ConnectClaude /> : <McpOnRequest />
        ) : (
          <ScrollCue className="usage-table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>App</th>
                  <th style={{ width: 150 }}>Connected</th>
                  <th style={{ width: 150 }}>Last used</th>
                  <th style={{ width: 110 }} />
                </tr>
              </thead>
              <tbody>
                {grants.map((g) => (
                  <tr key={g.id} className="is-clickable">
                    <td>
                      {g.client_name}
                      {g.client_host && <span className="text-muted"> · {g.client_host}</span>}
                    </td>
                    <td className="text-muted sm">{relativeTime(g.created_at)}</td>
                    <td className="text-muted sm">{g.last_used_at ? relativeTime(g.last_used_at) : "never"}</td>
                    <td className="lib-actions">
                      <Button variant="ghost" size="sm" disabled={busy === g.id} onClick={() => onRevoke(g)}>
                        {busy === g.id ? "Disconnecting…" : "Disconnect"}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollCue>
        )}
      </Card>
    </div>
  );
}
