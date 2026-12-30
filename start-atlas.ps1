# Atlas Search one-click launcher for Windows.
# Starts the backend (port 8000) and frontend (port 3000) in two windows,
# waits for the frontend, then opens it in the default browser.
# Called by start-atlas.bat.

$ErrorActionPreference = 'Stop'

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $ProjectRoot 'backend'
$FrontendDir = Join-Path $ProjectRoot 'frontend'
$BackendUrl = 'http://127.0.0.1:8000'
$FrontendUrl = 'http://127.0.0.1:3000'
$WaitSeconds = 180

function Write-Info([string]$Message) {
    Write-Host "[Atlas] $Message"
}

function Fail([string]$Message) {
    Write-Host ""
    Write-Host "[ERROR] $Message" -ForegroundColor Red
    exit 1
}

function Test-PortOpen([int]$Port) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $task = $client.ConnectAsync('127.0.0.1', $Port)
        if ($task.Wait(500)) { return $client.Connected }
        return $false
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

function Test-Url([string]$Url) {
    try {
        $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
        return ($resp.StatusCode -ge 200 -and $resp.StatusCode -lt 400)
    } catch {
        return $false
    }
}

function Find-Uv {
    $cmd = Get-Command uv.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidates = @(
        (Join-Path $env:APPDATA 'Python\Python312\Scripts\uv.exe'),
        (Join-Path $env:APPDATA 'Python\Scripts\uv.exe'),
        (Join-Path $env:USERPROFILE '.local\bin\uv.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\uv\uv.exe')
    )
    foreach ($p in $candidates) {
        if ($p -and (Test-Path -LiteralPath $p)) { return $p }
    }
    return $null
}

function Find-Npm {
    $cmd = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if (-not $cmd) { return $null }
    $old = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        $null = & $cmd.Source --version 2>$null
        if ($LASTEXITCODE -eq 0) { return $cmd.Source }
    } catch {
    } finally {
        $ErrorActionPreference = $old
    }
    return $null
}

function Find-Bun {
    $cmd = Get-Command bun.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidates = @()
    if ($env:FREEBUFF_BUN) { $candidates += $env:FREEBUFF_BUN }
    $candidates += (Join-Path $env:LOCALAPPDATA 'Programs\@codebufffreebuff-desktop\resources\bun\bun.exe')
    $candidates += (Join-Path $env:USERPROFILE '.bun\bin\bun.exe')
    foreach ($p in $candidates) {
        if ($p -and (Test-Path -LiteralPath $p)) { return $p }
    }
    return $null
}

function Quote-PS([string]$Value) {
    return $Value.Replace("'", "''")
}

function Start-AtlasWindow([string]$Title, [string]$Directory, [string]$Command) {
    $inner = "`$Host.UI.RawUI.WindowTitle = '$(Quote-PS $Title)'; "
    $inner += "Set-Location -LiteralPath '$(Quote-PS $Directory)'; "
    $inner += $Command
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($inner))
    Start-Process -FilePath 'powershell.exe' -ArgumentList @(
        '-NoExit', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', $encoded
    ) | Out-Null
}

try {
    Set-Location -LiteralPath $ProjectRoot
    Write-Info "Project folder: $ProjectRoot"

    $backendUp = Test-PortOpen 8000
    $frontendUp = Test-PortOpen 3000

    if ($backendUp -and $frontendUp) {
        Write-Info 'Atlas Search is already running. Opening the browser.'
        Start-Process $FrontendUrl
        exit 0
    }

    $startBackend = -not $backendUp
    $startFrontend = -not $frontendUp

    # --- Backend ---
    if ($startBackend) {
        $venvPython = Join-Path $BackendDir '.venv\Scripts\python.exe'
        $uv = $null
        if (-not (Test-Path -LiteralPath $venvPython)) {
            $uv = Find-Uv
            if (-not $uv) {
                Fail 'uv was not found. Install uv first (pip install --user uv), then run start-atlas.bat again.'
            }
            Write-Info 'Backend packages are missing. Running uv sync in backend ...'
            Push-Location -LiteralPath $BackendDir
            try {
                & $uv sync --all-extras --group dev
                if ($LASTEXITCODE -ne 0) { Fail "uv sync failed with exit code $LASTEXITCODE. Read the output above." }
            } finally {
                Pop-Location
            }
            if (-not (Test-Path -LiteralPath $venvPython)) {
                Fail "Backend setup did not create $venvPython. Check the uv output above."
            }
        }
        if (-not $uv) { $uv = Find-Uv }
        if (-not $uv) {
            Fail 'uv was not found. Install uv first (pip install --user uv), then run start-atlas.bat again.'
        }
        Write-Info 'Starting backend on port 8000 in a new window ...'
        $backendCommand = "& '$(Quote-PS $uv)' run uvicorn app.main:app --host 127.0.0.1 --port 8000"
        Start-AtlasWindow 'Atlas Search - Backend (port 8000)' $BackendDir $backendCommand
    } else {
        Write-Info 'Port 8000 is already in use. Not starting a second backend.'
    }

    # --- Frontend ---
    if ($startFrontend) {
        $nodeModules = Join-Path $FrontendDir 'node_modules'
        $npm = Find-Npm
        $bun = Find-Bun

        if (-not (Test-Path -LiteralPath $nodeModules)) {
            if ($npm) {
                Write-Info 'Frontend packages are missing. Running npm install in frontend ...'
                Push-Location -LiteralPath $FrontendDir
                try {
                    & $npm install
                    if ($LASTEXITCODE -ne 0) { Fail "npm install failed with exit code $LASTEXITCODE. Read the output above." }
                } finally {
                    Pop-Location
                }
            } elseif ($bun) {
                Write-Info 'Frontend packages are missing. npm is not usable, so running bun install in frontend ...'
                Push-Location -LiteralPath $FrontendDir
                try {
                    & $bun install
                    if ($LASTEXITCODE -ne 0) { Fail "bun install failed with exit code $LASTEXITCODE. Read the output above." }
                } finally {
                    Pop-Location
                }
            } else {
                Fail 'npm and bun were not found. Install Node.js (with npm), then run start-atlas.bat again.'
            }
            if (-not (Test-Path -LiteralPath $nodeModules)) {
                Fail "Frontend setup did not create $nodeModules. Check the install output above."
            }
        }

        if ($npm) {
            Write-Info 'Starting frontend on port 3000 in a new window ...'
            $frontendCommand = "& '$(Quote-PS $npm)' run dev"
        } elseif ($bun) {
            Write-Info 'npm is not usable here. Starting frontend with bun on port 3000 in a new window ...'
            $frontendCommand = "& '$(Quote-PS $bun)' run dev"
        } else {
            Fail 'npm and bun were not found. Install Node.js (with npm), then run start-atlas.bat again.'
        }
        Start-AtlasWindow 'Atlas Search - Frontend (port 3000)' $FrontendDir $frontendCommand
    } else {
        Write-Info 'Port 3000 is already in use. Not starting a second frontend.'
    }

    # --- Wait for the frontend ---
    Write-Info "Waiting for $FrontendUrl ..."
    $deadline = (Get-Date).AddSeconds($WaitSeconds)
    $ready = $false
    while ((Get-Date) -lt $deadline) {
        if (Test-Url $FrontendUrl) { $ready = $true; break }
        Start-Sleep -Seconds 1
    }

    if (-not $ready) {
        if (Test-PortOpen 3000) {
            Fail "Port 3000 is in use, but $FrontendUrl does not answer. Close the other program on port 3000, then try again. Check the server windows for errors."
        }
        Fail "The frontend did not answer at $FrontendUrl within $WaitSeconds seconds. Check the two server windows for errors."
    }

    if ($startBackend) {
        Write-Info "Backend URL: $BackendUrl"
    }
    Write-Info "Frontend is ready: $FrontendUrl"
    Start-Process $FrontendUrl
    Write-Info 'Atlas Search is running. Keep the two server windows open while you use it.'
    Write-Info 'To stop Atlas Search, close the Backend and Frontend windows.'
    exit 0
} catch {
    Write-Host ""
    Write-Host "[ERROR] $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
