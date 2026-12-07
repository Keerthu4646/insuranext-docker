# Domain Glossary (authoritative)

> Context-engineering source of truth. Agents MUST use these terms exactly as defined.
> If a term needed for a task is not defined here, STOP and ask (see `open-questions.md`).

| Term | Definition | Owning service |
|---|---|---|
| **Tenant** | The insurer operating the platform. Single tenant per deployment (`tenant_id` in `tenant-context.yaml`), carried in every JWT as `tenant`. | all |
| **User** | A login identity (email + password) with one or more roles. `user_id` is a UUID. | auth |
| **Role** | `customer`, `underwriter`, `admin`. See RBAC matrix in `business-rules.md`. | auth |
| **Customer** | A user with role `customer` plus a profile (name, DOB, phone, address). `customer_id` **equals** the auth `user_id`. | customer |
| **KYC status** | `PENDING` or `VERIFIED`. Set to VERIFIED by an admin. | customer |
| **Product** | Insurance product line: `HEALTH`, `MOTOR`, `LIFE`. | premium (rules), policy (usage) |
| **Insured** | The person (HEALTH/LIFE) or owner (MOTOR) whose risk is covered. Captured on the quote. | policy |
| **Sum insured (SI)** | Maximum amount the insurer pays. For MOTOR this is the IDV (Insured Declared Value). INR. | policy |
| **Term** | Coverage duration in whole years. | policy |
| **Quote** | A priced offer for a product/insured/SI/term, valid 30 days. Immutable once created. Status `ACTIVE`, `CONVERTED`, `EXPIRED`. | policy |
| **Premium calculation** | Deterministic output of the premium formula for given inputs and a specific **rule-set version**. | premium |
| **Rule set** | Versioned premium configuration (base rates, age bands, loadings, discounts, tax). Status `DRAFT`, `ACTIVE`, `RETIRED`. Exactly one ACTIVE. | premium |
| **Loading** | Percentage increase for a risk factor (e.g. smoker). Additive with other loadings. | premium |
| **Discount** | Percentage decrease (NCB, multi-year term). Additive, capped. | premium |
| **NCB** | No-Claim Bonus — MOTOR only, slab by claim-free years. | premium |
| **Net premium** | Premium before tax. | premium |
| **GST** | Goods & Services Tax applied on net premium (18%). | premium |
| **Gross premium** | Net premium + GST (annual). | premium |
| **Installment** | Amount payable per period: ANNUAL = gross; MONTHLY = gross × (1 + monthly loading) / 12. | premium |
| **Policy** | A contract created from a quote. Lifecycle: `PENDING_REVIEW → APPROVED → ACTIVE`, or `REJECTED`, or `CANCELLED`. | policy |
| **Policy number** | Human id `POL-<PRODUCT>-<YYYY>-<8 digits>`, assigned when ACTIVE. | policy |
| **Review / underwriting decision** | Approve or reject of a PENDING_REVIEW policy by `underwriter`/`admin`. Rejection requires a reason. | admin (task), policy (state) |
| **Payment** | A charge for one installment of an APPROVED or ACTIVE policy. Status `SUCCEEDED`, `FAILED`, `REFUNDED`. | payment |
| **Paid-until** | Date up to which installments have been paid. | policy |
| **Notification** | A message to a customer over `EMAIL`, `SMS` or `IN_APP`, rendered from a template. | notification |
| **Policy document** | Generated, structured, versioned document: `QUOTE`, `POLICY_SCHEDULE`, `NOTICE`, `RECEIPT`, `PRODUCT_TERMS`. Retrievable for RAG. | document |
| **Chunk** | A section of a document, indexed with metadata for retrieval. | document |
| **Event** | Immutable fact published via the transactional outbox to the event bus. See `event-catalog.md`. | producer service |
| **Embedding** | A vector of numbers representing the meaning of a chunk or question; produced by the configured embedding model (Azure AI Foundry `text-embedding-3-small`, or the local hashing embedder). | document |
| **Grounded answer** | An answer from `/documents/ask` where every claim cites one of the retrieved sources. | document |
| **Reindex** | Admin operation that re-embeds chunks made by another (or a failed) embedding model and uploads documents missing from Blob Storage. | document |
