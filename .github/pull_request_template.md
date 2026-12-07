## What & why
<!-- Link the approved spec change (docs/specs/...) and the business rule IDs (BR-...) affected -->

## Review checkpoints (all must be ticked before merge)
- [ ] **Spec first:** the spec / OpenAPI change was approved before code (`make spec` regenerated, contract tests pass)
- [ ] **Context:** no new domain term, formula or rule invented – anything missing was asked and recorded in `context/open-questions.md`
- [ ] **Tests:** acceptance criteria covered (test names reference `AC-...`), coverage ≥ 80%
- [ ] **Events:** event payload changes are additive or versioned; `contracts/events.yaml` updated
- [ ] **Data:** migration included, reversible, reviewed by DBA (if schema changed)
- [ ] **Security:** RBAC checked for every new endpoint; no secrets/PII in code or logs; inputs validated with `extra="forbid"`
- [ ] **Audit:** state changes call `record_audit`
- [ ] **AI-generated code:** reviewed line-by-line by a human; SKILL.md conventions followed

## Deployment notes
<!-- config/env changes, feature flags, rollback plan -->
