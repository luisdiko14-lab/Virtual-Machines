# NES Cloud Android

Cyberpunk neon / purple UI. Kotlin Android shell and touch controls, Java local ROM/save library, and the JSNES core running locally inside the embedded WebView. No internet permission or automatic upload.

- Full-screen touch controller and adjustable controller size.
- Local .nes / ZIP import and searchable library.
- Five independent save slots, manual save/load, configured auto-save and save-on-background.
- Haptics toggle; Android vibration permission is a normal permission and has no runtime dialog.
- Bluetooth HID gamepads are handled through Android key events; no Bluetooth discovery permission is requested.
- Screenshots saved to Pictures/NES-Cloud. Android 9 and earlier ask for storage permission only when taking a screenshot.
- Audio mute, pause, restart and immersive fullscreen.
- Optional ZIP backup import/export. The Android document picker can select local storage or a cloud-drive provider; the user explicitly chooses the destination/source.

No contacts, microphone, camera, location or internet permissions. Workflow dispatch configures app version, build type, min SDK, auto-save and haptics. CI release signing is for sideload testing; use a private keystore for app-store publishing.

See [PERMISSIONS.md](PERMISSIONS.md) for the 50 optional permission names and workflow selection instructions. The required VIBRATE permission remains enabled by default.
