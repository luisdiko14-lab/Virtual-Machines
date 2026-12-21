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

## Extra optional permissions

These additional names are now accepted by the workflow. Most are unnecessary for an offline emulator; Android may require a special Settings screen, a matching foreground-service type, or privileged/system signing. Adding a declaration does not grant access.

- [ ] `android.permission.CHANGE_NETWORK_STATE` — Change network connectivity; ordinary apps cannot freely toggle mobile data.
- [ ] `android.permission.CHANGE_WIFI_MULTICAST_STATE` — Receive Wi-Fi multicast traffic.
- [ ] `android.permission.ACCESS_LOCATION_EXTRA_COMMANDS` — Access extra location-provider commands; legacy/specialized.
- [ ] `android.permission.REQUEST_IGNORE_BATTERY_OPTIMIZATIONS` — Request exemption from battery optimizations; requires a user-facing reason and system approval.
- [ ] `android.permission.PACKAGE_USAGE_STATS` — Usage access through Android Settings; privacy-sensitive.
- [ ] `android.permission.QUERY_ALL_PACKAGES` — Broad installed-app visibility; Google Play restricts use cases.
- [ ] `android.permission.WRITE_SETTINGS` — Modify system settings; requires special user approval in Settings.
- [ ] `android.permission.ACCESS_NOTIFICATION_POLICY` — Control Do Not Disturb policy; requires user-granted notification-policy access.
- [ ] `android.permission.KILL_BACKGROUND_PROCESSES` — Stop other apps' background processes; Android may limit effectiveness.
- [ ] `android.permission.DISABLE_KEYGUARD` — Legacy keyguard control; generally ineffective/restricted on modern Android.
- [ ] `android.permission.SET_WALLPAPER` — Set device wallpaper.
- [ ] `android.permission.SET_WALLPAPER_HINTS` — Send wallpaper size hints.
- [ ] `android.permission.READ_SYNC_SETTINGS` — Read account sync settings.
- [ ] `android.permission.WRITE_SYNC_SETTINGS` — Change account sync settings.
- [ ] `android.permission.READ_SYNC_STATS` — Read account synchronization statistics.
- [ ] `android.permission.AUTHENTICATE_ACCOUNTS` — Account authenticator integration; not for ordinary game features.
- [ ] `android.permission.MANAGE_ACCOUNTS` — Manage accounts; restricted/deprecated on modern Android.
- [ ] `android.permission.USE_CREDENTIALS` — Use account credentials; legacy and restricted.
- [ ] `android.permission.REQUEST_DELETE_PACKAGES` — Request user approval to uninstall packages.
- [ ] `android.permission.SET_ALARM` — Set alarms in supported alarm apps.
- [ ] `android.permission.USE_EXACT_ALARM` — Schedule exact alarms; restricted to qualifying use cases.
- [ ] `android.permission.FOREGROUND_SERVICE_MEDIA_PLAYBACK` — Foreground service type for actual ongoing media playback.
- [ ] `android.permission.FOREGROUND_SERVICE_CONNECTED_DEVICE` — Foreground service type for an ongoing connected-device task.
- [ ] `android.permission.FOREGROUND_SERVICE_LOCATION` — Foreground service type for ongoing location use.
- [ ] `android.permission.FOREGROUND_SERVICE_CAMERA` — Foreground service type for ongoing camera use.
- [ ] `android.permission.FOREGROUND_SERVICE_MICROPHONE` — Foreground service type for ongoing microphone use.
- [ ] `android.permission.FOREGROUND_SERVICE_HEALTH` — Foreground service type for ongoing health-related work.
- [ ] `android.permission.FOREGROUND_SERVICE_REMOTE_MESSAGING` — Foreground service type for ongoing remote messaging.
- [ ] `android.permission.FOREGROUND_SERVICE_SYSTEM_EXEMPTED` — Restricted system-exempted service type; not for ordinary apps.
- [ ] `android.permission.BLUETOOTH_ADVERTISE` — Advertise the device over Bluetooth LE.