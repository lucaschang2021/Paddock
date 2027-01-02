import SwiftUI
import Security
import UIKit
import UserNotifications

private final class RejectNoticeRedirects: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping @Sendable (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

private enum Enrollment {
    enum Failure: Error { case inaccessible, refused, pairingRequired }

    /// Only the installation's revocation capability is kept in Keychain.
    /// The APNs token is returned by iOS and never written to UserDefaults or logs.
    static func owner(_ endpoint: RadarEndpoint, create: Bool) throws -> String {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: "app.paddock.ios.sandbox-notifications",
            kSecAttrAccount as String: endpoint.cacheKey
        ]
        var lookup = query
        lookup[kSecReturnData as String] = true
        var item: CFTypeRef?
        let result = SecItemCopyMatching(lookup as CFDictionary, &item)
        if result == errSecSuccess, let data = item as? Data, data.count == 32 { return hex(data) }
        guard result == errSecItemNotFound, create else { throw Failure.inaccessible }
        var data = Data(count: 32)
        let status = data.withUnsafeMutableBytes {
            SecRandomCopyBytes(kSecRandomDefault, $0.count, $0.baseAddress!)
        }
        guard status == errSecSuccess else { throw Failure.inaccessible }
        var record = query
        record[kSecValueData as String] = data
        record[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        guard SecItemAdd(record as CFDictionary, nil) == errSecSuccess else { throw Failure.inaccessible }
        return hex(data)
    }

    static func hex(_ data: Data) -> String {
        data.map { String(format: "%02x", $0) }.joined()
    }

    static func send(_ origin: PushTrialOrigin, token: Data?, code: String? = nil) async throws {
        let owner = try owner(origin.endpoint, create: token != nil)
        let url = origin.endpoint.base.appendingPathComponent("v1/push/device")
        let config = URLSessionConfiguration.ephemeral
        config.urlCache = nil
        config.httpCookieStorage = nil
        config.urlCredentialStorage = nil
        config.timeoutIntervalForResource = 18
        let session = URLSession(configuration: config, delegate: RejectNoticeRedirects(), delegateQueue: nil)
        defer { session.invalidateAndCancel() }
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 12)
        request.setValue("Bearer " + owner, forHTTPHeaderField: "Authorization")
        request.httpMethod = token == nil ? "DELETE" : "POST"
        if let token {
            if let code { request.setValue(code, forHTTPHeaderField: "X-Paddock-Pairing") }
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONEncoder().encode(["token": hex(token), "locale": AppLanguage.selected.localization])
        }
        let (_, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse, http.url == url else { throw Failure.refused }
        switch RadarEnrollmentResponse(status: http.statusCode, registering: token != nil) {
        case .confirmed: return
        case .pairingRequired: throw Failure.pairingRequired
        case .unconfirmed: throw Failure.refused
        }
    }
}

@MainActor @Observable
final class RadarNotices {
    static let shared = RadarNotices()
    static let localKey = "paddock.radar.local-alerts"
    static let localOriginKey = "paddock.radar.local-alerts.source"
    private let cloudKey = "paddock.radar.push.owner-origin"
    private let confirmingKey = "paddock.radar.push.pending-confirmation"
    private let removeKey = "paddock.radar.push.pending-remove"
    private let defaults = UserDefaults.standard
    private(set) var endpoint: RadarEndpoint?
    private(set) var busy = false
    private(set) var remoteEnabled = false
    private(set) var removalPending = false
    private(set) var permissionDenied = false
    private(set) var message: String?
    private var inbox = RadarNoticeInbox(
        defaults: ProcessInfo.processInfo.arguments.contains("-ephemeral-radar") ? nil : .standard
    )
    var incoming: RadarNoticeInbox.Request? { inbox.next }
    var pendingOpen: RadarNotice? { inbox.pendingOpen }
    func allowsBooking(_ event: DropEvent, readerKey: String) -> Bool {
        inbox.allowsBooking(event, readerKey: readerKey)
    }
    @ObservationIgnored private var code: String?
    @ObservationIgnored private var activeOrigin: PushTrialOrigin?
    @ObservationIgnored private var timeout: Task<Void, Never>?
    private var started = false
    private var waitingForToken = false
    private var lastRenewal: Date?
    private var lastLocale: String?

    private var pin: String? {
        #if DEBUG
        return Bundle.main.object(forInfoDictionaryKey: "PaddockPushTrialOrigin") as? String
        #else
        return nil
        #endif
    }

    var origin: PushTrialOrigin? { PushTrialOrigin(pin, reader: endpoint) }

    static var simulatorRehearsal: Bool {
        #if MUSE_INTEGRATION && targetEnvironment(simulator)
        let process = ProcessInfo.processInfo
        return process.arguments.contains("-ephemeral-radar")
            && process.environment["PADDOCK_SIMULATED_PUSH"] == "1"
            && process.environment["PADDOCK_API_BASE_URL"] == "https://127.0.0.1:19443"
        #else
        return false
        #endif
    }

    func activate(_ reader: RadarEndpoint?) async {
        inbox.bind(reader?.cacheKey)
        if started, reader != endpoint {
            if activeOrigin != nil || remoteEnabled { await disableRemote() }
            guard !Task.isCancelled else { return }
            // A new service needs its own explicit opt-in.
            updateLocal(nil)
        }
        started = true
        endpoint = reader
        if defaults.bool(forKey: Self.localKey),
           reader == nil || defaults.string(forKey: Self.localOriginKey) != reader?.cacheKey {
            updateLocal(nil)
        }
        #if MUSE_INTEGRATION && targetEnvironment(simulator)
        if Self.simulatorRehearsal {
            let granted = await authorized()
            ArrivalClock.mark(granted ? "PUSH_AUTHORIZED" : "PUSH_DENIED")
            return
        }
        #endif
        if busy { return }
        if let previous = defaults.string(forKey: cloudKey), let previousEndpoint = try? RadarEndpoint(previous),
           let approved = PushTrialOrigin(pin, reader: previousEndpoint) {
            activeOrigin = approved
            if defaults.bool(forKey: removeKey) || defaults.bool(forKey: confirmingKey)
                || approved.endpoint != reader {
                await disableRemote()
                return
            }
            remoteEnabled = true
        }
        let state = await UNUserNotificationCenter.current().notificationSettings()
        guard !Task.isCancelled, endpoint == reader else { return }
        permissionDenied = state.authorizationStatus == .denied
        if permissionDenied {
            updateLocal(nil)
            if remoteEnabled { await disableRemote() }
            return
        }
        let locale = AppLanguage.selected.localization
        if remoteEnabled, !busy, lastLocale != locale || lastRenewal.map({ Date().timeIntervalSince($0) > 3600 }) != false {
            register(nil)
        }
    }

    private func authorized() async -> Bool {
        do {
            let allowed = try await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound])
            permissionDenied = !allowed
            return allowed
        } catch {
            message = "无法取得通知权限"
            return false
        }
    }

    private func updateLocal(_ reader: RadarEndpoint?) {
        defaults.set(reader?.cacheKey, forKey: Self.localOriginKey)
        defaults.set(reader != nil, forKey: Self.localKey)
        BackgroundRadarRefresh.scheduleNext()
    }

    func setLocal(_ enabled: Bool) async {
        guard !busy else { return }
        if enabled {
            guard !remoteEnabled, let reader = endpoint, await authorized(),
                  !busy, !remoteEnabled, endpoint == reader else { return }
            updateLocal(reader)
        } else {
            updateLocal(nil)
        }
    }

    func enableRemote(_ pairing: String) async {
        guard !busy, !removalPending, !remoteEnabled, let approved = origin,
              pairing.range(of: "^[A-Za-z0-9_-]{20,64}$", options: .regularExpression) != nil else {
            message = "请检查测试配对码"
            return
        }
        guard await authorized(), approved == origin, !busy, !remoteEnabled else { return }
        activeOrigin = approved
        register(pairing)
    }

    private func register(_ pairing: String?) {
        guard activeOrigin == origin, origin != nil else { return }
        busy = true
        waitingForToken = true
        code = pairing
        message = nil
        timeout?.cancel()
        timeout = Task {
            do { try await Task.sleep(for: .seconds(25)) } catch { return }
            registrationFailed()
        }
        UIApplication.shared.registerForRemoteNotifications()
    }

    func registrationFailed() {
        guard waitingForToken else { return }
        waitingForToken = false
        timeout?.cancel()
        code = nil
        busy = false
        if !remoteEnabled { activeOrigin = nil }
        message = "设备未取得推送权限，请检查开发签名"
    }

    func receivedToken(_ token: Data) async {
        guard let target = activeOrigin, target == origin, !defaults.bool(forKey: removeKey),
              waitingForToken || (!busy && remoteEnabled) else { return }
        waitingForToken = false
        timeout?.cancel()
        busy = true
        let pairing = code
        code = nil
        let first = !remoteEnabled
        defer { busy = false }
        do {
            if first {
                // If the app is killed after a successful POST, next activation
                // must be able to revoke an enrollment that was never confirmed.
                _ = try Enrollment.owner(target.endpoint, create: true)
                defaults.set(true, forKey: confirmingKey)
                defaults.set(target.endpoint.base.absoluteString, forKey: cloudKey)
            }
            do {
                try await Enrollment.send(target, token: token, code: pairing)
            } catch let error as URLError where [.timedOut, .networkConnectionLost].contains(error.code) {
                guard activeOrigin == target, origin == target, !defaults.bool(forKey: removeKey),
                      !Task.isCancelled else { throw error }
                // One retry with the same owner. Never retry a denial.
                try await Enrollment.send(target, token: token, code: pairing)
            }
            guard activeOrigin == target, target == origin, !defaults.bool(forKey: removeKey) else {
                try await Enrollment.send(target, token: nil)
                return
            }
            defaults.set(target.endpoint.base.absoluteString, forKey: cloudKey)
            defaults.removeObject(forKey: confirmingKey)
            updateLocal(nil)
            remoteEnabled = true
            lastRenewal = .now
            lastLocale = AppLanguage.selected.localization
            message = nil
        } catch Enrollment.Failure.pairingRequired {
            // The pinned service explicitly rejected this installation or its
            // trial expired. Never clear a newer owner's pending removal.
            guard activeOrigin == target, origin == target,
                  !defaults.bool(forKey: removeKey), !removalPending else { return }
            UIApplication.shared.unregisterForRemoteNotifications()
            defaults.removeObject(forKey: cloudKey)
            defaults.removeObject(forKey: confirmingKey)
            activeOrigin = nil
            remoteEnabled = false
            lastRenewal = nil
            lastLocale = nil
            message = first ? "请检查测试配对码" : "云端订阅已失效，请重新配对"
        } catch {
            if first, activeOrigin == target { await disableRemote() }
            if !removalPending { message = "未能确认云端订阅，请重试" }
        }
    }

    func disableRemote() async {
        waitingForToken = false
        timeout?.cancel()
        code = nil
        UIApplication.shared.unregisterForRemoteNotifications()
        remoteEnabled = false
        lastRenewal = nil
        let previous = activeOrigin
        activeOrigin = nil
        busy = false
        // An interrupted authorization prompt has no server-side subscription.
        guard let saved = defaults.string(forKey: cloudKey),
              let service = try? RadarEndpoint(saved),
              let pinned = PushTrialOrigin(pin, reader: service),
              previous == nil || previous == pinned else { return }
        removalPending = true
        defaults.set(true, forKey: removeKey)
        busy = true
        defer { busy = false }
        do {
            try await Enrollment.send(pinned, token: nil)
            defaults.removeObject(forKey: cloudKey)
            defaults.removeObject(forKey: removeKey)
            defaults.removeObject(forKey: confirmingKey)
            removalPending = false
            message = nil
        } catch {
            message = "已关闭设备推送，将重试云端退订"
        }
    }

    @discardableResult
    func accept(_ fields: [AnyHashable: Any], remote: Bool, opened: Bool) -> Bool {
        #if MUSE_INTEGRATION && targetEnvironment(simulator)
        if Self.simulatorRehearsal {
            ArrivalClock.mark(opened ? "PUSH_DELEGATE_TAP" : "PUSH_DELEGATE_FOREGROUND")
        }
        #endif
        let key: String?
        if remote {
            if Self.simulatorRehearsal {
                key = "radar|https://127.0.0.1:19443"
            } else {
                guard !defaults.bool(forKey: removeKey), !defaults.bool(forKey: confirmingKey), let pin,
                      let saved = defaults.string(forKey: cloudKey), let url = try? RadarEndpoint(saved),
                      let allowed = PushTrialOrigin(pin, reader: url) else { return false }
                key = allowed.endpoint.cacheKey
            }
        } else {
            guard defaults.bool(forKey: Self.localKey),
                  let reader = defaults.string(forKey: Self.localOriginKey),
                  reader == fields["reader_key"] as? String else { return false }
            key = fields["reader_key"] as? String
        }
        guard let key, !started || key == endpoint?.cacheKey,
              let notice = RadarNotice(fields, readerKey: key, remote: remote, opened: opened) else { return false }
        let present = inbox.receive(notice)
        #if MUSE_INTEGRATION && targetEnvironment(simulator)
        if Self.simulatorRehearsal {
            switch (opened, notice.revision) {
            case (true, _): ArrivalClock.mark("PUSH_TAP")
            case (false, 1): ArrivalClock.mark("PUSH_1")
            case (false, 2): ArrivalClock.mark("PUSH_2")
            case (false, 3): ArrivalClock.mark("PUSH_3")
            default: break
            }
        }
        #endif
        return present
    }

    func openPilotEvent(_ url: URL, reader: RadarEndpoint) {
        guard let notice = RadarNotice(pilotLink: url, reader: reader) else { return }
        #if MUSE_INTEGRATION && PADDOCK_CLOUD_TEST && targetEnvironment(simulator)
        ArrivalClock.mark("LINK_VALID")
        #endif
        inbox.receive(notice)
    }

    func finish(_ request: RadarNoticeInbox.Request, confirmedEvents: [DropEvent]?) {
        inbox.finish(request, confirmedEvents: confirmedEvents)
    }

    func confirmed(_ events: [DropEvent], readerKey: String) {
        inbox.confirm(events, readerKey: readerKey)
    }

    func consumed(_ notice: RadarNotice) {
        inbox.consumed(notice)
    }
}

@MainActor
final class PaddockAppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    func application(_ application: UIApplication, didFinishLaunchingWithOptions options: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        return true
    }

    func application(_ application: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken token: Data) {
        Task { await RadarNotices.shared.receivedToken(token) }
    }

    func application(_ application: UIApplication, didFailToRegisterForRemoteNotificationsWithError error: Error) {
        RadarNotices.shared.registrationFailed()
    }

    // UIKit may immediately restore a scene in the completion block. The async
    // ObjC bridge can invoke it on a cooperative executor even after an await
    // on MainActor. Finish on main, without waiting for an event fetch.
    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter,
                                            willPresent notification: UNNotification,
                                            withCompletionHandler completionHandler: @escaping @Sendable (UNNotificationPresentationOptions) -> Void) {
        Task { @MainActor in
            let request = notification.request
            // Scheduled reminders are independent of opt-in activity updates.
            if request.trigger is UNCalendarNotificationTrigger {
                completionHandler([.list])
                return
            }
            let present = RadarNotices.shared.accept(request.content.userInfo,
                remote: request.trigger is UNPushNotificationTrigger, opened: false)
            completionHandler(present ? [.list] : [])
        }
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter,
                                            didReceive response: UNNotificationResponse,
                                            withCompletionHandler completionHandler: @escaping @Sendable () -> Void) {
        Task { @MainActor in
            defer {
                #if MUSE_INTEGRATION && targetEnvironment(simulator)
                if Thread.isMainThread { ArrivalClock.mark("PUSH_COMPLETION_MAIN") }
                #endif
                completionHandler()
            }
            guard response.actionIdentifier == UNNotificationDefaultActionIdentifier else { return }
            let request = response.notification.request
            RadarNotices.shared.accept(request.content.userInfo,
                remote: request.trigger is UNPushNotificationTrigger, opened: true)
        }
    }
}

struct RadarNotificationSettings: View {
    @AppStorage(RadarNotices.localKey) private var local = false
    @State private var notices = RadarNotices.shared
    @State private var pairing = ""
    @Environment(\.openURL) private var openURL

    var body: some View {
        Form {
            if notices.endpoint == nil {
                Text("本机示例不发送活动提醒")
            } else {
                Section {
                    Toggle("后台活动提醒", isOn: Binding(get: { local }, set: { value in
                        Task { await notices.setLocal(value) }
                    })).disabled(notices.busy || notices.remoteEnabled)
                    .accessibilityIdentifier("local-activity-alerts")
                } footer: {
                    Text("由 iOS 安排后台检查，提醒新活动、预约与行程变更。检查时间可能延后。")
                }
                if notices.origin != nil {
                    Section {
                        if notices.removalPending {
                            Button("重试退订") { Task { await notices.disableRemote() } }
                        } else if notices.remoteEnabled {
                            Button("关闭云端提醒", role: .destructive) {
                                Task { await notices.disableRemote() }
                            }
                        } else {
                            SecureField("测试配对码", text: $pairing)
                                .textInputAutocapitalization(.never).autocorrectionDisabled()
                            Button("开启云端提醒") {
                                let value = pairing
                                pairing = ""
                                Task { await notices.enableRemote(value) }
                            }.disabled(pairing.isEmpty)
                        }
                    } header: { Text("云端推送测试") }
                      footer: { Text("仅将推送令牌和语言发给指定测试服务。随时可退订。") }
                    .disabled(notices.busy)
                }
                if notices.permissionDenied {
                    Button("在系统设置中允许通知") {
                        if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
                    }
                }
                if notices.busy { ProgressView() }
                if let message = notices.message { Text(AppLanguage.text(message)) }
            }
        }
        .navigationTitle("活动提醒")
        .navigationBarTitleDisplayMode(.inline)
    }
}
