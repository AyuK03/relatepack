param(
    [switch]$Docker
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if ($Docker) {
    Write-Host "Starting Docker demo (Ollama llama3.2:3b + RelatePack Chat UI)..."
    docker compose -f compose.demo.yaml up --build
    exit $LASTEXITCODE
}

if (Get-Command wsl -ErrorAction SilentlyContinue) {
    $wslPath = (wsl wslpath -u ($PSScriptRoot -replace '\\', '/')).Trim()
    wsl bash -lc "cd '$wslPath' && chmod +x demo.sh && ./demo.sh"
    exit $LASTEXITCODE
}

Write-Host "WSL not found. Starting Docker demo instead..."
docker compose -f compose.demo.yaml up --build
