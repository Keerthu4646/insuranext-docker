import { useState, type FormEvent } from "react";
import { api, session } from "../api/client";
import type { TokenPair } from "../api/types";
import { ErrorNote, Field } from "../components/ui";

export function AuthPage() {
  const [mode, setMode] = useState<"signin" | "register">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === "register") await api("/auth/register", { method: "POST", body: { email, password } });
      session.set(await api<TokenPair>("/auth/login", { method: "POST", body: { email, password } }));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth">
      <section className="auth-intro">
        <div className="auth-brand"><span className="brand-mark large" aria-hidden>IN</span><span>InsuraNext</span></div>
        <h1>Cover for health, cars and family, priced in front of you.</h1>
        <p>Get a quote in a couple of minutes, see exactly how the premium is worked out, and keep every policy document in one place.</p>
      </section>
      <form className="auth-form" onSubmit={submit}>
        <h2>{mode === "signin" ? "Sign in" : "Create your account"}</h2>
        <Field label="Email">
          <input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="Password" hint={mode === "register" ? "At least 10 characters with upper and lower case letters and a number." : undefined}>
          <input type="password" autoComplete={mode === "signin" ? "current-password" : "new-password"} required minLength={mode === "register" ? 10 : 1}
            value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        <ErrorNote error={error} />
        <button className="btn primary" disabled={busy}>{mode === "signin" ? "Sign in" : "Create account"}</button>
        <button type="button" className="btn link" onClick={() => { setMode(mode === "signin" ? "register" : "signin"); setError(null); }}>
          {mode === "signin" ? "New here? Create an account" : "Already have an account? Sign in"}
        </button>
      </form>
    </div>
  );
}
