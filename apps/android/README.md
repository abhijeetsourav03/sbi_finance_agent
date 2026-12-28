# UPI Collector 0.1.0 beta

A standalone, offline-first Android transaction-observation collector for the SBI finance project. No LLM or payment initiation. Compatible with Android 9 (API 28) and later. This beta is not a bank statement, a reconciled ledger, or an official client of the six UPI providers.

## First launch

1. Build the local debug APK following [Android setup](../../docs/phase5/ANDROID_SETUP.md), then install it on an Android test phone after reviewing its source and signature. It is locally signed, not Play Store published. Do not disable Play Protect or bypass a security warning. You may instead build it yourself in Android Studio.
2. Open **UPI Collector**. Capture is off and no app is selected initially.
3. Select only the UPI apps you want to observe and tap **Open notification access settings**. Android grants broad notification access, not access restricted to those six apps. Review the system's disclosure and grant it only if comfortable. On some Android versions or devices, locally installed apps cannot be granted this access by default. If blocked, keep capture off and use historical import; consider a self-built app on a test device. Android Help: https://support.google.com/android/answer/12623953
4. Return to the app and enable **Capture future payment alerts**. Visit the app after your next normal transaction, then press Refresh. Do not make a payment just to test if unnecessary.
5. Save CSV using Export; select a private location such as device Downloads. These files contain sensitive payment metadata. Export before uninstalling or replacing the app.
6. Revoke notification permission through Android Settings or pause capture anytime. Delete all local observations pauses capture and clears the private database, but does not remove existing CSV exports.

## Collection routes: research as of Dec 28, 2026

| App | Historical access | Official reference |
| --- | --- | --- |
| Google Pay | In-app PDF/e-statement; individual details can be shared. No consumer history API verified. | https://support.google.com/pay/india/answer/7430307 |
| PhonePe | In-app History/passbook, support for transaction questions; bulk personal export and its format not verified. Check installed app. | https://www.phonepe.com/payments/ and https://www.phonepe.com/grievance-policy/ |
| Paytm | Balance & History; official guide offers PDF and Excel statement downloads. | https://paytm.com/blog/payment-gateway/a-simple-guide-to-downloading-your-paytm-upi-statement/ |
| Navi | Official information describes passbook for UPI Lite. Ask in-app support for full history export. | https://navi.com/navi-upi and https://navi.com/contact-us |
| BHIM | Official product page confirms download/filter transaction history. Exact file schema unverified. | https://www.bhimupi.org.in/what-we-do |
| CRED | Recent transactions and in-app support; full history export not verified. | https://cred.club/customer-care |

For all six apps: notification listener capture is an Android mechanism, not a service-provider API. See https://developer.android.com/reference/android/service/notification/NotificationListenerService and https://developer.android.com/training/data-storage/shared/documents-files . Notification availability and formatting must be tested with each installed app. Do not use private app databases, reverse-engineered APIs, device rooting, SMS access, screen scraping or credential collection. Merchant payment APIs (for example https://developers.google.com/pay/india/api/web/intro) are not personal-history connectors.

## Historical records

This version imports a normalized UTF-8 CSV, NOT original PDFs or arbitrary Excel files. Save a blank template in the app, or use the three synthetic rows in [Android setup](../../docs/phase5/ANDROID_SETUP.md). For now, open the provider export locally, map the fields into this template, save as UTF-8 CSV, and import. Do not paste any real credentials. Leave optional fields blank. An app-specific automated parser requires a redacted real sample of that provider's export.

Required header (exact order):
```
source,event_time,amount_inr,direction,status,counterparty,vpa_candidate,upi_reference
```
- source: Google Pay, PhonePe, Paytm, Navi, BHIM or CRED.
- event_time: YYYY-MM-DD when only the date is known; or a precise ISO instant (e.g. 2026-12-01T09:30:00Z). Do not invent a time.
- amount_inr: positive decimal amount, up to two fractional digits; no comma or currency symbol.
- direction: debit/credit.
- status: reported_success/failed/pending/unknown. Reported success is not bank-verified.
- counterparty: optional receiver/sender name.
- vpa_candidate: optional UPI ID, only if known.
- upi_reference: optional 12-digit UPI reference (not a provider's internal transaction ID). Preserve leading zeroes as text.
- CSV import: whole file validated before any insert, up to 5 MB/20,000 records.

## Data quality and privacy

- The app listens only after explicit consent, capture toggle and source selection. Android grants access to notifications generally; the code checks package and selection before reading payload. No internet permission, no SMS/contact/accessibility/root permission, no background upload, no third-party SDK dependencies. The app uses app-private SQLite; backup is disabled. Storage is not separately encrypted at application level.
- Alerts with terms associated with OTP/PIN, requests, refunds, cashback, balances, etc. are ignored. Only alerts with unambiguous amount, direction and reported status are stored. This is intentionally conservative and can miss legitimate English alerts as well as regional-language alerts. The parser was tested on synthetic examples, NOT the six apps' actual notification payloads.
- Notification timestamps are delivery/posting times, not official transaction timestamps. Captured status is not proof of success. Payment alerts may be disabled, truncated or unavailable. No history is read from existing app databases or notifications.
- No raw notification title/body is persisted. Counterparty and explicitly labelled VPA candidate are best-effort extractions, not verified merchant identities. The app stores only parsed fields and hashes. Export contains all observations; recent view shows up to 40.
- A reference-based observation key is scoped to source, capture method, amount, direction and status. Separate methods and status updates are kept separate. Exact repeated import files without reference numbers are deduplicated by file hash and row number; changed files can duplicate those rows. Avoid summing observations as transactions. Reconciliation with SBI is a separate future step.
- Formula-looking fields in exported CSV are escaped before writing. Keep exported files private.
- No provider logins, no direct personal-history API integration, no classification or financial advice.

## Build and test

Android Studio: open this project directory, install Android SDK 35 and build tools 35, select JDK 17, sync Gradle (AGP 8.7.3, compatible Gradle 8.9), and choose Run or Build APK. A Gradle wrapper is not included; use Android Studio/installed Gradle 8.9. Alternatively, from a terminal with Gradle 8.9 on PATH:
```
gradle assembleDebug
```
APK path: app/build/outputs/apk/debug/app-debug.apk.

The provided APK is a standalone build made with official Android 35 SDK, AAPT2, Java compiler, D8, zipalign and apksigner, using a development signing key rather than a production certificate. It was compiled and signature verified, but not installed or launched on a physical device or emulator. The signing key is not shipped in the source archive; an independently rebuilt APK with a different certificate cannot update this install in place. Export records before switching builds. The provided beta is intended for local testing, not distribution.

Pure-Java tests (with JDK 17+):
```
javac -encoding UTF-8 -d test-output app/src/main/java/io/local/upi/collector/Core.java tests/CoreTest.java
java -cp test-output io.local.upi.collector.CoreTest
```

## Acceptance test

- Install and open, check empty inbox, import sample CSV: 3 observations; import the same sample again: 0 added.
- Export, verify records/amounts and date-only marker.
- Select ONE UPI app, allow notification access and enable capture only if comfortable. Use your next normal transaction, inspect the notification and refresh. Verify amount, direction, and whatever references the alert actually provides. Repeat for each source app. Missing fields are expected.
- Disable capture; verify no new observations. Delete local data; verify zero. Revoke permission.
- Next: use redacted examples of six actual notifications and provider statements (never OTP/PIN) to implement/test exact connectors. Only later integrate with SBI ledger.
