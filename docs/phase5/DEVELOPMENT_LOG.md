# Phase 5 development log

## Gmail branch baseline, 28 December 2026

`feature/phase-5-android-upi-collector` was recreated directly from `feature/gmail-fetcher` at `46bb4a3`. The original Phase 5 history is preserved locally at `backup/phase-5-before-gmail-ce650ba`. Phase 4 remains separate at `b4112f7`.

Only the Android project, Phase 5 documentation and privacy exclusions were carried forward. The Gmail source is unchanged. The Android tree matches `ce650ba` and the 25 parser assertions passed again on the new base.

## M2 completed on 28 December 2026

The original M2 import was verified at `ce650ba` before the branch change. Kept the original implementation, Gradle project and assertions. Added a standalone [Windows build](ANDROID_SETUP.md) and verified the signed APK. Kept the old APK checksum and external CSV out of Git. A synthetic example is in the setup guide. See [test evidence](TEST_REPORT.md). M3 covers the independent backend, migrations and health endpoint.
