# Business Rules (authoritative)

Each rule has an ID. Specs' acceptance criteria and tests reference these IDs.

## Identity & access
- **BR-AUTH-1** Self-registration always creates role `customer`. Staff (`underwriter`, `admin`) are created only by an `admin`.
- **BR-AUTH-2** Password: ≥ 10 chars, at least one upper, one lower, one digit. Stored with bcrypt.
- **BR-AUTH-3** 5 consecutive failed logins lock the account for 15 minutes.
- **BR-AUTH-4** Access token (RS256 JWT) lifetime 15 min; refresh token 7 days, single-use (rotated), stored hashed.
- **BR-AUTH-5** First admin is bootstrapped from environment variables on first start only.

## RBAC matrix
| Capability | customer | underwriter | admin |
|---|---|---|---|
| Own profile, quotes, policies, payments, documents, inbox | ✅ | – | – |
| View all policies / review queue | – | ✅ | ✅ |
| Approve / reject policy | – | ✅ | ✅ |
| Premium rule sets (create/activate) | – | – | ✅ |
| Notification templates & broadcast | – | – | ✅ |
| Reports | – | ✅ | ✅ |
| Verify KYC, create staff users, refund payments | – | – | ✅ |
| Search documents | own only | all | all |

## Customer
- **BR-CUS-1** One profile per customer; `customer_id` = `user_id`.
- **BR-CUS-2** Phone in E.164 format; DOB makes customer ≥ 18; only last 4 of national ID stored.
- **BR-CUS-4** KYC is applied for with one government ID (Aadhaar, PAN, passport or driving licence). The number must match its format; Aadhaar must also pass its Verhoeff check digit.
- **BR-CUS-5** The name (word order, case and punctuation ignored) and date of birth on the ID must match the customer's profile.
- **BR-CUS-6** The full ID number is never stored or returned: only the last 4 characters and an HMAC-SHA256 hash (key `KYC_ID_PEPPER` from the secret store). The same ID cannot be linked to two accounts. Failed attempts are audited without the number.
- **BR-CUS-7** KYC states: PENDING → SUBMITTED (customer applies) → VERIFIED or REJECTED (admin, rejection needs a reason). Only a SUBMITTED application can be verified; a REJECTED customer may apply again.

## Quote & policy
- **BR-POL-1** A customer must have a profile before requesting a quote.
- **BR-POL-2** Quote is priced by the premium service using the ACTIVE rule set; the rule-set version and full breakdown are stored on the quote.
- **BR-POL-3** Quote valid 30 days. Expired or converted quotes cannot be purchased.
- **BR-POL-4** Purchasing a quote creates a policy in `PENDING_REVIEW` and marks quote `CONVERTED`.
- **BR-POL-5** Only `PENDING_REVIEW` policies can be approved/rejected. Rejection requires a reason (≥ 5 chars).
- **BR-POL-6** First successful payment on an `APPROVED` policy makes it `ACTIVE`, assigns the policy number, sets `start_date` = max(requested start, payment date) and `end_date` = start + term years − 1 day.
- **BR-POL-7** Each successful payment advances `paid_until` by one period (1 month or 1 year), capped at `end_date`.
- **BR-POL-8** Customer may cancel own policy while `PENDING_REVIEW` or `APPROVED`. Admin may cancel `ACTIVE`.
- **BR-POL-9** Requested start date must be between today and today + 60 days.

## Premium configuration
- **BR-PRM-1** Exactly one ACTIVE rule set. Activating a DRAFT retires the previous ACTIVE one.
- **BR-PRM-2** Maker-checker: the admin who activates a rule set must differ from its creator (toggle `PREMIUM_MAKER_CHECKER`, default on).
- **BR-PRM-3** ACTIVE and RETIRED rule sets are immutable.
- **BR-PRM-4** Ineligible inputs (age, SI, term outside limits) return 422 with a rule reference, never a price.

## Payment
- **BR-PAY-1** Amount is taken from the policy server-side; clients never send amounts.
- **BR-PAY-2** `Idempotency-Key` header is mandatory. Same key + same request returns the original result; same key + different request → 409.
- **BR-PAY-3** Payments allowed only for `APPROVED` or `ACTIVE` policies owned by the caller, and not when `paid_until` ≥ `end_date`.
- **BR-PAY-4** No card numbers are stored or accepted — only provider tokens (`tok_…`) or UPI VPAs.
- **BR-PAY-5** Only admins can refund; refund only `SUCCEEDED` payments.

## Notification
- **BR-NOT-1** Every lifecycle event in `event-catalog.md` marked *notify* produces an IN_APP notification, plus EMAIL.
- **BR-NOT-2** Templates use `$variable` placeholders; unknown variables are left as-is, never raise.
- **BR-NOT-3** Broadcasts are admin-only and audited.

## Documents / RAG
- **BR-DOC-1** Documents are generated only from events (never hand-edited) using versioned templates; every document has front-matter metadata and a SHA-256 checksum.
- **BR-DOC-2** Every document has the same section structure for its type; section ids are stable (`summary`, `parties`, `coverage`, `premium`, `terms`, ...).
- **BR-DOC-3** Retrieval enforces ownership: customers only retrieve their own documents plus `PRODUCT_TERMS`.
- **BR-DOC-4** Every search hit returns a citation (`document_id`, `section_id`, `doc_type`, `version`).
- **BR-DOC-5** Answers (`/documents/ask`) are generated ONLY from retrieved sources of the caller; every claim cites a source number; citations that don't point at a supplied source are removed; answers without a citation are flagged `grounded=false`.
- **BR-DOC-6** Vectors are only compared with vectors from the same embedding model; switching model requires `/documents/reindex` (admin).
- **BR-DOC-7** When no source passes the relevance threshold, the assistant answers "not found" and the model is not called.
- **BR-DOC-8** External outages (Blob Storage, embedding API) never lose a document: the database row is kept, the work is marked pending and completed by reindex. Questions and answers are audited without storing the question text.
- **BR-DOC-9** Product terms are versioned by template version. When the wording changes, the older version stays stored for audit but is removed from the search index and the document list, so answers always cite the current wording.
- **BR-DOC-10** A document summary uses only that document's sections; every AI-written point must cite a section, uncited points are dropped, and if the model fails or is not configured an extractive summary (first sentence of each section) is returned. Summaries are cached per document checksum and model and audited without content.
- **BR-DOC-11** PDF downloads are rendered on request from the stored sections with the same access rule as the document (BR-DOC-3); the footer carries version, template version and checksum; each download is audited.

- **BR-DOC-12** The AI claim check (on `claim.submitted`) uses only the claimant's own documents and the product terms, returns a cited, advisory assessment (`claim.assessed`) and falls back to the policy wording to check when the model is unavailable or its output fails validation.

## Claims
- **BR-CLM-1** Only the policyholder can file a claim, only on an ACTIVE policy and with a claim type that belongs to the product. Policy facts come from policy-service, never from the client.
- **BR-CLM-2** The incident date must be inside the period of insurance and not in the future.
- **BR-CLM-3** The amount claimed cannot exceed the sum insured.
- **BR-CLM-4** Premium paid until, initial waiting period (health), late notification and duplicate claims are recorded as warnings for the reviewer; they never block filing on their own.
- **BR-CLM-5** Underwriters may request information and recommend; **only an admin makes the final decision** (approve or reject).
- **BR-CLM-6** The approved or recommended amount cannot exceed the amount claimed or the sum insured; decisions use optimistic locking (`row_version`).
- **BR-CLM-7** The AI assessment is advisory and visible to staff only.
- **BR-CLM-8** Customers see only their own claims and never internal notes, recommendations, checks or the AI assessment. Every read is logged (`claim.view`); denied attempts on someone else's claim are audited (`claim.access_denied`) and answered with 404.
- **BR-CLM-9** A customer may withdraw an open claim; decided claims are final.
- **BR-CLM-10** Verified KYC is required to file a claim and is checked again when an admin approves it (`CLAIMS_REQUIRE_KYC`, default on). Rejecting never needs KYC.

## AI guardrails (every model call)
- **BR-AI-1** User text sent to a model (questions, claim descriptions, replies) is normalised (control and zero-width characters removed), length-limited, and must be real words.
- **BR-AI-2** Prompt-injection attempts (instructions to ignore rules, reveal prompts, change role, approve claims or reach other customers' data) are rejected with `prompt_injection` (422) before retrieval or any model call. Aadhaar numbers (Verhoeff-valid), PAN and card numbers (Luhn-valid) are redacted before storage and before the model.
- **BR-AI-3** Record access: only public documents and the caller's own records may reach a model, checked in the SQL query and again in code before the prompt is built; blocked records are audited (`document.access_denied`). Reads of a customer's document or claim are logged.
- **BR-AI-4** Model output is validated before anyone sees it: citations must point at supplied sources; amounts, policy/claim numbers and ids must appear in the sources; personal ids not in the sources are redacted; promises of approval or payment are not allowed; the claim-check JSON must match its schema (unknown verdict → NEEDS_REVIEW). Failing answers fall back to the source wording. Every decision is returned as `guardrails` flags and audited.

## Governance
- **BR-GOV-1** Every state-changing request is written to the service's `audit_log` (actor, action, resource, outcome, request id).
- **BR-GOV-2** PII (password, tokens, national id, phone, email) is masked in logs.
