# CI/CD pipeline (GitHub Actions)

File: `.github/workflows/pipeline.yml`. It replaces the automatic runs of `ci.yml` and `cd.yml`
(both are kept, but now run only when started by hand).

```
 push / pull request
        │
        ▼
 ┌─────────────┐   ┌──────────────────────────────┐   ┌──────────────────────┐   ┌─────────────────────┐
 │ 1. Quality  │──▶│ 2. Tests (in parallel)       │──▶│ 3. Containers        │──▶│ 4. Publish          │
 │ lint, format│   │ 10 service suites + DB       │   │ docker compose build │   │ 11 images →         │
 │ secret scan │   │   migrations on PostgreSQL   │   │ start full stack     │   │ Docker Hub          │
 │ architecture│   │ end-to-end (in-process)      │   │ smoke test via       │   │ (main + v* tags     │
 │ API specs   │   │ frontend lint/type/test/build│   │ gateway :8081        │   │  only)              │
 └─────────────┘   └──────────────────────────────┘   └──────────────────────┘   └─────────────────────┘
```

| Event | Stages that run | Images pushed as |
|---|---|---|
| Pull request | 1, 2, 3 | nothing (PRs never publish) |
| Push to `main` | 1, 2, 3, 4 | `<user>/<service>:latest` and `:sha-<commit>` |
| Tag `v1.2.0` | 1, 2, 3, 4 | `:1.2.0`, `:1.2` and `:sha-<commit>` |
| Manual (Actions tab → pipeline → Run workflow) | 1, 2, 3 (+4 on main) | as above |

An image is only published if every test and the full-stack smoke test passed.

## One-time setup

GitHub → your repository → **Settings → Secrets and variables → Actions**:

| Type | Name | Value |
|---|---|---|
| Variables tab | `DOCKERHUB_USERNAME` | your Docker Hub username, e.g. `keerthana100505` |
| Secrets tab | `DOCKERHUB_TOKEN` | a Docker Hub access token with **Read & Write** permission |

Without these, stages 1–3 still run; stage 4 stops with a message telling you what to set.

## Releasing a version

```powershell
git tag v1.0.0
git push origin v1.0.0
```

## Where to look

- **Actions** tab: every run, each job's log. A red job shows exactly which step failed.
- Pull requests show a ✅/❌ check per job.
- Docker Hub: `https://hub.docker.com/u/<user>`; each image has `latest`, `sha-…` and version tags.
- The publish job prints a vulnerability report (Trivy) for every image; it is informational and does
  not block the release.

## Reproducing a stage locally

```powershell
ruff check . ; ruff format --check . ; python harness/check_secrets.py ; python scripts/export_openapi.py --check
cd services/policy-service ; pytest -q --cov=app --cov-fail-under=80 ; cd ../..
pytest -q tests/e2e
Copy-Item config/env/.env.dev.example .env ; docker compose up -d --build --wait ; python scripts/smoke_e2e.py --base-url http://localhost:8081
```

If `OpenAPI specs match the code` fails after you change an API: run `python scripts/export_openapi.py`
and commit the updated `services/*/specs/openapi.yaml` files (after the spec change is approved).
