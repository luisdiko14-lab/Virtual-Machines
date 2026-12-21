#!/usr/bin/env python3
"""Validate workflow-selected Android permissions and add them to the APK manifest."""
import os
import re
from pathlib import Path

ALLOWED = {
 "android.permission.CHANGE_NETWORK_STATE",
 "android.permission.CHANGE_WIFI_MULTICAST_STATE",
 "android.permission.ACCESS_LOCATION_EXTRA_COMMANDS",
 "android.permission.REQUEST_IGNORE_BATTERY_OPTIMIZATIONS",
 "android.permission.PACKAGE_USAGE_STATS",
 "android.permission.QUERY_ALL_PACKAGES",
 "android.permission.WRITE_SETTINGS",
 "android.permission.ACCESS_NOTIFICATION_POLICY",
 "android.permission.KILL_BACKGROUND_PROCESSES",
 "android.permission.DISABLE_KEYGUARD",
 "android.permission.SET_WALLPAPER",
 "android.permission.SET_WALLPAPER_HINTS",
 "android.permission.READ_SYNC_SETTINGS",
 "android.permission.WRITE_SYNC_SETTINGS",
 "android.permission.READ_SYNC_STATS",
 "android.permission.AUTHENTICATE_ACCOUNTS",
 "android.permission.MANAGE_ACCOUNTS",
 "android.permission.USE_CREDENTIALS",
 "android.permission.REQUEST_DELETE_PACKAGES",
 "android.permission.SET_ALARM",
 "android.permission.USE_EXACT_ALARM",
 "android.permission.FOREGROUND_SERVICE_MEDIA_PLAYBACK",
 "android.permission.FOREGROUND_SERVICE_CONNECTED_DEVICE",
 "android.permission.FOREGROUND_SERVICE_LOCATION",
 "android.permission.FOREGROUND_SERVICE_CAMERA",
 "android.permission.FOREGROUND_SERVICE_MICROPHONE",
 "android.permission.FOREGROUND_SERVICE_HEALTH",
 "android.permission.FOREGROUND_SERVICE_REMOTE_MESSAGING",
 "android.permission.FOREGROUND_SERVICE_SYSTEM_EXEMPTED",
 "android.permission.BLUETOOTH_ADVERTISE",
 "android.permission.CAMERA",
 "android.permission.RECORD_AUDIO",
 "android.permission.READ_CONTACTS",
 "android.permission.WRITE_CONTACTS",
 "android.permission.GET_ACCOUNTS",
 "android.permission.READ_CALENDAR",
 "android.permission.WRITE_CALENDAR",
 "android.permission.ACCESS_FINE_LOCATION",
 "android.permission.ACCESS_COARSE_LOCATION",
 "android.permission.ACCESS_BACKGROUND_LOCATION",
 "android.permission.READ_PHONE_STATE",
 "android.permission.CALL_PHONE",
 "android.permission.READ_CALL_LOG",
 "android.permission.WRITE_CALL_LOG",
 "android.permission.ADD_VOICEMAIL",
 "android.permission.USE_SIP",
 "android.permission.PROCESS_OUTGOING_CALLS",
 "android.permission.SEND_SMS",
 "android.permission.RECEIVE_SMS",
 "android.permission.READ_SMS",
 "android.permission.RECEIVE_WAP_PUSH",
 "android.permission.RECEIVE_MMS",
 "android.permission.READ_EXTERNAL_STORAGE",
 "android.permission.WRITE_EXTERNAL_STORAGE",
 "android.permission.READ_MEDIA_IMAGES",
 "android.permission.READ_MEDIA_VIDEO",
 "android.permission.READ_MEDIA_AUDIO",
 "android.permission.READ_MEDIA_VISUAL_USER_SELECTED",
 "android.permission.POST_NOTIFICATIONS",
 "android.permission.BLUETOOTH",
 "android.permission.BLUETOOTH_ADMIN",
 "android.permission.BLUETOOTH_CONNECT",
 "android.permission.BLUETOOTH_SCAN",
 "android.permission.NEARBY_WIFI_DEVICES",
 "android.permission.ACCESS_WIFI_STATE",
 "android.permission.CHANGE_WIFI_STATE",
 "android.permission.INTERNET",
 "android.permission.ACCESS_NETWORK_STATE",
 "android.permission.NFC",
 "android.permission.BODY_SENSORS",
 "android.permission.ACTIVITY_RECOGNITION",
 "android.permission.USE_BIOMETRIC",
 "android.permission.SCHEDULE_EXACT_ALARM",
 "android.permission.REQUEST_INSTALL_PACKAGES",
 "android.permission.SYSTEM_ALERT_WINDOW",
 "android.permission.MANAGE_EXTERNAL_STORAGE",
 "android.permission.FOREGROUND_SERVICE",
 "android.permission.FOREGROUND_SERVICE_DATA_SYNC",
 "android.permission.WAKE_LOCK",
 "android.permission.RECEIVE_BOOT_COMPLETED",
}
raw = os.environ.get("OPTIONAL_PERMISSIONS", "")
selected = sorted({x.strip() for x in re.split(r"[,;\s]+", raw) if x.strip()})
unknown = sorted(set(selected) - ALLOWED)
if unknown:
    raise SystemExit("Unsupported permission(s): " + ", ".join(unknown))
if "android.permission.VIBRATE" in selected:
    raise SystemExit("VIBRATE is required by NES-Cloud; remove it from the optional list.")
manifest = Path("NES-Cloud/android/app/src/main/AndroidManifest.xml")
content = manifest.read_text(encoding="utf-8")
newline = chr(10)
lines = "".join(
    ' <uses-permission android:name="' + p + '"' +
    (' android:maxSdkVersion="28"' if p == "android.permission.WRITE_EXTERNAL_STORAGE" else
     ' android:maxSdkVersion="32"' if p == "android.permission.READ_EXTERNAL_STORAGE" else '') +
    '/>' + newline for p in selected
)
marker = ' <uses-permission android:name="android.permission.VIBRATE"/>' + newline
if marker not in content:
    raise SystemExit("Required VIBRATE permission declaration was not found.")
content = content.replace(marker, marker + lines, 1)
manifest.write_text(content, encoding="utf-8")
Path("dist").mkdir(exist_ok=True)
summary = "Required (always included): android.permission.VIBRATE" + newline
summary += ("Optional selected:" + newline + newline.join(selected)) if selected else "Optional selected: none"
Path("dist/SELECTED_PERMISSIONS.txt").write_text(summary + newline, encoding="utf-8")
print("Added " + str(len(selected)) + " optional permission declaration(s).")
