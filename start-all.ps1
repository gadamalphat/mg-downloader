param(
  [switch]$SkipInstall
)

$ErrorActionPreference = 'Stop'

$root = $PSScriptRoot
if (-not $root) { $root = (Get-Location).Path }
$backendDir = Join-Path $root 'backend'
$frontendDir = Join-Path $root 'frontend'
$logDir = Join-Path $root 'logs'

function Ensure-Command($name, $hint) {
  if (-not (Get-Command $name -ErrorAction SilentlyContinue)) {
    throw "Command '$name' not found. $hint"
  }
}

function Resolve-PythonCmd {
  $py = Get-Command 'py' -ErrorAction SilentlyContinue
  if ($py) { return @($py.Source, @('-3')) }
  $python = Get-Command 'python' -ErrorAction SilentlyContinue
  if ($python) { return @($python.Source, @()) }
  throw "Python not found. Please install Python 3."
}

function Resolve-NpmCmd {
  $npmCmd = Get-Command 'npm.cmd' -ErrorAction SilentlyContinue
  if ($npmCmd) { return $npmCmd.Source }
  $npm = Get-Command 'npm' -ErrorAction SilentlyContinue
  if ($npm) { return $npm.Source }
  throw "npm not found. Please install Node.js."
}

function Wait-HttpReady($url, $timeoutSec) {
  $deadline = (Get-Date).AddSeconds($timeoutSec)
  while ((Get-Date) -lt $deadline) {
    try {
      $resp = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 2
      if ($resp.StatusCode -ge 200 -and $resp.StatusCode -lt 500) {
        return $true
      }
    } catch {
      Start-Sleep -Milliseconds 500
    }
  }
  return $false
}

function Stop-ProcessSafe($p) {
  if ($null -ne $p -and -not $p.HasExited) {
    try {
      Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
    } catch {}
  }
}

function Clear-Port($port) {
  $connections = Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue
  foreach ($conn in $connections) {
    if ($conn.State -eq 'Listen') {
      Write-Host "  Killing PID $($conn.OwningProcess) on port $port" -ForegroundColor DarkGray
      Stop-Process -Id $conn.OwningProcess -Force -ErrorAction SilentlyContinue
    }
  }
}

Write-Host '== MangoTV Downloader One-Click Start ==' -ForegroundColor Cyan

$pyInfo = Resolve-PythonCmd
$pythonExe = $pyInfo[0]
$pythonPrefix = $pyInfo[1]
$npmExe = Resolve-NpmCmd

if (-not (Test-Path $backendDir)) { throw "Backend directory not found: $backendDir" }
if (-not (Test-Path $frontendDir)) { throw "Frontend directory not found: $frontendDir" }

New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$backendOut = Join-Path $logDir 'backend.out.log'
$backendErr = Join-Path $logDir 'backend.err.log'
$frontendOut = Join-Path $logDir 'frontend.out.log'
$frontendErr = Join-Path $logDir 'frontend.err.log'

Write-Host '[1/6] Freeing ports 3000 and 8000...' -ForegroundColor Yellow
Clear-Port 3000
Clear-Port 8000

if (-not $SkipInstall) {
  Write-Host '[2/6] Installing/checking backend dependencies...' -ForegroundColor Yellow
  Push-Location $backendDir
  try {
    & $pythonExe @pythonPrefix -m pip install -r requirements.txt
  } finally {
    Pop-Location
  }

  Write-Host '[3/6] Installing/checking search engine (Puppeteer)...' -ForegroundColor Yellow
  $searchDir = Join-Path $backendDir 'core'
  if (Test-Path (Join-Path $searchDir 'package.json')) {
    Push-Location $searchDir
    try {
      & $npmExe install
    } finally {
      Pop-Location
    }
  }

  Write-Host '[4/6] Installing/checking frontend dependencies...' -ForegroundColor Yellow
  Push-Location $frontendDir
  try {
    & $npmExe install
  } finally {
    Pop-Location
  }
} else {
  Write-Host '[2/6] Skipped dependency install (-SkipInstall)' -ForegroundColor DarkYellow
}

Write-Host '[5/6] Starting backend...' -ForegroundColor Yellow
$backendCmd = if ($pythonPrefix.Count -gt 0) {
  '"' + $pythonExe + '" ' + ($pythonPrefix -join ' ') + ' main.py'
} else {
  '"' + $pythonExe + '" main.py'
}
$backendStart = '/c cd /d "' + $backendDir + '" && ' + $backendCmd + ' 1>>"' + $backendOut + '" 2>>"' + $backendErr + '"'
$backendProc = Start-Process -FilePath 'cmd.exe' -ArgumentList $backendStart -PassThru

Write-Host '[6/6] Starting frontend...' -ForegroundColor Yellow
$frontendStart = '/c cd /d "' + $frontendDir + '" && "' + $npmExe + '" run dev -- --host 0.0.0.0 --port 3000 1>>"' + $frontendOut + '" 2>>"' + $frontendErr + '"'
$frontendProc = Start-Process -FilePath 'cmd.exe' -ArgumentList $frontendStart -PassThru

$backendReady = Wait-HttpReady 'http://127.0.0.1:8000/api/health' 25
$frontendReady = Wait-HttpReady 'http://127.0.0.1:3000' 25

if (-not $backendReady -or -not $frontendReady) {
  Write-Host 'Startup check failed, stopping processes...' -ForegroundColor Red
  Stop-ProcessSafe $backendProc
  Stop-ProcessSafe $frontendProc
  Write-Host "backend log: $backendOut" -ForegroundColor DarkYellow
  Write-Host "frontend log: $frontendOut" -ForegroundColor DarkYellow
  throw "Service not ready in time. backend_ready=$backendReady, frontend_ready=$frontendReady"
}

Write-Host ''
Write-Host 'Startup successful:' -ForegroundColor Green
Write-Host '  Frontend: http://localhost:3000'
Write-Host '  Backend : http://localhost:8000'
Write-Host ''
Write-Host 'Press Ctrl+C to stop this script and both services.' -ForegroundColor Cyan

try {
  while ($true) {
    if ($backendProc.HasExited) {
      throw "Backend exited. Exit code: $($backendProc.ExitCode)"
    }
    if ($frontendProc.HasExited) {
      throw "Frontend exited. Exit code: $($frontendProc.ExitCode)"
    }
    Start-Sleep -Seconds 2
  }
} finally {
  Write-Host ''
  Write-Host 'Stopping backend and frontend...' -ForegroundColor Yellow
  Stop-ProcessSafe $backendProc
  Stop-ProcessSafe $frontendProc
  Write-Host 'Stopped.' -ForegroundColor Green
}
