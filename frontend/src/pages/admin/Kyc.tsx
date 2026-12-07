import { useState } from "react";
import { api } from "../../api/client";
import type { Customer } from "../../api/types";
import { idLabel } from "../../components/IdentityCheck";
import { Empty, ErrorNote, PageHeader, useLoad } from "../../components/ui";
import { date } from "../../lib/format";

/** Admin: verify or reject KYC applications. The ID number was format- and checksum-validated and matched
 *  against the profile when it was submitted; only the last 4 characters are kept. */
function Application({ c, onDone }: { c: Customer; onDone: () => void }) {
  const [reason, setReason] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function act(path: "verify" | "reject") {
    setError(null);
    try {
      await api(`/customers/${c.id}/kyc/${path}`, { method: "POST", body: path === "reject" ? { reason } : undefined });
      onDone();
    } catch (e) { setError(e); }
  }

  return (
    <li className="kyc-item">
      <div>
        <strong>{c.full_name}</strong> <span className="muted">{c.email}</span>
        <dl className="doc-facts">
          <dt>ID</dt><dd>{idLabel(c.kyc_id_type)} ending {c.kyc_id_last4}</dd>
          <dt>Date of birth</dt><dd>{date(c.date_of_birth)}</dd>
          <dt>Submitted</dt><dd>{date(c.kyc_submitted_at)}</dd>
        </dl>
        <p className="muted small">Format, check digit, name and date of birth were checked automatically when the customer applied.</p>
      </div>
      <div className="kyc-actions">
        <ErrorNote error={error} />
        {!rejecting ? (
          <>
            <button className="btn primary" onClick={() => act("verify")}>Verify identity</button>
            <button className="btn" onClick={() => setRejecting(true)}>Reject…</button>
          </>
        ) : (
          <>
            <input aria-label="Reason for rejection" placeholder="Reason the customer will see" value={reason} onChange={(e) => setReason(e.target.value)} />
            <button className="btn danger" disabled={reason.trim().length < 5} onClick={() => act("reject")}>Reject application</button>
            <button className="btn quiet" onClick={() => setRejecting(false)}>Cancel</button>
          </>
        )}
      </div>
    </li>
  );
}

export function KycPage() {
  const { data, error, reload } = useLoad(() => api<Customer[]>("/customers?kyc_status=SUBMITTED"));
  return (
    <>
      <PageHeader title="Identity checks" lede="Customers waiting for KYC verification. Claims can only be filed and approved for verified customers." />
      <ErrorNote error={error} />
      {data?.length === 0 && <Empty><p>No applications waiting.</p></Empty>}
      <ul className="kyc-list">{data?.map((c) => <Application key={c.id} c={c} onDone={reload} />)}</ul>
    </>
  );
}
