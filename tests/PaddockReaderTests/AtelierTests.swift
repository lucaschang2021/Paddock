import Foundation
import XCTest
@testable import PaddockReader

final class AtelierTests: XCTestCase {
    private var resources: URL {
        URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Paddock/Resources")
    }

    func testElevenDistinctBodiesAndArtwork() throws {
        let catalogue = try Data(contentsOf: resources.appendingPathComponent("Atelier.json"))
        let studies = try CarStudy.decode(catalogue)
        let ids = ["mercedes", "ferrari", "mclaren", "redbull", "aston_martin", "alpine",
                   "williams", "rb", "haas", "audi", "cadillac"]
        XCTAssertEqual(studies.map(\.id), ids)
        XCTAssertEqual(Set(studies.map(\.signature)).count, ids.count)
        XCTAssertEqual(Set(studies.map(\.special)).count, ids.count)
        XCTAssertEqual(Set(studies.map(\.finish)), Set(CarStudy.finishes.indices))
        let mesh = try Data(contentsOf: resources.appendingPathComponent("Atelier.mesh"), options: .mappedIfSafe)
        let blocks = try MeshBlock.directory(in: mesh, models: studies.count)
        XCTAssertEqual(blocks.count, ids.count + 1)
        var bodies: Set<Data> = []
        for (index, block) in blocks.enumerated() {
            XCTAssertTrue(block.validIndices(in: mesh))
            XCTAssertGreaterThan(block.indexCount / 3, 70_000)
            if index > 0 {
                let body = mesh.subdata(in: block.offset..<(block.offset + block.indexOffset))
                XCTAssertTrue(bodies.insert(body).inserted, "Duplicate geometry for \(ids[index-1])")
            }
        }
    }

    func testInvalidDirectoryAndIndicesFailSafely() throws {
        let mesh = try Data(contentsOf: resources.appendingPathComponent("Atelier.mesh"))
        XCTAssertThrowsError(try MeshBlock.directory(in: Data(), models: 11))
        XCTAssertThrowsError(try MeshBlock.directory(in: mesh, models: 1))
        XCTAssertThrowsError(try MeshBlock.directory(in: mesh.dropLast(4), models: 11))
        var invalid = mesh
        invalid[16] ^= 0x10
        XCTAssertThrowsError(try MeshBlock.directory(in: invalid, models: 11))
        let directory = try MeshBlock.directory(in: mesh, models: 11)
        for block in directory.prefix(2) {
            invalid = mesh
            let i = block.offset + block.indexOffset
            for j in 0..<block.indexSize { invalid[i+j] = .max }
            XCTAssertFalse(block.validIndices(in: invalid))
        }
    }

    func testLegacySilverAndPerTeamSelections() throws {
        let catalogue = try Data(contentsOf: resources.appendingPathComponent("Atelier.json"))
        let grid = try CarStudy.decode(catalogue)
        let old = Data(#"{"mercedes":{"special":false,"color":"cf2033","gloss":0.45}}"#.utf8)
        var paints = try JSONDecoder().decode([String: PaintChoice].self, from: old)
        XCTAssertEqual(paints["mercedes"]?.finish(for: grid[0]), 2)
        paints["ferrari"] = grid[1].factory()
        paints["ferrari"]?.recipe = 5
        let stored = try JSONEncoder().encode(paints)
        let values = try JSONDecoder().decode([String: PaintChoice].self, from: stored)
        XCTAssertEqual(values["mercedes"]?.color, "cf2033")
        XCTAssertEqual(values["mercedes"]?.special, false)
        XCTAssertEqual(values["mercedes"]?.gloss, 0.45)
        XCTAssertEqual(values["ferrari"]?.finish(for: grid[1]), 5)
        XCTAssertNil(values["ferrari"]?.color)
        XCTAssertEqual(grid[1].factory(special: false).gloss, 0.88)
    }
}
