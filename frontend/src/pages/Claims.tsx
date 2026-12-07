
import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { Claim, Customer, Policy } from "../api/types";
import {
  Empty,
  ErrorNote,
  Field,
  PageHeader,
  Stamp,
  useLoad,
} from "../components/ui";
import {
  CLAIM_TYPES,
  claimTypeLabel,
  OPEN_STATUSES,
  TIMELINE_LABELS,
} from "../lib/claims";
import { date, inr, PRODUCT_NAMES } from "../lib/format";

// Get today's date using the local timezone
const today = () => {
  const d = new Date();
  const year = d.getFullYear();
  const month = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
};

function NewClaim({
  policies,
  onFiled,
}: {
  policies: Policy[];
  onFiled: (c: Claim) => void;
}) {
  const [policyId, setPolicyId] = useState(policies[0]?.id ?? "");

  const policy =
    policies.find((p) => p.id === policyId) ?? policies[0];

  const claimOptions = policy
    ? CLAIM_TYPES[policy.product] ?? []
    : [];

  const [type, setType] = useState(
    claimOptions[0]?.value ?? ""
  );

  const [incident, setIncident] = useState(today());
  const [amount, setAmount] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  // Synchronize selected policy and claim type
  useEffect(() => {
    if (policies.length === 0) return;

    const selectedPolicy = policies.find(
      (p) => p.id === policyId
    ) ?? policies[0];

    if (selectedPolicy.id !== policyId) {
      setPolicyId(selectedPolicy.id);
    }

    const options =
      CLAIM_TYPES[selectedPolicy.product] ?? [];

    setType(options[0]?.value ?? "");
  }, [policies, policyId]);

  function choosePolicy(id: string) {
    setPolicyId(id);

    const selected = policies.find((p) => p.id === id);

    if (selected) {
      const options = CLAIM_TYPES[selected.product] ?? [];
      setType(options[0]?.value ?? "");
    }

    setAmount("");
    setError(null);
  }

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();

    if (!policy) return;

    const numericAmount = Number(amount);
    const sumInsured = Number(policy.sum_insured);

    if (
      !Number.isFinite(numericAmount) ||
      numericAmount <= 0
    ) {
      setError(
        new Error("Claim amount must be greater than zero.")
      );
      return;
    }

    if (numericAmount > sumInsured) {
      setError(
        new Error(
          `Claim amount cannot exceed the sum insured of ${inr(
            policy.sum_insured
          )}.`
        )
      );
      return;
    }

    if (description.trim().length < 20) {
      setError(
        new Error(
          "Description must contain at least 20 characters."
        )
      );
      return;
    }

    if (!type) {
      setError(
        new Error("Please select a valid claim type.")
      );
      return;
    }

    setBusy(true);
    setError(null);

    try {
      const body = {
        policy_id: policy.id,
        claim_type: type,
        incident_date: incident,
        amount_claimed: amount,
        description: description.trim(),
      };

      const created = await api<Claim>("/claims", {
        method: "POST",
        body,
      });

      onFiled(created);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  if (!policy) return null;

  return (
    <form
      className="record claim-form"
      onSubmit={submit}
      aria-labelledby="new-claim"
    >
      <h2 id="new-claim">File a claim</h2>

      <div className="form-grid">
        <Field label="Policy">
          <select
            value={policy.id}
            onChange={(e) => choosePolicy(e.target.value)}
          >
            {policies.map((p) => (
              <option key={p.id} value={p.id}>
                {PRODUCT_NAMES[p.product] ?? p.product},{" "}
                {p.policy_number}
              </option>
            ))}
          </select>
        </Field>

        <Field label="What happened">
          <select
            required
            value={type}
            onChange={(e) => setType(e.target.value)}
          >
            {claimOptions.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </select>
        </Field>

        <Field
          label="Date of the incident"
          hint={
            policy.start_date
              ? `Cover started ${date(policy.start_date)}`
              : undefined
          }
        >
          <input
            type="date"
            required
            min={
              policy.start_date
                ? policy.start_date.slice(0, 10)
                : undefined
            }
            max={today()}
            value={incident}
            onChange={(e) => setIncident(e.target.value)}
          />
        </Field>

        <Field
          label="Amount you are claiming (INR)"
          hint={`Up to the sum insured of ${inr(
            policy.sum_insured
          )}`}
        >
          <input
            type="number"
            inputMode="decimal"
            required
            min="0.01"
            max={Number(policy.sum_insured)}
            step="0.01"
            value={amount}
            placeholder="e.g. 85000"
            onChange={(e) => setAmount(e.target.value)}
          />
        </Field>
      </div>

      <Field
        label="Describe what happened"
        hint="Where and when it happened, the treatment or damage, and the bills you have. At least 20 characters."
      >
        <textarea
          required
          minLength={20}
          maxLength={2000}
          rows={4}
          value={description}
          onChange={(e) => setDescription(e.target.value)}
        />
      </Field>

      <div className="record-actions">
        <button
          type="submit"
          className="btn primary"
          disabled={busy || claimOptions.length === 0}
        >
          {busy ? "Submitting…" : "Submit claim"}
        </button>
      </div>

      <ErrorNote error={error} />
    </form>
  );
}

function ClaimRecord({
  claim,
  onChange,
}: {
  claim: Claim;
  onChange: () => void;
}) {
  const [reply, setReply] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const open = OPEN_STATUSES.includes(claim.status);

  async function post(path: string, body: unknown) {
    setBusy(true);
    setError(null);

    try {
      await api(`/claims/${claim.id}/${path}`, {
        method: "POST",
        body,
      });

      setReply("");
      onChange();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  function handleWithdraw() {
    const confirmed = window.confirm(
      `Are you sure you want to withdraw claim ${claim.claim_number}? This cannot be undone.`
    );

    if (confirmed) {
      void post("withdraw", {});
    }
  }

  return (
    <article className="record claim">
      <div className="record-head">
        <div>
          <h2>{claimTypeLabel(claim.claim_type)}</h2>

          <p className="muted">
            Claim {claim.claim_number} on{" "}
            {PRODUCT_NAMES[claim.product] ?? claim.product}{" "}
            {claim.policy_number}
          </p>
        </div>

        <Stamp status={claim.status} />
      </div>

      <dl className="facts">
        <div>
          <dt>Amount claimed</dt>
          <dd>{inr(claim.amount_claimed)}</dd>
        </div>

        <div>
          <dt>Incident date</dt>
          <dd>{date(claim.incident_date)}</dd>
        </div>

        <div>
          <dt>Filed</dt>
          <dd>{date(claim.created_at)}</dd>
        </div>

        {claim.approved_amount != null &&
          Number(claim.approved_amount) > 0 && (
            <div>
              <dt>Approved amount</dt>
              <dd className="ok">
                {inr(claim.approved_amount)}
              </dd>
            </div>
          )}
      </dl>

      {claim.status === "INFO_REQUESTED" && (
        <div className="callout" role="status">
          <p>
            <strong>We need more information:</strong>{" "}
            {claim.info_request}
          </p>

          <Field label="Your reply">
            <textarea
              rows={3}
              value={reply}
              onChange={(e) => setReply(e.target.value)}
            />
          </Field>

          <button
            type="button"
            className="btn primary"
            disabled={busy || reply.trim().length < 5}
            onClick={() =>
              void post("respond", {
                message: reply.trim(),
              })
            }
          >
            {busy ? "Sending…" : "Send reply"}
          </button>
        </div>
      )}

      {claim.status === "APPROVED" && (
        <p className="note note-ok">
          Approved: {claim.decision_reason} The payment reaches
          your bank account within 7 working days. The decision
          letter is in Documents.
        </p>
      )}

      {claim.status === "REJECTED" && (
        <p className="note note-error">
          Not approved: {claim.decision_reason} The decision
          letter in Documents explains how to ask for a review.
        </p>
      )}

      {claim.timeline?.length > 0 && (
        <details className="claim-history">
          <summary>History</summary>

          <ol className="timeline">
            {claim.timeline.map((t, i) => (
              <li key={`${t.at}-${t.action}-${i}`}>
                <time>{date(t.at)}</time>{" "}
                <strong>
                  {TIMELINE_LABELS[t.action] ?? t.action}
                </strong>
                {t.note ? `: ${t.note}` : ""}
              </li>
            ))}
          </ol>
        </details>
      )}

      {open && (
        <div className="record-actions">
          <button
            type="button"
            className="btn quiet"
            disabled={busy}
            onClick={handleWithdraw}
          >
            Withdraw claim
          </button>
        </div>
      )}

      <ErrorNote error={error} />
    </article>
  );
}

export function ClaimsPage() {
  const claims = useLoad(() => api<Claim[]>("/claims"));

  const policies = useLoad(() => api<Policy[]>("/policies"));

  const me = useLoad(() =>
    api<Customer>("/customers/me").catch(() => null)
  );

  const kycOk = me.data?.kyc_status === "VERIFIED";

  const [filing, setFiling] = useState(false);
  const [filed, setFiled] = useState<Claim | null>(null);

  const active = (policies.data ?? []).filter(
    (p) => p.status === "ACTIVE"
  );

  return (
    <>
      <PageHeader
        title="Claims"
        lede="File a claim on an active policy and follow it until the decision."
      >
        {active.length > 0 && !filing && kycOk && (
          <button
            type="button"
            className="btn primary"
            onClick={() => {
              setFiling(true);
              setFiled(null);
            }}
          >
            File a claim
          </button>
        )}
      </PageHeader>

      {!me.loading && !kycOk && active.length > 0 && (
        <p className="note" role="status">
          {me.data?.kyc_status === "SUBMITTED"
            ? "Your identity documents are being checked. You can file a claim as soon as they're verified."
            : "Before filing a claim, verify your identity with a government ID: open Profile and go to Identity verification."}
        </p>
      )}

      <ErrorNote error={claims.error ?? policies.error} />

      {filed && (
        <p className="note note-ok" role="status">
          Claim {filed.claim_number} submitted. We check it
          against your policy and an assessor reviews it; an
          admin makes the final decision. You'll get a message
          at every step.
        </p>
      )}

      {filing && (
        <>
          <NewClaim
            policies={active}
            onFiled={(c) => {
              setFiling(false);
              setFiled(c);
              claims.reload();
            }}
          />

          <button
            type="button"
            className="btn quiet"
            onClick={() => setFiling(false)}
          >
            Cancel
          </button>
        </>
      )}

      {policies.data && active.length === 0 && (
        <Empty>
          <p>You can file a claim once a policy is in force.</p>
        </Empty>
      )}

      {claims.data?.length === 0 &&
        active.length > 0 &&
        !filing && (
          <Empty>
            <p>No claims yet. We hope it stays that way.</p>
          </Empty>
        )}

      {claims.data?.map((c) => (
        <ClaimRecord
          key={c.id}
          claim={c}
          onChange={claims.reload}
        />
      ))}
    </>
  );
}
