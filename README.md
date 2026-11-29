# Virtual Machines

A browser-accessible Android 12 (API 31) emulator hosted temporarily on a GitHub Actions Linux runner and exposed through a public Cloudflare Quick Tunnel.

## Launch the browser emulator

1. Open **Actions** in this repository.
2. Select **Launch Android 12 Browser Emulator**.
3. Click **Run workflow** and choose the emulator resources:
   - RAM: 2, 3, 4, 6 or 8 GB.
   - CPU: 1, 2 or 4 virtual cores.
   - Resolution: 480p, 720p, 1080p or Pixel-style 1344 × 2992.
   - Graphics: SwiftShader (recommended) or automatic.
   - Session: 30 minutes up to 5 hours.
4. Start the workflow and wait for the Android 12 emulator to boot.
5. Open the **PUBLIC_BROWSER_URL** from the workflow log. The noVNC page opens directly without email verification or a PIN.

The browser connects to the actual Android Emulator desktop through noVNC. This is not an Android look-alike or a browser-only simulation.

## GitHub runner limits

The repository is public and uses GitHub's standard Ubuntu hosted runner (4 vCPU, 16 GB RAM, 14 GB SSD). The workflow validates the requested resources against the runner's detected capacity and reserves memory for Linux, the desktop and the VNC gateway. The emulator can use up to 8 GB RAM and 4 vCPUs. The selected display size and graphics renderer are applied to the Android Virtual Device before boot.

GitHub-hosted jobs are temporary and have a maximum six-hour execution limit. The workflow's session duration is selectable up to five hours to leave time for setup and shutdown. Cancelling the workflow ends the emulator and Cloudflare Tunnel. The free standard hosted runner allowance is available for public repositories, but the session is not a permanent 24/7 server. See [GitHub-hosted runner specifications](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) and [GitHub Actions limits](https://docs.github.com/en/actions/reference/limits).

## Cloudflare access and privacy

The workflow creates a temporary **public** Cloudflare Quick Tunnel. There is no Cloudflare Access login, email allow-list, or one-time PIN: anyone who has the random `trycloudflare.com` URL can open and control the emulator while the session is running. Treat the URL as a bearer secret and share it only with people you trust. The URL changes each session and stops working when the workflow ends. Quick Tunnels are intended for temporary testing, not production uptime. See [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/).

## Local Windows manager

The `VirtualMachines` WPF application remains available as an optional local Android SDK / AVD manager for Windows 11 x64. It supports Android versions 10–14 and configurable RAM, CPU, display resolution and graphics. Run `scripts\\install.ps1` to publish the Windows app.

## Technical notes

- Browser gateway: Xvfb + Fluxbox + x11vnc + noVNC/websockify.
- Android system image: `system-images;android-31;google_apis;x86_64`.
- Android 12 device is created fresh for each GitHub Actions session.
- Session diagnostics are uploaded as a short-lived workflow artifact.
- Google APIs image is not a Play Store image.

Android is a trademark of Google LLC. This independent project is not affiliated with Google. Android SDK packages remain subject to their respective terms.
