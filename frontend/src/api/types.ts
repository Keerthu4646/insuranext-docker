// Types mirror the committed OpenAPI specs in services/*/specs/openapi.yaml. Money is a decimal string.
export type Role = "customer" | "underwriter" | "admin";
export type Product = "HEALTH" | "MOTOR" | "LIFE";
export type Frequency = "ANNUAL" | "MONTHLY";
export type PolicyStatus = "PENDING_REVIEW" | "APPROVED" | "REJECTED" | "ACTIVE" | "CANCELLED";

export interface TokenPair { access_token: string; refresh_token: string; expires_in: number; roles: Role[] }
export interface Problem { status: number; title: string; detail: string; code: string; rule?: string; errors?: { loc: (string | number)[]; msg: string }[] }

export interface Address { line1: string; line2?: string | null; city: string; state: string; postal_code: string; country: string }
export interface Customer {
  id: string; email: string; full_name: string; date_of_birth: string; phone: string; address: Address;
  national_id_last4: string | null; kyc_status: KycStatus; kyc_id_type: KycIdType | null; kyc_id_last4: string | null;
  kyc_submitted_at: string | null; kyc_verified_at: string | null; kyc_rejection_reason: string | null;
}
export type KycStatus = "PENDING" | "SUBMITTED" | "VERIFIED" | "REJECTED";
export type KycIdType = "AADHAAR" | "PAN" | "PASSPORT" | "DRIVING_LICENCE";

export interface Breakdown {
  rule_set_version: number; age: number; base_premium: string; age_factor: string; loadings: Record<string, string>;
  discounts: Record<string, string>; net_annual_premium: string; tax_rate: string; tax_amount: string; gross_annual_premium: string;
  payment_frequency: Frequency; installments_per_year: number; installment_amount: string; min_premium_applied: boolean;
}
export interface Insured { full_name: string; date_of_birth: string; smoker?: boolean; pre_existing_conditions?: string[]; hazardous_occupation?: boolean }
export interface Motor { registration_number: string; make_model: string; vehicle_age_years: number; claim_free_years: number }
export interface Quote {
  id: string; product: Product; sum_insured: string; term_years: number; payment_frequency: Frequency; insured: Insured; motor: Motor | null;
  premium_breakdown: Breakdown; installment_amount: string; gross_annual_premium: string; status: "ACTIVE" | "CONVERTED" | "EXPIRED"; valid_until: string;
}
export interface Policy {
  id: string; customer_id: string; product: Product; status: PolicyStatus; sum_insured: string; term_years: number; payment_frequency: Frequency;
  installment_amount: string; gross_annual_premium: string; insured: Insured; premium_breakdown: Breakdown; requested_start_date: string;
  start_date: string | null; end_date: string | null; paid_until: string | null; policy_number: string | null; decision_reason: string | null; created_at: string;
}
export interface Payment { id: string; policy_id: string; amount: string; method_masked: string; status: "SUCCEEDED" | "FAILED" | "REFUNDED"; failure_reason: string | null; created_at: string }
export interface Notification { id: string; channel: string; template_key: string; subject: string; body: string; created_at: string; read_at: string | null }
export interface DocumentSummary { id: string; doc_type: string; title: string; product: string | null; policy_id: string | null; version: number; created_at: string }
export interface SearchHit { document_id: string; doc_type: string; title: string; section_id: string; section_title: string; text: string; score: number }
export interface Review {
  policy_id: string; customer_id: string; product: Product; insured_name: string | null; sum_insured: string; gross_annual_premium: string;
  risk_flags: string[]; status: "PENDING" | "APPROVED" | "REJECTED" | "CANCELLED"; assigned_to: string | null; decision_reason: string | null; submitted_at: string;
}
export interface ReviewDetail extends Review { snapshot: Policy; notes: { author_id: string; note: string; created_at: string }[] }
export interface Summary {
  policies_by_status: Record<string, number>; policies_by_product: Record<string, number>; pending_reviews: number; approval_rate: number | null;
  avg_review_hours: number | null; gross_written_premium: string; payments_collected: string; payments_refunded: string; failed_payments: number;
}
export interface RuleSet { version: number; status: "DRAFT" | "ACTIVE" | "RETIRED"; config: unknown; notes: string | null; created_by: string; activated_by: string | null; created_at: string }
export interface Template { key: string; subject: string; body: string; channels: string[]; is_active: boolean }
export interface AskCitation { n: number; document_id: string; section_id: string; doc_type: string; title: string; section_title: string; version: number; excerpt: string }
export interface AskResponse { question: string; answer: string; status: "answered" | "no_answer" | "extractive"; grounded: boolean; model: string | null; citations: AskCitation[]; guardrails?: string[] }
export interface DocSection { id: string; title: string; content: string }
export interface DocumentFull extends DocumentSummary { template_version: string; checksum: string; sections: DocSection[] }
export interface DocSummaryResult {
  document_id: string; title: string; status: "ai" | "extractive"; model: string | null; headline: string; points: string[];
  sections: { n: number; section_id: string; section_title: string }[]; cached: boolean;
}
export type ClaimStatus = "SUBMITTED" | "IN_REVIEW" | "INFO_REQUESTED" | "APPROVED" | "REJECTED" | "WITHDRAWN";
export interface ClaimCheck { code: string; result: "PASS" | "WARN" | "FAIL"; message: string; rule: string | null }
export interface AiCitation { n: number; document_id: string; section_id: string; title: string; section_title: string }
export interface AiAssessment {
  status: "ai" | "extractive"; recommendation: "LIKELY_COVERED" | "NEEDS_REVIEW" | "LIKELY_NOT_COVERED"; summary: string; reasons: string[];
  missing_documents: string[]; questions?: string[]; citations: AiCitation[]; model: string | null; assessed_at: string; guardrails?: string[];
}
export interface ClaimTimelineEntry { at: string; actor_role: string; action: string; note: string | null; internal: boolean }
export interface Claim {
  id: string; claim_number: string; customer_id: string; policy_id: string; policy_number: string; product: Product; insured_name: string | null;
  sum_insured: string; claim_type: string; incident_date: string; description: string; amount_claimed: string; currency: string; status: ClaimStatus;
  info_request: string | null; approved_amount: string | null; decision_reason: string | null; decided_at: string | null; created_at: string; row_version: number;
  checks: ClaimCheck[] | null; ai_assessment: AiAssessment | null; recommendation: "APPROVE" | "REJECT" | null; recommended_amount: string | null;
  recommendation_note: string | null; recommended_by: string | null; decided_by: string | null; timeline: ClaimTimelineEntry[];
}
export interface ClaimStats { by_status: Record<string, number>; open_claims: number; awaiting_decision: number; amount_claimed_open: string; amount_approved: string; approval_rate: number | null }
