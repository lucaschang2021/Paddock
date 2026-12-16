#if canImport(UIKit) && os(iOS)
import BackgroundTasks
import Foundation
import os
import SwiftData
import UserNotifications

enum LocalIntelligenceNotifier {
    private static let deliveredStorageKey = "paddock.radar.delivered-alert-keys"
    private static let maxStoredKeys = 200

    static func deliveredKeys() -> Set<String> {
        Set(UserDefaults.standard.stringArray(forKey: deliveredStorageKey) ?? [])
    }

    static func markDelivered(_ keys: [String]) {
        guard !keys.isEmpty else { return }
        var list = UserDefaults.standard.stringArray(forKey: deliveredStorageKey) ?? []
        var existing = Set(list)
        for key in keys where existing.insert(key).inserted {
            list.append(key)
        }
        if list.count > maxStoredKeys {
            list = Array(list.suffix(maxStoredKeys))
        }
        UserDefaults.standard.set(list, forKey: deliveredStorageKey)
    }

    static func deliver(_ alerts: [IntelligenceAlert]) async {
        guard !alerts.isEmpty else { return }
        let center = UNUserNotificationCenter.current()
        let status = await center.notificationSettings().authorizationStatus
        guard [.authorized, .provisional, .ephemeral].contains(status) else { return }
        var delivered: [String] = []
        for alert in alerts {
            let content = UNMutableNotificationContent()
            content.title = alert.title
            content.body = alert.body
            content.sound = .default
            content.userInfo = [
                "event_id": alert.eventID.uuidString.lowercased(),
                "revision": alert.revision,
                "kind": alert.kind.rawValue
            ]
            let request = UNNotificationRequest(identifier: alert.alertKey, content: content, trigger: nil)
            do {
                try await center.add(request)
                delivered.append(alert.alertKey)
            } catch {
                continue
            }
        }
        markDelivered(delivered)
    }
}

enum BackgroundRadarRefresh {
    static let taskIdentifier = "com.paddock.radar.refresh"
    private static let logger = Logger(subsystem: "com.paddock.reader", category: "background-refresh")
    private static var isRegistered = false

    static func register(container: ModelContainer) {
        guard !isRegistered else { return }
        isRegistered = true
        BGTaskScheduler.shared.register(forTaskWithIdentifier: taskIdentifier, using: nil) { task in
            guard let refreshTask = task as? BGAppRefreshTask else {
                task.setTaskCompleted(success: false)
                return
            }
            handle(refreshTask, container: container)
        }
    }

    static func scheduleNext(earliestAfter seconds: TimeInterval = 15 * 60) {
        let request = BGAppRefreshTaskRequest(identifier: taskIdentifier)
        request.earliestBeginDate = Date(timeIntervalSinceNow: seconds)
        do {
            try BGTaskScheduler.shared.submit(request)
        } catch {
            logger.debug("Skipping BGAppRefreshTask schedule: \(error.localizedDescription, privacy: .public)")
        }
    }

    private static func configuredEndpoint() -> RadarEndpoint? {
        if UserDefaults.standard.bool(forKey: "paddock.reader.sample") { return nil }
        let saved = UserDefaults.standard.string(forKey: "paddock.reader.api-base") ?? ""
        let raw = !saved.isEmpty
            ? saved
            : (ProcessInfo.processInfo.environment["PADDOCK_API_BASE_URL"]
               ?? (Bundle.main.object(forInfoDictionaryKey: "PaddockAPIBaseURL") as? String).flatMap { $0.isEmpty ? nil : $0 }
               ?? "https://paddock-api.vercel.app")
        return try? RadarEndpoint(raw)
    }

    private static func handle(_ task: BGAppRefreshTask, container: ModelContainer) {
        scheduleNext()
        let work = Task {
            guard let endpoint = configuredEndpoint() else {
                task.setTaskCompleted(success: true)
                return
            }
            let succeeded = await runRefresh(endpoint: endpoint, container: container)
            task.setTaskCompleted(success: succeeded)
        }
        task.expirationHandler = {
            work.cancel()
        }
    }

    @MainActor
    private static func runRefresh(endpoint: RadarEndpoint, container: ModelContainer) async -> Bool {
        let context = container.mainContext
        let key = endpoint.cacheKey
        var descriptor = FetchDescriptor<Garage>(predicate: #Predicate { $0.key == key })
        descriptor.fetchLimit = 1
        let previousEvents: [DropEvent]
        let plannedIDs: Set<UUID>
        if let existing = try? context.fetch(descriptor).first {
            plannedIDs = Set(existing.planned)
            if !existing.editionData.isEmpty,
               let cached = try? JSONDecoder().decode(RadarSnapshot.self, from: existing.editionData) {
                previousEvents = cached.events
            } else {
                previousEvents = []
            }
        } else {
            previousEvents = []
            plannedIDs = []
        }

        let store = PaddockStore()
        let client = HTTPFlowTracerClient(endpoint: endpoint)
        await store.refresh(in: context, from: client, incremental: !previousEvents.isEmpty)
        guard store.errorMessage == nil else { return false }

        if !previousEvents.isEmpty {
            let alerts = IntelligenceAlertPlanner.plan(
                previous: previousEvents,
                current: store.events,
                plannedIDs: plannedIDs,
                deliveredKeys: LocalIntelligenceNotifier.deliveredKeys()
            )
            await LocalIntelligenceNotifier.deliver(alerts)
        }
        return true
    }
}
#endif
