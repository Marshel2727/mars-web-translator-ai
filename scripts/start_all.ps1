$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$ServerDir = Join-Path $Root "server"
$Python = Join-Path $ServerDir "venv\Scripts\python.exe"
$EnvFile = Join-Path $ServerDir ".env"
$ActiveModelFile = Join-Path $ServerDir "app\data\active_model.json"
$OllamaBaseUrl = "http://127.0.0.1:11434"
$OllamaModel = "mars-translator-gemma4-text:latest"
$OllamaNumCtx = 4096
$OllamaKeepAlive = "30m"
$StartedOllama = $false
$OllamaProcess = $null
$ModelLoaded = $false
$PushedLocation = $false

function ConvertTo-CanonicalModelName([string]$Name) {
    if ([string]::IsNullOrWhiteSpace($Name)) {
        return ""
    }
    $trimmed = $Name.Trim()
    $leaf = ($trimmed -split '/')[-1]
    if ($leaf -notmatch ':') {
        return "${trimmed}:latest"
    }
    return $trimmed
}

function Strip-DotEnvQuotes([string]$Value) {
    $v = $Value.Trim()
    if ($v.Length -ge 2) {
        if (($v.StartsWith('"') -and $v.EndsWith('"')) -or ($v.StartsWith("'") -and $v.EndsWith("'"))) {
            return $v.Substring(1, $v.Length - 2)
        }
    }
    return $v
}

function Resolve-OllamaBaseUrl([string]$RawUrl) {
    if ([string]::IsNullOrWhiteSpace($RawUrl)) {
        return "http://127.0.0.1:11434"
    }
    $normalized = $RawUrl.Trim().TrimEnd('/')
    try {
        $uri = [System.Uri]$normalized
        if ($uri.Scheme.Equals("http", [System.StringComparison]::OrdinalIgnoreCase) -and
            $uri.Host.Equals("localhost", [System.StringComparison]::OrdinalIgnoreCase)) {
            $builder = New-Object System.UriBuilder($uri)
            $builder.Host = "127.0.0.1"
            return $builder.Uri.AbsoluteUri.TrimEnd('/')
        }
    } catch {
        # Keep raw URL if not parseable as absolute URI
    }
    return $normalized
}

$EnvOllamaNumCtx = $null
$EnvDefaultNumCtx = $null
if (Test-Path $EnvFile) {
    Get-Content $EnvFile -Encoding UTF8 | ForEach-Object {
        $line = ($_ -replace "^\uFEFF", "").Trim()
        if ([string]::IsNullOrWhiteSpace($line) -or $line.StartsWith("#")) {
            return
        }
        if ($line -match "^OLLAMA_MODEL\s*=\s*(.+?)\s*$") {
            $candidateModel = Strip-DotEnvQuotes $Matches[1]
            if (-not [string]::IsNullOrWhiteSpace($candidateModel)) {
                $OllamaModel = $candidateModel
            }
        } elseif ($line -match "^OLLAMA_BASE_URL\s*=\s*(.+?)\s*$") {
            $candidateUrl = Strip-DotEnvQuotes $Matches[1]
            if (-not [string]::IsNullOrWhiteSpace($candidateUrl)) {
                $OllamaBaseUrl = Resolve-OllamaBaseUrl $candidateUrl
            }
        } elseif ($line -match "^DEFAULT_NUM_CTX\s*=\s*(.+?)\s*$") {
            $parsedCtx = 0
            if ([int]::TryParse((Strip-DotEnvQuotes $Matches[1]), [ref]$parsedCtx) -and $parsedCtx -gt 0) {
                $EnvDefaultNumCtx = $parsedCtx
            }
        } elseif ($line -match "^OLLAMA_NUM_CTX\s*=\s*(.+?)\s*$") {
            $parsedCtx = 0
            if ([int]::TryParse((Strip-DotEnvQuotes $Matches[1]), [ref]$parsedCtx) -and $parsedCtx -gt 0) {
                $EnvOllamaNumCtx = $parsedCtx
            }
        } elseif ($line -match "^OLLAMA_KEEP_ALIVE\s*=\s*(.+?)\s*$") {
            $candidateKa = Strip-DotEnvQuotes $Matches[1]
            if (-not [string]::IsNullOrWhiteSpace($candidateKa)) {
                $OllamaKeepAlive = $candidateKa
            }
        }
    }
}
if ($null -ne $EnvDefaultNumCtx) {
    $OllamaNumCtx = $EnvDefaultNumCtx
}
if ($null -ne $EnvOllamaNumCtx) {
    $OllamaNumCtx = $EnvOllamaNumCtx
}
$envParsedCtx = 0
if (-not [string]::IsNullOrWhiteSpace($env:OLLAMA_NUM_CTX) -and [int]::TryParse($env:OLLAMA_NUM_CTX.Trim(), [ref]$envParsedCtx) -and $envParsedCtx -gt 0) {
    $OllamaNumCtx = $envParsedCtx
}
if (-not [string]::IsNullOrWhiteSpace($env:OLLAMA_KEEP_ALIVE)) {
    $OllamaKeepAlive = $env:OLLAMA_KEEP_ALIVE.Trim()
}
$OllamaBaseUrl = Resolve-OllamaBaseUrl $OllamaBaseUrl

if (Test-Path $ActiveModelFile) {
    try {
        $persisted = Get-Content $ActiveModelFile -Raw | ConvertFrom-Json
        if (-not [string]::IsNullOrWhiteSpace($persisted.model)) {
            $OllamaModel = $persisted.model
        }
    } catch {
        throw "File model aktif tidak valid: $ActiveModelFile. $($_.Exception.Message)"
    }
}
$OllamaModel = ConvertTo-CanonicalModelName $OllamaModel

function Test-OllamaReady {
    try {
        Invoke-RestMethod -Uri "$OllamaBaseUrl/api/tags" -TimeoutSec 2 | Out-Null
        return $true
    } catch {
        return $false
    }
}

function Wait-OllamaReady {
    for ($attempt = 1; $attempt -le 30; $attempt++) {
        if (Test-OllamaReady) {
            return
        }
        if ($StartedOllama -and $null -ne $OllamaProcess -and $OllamaProcess.HasExited) {
            throw "Proses Ollama berhenti lebih awal (exit code $($OllamaProcess.ExitCode))."
        }
        Start-Sleep -Seconds 1
    }
    throw "Ollama tidak siap setelah 30 detik. Jalankan 'ollama serve' dan periksa log Ollama."
}

function Assert-ModelInstalled {
    $tags = Invoke-RestMethod -Uri "$OllamaBaseUrl/api/tags" -TimeoutSec 5
    $installed = @($tags.models | ForEach-Object {
        $entryName = $_.name
        if ([string]::IsNullOrWhiteSpace($entryName)) {
            $entryName = $_.model
        }
        if (-not [string]::IsNullOrWhiteSpace($entryName)) {
            ConvertTo-CanonicalModelName $entryName
        }
    })
    if ($OllamaModel -notin $installed) {
        throw "Model '$OllamaModel' tidak terpasang. Jalankan .\scripts\create_model.ps1 terlebih dahulu."
    }
}

function Load-OllamaModel {
    $body = @{
        model = $OllamaModel
        prompt = ""
        stream = $false
        keep_alive = $OllamaKeepAlive
        options = @{
            num_predict = 1
            num_ctx = $OllamaNumCtx
        }
    } | ConvertTo-Json -Compress -Depth 4

    try {
        Invoke-RestMethod -Uri "$OllamaBaseUrl/api/generate" -Method Post -Body $body `
            -ContentType "application/json" -TimeoutSec 120 | Out-Null
        $script:ModelLoaded = $true
    } catch {
        throw "Model '$OllamaModel' gagal dimuat oleh Ollama: $($_.Exception.Message)"
    }
}

function Assert-ModelUsesGpu {
    try {
        $running = Invoke-RestMethod -Uri "$OllamaBaseUrl/api/ps" -TimeoutSec 10
    } catch {
        throw "Gagal membaca status GPU dari /api/ps: $($_.Exception.Message)"
    }

    $entry = $running.models | Where-Object {
        $runningName = $_.name
        if ([string]::IsNullOrWhiteSpace($runningName)) {
            $runningName = $_.model
        }
        (ConvertTo-CanonicalModelName $runningName) -eq $OllamaModel
    } | Select-Object -First 1

    if ($null -eq $entry) {
        throw "Model '$OllamaModel' tidak muncul di /api/ps setelah proses load."
    }
    $sizeVram = 0
    if ($null -ne $entry.size_vram) {
        $sizeVram = [int64]$entry.size_vram
    }
    if ($sizeVram -le 0) {
        $deviceHint = ""
        if (Get-Command Get-PnpDevice -ErrorAction SilentlyContinue) {
            $displayProblems = @(Get-PnpDevice -Class Display -ErrorAction SilentlyContinue | Where-Object {
                $_.Status -ne "OK" -or $_.Present -eq $false
            })
            if ($displayProblems.Count -gt 0) {
                $problemText = ($displayProblems | ForEach-Object {
                    "$($_.FriendlyName): Status=$($_.Status), Present=$($_.Present), Problem=$($_.Problem)"
                }) -join "; "
                $deviceHint = " Windows mendeteksi masalah perangkat display: $problemText."
            }
        }
        throw "Model '$OllamaModel' terpasang tetapi size_vram=0; GPU wajib digunakan sehingga backend dibatalkan.$deviceHint"
    }
}

function Stop-OllamaModel {
    if (-not $ModelLoaded -or -not (Test-OllamaReady)) {
        return
    }
    try {
        $body = @{ model = $OllamaModel; prompt = ""; stream = $false; keep_alive = 0 } | ConvertTo-Json -Compress
        Invoke-RestMethod -Uri "$OllamaBaseUrl/api/generate" -Method Post -Body $body `
            -ContentType "application/json" -TimeoutSec 15 | Out-Null
        Write-Host "Unloaded Ollama model: $OllamaModel"
    } catch {
        Write-Warning "Model '$OllamaModel' gagal dilepas: $($_.Exception.Message)"
    } finally {
        $script:ModelLoaded = $false
    }
}

try {
    Write-Host "Checking Ollama..."
    if (-not (Test-OllamaReady)) {
        if (-not $env:OLLAMA_FLASH_ATTENTION) {
            $env:OLLAMA_FLASH_ATTENTION = "1"
        }
        if (-not $env:OLLAMA_KV_CACHE_TYPE) {
            $env:OLLAMA_KV_CACHE_TYPE = "q8_0"
        }
        if (-not $env:OLLAMA_MAX_LOADED_MODELS) {
            $env:OLLAMA_MAX_LOADED_MODELS = "1"
        }
        if (-not $env:OLLAMA_NUM_PARALLEL) {
            $env:OLLAMA_NUM_PARALLEL = "1"
        }
        Write-Host "Ollama is not running. Starting Ollama (Flash Attention + KV Cache q8_0, max_models=1, parallel=1)..."
        $OllamaProcess = Start-Process -FilePath "ollama" -ArgumentList "serve" `
            -WindowStyle Hidden -PassThru
        $StartedOllama = $true
        Write-Host "Waiting for Ollama to be ready..."
        Wait-OllamaReady
    } else {
        Write-Host "Ollama is already running."
    }

    Assert-ModelInstalled
    Write-Host "Loading model and checking GPU: $OllamaModel"
    Load-OllamaModel
    Assert-ModelUsesGpu
    Write-Host "GPU verification passed."

    if (-not (Test-Path $Python)) {
        throw "Python virtual environment was not found: $Python"
    }

    Write-Host "Starting backend..."
    Write-Host "Press CTRL+C to stop backend$(if ($StartedOllama) { ' and Ollama.' } else { '.' })"
    Push-Location $ServerDir
    $PushedLocation = $true
    & $Python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
} finally {
    if ($PushedLocation) {
        Pop-Location
    }
    Write-Host ""
    Write-Host "Releasing Ollama GPU memory..."
    Stop-OllamaModel

    if ($StartedOllama -and $null -ne $OllamaProcess) {
        Write-Host "Stopping Ollama instance started by this script..."
        Stop-Process -Id $OllamaProcess.Id -Force -ErrorAction SilentlyContinue
    }
}
