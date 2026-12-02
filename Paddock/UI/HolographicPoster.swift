import CoreMotion
import SwiftUI

/// One motion stream follows the visible artwork across the navigation stack.
@MainActor @Observable
final class PosterMotionSource {
    private(set) var light = PosterLight()
    @ObservationIgnored private lazy var manager = CMMotionManager()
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
            if manager.isDeviceMotionActive {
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

struct HolographicPoster: View {
    let event: DropEvent
    var shadesTitle = false
    var tracksScroll = true
    @Environment(PosterMotionSource.self) private var source
    @State private var id = UUID()
    @State private var inViewport = false

    var body: some View {
        GeometryReader { geometry in
            let size = geometry.size
            let light = (!tracksScroll || inViewport) ? source.light : PosterLight()
            let travel = min(1.8, min(size.width, size.height) * 0.008)
            let x = light.horizontal * travel
            let y = light.vertical * travel
            EventArtwork(event: event)
                .frame(width: size.width + 2 * abs(x), height: size.height + 2 * abs(y))
                .offset(x: x, y: y)
                .frame(width: size.width, height: size.height)
                .clipped()
                .overlay {
                    if shadesTitle {
                        LinearGradient(colors: [.clear, .black.opacity(0.08), .black.opacity(0.82)],
                                       startPoint: .top, endPoint: .bottom)
                    }
                }
                .overlay {
                    Rectangle().fill(.white)
                        .colorEffect(ShaderLibrary.posterFoil(.float2(size),
                            .float3(Float(light.horizontal), Float(light.vertical), Float(light.highlight))))
                        .allowsHitTesting(false)
                        .accessibilityHidden(true)
                }
        }
        .onScrollVisibilityChange(threshold: 0.02) { visible in
            guard tracksScroll else { return }
            inViewport = visible
            source.show(id, visible)
        }
        .onAppear { if !tracksScroll { source.show(id, true) } }
        .onDisappear { inViewport = false; source.show(id, false) }
    }
}
