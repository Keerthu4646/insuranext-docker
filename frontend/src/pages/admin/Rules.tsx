import { useState } from "react";
import { api } from "../../api/client";
import type { RuleSet } from "../../api/types";
import { ErrorNote, PageHeader, Stamp, useLoad } from "../../components/ui";
import { date } from "../../lib/format";

export function RulesPage() {
  const { data, error, reload } = useLoad(() => api<RuleSet[]>("/premium/rule-sets"));
  const [draft, setDraft] = useState("");
  const [notes, setNotes] = useState("");
  const [actionError, setActionError] = useState<unknown>(null);
  const [parseError, setParseError] = useState<string | null>(null);

  function startFrom(rs: RuleSet) {
    setDraft(JSON.stringify(rs.config, null, 2));
    setNotes("");
  }

  async function saveDraft() {
    setActionError(null); setParseError(null);
    let config: unknown;
    try { config = JSON.parse(draft); } catch { setParseError("The rules aren't valid JSON. Check for a missing comma or quote."); return; }
    try { await api("/premium/rule-sets", { method: "POST", body: { config, notes: notes || null } }); setDraft(""); reload(); } catch (err) { setActionError(err); }
  }

  async function activate(v: number) {
    setActionError(null);
    try { await api(`/premium/rule-sets/${v}/activate`, { method: "POST" }); reload(); } catch (err) { setActionError(err); }
  }

  return (
    <>
      <PageHeader title="Premium rules" lede="Changes go live as a new version. Another admin has to activate the version you create." />
      <ErrorNote error={error ?? actionError} />
      <table className="table">
        <thead><tr><th>Version</th><th>Status</th><th>Notes</th><th>Created</th><th /></tr></thead>
        <tbody>
          {data?.map((rs) => (
            <tr key={rs.version}>
              <td>v{rs.version}</td><td><Stamp status={rs.status} /></td><td>{rs.notes}</td><td>{date(rs.created_at)}</td>
              <td className="actions">
                <button className="btn link" onClick={() => startFrom(rs)}>Copy to new draft</button>
                {rs.status === "DRAFT" && <button className="btn primary" onClick={() => activate(rs.version)}>Activate</button>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {draft && (
        <section className="editor">
          <h2>New draft</h2>
          <textarea aria-label="Rule set JSON" spellCheck={false} rows={22} value={draft} onChange={(e) => setDraft(e.target.value)} />
          <input aria-label="What changed" placeholder="What changed and why" value={notes} onChange={(e) => setNotes(e.target.value)} />
          {parseError && <p className="note note-error" role="alert">{parseError}</p>}
          <div className="record-actions">
            <button className="btn primary" onClick={saveDraft}>Save draft</button>
            <button className="btn quiet" onClick={() => setDraft("")}>Discard</button>
          </div>
        </section>
      )}
    </>
  );
}
