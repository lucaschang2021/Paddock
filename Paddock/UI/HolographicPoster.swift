import CoreMotion
import SwiftUI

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

struct PosterMotionScope: ViewModifier {
    @State private var source = PosterMotionSource()
    @Environment(\.scenePhase) private var phase
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var lowPower = ProcessInfo.processInfo.isLowPowerModeEnabled

    func body(content: Content) -> some View {
        let rate = phase == .active && !reduceMotion ? (lowPower ? 15 : 30) : 0
        content
            .environment(source)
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
                                     locale: Locale(identifier: "zh_CN"), timeZone: timeZone)
        if let startsAt { return startsAt.formatted(style) }
        if let record { return "记录于 " + record.attendedAt.formatted(style) }
        return ""
    }
}

private extension EventCategory {
    var stamp: (symbol: String, cut: Float) {
        switch self {
        case .watchParty: ("flag.checkered", 1)
        case .raceWeekend: ("flag.2.crossed.fill", 1)
        case .merchDrop: ("tshirt.fill", 2)
        case .popup: ("ticket.fill", 0)
        case .other: ("sparkle", 0)
        }
    }
}

/// A souvenir face shares its photographic artwork, ink and editorial title with the event.
struct KeepsakeCard: View {
    let event: DropEvent
    let record: AttendanceRecord?
    @Environment(\.dynamicTypeSize) private var type

    var body: some View {
        let accent = Color(paddockHex: event.accentHex)
        let heading = record == nil ? "示例纪念卡" : "参与纪念卡"
        let date = event.keepsakeDate(record: record)
        ZStack(alignment: .bottomLeading) {
            Color.clear.aspectRatio(type.isAccessibilitySize ? 1.0 : 1.55, contentMode: .fit)
            VStack(alignment: .leading, spacing: 5) {
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    Image(systemName: event.category.stamp.symbol)
                    Text(heading)
                    Spacer()
                    Text(event.edition.isEmpty ? event.category.title : event.edition)
                        .lineLimit(1)
                }
                .font(.caption.weight(.bold))
                Spacer(minLength: 26)
                Text(verbatim: event.coverTitle.isEmpty ? event.title : event.coverTitle)
                    .font(.largeTitle.weight(.black)).fontWidth(.condensed)
                    .lineLimit(3).minimumScaleFactor(0.75)
                    .frame(maxWidth: .infinity, alignment: .leading)
                Rectangle().fill(accent).frame(height: 2).accessibilityHidden(true)
                ViewThatFits(in: .horizontal) {
                    HStack {
                        Text(event.location).fixedSize()
                        Spacer(minLength: 8)
                        Text(date).timingType().fixedSize()
                    }
                    VStack(alignment: .leading, spacing: 2) {
                        if !event.location.isEmpty { Text(event.location) }
                        if !date.isEmpty { Text(date).timingType() }
                    }
                }
                .font(.caption.weight(.semibold))
            }
            .padding(18)
        }
        .foregroundStyle(.white)
        .background { KeepsakeArtwork(event: event) }
        .clipShape(.rect(cornerRadius: 14))
        .accessibilityElement(children: .combine)
    }
}

private struct KeepsakeArtwork: View {
    let event: DropEvent
    @Environment(PosterMotionSource.self) private var source
    @State private var id = UUID()
    @State private var inViewport = false

    var body: some View {
        GeometryReader { geometry in
            let size = geometry.size
            let light = inViewport ? source.light : PosterLight()
            let travel = min(1.8, min(size.width, size.height) * 0.008)
            let x = light.horizontal * travel
            let y = light.vertical * travel
            ZStack(alignment: .trailing) {
                EventArtwork(event: event)
                if !event.isSample && event.remotePosterURL == nil {
                    Image(systemName: event.category.stamp.symbol)
                        .font(.system(size: size.width * 0.31, weight: .black))
                        .foregroundStyle(Color(paddockHex: event.accentHex).mix(with: .white, by: 0.35))
                        .opacity(0.45).rotationEffect(.degrees(-12)).padding(.trailing, size.width * 0.08)
                }
            }
                .frame(width: size.width + 2 * abs(x), height: size.height + 2 * abs(y))
                .offset(x: x, y: y)
                .frame(width: size.width, height: size.height)
                .clipped()
                .overlay {
                    LinearGradient(stops: [.init(color: .black.opacity(0.52), location: 0),
                                           .init(color: .black.opacity(0.15), location: 0.36),
                                           .init(color: .black.opacity(0.83), location: 1)],
                                   startPoint: .top, endPoint: .bottom)
                }
                .overlay {
                    Rectangle().fill(.white)
                        .colorEffect(ShaderLibrary.posterFoil(.float2(size),
                            .float3(Float(light.horizontal), Float(light.vertical), Float(light.highlight)),
                            .color(Color(paddockHex: event.accentHex)), .float(event.category.stamp.cut)))
                        .allowsHitTesting(false)
                        .accessibilityHidden(true)
                }
        }
        .onScrollVisibilityChange(threshold: 0.02) { visible in
            inViewport = visible
            source.show(id, visible)
        }
        .onDisappear { inViewport = false; source.show(id, false) }
    }
}
