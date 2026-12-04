import Logo from "./Logo.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import "./LocalAuthCard.css";

// The card every local-accounts screen sits in (sign in, first set-up, choose
// a password): the same frame as the cloud sign-in page.
export default function LocalAuthCard({ title, sub, children, foot }) {
  return (
    <div className="login-wrap">
      <div className="login-card">
        <div className="login-brand cluster flex-nowrap gap-3">
          <Logo size={34} />
          <span className="brand-name">Reliafy</span>
        </div>
        <h1 className="login-h1">{title}</h1>
        {sub && <p className="login-sub text-muted">{sub}</p>}
        {children}
        {foot && <p className="login-legal text-muted xs">{foot}</p>}
      </div>
    </div>
  );
}

// One labelled input in a local-accounts form: the shared Field (label above, help under it,
// wired by aria-describedby). Every input prop (type, autoComplete, required, autoFocus…) goes
// on the box unchanged, so password managers and the form's submit behave as before.
export function AuthField({ label, help, ...input }) {
  return (
    <Field label={label} help={help || null}>
      <TextInput {...input} />
    </Field>
  );
}
