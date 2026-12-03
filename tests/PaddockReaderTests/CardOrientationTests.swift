import simd
import XCTest
@testable import PaddockReader

final class CardOrientationTests: XCTestCase {
    func testHorizontalAndVerticalFullTurnsHaveNoStops() {
        for horizontal in [true, false] {
            var pose = CardOrientation()
            for expected in ["卡边", "背面", "卡边", "正面"] {
                pose.drag(dx: horizontal ? 36 : 0, dy: horizontal ? 0 : 36, width: 100)
                XCTAssertEqual(pose.sideName, expected)
            }
            XCTAssertLessThan(simd_length(pose.normal - SIMD3(0, 0, 1)), 1e-12)
        }
    }

    func testObliqueTurnsAndTwistsKeepOrientationAndChangeLight() {
        var pose = CardOrientation()
        let normalLight = pose.illumination(from: PosterLight(), back: false)
        pose.drag(dx: 21, dy: 13, width: 100)
        let oblique = pose.normal
        XCTAssertGreaterThan(abs(oblique.x), 0.1)
        XCTAssertGreaterThan(abs(oblique.y), 0.1)
        XCTAssertNotEqual(normalLight, pose.illumination(from: PosterLight(), back: false))
        pose.turn(angle: .pi / 2, axis: SIMD3(0, 0, 1))
        XCTAssertEqual(pose.normal.z, oblique.z, accuracy: 1e-12)
        XCTAssertEqual(pose.normal.x, -oblique.y, accuracy: 1e-12)
        pose.turn(angle: -.pi / 2, axis: SIMD3(0, 0, 1))
        pose.drag(dx: -21, dy: -13, width: 100)
        XCTAssertLessThan(simd_length(pose.normal - SIMD3(0, 0, 1)), 1e-12)
    }
}
