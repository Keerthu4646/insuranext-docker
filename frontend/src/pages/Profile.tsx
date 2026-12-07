import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError } from "../api/client";
import type { Customer } from "../api/types";
import { IdentityCheck } from "../components/IdentityCheck";
import { ErrorNote, Field, PageHeader, Stamp } from "../components/ui";

const EMPTY = { full_name: "", date_of_birth: "", phone: "+91", national_id_last4: "", address: { line1: "", line2: "", city: "", state: "", postal_code: "", country: "IN" } };

export function ProfilePage({ onSaved }: { onSaved?: () => void }) {
  const [form, setForm] = useState(EMPTY);
  const [existing, setExisting] = useState<Customer | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    api<Customer>("/customers/me")
      .then((c) => { setExisting(c); setForm({ ...c, national_id_last4: c.national_id_last4 ?? "", address: { ...c.address, line2: c.address.line2 ?? "" } }); })
      .catch((e) => { if (!(e instanceof ApiError && e.problem.status === 404)) setError(e); });
  }, []);

  const set = (k: string, v: string) => setForm((f) => ({ ...f, [k]: v }));
  const setAddr = (k: string, v: string) => setForm((f) => ({ ...f, address: { ...f.address, [k]: v } }));

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const body = { ...form, national_id_last4: form.national_id_last4 || null, address: { ...form.address, line2: form.address.line2 || null } };
    try {
      setExisting(await api<Customer>("/customers/me", { method: existing ? "PUT" : "POST", body }));
      setSaved(true);
      onSaved?.();
    } catch (err) {
      setError(err);
    }
  }

  return (
    <>
      <PageHeader title="Profile" lede={existing ? undefined : "We need these details before we can price a policy for you."}>
        {existing && <Stamp status={existing.kyc_status === "VERIFIED" ? "APPROVED" : existing.kyc_status === "REJECTED" ? "REJECTED" : "PENDING"} />}
      </PageHeader>
      <form className="form-grid" onSubmit={submit} onChange={() => setSaved(false)}>
        <Field label="Full name"><input required value={form.full_name} onChange={(e) => set("full_name", e.target.value)} /></Field>
        <Field label="Date of birth"><input type="date" required value={form.date_of_birth} onChange={(e) => set("date_of_birth", e.target.value)} /></Field>
        <Field label="Mobile number" hint="Include the country code, for example +919876543210."><input required value={form.phone} onChange={(e) => set("phone", e.target.value)} /></Field>
        <Field label="Last 4 characters of your ID" hint="We never store your full ID number."><input maxLength={4} value={form.national_id_last4} onChange={(e) => set("national_id_last4", e.target.value.toUpperCase())} /></Field>
        <Field label="Address"><input required value={form.address.line1} onChange={(e) => setAddr("line1", e.target.value)} /></Field>
        <Field label="Address line 2"><input value={form.address.line2 ?? ""} onChange={(e) => setAddr("line2", e.target.value)} /></Field>
        <Field label="City"><input required value={form.address.city} onChange={(e) => setAddr("city", e.target.value)} /></Field>
        <Field label="State"><input required value={form.address.state} onChange={(e) => setAddr("state", e.target.value)} /></Field>
        <Field label="PIN code"><input required value={form.address.postal_code} onChange={(e) => setAddr("postal_code", e.target.value)} /></Field>
        <div className="form-actions">
          <ErrorNote error={error} />
          {saved && <p className="note note-ok" role="status">Profile saved.</p>}
          <button className="btn primary">Save profile</button>
        </div>
      </form>
      {existing && <IdentityCheck customer={existing} onChange={setExisting} />}
    </>
  );
}
