import SwiftUI
import SwiftData
import Network

@main
struct PaddockApp: App {
    @UIApplicationDelegateAdaptor(PaddockAppDelegate.self) private var delegate
    private let container: ModelContainer?

    init() {
        #if MUSE_INTEGRATION && targetEnvironment(simulator)
        ArrivalClock.mark("APP_INIT")
        #endif
        let args = ProcessInfo.processInfo.arguments
        let transient = args.contains("-ephemeral-edition") || args.contains("-ephemeral-radar")
        let config = ModelConfiguration(isStoredInMemoryOnly: transient)
        container = try? ModelContainer(for: Garage.self, MemoryPhoto.self, configurations: config)
        if let container { BackgroundRadarRefresh.register(container: container) }
        #if MUSE_INTEGRATION && PADDOCK_CLOUD_TEST && targetEnvironment(simulator)
        ArrivalClock.mark("MODEL_READY")
        #endif
    }

    var body: some Scene {
        WindowGroup {
            if let container {
                LibraryView().modelContainer(container)
            } else {
                ContentUnavailableView("无法打开围场", systemImage: "externaldrive.badge.exclamationmark")
            }
        }
    }
}

#Preview {
    LibraryView(previewSample: true).modelContainer(for: [Garage.self, MemoryPhoto.self], inMemory: true)
}

struct LibraryView: View {
    @AppStorage(AppLanguage.preferenceKey) private var language = AppLanguage.system
    var previewSample = false
    @AppStorage("paddock.reader.api-base") private var savedBase = ""
    @AppStorage("paddock.reader.sample") private var sampleSelected = false
    @State private var configuring = false

    private var base: String {
        if ProcessInfo.processInfo.arguments.contains("-ephemeral-radar") {
            return ProcessInfo.processInfo.environment["PADDOCK_API_BASE_URL"] ?? ""
        }
        if !savedBase.isEmpty { return savedBase }
        return ProcessInfo.processInfo.environment["PADDOCK_API_BASE_URL"]
            ?? (Bundle.main.object(forInfoDictionaryKey: "PaddockAPIBaseURL") as? String).flatMap { $0.isEmpty ? nil : $0 }
            ?? "https://paddock-api.vercel.app"
    }

    var body: some View {
        let arguments = ProcessInfo.processInfo.arguments
        let sample = previewSample || arguments.contains("-ephemeral-edition") || (sampleSelected && !arguments.contains("-ephemeral-radar"))
        let endpoint = try? RadarEndpoint(base)
        Group {
            if sample || endpoint != nil {
                EditionReader(endpoint: sample ? nil : endpoint) { configuring = true }
                    .id(sample ? "reader" : endpoint?.cacheKey ?? "")
            } else {
                sourcePicker
            }
        }
        .sheet(isPresented: $configuring) { sourcePicker }
        .environment(\.locale, language.locale)
    }

    private var sourcePicker: some View {
        SourcePicker(initial: base, connect: { endpoint in
            savedBase = endpoint.base.absoluteString
            sampleSelected = false
            configuring = false
        }, openSample: {
            sampleSelected = true
            configuring = false
        })
    }
}

private struct SourcePicker: View {
    @State private var address: String
    @State private var message: String?
    let connect: (RadarEndpoint) -> Void
    let openSample: () -> Void

    init(initial: String, connect: @escaping (RadarEndpoint) -> Void, openSample: @escaping () -> Void) {
        _address = State(initialValue: initial)
        self.connect = connect
        self.openSample = openSample
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("HTTPS API 根地址", text: $address)
                        .textInputAutocapitalization(.never).autocorrectionDisabled()
                        .keyboardType(.URL).accessibilityIdentifier("api-base-url")
                    Button("连接活动雷达") {
                        do { connect(try RadarEndpoint(address)) }
                        catch { message = error.localizedDescription }
                    }
                    if let message { Text(AppLanguage.text(message)).foregroundStyle(.red) }
                } header: { Text("在线活动") }
                  footer: { Text("输入团队提供的服务根地址，不含 /v1/events。") }
                Section {
                    Button("打开本机示例特辑", action: openSample)
                } footer: { Text("可在此找回原有示例海报与行程。在线活动单独保存。") }
            }
            .navigationTitle("活动来源")
        }
    }
}

private struct EditionReader: View {
    let endpoint: RadarEndpoint?
    let configure: () -> Void
    @Environment(\.modelContext) private var context
    @Environment(\.scenePhase) private var phase
    @State private var store = PaddockStore()
    @State private var returningFromBackground = false

    var body: some View {
        let request = phase == .active && store.garage != nil ? RadarNotices.shared.incoming : nil
        let bookingCutoff = phase == .active && endpoint != nil ? store.nextBookingCutoff : nil
        let useStream = phase == .active && store.refreshedAt != nil &&
            !RadarNotices.simulatorRehearsal &&
            (store.offersLiveChanges || ProcessInfo.processInfo.environment["PADDOCK_LIVE_HINTS"] == "1"
             || (endpoint != nil && RadarNotices.shared.origin?.endpoint == endpoint))
        Group {
            if let garage = store.garage {
                PaddockHome(events: store.events, garage: garage, configureSource: configure,
                            savedEvents: store.savedEvents, loadedIndex: endpoint == nil || store.refreshedAt != nil, refreshDetail: { id in
                    if let endpoint { await store.refreshDetail(id, in: context, from: HTTPFlowTracerClient(endpoint: endpoint)) }
                }, checkBooking: { event in
                    guard let endpoint else { return .unavailable }
                    let result = await store.checkBooking(event, in: context, from: HTTPFlowTracerClient(endpoint: endpoint))
                    if case .confirmed = result,
                       !RadarNotices.shared.allowsBooking(event, readerKey: endpoint.cacheKey) {
                        return .unavailable
                    }
                    return result
                }, confirmVisit: { event in
                    guard let endpoint,
                          await store.confirmVisit(event, in: context, from: HTTPFlowTracerClient(endpoint: endpoint))
                    else { return false }
                    return RadarNotices.shared.allowsBooking(event, readerKey: endpoint.cacheKey)
                })
                    .preferredColorScheme(Appearance(rawValue: garage.appearance)?.scheme)
                    .safeAreaInset(edge: .top, spacing: 0) {
                        if let message = store.errorMessage {
                            VStack(alignment: .leading, spacing: 4) {
                                Text(store.offline ? (store.refreshedAt == nil ? "离线 · 暂无缓存" : "离线 · 上次保存的活动") : (store.refreshedAt == nil ? "无法读取在线活动" : "正在显示上次保存的活动"))
                                    .font(.subheadline.bold())
                                Text(AppLanguage.text(message)).font(.caption)
                                if let date = store.refreshedAt { Text(date, format: .dateTime.year().month().day().hour().minute()).font(.caption).timingType() }
                                Button("重新连接") { Task { await load() } }
                            }
                            .frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal).background(.background)
                        } else if endpoint != nil && store.isRefreshing && store.refreshedAt == nil {
                            ProgressView("正在读取在线活动")
                        }
                    }
                    .refreshable { await load() }
            } else if let message = store.errorMessage {
                ContentUnavailableView {
                    Label("无法打开围场", systemImage: "flag.checkered")
                } description: {
                    Text(AppLanguage.text(message))
                } actions: {
                    Button("重试") { Task { await load() } }
                    Button("活动来源", action: configure)
                }
            } else {
                ProgressView("正在读取围场")
            }
        }
        .task(id: phase == .active) {
            guard phase == .active else { return }
            #if MUSE_INTEGRATION && PADDOCK_CLOUD_TEST && targetEnvironment(simulator)
            ArrivalClock.mark("FIRST_ACTIVE")
            #endif
            if let endpoint {
                await store.loadOnActivation(in: context, from: HTTPFlowTracerClient(endpoint: endpoint))
            } else if store.garage == nil {
                await load()
            }
            if !Task.isCancelled { await RadarNotices.shared.activate(endpoint) }
        }
        .onOpenURL { url in
            if let endpoint { RadarNotices.shared.openPilotEvent(url, reader: endpoint) }
        }
        .task(id: request) {
            guard let request, let endpoint, endpoint.cacheKey == request.notice.readerKey else { return }
            await process(request, from: endpoint)
        }
        .onChange(of: store.refreshedAt) { _, stamp in
            // A manual reconnect or normal poll can satisfy a tap parked during an outage.
            guard phase == .active, stamp != nil, !store.isRefreshing, store.errorMessage == nil,
                  let endpoint, store.garage?.key == endpoint.cacheKey else { return }
            RadarNotices.shared.confirmed(store.events, readerKey: endpoint.cacheKey)
        }
        .task(id: bookingCutoff) {
            guard let bookingCutoff else { return }
            while bookingCutoff > .now {
                let wait = min(86_400, max(0, bookingCutoff.timeIntervalSinceNow))
                do { try await Task.sleep(for: .seconds(wait)) } catch { return }
            }
            guard !Task.isCancelled, phase == .active else { return }
            store.expireBookings(in: context)
        }
        .task(id: useStream) {
            // Don't let a long-lived HTTPS stream contend with the first list read.
            guard useStream, let endpoint else { return }
            await store.followPublishedChanges(in: context, endpoint: endpoint)
        }
        .task(id: phase) {
            guard phase == .active, let endpoint, !RadarNotices.simulatorRehearsal else { return }
            var cadence = RadarRefreshCadence()
            var known = store.revisionIndex
            while !Task.isCancelled {
                let seconds = cadence.interval(conservingPower: ProcessInfo.processInfo.isLowPowerModeEnabled,
                                               hasError: store.errorMessage != nil)
                do { try await Task.sleep(for: .seconds(seconds)) } catch { return }
                guard !Task.isCancelled, phase == .active else { return }
                if seconds < 300 && (ProcessInfo.processInfo.isLowPowerModeEnabled || store.errorMessage != nil) {
                    continue
                }
                // A healthy, caught-up stream already watches this index. Keep
                // the clock as a watchdog, without an extra HTTP call or disk write.
                if store.coveredByStream(endpoint) {
                    cadence = RadarRefreshCadence()
                    continue
                }
                await store.refresh(in: context, from: HTTPFlowTracerClient(endpoint: endpoint),
                                    incremental: true)
                let current = store.revisionIndex
                cadence.record(changed: current != known, failed: store.errorMessage != nil)
                known = current
            }
        }
        .task(id: phase == .active) {
            guard endpoint != nil, phase == .active, !RadarNotices.simulatorRehearsal else { return }
            let monitor = NWPathMonitor()
            let updates = AsyncStream<Bool> { continuation in
                monitor.pathUpdateHandler = { continuation.yield($0.status == .satisfied) }
                monitor.start(queue: DispatchQueue(label: "paddock.connectivity"))
                continuation.onTermination = { _ in monitor.cancel() }
            }
            var disconnected = false
            for await connected in updates {
                if connected && disconnected {
                    while store.isRefreshing && !Task.isCancelled { try? await Task.sleep(for: .milliseconds(100)) }
                    if !Task.isCancelled { await load() }
                }
                disconnected = !connected
            }
        }
        .onChange(of: phase) { _, next in
            if next == .background {
                returningFromBackground = true
                BackgroundRadarRefresh.scheduleNext()
            }
            if next == .active && returningFromBackground {
                returningFromBackground = false
                if endpoint != nil && !RadarNotices.simulatorRehearsal {
                    Task { await load() }
                }
            }
        }
    }

    @MainActor private func process(_ request: RadarNoticeInbox.Request, from source: RadarEndpoint) async {
        #if MUSE_INTEGRATION && PADDOCK_CLOUD_TEST && targetEnvironment(simulator)
        ArrivalClock.mark("LINK_CHECK")
        #endif
        let notices = RadarNotices.shared
        let notice = request.notice
        let client = HTTPFlowTracerClient(endpoint: source)
        let key = source.cacheKey
        for attempt in 0...2 {
            let before = store.refreshedAt
            while store.isRefreshing {
                do { try await Task.sleep(for: .milliseconds(60)) } catch { return }
            }
            guard !Task.isCancelled, request == notices.incoming, store.garage?.key == key else { return }
            if !notice.opened && (store.revisionIndex[notice.eventID] ?? 0) >= notice.revision {
                notices.finish(request, confirmedEvents: nil)
                return
            }
            // A cold start or resume may have completed its own list read while we waited.
            // Never route a tap using the on-disk snapshot alone.
            if before == store.refreshedAt || store.errorMessage != nil ||
                notice.visibleEvent(in: store.events, currentReader: key) == nil {
                await store.refresh(in: context, from: client, incremental: !notice.opened && attempt == 0)
            }
            guard !Task.isCancelled, request == notices.incoming, store.garage?.key == key else { return }
            if store.refreshedAt != before, store.errorMessage == nil,
               notice.visibleEvent(in: store.events, currentReader: key) != nil {
                notices.finish(request, confirmedEvents: store.events)
                #if MUSE_INTEGRATION && PADDOCK_CLOUD_TEST && targetEnvironment(simulator)
                ArrivalClock.mark("LINK_CONFIRMED")
                #endif
                return
            }
            // An older replica may briefly lag the notification. Subsequent attempts
            // use the full index. The store still enforces server Retry-After dates.
            if attempt < 2 {
                do { try await Task.sleep(for: .milliseconds(attempt == 0 ? 500 : 1500)) }
                catch { return }
            }
        }
        notices.finish(request, confirmedEvents: nil)
        #if MUSE_INTEGRATION && PADDOCK_CLOUD_TEST && targetEnvironment(simulator)
        ArrivalClock.mark("LINK_PARKED")
        #endif
    }

    @MainActor private func load() async {
        if let endpoint { await store.refresh(in: context, from: HTTPFlowTracerClient(endpoint: endpoint)) }
        else { await store.loadSample(in: context, from: MockFlowTracerClient(anchor: .now)) }
    }
}
