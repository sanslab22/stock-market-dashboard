param(
  [switch]$IncludeOutsideSession
)

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$DashboardScript = Join-Path $RootDir "start_dashboard.ps1"
& $DashboardScript -Mock -IncludeOutsideSession:$IncludeOutsideSession
