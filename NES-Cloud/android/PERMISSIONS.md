# NES-Cloud Android permission selector

The APK workflow accepts a comma-separated selection in its **Optional Android permissions** input. Leave it blank for the least-privilege build. The workflow validates every name against this allowlist before adding declarations to the generated APK manifest.

Required and always enabled:
- [x] `android.permission.VIBRATE` — touch-controller haptics.

Optional choices (all unchecked by default):


## Important Android behavior

- Selecting a permission adds its manifest declaration; it does **not** automatically grant it or display a permission prompt.
- Android only displays runtime prompts when the app actually requests a dangerous permission. Special-access permissions (such as overlay, exact alarms and all-files access) require their dedicated Android Settings screens.
- NES-Cloud asks for permissions only when a feature needs them. Permissions that have no implemented feature remain declared but unused; do not select them just to make the permission list look complete.
- Bluetooth gamepads currently use Android's standard input/key-event path. No Bluetooth scan/discovery permission is needed for that mode.
- ROM import and backup use Android's document picker, so broad storage access is not needed.
- No permission is silently granted by this workflow. Users still control grants in Android.
- Some permissions are deprecated, restricted, unavailable to ordinary apps, or ignored on newer Android versions. Android may reject or ignore them depending on target SDK and device.
