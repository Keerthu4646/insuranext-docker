# Document / RAG Service – Specification

| | |
|---|---|
| Language / framework | Python 3.12, FastAPI, SQLAlchemy 2; OpenAI SDK (Azure AI Foundry v1 endpoint), azure-storage-blob, azure-identity |
| Database / storage | `document_db` (source of truth, chunks + embeddings) and **Azure Blob Storage** container `insuranext-documents` |
| Models | Azure AI Foundry: `text-embedding-3-small` (embeddings), deployment `gpt-5-nano` (answers) |
| OpenAPI | `services/document-service/specs/openapi.yaml` |
| Rules | BR-DOC-1..4 |

## Responsibility
Generates every customer-facing document from events and serves it for reading and for
retrieval-augmented generation (RAG).

## Document contract (consistency for RAG)
| Type | Trigger | Section ids (fixed order) |
|---|---|---|
| QUOTE | `quote.created` | summary, parties, coverage, premium, validity, terms |
| NOTICE | `policy.approved` / `policy.rejected` | summary, decision, next_steps, contact |
| POLICY_SCHEDULE | `policy.activated` | summary, parties, coverage, period, premium, payment, terms, contact |
| RECEIPT | `payment.completed` | summary, payment, policy, contact |
| PRODUCT_TERMS | seeded per product | overview, coverage, exclusions, waiting_periods, claims, cancellation |

Each document has: `meta` (document_id, doc_type, schema_version, template_version, version, tenant,
product, customer_id, policy_id, quote_id, generated_at, language), `sections[]`, rendered Markdown
with YAML front matter and `{#section-id}` anchors, and a SHA-256 checksum over meta and sections.
Section structure is enforced by a guardian assertion at generation time.

## Architecture & security
- Documents are never hand-edited. Wording changes bump `TEMPLATE_VERSION`, and old documents keep
  their version.
- Chunk = one section, prefixed with document and section title. Embedded with
  `HashingEmbedder` (local, deterministic, no data leaves the platform). Swap in a hosted model via
  `EMBEDDER` (Q6).
- **Ownership is enforced inside the retrieval query** (customers: own documents + PRODUCT_TERMS;
  staff: all), never by post-filtering.
- Every hit carries a citation. `/documents/rag-context` returns numbered passages plus grounding
  instructions for an LLM.
- Searches are audited (query length, filters, returned document ids; no query text).

## RAG pipeline (Azure)
| Stage | Component | Setting |
|---|---|---|
| Store | `storage.py` → Azure Blob (`.md` + `.json` + metadata) | `DOCUMENT_STORE=azure-blob` |
| Chunk | `chunking.py` (section = chunk; long sections split with overlap) | `CHUNK_MAX_CHARS`, `CHUNK_OVERLAP_CHARS` |
| Embed | `embedding.py` → Foundry `text-embedding-3-small` | `EMBEDDER=azure-openai` |
| Retrieve | `domain.search` (ownership filter in SQL, same-model vectors, threshold, one hit per section) | `RAG_MIN_SCORE`, `RAG_TOP_K` |
| Generate | `assistant.py` + `llm.py` → Foundry chat deployment | `LLM_PROVIDER=azure-openai`, `AZURE_OPENAI_CHAT_DEPLOYMENT` |
| Guard | citation validation, not-found path, prompt-injection rule, audit | BR-DOC-5..8 |

## API
<!-- BEGIN:api -->
| Method | Path | Summary | Auth |
|---|---|---|---|
| GET | `/documents/audit-log` | List audit entries (admin) | Bearer JWT |
| GET | `/documents` | List documents (own + product terms for customers) | Bearer JWT |
| POST | `/documents/search` | Semantic search over documents (RAG retrieval) | Bearer JWT |
| POST | `/documents/rag-context` | Grounding context bundle for an LLM | Bearer JWT |
| POST | `/documents/ask` | Ask a question; answer generated from your documents with citations (RAG) | Bearer JWT |
| GET | `/documents/rag-status` | Which storage and models the RAG pipeline is using | Bearer JWT |
| POST | `/documents/reindex` | Re-embed chunks and upload missing documents to Blob (admin) | Bearer JWT |
| GET | `/documents/{document_id}` | Get structured document | Bearer JWT |
| GET | `/documents/{document_id}/markdown` | Rendered markdown with front matter | Bearer JWT |
| POST | `/documents/{document_id}/summary` | Plain-language AI summary of one document, with section citations | Bearer JWT |
| GET | `/documents/{document_id}/pdf` | Download the document as a branded PDF | Bearer JWT |
<!-- END:api -->

## Data model
<!-- BEGIN:data -->
- **documents**: `id` (PK), `doc_type`, `schema_version`, `template_version`, `version`, `customer_id`, `policy_id`, `quote_id`, `product`, `title`, `meta`, `sections`, `markdown`, `checksum`, `source_event_id`, `storage_path`, `created_at`
- **policy_refs**: `policy_id` (PK), `customer_id`, `product`, `policy_number`, `insured_name`
- **chunks**: `id` (PK), `document_id`, `section_id`, `section_title`, `text`, `chunk_index`, `embedding`, `embedding_model`, `doc_type`, `product`, `customer_id`, `policy_id`
- *Platform tables in every service DB:* `outbox_events`, `processed_events`, `audit_log`
<!-- END:data -->

## Events
Consumes `quote.created`, `policy.submitted` (reference data), `policy.approved/rejected/activated`,
`payment.completed`. Produces `document.generated`.

## Acceptance criteria
- **AC-DOC-1** Activation generates a POLICY_SCHEDULE with the fixed section order, metadata, a verifiable checksum and Markdown front matter; emits `document.generated`.
- **AC-DOC-2** All generated types follow their section contract, and receipts reference the policy number.
- **AC-DOC-3** Search never returns another customer's documents, and direct reads return 404.
- **AC-DOC-4** A natural-language question returns the right section with a complete citation.
- **AC-DOC-5** A motor claim question ranks the MOTOR `claims` section first.
- **AC-DOC-6** The RAG context bundle has numbered passages, citations and instructions.
- **AC-DOC-7** A duplicate event doesn't duplicate documents.
- **AC-DOC-8** With Azure Blob enabled, every document is stored as `.md` and `.json` under `<tenant>/<customer|public>/<TYPE>/<id>/v<n>` with metadata, and `storage_path` is returned.
- **AC-DOC-9** Markdown is served from Blob when stored there.
- **AC-DOC-10** A Blob outage never loses a document; reindex uploads it later.
- **AC-DOC-11** Failed embeddings are stored as pending, and reindex (admin only) completes them.
- **AC-DOC-12** Vectors from different embedding models are never compared; reindex migrates them.
- **AC-DOC-13** `/documents/ask` returns an answer with validated citations, using a prompt that contains only numbered sources and the rules.
- **AC-DOC-14** Other customers' documents never reach the model.
- **AC-DOC-15** With no relevant source, the answer is "not found" and the model is not called.
- **AC-DOC-9** Product terms have 13 fixed sections (template 1.1, incl. limits, add-ons, claim documents, renewal, complaints, FAQ, glossary); superseded versions are neither listed nor searchable (BR-DOC-9).
- **AC-DOC-16** `POST /documents/{id}/summary` returns a headline and 4-7 points; every AI point cites a section and invalid or missing citations are removed (BR-DOC-10).
- **AC-DOC-17** Repeating a summary for the same document version is served from cache without calling the model.
- **AC-DOC-18** If the model fails, the summary falls back to extractive instead of an error.
- **AC-DOC-19** Summaries follow document access rules (other customers get 404) and work without any model.
- **AC-DOC-20** `GET /documents/{id}/pdf` returns a branded A4 PDF named after the document; other customers get 404 (BR-DOC-11).
- **AC-DOC-21** Long product terms render as multi-page PDFs.
- **AC-AI-1** Prompt-injection questions are rejected (422 `prompt_injection`, rule BR-AI-2) before retrieval; the model is not called.
- **AC-AI-2** Junk, non-text and oversized questions are rejected.
- **AC-AI-3** PAN, card and Aadhaar numbers in a question are redacted before the model and reported in `guardrails`.
- **AC-AI-4** Records of another customer never reach the model even if retrieval misbehaves; the block is audited (`document.access_denied`).
- **AC-AI-5** An answer with an amount that is not in the sources is replaced by the source passage (`output:unsupported_amount`).
- **AC-AI-6** Promises of approval/payment and unknown policy or claim numbers are blocked.
- **AC-AI-7** A fully supported, cited answer passes unchanged with no flags.
- **AC-AI-8** Guardrail functions: Luhn/Verhoeff-checked redaction, sources-aware keep list, Indian number formats.
- **AC-AI-9** Reads of a customer's document are logged; other customers' attempts (document and PDF) are audited as DENIED.
- **AC-DOC-27** Claim text containing instructions never reaches the model; the claim check falls back to the policy wording (`input:injection`).
- **AC-DOC-28** Claim-check statements are validated: unknown verdict → NEEDS_REVIEW, promises removed, unsupported amounts and unknown references dropped, Aadhaar numbers redacted.
- Also tested: invalid citation numbers are removed; an uncited answer is flagged `grounded=false`; a model outage gives 502 `assistant_unavailable`; extractive mode without a model; audit without question text; exact Azure requests (v1 URL, deployment, auth, `max_completion_tokens`, batching); Foundry Local endpoint.
