import { useEffect, useState } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { useAuth } from "../AuthProvider.jsx";
import LocalAuthCard, { AuthField } from "../components/LocalAuthCard.jsx";
import Loading from "../components/ui/Loading.jsx";
import { localChangePassword, localStatus, passwordProblem } from "../localAuth.js";
import Callout from "../components/ui/Callout.jsx";

// Sign-in for local accounts (a self-hosted organisation). Three screens:
// the one-time set-up of the first administrator (while there are no
// accounts), sign in, and choosing a new password after a temporary one.
export default function LocalLogin() {
  const { user, loading, signIn, setUp, adoptSession } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const nextParam = params.get("next") || "";
  const destination =
    nextParam.startsWith("/") && !nextParam.startsWith("//") && !nextParam.includes("\\") ? nextParam : "/home";
  const [status, setStatus] = useState(null);
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [current, setCurrent] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    localStatus().then(setStatus).catch(() => setStatus({ setup_needed: false }));
  }, []);

  if (loading || status === null) return <div className="auth-loading"><Loading inline /></div>;
  const mode = user?.mustChangePassword ? "change" : user ? "done" : status.setup_needed ? "setup" : "signin";
  if (mode === "done") return <Navigate to={destination} replace />;

  const run = (fn) => async (e) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await fn();
    } catch (err) {
      setError(err?.message || "Something went wrong. Try again.");
    } finally {
      setBusy(false);
    }
  };

  if (mode === "change") {
    const problem = password ? passwordProblem(password, confirm, user.email) : "";
    return (
      <LocalAuthCard title="Choose your password"
        sub="You signed in with a temporary password. Choose your own to carry on.">
        <form className="login-form stack gap-3" onSubmit={run(async () => {
          const p = passwordProblem(password, confirm, user.email);
          if (p) throw new Error(p);
          await adoptSession(await localChangePassword(current, password));
          navigate(destination);
        })}>
          <AuthField label="Temporary password" type="password" value={current} required
            autoComplete="current-password" onChange={(e) => setCurrent(e.target.value)} />
          <AuthField label="New password" type="password" value={password} required autoComplete="new-password"
            help="At least 10 characters." onChange={(e) => setPassword(e.target.value)} />
          <AuthField label="New password again" type="password" value={confirm} required autoComplete="new-password"
            onChange={(e) => setConfirm(e.target.value)} />
          {(error || (confirm && problem)) && <Callout tone="danger" className="mt-0">{error || problem}</Callout>}
          <button type="submit" className="local-auth-submit" disabled={busy}>
            {busy ? "Saving…" : "Save and continue"}
          </button>
        </form>
      </LocalAuthCard>
    );
  }

  if (mode === "setup") {
    return (
      <LocalAuthCard title="Set up Reliafy"
        sub={`Create the first administrator for ${status.organisation || "your organisation"}. You'll add everyone else from the Organisation page.`}>
        <form className="login-form stack gap-3" onSubmit={run(async () => {
          const p = passwordProblem(password, confirm, email);
          if (p) throw new Error(p);
          await setUp(email, name, password);
          navigate("/organisation");
        })}>
          <AuthField label="Your name" value={name} autoComplete="name" onChange={(e) => setName(e.target.value)} />
          <AuthField label="Email" type="email" value={email} required autoComplete="email"
            onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" />
          <AuthField label="Password" type="password" value={password} required autoComplete="new-password"
            help="At least 10 characters." onChange={(e) => setPassword(e.target.value)} />
          <AuthField label="Password again" type="password" value={confirm} required autoComplete="new-password"
            onChange={(e) => setConfirm(e.target.value)} />
          {error && <Callout tone="danger" className="mt-0">{error}</Callout>}
          <button type="submit" className="local-auth-submit" disabled={busy}>
            {busy ? "Setting up…" : "Create administrator"}
          </button>
        </form>
      </LocalAuthCard>
    );
  }

  return (
    <LocalAuthCard title="Sign in" sub={status.organisation ? `${status.organisation} on Reliafy` : undefined}
      foot="Forgotten your password, or need an account? Ask your administrator.">
      <form className="login-form stack gap-3" onSubmit={run(async () => {
        const u = await signIn(email, password);
        if (!u?.mustChangePassword) navigate(destination);
      })}>
        <AuthField label="Email" type="email" value={email} required autoComplete="email"
          onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" />
        <AuthField label="Password" type="password" value={password} required autoComplete="current-password"
          onChange={(e) => setPassword(e.target.value)} />
        {error && <Callout tone="danger" className="mt-0">{error}</Callout>}
        <button type="submit" className="local-auth-submit" disabled={busy}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </LocalAuthCard>
  );
}
