import CoreMotion
import SwiftUI
import SwiftData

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
            origin = nil
            lastTime = nil
            filtered = PosterLight()
            if light != filtered { light = filtered }
            return
        }
        #if DEBUG && targetEnvironment(simulator)
        let process = ProcessInfo.processInfo
        if process.arguments.contains("-ephemeral-edition"),
           let pose = process.environment["PADDOCK_TEST_REFLECTION"], ["left", "right"].contains(pose) {
            var sample = PosterLight()
            for _ in 0..<30 {
                sample.update(roll: pose == "left" ? -0.34 : 0.34, pitch: 0.12,
                              acceleration: .zero, elapsed: 1.0 / 30)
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
        let attitude = motion.attitude
        if origin == nil { origin = attitude.copy() as? CMAttitude }
        guard let origin else { return }
        attitude.multiply(byInverseOf: origin)
        let a = motion.userAcceleration
        let interval = lastTime.map { motion.timestamp - $0 } ?? (1 / Double(frequency))
        lastTime = motion.timestamp
        filtered.update(roll: attitude.roll, pitch: attitude.pitch,
                        acceleration: SIMD3(a.x, a.y, a.z), elapsed: interval)
        // Suppress sub-pixel sensor noise when the phone is resting.
        if abs(filtered.horizontal - light.horizontal) > 0.003 ||
            abs(filtered.vertical - light.vertical) > 0.003 ||
            abs(filtered.highlight - light.highlight) > 0.003 {
            light = filtered
        }
    }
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

    var titleScale: CGFloat {
        switch self {
        case .espresso: 0.148
        case .textile: 0.088
        case .tifosi, .letterpress: 0.114
        case .airflow, .track: 0.145
        }
    }
}

/// A fixed-aspect printed object. Its event information is also available as Dynamic Type
/// in the inspector and as an explicit accessibility label on the wall.
struct KeepsakeCard: View {
    nonisolated static let aspect = 1.586
    let event: DropEvent
    let record: AttendanceRecord?
    var inspectionLight: SIMD3<Float>?
    @Environment(PosterMotionSource.self) private var source
    @State private var id = UUID()
    @State private var visible = false

    var body: some View {
        let plate = KeepsakePrint(event: event)
        let sensed = inspectionLight == nil && visible ? source.light : PosterLight()
        let light = inspectionLight ?? SIMD3(Float(sensed.horizontal), Float(sensed.vertical), Float(sensed.highlight))
        Color.clear.aspectRatio(Self.aspect, contentMode: .fit)
            .overlay {
                GeometryReader { geometry in
                    let w = geometry.size.width
                    ZStack(alignment: .bottomLeading) {
                        if record != nil || !event.isSample || plate.registeredCover {
                            StudioFace(print: StudioPrint(event: event, record: record),
                                       light: light, inspecting: inspectionLight != nil)
                        } else {
                        KeepsakeArtwork(event: event, plate: plate, light: light)
                        VStack(alignment: .leading, spacing: w * 0.012) {
                            HStack(alignment: .firstTextBaseline) {
                                Text("PADDOCK").tracking(w * 0.006)
                                    .font(.custom("SpaceMono-Bold", fixedSize: w * 0.031))
                                Spacer()
                                Text(record == nil ? "示例纪念卡" : "参与纪念卡")
                                    .font(.system(size: w * 0.033, weight: .medium))
                            }
                            Spacer(minLength: 0)
                            let title = event.coverTitle.isEmpty ? event.displayTitle : event.coverTitle
                            Text(verbatim: plate.subject == .espresso ? title : title.uppercased())
                                .font(.custom(plate.subject.typeface, fixedSize: w * plate.subject.titleScale))
                                .tracking(plate.subject == .textile ? w * 0.002 : -w * 0.003)
                                .lineSpacing(-w * 0.018).lineLimit(3).minimumScaleFactor(0.52)
                                .foregroundStyle(LinearGradient(
                                    colors: [.white, Color(white: 0.91), Color(red: 0.76, green: 0.80, blue: 0.81), .white],
                                    startPoint: UnitPoint(x: -0.12 + Double(light.x) * 0.35, y: 0),
                                    endPoint: UnitPoint(x: 1.04 + Double(light.x) * 0.35, y: 0.86)))
                            Text(verbatim: event.edition.isEmpty ? event.category.title : event.edition)
                                .font(.custom("SpaceMono-Bold", fixedSize: w * 0.028))
                                .tracking(w * 0.006).lineLimit(1).minimumScaleFactor(0.7)
                        }
                        .foregroundStyle(.white)
                        .padding(.horizontal, w * 0.055).padding(.vertical, w * 0.042)
                        }
                    }
                    .clipShape(.rect(cornerRadius: w * 0.042))
                }
            }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel([event.displayTitle, event.displayLocation, event.keepsakeDate(record: record)].filter { !$0.isEmpty }.joined(separator: "，"))
            .onScrollVisibilityChange(threshold: 0.02) { isVisible in
                guard inspectionLight == nil else { return }
                visible = isVisible
                source.show(id, isVisible)
            }
            .onDisappear { if inspectionLight == nil { visible = false; source.show(id, false) } }
    }
}

private struct KeepsakeArtwork: View {
    let event: DropEvent
    let plate: KeepsakePrint
    let light: SIMD3<Float>

    var body: some View {
        GeometryReader { geometry in
            let size = geometry.size
            let travel = min(1.8, min(size.width, size.height) * 0.008)
            let x = CGFloat(light.x) * travel
            let y = CGFloat(light.y) * travel
            EventArtwork(event: event, relief: KeepsakePrint.imprint(for: event))
                .frame(width: size.width, height: size.height)
                .clipped()
                .layerEffect(ShaderLibrary.posterFoil(
                    .float2(size), .float3(light.x, light.y, light.z),
                    .color(Color(paddockHex: event.accentHex)), .float(Float(plate.subject.rawValue)),
                    .float(plate.registeredCover ? 1 : 0), .float3(plate.variation.x, plate.variation.y, plate.variation.z)),
                    maxSampleOffset: CGSize(width: 1.25, height: 1.25))
                .scaleEffect(1 + max(abs(x), abs(y)) * 2 / max(1, min(size.width, size.height)))
                .offset(x: x, y: y)
                .frame(width: size.width, height: size.height)
                .clipped()
        }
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

    var body: some View {
        let data = garage.editionData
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
            let source = garage.key
            guard source != "reader" else { return }
            let fresh = await Task.detached(priority: .userInitiated) {
                (try? PublishedSlab.read(editionData: data, source: source)) ?? []
            }.value
            guard !Task.isCancelled, garage.key == source, garage.editionData == data else { return }
            if let selection, !fresh.contains(where: { $0.id == selection }) { self.selection = nil }
            if items != fresh { items = fresh }
        }
        .fullScreenCover(item: $selection) { id in
            PublishedProofReader(id: id, items: $items) { selection = nil }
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
    @Binding var items: [PublishedSlab]
    let close: () -> Void

    var body: some View {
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
        }
    }
}
