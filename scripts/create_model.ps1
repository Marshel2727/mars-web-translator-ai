$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$ModelName = "mars-translator-gemma4:latest"
$ModelFile = Join-Path $Root "Modelfile"

ollama pull gemma4:e4b-it-qat
if ($LASTEXITCODE -ne 0) { throw "ollama pull failed (exit code $LASTEXITCODE)." }

ollama create $ModelName -f $ModelFile
if ($LASTEXITCODE -ne 0) { throw "ollama create failed (exit code $LASTEXITCODE)." }

ollama show $ModelName
if ($LASTEXITCODE -ne 0) { throw "ollama show failed (exit code $LASTEXITCODE)." }
