# Phase 5 test report

On the recreated Gmail-based branch, the unchanged CoreTest suite passed all 25 assertions. The APK checks below were performed on the original M2 build. Phase 4 test results are recorded separately in `src/EXPERIMENT_LOG.md` on `feature/phase-4-adaptive-financial-agent`.

## M2 Android beta

The four Java sources, resources, manifest, Gradle configuration and CoreTest matched the supplied files by SHA-256 at import. A sandbox temporary-directory denial blocked the first compilation. The [Windows build](ANDROID_SETUP.md) passed all 25 original assertions with normal temporary storage, including notification parsing, secret rejection, paise precision, CSV validation, stable duplicate keys and formula escaping.

AAPT2 confirmed `io.local.upi.collector`, version 0.1.0-beta, API 28 to target 35, MainActivity and no requested permissions. APK signature v3 and zip alignment passed. Local APK SHA-256 was `9938DA9C4DF66B3B91D9E5607E8D5F5D48319B1C92CF7CBBD64AAD23238D55DC`. Rebuilds use a fresh certificate.

Android Studio, Gradle and adb were unavailable on PATH. The command-line build succeeded independently. No emulator, SQLite device test, actual notification or provider statement test was performed.
