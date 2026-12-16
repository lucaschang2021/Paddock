# Paddock Native iOS Notifications & APNs Implementation Plan

**Branch**: `neon/ios-live-v2`  
**Status**: Zero-Cost Background Refresh + Local Intelligence Alerts **LIVE NOW**; Remote APNs **Deferred Until Paid Apple Developer Authorization**

---

## 1. What Is Live Now at `$0` (Zero Paid Apple Services)

| Layer | Implementation | Trigger | Cost |
|---|---|---|---|
| **Foreground Incremental Sync** | `PaddockApp.swift` (`300s` active loop + launch/resume/reconnect) -> `GET /v1/events/changes?since_seq=N` | App active / returning to foreground / `NWPathMonitor` reconnect | `$0` |
| **Background App Refresh (`BGAppRefreshTask`)** | `Paddock/App/BackgroundRadarRefresh.swift` (`com.paddock.radar.refresh`, `Info.plist` `UIBackgroundModes: [fetch]` + `BGTaskSchedulerPermittedIdentifiers`) | iOS opportunistic background wakeups (`earliestBeginDate = +15 min`) | `$0` |
| **High-Signal Local Intelligence Alerts** | `Paddock/Domain/IntelligenceAlerts.swift` (`IntelligenceAlertPlanner`) + `LocalIntelligenceNotifier` (`UNUserNotificationCenter`) | Emits deduplicated local alerts (`eventID\|revision\|kind`) for: newly published upcoming official events, booking opened/reopened with valid HTTPS `bookingURL`, and schedule/venue/postponed/cancelled revisions on planned events | `$0` |
| **User-Scheduled Event Reminders** | `Paddock/UI/EventActions.swift` (`LocalEventReminder`) | User taps "提醒我" on a specific event | `$0` |

**Honest Limitation of `$0` Background Refresh**:
- iOS throttles `BGAppRefreshTask` frequency based on user engagement, battery, and Low Power Mode. It is **best-effort**, not sub-minute real-time push.
- If the user force-quits the app from the App Switcher, iOS suspends `BGAppRefreshTask` until the next manual launch.

---

## 2. Full Native Remote APNs Blueprint (Requires Apple Developer Program `$99/yr`)

To deliver sub-minute push notifications when the app is terminated or sleeping in the background, the following paid Apple Developer prerequisites and minimal full-stack changes are required:

### A. Prerequisites (Human / Apple Account Actions)
1. Active **Apple Developer Program** membership (`$99/yr`) with Team ID.
2. Create an **APNs Auth Key (`.p8`)** in Apple Developer Portal (Key ID + `.p8` private key stored securely in backend secrets, NEVER committed to Git).
3. Enable **Push Notifications** capability on Bundle ID `app.paddock.ios` and add `aps-environment` (`development` / `production`) entitlement.

### B. Minimal iOS Changes
1. Add a lightweight `UIApplicationDelegateAdaptor` in `PaddockApp.swift`:
   - Request notification permission on explicit user opt-in and call `UIApplication.shared.registerForRemoteNotifications()`.
   - Implement `application(_:didRegisterForRemoteNotificationsWithDeviceToken:)` -> hex-encode device token and `POST /v1/devices/apns` (idempotent upsert with `device_token`, `environment`, `locale`, `planned_event_ids` / city preferences).
   - Handle silent background pushes (`content-available: 1`) by calling `HTTPFlowTracerClient.incremental(previous:)`.

### C. Minimal Backend Changes (`paddock_service/`)
1. **Schema (`0004_apns_devices`)**:
   - Table `apns_device_token(token_hash PK, encrypted_token, environment, locale, watched_event_ids JSONB, updated_at, revoked_at)`.
2. **Endpoints**:
   - `POST /v1/devices/apns` (register/refresh device token + optional watch filters).
   - `DELETE /v1/devices/apns/{token_hash}` (opt-out / uninstall cleanup).
3. **APNs Fanout Worker**:
   - Reads new `EventNotificationModel` rows (`seq > last_pushed_seq`) and dispatches HTTP/2 JWT-signed requests to `api.push.apple.com/3/device/<token>` (or `api.sandbox.push.apple.com`).
   - Uses `apns-collapse-id: <event_id>:<revision>` to prevent duplicate alerts, and auto-revokes tokens returning APNs `410 Unregistered` or `400 BadDeviceToken`.
   - Rate-limits fanout strictly to high-signal transitions (`event_created` for official events, `booking_opened`, `booking_reopened`, `event_cancelled`, `event_postponed`, `schedule_revised` for watched events).
