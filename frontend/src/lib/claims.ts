import type { ClaimStatus, Product } from "../api/types";

export const CLAIM_TYPES: Record<Product, { value: string; label: string }[]> = {
  HEALTH: [
    { value: "HOSPITALISATION", label: "Hospital stay (24 hours or more)" },
    { value: "DAY_CARE", label: "Day-care procedure" },
    { value: "PRE_POST_HOSPITALISATION", label: "Expenses before or after a hospital stay" },
  ],
  MOTOR: [
    { value: "ACCIDENT_DAMAGE", label: "Accident damage" },
    { value: "THEFT", label: "Theft of the vehicle" },
    { value: "NATURAL_CALAMITY", label: "Flood, storm or other natural calamity" },
    { value: "THIRD_PARTY", label: "Damage or injury to someone else" },
  ],
  LIFE: [
    { value: "DEATH", label: "Death of the insured" },
    { value: "TERMINAL_ILLNESS", label: "Terminal illness" },
  ],
};

export function claimTypeLabel(value: string): string {
  for (const list of Object.values(CLAIM_TYPES)) {
    const hit = list.find((t) => t.value === value);
    if (hit) return hit.label;
  }
  return value;
}

export const OPEN_STATUSES: ClaimStatus[] = ["SUBMITTED", "IN_REVIEW", "INFO_REQUESTED"];

export const TIMELINE_LABELS: Record<string, string> = {
  submitted: "Claim submitted",
  ai_assessed: "AI claim check completed",
  info_requested: "More information requested",
  customer_replied: "Customer replied",
  recommended_approve: "Recommended for approval",
  recommended_reject: "Recommended for rejection",
  approved: "Approved",
  rejected: "Rejected",
  withdrawn: "Withdrawn",
};

export const AI_LABELS: Record<string, string> = {
  LIKELY_COVERED: "Likely covered",
  NEEDS_REVIEW: "Needs review",
  LIKELY_NOT_COVERED: "Likely not covered",
};
