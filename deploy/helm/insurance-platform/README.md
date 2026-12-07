# Helm chart – insurance-platform

Cloud-agnostic chart (EKS / GKE / AKS). Postgres and Redis are **managed services** (RDS/Cloud SQL/Azure
Database for PostgreSQL; ElastiCache/Memorystore/Azure Cache) – one database per service.

## Secrets (never in values files)
Create `insurance-platform-secrets` with External Secrets Operator (recommended) or sealed-secrets:

| Key | Used by |
|---|---|
| `DATABASE_URL_AUTH` … `DATABASE_URL_DOCUMENT`, `DATABASE_URL_CLAIMS` | each service (`postgresql+psycopg://user:pass@host:5432/<svc>_db?sslmode=require`) |
| `REDIS_URL` | all services + gateway (`rediss://...` in cloud) |
| `JWT_PRIVATE_KEY` | auth-service (RS256 PEM, rotate via new `JWT_KID`) |
| `KYC_ID_PEPPER` | customer-service (long random value; keyed hash of KYC ID numbers - never rotate without re-hashing) |
| `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD` | auth-service first start only |

## Install
```bash
helm upgrade --install insurance deploy/helm/insurance-platform \
  -n insurance --create-namespace \
  -f deploy/helm/insurance-platform/values-staging.yaml \
  --set global.imageRegistry=ghcr.io/<org>/insurance --set global.imageTag=<git-sha> \
  --atomic --timeout 10m
```
What you get: Deployments (non-root, read-only FS, dropped capabilities), Services, PDBs, optional HPAs,
pre-upgrade migration Jobs per service, default-deny NetworkPolicies with explicit caller allow-lists,
and one Ingress (`/api` → gateway, `/` → frontend).
