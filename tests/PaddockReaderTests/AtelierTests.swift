import Foundation
import XCTest
#if canImport(CryptoKit)
import CryptoKit
#endif
@testable import PaddockReader

final class AtelierTests: XCTestCase {
    private var resources: URL {
        URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Paddock/Resources")
    }

    func testTeamPaintsPreserveEditionAndRestoreFromOrdinarySettings() throws {
        let cars = try CarStudy.decode(Data(contentsOf: resources.appendingPathComponent("Atelier.json")))
        XCTAssertEqual(Set(cars.flatMap(\.swatches)).count, 66)
        XCTAssertEqual(Set(cars.flatMap(\.mixes).map(\.name)).count, 33)
        XCTAssertEqual(Set(cars.flatMap(\.mixes).map(\.recipe)), Set(CarStudy.finishes.indices))
        for car in cars {
            XCTAssertNil(car.mix(for: car.factory()))
            XCTAssertEqual(Set(car.mixes.map(\.recipe)).count, 3)
            for mix in car.mixes {
                for special in [false, true] {
                    let input = mix.paint(special: special)
                    XCTAssertEqual(input.special, special)
                    XCTAssertEqual(input.color, mix.color)
                    XCTAssertEqual(input.gloss, Double(mix.gloss) / 100, accuracy: 0.0001)
                    let saved = try JSONEncoder().encode(input)
                    var decoded = try JSONDecoder().decode(PaintChoice.self, from: saved)
                    XCTAssertEqual(car.mix(for: decoded), mix)
                    decoded.gloss -= 0.02
                    XCTAssertNil(car.mix(for: decoded))
                }
            }
        }
    }

    func testElevenDistinctBodiesAndArtwork() throws {
        let catalogue = try Data(contentsOf: resources.appendingPathComponent("Atelier.json"))
        let studies = try CarStudy.decode(catalogue)
        let ids = ["mercedes", "ferrari", "mclaren", "redbull", "aston_martin", "alpine",
                   "williams", "rb", "haas", "audi", "cadillac"]
        XCTAssertEqual(studies.map(\.id), ids)
        XCTAssertEqual(Set(studies.map(\.signature)).count, ids.count)
        XCTAssertEqual(Set(studies.map(\.closeup)).count, ids.count)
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

    func testLightingBelongsToThisMeshAndChangesWithTheAssembly() throws {
        let mesh = try Data(contentsOf: resources.appendingPathComponent("Atelier.mesh"), options: .mappedIfSafe)
        let blocks = try MeshBlock.directory(in: mesh, models: 11)
        let lights = try Data(contentsOf: resources.appendingPathComponent("Atelier.light"), options: .mappedIfSafe)
        let ranges = try MeshBlock.lightRanges(in: lights, mesh: mesh, blocks: blocks)
        XCTAssertEqual(ranges.count, 11)
        #if canImport(CryptoKit)
        XCTAssertEqual(lights.subdata(in: 16..<48), Data(SHA256.hash(data: mesh)))
        var stale = lights
        stale[16] ^= 1
        XCTAssertThrowsError(try MeshBlock.lightRanges(in: stale, mesh: mesh, blocks: blocks))
        #endif
        var shared = Set<Data>()
        for (team, range) in ranges.enumerated() {
            let end = range.lowerBound + 4 * blocks[0].vertexCount
            XCTAssertEqual(range.upperBound - end, blocks[team+1].vertexCount * 4)
            XCTAssertEqual(lights.subdata(in: (end-16)..<end), Data(count: 16))
            XCTAssertTrue(shared.insert(lights.subdata(in: range.lowerBound..<end)).inserted)
        }
        XCTAssertThrowsError(try MeshBlock.lightRanges(in: lights.dropLast(), mesh: mesh, blocks: blocks))
        XCTAssertThrowsError(try MeshBlock.lightRanges(in: lights, mesh: Data(count: 1), blocks: blocks))
    }

    func testReflectionFieldsUseTheCorrectAssemblyAndAxes() throws {
        let data = try Data(contentsOf: resources.appendingPathComponent("Atelier.field"), options: .mappedIfSafe)
        let lights = try Data(contentsOf: resources.appendingPathComponent("Atelier.light"), options: .mappedIfSafe)
        let ranges = try AssemblyField.reflection.ranges(in: data, lighting: lights, models: 11)
        XCTAssertEqual(ranges.count, 11)
        var unique = Set<Data>()
        for range in ranges {
            XCTAssertTrue(unique.insert(data.subdata(in: range)).inserted)
            func sample(_ x: Int, _ y: Int, _ z: Int) -> UInt8 {
                data[range.lowerBound + x + 224 * (y + 48 * z)]
            }
            // Four points within tyre walls, one clear of the vehicle.
            for (x, z) in [(46, 75), (45, 13), (181, 74), (181, 13)] {
                XCTAssertLessThan(sample(x, 26, z), 63)
            }
            XCTAssertEqual(sample(132, 45, 83), 255)
        }
        for index in [0, 8, 16, 20] {
            var invalid = data
            invalid[index] ^= 1
            XCTAssertThrowsError(try AssemblyField.reflection.ranges(in: invalid, lighting: lights, models: 11))
        }
        XCTAssertThrowsError(try AssemblyField.reflection.ranges(in: data.dropLast(), lighting: lights, models: 11))
        XCTAssertThrowsError(try AssemblyField.reflection.ranges(in: data, lighting: Data(), models: 11))
        XCTAssertThrowsError(try AssemblyField.reflection.ranges(in: data, lighting: lights, models: 10))
    }

    func testWetLampVisibilityTracksBothSidesOfEachAssembly() throws {
        let data = try Data(contentsOf: resources.appendingPathComponent("Atelier.wet"), options: .mappedIfSafe)
        let lights = try Data(contentsOf: resources.appendingPathComponent("Atelier.light"), options: .mappedIfSafe)
        let field = AssemblyField.wet
        let ranges = try field.ranges(in: data, lighting: lights, models: 11)
        XCTAssertEqual(ranges.count, 11)
        var unique = Set<Data>()
        for range in ranges {
            XCTAssertTrue(unique.insert(data.subdata(in: range)).inserted)
            func sample(_ x: Int, _ z: Int, _ slice: Int, _ channel: Int) -> UInt8 {
                data[range.lowerBound + channel + 4 * (x + 256 * (z + 320 * slice))]
            }
            for channel in 0..<4 {
                for layer in 0..<6 {
                    // Both front contact patches are opaque to the whole bank.
                    XCTAssertEqual(sample(201, 253, layer, channel), 0)
                    XCTAssertEqual(sample(201, 66, layer, channel), 0)
                }
                // The body blocks the far strip. The near strip remains clear.
                XCTAssertEqual(sample(240, 309, 2, channel), 255)
                XCTAssertEqual(sample(240, 309, 5, channel), 0)
                XCTAssertEqual(sample(240, 10, 5, channel), 255)
                XCTAssertEqual(sample(240, 10, 2, channel), 0)
            }
        }
        for index in [0, 4, 8, 12, 16, 20, 51] {
            var invalid = data
            invalid[index] ^= 1
            XCTAssertThrowsError(try field.ranges(in: invalid, lighting: lights, models: 11))
        }
        XCTAssertThrowsError(try field.ranges(in: data.dropLast(), lighting: lights, models: 11))
        XCTAssertThrowsError(try field.ranges(in: data, lighting: Data(), models: 11))
        XCTAssertThrowsError(try field.ranges(in: data, lighting: lights, models: 10))
    }

    func testStudioLightingAndFactoryPaintGallery() throws {
        let look = try Data(contentsOf: resources.appendingPathComponent("Atelier.look"))
        guard look.count == 32 * 32 * 32 * 4 else { return XCTFail("Incorrect AgX table size") }
        let neutral = (0..<32).map { look[$0 * 1057 * 4 + 1] }
        XCTAssertEqual(neutral, neutral.sorted())
        XCTAssertEqual(neutral.first, 0)
        XCTAssertEqual(neutral.last, 255)
        XCTAssertGreaterThan(look[4 * 16], look[4 * 16 + 2])
        XCTAssertGreaterThan(look[4 * 16 * 1024 + 2], look[4 * 16 * 1024])
        let ibl = try Data(contentsOf: resources.appendingPathComponent("Atelier.ibl"))
        var byteCount = 0
        for level in 0..<8 {
            byteCount += (1024 >> level) * (512 >> level) * 4
        }
        XCTAssertEqual(ibl.count, byteCount)
        let studies = try CarStudy.decode(Data(contentsOf: resources.appendingPathComponent("Atelier.json")))
        let shadows = try Data(contentsOf: resources.appendingPathComponent("Atelier.shade"))
        let tile = 512 * 256
        guard shadows.count == tile * studies.count else { return XCTFail("Missing light field") }
        var fields = Set<Data>()
        for row in studies.indices {
            let light = shadows.subdata(in: row * tile ..< (row + 1) * tile)
            XCTAssertTrue(fields.insert(light).inserted)
            XCTAssertEqual(light.first, 0)
            XCTAssertGreaterThan(light.max() ?? 0, 238)
        }
        let directory = resources.appendingPathComponent("AtelierStills")
        var images = Set<Data>()
        for car in studies {
            for angle in ["hero", "front", "cockpit", "feature", "mix1", "mix2", "mix3"] {
                let stem = car.code.replacingOccurrences(of: " ", with: "-")
                let filename = "\(stem)-\(angle).jpg"
                let jpeg = try Data(contentsOf: directory.appendingPathComponent(filename), options: .mappedIfSafe)
                XCTAssertTrue(jpeg.starts(with: [0xff, 0xd8, 0xff]), filename)
                XCTAssertEqual(Array(jpeg.suffix(2)), [0xff, 0xd9], filename)
                XCTAssertTrue(images.insert(jpeg).inserted, "Duplicate render for \(filename)")
            }
        }
        XCTAssertEqual(images.count, 77)
        let film = try Data(contentsOf: directory.appendingPathComponent("W17-motion.mp4"),
                            options: .mappedIfSafe)
        XCTAssertGreaterThan(film.count, 100_000)
        XCTAssertEqual(String(decoding: film.dropFirst(4).prefix(4), as: UTF8.self), "ftyp")
        XCTAssertNotNil(film.range(of: Data("avc1".utf8)))
        XCTAssertEqual(CarStudy.finishSamples.count, CarStudy.finishes.count)
        for sample in CarStudy.finishSamples {
            let url = directory.appendingPathComponent("Finish-\(sample).jpg")
            let jpeg = try Data(contentsOf: url, options: .mappedIfSafe)
            XCTAssertTrue(jpeg.starts(with: [0xff, 0xd8, 0xff]))
            XCTAssertEqual(Array(jpeg.suffix(2)), [0xff, 0xd9])
            XCTAssertTrue(images.insert(jpeg).inserted, "Duplicate finish \(sample)")
        }
        for set in ["front-stage.jpg", "hero-stage.jpg"] {
            let jpeg = try Data(contentsOf: directory.appendingPathComponent(set))
            XCTAssertTrue(jpeg.starts(with: [0xff, 0xd8, 0xff]))
            XCTAssertTrue(images.insert(jpeg).inserted, "Sets must be empty")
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
