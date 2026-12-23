# NekoBooru Android

Offline-first Android client for a self-hosted [NekoBooru](../README.md) server.
Browse, add, tag, edit, and delete media on your phone; it syncs both directions
with the home server whenever the server is reachable (LAN).

> **Status:** Feature-complete for the core loop — online/offline browse, add,
> tag, edit, delete, favorite, pools, two-way sync, background auto-sync, a
> "Share to NekoBooru" target, configurable offline retention and in-app video
> playback. See `RESUME.md` for details.

## Stack
- Kotlin + Jetpack Compose (Material 3)
- Retrofit + OkHttp + kotlinx-serialization (talks to the backend `/api`)
- Coil (image/GIF thumbnails)
- Room (offline cache), Android's JobScheduler (background sync)
- Media3 (video playback)

## Requirements
- Android Studio (Ladybug or newer) — bundles a compatible JDK (17+).
- Android SDK with **platform android-35** and **build-tools 35.0.0** installed.
- Backend running with the sync layer (`/api/sync/changes`, `/api/sync/push`).

## Build & run
Open the `android/` folder in Android Studio and Run, or build the APK from the
command line. The helper scripts resolve Android Studio's bundled JDK and the
Android SDK for you:

```powershell
# Windows (PowerShell): the release APK, signed with the debug key, ready to install
./build-apk.ps1
./build-apk.ps1 -Install        # build + install on a connected device/emulator
./build-apk.ps1 -DebugBuild     # debug APK

# Windows (cmd)
build-apk.bat
build-apk.bat install
build-apk.bat debug
```

Or invoke Gradle directly (set `JAVA_HOME` to a JDK 17+ first):

```bash
./gradlew assembleDebug                 # builds app/build/outputs/apk/debug/app-debug.apk
./gradlew installDebug                  # install on a connected device/emulator
./gradlew testDebugUnitTest             # unit tests, no device needed
./gradlew connectedDebugAndroidTest     # tests of the database and the sync, on an emulator; removes the app from it afterwards
```

These are signed with your computer's own debug key, so they cannot be installed over a published release;
that has a key of its own ([README-BUILD.md](../README-BUILD.md#the-phone-apps-signing-key)).

The APKs land at `app/build/outputs/apk/release/app-release.apk` and `app/build/outputs/apk/debug/app-debug.apk`.
`local.properties` (gitignored) holds the SDK path (`sdk.dir=...`); Android Studio
creates it automatically on first open, and the build scripts fall back to it.

## Pointing the app at your server
Open **Settings** (gear icon, top-right of the gallery) and set the **Server URL**:
- **Emulator** → `http://10.0.2.2:8772` (the emulator's alias for your dev machine; this is the default).
- **Physical phone on home Wi-Fi** → `http://<your-server-LAN-IP>:8772` (e.g. `http://192.168.0.2:8772`).

Then log in under **Account** there. Plain HTTP is allowed (`usesCleartextTraffic`) for a server in
your home network; one that others can reach needs HTTPS (see [docs/hosting.md](../docs/hosting.md)).

The phone holds the library of one account. The same account goes on at a new address of the same server;
for another account or server the app asks first, tells how many changes were not sent yet, and starts with
an empty library. Logging out also ends the phone's token on the server, if that can be reached (servers up
to 4.8.0 keep it until it is deleted in the web app's settings). The phone also shows what the account added to the server library, and says before adding when
everyone on the server will see it.
