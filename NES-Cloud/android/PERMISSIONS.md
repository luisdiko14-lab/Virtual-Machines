# NES-Cloud Android permission selector

The APK workflow accepts a comma-separated selection in its **Optional Android permissions** input. Leave it blank for the least-privilege build. The workflow validates every name against this allowlist before adding declarations to the generated APK manifest.

Required and always enabled:
- [x] `android.permission.VIBRATE` — touch-controller haptics.

Optional choices (46 unchecked by default; WRITE_EXTERNAL_STORAGE, INTERNET, ACCESS_NETWORK_STATE and ACCESS_WIFI_STATE are preselected):
- [ ] `android.permission.CAMERA`
- [ ] `android.permission.RECORD_AUDIO`
- [ ] `android.permission.READ_CONTACTS`
- [ ] `android.permission.WRITE_CONTACTS`
- [ ] `android.permission.GET_ACCOUNTS`
- [ ] `android.permission.READ_CALENDAR`
- [ ] `android.permission.WRITE_CALENDAR`
- [ ] `android.permission.ACCESS_FINE_LOCATION`
- [ ] `android.permission.ACCESS_COARSE_LOCATION`
- [ ] `android.permission.ACCESS_BACKGROUND_LOCATION`
- [ ] `android.permission.READ_PHONE_STATE`
- [ ] `android.permission.CALL_PHONE`
- [ ] `android.permission.READ_CALL_LOG`
- [ ] `android.permission.WRITE_CALL_LOG`
- [ ] `android.permission.ADD_VOICEMAIL`
- [ ] `android.permission.USE_SIP`
- [ ] `android.permission.PROCESS_OUTGOING_CALLS`
- [ ] `android.permission.SEND_SMS`
- [ ] `android.permission.RECEIVE_SMS`
- [ ] `android.permission.READ_SMS`
- [ ] `android.permission.RECEIVE_WAP_PUSH`
- [ ] `android.permission.RECEIVE_MMS`
- [ ] `android.permission.READ_EXTERNAL_STORAGE`
- [x] `android.permission.WRITE_EXTERNAL_STORAGE` — default selected for legacy Android 9 screenshot support; can be removed in the workflow input.
- [ ] `android.permission.READ_MEDIA_IMAGES`
- [ ] `android.permission.READ_MEDIA_VIDEO`
- [ ] `android.permission.READ_MEDIA_AUDIO`
- [ ] `android.permission.READ_MEDIA_VISUAL_USER_SELECTED`
- [ ] `android.permission.POST_NOTIFICATIONS`
- [ ] `android.permission.BLUETOOTH`
- [ ] `android.permission.BLUETOOTH_ADMIN`
- [ ] `android.permission.BLUETOOTH_CONNECT`
- [ ] `android.permission.BLUETOOTH_SCAN`
- [ ] `android.permission.NEARBY_WIFI_DEVICES`
- [x] `android.permission.ACCESS_WIFI_STATE` — default selected for network/Wi-Fi state access.
- [ ] `android.permission.CHANGE_WIFI_STATE`
- [x] `android.permission.INTERNET` — default selected for network/Wi-Fi state access.
- [x] `android.permission.ACCESS_NETWORK_STATE` — default selected for network/Wi-Fi state access.
- [ ] `android.permission.NFC`
- [ ] `android.permission.BODY_SENSORS`
- [ ] `android.permission.ACTIVITY_RECOGNITION`
- [ ] `android.permission.USE_BIOMETRIC`
- [ ] `android.permission.SCHEDULE_EXACT_ALARM`
- [ ] `android.permission.REQUEST_INSTALL_PACKAGES`
- [ ] `android.permission.SYSTEM_ALERT_WINDOW`
- [ ] `android.permission.MANAGE_EXTERNAL_STORAGE`
- [ ] `android.permission.FOREGROUND_SERVICE`
- [ ] `android.permission.FOREGROUND_SERVICE_DATA_SYNC`
- [ ] `android.permission.WAKE_LOCK`
- [ ] `android.permission.RECEIVE_BOOT_COMPLETED`


## Network and background session defaults\n\n- The workflow includes INTERNET, ACCESS_NETWORK_STATE and ACCESS_WIFI_STATE by default. They allow future online features to identify connectivity and Wi-Fi state; they do not themselves create traffic or expose Wi-Fi passwords.\n- NES-Cloud ROM gameplay and the bundled emulator remain local/offline. Mobile data is used only if a future feature actually makes a network request; Android chooses the active network. The app cannot silently enable or disable cellular data or Wi-Fi.\n- When the app loses foreground focus, it saves the current emulator state and pauses the game, then shows an ongoing “Game paused” notification while a short-lived foreground service protects the paused session. Returning to the app stops that service. Removing the app from Recents stops the service; the on-device save remains.\n\n## Important Android behavior

- Selecting a permission adds its manifest declaration; it does **not** automatically grant it or display a permission prompt.
- Android only displays runtime prompts when the app actually requests a dangerous permission. Special-access permissions (such as overlay, exact alarms and all-files access) require their dedicated Android Settings screens.
- NES-Cloud asks for permissions only when a feature needs them. Permissions that have no implemented feature remain declared but unused; do not select them just to make the permission list look complete.
- Bluetooth gamepads currently use Android's standard input/key-event path. No Bluetooth scan/discovery permission is needed for that mode.
- ROM import and backup use Android's document picker, so broad storage access is not needed.
- No permission is silently granted by this workflow. Users still control grants in Android.
- Some permissions are deprecated, restricted, unavailable to ordinary apps, or ignored on newer Android versions. Android may reject or ignore them depending on target SDK and device.
