# Paddock iOS Live Consumer & APNs Audit

**Branch**: `neon/ios-live-v2`  
**Audit Date**: 2026-12-16  
**Scope**: Ground-truth audit of native APNs / background refresh capability and 7-point live consumer verification on iOS 26 SwiftUI.

---

## 1. Brutally Honest APNs & Background Refresh Audit

**Verdict: System-level APNs remote push notifications do NOT exist in Paddock today.**

Verified by searching the entire iOS codebase (`Paddock/**/*.swift`, `Paddock/Info.plist`, `Paddock.xcodeproj/project.pbxproj`) and backend (`backend/paddock_service/*.py`):

| Capability | Current Status | Code Evidence |
|---|---|---|
| Local user-scheduled reminders | **Implemented** | `UNUserNotificationCenter` in `Paddock/UI/EventActions.swift:99-132` (`LocalEventReminder`) and `Paddock/UI/PaddockHome.swift:120-145` (reschedules/cancels local reminder when a saved event's `revision` or `lifecycle` changes while app is open). |
| Foreground incremental polling | **Implemented** | `Paddock/App/PaddockApp.swift:143-156` (300s active-phase loop calling `GET /v1/events/changes?since_seq=N`), plus launch, foreground resume (`scenePhase`), pull-to-refresh, and `NWPathMonitor` reconnect (`PaddockApp.swift:157-180`). |
| `BGAppRefreshTask` / `BackgroundTasks` | **Not implemented** | `0` references to `BackgroundTasks`, `BGAppRefreshTask`, `BGTaskScheduler`, or `UIBackgroundModes` in `Paddock/Info.plist` or Swift sources. |
| Native APNs remote push | **Not implemented** | `0` references to `registerForRemoteNotifications`, `UIApplicationDelegateAdaptor`, `didRegisterForRemoteNotificationsWithDeviceToken`, `aps-environment`, or backend device-token registration/APNs dispatch endpoints. |

> **Important Honesty Note**: Backend `EventNotificationModel` and `GET /v1/events/changes` power **pull-based incremental sync**, NOT APNs remote push. We must never claim push notifications are live until real APNs registration and delivery are built and tested on a signed device.

### Minimal Future Architecture (Out of Scope Without Apple Developer Credentials)
1. **Zero-Credential Step (`BGAppRefreshTask` + Local Change Alerts)**: Register `BGTaskSchedulerPermittedIdentifiers` + `UIBackgroundModes: [fetch]` in `Info.plist`, call `HTTPFlowTracerClient.incremental(previous:)` in background, and post local `UNUserNotificationCenter` alerts for watched/planned events whose `booking_status` opens or `lifecycle` changes.
2. **Full Native APNs (Requires Apple Developer Push Key `.p8` + Team ID + Provisioning)**:
   - iOS: Add `aps-environment` entitlement, `UIApplicationDelegateAdaptor` calling `registerForRemoteNotifications()`, and `POST /v1/devices/push-token` on token rotation.
   - Backend: Add `device_push_token` table + async APNs HTTP/2 JWT sender triggered by `EventNotificationModel` rows.

---

## 2. Seven-Point Live iOS Consumer Verification Matrix

| # | Requirement | Implementation | Verified By |
|---|---|---|---|
| 1 | Newly published activities appear automatically | `HTTPFlowTracerClient.incremental(previous:)` reconciles canonical `/v1/events` membership when new IDs appear in `/v1/events/changes`. | `RadarTests.testNewIdentityReconcilesCanonicalMembership`, `testSevenPointLiveConsumerLifecycleRevisionsWithdrawalAndRecovery`, `PublishedReaderTests` |
| 2 | Activity revisions synchronize cleanly (no duplicates) | `RadarSnapshot.latest(_:)` + `PaddockStore.refresh` overlay highest `revision` per UUID (`startDate`, `venue`, `bookingStatus`, `bookingURL`, `drivers`, `lifecycle`). | `RadarTests.testIncrementalPagesRetainHighestRevisionAndOldETag`, `testSevenPointLiveConsumerLifecycleRevisionsWithdrawalAndRecovery` |
| 3 | Cancelled activities CANNOT retain active booking buttons | `DropEvent.bookingURL` enforces `lifecycle == .scheduled && !hasFinished(at: .now) && !isUnpublished`; `DropDetailSheet.swift:128` gates `Link("前往预约")` on `event.scheduled && !event.hasFinished(at: .now) && event.bookingURL != nil`. | `RadarTests.testMuseRequiresVerifiedActiveEntry`, `testSevenPointLiveConsumerLifecycleRevisionsWithdrawalAndRecovery`, `RadarFlowTests.testCancelledEventSuppressesBookingAndCalendar` |
| 4 | Booking URLs are valid HTTPS URLs | `DropEvent.webURL(_:)` enforces `https://`, non-empty host, no whitespace, no userinfo; social feeds (`instagram`/`xiaohongshu`/`douyin`/`threads`) require explicit `officialBooking` + actionable `bookingStatus`. | `RadarTests.testMappingPreservesPrecisionProvenanceAndSuppliedBookingURL`, `testMultiPlatformSourceLabelsAndUniversalSocialBookingGate` |
| 5 | Incremental `/v1/events/changes`, `head_seq` regression & withdrawals | `HTTPFlowTracerClient.swift` tolerates any unknown `notification_type: String?`, resets cache on `head_seq < seq` / `next_seq < seq` / page revision drop, and immediately reconciles `/v1/events` on `event_withdrawn` / `event_unpublished`. | `RadarTests.testCacheResetOnSequenceAndRevisionRegressionAndUnpublishedMarker`, `testSevenPointLiveConsumerLifecycleRevisionsWithdrawalAndRecovery` |
| 6 | Empty states remain accurate (no silent mock fallback) | `PaddockApp.swift` never falls back to `MockFlowTracerClient` on empty or failed live reads; `DiscoverView.swift` shows `discover-empty` when `filtered.isEmpty && loadedIndex`. | `RadarTests.testSevenPointLiveConsumerLifecycleRevisionsWithdrawalAndRecovery`, `RadarFlowTests.testPublishedDiscoverCompletesWithoutSampleFallback` |
| 7 | Offline caching & recovery work | SwiftData `Garage.editionData` persists `RadarSnapshot`; `PaddockStore.isOfflineError(_:)` classifies offline & cold-start timeout errors; `NWPathMonitor` + resume triggers recovery. | `RadarTests.testAtomicOfflineFallbackRevisionsAndIndependentLibrary`, `testSevenPointLiveConsumerLifecycleRevisionsWithdrawalAndRecovery` |
