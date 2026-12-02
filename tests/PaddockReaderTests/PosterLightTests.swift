import XCTest
@testable import PaddockReader

final class PosterLightTests: XCTestCase {
    func testNeutralGripAndSensorNoiseStayQuiet() {
        var light = PosterLight()
        for _ in 0..<60 {
            light.update(roll: 0, pitch: 0, acceleration: SIMD3(0.01, -0.015, 0.013), elapsed: 1.0 / 30)
        }
        XCTAssertEqual(light, PosterLight())
    }

    func testTiltingEitherWayMovesTheReflectionAtBothSamplingRates() {
        func heldPose(roll: Double, frequency: Int) -> PosterLight {
            var light = PosterLight()
            for _ in 0..<frequency {
                light.update(roll: roll, pitch: -0.2, acceleration: .zero, elapsed: 1 / Double(frequency))
            }
            return light
        }
        let left = heldPose(roll: -0.4, frequency: 30)
        let right = heldPose(roll: 0.4, frequency: 30)
        let lowPower = heldPose(roll: 0.4, frequency: 15)
        XCTAssertLessThan(left.horizontal, -0.7)
        XCTAssertGreaterThan(right.horizontal, 0.7)
        XCTAssertLessThan(right.vertical, -0.4)
        XCTAssertGreaterThan(right.highlight, 0.7)
        XCTAssertEqual(right.horizontal, lowPower.horizontal, accuracy: 0.001)
        XCTAssertEqual(right.highlight, lowPower.highlight, accuracy: 0.005)
    }

    func testBriefShakeWithoutTiltingFlaresThenSettles() {
        var light = PosterLight()
        for _ in 0..<5 {
            light.update(roll: 0, pitch: 0, acceleration: SIMD3(0, 0, 0.8), elapsed: 1.0 / 30)
        }
        XCTAssertEqual(light.horizontal, 0)
        XCTAssertGreaterThan(light.highlight, 0.65)
        let peak = light.highlight
        light.update(roll: 0, pitch: 0, acceleration: .zero, elapsed: 1.0 / 30)
        XCTAssertLessThan(light.highlight, peak)
        XCTAssertGreaterThan(light.highlight, peak * 0.85)
        for _ in 0..<60 {
            light.update(roll: 0, pitch: 0, acceleration: .zero, elapsed: 1.0 / 30)
        }
        XCTAssertLessThan(light.highlight, 0.01)
    }
}
