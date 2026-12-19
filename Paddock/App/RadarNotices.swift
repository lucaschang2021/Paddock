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
    enum Failure: Error { case inaccessible, refused }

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
        guard let http = response as? HTTPURLResponse, http.url == url, http.statusCode == 204
        else { throw Failure.refused }
    }
}

@MainActor @Observable
final class RadarNotices {
    static let shared = RadarNotices()
    static let localKey = "paddock.radar.local-alerts"
    private let cloudKey = "paddock.radar.push.owner-origin"
    private let removeKey = "paddock.radar.push.pending-remove"
    private let defaults = UserDefaults.standard
    private(set) var endpoint: RadarEndpoint?
    private(set) var busy = false
    private(set) var remoteEnabled = false
    private(set) var permissionDenied = false
    private(set) var message: String?
    private(set) var incoming: RadarNotice?
    private(set) var pendingOpen: RadarNotice?
    @ObservationIgnored private var code: String?
    @ObservationIgnored private var activeOrigin: PushTrialOrigin?
    @ObservationIgnored private var timeout: Task<Void, Never>?
    private var started = false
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
        if started, reader != endpoint {
            pendingOpen = nil
            incoming = nil
            if activeOrigin != nil || remoteEnabled { await disableRemote() }
            // A new service needs its own explicit opt-in.
            defaults.set(false, forKey: Self.localKey)
            BackgroundRadarRefresh.scheduleNext()
        }
        started = true
        endpoint = reader
        if Self.simulatorRehearsal {
            _ = try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound])
            return
        }
        if let previous = defaults.string(forKey: cloudKey), let previousEndpoint = try? RadarEndpoint(previous),
           let approved = PushTrialOrigin(pin, reader: previousEndpoint) {
            activeOrigin = approved
            if defaults.bool(forKey: removeKey) || approved.endpoint != reader {
                await disableRemote()
                return
            }
            remoteEnabled = true
        }
        let state = await UNUserNotificationCenter.current().notificationSettings()
        permissionDenied = state.authorizationStatus == .denied
        if permissionDenied {
            defaults.set(false, forKey: Self.localKey)
            BackgroundRadarRefresh.scheduleNext()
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

    func setLocal(_ enabled: Bool) async {
        guard !busy else { return }
        if enabled {
            guard !remoteEnabled, endpoint != nil, await authorized() else { return }
        }
        defaults.set(enabled, forKey: Self.localKey)
        BackgroundRadarRefresh.scheduleNext()
    }

    func enableRemote(_ pairing: String) async {
        guard !busy, let approved = origin,
              pairing.range(of: "^[A-Za-z0-9_-]{20,64}$", options: .regularExpression) != nil else {
            message = "请检查测试配对码"
            return
        }
        guard await authorized(), approved == origin else { return }
        activeOrigin = approved
        register(pairing)
    }

    private func register(_ pairing: String?) {
        guard activeOrigin == origin, origin != nil else { return }
        busy = true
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
        guard busy else { return }
        timeout?.cancel()
        code = nil
        busy = false
        message = "设备未取得推送权限，请检查开发签名"
    }

    func receivedToken(_ token: Data) async {
        guard let target = activeOrigin, target == origin, !defaults.bool(forKey: removeKey),
              busy || remoteEnabled else { return }
        timeout?.cancel()
        busy = true
        let pairing = code
        code = nil
        defer { busy = false }
        do {
            try await Enrollment.send(target, token: token, code: pairing)
            guard activeOrigin == target, target == origin, !defaults.bool(forKey: removeKey) else {
                try await Enrollment.send(target, token: nil)
                return
            }
            defaults.set(target.endpoint.base.absoluteString, forKey: cloudKey)
            defaults.set(false, forKey: Self.localKey)
            BackgroundRadarRefresh.scheduleNext()
            remoteEnabled = true
            lastRenewal = .now
            lastLocale = AppLanguage.selected.localization
            message = nil
        } catch {
            message = "未能确认云端订阅，请重试"
        }
    }

    func disableRemote() async {
        timeout?.cancel()
        code = nil
        UIApplication.shared.unregisterForRemoteNotifications()
        remoteEnabled = false
        lastRenewal = nil
        guard let previous = activeOrigin else { return }
        activeOrigin = nil
        defaults.set(true, forKey: removeKey)
        busy = true
        defer { busy = false }
        do {
            try await Enrollment.send(previous, token: nil)
            defaults.removeObject(forKey: cloudKey)
            defaults.removeObject(forKey: removeKey)
            message = nil
        } catch {
            message = "已关闭设备推送，将重试云端退订"
        }
    }

    func accept(_ fields: [AnyHashable: Any], remote: Bool, opened: Bool) {
        let key: String?
        if remote {
            if Self.simulatorRehearsal {
                key = "radar|https://127.0.0.1:19443"
            } else {
                guard !defaults.bool(forKey: removeKey), let pin,
                      let saved = defaults.string(forKey: cloudKey), let url = try? RadarEndpoint(saved),
                      let allowed = PushTrialOrigin(pin, reader: url) else { return }
                key = allowed.endpoint.cacheKey
            }
        } else {
            guard defaults.bool(forKey: Self.localKey) else { return }
            key = fields["reader_key"] as? String
        }
        guard let key, !started || key == endpoint?.cacheKey,
              let notice = RadarNotice(fields, readerKey: key, remote: remote, opened: opened) else { return }
        if opened { pendingOpen = notice }
        incoming = notice
        #if MUSE_INTEGRATION && targetEnvironment(simulator)
        if Self.simulatorRehearsal {
            ArrivalClock.mark(opened ? "PUSH_TAP" : "PUSH_\(notice.revision)")
        }
        #endif
    }

    func consumed(_ notice: RadarNotice) {
        if pendingOpen == notice { pendingOpen = nil }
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

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter,
                                            willPresent notification: UNNotification) async -> UNNotificationPresentationOptions {
        let request = notification.request
        await RadarNotices.shared.accept(request.content.userInfo, remote: request.trigger is UNPushNotificationTrigger, opened: false)
        // A visible Discover card already reports the update. Keep alerts in Notification Center.
        return [.list]
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter,
                                            didReceive response: UNNotificationResponse) async {
        guard response.actionIdentifier == UNNotificationDefaultActionIdentifier else { return }
        let request = response.notification.request
        await RadarNotices.shared.accept(request.content.userInfo, remote: request.trigger is UNPushNotificationTrigger, opened: true)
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
                        if notices.remoteEnabled {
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
