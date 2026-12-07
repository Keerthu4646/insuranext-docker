import { useState, type FormEvent } from "react";
import { api } from "../../api/client";
import type { Role } from "../../api/types";
import { ErrorNote, Field, PageHeader, useLoad } from "../../components/ui";
import { date } from "../../lib/format";

interface User { id: string; email: string; roles: Role[]; is_active: boolean; created_at: string; last_login_at: string | null }

export function StaffPage() {
  const { data, error, reload } = useLoad(() => api<User[]>("/auth/users"));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<Role>("underwriter");
  const [actionError, setActionError] = useState<unknown>(null);

  async function create(e: FormEvent) {
    e.preventDefault();
    setActionError(null);
    try { await api("/auth/users", { method: "POST", body: { email, password, roles: [role] } }); setEmail(""); setPassword(""); reload(); } catch (err) { setActionError(err); }
  }
  async function toggle(u: User) {
    setActionError(null);
    try { await api(`/auth/users/${u.id}`, { method: "PATCH", body: { is_active: !u.is_active } }); reload(); } catch (err) { setActionError(err); }
  }

  return (
    <>
      <PageHeader title="Staff accounts" />
      <ErrorNote error={error ?? actionError} />
      <form className="form-grid" onSubmit={create}>
        <Field label="Email"><input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
        <Field label="Temporary password"><input type="password" required minLength={10} value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        <Field label="Role">
          <select value={role} onChange={(e) => setRole(e.target.value as Role)}><option value="underwriter">Underwriter</option><option value="admin">Admin</option></select>
        </Field>
        <div className="form-actions"><button className="btn primary">Create account</button></div>
      </form>
      <table className="table">
        <thead><tr><th>Email</th><th>Role</th><th>Last sign-in</th><th /></tr></thead>
        <tbody>
          {data?.filter((u) => !u.roles.includes("customer")).map((u) => (
            <tr key={u.id} className={u.is_active ? undefined : "disabled"}>
              <td>{u.email}</td><td>{u.roles.join(", ")}</td><td>{date(u.last_login_at)}</td>
              <td><button className="btn link" onClick={() => toggle(u)}>{u.is_active ? "Disable" : "Enable"}</button></td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
