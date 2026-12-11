$ErrorActionPreference = 'Stop'
$ProjectRoot = $PSScriptRoot
Set-Location -LiteralPath $ProjectRoot

if (-not (Test-Path -LiteralPath (Join-Path $ProjectRoot '.env'))) {
  Copy-Item -LiteralPath (Join-Path $ProjectRoot '.env.example') -Destination (Join-Path $ProjectRoot '.env')
  Write-Host '已复制 .env.example。请先填写 DB_PASSWORD 和 ARK_API_KEY，再重新运行 setup.ps1。' -ForegroundColor Yellow
  exit 1
}

$PythonPath = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $PythonPath)) {
  python -m venv (Join-Path $ProjectRoot '.venv')
}
& $PythonPath -m pip install -r (Join-Path $ProjectRoot 'backend\requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Python 依赖安装失败。' }

$FrontendPath = Join-Path $ProjectRoot 'frontend'
if (-not (Test-Path -LiteralPath (Join-Path $FrontendPath 'node_modules'))) {
  Push-Location -LiteralPath $FrontendPath
  try { npm install; if ($LASTEXITCODE -ne 0) { throw '前端依赖安装失败。' } }
  finally { Pop-Location }
}

Push-Location -LiteralPath (Join-Path $ProjectRoot 'backend')
try {
  & $PythonPath manage.py makemigrations studio
  if ($LASTEXITCODE -ne 0) { throw '数据库迁移文件生成失败。' }
  & $PythonPath manage.py migrate --noinput
  if ($LASTEXITCODE -ne 0) { throw '数据库迁移失败，请检查 MySQL 与 .env。' }
  & $PythonPath manage.py check
  if ($LASTEXITCODE -ne 0) { throw 'Django 配置检查失败。' }
} finally { Pop-Location }

Write-Host '准备完成。运行 .\start.ps1 启动应用。' -ForegroundColor Green
