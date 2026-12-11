$ErrorActionPreference = 'Stop'
$ProjectRoot = $PSScriptRoot
$PythonPath = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
$BackendPath = Join-Path $ProjectRoot 'backend'

if (-not (Test-Path -LiteralPath $PythonPath)) { throw '没有找到项目 Python 环境，请先运行 setup.ps1。' }
Push-Location -LiteralPath $BackendPath
try {
  & $PythonPath manage.py cleanup_retention
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
  Pop-Location
}
