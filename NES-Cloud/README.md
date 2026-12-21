# NES Cloud

NES Cloud is a browser-based NES player. JSNES 3.1.0 runs the cartridge in the visitor's browser; Python serves the dashboard, validates direct ROM downloads, and stores guest libraries and saves in an atomic ZIP archive.

## Local development

Requirements: Python 3.11 or newer, Node.js 22, and npm.

```bash
cd NES-Cloud
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
npm ci
npm run build
python -m unittest discover -s tests -v
npm run test:emulator
python main.py
```

Open `http://127.0.0.1:8765`. The server initializes `games.stored.zip` if it is absent. Set `NES_SESSION_SECRET` to a stable, random value when running multiple local sessions. `NES_PREMIUM_PASSWORD` is optional locally and must never be placed in frontend files.

## GitHub Actions

The root workflow `.github/workflows/nes-cloud.yml` runs on `ubuntu-latest`, builds the local JSNES bundle, runs tests, restores `games.stored.zip` from the `nes-cloud-data` branch, starts one Cloudflare Quick Tunnel, and keeps the browser URL available for the selected duration. It requires the repository Actions secret `NES_SESSION_SECRET` with at least 32 characters. To enable premium checks, set `NES_PREMIUM_PASSWORD` as a repository Actions secret to the initial credential supplied by the owner. Secrets are only read by the server process.

The runner service process is provisioned with up to 12 GiB of virtual address space and three CPU cores through Linux `ulimit` and CPU affinity, subject to the actual runner and cgroup limits. The default guest tier remains 6 GiB/1 core; Premium requests 12 GiB/3 cores and is enabled only when the runner can supply them. The emulator itself runs on each visitor's device. GitHub-hosted Actions cannot enforce extra CPU/RAM quotas on a remote visitor's browser or assign per-guest priority on a shared runner; the app reports runner capacity honestly and never pretends a password adds hardware.

ROM archives and their previous-version recovery copy are split into ordered 80 MiB Git objects on `nes-cloud-data`, avoiding GitHub's 100 MB per-file limit. The current archive is atomically updated with a lock and synchronized every 30 seconds; the final archive is pushed during workflow shutdown. The branch is part of the repository: in a public repo, ROMs and saved data in that branch are public. Use only games you have the legal right to download and play, and make the repository private if its archive must remain private.

## ROM and save behavior

The Play screen accepts individual `.nes` cartridges and ZIP archives containing up to 32 `.nes` files. ZIP imports are validated in memory (no filesystem extraction), reject encrypted or damaged entries, enforce per-ROM and total expanded-size limits, normalize filenames, and save the entire validated batch atomically to the guest archive. A single upload is limited to 64 MiB; each ROM is limited to 32 MiB and ZIP contents to 128 MiB expanded total. Imported games are added to the library and the first imported game is opened automatically.


The download API permits HTTP and HTTPS on standard ports only, follows at most eight redirects, resolves and pins public IP addresses for every hop, blocks private/reserved addresses, and caps each ROM at 32 MiB. It accepts complete iNES/NES 2.0 headers and records SHA-256 metadata. Each guest is limited to 128 MiB and the shared archive to 256 MiB, enforced under the archive write lock. Files are stored as data, never executed by the server. Guest IDs are random and signed in secure, same-site cookies; ROMs, saves, and preferences are isolated by guest ID.

The player supports keyboard, gamepad, and touch controls; pause, stop, restart, fullscreen, browser audio, WebGL2 rendering with a truthful software/Canvas fallback, JSNES save states, and 8 KiB battery-backed RAM. Automatic checkpoints run every 90 seconds when enabled. The save-export action downloads the guest's save states and preferences without bundling ROMs.

The smoke test builds an original minimal NROM homebrew cartridge in memory, boots it through JSNES, checks 256×240 frame output, sends controller input, and round-trips a save state. The engine was also exercised with `falling.nes` from [xram64/falling-nes](https://github.com/xram64/falling-nes), whose repository declares MIT; that ROM was downloaded only to temporary test storage and is not included here. No commercial ROMs are included.

## Android APK builder

The Android app lives in `android/` and combines a Kotlin native app with a Java local ROM/save library. The JSNES emulator engine is bundled into the APK at build time and runs locally on the Android device; there is no remote emulator, game streaming, or backend dependency.

Open **Actions → NES Cloud Android APK Builder → Run workflow** to build an APK. Dispatch settings include app display name, version name/code, debug or release APK, minimum Android API, auto-save enablement and interval, and whether to run emulator smoke tests. The workflow uploads the APK and its SHA-256 checksum as a 30-day artifact. The release build is signed with the CI debug key for sideload testing; use a private release keystore for Play Store publication.
