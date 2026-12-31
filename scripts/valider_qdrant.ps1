$ErrorActionPreference = "Stop"
Push-Location (Split-Path $PSScriptRoot -Parent)
function Invoke-MaintiDocCompose {
    & docker compose -f compose.yaml -f compose.override.yaml -f compose.qdrant.yaml @args
    if ($LASTEXITCODE -ne 0) { throw "Echec Docker. API habituelle conservee." }
}
try {
    Invoke-MaintiDocCompose config --quiet
    Invoke-MaintiDocCompose up -d --wait ollama qdrant
    Invoke-MaintiDocCompose exec -T ollama ollama pull bge-m3:567m
    Invoke-MaintiDocCompose build api
    Invoke-MaintiDocCompose run --rm --no-deps --entrypoint python api -m scripts.corpus --smoke
} finally {
    Pop-Location
}
