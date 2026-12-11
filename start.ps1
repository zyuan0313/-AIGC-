$ErrorActionPreference = 'Stop'
$ProjectRoot = $PSScriptRoot
Set-Location -LiteralPath $ProjectRoot

if (-not (Test-Path -LiteralPath (Join-Path $ProjectRoot '.env'))) { throw '没有找到 .env，请先运行 setup.ps1。' }
$PythonPath = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
$VitePath = Join-Path $ProjectRoot 'frontend\node_modules\vite\bin\vite.js'
if (-not (Test-Path -LiteralPath $PythonPath) -or -not (Test-Path -LiteralPath $VitePath)) { throw '依赖还没有安装，请先运行 setup.ps1。' }

$RuntimePath = Join-Path $ProjectRoot '.runtime'
$LogsPath = Join-Path $ProjectRoot 'backend\logs'
New-Item -ItemType Directory -Force -Path $RuntimePath, $LogsPath | Out-Null

# Install/update the daily retention task for the current Windows user.
try {
  $CleanupScript = Join-Path $ProjectRoot 'run-retention-cleanup.ps1'
  $TaskName = 'SeedanceStudioRetentionCleanup'
  $PowerShellPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
  $TaskAction = New-ScheduledTaskAction -Execute $PowerShellPath -Argument ('-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "{0}"' -f $CleanupScript)
  $TaskTrigger = New-ScheduledTaskTrigger -Daily -At '3:00AM'
  $TaskSettings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
  $TaskPrincipal = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
  Register-ScheduledTask -TaskName $TaskName -Action $TaskAction -Trigger $TaskTrigger -Settings $TaskSettings -Principal $TaskPrincipal -Description 'Removes AIGC project TOS media after 7 days and DB logs after 15 days.' -Force | Out-Null
  Write-Host '每日素材与日志清理已安排（每天 03:00）。' -ForegroundColor DarkGreen
} catch {
  Write-Warning ('未能注册每日清理计划任务，可手动运行 .\run-retention-cleanup.ps1。原因：' + $_.Exception.Message)
}

$BackendLog = Join-Path $LogsPath 'server.stdout.log'
$FrontendLog = Join-Path $LogsPath 'frontend.stdout.log'
$PythonLog = Join-Path $LogsPath 'server.stderr.log'
$ViteErrorLog = Join-Path $LogsPath 'frontend.stderr.log'

$ManagePath = Join-Path $ProjectRoot 'backend\manage.py'
$Backend = Start-Process -FilePath $PythonPath -ArgumentList @($ManagePath,'runserver','127.0.0.1:8000','--noreload') -WorkingDirectory (Join-Path $ProjectRoot 'backend') -WindowStyle Hidden -PassThru -RedirectStandardOutput $BackendLog -RedirectStandardError $PythonLog
$NodePath = (Get-Command node.exe -ErrorAction Stop).Source
$Frontend = Start-Process -FilePath $NodePath -ArgumentList @($VitePath,'--host','127.0.0.1','--port','5173') -WorkingDirectory (Join-Path $ProjectRoot 'frontend') -WindowStyle Hidden -PassThru -RedirectStandardOutput $FrontendLog -RedirectStandardError $ViteErrorLog
Set-Content -LiteralPath (Join-Path $RuntimePath 'backend.pid') -Value $Backend.Id -Encoding ascii
Set-Content -LiteralPath (Join-Path $RuntimePath 'frontend.pid') -Value $Frontend.Id -Encoding ascii
Start-Sleep -Seconds 2
Write-Host '灵感工坊已启动。' -ForegroundColor Green
Write-Host '前端：http://127.0.0.1:5173'
Write-Host '后端：http://127.0.0.1:8000/api/health/'
Write-Host '停止服务：运行 .\stop.ps1'
Write-Host '日志：backend\logs\'
