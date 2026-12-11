$ErrorActionPreference = 'Stop'
$ProjectRoot = $PSScriptRoot
$RuntimePath = Join-Path $ProjectRoot '.runtime'
foreach ($name in @('frontend.pid','backend.pid')) {
  $PidFile = Join-Path $RuntimePath $name
  if (-not (Test-Path -LiteralPath $PidFile)) { continue }
  $ProcessId = 0
  try { $ProcessId = [int](Get-Content -LiteralPath $PidFile -Raw).Trim() } catch { $ProcessId = 0 }
  if ($ProcessId -gt 0) {
    $ProcessInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $ProcessId" -ErrorAction SilentlyContinue
    if ($ProcessInfo -and $ProcessInfo.CommandLine -and $ProcessInfo.CommandLine.Contains($ProjectRoot)) {
      Stop-Process -Id $ProcessId -Force -ErrorAction SilentlyContinue
    }
  }
  Remove-Item -LiteralPath $PidFile -Force -ErrorAction SilentlyContinue
}
Write-Host '本项目启动的服务已停止。'
