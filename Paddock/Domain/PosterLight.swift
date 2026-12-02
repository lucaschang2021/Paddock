import Foundation

/// Optical response to a relative attitude (radians) and gravity-free acceleration (g).
struct PosterLight: Equatable {
    private(set) var horizontal = 0.0
    private(set) var vertical = 0.0
    private(set) var highlight = 0.0

    mutating func update(roll: Double, pitch: Double, acceleration: SIMD3<Double>, elapsed: Double) {
        let dt = min(max(elapsed, 0), 0.1)
        let follow = 1 - exp(-dt / 0.095)
        let magnitude = sqrt(acceleration.x * acceleration.x + acceleration.y * acceleration.y + acceleration.z * acceleration.z)
        // A small dead zone keeps a phone at rest from flickering.
        let impact = min(1, max(0, magnitude - 0.045) * 1.7)
        let targetX = tanh(roll * 2.6 + acceleration.x * impact * 0.65)
        let targetY = tanh(pitch * 2.6 - acceleration.y * impact * 0.65)
        horizontal += (targetX - horizontal) * follow
        vertical += (targetY - vertical) * follow
        let intensity = min(1, hypot(horizontal, vertical) * 0.95 + impact)
        let response = 1 - exp(-dt / (intensity > highlight ? 0.12 : 0.4))
        highlight += (intensity - highlight) * response
    }
}
