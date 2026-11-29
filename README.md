# Virtual Machines

A Windows 11 desktop manager for real Android virtual devices. Phase 1 targets Android 14 (API 34), Google APIs, x86_64, and a Pixel 8 Pro-style profile. The application manages Google's official Android SDK, Emulator and ADB; it does not fake or simulate Android in a web view.

## Phase 1 configuration
- Windows 11 x64 host; Android 14 / API 34 Google APIs x86_64 image.
- Pixel 8 Pro-style AVD profile: 6 GB RAM, 4 CPU cores, 1344 × 2992 display, automatic GPU mode.
- Separate, resizable Google Android Emulator window; persistent virtual device storage.
- ADB device status and APK installation.
- SDK installed under `%LOCALAPPDATA%\\VirtualMachines\\AndroidSdk`.

## Requirements
Windows 11 x64, CPU virtualization (Intel VT-x or AMD-V), internet connection, and several GB of free disk space. The self-contained Windows publish includes the .NET runtime. Windows Hypervisor Platform (WHPX) is recommended for hardware acceleration. The app does not enable Windows features or reboot the PC automatically.

## Build
Run `scripts\\install.ps1` in PowerShell, or:

```powershell
dotnet publish .\\VirtualMachines\\VirtualMachines.csproj -c Release -r win-x64 --self-contained true -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -o .\\dist
```

For development: `dotnet run --project .\\VirtualMachines\\VirtualMachines.csproj`.

## First run
1. Click **Install Android components** to download Google's official command-line tools, platform-tools, emulator, Android 14 platform and Google APIs system image.
2. Click **Create / repair Pixel 8 Pro**.
3. Click **Start device**. First boot may take several minutes.
4. Wait for ADB to report a connected emulator, then install APK files.

The Google APIs system image is not a Play Store image. Play Store support is a separate image/device-profile choice. Review the SDK license terms before installing; the setup flow accepts the package licenses so installation can proceed.

## Troubleshooting
If acceleration is unavailable, enable CPU virtualization in UEFI/BIOS and Windows Hypervisor Platform in Windows Features, then reboot. Check acceleration with `emulator.exe -accel-check`. Retry SDK installation if downloads are interrupted. Review the in-app activity log for command errors.

## Roadmap
Phase 1: Android 14 emulator manager. Phase 2: multiple AVDs, snapshots, device controls and richer diagnostics. Future: QEMU-based VM management for Windows and Linux guests.

Android is a trademark of Google LLC. This independent project is not affiliated with Google. Android SDK packages remain subject to their respective terms.