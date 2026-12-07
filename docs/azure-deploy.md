# Deploy InsuraNext to Azure (Container Apps + AI Foundry)

One script deploys the whole platform from your Windows PC:

```powershell
.\scripts\windows\deploy-azure.ps1
```

## What gets created

```
                Internet
                   |
            https://frontend.<random>.azurecontainerapps.io     (only public endpoint)
                   |
   Container Apps environment  "insuranext-env"
   +---------------------------------------------------------------------+
   | frontend (nginx) --/api--> gateway --> auth / customer / premium /  |
   |                                        policy / payment /           |
   |                                        notification / admin /       |
   |                                        document-service             |
   | redis (internal TCP 6379, event bus)                                |
   +---------------------------------------------------------------------+
          |                         |                          |
   PostgreSQL Flexible Server   Storage account (Blob)     Azure AI Foundry (yours)
   8 databases, 1 per service   insuranext-documents       text-embedding-3-small + gpt-5-nano
```

| Resource | Name | Approx. cost |
|---|---|---|
| Resource group | `insuranext-rg` | free |
| Container Registry (Basic) | `insuranext<suffix>` | ~$5/month |
| PostgreSQL Flexible Server, Burstable B1ms, 32 GB | `insuranext-pg-<suffix>` | ~$15-20/month |
| Storage account (LRS) | `insuranext<suffix>` | cents |
| Container Apps: 11 apps, 1 replica each | `insuranext-env` | consumption plan, roughly $1-3/day while running |
| AI Foundry | your existing resource | pay per token |

Delete everything when the demo is over: `az group delete -n insuranext-rg --yes --no-wait`

## Before you run it (one time)

1. **Azure CLI**: `winget install -e --id Microsoft.AzureCLI`, then open a **new** PowerShell window and check `az version`.
2. **Docker Desktop** running (the images are built on your PC and pushed to Azure;
   student / free-trial subscriptions can't use `az acr build`).
3. **Foundry deployments** exist in your Foundry resource (Foundry portal > Models + endpoints):
   - `text-embedding-3-small` (embeddings)
   - `gpt-5-nano` (chat model: **gpt-5-nano** (cheapest) or gpt-5-mini; gpt-4o/4.1 families are deprecated)
4. **Foundry key** in your local `.env` as `AZURE_OPENAI_API_KEY=...` (written by `setup-azure-rag.ps1`).
   If it isn't there, the script asks for it with hidden input. Never commit it or paste it in chat.

## Run

```powershell
cd <your folder>\insurance-platform
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\scripts\windows\deploy-azure.ps1
```

The script prints 9 stages. First run: about 20-30 minutes (Postgres takes the longest). At the end it prints
the public URL. The admin login is `admin@insuranext.example`; the generated password is in
`.secrets\azure-deploy.json` (`adminPassword`). That folder is git-ignored.

### Options

| Option | When to use |
|---|---|
| `-Location eastus` | Your subscription doesn't allow `centralindia` ("RequestDisallowedByAzure" / policy error) |
| `-PostgresLocation southeastasia` | Postgres says "location is restricted for provisioning" |
| `-SkipBuild` | Redeploy config only, re-using the images pushed last time |
| `-ChatDeployment my-chat -EmbeddingDeployment my-embed` | Your Foundry deployment names differ |
| `-SkipFoundryCheck` | Skip the model test calls |
| `-NoAI` | $0 AI cost: no Foundry calls; documents use built-in search and answers are cited passages instead of LLM-written text |

Re-running the script is safe: it re-uses existing resources and rolls the apps to the new images.

## How the pieces are wired

- Every service gets `DATABASE_URL` (its own database, `sslmode=require`) as a Container Apps **secret**.
- `ENVIRONMENT=staging`, so the auth service refuses to start without `JWT_PRIVATE_KEY`, which is a secret
  generated once by the script.
- Services call each other by app name over internal ingress (`http://policy-service`); only the frontend is public.
  Nginx forwards `/api/*` to `http://gateway` (`API_UPSTREAM` variable in the frontend image).
- document-service: `DOCUMENT_STORE=azure-blob` with the storage connection string, `EMBEDDER=azure-openai`
  and `LLM_PROVIDER=azure-openai` with your Foundry endpoint and key (secret). The `/documents/ask` answers come
  from your `gpt-5-nano` deployment; citations come from the chunks embedded with `text-embedding-3-small`.
- Database migrations run when each service starts (one replica each).

## Check it works

1. Open the URL, sign in as admin, look at the Admin pages.
2. Register a customer, get a quote, buy a policy, open **Documents** and ask "What does my policy exclude?".
   The answer should cite sections of your policy document.
3. Storage account > Containers > `insuranext-documents`: the uploaded documents are there.
4. RAG status (as admin): `GET /api/documents/rag-status` shows `azure-openai` for embedder and LLM.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `az` not recognized | Install the Azure CLI and open a new PowerShell window |
| `TasksOperationsNotAllowed` | You ran `az acr build` by hand; the script builds locally instead |
| Not ready after 10 minutes | `az containerapp logs show -n auth-service -g insuranext-rg --tail 100` (try each service) |
| Postgres "location is restricted" | Re-run with `-PostgresLocation <other region>` |
| Answers say "extractive" / no AI answer | `az containerapp logs show -n document-service -g insuranext-rg --tail 100`; check deployment names and that the key is valid |
| Changed the Foundry key | Update `AZURE_OPENAI_API_KEY` in `.env`, re-run with `-SkipBuild` |
| Want to stop paying | `az group delete -n insuranext-rg --yes --no-wait` |
