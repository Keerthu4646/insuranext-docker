import { useState, type FormEvent } from "react";
import { api, newIdempotencyKey } from "../api/client";
import type { Payment, Policy } from "../api/types";
import { Empty, ErrorNote, Field, PageHeader, Stamp, useLoad } from "../components/ui";
import { date, inr, PRODUCT_NAMES } from "../lib/format";

function PayForm({ policy, onDone }: { policy: Policy; onDone: () => void }) {
  const [method, setMethod] = useState<"UPI" | "CARD">("UPI");
  const [instrument, setInstrument] = useState("");
  const [key] = useState(newIdempotencyKey); // one key per attempt: retries can't double-charge
  const [result, setResult] = useState<Payment | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function pay(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      const body = method === "UPI" ? { policy_id: policy.id, method, upi_vpa: instrument } : { policy_id: policy.id, method, card_token: instrument };
      const p = await api<Payment>("/payments", { method: "POST", body, headers: { "Idempotency-Key": key } });
      setResult(p);
      if (p.status === "SUCCEEDED") setTimeout(onDone, 1500);
    } catch (err) { setError(err); } finally { setBusy(false); }
  }

  if (result?.status === "SUCCEEDED") return <p className="note note-ok" role="status">Paid {inr(result.amount)}. Your policy will update in a moment.</p>;
  return (
    <form className="pay" onSubmit={pay}>
      <Field label="Pay with">
        <select value={method} onChange={(e) => { setMethod(e.target.value as "UPI" | "CARD"); setInstrument(""); }}>
          <option value="UPI">UPI</option><option value="CARD">Saved card</option>
        </select>
      </Field>
      <Field label={method === "UPI" ? "UPI ID" : "Card token"} hint={method === "CARD" ? "From the payment provider's secure card form. We never see card numbers." : undefined}>
        <input required value={instrument} placeholder={method === "UPI" ? "name@bank" : "tok_…"} onChange={(e) => setInstrument(e.target.value.trim())} />
      </Field>
      <button className="btn primary" disabled={busy}>Pay {inr(policy.installment_amount)}</button>
      {result?.status === "FAILED" && <p className="note note-error" role="alert">Payment failed: {result.failure_reason}. Try another method.</p>}
      <ErrorNote error={error} />
    </form>
  );
}

function PolicyRecord({ p, reload }: { p: Policy; reload: () => void }) {
  const [paying, setPaying] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const payable = p.status === "APPROVED" || (p.status === "ACTIVE" && p.paid_until !== p.end_date);

  async function withdraw() {
    setError(null);
    try { await api(`/policies/${p.id}/cancel`, { method: "POST", body: { reason: "Withdrawn by customer" } }); reload(); } catch (err) { setError(err); }
  }

  return (
    <article className="record">
      <div className="record-head">
        <div>
          <h2>{PRODUCT_NAMES[p.product]}</h2>
          <p className="muted">{p.policy_number ?? `Application ${p.id.slice(0, 8)}`}, insured: {p.insured.full_name}</p>
        </div>
        <Stamp status={p.status} />
      </div>
      <dl className="facts">
        <div><dt>Sum insured</dt><dd>{inr(p.sum_insured)}</dd></div>
        <div><dt>{p.payment_frequency === "MONTHLY" ? "Monthly" : "Yearly"} premium</dt><dd>{inr(p.installment_amount)}</dd></div>
        <div><dt>Cover</dt><dd>{p.start_date ? `${date(p.start_date)} – ${date(p.end_date)}` : `from ${date(p.requested_start_date)}`}</dd></div>
        {p.paid_until && <div><dt>Paid until</dt><dd>{date(p.paid_until)}</dd></div>}
      </dl>
      {p.status === "REJECTED" && p.decision_reason && <p className="note">Reason: {p.decision_reason}</p>}
      {p.status === "PENDING_REVIEW" && <p className="muted">An underwriter is reviewing your application. We'll message you when there's a decision.</p>}
      <div className="record-actions">
        {payable && !paying && <button className="btn primary" onClick={() => setPaying(true)}>{p.status === "APPROVED" ? "Pay to start cover" : "Pay next installment"}</button>}
        {(p.status === "PENDING_REVIEW" || p.status === "APPROVED") && <button className="btn quiet" onClick={withdraw}>Withdraw application</button>}
      </div>
      {paying && <PayForm policy={p} onDone={() => { setPaying(false); reload(); }} />}
      <ErrorNote error={error} />
    </article>
  );
}

export function PoliciesPage({ onQuote }: { onQuote: () => void }) {
  const { data, error, loading, reload } = useLoad(() => api<Policy[]>("/policies"));
  return (
    <>
      <PageHeader title="My policies"><button className="btn" onClick={reload}>Refresh</button></PageHeader>
      <ErrorNote error={error} />
      {!loading && data?.length === 0 && (
        <Empty>
          <p>You don't have any policies yet.</p>
          <button className="btn primary" onClick={onQuote}>Get a quote</button>
        </Empty>
      )}
      {data?.map((p) => <PolicyRecord key={p.id} p={p} reload={reload} />)}
    </>
  );
}
