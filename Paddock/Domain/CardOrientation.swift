import Foundation
import simd

/// Card-local x points right, y down the face and z out of its printed surface.
struct CardOrientation {
    var rotation = simd_quatd(angle: 0, axis: SIMD3(0, 1, 0))

    var normal: SIMD3<Double> { rotation.act(SIMD3(0, 0, 1)) }
    var sideName: String {
        if abs(normal.z) < 0.1 { return "卡边" }
        return normal.z > 0 ? "正面" : "背面"
    }

    mutating func drag(dx: Double, dy: Double, width: Double) {
        let distance = hypot(dx, dy)
        guard distance > 0, width > 0 else { return }
        let axis = SIMD3(-dy / distance, dx / distance, 0)
        turn(angle: distance / (width * 0.72) * .pi, axis: axis)
    }

    mutating func turn(angle: Double, axis: SIMD3<Double>) {
        rotation = simd_normalize(simd_quatd(angle: angle, axis: axis) * rotation)
    }

    func illumination(from sensor: PosterLight, back: Bool) -> SIMD3<Float> {
        let local = rotation.inverse.act(SIMD3(sensor.horizontal, sensor.vertical, 1))
        let faceX = back ? -local.x : local.x
        return SIMD3(Float(min(1, max(-1, faceX))), Float(min(1, max(-1, local.y))),
                     Float(min(1, max(sensor.highlight, hypot(local.x, local.y)))))
    }
}
