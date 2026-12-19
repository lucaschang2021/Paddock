import Foundation

/// Local display studies only. The row is shared by the mesh directory, print atlas and shaders.
struct CarStudy: Decodable, Identifiable {
    let id, team, year, code, base, second, trim, special, number, signature: String
    let row, wheelbase, sweep, wingHeight, wingBow, finish, gloss: Int
    static let finishes = ["高光清漆", "丝缎哑光", "金属银粉", "珍珠釉", "双色变色漆", "液态铬"]
    static let finishSamples = ["enamel", "satin", "metal", "pearl", "flip", "chrome"]

    static func decode(_ data: Data) throws -> [CarStudy] {
        let cars = try JSONDecoder().decode([CarStudy].self, from: data)
        guard !cars.isEmpty, cars.count <= 11, Set(cars.map(\.id)).count == cars.count,
              cars.enumerated().allSatisfy({ index, car in
                  car.row == index && finishes.indices.contains(car.finish) &&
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
}
