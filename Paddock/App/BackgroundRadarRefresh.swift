#if os(iOS)
import BackgroundTasks
import Foundation
import SwiftData
import UIKit
import UserNotifications

private final class RadarRedirectGuard: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping @Sendable (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

/// Opportunistic local fallback. iOS decides whether and when to wake the app.
/// Never requests notification permission or modifies the user's SwiftData store.
@MainActor
enum BackgroundRadarRefresh {
    static let taskIdentifier = "com.paddock.radar.refresh"
    private static let ledgerKey = "paddock.radar.local-alerts.checkpoint.v1"
    private static var registered = false

    static func register(container: ModelContainer) {
        guard !registered else { return }
        registered = BGTaskScheduler.shared.register(forTaskWithIdentifier: taskIdentifier,
                                                      using: .main) { task in
            MainActor.assumeIsolated {
                guard let refresh = task as? BGAppRefreshTask else {
                    task.setTaskCompleted(success: false)
                    return
                }
                launch(refresh, container: container)
            }
        }
    }

    static func scheduleNext() {
        guard registered, !isolatedLaunch else { return }
        let defaults = UserDefaults.standard
        guard let endpoint = endpoint() else {
            BGTaskScheduler.shared.cancel(taskRequestWithIdentifier: taskIdentifier)
            defaults.removeObject(forKey: ledgerKey)
            return
        }
        let request = BGAppRefreshTaskRequest(identifier: taskIdentifier)
        var earliest = Date.now.addingTimeInterval(15 * 60)
        if let ledger = readLedger(), ledger.readerKey == endpoint.cacheKey {
            if let cooldown = ledger.retryAfter { earliest = max(earliest, cooldown) }
        } else {
            let fresh = IntelligenceAlertLedger(readerKey: endpoint.cacheKey, enabledAt: .now)
            guard save(fresh) else { return }
        }
        request.earliestBeginDate = earliest
        // A new request with this identifier replaces the previous one.
        try? BGTaskScheduler.shared.submit(request)
    }

    private static var isolatedLaunch: Bool {
        let process = ProcessInfo.processInfo
        return process.arguments.contains { $0.hasPrefix("-ephemeral-") }
            || process.environment["XCTestConfigurationFilePath"] != nil
            || process.environment["XCTestBundlePath"] != nil
            || process.environment["XCODE_RUNNING_FOR_PREVIEWS"] == "1"
    }

    private static func endpoint() -> RadarEndpoint? {
        let defaults = UserDefaults.standard
        guard !isolatedLaunch, defaults.bool(forKey: RadarNotices.localKey),
              !defaults.bool(forKey: "paddock.reader.sample") else { return nil }
        let saved = defaults.string(forKey: "paddock.reader.api-base") ?? ""
        let configured = Bundle.main.object(forInfoDictionaryKey: "PaddockAPIBaseURL") as? String
        let fallback = ProcessInfo.processInfo.environment["PADDOCK_API_BASE_URL"]
            ?? configured.flatMap { $0.isEmpty ? nil : $0 }
            ?? "https://paddock-api.vercel.app"
        guard let reader = try? RadarEndpoint(saved.isEmpty ? fallback : saved),
              defaults.string(forKey: RadarNotices.localOriginKey) == reader.cacheKey else { return nil }
        return reader
    }

    private static func readLedger() -> IntelligenceAlertLedger? {
        guard let data = UserDefaults.standard.data(forKey: ledgerKey) else { return nil }
        return try? JSONDecoder().decode(IntelligenceAlertLedger.self, from: data)
    }

    private static func save(_ ledger: IntelligenceAlertLedger) -> Bool {
        guard let data = try? JSONEncoder().encode(ledger) else { return false }
        UserDefaults.standard.set(data, forKey: ledgerKey)
        return true
    }

    @MainActor
    private final class Completion {
        private var task: BGAppRefreshTask?

        init(_ task: BGAppRefreshTask) { self.task = task }

        func finish(_ success: Bool) {
            guard let task else { return }
            self.task = nil
            task.expirationHandler = nil
            task.setTaskCompleted(success: success)
        }
    }

    private static func launch(_ task: BGAppRefreshTask, container: ModelContainer) {
        let completion = Completion(task)
        let work = Task { @MainActor in
            scheduleNext()
            let ok = await run(container: container)
            completion.finish(ok && !Task.isCancelled)
        }
        task.expirationHandler = {
            work.cancel()
            Task { @MainActor in completion.finish(false) }
        }
    }

    private static func run(container: ModelContainer) async -> Bool {
        guard let source = endpoint(), var ledger = readLedger(),
              ledger.readerKey == source.cacheKey, (ledger.retryAfter ?? .distantPast) <= .now,
              UIApplication.shared.applicationState == .background else { return true }
        let key = source.cacheKey
        let consent = UserDefaults.standard.data(forKey: ledgerKey)
        let center = UNUserNotificationCenter.current()
        let status = await center.notificationSettings().authorizationStatus
        guard [.authorized, .provisional, .ephemeral].contains(status) else {
            BGTaskScheduler.shared.cancel(taskRequestWithIdentifier: taskIdentifier)
            return true
        }

        // A failed read, corrupt cache or absent foreground reader is never an
        // empty successful edition. Don't insert a Garage on a background launch.
        var descriptor = FetchDescriptor<Garage>(predicate: #Predicate { $0.key == key })
        descriptor.fetchLimit = 1
        guard let garage = try? container.mainContext.fetch(descriptor).first,
              let previous = try? JSONDecoder().decode(RadarSnapshot.self, from: garage.editionData)
        else { return false }
        let original = garage.editionData
        @MainActor func current() -> Bool {
            !Task.isCancelled && UIApplication.shared.applicationState == .background
                && endpoint() == source && garage.editionData == original
                && UserDefaults.standard.data(forKey: ledgerKey) == consent
        }
        guard current() else { return false }
        ledger.includeForeground(previous)

        let configuration = URLSessionConfiguration.ephemeral
        configuration.httpCookieStorage = nil
        configuration.urlCredentialStorage = nil
        configuration.urlCache = nil
        configuration.timeoutIntervalForResource = 18
        let session = URLSession(configuration: configuration, delegate: RadarRedirectGuard(),
                                 delegateQueue: nil)
        defer { session.invalidateAndCancel() }

        let requestedAt = Date.now
        let snapshot: RadarSnapshot
        do {
            let client = HTTPFlowTracerClient(endpoint: source, session: session)
            snapshot = try await client.snapshot(previous: previous)
        } catch RadarError.retryLater(_, let until) {
            if current() {
                ledger.retryAfter = until
                if save(ledger) { scheduleNext() }
            }
            return false
        } catch { return false }
        guard current() else { return false }
        ledger.retryAfter = nil
        let pending = await center.pendingNotificationRequests()
        let delivered = await center.deliveredNotifications()
        guard current() else { return false }

        let reminderIDs = Set(garage.reminderIDs ?? [])
        let pendingByID = Dictionary(pending.map { ($0.identifier, $0) },
                                     uniquingKeysWith: { _, new in new })
        let withdrawn = ledger.withdrawnReminders(in: snapshot, for: garage.key,
                                                   requestedAt: requestedAt, watching: reminderIDs) { id in
            guard let request = pendingByID[LocalEventReminder.identifier(id, garage: garage)],
                  request.trigger is UNCalendarNotificationTrigger,
                  let timing = request.content.userInfo["timing"] as? String,
                  let revision = request.content.userInfo["revision"] as? Int else { return nil }
            return (timing, revision)
        }
        // Remove only this reader's pending timers. Foreground reconciliation
        // owns Garage membership, and a delisting alone never sends an alert.
        for id in withdrawn {
            guard current() else { return false }
            LocalEventReminder.remove(id, garage: garage)
        }
        let latest = snapshot.events
        let recent = Set(delivered.filter {
            $0.date >= Date.now.addingTimeInterval(-15 * 60)
                && $0.request.content.userInfo["timing"] as? String == "booking"
        }.map { $0.request.identifier })
        var reminded = Set<UUID>()
        var failed = false
        for event in latest {
            let id = LocalEventReminder.identifier(event.id, garage: garage)
            if recent.contains(id) { reminded.insert(event.id) }
            guard reminderIDs.contains(event.id), let request = pendingByID[id],
                  let timing = request.content.userInfo["timing"] as? String,
                  ["booking", "occurrence"].contains(timing), let revision = event.revision,
                  revision >= ledger.revision(for: event.id),
                  revision > (request.content.userInfo["revision"] as? Int ?? 0) else { continue }
            guard current() else { return false }
            do {
                try await LocalEventReminder.schedule(event, garage: garage, askPermission: false,
                                                      existingKind: timing)
            } catch EventActionError.noFutureTime {
                guard current() else { return false }
                LocalEventReminder.remove(event.id, garage: garage)
            } catch {
                // A failed reschedule leaves the pending revision unchanged.
                // Retry it on the next wake without blocking unrelated alerts.
                failed = true
            }
        }

        guard current() else { return false }
        let alerts = ledger.plan(latest, watched: Set(garage.planned).union(reminderIDs),
                                 reminded: reminded)
        let known = Set(pending.map(\.identifier) + delivered.map { $0.request.identifier })
        var deferred = Set<UUID>()
        var attempts = 0
        for alert in alerts where !known.contains(alert.id) {
            guard current() else { return false }
            // Give itinerary changes priority and bound a burst after an outage.
            guard attempts < 4 else { deferred.insert(alert.eventID); continue }
            attempts += 1
            let content = UNMutableNotificationContent()
            content.title = AppLanguage.text(alert.kind.titleKey)
            content.body = alert.body
            content.sound = .default
            content.userInfo = alert.userInfo
            let request = UNNotificationRequest(identifier: alert.id, content: content, trigger: nil)
            do {
                try await center.add(request)
                guard current() else {
                    center.removePendingNotificationRequests(withIdentifiers: [alert.id])
                    center.removeDeliveredNotifications(withIdentifiers: [alert.id])
                    return false
                }
            } catch {
                failed = true
                deferred.insert(alert.eventID)
            }
        }
        guard current() else { return false }
        ledger.record(latest, at: .now, deferring: deferred)
        return save(ledger) && !failed
    }
}
#endif
