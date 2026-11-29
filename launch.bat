@echo off
setlocal
cd /d "%~dp0"
where dotnet >nul 2>nul
if errorlevel 1 (
  echo .NET 10 SDK or Desktop Runtime is required.
  echo Install: https://dotnet.microsoft.com/download/dotnet/10.0
  pause
  exit /b 1
)
dotnet run --project "VirtualMachines\VirtualMachines.csproj" -c Release
if errorlevel 1 pause