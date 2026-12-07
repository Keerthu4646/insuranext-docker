<#
.SYNOPSIS
  Deploys InsuraNext (all microservices + frontend + RAG) to Azure Container Apps.

  What it creates in one resource group:
    - Azure Container Registry (Basic)          images built on THIS PC and pushed (works on student/trial subscriptions)
    - Azure Database for PostgreSQL Flexible     one server (Burstable B1ms), 8 databases - one per service
    - Storage account                            Blob container for documents (RAG)
    - Container Apps environment                 redis + 8 services + gateway (internal) + frontend (public URL)
  The AI models stay in your existing Azure AI Foundry resource (embeddings + chat deployments).

  Safe to re-run: existing resources are reused, apps are updated to the new images.
  Generated passwords and the JWT signing key are kept in .secrets\azure-deploy.json (git-ignored).

.EXAMPLE
  .\scripts\windows\deploy-azure.ps1
  .\scripts\windows\deploy-azure.ps1 -Location eastus
  .\scripts\windows\deploy-azure.ps1 -SkipBuild            # redeploy the last pushed images
  .\scripts\windows\deploy-azure.ps1 -PostgresLocation southeastasia
  .\scripts\windows\deploy-azure.ps1 -NoAI                 # no Foundry models, no AI cost
#>
param(
    [string]$ResourceGroup = "insuranext-rg",
    [string]$Location = "centralindia",
    [string]$PostgresLocation = "",
    [string]$FoundryEndpoint = "",
    [string]$ChatDeployment = "",
    [string]$EmbeddingDeployment = "",
    [string]$AdminEmail = "admin@insuranext.example",
    [switch]$SkipBuild,
    [switch]$SkipFoundryCheck,
    [switch]$SkipSmokeTest,
    [switch]$NoAI   # $0 AI cost: built-in search + extractive answers with citations, no Foundry calls
)
. "$PSScriptRoot\_common.ps1"
# Native tools (az, docker) write progress to stderr; Windows PowerShell 5.1 would turn that into errors.
$ErrorActionPreference = "Continue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Set-Location $Root

$Services = @("auth-service", "customer-service", "premium-service", "policy-service", "payment-service",
              "notification-service", "admin-service", "document-service", "claims-service")
$Databases = @{
    "auth-service" = "auth_db"; "customer-service" = "customer_db"; "premium-service" = "premium_db";
    "policy-service" = "policy_db"; "payment-service" = "payment_db"; "notification-service" = "notification_db";
    "admin-service" = "admin_db"; "document-service" = "document_db"; "claims-service" = "claims_db"
}
$StatePath = Join-Path $Root ".secrets\azure-deploy.json"

function Step([string]$Text) { Write-Host ""; Write-Host "== $Text" -ForegroundColor Cyan }

function Invoke-Az {
    # Runs az with the given arguments; throws on failure; returns stdout (trimmed).
    $out = & az @args
    if ($LASTEXITCODE -ne 0) { throw "az $($args -join ' ') failed (exit $LASTEXITCODE). See the message above." }
    if ($null -eq $out) { return "" }
    return (($out | Out-String).Trim())
}

function New-RandomString([int]$Length, [string]$Chars) {
    $bytes = New-Object byte[] $Length
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    -join ($bytes | ForEach-Object { $Chars[$_ % $Chars.Length] })
}

function Read-Secret([string]$Prompt) {
    $secure = Read-Host $Prompt -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr).Trim() }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}

function Get-DotEnvValue([string]$Name) {
    if (-not (Test-Path .\.env)) { return "" }
    foreach ($line in Get-Content .\.env) {
        if ($line.StartsWith("$Name=")) { return $line.Substring($Name.Length + 1).Trim() }
    }
    return ""
}

function Save-State($State) {
    New-Item -ItemType Directory -Force -Path (Split-Path $StatePath) | Out-Null
    $State | ConvertTo-Json -Depth 5 | Set-Content -Path $StatePath -Encoding ascii
}

function EnvVar([string]$Name, [string]$Value) { @{ name = $Name; value = $Value } }
function SecretEnv([string]$Name, [string]$SecretName) { @{ name = $Name; secretRef = $SecretName } }

function Deploy-App {
    param(
        [string]$Name, [string]$Image, [hashtable]$Ingress, [object[]]$EnvVars, [object[]]$Secrets = @(),
        [string]$Cpu = "0.25", [string]$Memory = "0.5Gi", [object[]]$ContainerArgs = $null
    )
    $allSecrets = @(@{ name = "acr-password"; value = $script:AcrPassword }) + $Secrets
    $container = [ordered]@{
        name = $Name; image = $Image; env = $EnvVars
        resources = [ordered]@{ cpu = [double]$Cpu; memory = $Memory }
    }
    if ($ContainerArgs) { $container.args = $ContainerArgs }
    $spec = [ordered]@{
        location = $Location
        type = "Microsoft.App/containerApps"
        properties = [ordered]@{
            managedEnvironmentId = $script:EnvId
            configuration = [ordered]@{
                activeRevisionsMode = "Single"
                ingress = $Ingress
                registries = @(@{ server = $script:AcrServer; username = $script:AcrUser; passwordSecretRef = "acr-password" })
                secrets = $allSecrets
            }
            template = [ordered]@{
                containers = @($container)
                # Exactly one replica: event consumers must always run, and migrations run once at start-up.
                scale = [ordered]@{ minReplicas = 1; maxReplicas = 1 }
            }
        }
    }
    # The spec holds secrets, so it lives only for the duration of the az call.
    $file = Join-Path $env:TEMP ("insuranext-" + $Name + "-" + [guid]::NewGuid().ToString("N") + ".yaml")
    try {
        ($spec | ConvertTo-Json -Depth 30) | Set-Content -Path $file -Encoding ascii
        if ($script:ExistingApps -contains $Name) {
            Write-Host "  updating $Name"
            Invoke-Az containerapp update -n $Name -g $ResourceGroup --yaml $file -o none | Out-Null
        } else {
            Write-Host "  creating $Name"
            Invoke-Az containerapp create -n $Name -g $ResourceGroup --yaml $file -o none | Out-Null
        }
    } finally {
        Remove-Item $file -Force -ErrorAction SilentlyContinue
    }
}

# ---------------------------------------------------------------------------------------------------------------
Step "1/9 Checking tools"
if (-not (Get-Command az -ErrorAction SilentlyContinue)) {
    throw "Azure CLI not found. Install it:  winget install -e --id Microsoft.AzureCLI   then open a NEW PowerShell window."
}
if (-not $SkipBuild) {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw "Docker not found. Start Docker Desktop." }
    docker info *> $null
    if ($LASTEXITCODE -ne 0) { throw "Docker Desktop is not running. Start it and wait until it says 'Engine running'." }
}
az account show -o none *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Signing in to Azure (a browser window opens)..."
    Invoke-Az login -o none | Out-Null
}
$sub = Invoke-Az account show --query "{name:name, id:id}" -o tsv
Write-Host "Subscription: $sub"
Write-Host "Region: $Location   Resource group: $ResourceGroup"
Invoke-Az extension add --name containerapp --upgrade --only-show-errors -o none | Out-Null
foreach ($ns in @("Microsoft.App", "Microsoft.OperationalInsights", "Microsoft.ContainerRegistry",
                  "Microsoft.DBforPostgreSQL", "Microsoft.Storage")) {
    $state = Invoke-Az provider show -n $ns --query registrationState -o tsv
    if ($state -ne "Registered") {
        Write-Host "  registering $ns (one-time, can take a few minutes)"
        Invoke-Az provider register -n $ns --wait -o none | Out-Null
    }
}

# ---------------------------------------------------------------------------------------------------------------
Step "2/9 Names and generated secrets"
if (Test-Path $StatePath) {
    $State = Get-Content $StatePath -Raw | ConvertFrom-Json
    Write-Host "Re-using names from .secrets\azure-deploy.json"
} else {
    $suffix = New-RandomString 6 "abcdefghijklmnopqrstuvwxyz0123456789"
    $State = [pscustomobject]@{
        suffix          = $suffix
        acrName         = "insuranext$suffix"
        postgresServer  = "insuranext-pg-$suffix"
        postgresUser    = "insuranext"
        postgresPassword = (New-RandomString 24 "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789") + "Aa9"
        storageAccount  = "insuranext$suffix"
        environment     = "insuranext-env"
        adminEmail      = $AdminEmail
        adminPassword   = "Nx-" + (New-RandomString 14 "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789") + "-7q"
        jwtPrivateKey   = ""
        kycPepper       = (New-RandomString 40 "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789")
        imageTag        = ""
    }
    Save-State $State
    Write-Host "Generated new names (suffix $suffix) and saved them to .secrets\azure-deploy.json"
}
if (-not $State.PSObject.Properties["kycPepper"]) {  # state files from older versions
    $State | Add-Member -NotePropertyName kycPepper -NotePropertyValue (New-RandomString 40 "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789")
    Save-State $State
}
if (-not $PostgresLocation) { $PostgresLocation = $Location }

# ---------------------------------------------------------------------------------------------------------------
Step "3/9 Resource group and container registry"
Invoke-Az group create -n $ResourceGroup -l $Location -o none | Out-Null
$acrExists = Invoke-Az acr list -g $ResourceGroup --query "[?name=='$($State.acrName)'].name" -o tsv
if (-not $acrExists) {
    Write-Host "  creating registry $($State.acrName)"
    Invoke-Az acr create -n $State.acrName -g $ResourceGroup -l $Location --sku Basic --admin-enabled true -o none | Out-Null
}
$script:AcrServer = Invoke-Az acr show -n $State.acrName --query loginServer -o tsv
$script:AcrUser = Invoke-Az acr credential show -n $State.acrName --query username -o tsv
$script:AcrPassword = Invoke-Az acr credential show -n $State.acrName --query "passwords[0].value" -o tsv
Write-Host "Registry: $script:AcrServer"

# ---------------------------------------------------------------------------------------------------------------
Step "4/9 Building and pushing images (on this PC - ACR Tasks are not available on student/trial subscriptions)"
if ($SkipBuild) {
    if (-not $State.imageTag) { throw "No images pushed yet. Run once without -SkipBuild." }
    $Tag = $State.imageTag
    Write-Host "Skipping build, using tag $Tag"
} else {
    $Tag = (Get-Date).ToString("yyyyMMdd-HHmm")
    Invoke-Az acr login -n $State.acrName | Out-Null
    $builds = @()
    foreach ($svc in $Services + @("gateway")) { $builds += , @($svc, "services/$svc/Dockerfile", ".") }
    $builds += , @("frontend", "frontend/Dockerfile", "frontend")
    Write-Host "  First build takes 5-15 minutes; later builds reuse the Docker cache."
    $i = 0
    foreach ($b in $builds) {
        $i++
        $image = "$script:AcrServer/insuranext/$($b[0]):$Tag"
        Write-Host "  [$i/$($builds.Count)] $($b[0])"
        docker build -q -f $b[1] -t $image $b[2] | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "docker build failed for $($b[0])" }
        docker push -q $image | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "docker push failed for $($b[0])" }
    }
    Write-Host "  [+] redis (copied into your registry, avoids Docker Hub pull limits)"
    docker pull -q redis:7-alpine | Out-Null
    docker tag redis:7-alpine "$script:AcrServer/insuranext/redis:7-alpine"
    docker push -q "$script:AcrServer/insuranext/redis:7-alpine" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "docker push failed for redis" }
    $State.imageTag = $Tag
    Save-State $State
}
function Image([string]$Name) { "$script:AcrServer/insuranext/${Name}:$Tag" }

if (-not $State.jwtPrivateKey) {
    # Generate the RS256 signing key with Python inside the auth-service image (no openssl needed on Windows).
    $py = "from cryptography.hazmat.primitives.asymmetric import rsa;from cryptography.hazmat.primitives import serialization as s;k=rsa.generate_private_key(public_exponent=65537,key_size=2048);print(k.private_bytes(s.Encoding.PEM,s.PrivateFormat.PKCS8,s.NoEncryption()).decode())"
    $pem = docker run --rm (Image "auth-service") python -c $py
    if ($LASTEXITCODE -ne 0 -or -not ($pem -join "").Contains("PRIVATE KEY")) { throw "Could not generate the JWT signing key." }
    # Stored as one line with literal \n - the auth service converts it back.
    $State.jwtPrivateKey = (@($pem) | Where-Object { $_ -ne "" }) -join "\n"
    Save-State $State
    Write-Host "Generated JWT signing key"
}

# ---------------------------------------------------------------------------------------------------------------
Step "5/9 PostgreSQL (first run takes 5-10 minutes)"
$pgExists = Invoke-Az postgres flexible-server list -g $ResourceGroup --query "[?name=='$($State.postgresServer)'].name" -o tsv
if (-not $pgExists) {
    Write-Host "  creating server $($State.postgresServer) in $PostgresLocation"
    Invoke-Az postgres flexible-server create -n $State.postgresServer -g $ResourceGroup -l $PostgresLocation `
        --tier Burstable --sku-name Standard_B1ms --storage-size 32 --version 16 `
        --admin-user $State.postgresUser --admin-password $State.postgresPassword `
        --public-access 0.0.0.0 --yes -o none | Out-Null
}
$pgHost = Invoke-Az postgres flexible-server show -n $State.postgresServer -g $ResourceGroup --query fullyQualifiedDomainName -o tsv
$existingDbs = (Invoke-Az postgres flexible-server db list -s $State.postgresServer -g $ResourceGroup --query "[].name" -o tsv) -split "\s+"
foreach ($db in $Databases.Values) {
    if ($existingDbs -notcontains $db) {
        Write-Host "  creating database $db"
        Invoke-Az postgres flexible-server db create -s $State.postgresServer -g $ResourceGroup -d $db -o none | Out-Null
    }
}
function DbUrl([string]$Db) {
    "postgresql+psycopg://$($State.postgresUser):$($State.postgresPassword)@${pgHost}:5432/${Db}?sslmode=require"
}
Write-Host "Postgres: $pgHost"

# ---------------------------------------------------------------------------------------------------------------
Step "6/9 Blob storage for documents"
$stExists = Invoke-Az storage account list -g $ResourceGroup --query "[?name=='$($State.storageAccount)'].name" -o tsv
if (-not $stExists) {
    Write-Host "  creating storage account $($State.storageAccount)"
    Invoke-Az storage account create -n $State.storageAccount -g $ResourceGroup -l $Location --sku Standard_LRS `
        --kind StorageV2 --min-tls-version TLS1_2 --allow-blob-public-access false -o none | Out-Null
}
$storageConn = Invoke-Az storage account show-connection-string -n $State.storageAccount -g $ResourceGroup --query connectionString -o tsv
Write-Host "Storage: $($State.storageAccount) (container insuranext-documents is created by the document service)"

# ---------------------------------------------------------------------------------------------------------------
Step "7/9 Azure AI Foundry models"
if ($NoAI) {
    Write-Host "-NoAI: skipping Foundry. Documents use built-in search; answers are cited passages (no LLM)."
} else {
    if (-not $FoundryEndpoint) { $FoundryEndpoint = Get-DotEnvValue "AZURE_OPENAI_ENDPOINT" }
    if (-not $FoundryEndpoint) { $FoundryEndpoint = "https://keerthana-foundry.openai.azure.com/" }
    if (-not $ChatDeployment) { $ChatDeployment = Get-DotEnvValue "AZURE_OPENAI_CHAT_DEPLOYMENT" }
    if (-not $ChatDeployment) { $ChatDeployment = "gpt-5-nano" }
    if (-not $EmbeddingDeployment) { $EmbeddingDeployment = Get-DotEnvValue "AZURE_OPENAI_EMBEDDING_DEPLOYMENT" }
    if (-not $EmbeddingDeployment) { $EmbeddingDeployment = "text-embedding-3-small" }
    $FoundryEndpoint = $FoundryEndpoint.Trim().TrimEnd("/")
    $cut = $FoundryEndpoint.IndexOf("/openai")
    if ($cut -gt 0) { $FoundryEndpoint = $FoundryEndpoint.Substring(0, $cut) }   # portal URLs like .../openai/v1/responses
    $FoundryEndpoint = $FoundryEndpoint + "/"
    $foundryKey = Get-DotEnvValue "AZURE_OPENAI_API_KEY"
    if ($foundryKey) {
        Write-Host "Using the Foundry key from your local .env (not shown)"
    } else {
        $foundryKey = Read-Secret "Paste your Azure AI Foundry Key 1 (hidden)"
    }
    if ($foundryKey.Length -lt 20) { throw "That does not look like a Foundry key (Foundry portal > your resource > Keys and Endpoint)." }
    Write-Host "Endpoint: $FoundryEndpoint   chat: $ChatDeployment   embeddings: $EmbeddingDeployment"
    if (-not $SkipFoundryCheck) {
        $headers = @{ "api-key" = $foundryKey }
        $base = $FoundryEndpoint + "openai/v1/"
        try {
            $body = @{ model = $EmbeddingDeployment; input = "health check" } | ConvertTo-Json
            Invoke-RestMethod -Method Post -Uri ($base + "embeddings") -Headers $headers -ContentType "application/json" -Body $body -TimeoutSec 60 | Out-Null
            Write-Host "  embeddings deployment OK" -ForegroundColor Green
        } catch { throw "Embeddings test failed for deployment '$EmbeddingDeployment': $($_.Exception.Message). Check the deployment name and key." }
        try {
            $body = @{ model = $ChatDeployment; max_completion_tokens = 64;
                       messages = @(@{ role = "user"; content = "Reply with OK" }) } | ConvertTo-Json -Depth 5
            Invoke-RestMethod -Method Post -Uri ($base + "chat/completions") -Headers $headers -ContentType "application/json" -Body $body -TimeoutSec 90 | Out-Null
            Write-Host "  chat deployment OK" -ForegroundColor Green
        } catch { throw "Chat test failed for deployment '$ChatDeployment': $($_.Exception.Message). Check the deployment name and key." }
    }
}

# ---------------------------------------------------------------------------------------------------------------
Step "8/9 Container Apps"
$envExists = Invoke-Az containerapp env list -g $ResourceGroup --query "[?name=='$($State.environment)'].name" -o tsv
if (-not $envExists) {
    Write-Host "  creating environment $($State.environment) (2-4 minutes)"
    Invoke-Az containerapp env create -n $State.environment -g $ResourceGroup -l $Location -o none | Out-Null
}
$script:EnvId = Invoke-Az containerapp env show -n $State.environment -g $ResourceGroup --query id -o tsv
$script:ExistingApps = (Invoke-Az containerapp list -g $ResourceGroup --query "[].name" -o tsv) -split "\s+"

$internalHttp = { param($port) [ordered]@{ external = $false; targetPort = $port; transport = "auto"; allowInsecure = $true } }

# Redis (event bus). Internal TCP only - reachable as redis:6379 inside the environment.
Deploy-App -Name "redis" -Image "$script:AcrServer/insuranext/redis:7-alpine" `
    -Ingress ([ordered]@{ external = $false; targetPort = 6379; exposedPort = 6379; transport = "tcp" }) `
    -EnvVars @() -ContainerArgs @("redis-server", "--appendonly", "no")

$common = @(
    (EnvVar "ENVIRONMENT" "staging"), (EnvVar "TENANT_ID" "insuranext"), (EnvVar "LOG_LEVEL" "INFO"),
    (EnvVar "REDIS_URL" "redis://redis:6379/0"), (EnvVar "RUN_MIGRATIONS" "true"),
    (EnvVar "AUTH_JWKS_URL" "http://auth-service/auth/.well-known/jwks.json"),
    (EnvVar "JWT_ISSUER" "insurance-auth"), (EnvVar "JWT_AUDIENCE" "insurance-platform"),
    (SecretEnv "DATABASE_URL" "database-url")
)
foreach ($svc in $Services) {
    $envVars = @($common)
    $secrets = @(@{ name = "database-url"; value = (DbUrl $Databases[$svc]) })
    $cpu = "0.25"; $mem = "0.5Gi"
    switch ($svc) {
        "auth-service" {
            $envVars += (SecretEnv "JWT_PRIVATE_KEY" "jwt-private-key")
            $envVars += (EnvVar "BOOTSTRAP_ADMIN_EMAIL" $State.adminEmail)
            $envVars += (SecretEnv "BOOTSTRAP_ADMIN_PASSWORD" "bootstrap-admin-password")
            $secrets += @{ name = "jwt-private-key"; value = $State.jwtPrivateKey }
            $secrets += @{ name = "bootstrap-admin-password"; value = $State.adminPassword }
        }
        "policy-service" {
            $envVars += (EnvVar "CUSTOMER_SERVICE_URL" "http://customer-service")
            $envVars += (EnvVar "PREMIUM_SERVICE_URL" "http://premium-service")
        }
        "customer-service" {
            $envVars += (SecretEnv "KYC_ID_PEPPER" "kyc-id-pepper")
            $secrets += @{ name = "kyc-id-pepper"; value = $State.kycPepper }
        }
        "claims-service" {
            $envVars += (EnvVar "POLICY_SERVICE_URL" "http://policy-service")
            $envVars += (EnvVar "CUSTOMER_SERVICE_URL" "http://customer-service")
            $envVars += (EnvVar "CLAIMS_REQUIRE_KYC" "true")
        }
        "payment-service" { $envVars += (EnvVar "POLICY_SERVICE_URL" "http://policy-service") }
        "admin-service" { $envVars += (EnvVar "POLICY_SERVICE_URL" "http://policy-service") }
        "document-service" {
            $cpu = "0.5"; $mem = "1Gi"
            $envVars += (EnvVar "DOCUMENT_STORE" "azure-blob")
            $envVars += (SecretEnv "AZURE_STORAGE_CONNECTION_STRING" "storage-connection-string")
            $envVars += (EnvVar "AZURE_STORAGE_CONTAINER" "insuranext-documents")
            $secrets += @{ name = "storage-connection-string"; value = $storageConn }
            if ($NoAI) {
                $envVars += (EnvVar "EMBEDDER" "hashing")
                $envVars += (EnvVar "LLM_PROVIDER" "none")
            } else {
                $envVars += (EnvVar "EMBEDDER" "azure-openai")
                $envVars += (EnvVar "LLM_PROVIDER" "azure-openai")
                $envVars += (EnvVar "AZURE_OPENAI_ENDPOINT" $FoundryEndpoint)
                $envVars += (SecretEnv "AZURE_OPENAI_API_KEY" "foundry-api-key")
                $envVars += (EnvVar "AZURE_OPENAI_EMBEDDING_DEPLOYMENT" $EmbeddingDeployment)
                $envVars += (EnvVar "AZURE_OPENAI_CHAT_DEPLOYMENT" $ChatDeployment)
                # GPT-5 family models are reasoning models: part of this budget is used for thinking.
                $envVars += (EnvVar "LLM_MAX_OUTPUT_TOKENS" "2500")
            $envVars += (EnvVar "LLM_REASONING_EFFORT" "low")
                $secrets += @{ name = "foundry-api-key"; value = $foundryKey }
            }
        }
    }
    Deploy-App -Name $svc -Image (Image $svc) -Ingress (& $internalHttp 8000) -EnvVars $envVars -Secrets $secrets -Cpu $cpu -Memory $mem
}

$routes = [ordered]@{
    auth = "http://auth-service"; customers = "http://customer-service"; quotes = "http://policy-service";
    policies = "http://policy-service"; premium = "http://premium-service"; payments = "http://payment-service";
    notifications = "http://notification-service"; admin = "http://admin-service"; documents = "http://document-service";
    claims = "http://claims-service"
}
Deploy-App -Name "gateway" -Image (Image "gateway") -Ingress (& $internalHttp 8080) -EnvVars @(
    (EnvVar "ENVIRONMENT" "staging"), (EnvVar "TENANT_ID" "insuranext"),
    (EnvVar "AUTH_JWKS_URL" "http://auth-service/auth/.well-known/jwks.json"),
    (EnvVar "REDIS_URL" "redis://redis:6379/1"), (EnvVar "ROUTES" ($routes | ConvertTo-Json -Compress)),
    (EnvVar "CORS_ORIGINS" "[]"), (EnvVar "UPSTREAM_TIMEOUT_SECONDS" "90")
)

Deploy-App -Name "frontend" -Image (Image "frontend") `
    -Ingress ([ordered]@{ external = $true; targetPort = 8080; transport = "auto"; allowInsecure = $false }) `
    -EnvVars @((EnvVar "API_UPSTREAM" "http://gateway"))

$fqdn = Invoke-Az containerapp show -n frontend -g $ResourceGroup --query properties.configuration.ingress.fqdn -o tsv
$url = "https://$fqdn"

# ---------------------------------------------------------------------------------------------------------------
Step "9/9 Waiting for the platform to come up (first start runs database migrations)"
if (Wait-Http "$url/api/auth/.well-known/jwks.json" 600) {
    Write-Host "API is answering through the frontend" -ForegroundColor Green
} else {
    Write-Host "Not ready after 10 minutes. Check logs:  az containerapp logs show -n auth-service -g $ResourceGroup --tail 100" -ForegroundColor Yellow
}
if (-not $SkipSmokeTest -and (Test-Path $VenvPy)) {
    Write-Host "Running the end-to-end smoke test against Azure..."
    & $VenvPy scripts\smoke_e2e.py --base-url $url --admin-email $State.adminEmail --admin-password $State.adminPassword
    if ($LASTEXITCODE -eq 0) { Write-Host "Smoke test passed" -ForegroundColor Green }
    else { Write-Host "Smoke test failed - see output above" -ForegroundColor Yellow }
}

Write-Host ""
Write-Host "=================================================================" -ForegroundColor Green
Write-Host " InsuraNext is live:  $url" -ForegroundColor Green
Write-Host "=================================================================" -ForegroundColor Green
Write-Host " Admin login:  $($State.adminEmail)"
Write-Host " Admin password is in .secrets\azure-deploy.json (adminPassword)"
Write-Host ""
Write-Host " Logs:      az containerapp logs show -n document-service -g $ResourceGroup --tail 100"
Write-Host " Redeploy:  .\scripts\windows\deploy-azure.ps1"
Write-Host " Stop all charges (deletes everything in $ResourceGroup):"
Write-Host "            az group delete -n $ResourceGroup --yes --no-wait"
