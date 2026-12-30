import Foundation
#if canImport(CryptoKit)
import CryptoKit
#endif

/// Studio uses the original bundle-root artwork and saved-paint keys.
/// Track has a separate mesh, light transport and a plate for each chassis.
enum AtelierSeries: String, CaseIterable, Hashable, Sendable {
    case track, studio

    private static var resources: Bundle {
        #if SWIFT_PACKAGE
        return .module
        #else
        return .main
        #endif
    }

    private var folder: String? { self == .track ? "Track" : nil }
    private var gallery: String { self == .track ? "Track/Stills" : "AtelierStills" }
    var reflection: AssemblyField { self == .track ? .trackReflection : .reflection }

    func archive(_ ext: String) -> URL? {
        let shared = ext == "ibl" || ext == "look"
        return Self.resources.url(forResource: "Atelier", withExtension: ext, subdirectory: shared ? nil : folder)
    }

    /// The expanded Track table pairs each paint with its own clearcoat.
    /// Older packages can still use the shared response until it is included.
    func coating() -> (url: URL, height: Int)? {
        if self == .track, let calibrated = archive("coat") { return (calibrated, 516) }
        guard let shared = Self.studio.archive("coat") else { return nil }
        return (shared, 257)
    }

    func catalogue() throws -> [CarStudy] {
        guard let url = archive("json") else { throw AtelierError.unavailable }
        return try CarStudy.decode(Data(contentsOf: url), series: self)
    }

    func artwork(for car: CarStudy) -> URL? {
        guard car.belongs(to: self) else { return nil }
        if self == .track {
            guard let plate = car.plate else { return nil }
            return Self.resources.url(forResource: plate, withExtension: nil, subdirectory: folder)
        }
        return Self.resources.url(forResource: "Insignia", withExtension: "png")
    }

    func hasSidepodOptions(for car: CarStudy) -> Bool {
        kit(for: car) == .sidepods
    }

    func kit(for car: CarStudy) -> AtelierKit? {
        guard self == .track, car.belongs(to: self), let kit = AtelierKit(rawValue: car.row),
              car.id == kit.teamID, car.code == kit.code else { return nil }
        return kit
    }

    /// Each option fits the original race body. Audi has two alternate assemblies.
    func liveKits(for car: CarStudy) -> [AtelierKit] {
        guard self == .track, car.belongs(to: self) else { return [] }
        return AtelierKit.allCases.filter { $0.row == car.row && $0.teamID == car.id && $0.code == car.code }
    }

    func archive(for kit: AtelierKit) -> URL? {
        guard self == .track else { return nil }
        if kit == .sidepods { return archive("fit") }
        return Self.resources.url(forResource: kit.archiveStem, withExtension: "fit", subdirectory: folder)
    }

    var angles: [AtelierAngle] {
        self == .track ? AtelierAngle.allCases : [.hero, .front, .cockpit, .feature]
    }

    func still(for car: CarStudy, view: String) -> URL? {
        guard car.belongs(to: self),
              angles.contains(where: { $0.rawValue == view }) ||
              car.mixes.indices.contains(where: { AtelierAlbum.mixName($0) == view }) else { return nil }
        return Self.resources.url(forResource: car.stem + "-" + view, withExtension: "jpg", subdirectory: gallery)
    }

    func film(for car: CarStudy, lightPass: Bool) -> URL? {
        guard car.belongs(to: self), lightPass || (self == .studio && car.id == "mercedes") else { return nil }
        let name = lightPass ? car.stem + "-light" : "W17-motion"
        return Self.resources.url(forResource: name, withExtension: "mp4", subdirectory: gallery)
    }

    func paintKey(for car: CarStudy) -> String {
        self == .studio ? car.id : rawValue + "/" + car.id
    }

    func selecting(_ paint: PaintChoice, special: Bool) -> PaintChoice {
        var result = paint
        result.special = special
        if self == .track && special { result.color = nil }
        return result
    }

    func tinting(_ paint: PaintChoice, color: String) -> PaintChoice {
        var result = paint
        result.color = color
        if self == .track { result.special = false }
        return result
    }
}

/// The PFT1 identifier distinguishes exhibition profiles from the race kit on the same row.
enum AtelierKit: Int, CaseIterable, Sendable {
    case redBullIntake = 3, louvers = 4, haasIntake = 8, sidepods = 9
    case alpineNose = 105, audiNose = 109, cadillacNose = 110

    var isNose: Bool { rawValue >= 100 }
    var row: Int { isNose ? rawValue - 100 : rawValue }
    var archiveStem: String { isNose ? code + "-Nose" : code }

    private var vehicle: (id: String, code: String, control: String) {
        switch self {
        case .redBullIntake: ("redbull", "RB22", "redbull-intake")
        case .louvers: ("aston_martin", "AMR26", "louvers")
        case .haasIntake: ("haas", "VF-26", "haas-intake")
        case .sidepods: ("audi", "R26", "sidepods")
        case .audiNose: ("audi", "R26", "audi-nose")
        case .alpineNose: ("alpine", "A526", "alpine-nose")
        case .cadillacNose: ("cadillac", "MAC-26", "cadillac-nose")
        }
    }

    var teamID: String { vehicle.id }
    var code: String { vehicle.code }
    var identifier: String { vehicle.control }

    var name: String {
        switch self {
        case .redBullIntake, .haasIntake: "进气口短翼"
        case .louvers: "百叶"
        case .sidepods: "侧箱"
        case .alpineNose, .audiNose, .cadillacNose: "鼻锥"
        }
    }

    func label(for bodywork: AtelierBodywork) -> String {
        let fitted = bodywork == .fitted(self)
        switch self {
        case .redBullIntake, .haasIntake: return fitted ? "巴林短翼" : "原版进气口"
        case .louvers: return fitted ? "巴林百叶" : "原版百叶"
        case .sidepods: return fitted ? "巴林侧箱" : "原版侧箱"
        case .alpineNose, .audiNose, .cadillacNose: return fitted ? "展车鼻锥" : "赛道鼻锥"
        }
    }

    var loadFailure: (title: String, fallback: String) {
        switch self {
        case .redBullIntake, .haasIntake: ("巴林短翼暂时无法加载", "已切回原版进气口。")
        case .louvers: ("巴林百叶暂时无法加载", "已切回原版百叶。")
        case .sidepods: ("巴林侧箱暂时无法加载", "已切回原版侧箱。")
        case .alpineNose, .audiNose, .cadillacNose: ("展车鼻锥暂时无法加载", "已切回赛道鼻锥。")
        }
    }

    func printBodywork(at angle: AtelierAngle?) -> AtelierBodywork {
        !isNose && (angle == .survey || (self == .sidepods && angle == .angle)) ? .fitted(self) : .original
    }
}

enum AtelierBodywork: Hashable, Sendable {
    case original, fitted(AtelierKit)

    func metalRow(_ row: Int) -> Float {
        // The integral part selects artwork. Exact binary fractions select
        // a part-space registration without moving to a different atlas.
        guard case .fitted(let kit) = self, kit.row == row else { return Float(row) }
        if kit.isNose { return Float(row) + 0.125 }
        return Float(row) + (kit == .sidepods ? 0.25 : 0)
    }
}

/// Existing R26 callers keep their two-way selection and original raw values.
enum AtelierSidepods: String, Sendable {
    case original, bahrain

    var bodywork: AtelierBodywork { self == .bahrain ? .fitted(.sidepods) : .original }
    var label: String { AtelierKit.sidepods.label(for: bodywork) }
}

/// The track angle and structure view are stills without live camera presets.
enum AtelierAngle: String, CaseIterable, Hashable, Sendable {
    case hero, front, cockpit, feature, side, angle, survey

    var preset: Int? {
        switch self {
        case .hero: 0
        case .side: 1
        case .cockpit: 4
        case .front: 5
        case .feature: 11
        case .angle, .survey: nil
        }
    }
}

/// Keep the small URL catalogue in memory, and decode only the selected print.
/// Indexes into the car's palette stay stable even if a single JPEG is missing.
struct AtelierAlbum: Sendable {
    let angles: [AtelierAngle]
    let mixes: [Int]
    let images: [String: URL]
    let kit: AtelierKit?

    init(series: AtelierSeries, car: CarStudy) {
        self.init(series: series, car: car) { series.still(for: car, view: $0) }
    }

    init(series: AtelierSeries, car: CarStudy, locate: (String) -> URL?) {
        kit = series.kit(for: car)
        var found: [String: URL] = [:]
        if car.belongs(to: series) {
            for angle in series.angles { found[angle.rawValue] = locate(angle.rawValue) }
            for index in car.mixes.indices {
                let name = Self.mixName(index)
                found[name] = locate(name)
            }
        }
        images = found
        angles = series.angles.filter { found[$0.rawValue] != nil }
        mixes = car.mixes.indices.filter { found[Self.mixName($0)] != nil }
    }

    static func mixName(_ index: Int) -> String { "mix\(index + 1)" }

    func sidepods(in angle: AtelierAngle?) -> AtelierSidepods? {
        guard kit == .sidepods else { return nil }
        return kit?.printBodywork(at: angle) == .fitted(.sidepods) ? .bahrain : .original
    }

    func opening(for car: CarStudy, viewpoint: Int, paint: PaintChoice, sidepods: AtelierSidepods)
        -> (angle: AtelierAngle, mix: Int, showPaints: Bool) {
        opening(for: car, viewpoint: viewpoint, paint: paint, bodywork: sidepods.bodywork)
    }

    func opening(for car: CarStudy, viewpoint: Int, paint: PaintChoice, bodywork: AtelierBodywork = .original)
        -> (angle: AtelierAngle, mix: Int, showPaints: Bool) {
        // Pick an actual fitted print when available. Paint studies retain
        // their original body and never change the underlying 3D selection.
        let fitted = bodywork == .original ? nil : angles.first { kit?.printBodywork(at: $0) == bodywork }
        let angle = fitted ?? angles.first { $0.preset == viewpoint } ?? angles.first ?? .hero
        let match = car.mix(for: paint).flatMap { car.mixes.firstIndex(of: $0) }
        let available = match.flatMap { mixes.contains($0) ? $0 : nil }
        // Mix images share the unlettered paint setting. Studio still allows
        // a mix under its circuit graphics, so preserve the camera in that case.
        let showPaints = !mixes.isEmpty && (angles.isEmpty || (!paint.special && available != nil))
        return (angle, available ?? mixes.first ?? 0, showPaints)
    }
}

/// Local display studies only. The row is shared by the mesh directory, print atlas and shaders.
struct CarStudy: Decodable, Identifiable, Sendable {
    struct Closeup: Decodable, Hashable, Sendable {
        let yaw, pitch, span: Float
        let centre: [Float]
        var valid: Bool {
            centre.count == 3 && centre.allSatisfy { abs($0) <= 4 } &&
            abs(yaw) <= .pi && abs(pitch) < .pi / 2 && (1...3).contains(span)
        }
    }
    let closeup: Closeup
    struct Mix: Decodable, Hashable, Sendable {
        let name, color: String
        let recipe, gloss: Int

        func paint(special: Bool) -> PaintChoice {
            PaintChoice(special: special, color: color, gloss: Double(gloss) / 100, recipe: recipe)
        }
    }
    let plate: String?
    var stem: String { code.replacingOccurrences(of: " ", with: "-") }
    let swatches: [String]
    let mixes: [Mix]
    let id, team, year, code, base, second, trim, special, number, signature: String
    let row, wheelbase, sweep, wingHeight, wingBow, finish, gloss: Int
    static let finishes = ["高光清漆", "丝缎哑光", "金属银粉", "珍珠釉", "双色变色漆", "液态铬"]
    static let finishSamples = ["enamel", "satin", "metal", "pearl", "flip", "chrome"]

    fileprivate func belongs(to series: AtelierSeries) -> Bool {
        let name = stem
        guard !name.isEmpty, name.allSatisfy({ $0.isLetter || $0.isNumber || $0 == "-" }) else { return false }
        return series == .track ? plate == name + ".png" : plate == nil
    }

    private var validPalette: Bool {
        let colors = Set(swatches)
        return swatches.count == 6 && colors.count == 6 && !colors.contains(base) &&
            swatches.allSatisfy { $0.count == 6 && UInt32($0, radix: 16) != nil } &&
            mixes.count == 3 && Set(mixes.map(\.color)).count == 3 &&
            mixes.allSatisfy {
                !$0.name.isEmpty && colors.contains($0.color) &&
                Self.finishes.indices.contains($0.recipe) && (0...100).contains($0.gloss)
            }
    }

    func mix(for paint: PaintChoice) -> Mix? {
        mixes.first {
            $0.color == paint.color?.lowercased() && $0.recipe == paint.finish(for: self) &&
            Double($0.gloss) == (paint.gloss * 100).rounded()
        }
    }

    static func decode(_ data: Data, series expected: AtelierSeries? = nil) throws -> [CarStudy] {
        let cars = try JSONDecoder().decode([CarStudy].self, from: data)
        let series = expected ?? (cars.first?.plate == nil ? .studio : .track)
        guard !cars.isEmpty, cars.count <= 11, Set(cars.map(\.id)).count == cars.count,
              Set(cars.map(\.stem)).count == cars.count,
              cars.enumerated().allSatisfy({ index, car in
                  car.belongs(to: series) &&
                  car.row == index && car.closeup.valid && car.validPalette && finishes.indices.contains(car.finish) &&
                  (0...100).contains(car.gloss) && (3000...3400).contains(car.wheelbase) &&
                  (500...800).contains(car.wingHeight) && (0...150).contains(car.wingBow) &&
                  (0...500).contains(car.sweep) && [car.base, car.second, car.trim].allSatisfy {
                      $0.count == 6 && UInt32($0, radix: 16) != nil
                  }
              }) else { throw AtelierError.unavailable }
        return cars
    }

    func factory(special: Bool = true) -> PaintChoice {
        PaintChoice(special: special, gloss: Double(gloss) / 100, recipe: finish)
    }
}

/// recipe is optional so a saved W17 from the original single-car garage still loads.
struct PaintChoice: Codable, Equatable {
    var special = true
    var color: String?
    var gloss = 0.79
    var recipe: Int?

    func finish(for car: CarStudy) -> Int {
        if let recipe, CarStudy.finishes.indices.contains(recipe) { return recipe }
        return car.finish
    }
}

enum AtelierError: Error { case unavailable }

/// PFT1 describes one complete replacement assembly relative to the bundled
/// Track files. All offsets are absolute, little-endian and potentially unaligned.
struct AtelierFit {
    static let row = AtelierKit.sidepods.rawValue
    private static let limit = 48 * 1024 * 1024
    enum Part: String, CaseIterable { case mesh, light, field, wet, shade, rays }
    private struct Entry {
        let instructions: Range<Int>
        let parentSize, targetSize, hashes: Int
    }
    private let data: Data
    private let entries: [Part: Entry]

    init(data: Data, for kit: AtelierKit = .sidepods) throws {
        let start = 16 + 80 * Part.allCases.count
        guard (start...Self.limit).contains(data.count) else { throw AtelierError.unavailable }
        entries = try data.withUnsafeBytes { bytes in
            func word(_ offset: Int) -> Int {
                Int(UInt32(littleEndian: bytes.loadUnaligned(fromByteOffset: offset, as: UInt32.self)))
            }
            guard word(0) == 0x31544650, word(4) == 1, word(8) == kit.rawValue,
                  word(12) == Part.allCases.count else { throw AtelierError.unavailable }
            var result: [Part: Entry] = [:]
            var next = start
            for (index, part) in Part.allCases.enumerated() {
                let record = 16 + index * 80
                let offset = word(record), size = word(record + 4)
                let parent = word(record + 8), target = word(record + 12)
                guard offset == next, size >= 8, size <= bytes.count - offset, parent > 0,
                      (1...Self.limit).contains(target), size <= 9 * target else {
                    throw AtelierError.unavailable
                }
                next += size
                result[part] = Entry(instructions: offset..<next, parentSize: parent,
                                     targetSize: target, hashes: record + 16)
            }
            guard next == bytes.count else { throw AtelierError.unavailable }
            return result
        }
        self.data = data
    }

    func unpack(_ part: Part, from parent: Data) throws -> Data {
        #if canImport(CryptoKit)
        try Task.checkCancellation()
        guard let entry = entries[part], parent.count == entry.parentSize,
              data.dropFirst(entry.hashes).prefix(32).elementsEqual(SHA256.hash(data: parent))
        else { throw AtelierError.unavailable }
        try Task.checkCancellation()
        var result = Data(count: entry.targetSize)
        try result.withUnsafeMutableBytes { (dst: UnsafeMutableRawBufferPointer) in
            try parent.withUnsafeBytes { (source: UnsafeRawBufferPointer) in
                try data.withUnsafeBytes { bytes in
                    var cursor = entry.instructions.lowerBound, written = 0
                    let end = entry.instructions.upperBound
                    while cursor < end {
                        try Task.checkCancellation()
                        guard end - cursor >= 8 else { throw AtelierError.unavailable }
                        let offset = UInt32(littleEndian: bytes.loadUnaligned(fromByteOffset: cursor, as: UInt32.self))
                        let length = Int(UInt32(littleEndian: bytes.loadUnaligned(fromByteOffset: cursor + 4, as: UInt32.self)))
                        cursor += 8
                        guard length > 0, length <= dst.count - written else { throw AtelierError.unavailable }
                        let input: UnsafeRawBufferPointer
                        if offset == .max {
                            guard length <= end - cursor else { throw AtelierError.unavailable }
                            input = UnsafeRawBufferPointer(rebasing: bytes[cursor..<(cursor + length)])
                            cursor += length
                        } else {
                            let start = Int(offset)
                            guard length <= source.count - start else { throw AtelierError.unavailable }
                            input = UnsafeRawBufferPointer(rebasing: source[start..<(start + length)])
                        }
                        UnsafeMutableRawBufferPointer(rebasing: dst[written..<(written + length)]).copyMemory(from: input)
                        written += length
                    }
                    guard written == dst.count else { throw AtelierError.unavailable }
                }
            }
        }
        guard data.dropFirst(entry.hashes + 32).prefix(32).elementsEqual(SHA256.hash(data: result))
        else { throw AtelierError.unavailable }
        return result
        #else
        throw AtelierError.unavailable
        #endif
    }
}

/// Only the active set is retained. For a fitted body, map one parent at a
/// time and discard it as soon as its single-car payload has been checked.
struct AtelierArchives {
    let bodywork: AtelierBodywork
    var sidepods: AtelierSidepods { bodywork == .fitted(.sidepods) ? .bahrain : .original }
    let mesh, light, field, wet, shade: Data
    let blocks: [MeshBlock]
    let lightRanges, fieldRanges, wetRanges, floorRanges: [Range<Int>]
    let rays: RayIndex?

    init(series: AtelierSeries, grid: [CarStudy], sidepods: AtelierSidepods, useRays: Bool) throws {
        try self.init(series: series, grid: grid, bodywork: sidepods.bodywork, useRays: useRays)
    }

    init(series: AtelierSeries, grid: [CarStudy], bodywork: AtelierBodywork, useRays: Bool) throws {
        self.bodywork = bodywork
        let fit: AtelierFit?
        if case .fitted(let kit) = bodywork {
            guard grid.indices.contains(kit.row), series.liveKits(for: grid[kit.row]).contains(kit),
                  let url = series.archive(for: kit) else { throw AtelierError.unavailable }
            fit = try AtelierFit(data: Data(contentsOf: url, options: .alwaysMapped), for: kit)
        } else {
            fit = nil
        }
        func read(_ part: AtelierFit.Part) throws -> Data {
            try Task.checkCancellation()
            guard let url = series.archive(part.rawValue) else { throw AtelierError.unavailable }
            let data = try Data(contentsOf: url, options: fit == nil ? .mappedIfSafe : .alwaysMapped)
            if let fit { return try fit.unpack(part, from: data) }
            return data
        }
        let count = fit == nil ? grid.count : 1
        mesh = try read(.mesh)
        blocks = try MeshBlock.directory(in: mesh, models: count)
        light = try read(.light)
        // Verify the complete fit even on devices limited to the distance
        // field. An absent optional ray archive still works for ordinary cars.
        let trees: Data?
        if fit != nil { trees = try read(.rays) }
        else { trees = useRays ? (try? read(.rays)) : nil }
        try Task.checkCancellation()
        if useRays, let trees {
            rays = try? RayIndex(data: trees, mesh: mesh, lighting: light, blocks: blocks)
        } else {
            rays = nil
        }
        if let rays { lightRanges = rays.lightRanges }
        else { lightRanges = try MeshBlock.lightRanges(in: light, mesh: mesh, blocks: blocks) }
        field = try read(.field)
        fieldRanges = try series.reflection.ranges(in: field, lighting: light, models: count)
        wet = try read(.wet)
        wetRanges = try AssemblyField.wet.ranges(in: wet, lighting: light, models: count)
        shade = try read(.shade)
        floorRanges = try AssemblyField.floor.ranges(in: shade, lighting: light, models: count)
    }

    func modelIndex(for item: Int) throws -> Int {
        if case .fitted(let kit) = bodywork {
            guard item == kit.row else { throw AtelierError.unavailable }
            return 0
        }
        guard lightRanges.indices.contains(item) else { throw AtelierError.unavailable }
        return item
    }
}

/// v2 little-endian stream. Block zero contains shared parts, followed by one
/// block per car. Vertices use eight 16-bit components and 1/8 mm positions.
struct MeshBlock {
    let offset, vertexCount, indexCount, indexSize: Int
    var indexOffset: Int { vertexCount * 16 }
    var size: Int { indexOffset + indexCount * indexSize }

    static func directory(in data: Data, models: Int) throws -> [MeshBlock] {
        guard (1...11).contains(models), data.count >= 16 * (models + 2) else {
            throw AtelierError.unavailable
        }
        return try data.withUnsafeBytes { bytes in
            func record(_ i: Int) -> SIMD4<UInt32> {
                bytes.loadUnaligned(fromByteOffset: 16 * i, as: SIMD4<UInt32>.self)
            }
            let header = record(0)
            guard header == SIMD4<UInt32>(0x50444631, 2, UInt32(models + 1), 16) else {
                throw AtelierError.unavailable
            }
            var next = 16 * (models + 2)
            var blocks: [MeshBlock] = []
            for i in 1...(models + 1) {
                let entry = record(i)
                let block = MeshBlock(offset: Int(entry.x), vertexCount: Int(entry.y),
                                      indexCount: Int(entry.z), indexSize: Int(entry.w))
                guard block.offset == next, [2,4].contains(block.indexSize),
                      block.vertexCount > 0, block.indexCount > 0, block.indexCount % 3 == 0,
                      block.offset + block.size <= bytes.count else { throw AtelierError.unavailable }
                next = ((block.offset + block.size + 15) / 16) * 16
                blocks.append(block)
            }
            guard next == bytes.count else { throw AtelierError.unavailable }
            return blocks
        }
    }

    func validIndices(in data: Data) -> Bool {
        guard offset >= 0, offset + size <= data.count else { return false }
        return data.withUnsafeBytes { bytes in
            let start = offset + indexOffset
            let indices = UnsafeRawBufferPointer(rebasing: bytes[start..<(offset + size)])
            if indexSize == 2 {
                return Int(indices.bindMemory(to: UInt16.self).max() ?? 0) < vertexCount
            }
            return Int(indices.bindMemory(to: UInt32.self).max() ?? 0) < vertexCount
        }
    }

    /// ATL1 appends a SHA-256 mesh fingerprint to the 16-byte header.
    /// Each car has a fresh lighting solution for the common parts as well
    /// as the individual body. Each vertex consumes four unsigned bytes.
    static func lightRanges(in data: Data, mesh: Data, blocks: [MeshBlock]) throws -> [Range<Int>] {
        guard data.count >= 48, (2...12).contains(blocks.count),
              let size = UInt32(exactly: mesh.count), let common = blocks.first else {
            throw AtelierError.unavailable
        }
        let header = data.withUnsafeBytes { $0.loadUnaligned(as: SIMD4<UInt32>.self) }
        guard header == SIMD4<UInt32>(0x314C5441, 1, size, UInt32(blocks.count - 1)) else {
            throw AtelierError.unavailable
        }
        #if canImport(CryptoKit)
        // A change to the control net can preserve the vertex count and
        // byte length but invalidates the baked shadows on those vertices.
        guard data.dropFirst(16).prefix(32).elementsEqual(SHA256.hash(data: mesh)) else {
            throw AtelierError.unavailable
        }
        #endif
        var cursor = 48
        var ranges: [Range<Int>] = []
        for variant in blocks.dropFirst() {
            let end = cursor + 4 * (common.vertexCount + variant.vertexCount)
            guard end <= data.count else { throw AtelierError.unavailable }
            ranges.append(cursor..<end)
            cursor = end
        }
        guard cursor == data.count else { throw AtelierError.unavailable }
        return ranges
    }
}

/// Stackless BVHs for settled reflections. Each leaf references triangles
/// in the quantised display mesh. The running gear is expanded once, with
/// the front axle in a separate space so it can follow the wheelbase.
struct RayIndex {
    static let width = 2048
    // Signed hit rows (including -1-row for the front axle) must remain
    // exact in an RGBA16Float hit buffer. Each address names two texels.
    static let rowLimit = 2048
    static let stride = 8  // RGBA16Sint
    private struct Tree {
        let range: Range<Int>
        let slots: Int
        let faces: Int
    }

    struct Packet {
        let bytes: Data
        let frontEnd: Int
        let limit: Int
        let facesAt: Int
        let verticesAt: Int
        var height: Int { bytes.count / (RayIndex.width * RayIndex.stride) }
    }

    private let trees: [Tree]
    private let blocks: [MeshBlock]
    private let data: Data
    private let mesh: Data
    private let common: Data
    private let lighting: Data
    let lightRanges: [Range<Int>]
    private let commonFaces: [SIMD4<Int16>]
    private let facesAt, verticesAt: Int

    private static func aligned(_ extent: Int) -> Int {
        (extent + width - 1) / width * width
    }

    init(data: Data, mesh: Data, lighting: Data, blocks: [MeshBlock]) throws {
        let count = blocks.count + 1
        var start = 48 + count * 16
        guard (3...13).contains(count), data.count >= start, lighting.count >= 48,
              data.dropFirst(16).prefix(32).elementsEqual(lighting.dropFirst(16).prefix(32)) else {
            throw AtelierError.unavailable
        }
        let entries: [Tree] = try data.withUnsafeBytes { input in
            let header = input.loadUnaligned(as: SIMD4<UInt32>.self)
            guard header == SIMD4<UInt32>(0x31525642, 1, UInt32(count), UInt32(Self.width)) else {
                throw AtelierError.unavailable
            }
            return try (0..<count).map { i in
                let entry = input.loadUnaligned(fromByteOffset: 48 + 16 * i, as: SIMD4<UInt32>.self)
                let bytes = Int(entry.y), slots = Int(entry.z), faces = Int(entry.w)
                guard Int(entry.x) == start, start + bytes <= input.count, faces > 0,
                      faces * 3 <= blocks[max(0, i-1)].indexCount, slots > 3 * faces, slots <= 7 * faces,
                      (slots - 3 * faces).isMultiple(of: 2), bytes == (slots - 3 * faces) * Self.stride + 4 * faces
                else { throw AtelierError.unavailable }
                defer { start += bytes }
                return Tree(range: start..<(start + bytes), slots: slots, faces: faces)
            }
        }
        guard start == data.count else { throw AtelierError.unavailable }
        // Fixed offsets mean the shared faces can keep their addresses
        // across cars. Indices point to pairs of attribute texels. Each
        // of three addresses has 16 low bits and five high bits in lane W.
        let variants = entries.dropFirst(2)
        let treeExtent = entries[0].slots + entries[1].slots + (variants.map(\.slots).max() ?? 0)
        let faceCount = entries[0].faces + entries[1].faces + (variants.map(\.faces).max() ?? 0)
        let faceStart = Self.aligned(treeExtent)
        let vertexStart = Self.aligned(faceStart + faceCount)
        let vertexCount = blocks[0].vertexCount + (blocks.dropFirst().map(\.vertexCount).max() ?? 0)
        guard vertexStart + vertexCount * 2 <= Self.width * Self.rowLimit else { throw AtelierError.unavailable }
        var gear = Data()
        var faces: [SIMD4<Int16>] = []
        faces.reserveCapacity(faceCount)
        for entry in entries.prefix(2) {
            try Self.append(entry, data: data, block: blocks[0], mesh: mesh, shift: 0, to: &gear,
                            facesAt: faceStart, attributeBase: vertexStart / 2, records: &faces)
        }
        self.lighting = lighting
        self.lightRanges = try MeshBlock.lightRanges(in: lighting, mesh: mesh, blocks: blocks)
        self.facesAt = faceStart
        self.verticesAt = vertexStart
        self.commonFaces = faces
        self.data = data
        self.mesh = mesh
        self.trees = entries
        self.blocks = blocks
        self.common = gear
    }

    func packet(for item: Int, wheelbase: Int) throws -> Packet {
        guard item >= 0, item < blocks.count - 1, (2500...4000).contains(wheelbase) else {
            throw AtelierError.unavailable
        }
        let body = trees[item + 2]
        let limit = common.count / Self.stride + body.slots
        let vertices = blocks[0].vertexCount + blocks[item+1].vertexCount
        let capacity = Self.aligned(verticesAt + vertices * 2) * Self.stride
        var result = Data(capacity: capacity)
        result.append(common)
        var faces = commonFaces
        faces.reserveCapacity(faces.count + body.faces)
        try Self.append(body, data: data, block: blocks[item+1], mesh: mesh,
                        shift: (3390-wheelbase) * 8, to: &result, facesAt: facesAt,
                        attributeBase: verticesAt / 2 + blocks[0].vertexCount, records: &faces)
        result.count = facesAt * Self.stride
        faces.withUnsafeBytes { result.append(contentsOf: $0) }
        result.count = capacity
        // The car's own light solution includes its running gear. Restore
        // visibility and all four light channels for every reflected vertex.
        result.withUnsafeMutableBytes { (dst: UnsafeMutableRawBufferPointer) in
            lighting.withUnsafeBytes { light in
                mesh.withUnsafeBytes { source in
                    var src = lightRanges[item].lowerBound
                    var dstOffset = verticesAt * Self.stride
                    for block in [blocks[0], blocks[item+1]] {
                        for index in 0..<block.vertexCount {
                            let offset = block.offset + index * 16
                            let v = source.loadUnaligned(fromByteOffset: offset, as: SIMD8<Int16>.self)
                            let value = light.loadUnaligned(fromByteOffset: src, as: SIMD4<UInt8>.self)
                            let a = SIMD4<Int16>(v[3], v[4], v[5], v[7])
                            let b = SIMD4<Int16>(Int16(value.x), Int16(value.y), Int16(value.z), Int16(value.w))
                            dst.storeBytes(of: a, toByteOffset: dstOffset, as: SIMD4<Int16>.self)
                            dst.storeBytes(of: b, toByteOffset: dstOffset + 8, as: SIMD4<Int16>.self)
                            dstOffset += 16
                            src += 4
                        }
                    }
                }
            }
        }
        return Packet(bytes: result, frontEnd: trees[0].slots, limit: limit,
                      facesAt: facesAt, verticesAt: verticesAt)
    }

    private static func append(_ tree: Tree, data: Data, block: MeshBlock, mesh: Data,
                               shift: Int, to destination: inout Data, facesAt: Int, attributeBase: Int,
                               records: inout [SIMD4<Int16>]) throws {
        guard block.offset >= 0, block.offset + block.size <= mesh.count else { throw AtelierError.unavailable }
        let start = destination.count
        destination.count += tree.slots * stride
        try destination.withUnsafeMutableBytes { (dst: UnsafeMutableRawBufferPointer) in
            try data.withUnsafeBytes { src in
                try mesh.withUnsafeBytes { vertices in
                    let triangles = block.offset + block.indexOffset
                    let end = tree.range.upperBound
                    var input = tree.range.lowerBound, output = start, faces = 0
                    while input < end {
                        guard input + 16 <= end, output + 16 <= dst.count else { throw AtelierError.unavailable }
                        let node = src.loadUnaligned(fromByteOffset: input, as: SIMD8<Int16>.self)
                        let count = Int(node[7])
                        dst.storeBytes(of: node, toByteOffset: output, as: SIMD8<Int16>.self)
                        input += 16
                        output += 16
                        if count < 0 {
                            let jump = Int(node[3]) + (-1 - count) * 32768
                            guard jump >= 6, output + (jump - 2) * stride <= dst.count else {
                                throw AtelierError.unavailable
                            }
                            continue
                        }
                        guard (1...7).contains(count), input + count * 4 <= end,
                              output + count * 3 * stride <= dst.count else { throw AtelierError.unavailable }
                        faces += count
                        for _ in 0..<count {
                            let first = 3 * Int(src.loadUnaligned(fromByteOffset: input, as: UInt32.self))
                            input += 4
                            guard first + 2 < block.indexCount else { throw AtelierError.unavailable }
                            let faceSlot = facesAt + records.count
                            var record = SIMD4<Int16>.zero
                            for j in 0..<3 {
                                let index = triangles + (first + j) * block.indexSize
                                let id = block.indexSize == 2
                                    ? Int(vertices.loadUnaligned(fromByteOffset: index, as: UInt16.self))
                                    : Int(vertices.loadUnaligned(fromByteOffset: index, as: UInt32.self))
                                guard id < block.vertexCount else { throw AtelierError.unavailable }
                                let v = vertices.loadUnaligned(fromByteOffset: block.offset + id * 16, as: SIMD8<Int16>.self)
                                let group = v[6] >> 5
                                let dx = group == 8 || group == 9 ? shift : 0
                                guard let x = Int16(exactly: Int(v[0]) + dx) else { throw AtelierError.unavailable }
                                let attr = attributeBase + id
                                record[j] = Int16(truncatingIfNeeded: attr)
                                record.w |= Int16((attr >> 16) << (5 * j))
                                let slot = j == 1 ? faceSlot % width : faceSlot / width
                                let texel = SIMD4<Int16>(x, v[1], v[2], j == 0 ? v[6] : Int16(slot))
                                dst.storeBytes(of: texel, toByteOffset: output, as: SIMD4<Int16>.self)
                                output += stride
                            }
                            records.append(record)
                        }
                    }
                    guard output == dst.count, faces == tree.faces else { throw AtelierError.unavailable }
                }
            }
        }
    }
}

/// One volume per assembly. X is contiguous in both WebGL and Metal.
/// The R8 field encodes signed distance. The second field packs the
/// visibility of 24 lamp regions into six RGBA slices above the wet slab.
struct AssemblyField: Sendable {
    static let reflection = AssemblyField(magic: 0x31464450, width: 224, height: 48, depth: 88, channels: 1)
    static let trackReflection = AssemblyField(magic: 0x31464450, width: 240, height: 48, depth: 88, channels: 1)
    static let floor = AssemblyField(magic: 0x324C4650, width: 512, height: 256, depth: 4, channels: 4)
    static let wet = AssemblyField(magic: 0x32545750, width: 256, height: 320, depth: 6, channels: 4)

    private let magic: UInt32
    let width: Int, height: Int, depth: Int, channels: Int

    /// Call after validating the lighting archive against the mesh.
    func ranges(in data: Data, lighting: Data, models: Int) throws -> [Range<Int>] {
        let size = width * height * depth * channels
        guard (1...11).contains(models), data.count == 52 + models * size, lighting.count >= 48 else {
            throw AtelierError.unavailable
        }
        let header = data.withUnsafeBytes { $0.loadUnaligned(as: SIMD4<UInt32>.self) }
        let slices = data.withUnsafeBytes { $0.loadUnaligned(fromByteOffset: 16, as: UInt32.self) }
        guard header == SIMD4<UInt32>(magic, UInt32(models), UInt32(width), UInt32(height)),
              slices == UInt32(depth),
              data.dropFirst(20).prefix(32).elementsEqual(lighting.dropFirst(16).prefix(32)) else {
            throw AtelierError.unavailable
        }
        return (0..<models).map { index in
            let start = 52 + index * size
            return start..<(start + size)
        }
    }
}
