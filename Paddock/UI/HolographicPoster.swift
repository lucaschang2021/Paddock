import CoreMotion
import SwiftUI
import SwiftData
import UIKit

/// Only visible attendance keepsakes subscribe to this motion stream.
@MainActor @Observable
final class PosterMotionSource {
    private(set) var light = PosterLight()
    @ObservationIgnored private var sensor: CMMotionManager?
    @ObservationIgnored private var visible: Set<UUID> = []
    @ObservationIgnored private var frequency = 0
    @ObservationIgnored private var origin: CMAttitude?
    @ObservationIgnored private var lastTime: TimeInterval?
    @ObservationIgnored private var filtered = PosterLight()
    @ObservationIgnored private var generation = 0
    @ObservationIgnored weak var windowAnchor: UIView?
    @ObservationIgnored private var axes = SlabAxes.upright

    private var screenAxes: SlabAxes {
        guard let scene = windowAnchor?.window?.windowScene else { return axes }
        switch scene.effectiveGeometry.interfaceOrientation {
        case .landscapeLeft: return .homeLeft
        case .landscapeRight: return .homeRight
        case .portraitUpsideDown: return .inverted
        case .portrait: return .upright
        default: return axes
        }
    }

    private func recenter() {
        origin = nil
        lastTime = nil
        filtered = PosterLight()
        if light != filtered { light = filtered }
    }

    func configure(frequency: Int) {
        self.frequency = frequency
        reconcile()
    }

    func show(_ id: UUID, _ isVisible: Bool) {
        if isVisible { visible.insert(id) } else { visible.remove(id) }
        reconcile()
    }

    private func reconcile() {
        guard frequency > 0, !visible.isEmpty else {
            if let manager = sensor, manager.isDeviceMotionActive {
                generation += 1
                manager.stopDeviceMotionUpdates()
            }
            recenter()
            return
        }
        #if DEBUG && targetEnvironment(simulator)
        let process = ProcessInfo.processInfo
        let poses: [String: SIMD3<Double>] = [
            "left": [-0.34, 0.12, 0], "right": [0.34, 0.12, 0],
            "tilt-left": [-0.14, 0, 0], "tilt-right": [0.14, 0, 0],
            "up": [0, -0.14, 0], "down": [0, 0.14, 0], "shake": [0, 0, 0.47]
        ]
        if process.arguments.contains("-ephemeral-edition") || process.arguments.contains("-ephemeral-radar"),
           let key = process.environment["PADDOCK_TEST_REFLECTION"], let pose = poses[key] {
            var sample = PosterLight()
            for _ in 0..<30 {
                sample.update(roll: pose.x, pitch: pose.y,
                              acceleration: SIMD3(0, 0, pose.z), elapsed: 1.0 / 30)
            }
            if light != sample { light = sample }
            return
        }
        #endif
        let manager = sensor ?? CMMotionManager()
        sensor = manager
        guard manager.isDeviceMotionAvailable else { return }
        manager.deviceMotionUpdateInterval = 1 / Double(frequency)
        guard !manager.isDeviceMotionActive else { return }
        generation += 1
        let session = generation
        manager.startDeviceMotionUpdates(to: .main) { [weak self] motion, _ in
            MainActor.assumeIsolated {
                guard let self, session == self.generation, let motion else { return }
                self.receive(motion)
            }
        }
    }

    private func receive(_ motion: CMDeviceMotion) {
        if let lastTime, motion.timestamp <= lastTime { return }
        let current = screenAxes
        if current != axes || lastTime.map({ motion.timestamp - $0 > 0.6 }) == true {
            axes = current
            recenter()
        }
        let attitude = motion.attitude
        if origin == nil { origin = attitude.copy() as? CMAttitude }
        guard let origin else { return }
        attitude.multiply(byInverseOf: origin)
        let a = motion.userAcceleration
        let interval = lastTime.map { motion.timestamp - $0 } ?? (1 / Double(frequency))
        lastTime = motion.timestamp
        let tilt = axes.screen(SIMD3(attitude.pitch, attitude.roll, 0))
        filtered.update(roll: tilt.y, pitch: tilt.x,
                        acceleration: axes.screen(SIMD3(a.x, a.y, a.z)), elapsed: interval)
        // Suppress sub-pixel sensor noise when the phone is resting.
        if abs(filtered.horizontal - light.horizontal) > 0.003 ||
            abs(filtered.vertical - light.vertical) > 0.003 ||
            abs(filtered.highlight - light.highlight) > 0.003 {
            light = filtered
        }
    }
}

/// Use the presenting window, not the first connected scene or the raw
/// physical orientation (which may be flat or locked).
private struct MotionWindowAnchor: UIViewRepresentable {
    let source: PosterMotionSource
    func makeUIView(context: Context) -> UIView { UIView(frame: .zero) }
    func updateUIView(_ view: UIView, context: Context) { source.windowAnchor = view }
}

extension EnvironmentValues {
    // Nil for the offline ImageRenderer, which has no device motion environment.
    @Entry var wallMotion: PosterMotionSource? = nil
}

struct PosterMotionScope: ViewModifier {
    @State private var source = PosterMotionSource()
    @Environment(\.scenePhase) private var phase
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var lowPower = ProcessInfo.processInfo.isLowPowerModeEnabled

    func body(content: Content) -> some View {
        let rate = phase == .active && !reduceMotion ? (lowPower ? 15 : 30) : 0
        content
            .environment(source)
            .environment(\.wallMotion, source)
            .background { MotionWindowAnchor(source: source).allowsHitTesting(false).accessibilityHidden(true) }
            .onChange(of: rate, initial: true) { _, newRate in source.configure(frequency: newRate) }
            .onAppear { source.configure(frequency: rate) }
            .onDisappear { source.configure(frequency: 0) }
            .onReceive(NotificationCenter.default.publisher(for: .NSProcessInfoPowerStateDidChange)) { _ in
                lowPower = ProcessInfo.processInfo.isLowPowerModeEnabled
            }
    }
}

extension DropEvent {
    func keepsakeDate(record: AttendanceRecord?) -> String {
        if let startDate { return startDate + (endDate.flatMap { $0 == startDate ? nil : " – " + $0 } ?? "") }
        let style = Date.FormatStyle(date: .abbreviated, time: .omitted,
                                     locale: AppLanguage.selected.locale, timeZone: timeZone)
        if let startsAt { return startsAt.formatted(style) }
        if let record { return AppLanguage.format("记录于 %@", record.attendedAt.formatted(style)) }
        return ""
    }
}

extension KeepsakePrint.Subject {
    var typeface: String {
        switch self {
        case .airflow, .track: "BarlowCondensed-BoldItalic"
        case .textile: "SpaceMono-Bold"
        case .espresso: "InstrumentSerif-Italic"
        case .tifosi, .letterpress: "ArchivoBlack-Regular"
        }
    }
}

/// Every entry point, including unregistered demo events, uses the same
/// reviewed local plates. Discovery posters are never embedded in a print.
struct KeepsakeCard: View {
    nonisolated static let aspect = 1.586
    let event: DropEvent
    let record: AttendanceRecord?
    var inspectionLight: SIMD3<Float>?

    var body: some View {
        let master = StudioPrint(event: event, record: record)
        Group {
            if let inspectionLight {
                StudioFace(print: master, light: inspectionLight, inspecting: true)
            } else if master.proof {
                StudioProof(edition: master)
            } else {
                StudioFace(print: master)
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel([event.displayTitle, event.displayLocation, event.keepsakeDate(record: record)]
            .filter { !$0.isEmpty }.joined(separator: "，"))
    }
}

/// Standalone Studio uses the reader's exact selected cache key. Never choose
/// the last modified garage or display data from the demo edition. The owner
/// can instead pass StudioGallery(garage:) to bypass source discovery entirely.
struct CurrentStudioSource: View {
    @AppStorage("paddock.reader.api-base") private var stored = ""
    @AppStorage("paddock.reader.sample") private var demo = false

    private var key: String? {
        let process = ProcessInfo.processInfo
        let radar = process.arguments.contains("-ephemeral-radar")
        guard !process.arguments.contains("-ephemeral-edition"), !demo || radar,
              process.environment["XCODE_RUNNING_FOR_PREVIEWS"] != "1" else { return nil }
        let configured = Bundle.main.object(forInfoDictionaryKey: "PaddockAPIBaseURL") as? String
        let base: String
        if radar { base = process.environment["PADDOCK_API_BASE_URL"] ?? "" }
        else if !stored.isEmpty { base = stored }
        else {
            base = process.environment["PADDOCK_API_BASE_URL"]
                ?? configured.flatMap { $0.isEmpty ? nil : $0 } ?? "https://paddock-api.vercel.app"
        }
        return try? RadarEndpoint(base).cacheKey
    }

    var body: some View {
        if let key { StudioGarageLookup(key: key).id(key) }
    }
}

private struct StudioGarageLookup: View {
    @Query private var matches: [Garage]

    init(key: String) {
        let activeKey = key
        _matches = Query(filter: #Predicate<Garage> { $0.key == activeKey })
    }

    var body: some View {
        if matches.count == 1, let garage = matches.first {
            PublishedProofShelf(garage: garage).id(garage.key)
        }
    }
}

/// Consumes only committed, per-endpoint SwiftData snapshots. The gallery
/// does not subscribe to push payloads, start network work or write attendance.
struct PublishedProofShelf: View {
    let garage: Garage
    @State private var items: [PublishedSlab] = []
    @State private var selection: PublishedSlab.ID?
    @State private var displayed: Data?

    private func refresh(_ data: Data) async {
        guard !Task.isCancelled, data != displayed else { return }
        let source = garage.key
        let fresh = await Task.detached(priority: .userInitiated) {
            (try? PublishedSlab.read(editionData: data, source: source)) ?? []
        }.value
        guard !Task.isCancelled, garage.key == source, garage.editionData == data else { return }
        displayed = data
        if let selection, !fresh.contains(where: { $0.id == selection }) { self.selection = nil }
        if items != fresh { items = fresh }
    }

    var body: some View {
        // A full-screen presentation may suspend this shelf. While it is up,
        // the reader owns reconciliation, including cancellation and delisting.
        let data = selection == nil ? garage.editionData : nil
        VStack(alignment: .leading, spacing: 10) {
            if !items.isEmpty {
                Text("在线活动").font(.title2.bold()).accessibilityAddTraits(.isHeader)
                ScrollView(.horizontal) {
                    LazyHStack(alignment: .top, spacing: 14) {
                        ForEach(items) { item in
                            PublishedProofButton(item: item, active: selection == nil) {
                                selection = item.id
                            }
                            .containerRelativeFrame(.horizontal) { width, _ in
                                min(500, items.count == 1 ? width : width * 0.89)
                            }
                        }
                    }.scrollTargetLayout()
                }
                .scrollTargetBehavior(.viewAligned)
                .scrollIndicators(.hidden)
                Text("设计样张").font(.title2.bold()).accessibilityAddTraits(.isHeader)
                    .padding(.top, 12)
            }
        }
        .task(id: data) {
            if let data { await refresh(data) }
        }
        .fullScreenCover(item: $selection) { id in
            PublishedProofReader(id: id, garage: garage, items: $items, refresh: refresh) { selection = nil }
                .modifier(PosterMotionScope())
        }
    }
}

private struct PublishedProofButton: View {
    let item: PublishedSlab
    let active: Bool
    let open: () -> Void

    var body: some View {
        let event = item.event
        let master = StudioPrint(preview: item)
        Button(action: open) {
            VStack(alignment: .leading, spacing: 6) {
                if active { StudioProof(edition: master) }
                else { StudioFace(print: master) }
                Text(verbatim: event.title).font(.headline).lineLimit(2)
                Text(verbatim: [event.statusText, event.occurrenceText].joined(separator: " · "))
                    .font(.caption).timingType().lineLimit(2).foregroundStyle(.secondary)
            }
        }
        .buttonStyle(.plain)
        .accessibilityLabel(Text(verbatim: [AppLanguage.text("设计样张"), event.title,
            event.statusText, event.occurrenceText].joined(separator: "，")))
        .accessibilityHint("打开独立卡片查看器")
        .accessibilityIdentifier("studio-live-" + event.id.uuidString.lowercased())
    }
}

private struct PublishedProofReader: View {
    let id: PublishedSlab.ID
    let garage: Garage
    @Binding var items: [PublishedSlab]
    let refresh: @MainActor (Data) async -> Void
    let close: () -> Void

    var body: some View {
        let data = garage.editionData
        if let item = items.first(where: { $0.id == id }) {
            let master = StudioPrint(preview: item)
            let label = [AppLanguage.text("设计样张"), item.event.title, item.event.displayLocation,
                         item.event.statusText, item.event.occurrenceText].joined(separator: "，")
            CardInspector(title: item.event.title, label: label, closeLabel: "返回 Card Studio", onClose: close) { light in
                StudioFace(print: master, light: light, inspecting: true)
            } reverse: { light in
                StudioReverse(edition: master, light: light)
            } actions: {
                Text("设计样张").font(.caption)
            }
            .task(id: data) { await refresh(data) }
        }
    }
}
