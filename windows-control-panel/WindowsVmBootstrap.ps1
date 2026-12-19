# Windows 10 VM first-boot and every-startup bootstrap.
# Runs as SYSTEM from a scheduled task installed by Windows unattended setup.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$log = 'C:\ProgramData\WindowsVmBootstrap.log'
try { Start-Transcript -Path $log -Append | Out-Null } catch {}

function Write-Status([string]$Message) {
    Write-Output "[$(Get-Date -Format s)] $Message"
}

try {
    Write-Status 'Windows VM bootstrap started.'

    # Collect what Windows itself enumerates; this distinguishes attached QEMU
    # adapters from drivers that Windows successfully loaded for those adapters.
    function Write-GpuInventory {
        $reportPath = 'C:\ProgramData\GPU-Configuration.txt'
        $desktopPath = 'C:\Users\Public\Desktop\GPU-Configuration.txt'
        $lines = [System.Collections.Generic.List[string]]::new()
        $lines.Add("Windows GPU configuration - $(Get-Date -Format s)")
        $lines.Add("Computer: $env:COMPUTERNAME")
        $lines.Add('')
        $lines.Add('=== Win32_VideoController ===')
        try {
            $controllers = @(Get-CimInstance Win32_VideoController -ErrorAction Stop)
            if ($controllers.Count -eq 0) { $lines.Add('No video controllers returned by WMI.') }
            foreach ($gpu in $controllers) {
                $lines.Add(($gpu | Select-Object Name,AdapterCompatibility,VideoProcessor,DriverVersion,DriverDate,PNPDeviceID,Status,CurrentHorizontalResolution,CurrentVerticalResolution | Format-List | Out-String).Trim())
            }
        } catch { $lines.Add("WMI video-controller query failed: $($_.Exception.Message)") }
        $lines.Add('')
        $lines.Add('=== PnP Display-class devices ===')
        try {
            $displayDevices = @(Get-PnpDevice -Class Display -ErrorAction Stop)
            if ($displayDevices.Count -eq 0) { $lines.Add('No Display-class PnP devices returned.') }
            foreach ($device in $displayDevices) {
                $lines.Add(($device | Select-Object Status,Class,FriendlyName,InstanceId,Problem | Format-List | Out-String).Trim())
            }
        } catch { $lines.Add("PnP display query failed: $($_.Exception.Message)") }
        $lines.Add('')
        $lines.Add('Note: an adapter listed as Microsoft Basic Display Adapter or with a problem code is detected but may not have its vendor driver installed.')
        $body = $lines -join [Environment]::NewLine
        Set-Content -LiteralPath $reportPath -Value $body -Encoding UTF8
        New-Item -ItemType Directory -Path (Split-Path $desktopPath) -Force | Out-Null
        Set-Content -LiteralPath $desktopPath -Value $body -Encoding UTF8
        Write-Status "GPU inventory saved to $reportPath and the Public Desktop."
        Write-Output $body
    }

    # Allow Plug and Play and display drivers to finish enumerating after boot.
    Start-Sleep -Seconds 20
    Write-GpuInventory

    # Wait for the guest NIC and DNS before attempting application downloads.
    $curlExe = "$env:SystemRoot\System32\curl.exe"
    $networkReady = $false
    for ($attempt = 0; $attempt -lt 60 -and -not $networkReady; $attempt++) {
        & $curlExe -fsSL --connect-timeout 8 --max-time 15 'https://ninite.com/' -o NUL 2>$null
        if ($LASTEXITCODE -eq 0) { $networkReady = $true; break }
        Start-Sleep -Seconds 10
    }
    if ($networkReady) {
        Write-Status 'Internet and DNS connectivity verified.'
    } else {
        Write-Status 'Network probe timed out; installer downloads will still retry.'
    }

    # The 1 PB disk is sparse and restored from the preceding VM snapshot.
    # Never initialize or format the Windows system disk (disk 0).
    $usbDisk = $null
    for ($attempt = 0; $attempt -lt 60 -and -not $usbDisk; $attempt++) {
        $usbDisk = Get-Disk -ErrorAction SilentlyContinue | Where-Object {
            $_.Number -ne 0 -and $_.Size -ge 900000000000000 -and $_.Size -lt 1100000000000000
        } | Select-Object -First 1
        if (-not $usbDisk) { Start-Sleep -Seconds 2 }
    }

    if (-not $usbDisk) {
        Write-Status 'WARNING: 1 PB USB disk was not detected during the retry window.'
    }
    else {
        $eVolume = Get-Volume -DriveLetter E -ErrorAction SilentlyContinue
        if ($eVolume -and $eVolume.DriveType -eq 'CD-ROM') { mountvol E: /D | Out-Null }

        if ($usbDisk.PartitionStyle -eq 'RAW') {
            Initialize-Disk -Number $usbDisk.Number -PartitionStyle GPT -PassThru | Out-Null
        }

        $usbPartition = Get-Partition -DiskNumber $usbDisk.Number -ErrorAction SilentlyContinue |
            Where-Object { $_.Type -ne 'Reserved' } |
            Select-Object -First 1

        if (-not $usbPartition) {
            $usbPartition = New-Partition -DiskNumber $usbDisk.Number -UseMaximumSize -DriveLetter E
        }
        elseif ($usbPartition.DriveLetter -ne 'E') {
            $eVolume = Get-Volume -DriveLetter E -ErrorAction SilentlyContinue
            if ($eVolume -and $eVolume.DriveType -eq 'CD-ROM') { mountvol E: /D | Out-Null }
            Set-Partition -DiskNumber $usbDisk.Number -PartitionNumber $usbPartition.PartitionNumber -NewDriveLetter E
            $usbPartition = Get-Partition -DiskNumber $usbDisk.Number -PartitionNumber $usbPartition.PartitionNumber
        }

        $usbVolume = Get-Volume -DriveLetter E -ErrorAction SilentlyContinue
        if (-not $usbVolume -or -not $usbVolume.FileSystem) {
            Format-Volume -Partition $usbPartition -FileSystem NTFS -AllocationUnitSize 262144 -NewFileSystemLabel 'USB' -Confirm:$false -Force | Out-Null
        }
        Write-Status '1 PB virtual USB disk is available as E: (NTFS, 256 KiB allocation units).'
    }

    # Run the full selected Ninite bundle first; fall back to Ninite's Python package.
    $fullNiniteMarker = 'C:\ProgramData\NiniteVM.done'
    $pythonNiniteMarker = 'C:\ProgramData\NinitePythonFallback.done'
    $ninitePath = 'C:\ProgramData\NiniteVM.exe'
    if (-not (Test-Path $fullNiniteMarker)) {
        $fullNiniteUrl = 'https://ninite.com/.net4.8.1-.net8-.netx8-7zip-chrome-edgewebview2-git-malwarebytes-python-python3-pythonx3-vcredistarm15-vcredistx05-vcredistx08-vcredistx10-vcredistx12-vcredistx13-vcredistx15/ninite.exe'
        try {
            Remove-Item $ninitePath -Force -ErrorAction SilentlyContinue
            & "$env:SystemRoot\System32\curl.exe" -fL --retry 5 --retry-all-errors --retry-delay 5 --connect-timeout 30 --max-time 1800 $fullNiniteUrl -o $ninitePath
            if ($LASTEXITCODE -ne 0 -or -not (Test-Path $ninitePath) -or (Get-Item $ninitePath).Length -lt 50000) {
                throw 'The full Ninite bundle download failed or returned an incomplete installer.'
            }
            $signature = Get-AuthenticodeSignature -FilePath $ninitePath
            if ($signature.Status -ne 'Valid') { throw "Ninite Authenticode signature is invalid: $($signature.Status)" }
            $niniteProcess = Start-Process -FilePath $ninitePath -Wait -PassThru
            if ($niniteProcess.ExitCode -ne 0) { throw "Ninite exited with code $($niniteProcess.ExitCode)." }
            New-Item -ItemType File -Path $fullNiniteMarker -Force | Out-Null
            Write-Status 'Full Ninite bundle download, signature check and installer process completed.'
        }
        catch {
            Write-Status "Full Ninite bundle failed: $($_.Exception.Message)"
        }
    }

    if (-not (Test-Path $fullNiniteMarker) -and -not (Test-Path $pythonNiniteMarker)) {
        try {
            $pythonNiniteUrl = 'https://ninite.com/python3/ninite.exe'
            Remove-Item $ninitePath -Force -ErrorAction SilentlyContinue
            & "$env:SystemRoot\System32\curl.exe" -fL --retry 5 --retry-all-errors --retry-delay 5 --connect-timeout 30 --max-time 1800 $pythonNiniteUrl -o $ninitePath
            if ($LASTEXITCODE -ne 0 -or -not (Test-Path $ninitePath) -or (Get-Item $ninitePath).Length -lt 50000) {
                throw 'The Ninite Python fallback download failed or returned an incomplete installer.'
            }
            $signature = Get-AuthenticodeSignature -FilePath $ninitePath
            if ($signature.Status -ne 'Valid') { throw "Ninite fallback Authenticode signature is invalid: $($signature.Status)" }
            $niniteProcess = Start-Process -FilePath $ninitePath -Wait -PassThru
            if ($niniteProcess.ExitCode -ne 0) { throw "Ninite Python fallback exited with code $($niniteProcess.ExitCode)." }
            New-Item -ItemType File -Path $pythonNiniteMarker -Force | Out-Null
            Write-Status 'Ninite Python fallback completed.'
        }
        catch {
            Write-Status "Ninite Python fallback failed: $($_.Exception.Message)"
        }
    }

    # Python 3.15: Ninite first; use the official python.org installer if absent.
    $pythonExe = 'C:\Program Files\Python315\python.exe'
    $pythonOk = $false
    $pyLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        & $pyLauncher.Source -3.15 --version
        if ($LASTEXITCODE -eq 0) { $pythonOk = $true }
    }
    if (-not $pythonOk -and (Test-Path $pythonExe)) {
        & $pythonExe --version
        if ($LASTEXITCODE -eq 0) { $pythonOk = $true }
    }

    if (-not $pythonOk) {
        $installer = 'C:\ProgramData\python-3.15.3-amd64.exe'
        $pythonUrl = 'https://www.python.org/ftp/python/3.15.3/python-3.15.3-amd64.exe'
        & "$env:SystemRoot\System32\curl.exe" -fL --retry 6 --retry-all-errors --retry-delay 5 --connect-timeout 30 --max-time 1800 $pythonUrl -o $installer
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path $installer)) { throw 'Python.org installer download failed.' }

        $expectedHash = 'fe13ff24929b14629d05df373260205465162c847e940ecd00afe7a30b182403'
        $actualHash = (Get-FileHash -Path $installer -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($actualHash -ne $expectedHash) { throw "Python installer SHA-256 mismatch: $actualHash" }

        $pythonProcess = Start-Process -FilePath $installer -ArgumentList '/quiet InstallAllUsers=1 PrependPath=1 Include_test=0' -Wait -PassThru
        if ($pythonProcess.ExitCode -ne 0) { throw "Python installer exited with code $($pythonProcess.ExitCode)." }
    }

    # Only mark Python done after executing the interpreter and reading its version.
    $pythonOk = $false
    for ($attempt = 0; $attempt -lt 30 -and -not $pythonOk; $attempt++) {
        $pyLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
        if ($pyLauncher) {
            & $pyLauncher.Source -3.15 --version
            if ($LASTEXITCODE -eq 0) { $pythonOk = $true; break }
        }
        if (Test-Path $pythonExe) {
            & $pythonExe --version
            if ($LASTEXITCODE -eq 0) { $pythonOk = $true; break }
        }
        Start-Sleep -Seconds 2
    }
    if (-not $pythonOk) { throw 'Python 3.15 could not be verified after installation.' }

    New-Item -ItemType File -Path 'C:\ProgramData\Python315.done' -Force | Out-Null
    Write-GpuInventory
    Write-Status 'Python 3.15 installed and verified.'
    Write-Status 'Windows VM bootstrap finished.'
}
catch {
    Write-Status "BOOTSTRAP ERROR: $($_.Exception.Message)"
    exit 1
}
finally {
    try { Stop-Transcript | Out-Null } catch {}
}
