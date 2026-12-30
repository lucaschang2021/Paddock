import Foundation
import XCTest
#if canImport(ImageIO)
import ImageIO
#endif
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

    func testSeparateTrackPaintAndArtworkForEveryTeam() throws {
        let track = AtelierSeries.track
        let cars = try track.catalogue()
        let original = try Data(contentsOf: resources.appendingPathComponent("Atelier.json"))
        let studio = try CarStudy.decode(original)
        XCTAssertEqual(cars.map(\.id), studio.map(\.id))
        XCTAssertEqual(cars.map(\.code), studio.map(\.code))
        XCTAssertEqual(Set(cars.map(\.special)).count, 11)
        XCTAssertEqual(Set(cars.compactMap(\.plate)).count, 11)
        XCTAssertThrowsError(try CarStudy.decode(original, series: track))
        let catalogue = try Data(contentsOf: XCTUnwrap(track.archive("json")))
        XCTAssertEqual(try CarStudy.decode(catalogue).map(\.plate), cars.map(\.plate))
        XCTAssertThrowsError(try CarStudy.decode(catalogue, series: .studio))
        let swapped = String(decoding: catalogue, as: UTF8.self)
            .replacingOccurrences(of: "W17.png", with: "SF-26.png")
        XCTAssertThrowsError(try CarStudy.decode(Data(swapped.utf8), series: track))

        var paints: [String: PaintChoice] = [:]
        var plates = Set<Data>()
        for (car, concept) in zip(cars, studio) {
            let key = track.paintKey(for: car)
            let oldKey = AtelierSeries.studio.paintKey(for: concept)
            XCTAssertEqual(oldKey, car.id)
            XCTAssertNotEqual(key, oldKey)
            XCTAssertNotEqual(car.special, concept.special)
            XCTAssertTrue(car.factory().special)
            paints[oldKey] = AtelierSeries.studio.tinting(concept.factory(), color: concept.swatches[0])
            XCTAssertEqual(paints[oldKey]?.special, true)
            var paint = track.tinting(car.factory(), color: car.swatches[1])
            XCTAssertFalse(paint.special)
            XCTAssertEqual(paint.color, car.swatches[1])
            paint.gloss = 0.37
            paint.recipe = 3
            paints[key] = track.selecting(paint, special: true)
            XCTAssertTrue(try XCTUnwrap(paints[key]).special)
            XCTAssertNil(paints[key]?.color)
            XCTAssertEqual(paints[key]?.gloss, 0.37)
            XCTAssertEqual(paints[key]?.recipe, 3)

            let url = try XCTUnwrap(track.artwork(for: car))
            XCTAssertEqual(url.deletingLastPathComponent().lastPathComponent, "Track")
            XCTAssertEqual(url.lastPathComponent, car.stem + ".png")
            let png = try Data(contentsOf: url, options: .mappedIfSafe)
            XCTAssertTrue(png.starts(with: [137, 80, 78, 71, 13, 10, 26, 10]))
            // PNG IHDR: 4096 × 3072, 8-bit RGBA. Width selects the correct Metal shader path.
            XCTAssertEqual(Array(png.dropFirst(16).prefix(10)), [0, 0, 16, 0, 0, 0, 12, 0, 8, 6])
            XCTAssertTrue(plates.insert(png).inserted, car.id)
            XCTAssertNil(track.artwork(for: concept))
            XCTAssertNil(AtelierSeries.studio.artwork(for: car))
            XCTAssertNil(AtelierSeries.studio.still(for: car, view: "hero"))
            XCTAssertNil(AtelierSeries.studio.film(for: car, lightPass: true))
            XCTAssertNil(track.still(for: concept, view: "mix1"))
            XCTAssertNil(track.film(for: car, lightPass: false))
        }
        XCTAssertEqual(paints.count, 22)
        let data = try JSONEncoder().encode(paints)
        XCTAssertEqual(try JSONDecoder().decode([String: PaintChoice].self, from: data), paints)
    }

    func testTrackAlbumHasSevenCamerasAndThreePaintsPerCar() throws {
        let track = AtelierSeries.track
        let cars = try track.catalogue()
        let stills = resources.appendingPathComponent("Track/Stills")
        var images = Set<Data>()
        var passes = Set<Data>()
        XCTAssertEqual(track.angles, [.hero, .front, .cockpit, .feature, .side, .angle, .survey])
        XCTAssertEqual(AtelierSeries.studio.angles, [.hero, .front, .cockpit, .feature])
        let views = track.angles.map(\.rawValue) + ["mix1", "mix2", "mix3"]
        for car in cars {
            let prints = AtelierAlbum(series: track, car: car)
            XCTAssertEqual(prints.angles, track.angles, car.code)
            XCTAssertEqual(prints.mixes, [0, 1, 2], car.code)
            XCTAssertEqual(prints.images.count, 10, car.code)
            XCTAssertNil(track.still(for: car, view: "mix4"))
            XCTAssertNil(track.still(for: car, view: "motion"))
            var mixSizes = Set<[Int]>()
            for view in views {
                let name = car.stem + "-" + view + ".jpg"
                let photo = try XCTUnwrap(prints.images[view], name)
                XCTAssertTrue(photo.path.hasSuffix("/Track/Stills/" + name), name)
                let jpeg = try Data(contentsOf: photo, options: .mappedIfSafe)
                XCTAssertTrue(jpeg.starts(with: [0xff, 0xd8, 0xff]), name)
                XCTAssertEqual(Array(jpeg.suffix(2)), [0xff, 0xd9], name)
                #if canImport(CryptoKit)
                XCTAssertTrue(images.insert(Data(SHA256.hash(data: jpeg))).inserted, "Duplicate render \(name)")
                #else
                XCTAssertTrue(images.insert(jpeg).inserted, "Duplicate render \(name)")
                #endif
                #if canImport(ImageIO)
                let source = try XCTUnwrap(CGImageSourceCreateWithURL(photo as CFURL, nil), name)
                let metadata = try XCTUnwrap(CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [String: Any], name)
                let width = try XCTUnwrap(metadata[kCGImagePropertyPixelWidth as String] as? Int, name)
                let height = try XCTUnwrap(metadata[kCGImagePropertyPixelHeight as String] as? Int, name)
                XCTAssertGreaterThan(min(width, height), 0, name)
                if view == "angle" {
                    XCTAssertLessThanOrEqual(abs(9 * width - 16 * height), 16, name)
                } else if view == "survey" {
                    // Preserve the original 16:9 or roughly 3:2 framing.
                    XCTAssertEqual(width, 1920, name)
                    XCTAssertTrue(height == 1080 || abs(height - 1280) <= 1, "\(name) height \(height)")
                }
                if view.hasPrefix("mix") { mixSizes.insert([width, height]) }
                #endif
            }
            #if canImport(ImageIO)
            XCTAssertEqual(mixSizes.count, 1, "Shared paint lens for \(car.code)")
            #endif
            let name = car.stem + "-light.mp4"
            let film = track.film(for: car, lightPass: true)
            XCTAssertEqual(film != nil, FileManager.default.fileExists(atPath: stills.appendingPathComponent(name).path), name)
            if let film {
                XCTAssertTrue(film.path.hasSuffix("/Track/Stills/" + name))
                let clip = try Data(contentsOf: film, options: .mappedIfSafe)
                XCTAssertEqual(String(decoding: clip.dropFirst(4).prefix(4), as: UTF8.self), "ftyp", name)
                #if canImport(CryptoKit)
                XCTAssertTrue(passes.insert(Data(SHA256.hash(data: clip))).inserted, name)
                #else
                XCTAssertTrue(passes.insert(clip).inserted, name)
                #endif
            }
        }
        XCTAssertEqual(images.count, 110)
    }

    func testAlbumOpensAtTheActualPaintAndCameraWithoutBorrowingAnotherSeries() throws {
        let track = AtelierSeries.track
        let raceCars = try track.catalogue()
        let studioCars = try CarStudy.decode(Data(contentsOf: resources.appendingPathComponent("Atelier.json")))
        let car = try XCTUnwrap(raceCars.first)
        let studio = try XCTUnwrap(studioCars.first)
        func file(_ key: String) -> URL? { resources.appendingPathComponent(key + ".jpg") }
        let prints = AtelierAlbum(series: track, car: car, locate: file)
        let cameras: [(Int, AtelierAngle)] = [(0, .hero), (1, .side), (4, .cockpit), (5, .front), (11, .feature), (12, .hero)]
        for (index, angle) in cameras {
            let opening = prints.opening(for: car, viewpoint: index, paint: car.factory())
            XCTAssertEqual(opening.angle, angle)
            XCTAssertFalse(opening.showPaints)
        }
        XCTAssertNil(AtelierAngle.angle.preset)
        XCTAssertNil(AtelierAngle.survey.preset)
        for (i, mix) in car.mixes.enumerated() {
            var paint = mix.paint(special: false)
            let opening = prints.opening(for: car, viewpoint: 5, paint: paint)
            XCTAssertTrue(opening.showPaints)
            XCTAssertEqual(opening.mix, i)
            XCTAssertEqual(opening.angle, .front)
            paint.gloss -= 0.02
            XCTAssertFalse(prints.opening(for: car, viewpoint: 5, paint: paint).showPaints)
        }
        let original = AtelierAlbum(series: .studio, car: studio, locate: file)
        XCTAssertFalse(original.opening(for: studio, viewpoint: 5, paint: studio.mixes[2].paint(special: true)).showPaints)
        XCTAssertEqual(original.opening(for: studio, viewpoint: 1, paint: studio.factory()).angle, .hero)
        XCTAssertNil(original.images["angle"])
        XCTAssertNil(original.images["survey"])
        XCTAssertNil(original.images["side"])
        XCTAssertTrue(AtelierAlbum(series: track, car: studio, locate: file).images.isEmpty)
        XCTAssertTrue(AtelierAlbum(series: .studio, car: car, locate: file).images.isEmpty)
        let missingSurvey = AtelierAlbum(series: track, car: car) { $0 == "survey" ? nil : file($0) }
        XCTAssertEqual(missingSurvey.angles, track.angles.filter { $0 != .survey })
        XCTAssertEqual(missingSurvey.mixes, prints.mixes)
        XCTAssertNil(missingSurvey.images["survey"])
        let incomplete = AtelierAlbum(series: track, car: car) { ["side", "mix3"].contains($0) ? file($0) : nil }
        let fallback = incomplete.opening(for: car, viewpoint: 5, paint: car.mixes[0].paint(special: false))
        XCTAssertEqual(incomplete.mixes, [2])
        XCTAssertFalse(fallback.showPaints)
        XCTAssertEqual(fallback.angle, .side)
        let onlyMix = AtelierAlbum(series: track, car: car) { $0 == "mix2" ? file($0) : nil }
        let paintOnly = onlyMix.opening(for: car, viewpoint: 0, paint: car.factory())
        XCTAssertTrue(paintOnly.showPaints)
        XCTAssertEqual(paintOnly.mix, 1)
        XCTAssertTrue(AtelierAlbum(series: track, car: car) { _ in nil }.images.isEmpty)
    }

    func testBahrainSidepodsBelongOnlyToTrackR26AndItsTwoPrints() throws {
        let track = AtelierSeries.track
        let grid = try track.catalogue()
        let studio = try CarStudy.decode(Data(contentsOf: resources.appendingPathComponent("Atelier.json")))
        let car = try XCTUnwrap(grid.first { $0.code == "R26" })
        XCTAssertEqual(grid.filter { track.hasSidepodOptions(for: $0) }.map(\.id), ["audi"])
        XCTAssertFalse(studio.contains { track.hasSidepodOptions(for: $0) })
        XCTAssertFalse(AtelierSeries.studio.hasSidepodOptions(for: car))
        XCTAssertThrowsError(try AtelierArchives(series: .studio, grid: studio, sidepods: .bahrain, useRays: false))
        XCTAssertThrowsError(try AtelierArchives(series: .track, grid: studio, sidepods: .bahrain, useRays: true))

        func file(_ key: String) -> URL? { resources.appendingPathComponent(key + ".jpg") }
        let prints = AtelierAlbum(series: track, car: car, locate: file)
        XCTAssertEqual(prints.angles.filter { prints.sidepods(in: $0) == .bahrain }, [.angle, .survey])
        XCTAssertEqual(prints.sidepods(in: nil), .original)
        XCTAssertEqual(prints.sidepods(in: .feature), .original)
        XCTAssertNil(AtelierAlbum(series: track, car: grid[0], locate: file).sidepods(in: .survey))
        XCTAssertEqual(prints.opening(for: car, viewpoint: 1, paint: car.factory()).angle, .side)
        XCTAssertEqual(prints.opening(for: car, viewpoint: 1, paint: car.factory(), sidepods: .bahrain).angle, .angle)
        let mix = car.mixes[1].paint(special: false)
        let tinted = prints.opening(for: car, viewpoint: 1, paint: mix, sidepods: .bahrain)
        XCTAssertTrue(tinted.showPaints)
        XCTAssertEqual(tinted.mix, 1)
        let partial = AtelierAlbum(series: track, car: car) { $0 == "angle" ? nil : file($0) }
        XCTAssertEqual(partial.opening(for: car, viewpoint: 1, paint: car.factory(), sidepods: .bahrain).angle, .survey)
    }

    func testBahrainLouversBelongOnlyToTrackAMR26AndItsSurveyPrint() throws {
        let track = AtelierSeries.track, grid = try track.catalogue()
        let studio = try CarStudy.decode(Data(contentsOf: resources.appendingPathComponent("Atelier.json")))
        let car = try XCTUnwrap(grid.first { $0.code == "AMR26" })
        XCTAssertEqual(car.row, 4)
        XCTAssertEqual(grid.compactMap { track.kit(for: $0) }, [.redBullIntake, .louvers, .haasIntake, .sidepods])
        XCTAssertFalse(studio.contains { track.kit(for: $0) != nil })
        XCTAssertNil(AtelierSeries.studio.kit(for: car))
        XCTAssertNil(AtelierSeries.studio.archive(for: .louvers))
        let fitted = AtelierBodywork.fitted(.louvers)
        XCTAssertThrowsError(try AtelierArchives(series: .track, grid: studio, bodywork: fitted, useRays: false))
        XCTAssertEqual(fitted.metalRow(car.row), 4)
        XCTAssertEqual(AtelierSidepods.bahrain.bodywork.metalRow(9), 9.25)
        XCTAssertEqual(AtelierSidepods.bahrain.bodywork.metalRow(4), 4)
        XCTAssertEqual(AtelierBodywork.original.metalRow(9), 9)
        let album = AtelierAlbum(series: track, car: car) { resources.appendingPathComponent($0) }
        let kit = try XCTUnwrap(album.kit)
        XCTAssertEqual(album.angles.filter { kit.printBodywork(at: $0) == fitted }, [.survey])
        XCTAssertNil(album.sidepods(in: .survey))
        XCTAssertEqual(kit.printBodywork(at: nil), .original)
        let paint = car.factory()
        XCTAssertEqual(album.opening(for: car, viewpoint: 1, paint: paint, bodywork: fitted).angle, .survey)
        XCTAssertEqual(album.opening(for: car, viewpoint: 1, paint: paint, sidepods: .bahrain).angle, .side)
        let partial = AtelierAlbum(series: track, car: car) {
            $0 == "survey" ? nil : resources.appendingPathComponent($0)
        }
        XCTAssertEqual(partial.opening(for: car, viewpoint: 1, paint: paint, bodywork: fitted).angle, .side)
    }

    #if canImport(CryptoKit)
    func testExhibitionNosesUseCurrentBodyAndIndependentLighting() throws {
        let series = AtelierSeries.track
        let cars = try series.catalogue()
        let noses: [AtelierKit] = [.alpineNose, .audiNose, .cadillacNose]
        XCTAssertEqual(cars.flatMap { series.liveKits(for: $0) }.filter(\.isNose), noses)
        XCTAssertEqual(series.liveKits(for: cars[9]), [.sidepods, .audiNose])
        for kit in noses {
            let car = cars[kit.row]
            XCTAssertEqual(car.id, kit.teamID)
            XCTAssertEqual(car.code, kit.code)
            XCTAssertTrue(AtelierSeries.studio.liveKits(for: car).isEmpty)
            XCTAssertNil(AtelierSeries.studio.archive(for: kit))
            XCTAssertEqual(AtelierBodywork.fitted(kit).metalRow(kit.row), Float(kit.row) + 0.125)
            XCTAssertEqual(AtelierBodywork.fitted(kit).metalRow(0), 0)
            XCTAssertEqual(AtelierBodywork.original.metalRow(kit.row), Float(kit.row))
            XCTAssertEqual(kit.printBodywork(at: .survey), .original)
            let url = try XCTUnwrap(series.archive(for: kit))
            let bytes = try Data(contentsOf: url, options: .mappedIfSafe)
            for other in AtelierKit.allCases where other != kit {
                XCTAssertThrowsError(try AtelierFit(data: bytes, for: other))
            }
            try checkBundledFit(kit, filename: kit.code + "-Nose.fit", row: kit.row)
        }
    }

    func testBundledR26FitDecodesOneAssemblyWithBothReflectionPaths() throws {
        try checkBundledFit(.sidepods, filename: "Atelier.fit", row: 9)
    }

    func testBundledAMR26FitDecodesOneAssemblyWithBothReflectionPaths() throws {
        try checkBundledFit(.louvers, filename: "AMR26.fit", row: 4)
    }

    func testBahrainIntakesUseIndependentArchivesAndKeepEachTeamsPaint() throws {
        let track = AtelierSeries.track, grid = try track.catalogue()
        for kit in [AtelierKit.redBullIntake, .haasIntake] {
            let car = try XCTUnwrap(grid.first { $0.id == kit.teamID })
            let other: AtelierKit = kit == .redBullIntake ? .haasIntake : .redBullIntake
            XCTAssertEqual(track.kit(for: car), kit)
            XCTAssertNil(AtelierSeries.studio.kit(for: car))
            XCTAssertNil(AtelierSeries.studio.archive(for: kit))
            let fitted = AtelierBodywork.fitted(kit)
            XCTAssertEqual(fitted.metalRow(car.row), Float(car.row))
            XCTAssertNotEqual(kit.label(for: fitted), kit.label(for: .fitted(other)))
            let album = AtelierAlbum(series: track, car: car) { self.resources.appendingPathComponent($0) }
            XCTAssertEqual(album.angles.filter { kit.printBodywork(at: $0) == fitted }, [.survey])
            XCTAssertEqual(album.opening(for: car, viewpoint: 0, paint: car.factory(), bodywork: fitted).angle, .survey)
            XCTAssertNil(album.sidepods(in: .survey))
            let bytes = try Data(contentsOf: XCTUnwrap(track.archive(for: kit)), options: .mappedIfSafe)
            XCTAssertThrowsError(try AtelierFit(data: bytes, for: other))
            XCTAssertThrowsError(try AtelierFit(data: bytes, for: .sidepods))
        }
        try checkBundledFit(.redBullIntake, filename: "RB22.fit", row: 3)
        try checkBundledFit(.haasIntake, filename: "VF-26.fit", row: 8)
    }

    private func checkBundledFit(_ kit: AtelierKit, filename: String, row: Int) throws {
        let track = AtelierSeries.track, grid = try track.catalogue()
        let car = try XCTUnwrap(grid.first { $0.id == kit.teamID })
        XCTAssertEqual(car.row, row)
        let url = try XCTUnwrap(track.archive(for: kit))
        XCTAssertEqual(url.deletingLastPathComponent().lastPathComponent, "Track")
        XCTAssertEqual(url.lastPathComponent, filename)
        let source = try Data(contentsOf: XCTUnwrap(track.archive("mesh")), options: .mappedIfSafe)
        let original = try MeshBlock.directory(in: source, models: grid.count)[car.row + 1]
        for useRays in [true, false] {
            let files = try AtelierArchives(series: track, grid: grid, bodywork: .fitted(kit), useRays: useRays)
            XCTAssertEqual(try files.modelIndex(for: car.row), 0)
            XCTAssertThrowsError(try files.modelIndex(for: 0))
            XCTAssertThrowsError(try files.modelIndex(for: row == 4 ? 9 : 4))
            XCTAssertEqual(files.blocks.count, 2)
            XCTAssertTrue(files.blocks.allSatisfy { $0.validIndices(in: files.mesh) })
            let body = files.blocks[1]
            XCTAssertFalse(source.dropFirst(original.offset).prefix(original.indexOffset)
                .elementsEqual(files.mesh.dropFirst(body.offset).prefix(body.indexOffset)))
            for ranges in [files.lightRanges, files.fieldRanges, files.wetRanges, files.floorRanges] {
                XCTAssertEqual(ranges.count, 1)
                XCTAssertFalse(try XCTUnwrap(ranges.first).isEmpty)
            }
            if useRays {
                let rays = try XCTUnwrap(files.rays)
                let packet = try rays.packet(for: 0, wheelbase: car.wheelbase)
                XCTAssertGreaterThan(packet.frontEnd, 0)
                XCTAssertGreaterThanOrEqual(packet.facesAt, packet.limit)
                XCTAssertThrowsError(try rays.packet(for: car.row, wheelbase: car.wheelbase))
            } else {
                XCTAssertNil(files.rays)
            }
        }
    }

    func testFitRejectsCorruptDirectoriesInstructionsAndFingerprints() throws {
        func words(_ values: UInt32...) -> Data {
            values.map(\.littleEndian).withUnsafeBytes { Data($0) }
        }
        let source = Data([1, 2, 3]), target = Data([1, 2, 3, 9, 1, 2])
        // The last COPY starts unaligned and reuses bytes from the first COPY.
        let tape = words(0, 3, .max, 1) + Data([9]) + words(0, 2)
        let start = 16 + 6 * 80
        var archive = words(0x31544650, 1, 9, 6)
        for index in 0..<6 {
            archive.append(words(UInt32(start + tape.count * index), UInt32(tape.count), 3, 6))
            archive.append(contentsOf: SHA256.hash(data: source))
            archive.append(contentsOf: SHA256.hash(data: target))
        }
        for _ in 0..<6 { archive.append(tape) }
        let fit = try AtelierFit(data: archive)
        for part in AtelierFit.Part.allCases { XCTAssertEqual(try fit.unpack(part, from: source), target) }
        XCTAssertThrowsError(try fit.unpack(.mesh, from: Data([1, 2, 4])))
        XCTAssertThrowsError(try fit.unpack(.mesh, from: Data([1, 2])))
        XCTAssertThrowsError(try AtelierFit(data: Data(archive.prefix(15))))
        XCTAssertThrowsError(try AtelierFit(data: Data(archive.dropLast())))
        XCTAssertThrowsError(try AtelierFit(data: archive + Data([0])))
        func replacing(_ at: Int, with value: UInt32) -> Data {
            var damaged = archive
            damaged.replaceSubrange(at..<(at + 4), with: words(value))
            return damaged
        }
        let aston = replacing(8, with: 4)
        XCTAssertThrowsError(try AtelierFit(data: aston))
        XCTAssertThrowsError(try AtelierFit(data: archive, for: .louvers))
        let louvers = try AtelierFit(data: aston, for: .louvers)
        for part in AtelierFit.Part.allCases { XCTAssertEqual(try louvers.unpack(part, from: source), target) }
        let badDirectory: [(Int, UInt32)] = [
            (0, 0), (4, 2), (8, 8), (12, 5), (16, 497), (20, 0), (24, 0), (28, 0),
            (28, 48 * 1024 * 1024 + 1), (96, 520), (96, 522), (100, .max)
        ]
        for (at, value) in badDirectory {
            XCTAssertThrowsError(try AtelierFit(data: replacing(at, with: value)), "Directory byte \(at)")
        }
        let badInstructions: [(Int, UInt32)] = [
            (start, 1), (start, .max - 1), (start + 4, 0), (start + 4, .max),
            (start + 12, 2), (start + 21, 1), (start + 21, 3), (start + 17, .max)
        ]
        for (at, value) in badInstructions {
            let damaged = try AtelierFit(data: replacing(at, with: value))
            XCTAssertThrowsError(try damaged.unpack(.mesh, from: source), "Instruction byte \(at)")
        }
        for at in [32, 64, start + 16] {
            var damaged = archive
            damaged[at] ^= 1
            XCTAssertThrowsError(try AtelierFit(data: damaged).unpack(.mesh, from: source))
        }
    }
    #endif

    func testTrackLightingReflectionVolumesAndRayPackets() throws {
        let track = AtelierSeries.track
        let cars = try track.catalogue()
        func archive(_ ext: String) throws -> Data {
            let url = try XCTUnwrap(track.archive(ext))
            XCTAssertEqual(url.deletingLastPathComponent().lastPathComponent, "Track")
            return try Data(contentsOf: url, options: .mappedIfSafe)
        }
        let mesh = try archive("mesh")
        let blocks = try MeshBlock.directory(in: mesh, models: cars.count)
        let lights = try archive("light")
        let ranges = try MeshBlock.lightRanges(in: lights, mesh: mesh, blocks: blocks)
        XCTAssertEqual(ranges.count, 11)
        let rays = try RayIndex(data: archive("rays"), mesh: mesh, lighting: lights, blocks: blocks)
        XCTAssertEqual(rays.lightRanges, ranges)
        XCTAssertTrue(blocks[0].validIndices(in: mesh))
        for car in cars {
            let block = blocks[car.row + 1]
            XCTAssertTrue(block.validIndices(in: mesh))
            let packet = try rays.packet(for: car.row, wheelbase: car.wheelbase)
            XCTAssertGreaterThan(packet.frontEnd, 0)
            XCTAssertGreaterThanOrEqual(packet.facesAt, packet.limit)
            XCTAssertLessThanOrEqual(packet.height, RayIndex.rowLimit)
        }
        XCTAssertEqual(track.reflection.width, 240)
        for (ext, field) in [("field", track.reflection), ("shade", AssemblyField.floor), ("wet", AssemblyField.wet)] {
            let data = try archive(ext)
            let slices = try field.ranges(in: data, lighting: lights, models: cars.count)
            XCTAssertEqual(slices.count, cars.count)
            XCTAssertEqual(slices.last?.upperBound, data.count)
            if ext == "field" {
                XCTAssertThrowsError(try AssemblyField.reflection.ranges(in: data, lighting: lights, models: cars.count))
            }
        }
        let studioLight = try Data(contentsOf: resources.appendingPathComponent("Atelier.light"))
        XCTAssertThrowsError(try MeshBlock.lightRanges(in: studioLight, mesh: mesh, blocks: blocks))
        let coat = resources.appendingPathComponent("Track/Atelier.coat")
        let hasLocalCoat = FileManager.default.fileExists(atPath: coat.path)
        let calibrated = try XCTUnwrap(track.coating())
        let shared = try XCTUnwrap(AtelierSeries.studio.coating())
        XCTAssertEqual(shared.height, 257)
        XCTAssertEqual(calibrated.height, hasLocalCoat ? 516 : 257)
        XCTAssertEqual(calibrated.url == shared.url, !hasLocalCoat)
        let table = try Data(contentsOf: calibrated.url)
        XCTAssertEqual(table.count, 64 * calibrated.height * 5 * 8)
        // Reject NaN or infinity in any half-float channel.
        let finite = table.withUnsafeBytes { bytes in
            bytes.bindMemory(to: UInt16.self).allSatisfy { (UInt16(littleEndian: $0) & 0x7c00) != 0x7c00 }
        }
        XCTAssertTrue(finite)
        for ext in ["ibl", "look"] {
            let resource = try XCTUnwrap(track.archive(ext))
            XCTAssertEqual(resource, try XCTUnwrap(AtelierSeries.studio.archive(ext)))
        }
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

    func testRayPacketsUseTheSameQuantisedGeometryAndWheelbase() throws {
        try checkRayPackets(in: resources)
    }

    func testTrackRayPacketsDecodeHighAddressesForEveryTeam() throws {
        // This is the high-density production mesh. Check real hits in the
        // upper half of the address space as well as the shared running gear.
        try checkRayPackets(in: resources.appendingPathComponent("Track"))
    }

    private func checkRayPackets(in resources: URL) throws {
        let mesh = try Data(contentsOf: resources.appendingPathComponent("Atelier.mesh"), options: .mappedIfSafe)
        let lights = try Data(contentsOf: resources.appendingPathComponent("Atelier.light"), options: .mappedIfSafe)
        let packed = try Data(contentsOf: resources.appendingPathComponent("Atelier.rays"), options: .mappedIfSafe)
        let cars = try CarStudy.decode(Data(contentsOf: resources.appendingPathComponent("Atelier.json")))
        let blocks = try MeshBlock.directory(in: mesh, models: cars.count)
        let trees = try RayIndex(data: packed, mesh: mesh, lighting: lights, blocks: blocks)
        let ranges = try MeshBlock.lightRanges(in: lights, mesh: mesh, blocks: blocks)
        XCTAssertThrowsError(try trees.packet(for: -1, wheelbase: 3390))
        XCTAssertThrowsError(try trees.packet(for: cars.count, wheelbase: 3390))
        for (index, car) in cars.enumerated() {
            let packet = try trees.packet(for: index, wheelbase: car.wheelbase)
            XCTAssertGreaterThan(packet.frontEnd, 0)
            let vertices = blocks[0].vertexCount + blocks[index+1].vertexCount
            let endOfAttributes = packet.verticesAt + vertices * 2
            XCTAssertEqual(packet.height, (endOfAttributes + RayIndex.width - 1) / RayIndex.width)
            XCTAssertGreaterThanOrEqual(packet.facesAt, packet.limit)
            XCTAssertEqual(packet.bytes.count, packet.height * RayIndex.width * 8)
            // A separate hub can live in a team block, even if the tyre
            // and suspension are shared. Every expanded vertex must still
            // land inside the corresponding leaf's quantised bounds.
            let counts = try packet.bytes.withUnsafeBytes { bytes -> (Int, Int, Int) in
                func texel(_ i: Int) -> SIMD4<Int16> {
                    bytes.loadUnaligned(fromByteOffset: 8 * i, as: SIMD4<Int16>.self)
                }
                var i = 0, triangles = 0, roots = 0, end = 0
                while i < packet.limit {
                    let lo = texel(i), hi = texel(i+1)
                    if i == end {
                        roots += 1
                        end = i + Int(lo.w) + (-1-Int(hi.w)) * 32768
                        if roots == 1 { XCTAssertEqual(end, packet.frontEnd) }
                    }
                    i += 2
                    guard hi.w > 0 else { continue }
                    for lane in 0..<(Int(hi.w) * 3) {
                        if lane % 3 == 0 {
                            let row = Int(texel(i + 2).w)
                            let slot = Int(texel(i + 1).w) + row * RayIndex.width
                            guard slot == packet.facesAt + triangles, slot < packet.verticesAt else {
                                throw AtelierError.unavailable
                            }
                            if triangles.isMultiple(of: 503) {
                                try checkTriangle(bytes, head: i, record: texel(slot), packet: packet,
                                                  blocks: [blocks[0], blocks[index+1]], mesh: mesh,
                                                  lights: lights, start: ranges[index].lowerBound,
                                                  wheelbase: car.wheelbase)
                            }
                            triangles += 1
                        }
                        let p = texel(i)
                        guard lo.x <= p.x, p.x <= hi.x, lo.y <= p.y, p.y <= hi.y,
                              lo.z <= p.z, p.z <= hi.z else { throw AtelierError.unavailable }
                        i += 1
                    }
                }
                return (triangles, roots, end)
            }
            XCTAssertEqual(counts.1, 3)
            XCTAssertEqual(counts.2, packet.limit)
            // The shadow-receiving floor is excluded from the ray trees.
            let omitted = (blocks[0].indexCount + blocks[index+1].indexCount) / 3 - counts.0
            XCTAssertEqual(omitted, 2)
        }
        for position in [0, 4, 12, 16, 48, 52, 56, 60] {
            var stale = packed
            stale[position] ^= 0x80
            XCTAssertThrowsError(try RayIndex(data: stale, mesh: mesh, lighting: lights, blocks: blocks))
        }
        XCTAssertThrowsError(try RayIndex(data: packed.dropLast(), mesh: mesh, lighting: lights, blocks: blocks))
    }

    // Decode the same addresses as secondary.glsl, then check them against
    // the original vertex stream and each car's separate light solution.
    private func checkTriangle(_ bytes: UnsafeRawBufferPointer, head: Int, record: SIMD4<Int16>,
                               packet: RayIndex.Packet, blocks: [MeshBlock], mesh: Data,
                               lights: Data, start: Int, wheelbase: Int) throws {
        func texel(_ i: Int) -> SIMD4<Int16> {
            bytes.loadUnaligned(fromByteOffset: 8 * i, as: SIMD4<Int16>.self)
        }
        for j in 0..<3 {
            let high = (Int(record.w) >> (5 * j)) & 31
            let address = 2 * (Int(UInt16(bitPattern: record[j])) + 65_536 * high)
            let id = (address - packet.verticesAt) / 2
            let shared = id < blocks[0].vertexCount
            let block = shared ? blocks[0] : blocks[1]
            let index = shared ? id : id - blocks[0].vertexCount
            guard (0..<block.vertexCount).contains(index) else { throw AtelierError.unavailable }
            let v = mesh.withUnsafeBytes {
                $0.loadUnaligned(fromByteOffset: block.offset + index * 16, as: SIMD8<Int16>.self)
            }
            let p = texel(head + j)
            let shifted = !shared && [8, 9].contains(v[6] >> 5)
            XCTAssertEqual(Int(p.x), Int(v[0]) + (shifted ? (3390 - wheelbase) * 8 : 0))
            XCTAssertEqual(p.y, v[1])
            XCTAssertEqual(p.z, v[2])
            XCTAssertEqual(texel(head).w, v[6])
            XCTAssertEqual(texel(address), SIMD4(v[3], v[4], v[5], v[7]))
            let light = texel(address + 1)
            for c in 0..<4 {
                XCTAssertEqual(light[c], Int16(lights[start + id * 4 + c]))
            }
        }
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

    func testOpticalLayersMatchTheirCalibratedResponse() throws {
        let data = try Data(contentsOf: resources.appendingPathComponent("Atelier.coat"))
        guard data.count == 64 * 257 * 5 * 8 else { return XCTFail("Incorrect lacquer volume") }
        let values = data.withUnsafeBytes { buffer in
            Array(buffer.bindMemory(to: UInt16.self)).map(UInt16.init(littleEndian:))
        }
        // Nonnegative half floats sort by their bit pattern. Unit incident
        // light sets an upper bound of one on each individual component.
        XCTAssertTrue(values.allSatisfy { $0 <= 0x3c00 })
        func patch(_ layer: Int, _ column: Int, _ gloss: Int = 4) -> [UInt16] {
            let row = 257 * gloss + 24 * layer + 12
            let i = (row * 64 + column) * 4
            return Array(values[i..<(i + 4)])
        }
        let pearl = patch(3, 63), flip = patch(4, 63)
        XCTAssertGreaterThan(pearl[2], pearl[0])
        XCTAssertGreaterThan(flip[1], flip[2])
        let oblique = patch(4, 32)
        XCTAssertGreaterThan(oblique[2], oblique[1])
        XCTAssertGreaterThan(patch(5, 63)[0], patch(0, 63)[0])
        XCTAssertLessThan(patch(5, 63)[3], patch(0, 63)[3])
        func top(_ column: Int, _ gloss: Int) -> [UInt16] {
            let i = ((gloss * 257 + 240) * 64 + column) * 4
            return Array(values[i..<(i + 4)])
        }
        XCTAssertGreaterThan(top(63, 4)[0], top(63, 4)[1])
        XCTAssertGreaterThan(top(0, 4)[0], top(0, 0)[0])
        func unpainted(_ layer: Int, _ row: Int) -> [UInt16] {
            let i = ((layer * 257 + 241 + row) * 64 + 63) * 4
            return Array(values[i..<(i + 4)])
        }
        // Rising yarn profile, rubber roughness and the two alloy rows.
        XCTAssertGreaterThan(unpainted(0, 15)[0], unpainted(0, 0)[0])
        XCTAssertEqual(unpainted(0, 0)[1], unpainted(0, 15)[1])
        XCTAssertLessThan(unpainted(1, 15)[0], unpainted(1, 0)[0])
        XCTAssertGreaterThan(unpainted(4, 1)[0], unpainted(4, 0)[0])
        XCTAssertGreaterThan(unpainted(4, 5)[2], unpainted(4, 5)[0])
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
        let shadows = try Data(contentsOf: resources.appendingPathComponent("Atelier.shade"), options: .mappedIfSafe)
        let reference = try Data(contentsOf: resources.appendingPathComponent("Atelier.light"), options: .mappedIfSafe)
        let floor = AssemblyField.floor
        let tiles = try floor.ranges(in: shadows, lighting: reference, models: studies.count)
        let slice = 512 * 256 * 4
        var fields = Set<Data>()
        for tile in tiles {
            let light = shadows.subdata(in: tile)
            XCTAssertEqual(light.count, 4 * slice)
            XCTAssertTrue(fields.insert(light).inserted)
            XCTAssertEqual(light.first, 0)
            for k in 0..<4 {
                // Each assembly blocks light at both rear contact patches.
                for row in [73, 182] {
                    XCTAssertGreaterThan(light[(row * 512 + 382) * 4 + k], 216)
                }
            }
            for j in 1...3 {
                let start = j * slice
                for offset in [0, 256, 512 * 128, 512 * 128 + 256] {
                    // Each quadrant isolates a luminaire from its neighbour.
                    XCTAssertEqual(light[start + offset * 4], 0)
                    XCTAssertGreaterThan(light[start + (offset + 64 * 512 + 128) * 4], 216)
                }
            }
        }
        XCTAssertThrowsError(try floor.ranges(in: shadows.dropLast(), lighting: reference, models: studies.count))
        var mismatch = reference
        mismatch[32] ^= 1
        XCTAssertThrowsError(try floor.ranges(in: shadows, lighting: mismatch, models: studies.count))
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
        let files = studies.map { $0.code.replacingOccurrences(of: " ", with: "-") + "-light.mp4" }
        var clips = Set<Data>()
        for name in files + ["W17-motion.mp4"] {
            let film = try Data(contentsOf: directory.appendingPathComponent(name), options: .mappedIfSafe)
            XCTAssertGreaterThan(film.count, 100_000, name)
            XCTAssertEqual(String(decoding: film.dropFirst(4).prefix(4), as: UTF8.self), "ftyp", name)
            XCTAssertNotNil(film.range(of: Data("avc1".utf8)), name)
            XCTAssertTrue(clips.insert(film).inserted, "Duplicate film for \(name)")
        }
        XCTAssertEqual(clips.count, 12)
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
