$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$ModelName = "mars-translator-gemma4:latest"
$ModelFile = Join-Path $Root "Modelfile"

ollama pull gemma4:e4b-it-qat
ollama create $ModelName -f $ModelFile
ollama show $ModelName
