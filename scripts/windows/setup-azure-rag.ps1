<#
.SYNOPSIS
  Connects InsuraNext RAG to Azure: Blob Storage for documents and Azure AI Foundry for embeddings and answers.
  Writes the settings into .env (secrets are typed hidden), rebuilds the containers, re-indexes existing
  documents and asks a test question.
.EXAMPLE
  .\scripts\windows\setup-azure-rag.ps1
  .\scripts\windows\setup-azure-rag.ps1 -ChatDeployment gpt-5-nano -NoBlob
#>
param(
    [string]$Endpoint = "https://keerthana-foundry.openai.azure.com/",
    [string]$ChatDeployment = "gpt-5-nano",
    [string]$EmbeddingDeployment = "text-embedding-3-small",
    [switch]$NoBlob
)
. "$PSScriptRoot\_common.ps1"
Set-Location $Root

function Read-Secret([string]$Prompt) {
    $secure = Read-Host $Prompt -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr).Trim() }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}

function Set-EnvValue([string]$Name, [string]$Value) {
    $lines = @(Get-Content .\.env)
    $found = $false
    $out = foreach ($line in $lines) {
        if ($line.StartsWith("$Name=")) { $found = $true; "$Name=$Value" } else { $line }
    }
    if (-not $found) { $out = @($out) + "$Name=$Value" }
    Set-Content -Path .\.env -Value $out -Encoding ascii
}

Write-Host "== 1/5 Settings" -ForegroundColor Cyan
if (-not (Test-Path .\.env)) { Copy-Item .\config\env\.env.dev.example .\.env; Write-Host "Created .env" }
$key = Read-Secret "Paste your Azure AI Foundry Key 1 (hidden)"
if ($key.Length -lt 20) { throw "That does not look like a Foundry key." }
Set-EnvValue "EMBEDDER" "azure-openai"
Set-EnvValue "LLM_PROVIDER" "azure-openai"
Set-EnvValue "AZURE_OPENAI_ENDPOINT" $Endpoint
Set-EnvValue "AZURE_OPENAI_API_KEY" $key
Set-EnvValue "AZURE_OPENAI_EMBEDDING_DEPLOYMENT" $EmbeddingDeployment
Set-EnvValue "AZURE_OPENAI_CHAT_DEPLOYMENT" $ChatDeployment
if ($NoBlob) {
    Set-EnvValue "DOCUMENT_STORE" "database"
} else {
    $conn = Read-Secret "Paste your Storage account connection string (hidden)"
    if (-not $conn.Contains("AccountKey=")) { throw "That does not look like a storage connection string (Access keys > Connection string)." }
    Set-EnvValue "DOCUMENT_STORE" "azure-blob"
    Set-EnvValue "AZURE_STORAGE_CONNECTION_STRING" $conn
    Set-EnvValue "AZURE_STORAGE_CONTAINER" "insuranext-documents"
}
Write-Host ".env updated (endpoint $Endpoint, chat deployment $ChatDeployment, embeddings $EmbeddingDeployment)"

Write-Host "== 2/5 Port check" -ForegroundColor Cyan
$busy = Get-NetTCPConnection -LocalPort 8080 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { (Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).ProcessName }
if ($busy -and -not ($busy -match "docker|wslrelay|vpnkit")) {
    (Get-Content .\docker-compose.yml) -replace '"8080:8080"', '"8081:8080"' | Set-Content -Encoding ascii .\docker-compose.yml
    Write-Host "Port 8080 is used by '$($busy -join ',')' - gateway mapped to 8081 (web app on 3000 is unaffected)."
}

Write-Host "== 3/5 Building and starting containers (a few minutes)" -ForegroundColor Cyan
Invoke-Checked "docker" @("compose", "up", "-d", "--build", "--wait", "--wait-timeout", "600")

Write-Host "== 4/5 Checking the RAG pipeline" -ForegroundColor Cyan
$api = "http://localhost:3000/api"
$adminEmail = ((Select-String -Path .\.env -Pattern "^BOOTSTRAP_ADMIN_EMAIL=").Line -split "=", 2)[1]
$adminPass = ((Select-String -Path .\.env -Pattern "^BOOTSTRAP_ADMIN_PASSWORD=").Line -split "=", 2)[1]
$login = Invoke-RestMethod -Method Post -Uri "$api/auth/login" -ContentType "application/json" -Body (@{ email = $adminEmail; password = $adminPass } | ConvertTo-Json)
$h = @{ Authorization = "Bearer $($login.access_token)" }
$status = Invoke-RestMethod -Uri "$api/documents/rag-status" -Headers $h
$status | Format-List
if ($status.answers -ne "ai") { throw "The document service did not pick up the Azure settings. Run: docker compose up -d --force-recreate document-service" }

Write-Host "Re-indexing existing documents (embeddings + Blob upload)..."
try {
    $r = Invoke-RestMethod -Method Post -Uri "$api/documents/reindex" -Headers $h -ContentType "application/json" -Body "{}" -TimeoutSec 600
    $r | Format-List
} catch {
    Write-Warning "Reindex failed: $($_.Exception.Message)"
    Write-Warning "Most common causes: wrong key, or no deployment named '$EmbeddingDeployment'. See: docker compose logs --tail 40 document-service"
    exit 1
}

Write-Host "== 5/5 Test question" -ForegroundColor Cyan
try {
    $a = Invoke-RestMethod -Method Post -Uri "$api/documents/ask" -Headers $h -ContentType "application/json" -Body '{"question":"Is there a waiting period for existing conditions?"}' -TimeoutSec 120
    Write-Host "Answer ($($a.status), model $($a.model)):" -ForegroundColor Green
    Write-Host $a.answer
    $a.citations | Select-Object n, title, section_title | Format-Table
} catch {
    Write-Warning "Ask failed: $($_.Exception.Message)"
    Write-Warning "Most common cause: no chat deployment named '$ChatDeployment'. Check Foundry > Models + endpoints. See: docker compose logs --tail 40 document-service"
    exit 1
}
Write-Host "`nRAG on Azure is working. Open http://localhost:3000 > Documents > Ask InsuraNext." -ForegroundColor Green
Write-Host "Security: regenerate the key you pasted into chat (Foundry resource > Keys and Endpoint > Regenerate), then run this script again." -ForegroundColor Yellow
