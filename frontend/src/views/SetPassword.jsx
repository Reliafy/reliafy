import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useAuth } from "../AuthProvider.jsx";
import LocalAuthCard, { AuthField } from "../components/LocalAuthCard.jsx";
import Loading from "../components/ui/Loading.jsx";
import { passwordLinkInfo, passwordProblem, submitPasswordLink } from "../localAuth.js";
import Callout from "../components/ui/Callout.jsx";

// Choosing a password from the one-time link an administrator handed out
// (/set-password?token=…). The link works once; afterwards you're signed in.
export default function SetPassword() {
  const { adoptSession } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const token = params.get("token") || "";
  const [info, setInfo] = useState(null);
  const [gone, setGone] = useState(null);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!token) { setGone("This link is incomplete. Copy the whole link your administrator sent."); return; }
    passwordLinkInfo(token).then(setInfo).catch((e) => setGone(e.message));
  }, [token]);

  if (gone) {
    return (
      <LocalAuthCard title="This link doesn't work" sub={gone}>
        <p className="login-toggle text-muted sm"><Link to="/login">Go to sign in</Link></p>
      </LocalAuthCard>
    );
  }
  if (!info) return <div className="auth-loading"><Loading inline /></div>;

  const onSubmit = async (e) => {
    e.preventDefault();
    const p = passwordProblem(password, confirm, info.email);
    if (p) { setError(p); return; }
    setBusy(true);
    setError(null);
    try {
      await adoptSession(await submitPasswordLink(token, password));
      navigate("/home");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <LocalAuthCard title="Choose your password" sub={`For ${info.email}. You'll be signed in straight after.`}>
      <form className="login-form stack gap-3" onSubmit={onSubmit}>
        <AuthField label="Password" type="password" value={password} required autoComplete="new-password"
          help="At least 10 characters." onChange={(e) => setPassword(e.target.value)} />
        <AuthField label="Password again" type="password" value={confirm} required autoComplete="new-password"
          onChange={(e) => setConfirm(e.target.value)} />
        {error && <Callout tone="danger" className="mt-0">{error}</Callout>}
        <button type="submit" className="local-auth-submit" disabled={busy}>
          {busy ? "Saving…" : "Save and sign in"}
        </button>
      </form>
    </LocalAuthCard>
  );
}
