param(
  [switch]$IncludeOutsideSession,
  [switch]$Mock
)

$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $RootDir ".venv\Scripts\python.exe"
$Node = Get-Command "node.exe" -ErrorAction SilentlyContinue
$ViteScript = Join-Path $RootDir "frontend\node_modules\vite\bin\vite.js"

if (-not (Test-Path $Python)) {
  $PythonCommand = Get-Command "python" -ErrorAction SilentlyContinue
  if (-not $PythonCommand) {
    throw "Python 3 is required. Install it or create .venv in the repository root."
  }
  $Python = $PythonCommand.Source
}
if (-not $Node) {
  throw "Node.js is required to run the dashboard frontend."
}
if (-not (Test-Path $ViteScript)) {
  throw "Frontend dependencies are missing. Run: npm --prefix frontend install"
}

function Test-PortFree([int]$Port) {
  $Listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
  try {
    $Listener.Start()
    return $true
  }
  catch [System.Net.Sockets.SocketException] {
    return $false
  }
  finally {
    $Listener.Stop()
  }
}

function Assert-PortFree([int]$Port) {
  if (-not (Test-PortFree $Port)) {
    throw "Port $Port is already in use. Stop the existing process before starting the dashboard."
  }
}

function Wait-PortFree([int]$Port) {
  for ($Attempt = 0; $Attempt -lt 15; $Attempt++) {
    if (Test-PortFree $Port) {
      return
    }
    Start-Sleep -Seconds 1
  }
  throw "Port $Port is still in use after stopping the dashboard."
}

function Wait-PortListening([int]$Port, $Process) {
  while (Test-PortFree $Port) {
    if ($Process.HasExited) {
      throw "The market data API exited before becoming ready."
    }
    Start-Sleep -Seconds 1
  }
}

Assert-PortFree 8010
Assert-PortFree 5173

$ApiScript = Join-Path $RootDir "backend\scripts\realtime_api.py"
$ApiProcess = $null
$FrontendProcess = $null
$PreviousOutsideSession = $env:VITE_INCLUDE_OUTSIDE_SESSION
$PreviousMockData = $env:VITE_USE_MOCK_DATA

function Stop-ProcessTree($Process) {
  if ($null -ne $Process -and -not $Process.HasExited) {
    & taskkill.exe /PID $Process.Id /T /F | Out-Null
  }
}

try {
  $ApiArguments = "`"$ApiScript`""
  if ($Mock) {
    $ApiArguments += " --mock"
  }
  $ApiProcess = Start-Process `
    -FilePath $Python `
    -ArgumentList $ApiArguments `
    -WorkingDirectory $RootDir `
    -PassThru `
    -NoNewWindow

  if ($Mock) {
    Write-Host "Dashboard starting with generated provider mock data. Press Ctrl+C to stop backend and frontend."
  }
  else {
    Write-Host "Enter the Robinhood password when prompted; the dashboard UI starts after you submit it."
  }
  Wait-PortListening 8010 $ApiProcess
  if ($IncludeOutsideSession) {
    $env:VITE_INCLUDE_OUTSIDE_SESSION = "1"
  }
  else {
    $env:VITE_INCLUDE_OUTSIDE_SESSION = "0"
  }
  if ($Mock) {
    $env:VITE_USE_MOCK_DATA = "1"
  }
  else {
    $env:VITE_USE_MOCK_DATA = "0"
  }

  $ViteArguments = "`"$ViteScript`" --host 127.0.0.1"
  $FrontendProcess = Start-Process `
    -FilePath $Node.Source `
    -ArgumentList $ViteArguments `
    -WorkingDirectory (Join-Path $RootDir "frontend") `
    -PassThru `
    -NoNewWindow
  $FrontendProcess.WaitForExit()
  if ($FrontendProcess.ExitCode -ne 0) {
    throw "The frontend dev server exited with code $($FrontendProcess.ExitCode)."
  }
}
finally {
  if ($null -ne $PreviousOutsideSession) {
    $env:VITE_INCLUDE_OUTSIDE_SESSION = $PreviousOutsideSession
  }
  else {
    Remove-Item Env:VITE_INCLUDE_OUTSIDE_SESSION -ErrorAction SilentlyContinue
  }
  if ($null -ne $PreviousMockData) {
    $env:VITE_USE_MOCK_DATA = $PreviousMockData
  }
  else {
    Remove-Item Env:VITE_USE_MOCK_DATA -ErrorAction SilentlyContinue
  }
  Stop-ProcessTree $FrontendProcess
  Stop-ProcessTree $ApiProcess
  Wait-PortFree 5173
  Wait-PortFree 8010
}
