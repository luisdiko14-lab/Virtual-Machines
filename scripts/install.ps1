$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$project = Join-Path $root "VirtualMachines\VirtualMachines.csproj"
Write-Host "Virtual Machines - Windows build" -ForegroundColor Cyan
if (-not (Get-Command dotnet -ErrorAction SilentlyContinue)) {
  Write-Error ".NET 10 SDK is required. Install it from https://dotnet.microsoft.com/download/dotnet/10.0"
}
dotnet --version
dotnet publish $project -c Release -r win-x64 --self-contained false -p:PublishSingleFile=true -o (Join-Path $root "dist")
if ($LASTEXITCODE -ne 0) { throw "Publish failed with exit code $LASTEXITCODE" }
Write-Host "Build complete: $root\dist\VirtualMachines.exe" -ForegroundColor Green