import Foundation
#if canImport(CryptoKit)
import CryptoKit
#endif

/// Local display studies only. The row is shared by the mesh directory, print atlas and shaders.
struct CarStudy: Decodable, Identifiable {
    struct Closeup: Decodable, Hashable {
        let yaw, pitch, span: Float
        let centre: [Float]
        var valid: Bool {
            centre.count == 3 && centre.allSatisfy { abs($0) <= 4 } &&
            abs(yaw) <= .pi && abs(pitch) < .pi / 2 && (1...3).contains(span)
        }
    }
    let closeup: Closeup
    struct Mix: Decodable, Hashable {
        let name, color: String
        let recipe, gloss: Int

        func paint(special: Bool) -> PaintChoice {
            PaintChoice(special: special, color: color, gloss: Double(gloss) / 100, recipe: recipe)
        }
    }
    let swatches: [String]
    let mixes: [Mix]
    let id, team, year, code, base, second, trim, special, number, signature: String
    let row, wheelbase, sweep, wingHeight, wingBow, finish, gloss: Int
    static let finishes = ["高光清漆", "丝缎哑光", "金属银粉", "珍珠釉", "双色变色漆", "液态铬"]
    static let finishSamples = ["enamel", "satin", "metal", "pearl", "flip", "chrome"]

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

    static func decode(_ data: Data) throws -> [CarStudy] {
        let cars = try JSONDecoder().decode([CarStudy].self, from: data)
        guard !cars.isEmpty, cars.count <= 11, Set(cars.map(\.id)).count == cars.count,
              cars.enumerated().allSatisfy({ index, car in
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

/// One volume per assembly. X is contiguous in both WebGL and Metal.
/// The R8 field encodes signed distance. The second field packs the
/// visibility of 24 lamp regions into six RGBA slices above the wet slab.
struct AssemblyField: Sendable {
    static let reflection = AssemblyField(magic: 0x31464450, width: 224, height: 48, depth: 88, channels: 1)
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
