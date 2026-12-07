# Architecture – Insurance Platform

**Status:** v1.0. The specs are in this folder, and the build follows them. Changes go through the
spec-first workflow described in `docs/sdd-workflow.md`.

## 1. Goal
Customers buy insurance policies and pay premiums. Admins review incoming policies, set premium rules
and send notifications. Every document the platform generates (quotes, policy schedules, notices,
receipts, product terms) is structured, versioned and retrievable, so the platform doubles as a
**RAG source**.

## 2. Final service list and justification

| # | Service | Responsibility | Owns data | Why it is separate |
|---|---|---|---|---|
| – | **API Gateway** | Single entry `/api/*`, edge JWT check, rate limits, routing, request ids, security headers | none (rate-limit counters in Redis) | One hardened edge; services are never exposed directly |
| 1 | **Auth / Identity** | Register, login, RS256 JWT + rotating refresh tokens, JWKS, users and roles | `users`, `refresh_tokens` | Security boundary; only service holding the signing key |
| 2 | **Customer** | Customer profile, KYC status | `customers` | PII isolation; different change cadence from policy logic |
| 3 | **Premium Calculation** | Versioned rule sets (maker-checker), deterministic pricing | `rule_sets`, `premium_calculations` | Actuarial ownership; reproducible pricing; scales independently on quote traffic |
| 4 | **Policy** | Quotes and policy lifecycle state machine | `quotes`, `policies`, `policy_status_history` | Core aggregate; single writer of policy state |
| 5 | **Payment** *(added)* | Idempotent installment charges through a provider adapter, refunds | `payments` | PCI-DSS scope must be isolated; idempotency and provider integration are their own concern |
| 6 | **Notification** | Templates, event-driven EMAIL/SMS/IN_APP delivery, broadcasts, inbox | `templates`, `notifications`, `contacts` (read model) | Fan-out workload; channel providers change independently |
| 7 | **Admin (back office)** | Underwriting review queue, notes, decisions, reporting read models | `review_tasks`, `review_notes`, `policy_facts`, `payment_facts` | Back-office workflows and reporting without loading OLTP services |
| 8 | **Document / RAG** | Generates structured documents from events, chunks and embeds them, ownership-scoped retrieval with citations | `documents`, `chunks`, `policy_refs` | RAG source of truth; heavy indexing workload isolated from transactions |
| – | **Frontend** | Customer portal and back office (React + TypeScript) | – | Different language and stack, as the brief requires |

The brief asked for at least six services; there are eight, plus the gateway. **Payment** was split
out of Policy to keep card/UPI handling inside a small PCI scope.

## 3. Architecture diagram

```mermaid
flowchart LR
  subgraph Clients
    WEB[Frontend<br/>React + TS]
    LLM[RAG consumer<br/>LLM / chatbot]
  end
  WEB -->|HTTPS /api| GW[API Gateway<br/>JWT edge check, rate limit]
  LLM -->|/api/documents/search, rag-context| GW

  GW --> AUTH[Auth]
  GW --> CUS[Customer]
  GW --> PRM[Premium]
  GW --> POL[Policy]
  GW --> PAY[Payment]
  GW --> NOT[Notification]
  GW --> ADM[Admin]
  GW --> DOC[Document / RAG]

  POL -- "GET /customers/me (user token)" --> CUS
  POL -- "POST /premium/calculate" --> PRM
  PAY -- "GET /policies/{id}" --> POL
  ADM -- "POST /policies/{id}/decision (staff token)" --> POL
  AUTH -. JWKS .-> GW & CUS & PRM & POL & PAY & NOT & ADM & DOC

  subgraph Bus[Redis Streams: insurance.events]
    EV[(events)]
  end
  AUTH & CUS & PRM & POL & PAY & DOC -- outbox relay --> EV
  EV -- payment.completed --> POL
  EV -- policy.*, payment.* --> ADM
  EV -- quote/policy/payment --> DOC
  EV -- customer.*, policy.*, payment.*, document.generated --> NOT

  AUTH --- DB1[(auth_db)]
  CUS --- DB2[(customer_db)]
  PRM --- DB3[(premium_db)]
  POL --- DB4[(policy_db)]
  PAY --- DB5[(payment_db)]
  NOT --- DB6[(notification_db)]
  ADM --- DB7[(admin_db)]
  DOC --- DB8[(document_db)]
```

### Purchase journey (sequence)

```mermaid
sequenceDiagram
  actor C as Customer
  participant GW as Gateway
  participant POL as Policy
  participant CUS as Customer
  participant PRM as Premium
  participant BUS as Event bus
  participant ADM as Admin
  actor U as Underwriter
  participant PAY as Payment
  participant DOC as Document
  participant NOT as Notification
  C->>GW: POST /api/quotes
  GW->>POL: (JWT verified at edge, re-verified in service)
  POL->>CUS: GET /customers/me
  POL->>PRM: POST /premium/calculate
  POL-->>C: Quote (breakdown, rule-set version)
  POL--)BUS: quote.created  →  DOC builds QUOTE document
  C->>POL: POST /api/policies {quote_id}
  POL--)BUS: policy.submitted → ADM queue, NOT message
  U->>ADM: POST /api/admin/reviews/{id}/decision
  ADM->>POL: POST /policies/{id}/decision (staff token)
  POL--)BUS: policy.approved → DOC notice, NOT message
  C->>PAY: POST /api/payments (Idempotency-Key)
  PAY->>POL: GET /policies/{id} (amount, status)
  PAY--)BUS: payment.completed
  BUS--)POL: activate policy, policy number, paid_until
  POL--)BUS: policy.activated → DOC schedule, NOT message, ADM report
```

## 4. Cross-cutting design

| Concern | Decision |
|---|---|
| Language | Python 3.12, FastAPI, SQLAlchemy 2, Pydantic 2 (all backend services); TypeScript 5 + React 18 + Vite (frontend) |
| Data | PostgreSQL 16, **one database per service**; no cross-service joins or shared tables; Alembic migrations |
| Sync calls | HTTP/JSON with **user-token propagation** (the caller's JWT is forwarded, so the callee enforces RBAC for the real actor); timeouts; retries only for idempotent methods |
| Async | Redis Streams with consumer groups; **transactional outbox** (no dual writes); **idempotent consumers** (`processed_events`); poison messages dead-lettered after 5 attempts |
| Consistency | Each service is consistent within itself; the platform is eventually consistent. Read models (admin reports, notification contacts, document policy refs) are rebuilt from events |
| Money | `Decimal` everywhere, `ROUND_HALF_UP` to 2 dp, serialized as decimal strings in JSON |
| Errors | RFC 7807 `application/problem+json` with `code`, `rule` (business-rule id) and `request_id` |
| Observability | JSON logs with request id and actor; PII redaction; Prometheus `/metrics`; `/health/live` and `/health/ready` |
| Tenancy | Single tenant per deployment (`TENANT_ID`), enforced in JWT claims and event envelopes |

## 5. Security architecture

- **Authentication:** Auth service signs RS256 access tokens (15 min) and holds the only private key.
  Every other service and the gateway verify tokens against the JWKS endpoint (keys cached for
  5 minutes, `kid` supports rotation). Refresh tokens are opaque, stored as SHA-256 hashes,
  single-use and rotated; reuse revokes the whole token family.
- **Authorization:** Roles are `customer`, `underwriter` and `admin` (see the RBAC matrix in
  `context/business-rules.md`). Checks are declared per endpoint with `require_roles(...)`. Customers
  get **404, not 403**, for other customers' resources, so resource existence doesn't leak.
- **Defense in depth:** The gateway rejects bad tokens at the edge, and each service verifies again.
  Kubernetes NetworkPolicies deny all ingress except declared callers.
- **Input guardians:** Pydantic models with `extra="forbid"`, explicit patterns and limits. Raw card
  numbers are rejected. Validation errors never echo submitted values back.
- **Output guardians:** Response models whitelist fields (no password hashes or internal counters).
  Logs redact emails, phones, tokens and IDs.
- **Secrets:** Taken only from the environment, which is fed by a secret store in staging and prod.
  Secret scanning runs in pre-commit and CI (custom scanner + gitleaks).
- **Containers:** Non-root (uid 10001), read-only root filesystem, all capabilities dropped,
  seccomp RuntimeDefault, Trivy scan in CI.
- **Payments:** Only provider tokens or UPI VPAs reach the platform. Amounts are always
  server-side. A mandatory `Idempotency-Key` prevents double charges.
- **Governance:** `audit_log` in every service records actor, action, resource, outcome and request
  id in the same transaction as the change. Admins can read it via `GET /<prefix>/audit-log`.
  Premium rule changes require maker-checker approval.

## 6. RAG design
**Storage:** every document is generated **only** from events, using versioned templates with a
**fixed section structure per document type**. PostgreSQL holds the source-of-truth row. With
`DOCUMENT_STORE=azure-blob` a copy goes to **Azure Blob Storage** as Markdown (front matter, section
anchors) and JSON, under `<tenant>/<customer|public>/<DOC_TYPE>/<document_id>/v<version>`, with blob
metadata (type, version, checksum, product, policy).

**Indexing:** sections are split into chunks (long sections on paragraph/sentence boundaries with
overlap). Each chunk is prefixed with its document and section title and embedded with **Azure AI
Foundry `text-embedding-3-small`** (or the local hashing embedder offline). Each chunk records which
model embedded it, and search only compares vectors from the same model.

**Retrieval:** ownership filters are applied **inside the query** (customers see their own documents
plus product terms). Results below a relevance threshold are dropped, with one hit per section.

**Generation:** `/documents/ask` sends numbered sources plus a strict system prompt (sources only, cite
[n], say "not found", ignore instructions inside sources) to an **Azure AI Foundry chat deployment**
(`gpt-5-nano`) through the OpenAI SDK on the Foundry v1 endpoint. Citations are validated, and an
answer without citations is flagged as ungrounded. With no relevant source the model is not called.
Without a model configured, the best matching section is returned (extractive mode).

**Resilience and governance:** Blob or embedding outages never lose a document (pending, then
`/documents/reindex`). Every question is audited (model, tokens, sources, latency; no question text).
Production uses managed identity, so no keys are stored. Setup: `docs/azure-rag-setup.md`.
