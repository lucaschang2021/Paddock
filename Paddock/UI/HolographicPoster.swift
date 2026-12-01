import CoreMotion
import SwiftUI

/// The print remains readable at neutral tilt. Only the active inspector starts a sensor.
struct HolographicPoster: View {
    let event: DropEvent
    var interactive = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase
    @State private var tilt = CGSize.zero
    @State private var manualLight = 0.0
    @State private var usingSensor = false
    @State private var visible = false
    @State private var lowPower = ProcessInfo.processInfo.isLowPowerModeEnabled

    private var shouldSample: Bool {
        interactive && visible && !reduceMotion && !lowPower && scenePhase == .active
    }

    var body: some View {
        let x = reduceMotion ? 0 : usingSensor ? Double(tilt.width) : manualLight
        let y = reduceMotion ? 0 : Double(tilt.height)
        VStack(alignment: .leading, spacing: 10) {
            CoverArt(event: event, feature: true, parallax: CGSize(width: x * 2, height: y * 2))
                .overlay {
                    LinearGradient(
                        stops: [.init(color: .clear, location: 0),
                                .init(color: .cyan.opacity(0.08), location: 0.43),
                                .init(color: .white.opacity(0.22), location: 0.49),
                                .init(color: .purple.opacity(0.09), location: 0.54),
                                .init(color: .clear, location: 1)],
                        startPoint: UnitPoint(x: -0.4 + x * 0.55, y: 0.05 + y * 0.2),
                        endPoint: UnitPoint(x: 1.25 + x * 0.55, y: 0.85 + y * 0.2)
                    )
                    .blendMode(.screen)
                    .clipShape(.rect(cornerRadius: 14))
                    .allowsHitTesting(false)
                }
                .rotation3DEffect(.degrees(y * 3), axis: (x: 1, y: 0, z: 0))
                .rotation3DEffect(.degrees(x * 4), axis: (x: 0, y: 1, z: 0))
                .accessibilityHidden(true)
            if interactive && !reduceMotion && !usingSensor {
                HStack {
                    Text("海报光照").font(.caption)
                    Slider(value: $manualLight, in: -1...1, step: 0.05)
                        .accessibilityLabel("海报光照角度")
                        .accessibilityIdentifier("poster-light")
                }
            }
        }
        .onScrollVisibilityChange(threshold: 0.12) { visible = $0 }
        .onReceive(NotificationCenter.default.publisher(for: .NSProcessInfoPowerStateDidChange)) { _ in
            lowPower = ProcessInfo.processInfo.isLowPowerModeEnabled
        }
        .task(id: shouldSample) {
            guard shouldSample else { return }
            let manager = CMMotionManager()
            guard manager.isDeviceMotionAvailable,
                  !ProcessInfo.processInfo.arguments.contains("-manual-poster-light") else { return }
            manager.deviceMotionUpdateInterval = 1.0 / 30
            manager.startDeviceMotionUpdates()
            defer {
                manager.stopDeviceMotionUpdates()
                usingSensor = false
                tilt = .zero
            }
            var origin: CMAcceleration?
            var missedSamples = 0
            while !Task.isCancelled {
                if let gravity = manager.deviceMotion?.gravity {
                    missedSamples = 0
                    let reference = origin ?? gravity
                    origin = reference
                    let x = min(1, max(-1, (gravity.x - reference.x) * 2.2))
                    let y = min(1, max(-1, (gravity.y - reference.y) * 2.2))
                    tilt = CGSize(width: x, height: y)
                    usingSensor = true
                } else {
                    missedSamples += 1
                    if missedSamples >= 30 { break }
                }
                do { try await Task.sleep(for: .milliseconds(33)) }
                catch { break }
            }
        }
    }
}
