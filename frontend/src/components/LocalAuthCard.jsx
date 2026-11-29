import { useId } from "react";
import Logo from "./Logo.jsx";
import "./LocalAuthCard.css";

// The card every local-accounts screen sits in (sign in, first set-up, choose
// a password): the same frame as the cloud sign-in page.
export default function LocalAuthCard({ title, sub, children, foot }) {
  return (
    <div className="login-wrap">
      <div className="login-card">
        <div className="login-brand">
          <Logo size={34} />
          <span className="brand-name">Reliafy</span>
        </div>
        <h1 className="login-h1">{title}</h1>
        {sub && <p className="login-sub">{sub}</p>}
        {children}
        {foot && <p className="login-legal">{foot}</p>}
      </div>
    </div>
  );
}

// One labelled input in a local-accounts form.
export function AuthField({ label, help, ...input }) {
  const id = useId();
  return (
    <div className="local-auth-field">
      <label className="login-field">
        <span>{label}</span>
        <input {...input} aria-describedby={help ? id : undefined} />
      </label>
      {help && <span id={id} className="local-auth-help">{help}</span>}
    </div>
  );
}
