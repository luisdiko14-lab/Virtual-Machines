$ErrorActionPreference = 'SilentlyContinue'
$endpoint = 'http://10.0.2.2:8765/api/guest-telemetry'
$token = '__TOKEN__'
while ($true) {
  try {
    $os = Get-CimInstance Win32_OperatingSystem
    $cpu = (Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average
    $disks = @(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | ForEach-Object {
      @{ device=$_.DeviceID; size=[int64]$_.Size; free=[int64]$_.FreeSpace }
    })
    $payload = @{ cpu_percent=[math]::Round($cpu,1); ram_total=[int64]$os.TotalVisibleMemorySize*1024; ram_free=[int64]$os.FreePhysicalMemory*1024; uptime_seconds=[int64]((Get-Date)-$os.LastBootUpTime).TotalSeconds; disks=$disks; computer=$env:COMPUTERNAME; updated=(Get-Date).ToUniversalTime().ToString('o') }
    Invoke-RestMethod -Uri $endpoint -Method Post -Headers @{ Authorization="Bearer $token" } -ContentType 'application/json' -Body ($payload | ConvertTo-Json -Depth 4 -Compress) -TimeoutSec 8 | Out-Null
  } catch {}
  Start-Sleep -Seconds 15
}