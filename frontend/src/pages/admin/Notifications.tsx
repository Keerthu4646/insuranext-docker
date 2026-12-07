import { useState, type FormEvent } from "react";
import { api } from "../../api/client";
import type { Template } from "../../api/types";
import { ErrorNote, Field, PageHeader, useLoad } from "../../components/ui";
import { humanize } from "../../lib/format";

export function NotificationsPage() {
  const { data, error, reload } = useLoad(() => api<Template[]>("/notifications/templates"));
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [sent, setSent] = useState<string | null>(null);
  const [actionError, setActionError] = useState<unknown>(null);
  const [editing, setEditing] = useState<Template | null>(null);

  async function broadcast(e: FormEvent) {
    e.preventDefault();
    setActionError(null); setSent(null);
    try {
      const r = await api<{ recipients: number }>("/notifications/send", { method: "POST", body: { audience: "ALL", channels: ["IN_APP"], subject, body } });
      setSent(`Sent to ${r.recipients} customers.`); setSubject(""); setBody("");
    } catch (err) { setActionError(err); }
  }

  async function saveTemplate(e: FormEvent) {
    e.preventDefault();
    if (!editing) return;
    setActionError(null);
    try {
      await api(`/notifications/templates/${editing.key}`, { method: "PUT", body: { subject: editing.subject, body: editing.body, channels: editing.channels, is_active: editing.is_active } });
      setEditing(null); reload();
    } catch (err) { setActionError(err); }
  }

  return (
    <>
      <PageHeader title="Notifications" />
      <ErrorNote error={error ?? actionError} />
      <form className="form-grid" onSubmit={broadcast}>
        <h2 className="span">Message all customers</h2>
        <Field label="Subject"><input required minLength={3} value={subject} onChange={(e) => setSubject(e.target.value)} /></Field>
        <Field label="Message"><textarea required minLength={3} rows={3} value={body} onChange={(e) => setBody(e.target.value)} /></Field>
        <div className="form-actions">
          {sent && <p className="note note-ok" role="status">{sent}</p>}
          <button className="btn primary">Send to all customers</button>
        </div>
      </form>
      <h2>Automatic messages</h2>
      <p className="muted">Sent when something happens to a policy or payment. Use $full_name, $policy_number, $amount and similar placeholders.</p>
      <table className="table">
        <thead><tr><th>When</th><th>Subject</th><th>Channels</th><th /></tr></thead>
        <tbody>
          {data?.map((t) => (
            <tr key={t.key}>
              <td>{humanize(t.key)}</td><td>{t.subject}</td><td>{t.channels.map((c) => c.replace("_", "-").toLowerCase()).join(", ")}</td>
              <td><button className="btn link" onClick={() => setEditing(t)}>Edit</button></td>
            </tr>
          ))}
        </tbody>
      </table>
      {editing && (
        <form className="editor" onSubmit={saveTemplate}>
          <h2>{humanize(editing.key)}</h2>
          <Field label="Subject"><input value={editing.subject} onChange={(e) => setEditing({ ...editing, subject: e.target.value })} /></Field>
          <Field label="Message"><textarea rows={4} value={editing.body} onChange={(e) => setEditing({ ...editing, body: e.target.value })} /></Field>
          <label className="check"><input type="checkbox" checked={editing.is_active} onChange={(e) => setEditing({ ...editing, is_active: e.target.checked })} /> Send this message</label>
          <div className="record-actions"><button className="btn primary">Save message</button><button type="button" className="btn quiet" onClick={() => setEditing(null)}>Cancel</button></div>
        </form>
      )}
    </>
  );
}
