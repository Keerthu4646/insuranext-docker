# RAG on Azure: Blob Storage + Azure AI Foundry

This guide connects the InsuraNext RAG pipeline to Azure. You can follow it in the Azure portal while
the app keeps running locally in Docker.

```
Event (quote, approval, activation, payment)
  -> document generated from a template (PostgreSQL = source of truth)
  -> copy stored in Azure Blob Storage (.md + .json, with metadata)
  -> split into chunks -> embedded with Azure AI Foundry (text-embedding-3-small)
Question (POST /api/documents/ask)
  -> question embedded -> search ONLY the caller's documents + product terms
  -> numbered sources -> Azure AI Foundry chat model (deployment "gpt-5-nano")
  -> citations checked -> answer + sources shown in "Ask InsuraNext"
```

Everything is controlled by settings in `.env`. With the defaults, the app runs without Azure.

| Setting | Local (default) | Azure |
|---|---|---|
| `DOCUMENT_STORE` | `database` | `azure-blob` |
| `EMBEDDER` | `hashing` | `azure-openai` |
| `LLM_PROVIDER` | `none` (shows best matching section) | `azure-openai` |

---

## 0. Cost (read first)

- **Blob Storage** for these documents costs almost nothing (kilobytes of text).
- **Embeddings and chat** are billed per token. A demo with a few hundred questions on a small model
  (for example gpt-5-mini) and text-embedding-3-small costs very little. Check current prices on the
  Azure OpenAI pricing page before you start.
- **Free options:** *Azure for Students* gives credits without a credit card. **Foundry Local** runs a
  model on your own PC for free (section 7).
- **Avoid "managed compute" deployments** (screens that ask you to choose a GPU / VM size). They are billed
  per hour even when idle. `gpt-oss-20b` in Azure needs managed compute, so don't deploy it there.

---

## 1. Resource group

Portal: **Resource groups → Create** → name `rg-insuranext` → region **Central India** (or East US 2 /
Sweden Central if a model is not offered in your region) → **Create**.

PowerShell (Azure CLI, optional):
```powershell
az login
az group create --name rg-insuranext --location centralindia
```

## 2. Storage account (documents)

Portal: **Create a resource → Storage account**
- Resource group `rg-insuranext`, name e.g. `stinsuranextdocs` (lowercase letters and numbers, globally unique)
- Performance **Standard**, Redundancy **LRS** → **Review + create** → **Create**
- When finished: **Security + networking → Access keys → Show → copy "Connection string" (key1)**

You don't need to create a container: the app creates `insuranext-documents` on start.

PowerShell (optional):
```powershell
az storage account create -g rg-insuranext -n stinsuranextdocs -l centralindia --sku Standard_LRS --kind StorageV2 --min-tls-version TLS1_2 --allow-blob-public-access false
az storage account show-connection-string -g rg-insuranext -n stinsuranextdocs -o tsv
```

## 3. Azure AI Foundry: deploy two models

Go to **https://ai.azure.com** → your Foundry project → **Models + endpoints → + Deploy model → Deploy base model**.

| What | Model | Deployment name (type exactly) | Deployment type |
|---|---|---|---|
| Embeddings | `text-embedding-3-small` | `text-embedding-3-small` | Standard / Global Standard |
| Answers | a current chat model from **Direct from Azure**, e.g. `gpt-5-mini` (or `gpt-4.1-mini` if your region still offers it) | `gpt-5-nano` | Global Standard |

- If you see a **quota** error, lower *Tokens per minute* (10K–30K is plenty).
- If a model shows **deprecated**, pick another one; the app only uses the deployment *name*.

Then copy from the deployment page (or project **Overview**):
- **Endpoint**: `https://<your-resource>.openai.azure.com/` (a `...services.ai.azure.com/` endpoint also works)
- **Key 1**

PowerShell (optional):
```powershell
az cognitiveservices account deployment create -g rg-insuranext -n <foundry-resource> --deployment-name text-embedding-3-small --model-name text-embedding-3-small --model-format OpenAI --model-version 1 --sku-name GlobalStandard --sku-capacity 30
az cognitiveservices account keys list -g rg-insuranext -n <foundry-resource>
```

## Shortcut (Windows): one script does steps 4-6

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\scripts\windows\setup-azure-rag.ps1
```
It asks for the Foundry key and the storage connection string (typed hidden), writes `.env`, rebuilds,
re-indexes and asks a test question. Options: `-ChatDeployment <name>`, `-Endpoint <url>`, `-NoBlob`.

## 4. Put the values in `.env`

Open `.env` in the project folder (`notepad .env`) and change these lines:

```
DOCUMENT_STORE=azure-blob
AZURE_STORAGE_CONNECTION_STRING=<connection string from step 2>
EMBEDDER=azure-openai
LLM_PROVIDER=azure-openai
AZURE_OPENAI_ENDPOINT=https://<your-resource>.openai.azure.com/
AZURE_OPENAI_API_KEY=<Key 1 from step 3>
AZURE_OPENAI_EMBEDDING_DEPLOYMENT=text-embedding-3-small
AZURE_OPENAI_CHAT_DEPLOYMENT=gpt-5-nano
```

Rules: no quotes, no spaces around `=`, and **never commit `.env`** (it is already in `.gitignore`).
If `.env` has no such lines yet, copy them from `config/env/.env.dev.example`.

## 5. Restart the document service

```powershell
cd <project folder>
docker compose up -d --build document-service gateway
docker compose logs --tail 30 document-service
```
The log must not show errors. Check what the pipeline is using:
```powershell
$admin = Invoke-RestMethod -Method Post -Uri http://localhost:3000/api/auth/login -ContentType "application/json" -Body '{"email":"admin@insuranext.example","password":"ChangeMe-Admin1"}'
$h = @{ Authorization = "Bearer $($admin.access_token)" }
Invoke-RestMethod -Uri http://localhost:3000/api/documents/rag-status -Headers $h
```
Expected: `embedding_model = azure-openai:text-embedding-3-small`, `answer_model = azure-openai:gpt-5-nano`,
`document_store = azure-blob`, `answers = ai`.

## 6. Re-index existing documents (one time)

Documents created before the switch were embedded with the local embedder and are not in Blob yet.
This copies them to Blob and re-embeds them with Azure:
```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:3000/api/documents/reindex -Headers $h -ContentType "application/json" -Body '{}'
```
Expected: `chunks_pending = 0` and `documents_missing_in_store = 0`. Run it again if it reports an
error halfway (progress is kept). Re-running is always safe.

**Verify:**
- Azure portal → storage account → **Containers → insuranext-documents** → folders
  `insuranext/<customer-id>/<DOC_TYPE>/<document-id>/v1.md` and `.json`, with metadata.
- Web app → sign in as a customer → **Documents → Ask InsuraNext** → ask *"Is there a waiting period for
  existing conditions?"*. You get an answer with a numbered source and the note *"Answer written by AI"*.

## 7. Free alternative: Foundry Local (model on your own PC)

1. `winget install Microsoft.FoundryLocal`
2. `foundry model run phi-4-mini` (gpt-oss-20b locally needs an NVIDIA GPU with 16 GB VRAM)
3. `foundry service status` → note the address, e.g. `http://localhost:5272`
4. In `.env`:
   ```
   LLM_PROVIDER=azure-openai
   AZURE_OPENAI_ENDPOINT=http://host.docker.internal:5272/v1
   AZURE_OPENAI_API_KEY=
   AZURE_OPENAI_CHAT_DEPLOYMENT=<model id shown by "foundry model list", e.g. phi-4-mini-...>
   EMBEDDER=hashing
   ```
   (`host.docker.internal` lets the container reach your PC. Foundry Local has no embeddings API, so
   keep `EMBEDDER=hashing`, or use Azure embeddings from step 3.)
5. `docker compose up -d document-service`
6. The port can change when Foundry Local restarts; update `.env` if it does.

## 8. Production (Kubernetes): no keys, managed identity

- Give the document-service pod a **workload identity** (managed identity).
- Assign roles: **Storage Blob Data Contributor** on the storage account, and **Cognitive Services
  OpenAI User** on the Foundry resource.
- Use `AZURE_STORAGE_ACCOUNT_URL=https://<account>.blob.core.windows.net` instead of the connection
  string, and leave `AZURE_OPENAI_API_KEY` empty. The app then signs in with `DefaultAzureCredential`.
- These settings are already in `deploy/helm/insurance-platform/values-staging.yaml` and `values-prod.yaml`.
- Recommended: private endpoints for Storage and Foundry, and diagnostic logs to Log Analytics.

## 9. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `rag-status` still shows `hashing` / `none` | `.env` not saved, or the container wasn't recreated. Run `docker compose up -d --force-recreate document-service` |
| Ask returns **502 "assistant temporarily unavailable"** | Wrong endpoint, key or deployment name. Check `docker compose logs document-service` for 401/404 |
| 404 from Azure | Deployment name doesn't match `AZURE_OPENAI_CHAT_DEPLOYMENT` / `AZURE_OPENAI_EMBEDDING_DEPLOYMENT` |
| 429 from Azure | Tokens-per-minute quota too low; raise it on the deployment |
| Answers always "I couldn't find this" | Run step 6 (reindex). If it still happens, lower `RAG_MIN_SCORE` (default 0.25 for Azure embeddings), e.g. `RAG_MIN_SCORE=0.2` |
| Documents missing in Blob | Wrong connection string, or storage was unreachable. Fix it, then run step 6 |
| Unexpected costs | Delete any **managed compute** deployment; keep only Standard / Global Standard deployments |
