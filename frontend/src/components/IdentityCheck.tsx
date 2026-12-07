import { useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { Customer, KycIdType } from "../api/types";
import { date } from "../lib/format";
import { ErrorNote, Field } from "./ui";

export const ID_TYPES: { value: KycIdType; label: string; hint: string }[] = [
  { value: "AADHAAR", label: "Aadhaar", hint: "12 digits" },
  { value: "PAN", label: "PAN card", hint: "10 characters, for example ABCPE1234F" },
  { value: "PASSPORT", label: "Passport", hint: "1 letter and 7 digits" },
  { value: "DRIVING_LICENCE", label: "Driving licence", hint: "for example MH1220150012345" },
];
export const idLabel = (t: string | null) => ID_TYPES.find((x) => x.value === t)?.label ?? t ?? "";

/** KYC: the customer applies once with a government ID; an admin verifies it. Needed before filing a claim. */
export function IdentityCheck({ customer, onChange }: { customer: Customer; onChange: (c: Customer) => void }) {
  const [idType, setIdType] = useState<KycIdType>("AADHAAR");
  const [idNumber, setIdNumber] = useState("");
  const [name, setName] = useState(customer.full_name);
  const [dob, setDob] = useState(customer.date_of_birth);
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const st = customer.kyc_status;

  async function apply(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      onChange(await api<Customer>("/customers/me/kyc", { method: "POST", body: { id_type: idType, id_number: idNumber, name_on_id: name, date_of_birth_on_id: dob, consent } }));
      setIdNumber("");
    } catch (err) { setError(err); }
    finally { setBusy(false); }
  }

  return (
    <section className="identity" aria-labelledby="kyc-title">
      <h2 id="kyc-title">Identity verification</h2>
      {st === "VERIFIED" && (
        <p className="note note-ok">Verified on {date(customer.kyc_verified_at)} with your {idLabel(customer.kyc_id_type)} ending {customer.kyc_id_last4}. You can file claims.</p>
      )}
      {st === "SUBMITTED" && (
        <p className="note">
          Your {idLabel(customer.kyc_id_type)} ending {customer.kyc_id_last4} was submitted on {date(customer.kyc_submitted_at)} and is being checked.
          You can file claims once it's verified.
        </p>
      )}
      {(st === "PENDING" || st === "REJECTED") && (
        <>
          {st === "REJECTED" && <p className="note note-error">Not accepted: {customer.kyc_rejection_reason}. Please apply again.</p>}
          <p className="muted">Verify your identity once with a government ID. It's needed before you can file a claim or receive a payout.
            We check the number's format, match the name and date of birth with your profile, and keep only the last 4 characters.</p>
          <form className="form-grid" onSubmit={apply}>
            <Field label="ID type">
              <select value={idType} onChange={(e) => setIdType(e.target.value as KycIdType)}>
                {ID_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
              </select>
            </Field>
            <Field label="ID number" hint={ID_TYPES.find((t) => t.value === idType)?.hint}>
              <input required autoComplete="off" spellCheck={false} value={idNumber} onChange={(e) => setIdNumber(e.target.value.toUpperCase())} />
            </Field>
            <Field label="Name as printed on the ID"><input required value={name} onChange={(e) => setName(e.target.value)} /></Field>
            <Field label="Date of birth on the ID"><input type="date" required value={dob} onChange={(e) => setDob(e.target.value)} /></Field>
            <label className="check">
              <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} required />
              I agree that InsuraNext may verify this ID to confirm my identity.
            </label>
            <div className="form-actions">
              <ErrorNote error={error} />
              <button className="btn primary" disabled={busy || !consent}>{busy ? "Submitting…" : "Submit for verification"}</button>
            </div>
          </form>
        </>
      )}
    </section>
  );
}
