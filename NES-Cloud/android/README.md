# NES Cloud for Android

Native Android app shell in Kotlin with a Java local ROM/save library. The JSNES emulator engine is bundled into Android assets at build time and runs entirely inside the app's local WebView; no ROM, save state, or gameplay data is sent to a server.

## Build

The GitHub Actions workflow `.github/workflows/nes-cloud-android.yml` is manual-dispatch only. It supports configurable app label, version, version code, build type, minimum Android API, and auto-save interval. Download the generated APK from the workflow run's Artifacts section.

## Features

- On-device JSNES emulation at 60 FPS.
- Native Kotlin controls and screen; Java storage for ROMs and save states.
- Import individual `.nes` ROMs or ZIP archives containing `.nes` files.
- Local library, manual saves, 30-second auto-saves, save-on-background, pause, restart, and load save.
- Touch D-pad, A/B, Start and Select buttons.
- No backend, no account, and no network permission.

Only import ROMs you are legally entitled to use.
