# Open Questions & Recorded Assumptions

Agents: if your task touches one of these, **do not change the assumption silently** — ask the
product owner. Each assumption is implemented as configuration so it can be changed without code.

| # | Question | Assumption implemented | Where to change |
|---|---|---|---|
| Q1 | Actuarially approved base rates, age bands, loadings? | Illustrative seed rule set v1 (`premium-formulas.md`). | Admin UI → new rule set |
| Q2 | Jurisdiction, currency, tax? | India, INR, GST 18%. | `tenant-context.yaml`, rule set |
| Q3 | Is KYC verification required before purchase? | No – profile required, KYC is informational. | `POLICY_REQUIRE_KYC=true` |
| Q4 | Real payment gateway (Razorpay/Stripe/PayU)? | Mock provider with tokens; adapter interface `PaymentProvider`. | `payment-service/app/providers.py` |
| Q5 | Real email/SMS provider? | Console/log provider; SMTP adapter available. | `NOTIFICATION_EMAIL_PROVIDER` |
| Q6 | Embedding / answer model for RAG? | **Decided:** Azure AI Foundry, `text-embedding-3-small` + chat deployment `gpt-5-nano`; documents stored in Azure Blob Storage. Local hashing embedder and extractive answers remain the offline default. | `.env` RAG settings, `docs/azure-rag-setup.md` |
| Q7 | Do all policies require manual review? | Yes. | `POLICY_AUTO_APPROVE_MAX_SI` (0 = off) |
| Q8 | Claims management in scope? | No – not in the requirements. | – |
| Q9 | Installment collection reminders / lapse? | Not automated; `paid_until` is tracked. | future `policy-service` job |
| Q10 | Cloud provider? | Cloud-agnostic Kubernetes (Helm) + container registry (GHCR). | `deploy/helm` |
