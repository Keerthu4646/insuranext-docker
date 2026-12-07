# Spec-Driven Development Workflow

```
 1. Context      context/*.md, contracts/events.yaml          ← domain truth (glossary, rules, formulas, events)
 2. Spec         docs/specs/<svc>.md + specs/openapi.yaml      ← architecture, API, data model, ACs
 3. APPROVAL     PR reviewed by product owner + architect      ← checkpoint 1 (harness/governance.md)
 4. Generate     agent loads SKILL.md + context + spec → code + tests (test_ac_* per AC)
 5. Verify       pytest (unit/integration/contract), e2e, ruff, architecture + secret checks
 6. Review       CODEOWNERS + PR checklist                     ← checkpoint 2–5
 7. Release      CD → staging (smoke) → production (approval)  ← checkpoint 6
```

## Changing an API
1. Update `docs/specs/<svc>.md` (narrative + ACs) and the Pydantic/FastAPI declaration.
2. `python scripts/export_openapi.py` regenerates `services/<svc>/specs/openapi.yaml`. Review the YAML diff as the contract change.
3. `python scripts/gen_spec_tables.py` refreshes the API and data tables inside the spec.
4. Get the spec PR approved, then implement and test. CI fails if code and the committed spec differ (`--check`).

## Changing an event
Additive fields only within a version. Update `context/event-catalog.md` and `contracts/events.yaml`
first. The e2e test validates every produced event against the contract.

## Changing premium rules
Not a code change: an admin creates a new rule-set version in the back office, and a second admin
activates it (maker-checker). Code changes to the formula **shape** need an actuarial-reviewed update
to `context/premium-formulas.md` and its golden tests first.
