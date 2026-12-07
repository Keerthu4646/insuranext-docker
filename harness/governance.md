# Governance – Review Checkpoints

## Branch protection on `main` (configure in GitHub → Settings → Branches)
- Require a pull request with **2 approvals**, including **Code Owners** (`.github/CODEOWNERS`).
- Required status checks: `Guardians`, `Tests – <every service>`, `In-process end-to-end + event contracts`,
  `Frontend`, `Helm lint + Kubernetes schema validation`, `Build & scan image – <every image>`.
- Dismiss stale approvals on new commits; require linear history; block force pushes; require signed commits.

## Checkpoints
| # | Checkpoint | Who | Evidence |
|---|---|---|---|
| 1 | Spec approval (architecture, OpenAPI, data model, ACs) | Product owner + architect | Approved PR touching `docs/specs/`, `services/*/specs/`, `context/` **before** the code PR |
| 2 | Code review | Code owners | PR checklist ticked; CI green |
| 3 | Security review | `@security` (auth, payment, shared lib, harness, deploy) | CODEOWNERS approval |
| 4 | Data review | `@dba` for migrations | CODEOWNERS approval |
| 5 | Actuarial review | `@actuarial` for premium logic and rule-set seeds | CODEOWNERS approval |
| 6 | Production release | Release manager | GitHub Environment `production` approval |

## AI-assisted changes
- An agent must load the SKILL.md and context files (see `AGENTS.md`) before generating code.
- Missing information goes into `context/open-questions.md` as a question; guessed values are rejected in review.
- AI-generated code gets the same review as human code. Reviewers confirm the AC → test mapping.
