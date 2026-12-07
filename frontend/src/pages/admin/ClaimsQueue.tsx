import { guardrailNotes } from "../../lib/guardrails";
import { Fragment, useState } from "react";
import { api, session } from "../../api/client";
import type { AiAssessment, Claim, ClaimStats } from "../../api/types";
import { DocumentViewer } from "../../components/DocumentViewer";
import { Empty, ErrorNote, Field, PageHeader, Stamp, useLoad } from "../../components/ui";
import { AI_LABELS, claimTypeLabel, OPEN_STATUSES, TIMELINE_LABELS } from "../../lib/claims";
import { date, inr, PRODUCT_NAMES, STATUS_LABELS } from "../../lib/format";

type Open = (documentId: string, sectionId?: string) => void;

function Cited({ text, ai, onOpen }: { text: string; ai: AiAssessment; onOpen: Open }) {
  return (
    <>
      {text.split(/(\[\d{1,2}\])/g).map((part, i) => {
        const m = /^\[(\d{1,2})\]$/.exec(part);
        const c = m && ai.citations.find((x) => x.n === Number(m[1]));
        return c ? (
          <button key={i} className="cite" title={`${c.title}, ${c.section_title}`} onClick={() => onOpen(c.document_id, c.section_id)}>{c.n}</button>
        ) : <Fragment key={i}>{part}</Fragment>;
      })}
    </>
  );
}

function AiCheck({ ai, onOpen }: { ai: AiAssessment | null; onOpen: Open }) {
  if (!ai) return <p className="muted ai-pending">AI claim check is running. It appears here in a few seconds; refresh to see it.</p>;
  return (
    <section className={`ai-check ai-${ai.recommendation.toLowerCase()}`} aria-label="AI claim check">
      <div className="ai-head">
        <h3>AI claim check</h3>
        <span className="ai-verdict">{AI_LABELS[ai.recommendation]}</span>
      </div>
      <p className="ai-summary"><Cited text={ai.summary} ai={ai} onOpen={onOpen} /></p>
      {ai.reasons.length > 0 && <ul>{ai.reasons.map((r, i) => <li key={i}><Cited text={r} ai={ai} onOpen={onOpen} /></li>)}</ul>}
      <div className="two-col">
        {ai.missing_documents.length > 0 && (
          <div><h4>Documents to collect</h4><ul>{ai.missing_documents.map((d) => <li key={d}>{d}</li>)}</ul></div>
        )}
        {ai.questions && ai.questions.length > 0 && (
          <div><h4>Questions for the customer</h4><ul>{ai.questions.map((q) => <li key={q}>{q}</li>)}</ul></div>
        )}
      </div>
      {ai.citations.length > 0 && (
        <ol className="sources" aria-label="Sources">
          {ai.citations.map((c) => (
            <li key={c.n} value={c.n}><button className="btn link" onClick={() => onOpen(c.document_id, c.section_id)}>{c.title}, {c.section_title}</button></li>
          ))}
        </ol>
      )}
      {guardrailNotes(ai.guardrails).length > 0 && (
        <ul className="guardrail-notes" aria-label="Safety checks">{guardrailNotes(ai.guardrails).map((n) => <li key={n}>{n}</li>)}</ul>
      )}
      <p className="muted small">
        {ai.status === "ai"
          ? `Written by ${ai.model ?? "the AI model"} (Azure AI Foundry) from the customer's policy documents only. Advisory: the decision is yours.`
          : "No AI model answer: the policy wording to check and the documents to collect are listed instead."}
      </p>
    </section>
  );
}

function Detail({ id, onChanged }: { id: string; onChanged: () => void }) {
  const { data: c, error, reload } = useLoad(() => api<Claim>(`/claims/${id}`), [id]);
  const isAdmin = session.roles.includes("admin");
  const [message, setMessage] = useState("");
  const [note, setNote] = useState("");
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [actionError, setActionError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [doc, setDoc] = useState<{ id: string; section?: string } | null>(null);

  async function act(path: string, body: Record<string, unknown>) {
    if (!c) return;
    setBusy(true); setActionError(null);
    try {
      await api(`/claims/${c.id}/${path}`, { method: "POST", body: { ...body, version: c.row_version } });
      setMessage(""); setNote(""); setReason(""); setAmount("");
      reload(); onChanged();
    } catch (err) { setActionError(err); } finally { setBusy(false); }
  }

  if (!c) return <ErrorNote error={error} />;
  const decidable = c.status === "SUBMITTED" || c.status === "IN_REVIEW";
  const suggested = c.recommended_amount ?? c.amount_claimed;
  return (
    <section className="detail claim-detail" aria-label="Claim detail">
      <div className="record-head">
        <div>
          <h2>{claimTypeLabel(c.claim_type)}, {inr(c.amount_claimed)}</h2>
          <p className="muted">{c.claim_number}, {PRODUCT_NAMES[c.product]} {c.policy_number}, insured {c.insured_name ?? "n/a"}</p>
        </div>
        <Stamp status={c.status} />
      </div>
      <dl className="facts">
        <div><dt>Incident date</dt><dd>{date(c.incident_date)}</dd></div>
        <div><dt>Sum insured</dt><dd>{inr(c.sum_insured)}</dd></div>
        <div><dt>Filed</dt><dd>{date(c.created_at)}</dd></div>
        {c.approved_amount && <div><dt>Approved</dt><dd className="ok">{inr(c.approved_amount)}</dd></div>}
      </dl>
      <blockquote className="claim-desc">{c.description}</blockquote>

      <h3>Policy checks</h3>
      <ul className="checks">
        {c.checks?.map((k) => (
          <li key={k.code} className={`check-${k.result.toLowerCase()}`}>
            <span className="check-mark">{k.result === "PASS" ? "Pass" : k.result === "WARN" ? "Check" : "Fail"}</span> {k.message}
            {k.rule && <span className="rule-ref"> ({k.rule})</span>}
          </li>
        ))}
      </ul>

      <AiCheck ai={c.ai_assessment} onOpen={(docId, section) => setDoc({ id: docId, section })} />

      {c.recommendation && (
        <p className={`note ${c.recommendation === "APPROVE" ? "note-ok" : "note-error"}`}>
          Recommended {c.recommendation === "APPROVE" ? `for approval at ${inr(c.recommended_amount)}` : "for rejection"}: {c.recommendation_note}
        </p>
      )}
      {c.decision_reason && <p className="note">Decision reason: {c.decision_reason}</p>}

      {decidable && (
        <div className="claim-actions">
          <h3>Ask the customer</h3>
          <div className="inline-form">
            <input aria-label="Message to the customer" value={message} placeholder="For example: please upload the discharge summary" onChange={(e) => setMessage(e.target.value)} />
            <button className="btn" disabled={busy || message.trim().length < 5} onClick={() => act("request-info", { message })}>Request information</button>
          </div>

          <h3>{isAdmin ? "Recommendation and final decision" : "Your recommendation"}</h3>
          <div className="form-grid">
            <Field label="Amount to approve (INR)" hint={`Claimed ${inr(c.amount_claimed)}; leave empty to use ${inr(suggested)}`}>
              <input inputMode="decimal" value={amount} placeholder={suggested} onChange={(e) => setAmount(e.target.value.trim())} />
            </Field>
          </div>
          {!isAdmin && (
            <>
              <Field label="Note for the admin" hint="Internal: the customer does not see it.">
                <textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
              </Field>
              <div className="record-actions">
                <button className="btn primary" disabled={busy || note.trim().length < 5} onClick={() => act("recommend", { recommendation: "APPROVE", amount: amount || null, note })}>Recommend approval</button>
                <button className="btn danger" disabled={busy || note.trim().length < 5} onClick={() => act("recommend", { recommendation: "REJECT", note })}>Recommend rejection</button>
              </div>
              <p className="muted small">Only an admin can approve or reject a claim.</p>
            </>
          )}
          {isAdmin && (
            <>
              <Field label="Decision reason" hint="The customer sees this in the decision letter.">
                <textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
              </Field>
              <div className="record-actions">
                <button className="btn primary" disabled={busy || reason.trim().length < 5} onClick={() => act("decide", { decision: "APPROVE", approved_amount: amount || null, reason })}>
                  Approve claim
                </button>
                <button className="btn danger" disabled={busy || reason.trim().length < 5} onClick={() => act("decide", { decision: "REJECT", reason })}>Reject claim</button>
              </div>
            </>
          )}
        </div>
      )}
      <ErrorNote error={actionError} />

      <details className="claim-history">
        <summary>Timeline</summary>
        <ol className="timeline">
          {c.timeline.map((t, i) => (
            <li key={i}>
              <time>{date(t.at)}</time> <strong>{TIMELINE_LABELS[t.action] ?? t.action}</strong> by {t.actor_role}{t.internal ? " (internal)" : ""}{t.note ? `: ${t.note}` : ""}
            </li>
          ))}
        </ol>
      </details>
      {doc && <DocumentViewer id={doc.id} sectionId={doc.section} onClose={() => setDoc(null)} />}
    </section>
  );
}

const FILTERS: Record<string, (c: Claim) => boolean> = {
  open: (c) => OPEN_STATUSES.includes(c.status),
  APPROVED: (c) => c.status === "APPROVED",
  REJECTED: (c) => c.status === "REJECTED",
  WITHDRAWN: (c) => c.status === "WITHDRAWN",
  all: () => true,
};

export function ClaimsQueuePage() {
  const [filter, setFilter] = useState("open");
  const [selected, setSelected] = useState<string | null>(null);
  const { data, error, reload } = useLoad(() => api<Claim[]>("/claims?limit=300"));
  const stats = useLoad(() => api<ClaimStats>("/claims/stats"));
  const rows = data?.filter(FILTERS[filter]);
  const refresh = () => { reload(); stats.reload(); };

  return (
    <>
      <PageHeader title="Claims" lede="Check each claim against the policy, then approve or reject it. Admins make the final decision.">
        <select aria-label="Show" value={filter} onChange={(e) => { setFilter(e.target.value); setSelected(null); }}>
          <option value="open">Open</option><option value="APPROVED">Approved</option><option value="REJECTED">Rejected</option>
          <option value="WITHDRAWN">Withdrawn</option><option value="all">All claims</option>
        </select>
      </PageHeader>
      {stats.data && (
        <dl className="facts wide">
          <div><dt>Open claims</dt><dd>{stats.data.open_claims}</dd></div>
          <div><dt>Waiting for a decision</dt><dd>{stats.data.awaiting_decision}</dd></div>
          <div><dt>Open amount claimed</dt><dd>{inr(stats.data.amount_claimed_open)}</dd></div>
          <div><dt>Approved so far</dt><dd>{inr(stats.data.amount_approved)}</dd></div>
          <div><dt>Approval rate</dt><dd>{stats.data.approval_rate === null ? "–" : `${Math.round(stats.data.approval_rate * 100)}%`}</dd></div>
        </dl>
      )}
      <ErrorNote error={error} />
      {rows?.length === 0 && <Empty><p>No claims here.</p></Empty>}
      <div className="split claims-split">
        <table className="table selectable">
          <thead><tr><th>Claim</th><th>Amount</th><th>AI check</th><th>Status</th></tr></thead>
          <tbody>
            {rows?.map((c) => (
              <tr key={c.id} className={selected === c.id ? "selected" : undefined} onClick={() => setSelected(c.id)}
                tabIndex={0} onKeyDown={(e) => e.key === "Enter" && setSelected(c.id)}>
                <td>{c.claim_number}<br /><small className="muted">{claimTypeLabel(c.claim_type)}, {c.insured_name ?? c.policy_number}, {date(c.created_at)}</small></td>
                <td className="num">{inr(c.amount_claimed)}</td>
                <td>{c.ai_assessment ? AI_LABELS[c.ai_assessment.recommendation] : "Pending"}</td>
                <td className="status-cell">{STATUS_LABELS[c.status] ?? c.status}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {selected && <Detail id={selected} onChanged={refresh} />}
      </div>
    </>
  );
}
