import { useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { Frequency, Policy, Product, Quote } from "../api/types";
import { ErrorNote, Field, PageHeader } from "../components/ui";
import { date, humanize, inr, pct, PRODUCT_NAMES } from "../lib/format";

const SI_DEFAULT: Record<Product, string> = { HEALTH: "500000", MOTOR: "600000", LIFE: "5000000" };
const TERM_DEFAULT: Record<Product, number> = { HEALTH: 1, MOTOR: 1, LIFE: 20 };

export function QuotePage({ onPurchased }: { onPurchased: () => void }) {
  const [product, setProduct] = useState<Product>("HEALTH");
  const [sumInsured, setSumInsured] = useState(SI_DEFAULT.HEALTH);
  const [term, setTerm] = useState(1);
  const [frequency, setFrequency] = useState<Frequency>("ANNUAL");
  const [insured, setInsured] = useState({ full_name: "", date_of_birth: "", smoker: false, hazardous_occupation: false, conditions: "" });
  const [motor, setMotor] = useState({ registration_number: "", make_model: "", vehicle_age_years: 0, claim_free_years: 0 });
  const [quote, setQuote] = useState<Quote | null>(null);
  const [start, setStart] = useState(new Date(Date.now() + 86400000).toISOString().slice(0, 10));
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  function pick(p: Product) {
    setProduct(p); setSumInsured(SI_DEFAULT[p]); setTerm(TERM_DEFAULT[p]); setQuote(null);
  }

  async function getQuote(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null); setQuote(null);
    try {
      setQuote(await api<Quote>("/quotes", {
        method: "POST",
        body: {
          product, sum_insured: sumInsured, term_years: term, payment_frequency: frequency,
          insured: {
            full_name: insured.full_name, date_of_birth: insured.date_of_birth, smoker: insured.smoker, hazardous_occupation: insured.hazardous_occupation,
            pre_existing_conditions: insured.conditions.split(",").map((s) => s.trim()).filter(Boolean),
          },
          motor: product === "MOTOR" ? { ...motor, registration_number: motor.registration_number.toUpperCase().replace(/\s/g, "") } : undefined,
        },
      }));
    } catch (err) { setError(err); } finally { setBusy(false); }
  }

  async function buy() {
    if (!quote) return;
    setBusy(true); setError(null);
    try {
      await api<Policy>("/policies", { method: "POST", body: { quote_id: quote.id, requested_start_date: start } });
      onPurchased();
    } catch (err) { setError(err); } finally { setBusy(false); }
  }

  const b = quote?.premium_breakdown;
  return (
    <>
      <PageHeader title="Get a quote" lede="Prices come from our published premium rules. You'll see every factor that went into yours." />
      <div className="segmented" role="radiogroup" aria-label="Product">
        {(Object.keys(PRODUCT_NAMES) as Product[]).map((p) => (
          <button key={p} role="radio" aria-checked={product === p} className={product === p ? "seg on" : "seg"} onClick={() => pick(p)}>{PRODUCT_NAMES[p]}</button>
        ))}
      </div>
      <form className="form-grid" onSubmit={getQuote}>
        <Field label={product === "MOTOR" ? "Insured declared value (₹)" : "Sum insured (₹)"}>
          <input inputMode="numeric" required value={sumInsured} onChange={(e) => setSumInsured(e.target.value.replace(/[^\d.]/g, ""))} />
        </Field>
        <Field label="Term (years)"><input type="number" min={1} max={40} required value={term} onChange={(e) => setTerm(Number(e.target.value))} /></Field>
        <Field label="Pay">
          <select value={frequency} onChange={(e) => setFrequency(e.target.value as Frequency)}>
            <option value="ANNUAL">Yearly</option><option value="MONTHLY">Monthly (5% extra)</option>
          </select>
        </Field>
        <Field label={product === "MOTOR" ? "Owner's full name" : "Insured person's full name"}>
          <input required value={insured.full_name} onChange={(e) => setInsured({ ...insured, full_name: e.target.value })} />
        </Field>
        <Field label="Date of birth"><input type="date" required value={insured.date_of_birth} onChange={(e) => setInsured({ ...insured, date_of_birth: e.target.value })} /></Field>
        {product !== "MOTOR" && (
          <label className="check"><input type="checkbox" checked={insured.smoker} onChange={(e) => setInsured({ ...insured, smoker: e.target.checked })} /> Uses tobacco</label>
        )}
        {product === "HEALTH" && (
          <Field label="Existing medical conditions" hint="Separate with commas. Leave empty if none.">
            <input value={insured.conditions} onChange={(e) => setInsured({ ...insured, conditions: e.target.value })} />
          </Field>
        )}
        {product === "LIFE" && (
          <label className="check"><input type="checkbox" checked={insured.hazardous_occupation} onChange={(e) => setInsured({ ...insured, hazardous_occupation: e.target.checked })} /> Works in a hazardous occupation</label>
        )}
        {product === "MOTOR" && (
          <>
            <Field label="Registration number"><input required value={motor.registration_number} onChange={(e) => setMotor({ ...motor, registration_number: e.target.value })} /></Field>
            <Field label="Make and model"><input required value={motor.make_model} onChange={(e) => setMotor({ ...motor, make_model: e.target.value })} /></Field>
            <Field label="Vehicle age (years)"><input type="number" min={0} max={30} value={motor.vehicle_age_years} onChange={(e) => setMotor({ ...motor, vehicle_age_years: Number(e.target.value) })} /></Field>
            <Field label="Claim-free years"><input type="number" min={0} max={50} value={motor.claim_free_years} onChange={(e) => setMotor({ ...motor, claim_free_years: Number(e.target.value) })} /></Field>
          </>
        )}
        <div className="form-actions">
          {!quote && <ErrorNote error={error} />}
          <button className="btn primary" disabled={busy}>Calculate premium</button>
        </div>
      </form>

      {quote && b && (
        <section className="quote-result" aria-live="polite">
          <div className="price">
            <span className="price-amount">{inr(quote.installment_amount)}</span>
            <span className="price-per">{frequency === "MONTHLY" ? "per month" : "per year"}, including GST</span>
          </div>
          <table className="ledger">
            <caption>How we worked it out (rule set v{b.rule_set_version})</caption>
            <tbody>
              <tr><th>Base premium</th><td>{inr(b.base_premium)}</td></tr>
              <tr><th>Age {b.age}</th><td>× {b.age_factor}</td></tr>
              {Object.entries(b.loadings).map(([k, v]) => <tr key={k}><th>{humanize(k)}</th><td>+ {pct(v)}</td></tr>)}
              {Object.entries(b.discounts).map(([k, v]) => <tr key={k}><th>{humanize(k)}</th><td>− {pct(v)}</td></tr>)}
              <tr className="sub"><th>Net yearly premium{b.min_premium_applied && " (minimum applies)"}</th><td>{inr(b.net_annual_premium)}</td></tr>
              <tr><th>GST at {pct(b.tax_rate)}</th><td>{inr(b.tax_amount)}</td></tr>
              <tr className="total"><th>Total per year</th><td>{inr(b.gross_annual_premium)}</td></tr>
            </tbody>
          </table>
          <p className="muted">This price is held until {date(quote.valid_until)}. Every application is reviewed by an underwriter before cover starts.</p>
          <div className="buy-row">
            <Field label="Start cover on"><input type="date" value={start} onChange={(e) => setStart(e.target.value)} /></Field>
            <button className="btn primary" disabled={busy} onClick={buy}>Apply for this policy</button>
          </div>
          <ErrorNote error={error} />
        </section>
      )}
    </>
  );
}
