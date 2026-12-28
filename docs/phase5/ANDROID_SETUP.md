# UPI Collector 0.1.0 beta

The M2 Java app lives in `apps/android`. It supports Android 9+ (API 28), targets 35 and works offline. No network permission or remote account exists in this build. See the [collector guide](../../apps/android/README.md) for capture and privacy controls.

## Reproduce the Windows build

Run in PowerShell from the repository root. This machine uses ignored portable Corretto 17 and Android 35 platform and build tools. On another machine set JAVA_HOME to JDK 17 and ANDROID_HOME to an SDK with platforms/android-35 and build-tools/35.0.0. The Python helper uses only the standard library.

```powershell
$env:JAVA_HOME="$PWD\.local-android-tools\jdk17.0.21_1"
$env:ANDROID_HOME="$PWD\.local-android-tools"
.\.venv_phase4\Scripts\python.exe apps/android/build_debug.py
```

The helper runs CoreTest, packages the beta with AAPT2, javac and D8, aligns and signs the APK and checks the result. Each build uses a disposable certificate. A differently signed APK cannot update an existing installation in place. Uninstalling erases local app data. Use a clean test device.

After device authorization, with Android platform-tools on PATH and a connected test device, the proposed launch commands are

```powershell
adb install apps/android/app/build/outputs/apk/debug/app-debug.apk
adb shell am start -n io.local.upi.collector/.MainActivity
```

Device execution remains unverified. Keep notification access disabled during synthetic import testing.

## Synthetic import

Save the following as UTF-8 CSV. Expect three additions on first import and zero on exact replay. This is a manual device check.

```csv
source,event_time,amount_inr,direction,status,counterparty,vpa_candidate,upi_reference
BHIM,2026-01-01,12.50,debit,unknown,Example A,,
PhonePe,2026-01-02T12:00:00Z,20.00,credit,reported_success,Example B,,
Google Pay,2026-01-03,5.00,debit,pending,Example C,,
```
