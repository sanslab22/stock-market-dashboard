$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $RootDir ".venv\Scripts\python.exe"
$Npm = Get-Command "npm.cmd" -ErrorAction SilentlyContinue
$Vite = Join-Path $RootDir "frontend\node_modules\.bin\vite.cmd"

if (-not (Test-Path $Python)) {
  $PythonCommand = Get-Command "python" -ErrorAction SilentlyContinue
  if (-not $PythonCommand) {
    throw "Python 3 is required. Install it or create .venv in the repository root."
  }
  $Python = $PythonCommand.Source
}
if (-not $Npm) {
  throw "npm is required to run the dashboard frontend."
}
if (-not (Test-Path $Vite)) {
  throw "Frontend dependencies are missing. Run: npm --prefix frontend install"
}

$ApiScript = Join-Path $RootDir "backend\scripts\realtime_api.py"
$StreamerScript = Join-Path $RootDir "backend\scripts\stream_mock_data.py"
$StreamInterval = if ($env:STREAM_INTERVAL) { $env:STREAM_INTERVAL } else { "10" }
$ApiProcess = $null
$StreamerProcess = $null

function Stop-ProcessTree($Process) {
  if ($null -ne $Process -and -not $Process.HasExited) {
    & taskkill.exe /PID $Process.Id /T /F | Out-Null
  }
}

try {
  $ApiProcess = Start-Process `
    -FilePath $Python `
    -ArgumentList "`"$ApiScript`"" `
    -WorkingDirectory $RootDir `
    -PassThru `
    -NoNewWindow
  $StreamerProcess = Start-Process `
    -FilePath $Python `
    -ArgumentList "`"$StreamerScript`" --interval $StreamInterval" `
    -WorkingDirectory $RootDir `
    -PassThru `
    -NoNewWindow

  Write-Host "Dashboard starting. Press Ctrl+C to stop all services."
  Push-Location (Join-Path $RootDir "frontend")
  try {
    & $Npm.Source run dev -- --host 127.0.0.1
    if ($LASTEXITCODE -ne 0) {
      throw "The frontend dev server exited with code $LASTEXITCODE."
    }
  }
  finally {
    Pop-Location
  }
}
finally {
  Stop-ProcessTree $StreamerProcess
  Stop-ProcessTree $ApiProcess
}
