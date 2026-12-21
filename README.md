# Virtual Machines

A free, temporary browser-based virtual machine project. It contains Android 14, Android 15, Android 16 and Android 17 emulator workflows, Windows 10 and Windows 11 QEMU/KVM browser VM workflows, and the existing local WPF Android device manager.

## NES Cloud emulator

The NES Cloud application lives in [`NES-Cloud`](NES-Cloud/README.md). It uses the locally bundled JSNES 3.1 engine to run actual iNES/NES 2.0 cartridges in the browser, with keyboard, gamepad, and touch controls. ROM downloads are size-bounded, checked for valid cartridge headers, protected against private-network/redirect SSRF, and stored per guest profile. Only download games you own or are legally permitted to use; this repository does not distribute commercial ROMs.

Run **Actions → NES Cloud Emulator → Run workflow** to start a temporary browser service on `ubuntu-latest`. It prints a Cloudflare Quick Tunnel URL and keeps the service alive for the selected session. The service is provisioned with up to a 12 GiB virtual-memory limit and three-core CPU affinity where runner capacity allows; the default guest tier remains 6 GiB/1 core and Premium requests 12 GiB/3 cores when available. Emulation runs in each visitor's own browser; the workflow does not claim that runner resources are allocated to a visitor's device. WebGL2 is used for pixel rendering when available, with Canvas 2D fallback, and the dashboard reports the actual renderer.

Guest ROMs, preferences, save states, and battery-backed RAM are atomically stored in `games.stored.zip` and synced every 30 seconds to the `nes-cloud-data` Git branch, with a recovery copy for interrupted archive writes. Configure `NES_SESSION_SECRET` as a repository Actions secret (at least 32 characters) to keep signed guest IDs stable across runs. To enable premium password checks, set `NES_PREMIUM_PASSWORD` as an Actions secret using the initialization credential supplied by the project owner; the secret is never embedded in the site. Premium is rejected when the runner cannot report the requested capacity, and per-guest hardware quotas/priority cannot be enforced on a shared GitHub-hosted session. A public repository exposes its data branch, so use a private repository if the archive must not be public.


## Compatibility status

### Good systems that work
- Windows 10
- Android 12
- Android 13
- Android 14
- Android 15

### Hard to run or currently not working reliably
- Linux
- Android 16
- Android 17
- iOS
- Windows 11

This is the project's current observed status. Results can vary with GitHub-hosted runner capacity, graphics acceleration, emulator compatibility and browser streaming performance.

## Windows 10 browser VM

Open [the Windows 10 setup page](windows10.html) for the touch-friendly configuration UI, or open **Actions → Launch Windows 10 Browser VM** directly.

Default configuration:
- Windows 10 Pro x64
- 14 GB requested guest RAM (automatically reduced to the largest safe supported setting when the runner cannot reserve enough host memory)
- 4 virtual CPU cores (the VM may overcommit the runner's available CPU threads)
- 1280 × 720 target desktop
- 100 GB dynamically allocated C: disk, plus a separately prepared optional 1 TB E: data disk
- 240-minute browser session
- USB tablet pointer support for touch-to-mouse input
- noVNC browser desktop with a fullscreen control and optional browser audio
- optional 10 TB E: data-disk mode and a fresh-install option that skips the saved snapshot

### First launch

1. Download a current Windows 10 x64 ISO using [Microsoft's official Windows 10 download page](https://www.microsoft.com/software-download/windows10).
2. Obtain the direct HTTPS ISO download URL from Microsoft's download flow. The URL is time-limited and must be pasted into the workflow's `windows_iso_url` input.
3. Open **Actions → Launch Windows 10 Browser VM → Run workflow**.
4. Keep the default settings or change them, paste the ISO URL, and start the job.
5. On a fresh install, wait for the runner to download the ISO, create the VM and start QEMU. A restored snapshot skips the ISO download. Open `PUBLIC_WINDOWS_URL` from the workflow log.
6. Windows setup is configured to install Windows 10 Pro and create a temporary local `CloudUser` account. First boot and installation can take several minutes.

The workflow requires a current direct HTTPS Microsoft ISO URL for a fresh installation; signed download URLs expire and are not stored as a workflow default. Windows activation is not bypassed; activate Windows with a valid licence. After a successful session in a **private** repository, the VM's qcow2 system disk, optional data disk and UEFI variables are saved as a ZIP snapshot on the `vm-snapshots-windows10` Git branch and restored on the next launch. Snapshot uploads are automatically skipped while the repository is public because a disk image can contain personal files. Select **Fresh install** to ignore the saved snapshot and reinstall Windows. Snapshot contents are unencrypted; anyone with repository read access can inspect them, so keep the repository private and do not store sensitive information in the VM.

Touch taps and drags are delivered as pointer/mouse input through QEMU's USB tablet and noVNC. This is touch-friendly remote control, not guaranteed native multi-touch or pinch support. Use noVNC's fullscreen control in the browser when desired. The selected resolution is a target setting; the Windows display driver may need to be adjusted from inside Windows if it chooses a different initial mode.

The Cloudflare Quick Tunnel is public. Anyone with the random URL can control the VM; treat it like a password. The workflow does not add an access login or PIN. The VM is temporary, not a permanent server.

## Windows 11 browser VM

Open [the Windows 11 setup page](windows11.html) for the touch-friendly configuration UI, or open **Actions → Launch Windows 11 Browser VM** directly.

It uses the supplied Windows 11 x64 ISO and installs the selected Home, Pro, or Enterprise Evaluation image on a UEFI/GPT virtual disk. OVMF Secure Boot firmware and Microsoft's keys remain enabled; the workflow bypasses the physical TPM requirement without disabling Secure Boot. It validates the answer-file partition map and qcow2 disk capacity before booting, then confirms Windows reaches the desktop before saving a clean snapshot. RAM, CPU, resolution, disk size, session duration, USB tablet pointer controls, noVNC, and the temporary Cloudflare browser URL remain configurable.

Paste a current direct Microsoft ISO URL into windows_iso_url. Signed Microsoft download URLs expire, so the sample default may need replacing with a newly generated link. Windows activation is not bypassed; use a valid licence.

Windows 11 saves a separate qcow2 snapshot for each edition on `vm-snapshots-windows11-home`, `vm-snapshots-windows11-pro`, or `vm-snapshots-windows11-enterprise-evaluation`. On restore, it starts with the Microsoft Secure Boot key template so stale firmware boot entries cannot block UEFI discovery of Windows Boot Manager. Select an ISO that actually contains the chosen edition; the workflow reports the editions found and stops rather than installing a mismatched Windows release.

## Android browser emulator

Open **Actions → Launch Android 14 Browser Emulator → Run workflow** and choose:
- RAM: 2, 3, 4, 6 or 8 GB.
- CPU: 1, 2 or 4 virtual cores.
- Resolution: 480p, 720p, 1080p or Pixel-style 1344 × 2992.
- Graphics: SwiftShader or automatic.
- Session: 30 minutes up to 5 hours.

The browser connects to the actual Android Emulator desktop through noVNC, not an Android look-alike. The Android 14 API 34 Google APIs image is created fresh for each session.

### Android 15 browser emulator

Open **Actions → Launch Android 15 Browser Emulator → Run workflow**. It has the same RAM, CPU, resolution, graphics and session controls as Android 14, plus a Google apps image selector:

- **Google Play Store** (`google_apis_playstore`): Play Store and Google Play services.
- **Google Play services only** (`google_apis`): Google Play services are included, but there is no Play Store app.
- **AOSP / no Google** (`default`): the plain Android Open Source Project image, without Google apps or Google Play services.

The Android 15 workflow installs the API 35 x86_64 system image selected for that run, boots it, and exposes the actual emulator through the same noVNC + Cloudflare browser gateway. The Android 14 workflow remains available separately.

### Android 16 browser emulator

Open **Actions → Launch Android 16 Browser Emulator → Run workflow**. It provides the same RAM, CPU, resolution, graphics and session controls, with three Android 16 API 36 system-image choices:

- **Google Play Store** (`google_apis_playstore`): Play Store and Google Play services.
- **Google Play services only** (`google_apis`): Google Play services without the Play Store app.
- **AOSP / no Google** (`default`): plain Android Open Source Project image without Google apps or services.

The workflow creates an Android 16 x86_64 emulator and publishes its noVNC desktop through a temporary Cloudflare Quick Tunnel. After the first session, AVD user data is restored from the Git-backed ZIP snapshot on later launches, preserving apps, settings and setup progress. Android 14 and Android 15 remain separate launchers.

### Android 17 browser emulator

Open **Actions → Launch Android 17 Browser Emulator → Run workflow**. It uses the Android 17 API 37 x86_64 emulator image and provides expanded settings:
- RAM: 4, 6, 8, 10, 12 or 13 GB (API 37 requires at least 4 GB).
- CPU: 1, 2 or 4 virtual cores.
- Resolution: 360p-style, 480p, 720p, 1080p, 1344 × 2992 or 1440p-style.
- Internal storage: 4, 8, 16 or 32 GB.
- Graphics: SwiftShader or automatic.
- Google apps: Google Play Store, Google Play services only, or AOSP without Google apps.
- Session: 30 minutes up to 5 hours.

Android 17 runs in its own emulator workflow, noVNC browser desktop and temporary Cloudflare Quick Tunnel. Its persistent AVD data is saved to the separate `vm-snapshots-android17` branch, so Android 16 snapshots and settings remain untouched. Android 17 API 37 has a 4 GB minimum emulator RAM requirement; the workflow validates the selected memory against the GitHub runner's available capacity.

## Android 2.3 Gingerbread browser VM

Open [the Android 2.3 Gingerbread launcher](android23.html), or go to **Actions → Launch Android 2.3 Gingerbread Browser VM → Run workflow**.

Choose:
- RAM: 2 GB, 6 GB or 8 GB.
- Persistent virtual disk: 16 GB, 32 GB or 64 GB.
- CPU: 1, 2 or 4 cores.
- Session: 30 minutes up to 5 hours.

The workflow boots a community Android-x86 Gingerbread ISO in QEMU/KVM and publishes its real display through noVNC and a temporary Cloudflare Quick Tunnel. On the first run, use the Android-x86 installer in the VM, install to the virtual IDE disk, choose ext3/ext4, and install GRUB. The workflow saves that virtual disk to the `vm-snapshots-android23` branch and restores it on later runs. The selected disk capacity can be changed between sessions; the workflow resizes the virtual disk while preserving its contents.

This is a legacy community Android-x86 build, not a Google Play-certified device image. Some apps, TLS/network services and hardware features from modern Android devices are not supported. The ISO URL can be overridden in the workflow inputs if the default mirror is unavailable.

## Additional browser virtual machines

Additional QEMU/KVM browser VMs are available from **Actions → Run workflow**:

- **Ubuntu 26.04.1 LTS** — launch [Ubuntu 26.04.1 Browser VM](.github/workflows/ubuntu2404-browser-vm.yml). The first run boots the official Ubuntu Desktop installer ISO; install Ubuntu onto the virtual disk to keep the system between sessions. Its existing snapshot branch remains `vm-snapshots-ubuntu2404`.
- **Windows XP** — launch [Windows XP Browser VM](.github/workflows/windowsxp-browser-vm.yml). Supply an HTTPS URL for your own legally obtained Windows XP ISO. No Windows installation media or product key is included, and activation/licensing remains the user's responsibility.
- **Windows Server 2003 R2 Standard x64** — launch [Windows Server 2003 Browser VM](.github/workflows/windows-server-2003-browser-vm.yml). Defaults to Microsoft-hosted 180-day evaluation Disc 1 and Disc 2 media. The separate 475 MB SP2 service-pack ISO is not bootable installation media; do not use it as Disc 1.
- **ChromiumOS** — launch [ChromiumOS Browser VM](.github/workflows/chromiumos-browser-vm.yml). It downloads the prebuilt amd64-generic-vm-public image from the official ChromiumOS image archive and runs it in QEMU. This is open-source ChromiumOS, not Google's licensed ChromeOS product; Google-account sign-in and some Chromebook-only features may not be available in a generic VM.
- **Kali Linux** — launch [Kali Linux Browser VM](.github/workflows/kali-browser-vm.yml). The first run boots the official Kali live ISO; use the installer in the desktop to install Kali onto the virtual disk.
- **Slax / Tiny Core Linux** — launch [Slax / Tiny Core Browser VM](.github/workflows/linux-live-browser-vm.yml) and choose either distro. It uses the project release ISOs, boots live media by default, and provides a blank 1 TiB USB storage disk that is included in the persistent snapshot. Partition/format the USB disk in the guest before using it. Install the system to the OS virtual disk, then choose `disk` boot on later runs to start the saved installation. The VM disk is snapshotted after QEMU stops cleanly, including interrupted sessions; the public browser desktop is temporary and uses noVNC/Cloudflare.

These workflows provide selectable guest RAM, CPU, virtual disk size and session duration, publish the real QEMU display through noVNC and a temporary Cloudflare Quick Tunnel, and save a disk snapshot to a dedicated Git branch after the session. Snapshot branches:
- Ubuntu 26.04.1: `vm-snapshots-ubuntu2404`
- Windows XP: `vm-snapshots-windowsxp`
- Windows Server 2003: `vm-snapshots-windowsserver2003`
- ChromiumOS: `vm-snapshots-chromiumos`
- Kali Linux: `vm-snapshots-kali`
- Slax: `vm-snapshots-slax`
- Tiny Core: `vm-snapshots-tinycore`

The Cloudflare URLs are public while active. Anyone with the random URL can control the VM, so do not enter personal credentials or sensitive information. The Windows XP workflow requires the user to supply installation media; this repository does not distribute Windows XP.

## Persistent VM snapshots

Windows 10, Windows 11, Android 16 and Android 17 save their VM data as ZIP archives when each workflow session ends, then push the archive to a dedicated Git branch:
- Android 2.3: `vm-snapshots-android23`
- Android 16: `vm-snapshots-android16`
- Android 17: `vm-snapshots-android17`
- Windows 10: `vm-snapshots-windows10`
- Windows 11 Home: `vm-snapshots-windows11-home`
- Windows 11 Pro: `vm-snapshots-windows11-pro`
- Windows 11 Enterprise Evaluation: `vm-snapshots-windows11-enterprise-evaluation`
- Ubuntu 26.04.1: `vm-snapshots-ubuntu2404`
- Windows XP: `vm-snapshots-windowsxp`
- ChromiumOS: `vm-snapshots-chromiumos`
- Kali Linux: `vm-snapshots-kali`

The next run downloads and extracts the latest ZIP before starting the VM. Large ZIP archives are split into 90 MiB Git files to stay below GitHub's 100 MiB per-file limit. Each save replaces the snapshot branch contents so it contains only the latest snapshot version, rather than accumulating every snapshot in branch history.

**No Actions secret is required.** The workflow token needs repository **Contents: write** permission (configured in each workflow). Because the ZIP files are unencrypted, anyone with repository read access can inspect the VM contents. Make the repository private and do not store personal passwords, payment data, or other sensitive information in these VMs. A private repository is not a substitute for encryption.

ZIP compression reduces unused/repeated data, but GitHub still imposes repository and push-size limits. Very large snapshots may exceed those limits even when split into smaller files. Windows still downloads the supplied Windows ISO on each run for now; provide a valid ISO URL when launching that workflow.

Keep the Cloudflare session URL private because anyone with that URL can control the live VM.

## GitHub runner limits

Both cloud workflows use temporary GitHub-hosted Ubuntu runners and require KVM hardware acceleration. All browser VM workflows offer a 13 GB guest-memory option; it is accepted only when the runner has enough detected RAM to leave at least 2 GB for Linux. Other memory choices reserve 4 GB for the host. The workflows validate selected resources against the runner's detected CPU and memory. Windows additionally needs substantial temporary disk space for the official ISO and guest OS; it removes unused preinstalled SDKs to make room. If the runner does not have enough free disk space or KVM access, the workflow stops with a diagnostic error.

GitHub-hosted sessions are temporary and end when the workflow completes, is cancelled, or reaches its timeout. They are not 24/7 servers. See [GitHub-hosted runner specifications](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) and [GitHub Actions limits](https://docs.github.com/en/actions/reference/limits).

## Local Windows manager

The `VirtualMachines` WPF application remains available as an optional local Android SDK / AVD manager for Windows 11 x64. It supports Android versions 10–16 and configurable RAM, CPU, display resolution and graphics. Run `scripts\\install.ps1` to publish the Windows app.

## Privacy and access

Cloudflare Quick Tunnels are public by design. Anyone who has the random `trycloudflare.com` URL can access and control the active desktop. The URL changes each session and stops working when the workflow ends. Do not enter personal accounts, passwords, payment details or other sensitive information into a public VM session.

Android is a trademark of Google LLC. Windows is a trademark of Microsoft Corporation. This independent project is not affiliated with Google or Microsoft.


## NES Cloud Android

NES Cloud includes a Kotlin + Java Android app under `NES-Cloud/android`. It runs the bundled JSNES emulator locally on the device, imports user-provided `.nes`/ZIP games, and stores save states locally. Build a configurable APK from **Actions → NES Cloud Android APK Builder → Run workflow**; the APK and SHA-256 checksum are uploaded as artifacts.
