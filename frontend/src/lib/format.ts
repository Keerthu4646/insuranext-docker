import type { Problem } from "../api/types";

const inrFormatter = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2 });

/** Money arrives as a decimal string; format with Indian digit grouping (₹1,00,000.00). */
export function inr(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "–";
  const n = typeof value === "number" ? value : Number(value);
  return Number.isFinite(n) ? inrFormatter.format(n) : String(value);
}

export function pct(value: string | number): string {
  return `${Math.round(Number(value) * 1000) / 10}%`;
}

export function date(value: string | null | undefined): string {
  if (!value) return "–";
  const d = new Date(value.length === 10 ? `${value}T00:00:00` : value);
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

export const PRODUCT_NAMES: Record<string, string> = { HEALTH: "Health Shield", MOTOR: "Motor Secure", LIFE: "Term Life Protect" };

export const STATUS_LABELS: Record<string, string> = {
  PENDING_REVIEW: "In review", PENDING: "In review", APPROVED: "Approved", REJECTED: "Declined", ACTIVE: "In force",
  CANCELLED: "Cancelled", SUCCEEDED: "Paid", FAILED: "Failed", REFUNDED: "Refunded", DRAFT: "Draft", RETIRED: "Retired",
  SUBMITTED: "Submitted", IN_REVIEW: "In review", INFO_REQUESTED: "Info needed", WITHDRAWN: "Withdrawn",
};

export function humanize(key: string): string {
  const s = key.replace(/[._]/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** Turn a problem+json response into one actionable sentence. */
export function explain(p: Problem): string {
  if (p.errors?.length) {
    return p.errors.map((e) => `${humanize(String(e.loc[e.loc.length - 1]))}: ${e.msg.replace(/^Value error, /, "")}`).join(". ");
  }
  return p.detail;
}
