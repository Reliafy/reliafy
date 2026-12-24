import { useCallback, useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { getBilling, buyCredits, subscribePro, billingPortal } from "../api.js";
import { ENTERPRISE_CONTACT, PRO_PRICE } from "../pricing.js";
import { useAppConfig } from "../ConfigProvider.jsx";
import { useRoles } from "../RolesProvider.jsx";
import McpOnRequest from "../components/McpOnRequest.jsx";
import Chip from "../components/ui/Chip.jsx";
import Card, { CardHeader } from "../components/ui/Card.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import ScrollCue from "../components/ui/ScrollCue.jsx";
import { CAPPED_KINDS, PRO_FEATURES, whenProEnds } from "../plan.js";
import LoadFailed from "../components/LoadFailed.jsx";
import Loading from "../components/ui/Loading.jsx";
import { formatCount } from "../format.js";
import Callout from "../components/ui/Callout.jsx";

// AI usage is denominated in "credits" — users never see a dollar balance.
// (Internally 1 credit == 1 cent; only pack purchase prices show as dollars.)
const credits = (cents) => formatCount(cents || 0);

// Capped artifact kinds, in display order: [label, key]. Keys match `caps` /
// `usage` in the GET /api/billing response (backend/services/billing.py
// usage_summary); the list itself is shared with the pricing copy (plan.js).
const ARTIFACTS = CAPPED_KINDS.map(([key, label]) => [label, key]);

export default function BillingPage() {
  const location = useLocation();
  const maintenance = !!useRoles()?.has?.maintenance;
  const { ai, reliability_agent: agentEnabled, mcp: mcpOn } = useAppConfig();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [working, setWorking] = useState("");

  const status = new URLSearchParams(location.search).get("status");

  const refresh = useCallback(() => {
    getBilling().then(setData).catch((e) => setError(e.message));
  }, []);
  useEffect(() => refresh(), [refresh]);

  // Stripe Checkout / portal: get a URL from the backend and redirect to it.
  const go = async (label, fn) => {
    setWorking(label);
    setError(null);
    try {
      const { url } = await fn();
      window.location.href = url;
    } catch (e) {
      setError(e.message);
      setWorking("");
    }
  };

  // Credits only buy AI use (the assistant, the Reliability Agent): without
  // either there's nothing to buy.
  const hasCredits = ai || agentEnabled;
  const title = hasCredits ? "Billing & credits" : "Billing";
  if (error && !data) {
    return (
      <div className="app">
        <PageHeader title={title} />
        <LoadFailed what="Couldn't load your billing." error={error} />
      </div>
    );
  }
  if (!data) {
    return <div className="app"><Loading card /></div>;
  }

  // free | pro — or agent: the retired Agent plan (MCP only), which existing
  // subscribers keep until they cancel. It isn't sold or compared any more.
  const plan = data.plan || "free";
  const isPro = plan === "pro";
  const isAgent = plan === "agent";
  const isAdmin = !!data.admin;
  const noCaps = isPro || isAdmin; // operators are exempt from caps too
  const caps = data.caps || {}; // the Free plan's caps
  const myCaps = data.plan_caps || caps; // the caps that apply to this user
  const usage = data.usage || {};
  const mcp = data.mcp || {};
  const num = (v) => formatCount(v ?? 0);

  // Free vs Pro comparison. Only non-Pro cloud users have something to
  // compare against: operators are exempt from caps, and self-hosted
  // installs (billing off) have no paid plans at all.
  const showCompare = !isPro && !isAdmin && !!data.billing_enabled;
  const proCredits = data.pro_monthly_credit_cents > 0 ? credits(data.pro_monthly_credit_cents) : null;
  const starterCredits = data.free_grant_cents > 0 ? credits(data.free_grant_cents) : null;
  const packsOnly = starterCredits ? `${starterCredits} starter credits, then buy packs` : "Buy credit packs";
  // Every value here reflects how the backend actually gates the feature:
  // caps from usage_summary, api_access_allowed (Pro only — the REST API; MCP
  // is unlimited on Pro, a small monthly allowance on Free), teams.py (create
  // is Pro only), and reliability_agent.py (Pro or any purchased credits;
  // simulations and other heavy compute are Pro only).
  const compareRows = [
    ...ARTIFACTS.map(([label, key]) => ({ label, free: caps[key] ?? "—", pro: "Unlimited", mono: true })),
    ai && {
      label: "AI assistant (metered)",
      free: packsOnly,
      pro: proCredits ? `${proCredits} credits included every month, plus packs` : "Buy credit packs",
    },
    agentEnabled && { label: "Reliability Agent", free: "With purchased credits", pro: "Included" },
    {
      label: "Availability simulation (repairable RBDs)",
      free: `${data.free_sims_per_day > 0 ? `${num(data.free_sims_per_day)} quick runs a day; full runs` : "Run"} on your own computer via Download as Python`,
      pro: "Full runs, here",
    },
    data.run_days && data.run_days.free !== data.run_days.pro && {
      label: "Simulation runs kept for", free: `${num(data.run_days.free)} days`, pro: `${num(data.run_days.pro)} days`,
    },
    ...PRO_FEATURES,
    // Only where Settings has its tab (SettingsPage.jsx).
    maintenance && { label: "Webhooks: work orders, alarms and proposed changes sent to your other systems", free: "—", pro: "Included" },
    {
      label: mcpOn ? "Use Reliafy from AI agents (MCP)" : "Use Reliafy from AI agents (MCP connector, on request)",
      free: data.mcp_free_monthly_calls > 0
        ? `${num(data.mcp_free_monthly_calls)} tool calls a month to try it (no fitting or fleets)`
        : "—",
      pro: "Unlimited",
    },
    { label: "Programmatic API & data ingestion", free: "—", pro: "Included, for your personal workspace" },
    { label: "Team workspaces", free: "Join teams (view-only)", pro: "Create teams and edit together" },
    { label: "Reports", free: "Make, share and print them", pro: "Issue them too: numbered, dated copies that never change" },
    { label: "Libraries", free: "Browse public libraries and copy from them", pro: "Make your own, share and publish them" },
  ].filter(Boolean);
  // Pro exists (pricing.js); it can only be bought where Stripe is set up.
  const noPayments = (
    <p className="text-muted">Payments aren't set up on this environment, so Pro can't be bought here.</p>
  );
  const planName = { free: "Free", agent: "Agent", pro: "Pro" }[plan] || "Free";
  const current = (p) => (plan === p ? <Chip tone="accent">Current</Chip> : null);

  return (
    <div className="app">
      <PageHeader title={title} />

      {status === "success" && <Card className="notice-ok">Payment received — your account will update momentarily.</Card>}
      {status === "cancel" && <Card>Checkout cancelled.</Card>}
      {error && <Callout tone="danger">{error}</Callout>}

      {showCompare && (
        <Card className="stack gap-3 bill-compare">
          <CardHeader
            title="Free vs Pro"
            actions={
              <span className="bill-compare-price">
                {PRO_PRICE.amount}<span className="bill-compare-per">{PRO_PRICE.per}</span>
              </span>
            }
          />
          <p className="m-0">
            What you save stays yours if you stop paying. <a href="#pro-ends">What stays, and what stops</a>
          </p>
          <ScrollCue className="bill-compare-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th scope="col" aria-label="Feature"></th>
                  <th scope="col">Free {current("free")}</th>
                  <th scope="col">Pro</th>
                </tr>
              </thead>
              <tbody>
                {compareRows.map((r) => (
                  <tr key={r.label}>
                    <th scope="row">{r.label}</th>
                    <td className={r.mono ? "bill-compare-n" : undefined}>{r.free}</td>
                    <td className="bill-compare-pro">{r.pro}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollCue>
          {data.pro_available ? (
            <div className="bill-compare-cta cluster gap-3">
              <button disabled={working === "pro"} onClick={() => go("pro", subscribePro)}>
                {working === "pro" ? "Redirecting…" : `${isAgent ? "Upgrade" : "Subscribe"} to Pro — ${PRO_PRICE.amount}/month`}
              </button>
              <span className="text-muted">
                {isAgent
                  ? "Upgrading moves your Agent subscription to Pro, prorated — no second subscription."
                  : "You'll be taken to Stripe Checkout to enter a card. Cancel anytime from this page."}
              </span>
            </div>
          ) : (
            noPayments
          )}
          <p className="text-muted">
            Rolling Reliafy out across a team or site? Enterprise adds dedicated support,
            proactive monitoring, full graph access and hosting in your region.{" "}
            <a href={ENTERPRISE_CONTACT}>Talk to us</a>.
          </p>
        </Card>
      )}

      <div className="bill-grid">
        {/* Plan */}
        <Card className="stack gap-3">
          <CardHeader
            title="Plan"
            actions={
              <span className="chip-row">
                {isAdmin && <Chip>Operator</Chip>}
                <Chip tone={plan === "free" ? "neutral" : "accent"}>{planName}</Chip>
              </span>
            }
          />
          {isAdmin && (
            <p className="text-muted">Operator account — plan limits and AI charges don't apply to you.</p>
          )}
          {isAgent && (
            <p className="text-muted">
              You're on the Agent plan (Reliafy from your AI agent over MCP). It's no longer offered, but yours
              continues until you cancel it.
            </p>
          )}
          <ul className="bill-usage">
            {ARTIFACTS.map(([label, key]) => (
              <li key={key}>
                <span>{label}</span>
                <span className="bill-usage-n text-muted">
                  {num(usage[key])} / {noCaps || myCaps[key] == null ? "Unlimited" : num(myCaps[key])}
                  {!noCaps && usage[key] > myCaps[key] ? ` (${num(usage[key] - myCaps[key])} over, all kept)` : ""}
                </span>
              </li>
            ))}
          </ul>
          <p className="text-muted">
            Usage shown is your personal workspace — team workspaces have
            unlimited saves.
          </p>
          {(isPro || isAgent) && (
            <button className="secondary" disabled={working === "portal"} onClick={() => go("portal", billingPortal)}>
              {working === "portal" ? "Opening…" : "Manage subscription"}
            </button>
          )}
          {isPro && ai && proCredits && (
            <p className="text-muted">Your plan includes {proCredits} AI credits each month.</p>
          )}
          {/* Free users on the cloud get the subscribe button under the
              comparison above; operators / self-host keep the plain one. */}
          {!isPro && !showCompare && (
            data.pro_available ? (
              <button disabled={working === "pro"} onClick={() => go("pro", subscribePro)}>
                {working === "pro" ? "Redirecting…" : "Upgrade to Pro"}
              </button>
            ) : (
              noPayments
            )
          )}
          {!isPro && !showCompare && !isAdmin && (
            <p className="text-muted">
              Pro lifts the free-tier limits on everything you save: datasets, models, RBDs, fault trees,
              predictions and more
              {ai && proCredits && ` — and includes ${proCredits} AI credits every month`}.
            </p>
          )}
        </Card>

        {/* Said before paying and while on Pro, not found out by opening each thing after it ends. */}
        {data.billing_enabled && !isAdmin && !isAgent && (
          <Card className="stack gap-3" id="pro-ends">
            <CardHeader title={isPro ? "If your Pro plan ends" : "If you take Pro and it ends"} />
            <ul className="stack gap-2 m-0">
              {whenProEnds(data).map((line) => <li key={line}>{line}</li>)}
            </ul>
          </Card>
        )}

        {/* MCP use against a quota: Free's monthly allowance or the
            grandfathered Agent plan's daily quota. Pro and operators have
            none. */}
        {data.billing_enabled && !isAdmin && plan === "free" && mcp.period === "month" && (
          <Card className="stack gap-3">
            <CardHeader title="Your AI agent (MCP)" />
            {mcpOn ? (
              <>
                <ul className="bill-usage">
                  <li>
                    <span>Tool calls this month</span>
                    <span className="bill-usage-n text-muted">{num(mcp.calls_used)} / {num(mcp.quota)}</span>
                  </li>
                </ul>
                <p className="text-muted">
                  Free includes {num(mcp.quota)} tool calls a month to try Reliafy from your AI agent
                  (everything except fitting, fleets and availability simulation); they reset on the 1st
                  (UTC). Pro removes the limit.
                </p>
              </>
            ) : (
              <McpOnRequest />
            )}
          </Card>
        )}
        {data.billing_enabled && isAgent && !isAdmin && mcp.daily_quota != null && (
          <Card className="stack gap-3">
            <CardHeader title="Your AI agent (MCP)" />
            <ul className="bill-usage">
              <li>
                <span>Tool calls today</span>
                <span className="bill-usage-n text-muted">{num(mcp.calls_today)} / {num(mcp.daily_quota)}</span>
              </li>
              <li>
                <span>Fitting</span>
                <span className="bill-usage-n text-muted">Locally with SurPyval</span>
              </li>
              <li>
                <span>Availability simulations</span>
                <span className="bill-usage-n text-muted">Locally via Download as Python</span>
              </li>
            </ul>
            <p className="text-muted">
              The daily limit resets at 00:00 UTC.{" "}
              {mcpOn && <>Connect Claude or another MCP client from the <a href="/api-docs/mcp">API docs</a>. </>}
              Pro removes the daily limit and fits in Reliafy.
            </p>
            {!mcpOn && <McpOnRequest />}
          </Card>
        )}

        {/* Credits: only where there's AI to spend them on. */}
        {hasCredits && (
          <Card className="stack gap-3">
            <CardHeader title="AI credits" actions={<span className="bill-balance">{credits(data.credit_cents)}<span className="bill-balance-unit">credits</span></span>} />
            <p className="text-muted">The assistant draws on your credit balance as you use it. Credits never expire.</p>
            <div className="cluster items-stretch">
              {(data.packs || []).map((p) => (
                <button
                  key={p.id}
                  className="bill-pack"
                  disabled={!data.stripe_enabled || working === p.id}
                  onClick={() => go(p.id, () => buyCredits(p.id))}
                >
                  <span className="bill-pack-price">{p.label}</span>
                  <span className="text-muted xs">{credits(p.grant_cents)} credits</span>
                </button>
              ))}
            </div>
          </Card>
        )}
      </div>
    </div>
  );
}
