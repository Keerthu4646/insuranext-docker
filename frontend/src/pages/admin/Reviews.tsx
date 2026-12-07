import { useState } from "react";
import { api } from "../../api/client";
import type { Review, ReviewDetail } from "../../api/types";
import { Empty, ErrorNote, Field, PageHeader, Stamp, useLoad } from "../../components/ui";
import { date, humanize, inr, PRODUCT_NAMES } from "../../lib/format";

function Detail({ id, onDecided }: { id: string; onDecided: () => void }) {
  const { data, error, reload } = useLoad(() => api<ReviewDetail>(`/admin/reviews/${id}`), [id]);
  const [note, setNote] = useState("");
  const [reason, setReason] = useState("");
  const [actionError, setActionError] = useState<unknown>(null);

  async function act(path: string, body: unknown, after: () => void) {
    setActionError(null);
    try { await api(`/admin/reviews/${id}/${path}`, { method: "POST", body }); after(); } catch (err) { setActionError(err); }
  }

  if (!data) return <ErrorNote error={error} />;
  const s = data.snapshot;
  const b = s.premium_breakdown;
  return (
    <section className="detail" aria-label="Application detail">
      <div className="record-head">
        <div>
          <h2>{PRODUCT_NAMES[data.product]} for {data.insured_name}</h2>
          <p className="muted">Submitted {date(data.submitted_at)}{data.assigned_to && `, assigned to ${data.assigned_to.slice(0, 8)}`}</p>
        </div>
        <Stamp status={data.status} />
      </div>
      <dl className="facts">
        <div><dt>Sum insured</dt><dd>{inr(data.sum_insured)}</dd></div>
        <div><dt>Premium per year</dt><dd>{inr(data.gross_annual_premium)}</dd></div>
        <div><dt>Term</dt><dd>{s.term_years} year{s.term_years > 1 ? "s" : ""}</dd></div>
        <div><dt>Insured born</dt><dd>{date(s.insured.date_of_birth)} (age {b.age})</dd></div>
      </dl>
      <p>Risk flags: {data.risk_flags.length ? data.risk_flags.map(humanize).join(", ") : "none declared"}
        {s.insured.pre_existing_conditions?.length ? `. Conditions: ${s.insured.pre_existing_conditions.join(", ")}` : ""}</p>
      <h3>Notes</h3>
      {data.notes.length === 0 && <p className="muted">No notes yet.</p>}
      <ul className="notes">{data.notes.map((n, i) => <li key={i}><time>{date(n.created_at)}</time> {n.note}</li>)}</ul>
      {data.status === "PENDING" && (
        <>
          <div className="inline-form">
            <input aria-label="Add a note" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Add a note for the file" />
            <button className="btn" disabled={note.trim().length < 2} onClick={() => act("notes", { note }, () => { setNote(""); reload(); })}>Add note</button>
            {!data.assigned_to && <button className="btn quiet" onClick={() => act("assign", {}, reload)}>Assign to me</button>}
          </div>
          <Field label="Decision reason" hint="Required to decline. The customer sees this.">
            <textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
          </Field>
          <div className="record-actions">
            <button className="btn primary" onClick={() => act("decision", { decision: "APPROVE", reason: reason || null }, onDecided)}>Approve</button>
            <button className="btn danger" onClick={() => act("decision", { decision: "REJECT", reason }, onDecided)}>Decline</button>
          </div>
        </>
      )}
      <ErrorNote error={actionError} />
    </section>
  );
}

export function ReviewsPage() {
  const [status, setStatus] = useState("PENDING");
  const [selected, setSelected] = useState<string | null>(null);
  const { data, error, reload } = useLoad(() => api<Review[]>(`/admin/reviews?status=${status}`), [status]);
  return (
    <>
      <PageHeader title="Review queue" lede="Applications waiting for an underwriting decision, oldest first.">
        <select aria-label="Show" value={status} onChange={(e) => { setStatus(e.target.value); setSelected(null); }}>
          <option value="PENDING">In review</option><option value="APPROVED">Approved</option><option value="REJECTED">Declined</option><option value="CANCELLED">Cancelled</option>
        </select>
      </PageHeader>
      <ErrorNote error={error} />
      {data?.length === 0 && <Empty><p>The queue is clear.</p></Empty>}
      <div className="split">
        <table className="table selectable">
          <thead><tr><th>Applicant</th><th>Product</th><th>Sum insured</th><th>Flags</th></tr></thead>
          <tbody>
            {data?.map((r) => (
              <tr key={r.policy_id} className={selected === r.policy_id ? "selected" : undefined} onClick={() => setSelected(r.policy_id)}
                tabIndex={0} onKeyDown={(e) => e.key === "Enter" && setSelected(r.policy_id)}>
                <td>{r.insured_name}<br /><small className="muted">{date(r.submitted_at)}</small></td>
                <td>{PRODUCT_NAMES[r.product]}</td><td>{inr(r.sum_insured)}</td><td>{r.risk_flags.map(humanize).join(", ") || "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {selected && <Detail id={selected} onDecided={() => { setSelected(null); reload(); }} />}
      </div>
    </>
  );
}
