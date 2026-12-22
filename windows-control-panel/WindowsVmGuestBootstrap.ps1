$ErrorActionPreference = 'Stop'
$token = '__TOKEN__'
$agent = Join-Path $env:ProgramData 'WindowsVmTelemetry.ps1'
$uri = 'http://10.0.2.2:8765/api/guest-agent.ps1'
Invoke-WebRequest -UseBasicParsing -Uri $uri -Headers @{ Authorization = "Bearer $token" } -OutFile $agent
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -File "' + $agent + '"')
$trigger = New-ScheduledTaskTrigger -AtStartup
Register-ScheduledTask -TaskName 'WindowsVmTelemetry' -Action $action -Trigger $trigger -User 'SYSTEM' -RunLevel Highest -Force | Out-Null
Start-ScheduledTask -TaskName 'WindowsVmTelemetry'
Write-Output 'Windows guest telemetry agent installed and started.'