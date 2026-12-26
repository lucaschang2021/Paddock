import Foundation
import XCTest
#if canImport(Metal) && os(macOS)
import Metal
#endif

/// The app shares one generated library between two differently sized paint tables.
final class AtelierMaterialTests: XCTestCase {
    private let project = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()

    private func shader() throws -> String {
        try String(contentsOf: project.appendingPathComponent("Paddock/UI/Atelier.metal"), encoding: .utf8)
    }

    func testGeneratedLibraryUsesTheLoadedEdition() throws {
        let source = try shader()
        let compact = source.filter { !$0.isWhitespace }
        for token in ["#defineFILM_ROWSfloat(opticalResponse.get_height())",
                      "#defineIS_TRACK(atlas.get_width()>2048u)",
                      "circuitMeasured=IS_TRACK&&FILM_ROWS>500.",
                      "floatid=circuitFinish(p,pigment,primary,mat,recipe,team,race)",
                      "if(circuitMeasured)dyeIndex=id",
                      "circuitMeasured?480.5+dyeIndex:240.5",
                      "settings.w,settings.y,footprint,angular",
                      "wakeShadow(p,r,coneWidth(min(rough,clear),angular),team,IS_TRACK)",
                      "if(trackEdition){"] {
            XCTAssertTrue(compact.contains(token), "Missing shared paint path \(token)")
        }
        for (path, rows) in [("Atelier.coat", 257), ("Track/Atelier.coat", 516)] {
            let url = project.appendingPathComponent("Paddock/Resources/" + path)
            XCTAssertEqual(try Data(contentsOf: url).count, 64 * rows * 5 * 8)
        }
    }

    #if canImport(Metal) && os(macOS)
    private struct Sample {
        let label: String
        let pointAndPart: SIMD4<Float>
        let pigmentAndRecipe: SIMD4<Float>
        let teamAndRace: SIMD2<Float>
        let expected: UInt32

        init(_ name: String, _ part: SIMD4<Float>, _ pigment: SIMD4<Float>, _ team: SIMD2<Float>, _ id: UInt32) {
            label = name
            pointAndPart = part
            pigmentAndRecipe = pigment
            teamAndRace = team
            expected = id
        }
    }

    // Keep positions and pigment samples independent of the shader's classification logic.
    private let cases: [Sample] = [
        Sample("W17 silver", SIMD4(0.24, 0.46, 0.58, 1), SIMD4(0.776, 0.78, 0.784, 2), SIMD2(0, 1), 10),
        Sample("SF-26 paint", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.82, 0.069, 0.091, 2), SIMD2(1, 1), 11),
        Sample("MCL40 papaya", SIMD4(0.24, 0.46, 0.58, 3), SIMD4(1, 0.405, 0.01, 1), SIMD2(2, 1), 1),
        Sample("RB22 gloss", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.07, 0.18, 0.49, 2), SIMD2(3, 1), 6),
        Sample("AMR26 paint", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.012, 0.349, 0.306, 2), SIMD2(4, 1), 12),
        Sample("A526 blue", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.047, 0.259, 0.604, 2), SIMD2(5, 1), 14),
        Sample("FW48 blue", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.086, 0.271, 0.85, 2), SIMD2(6, 1), 13),
        Sample("VCARB 03 blue", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.036, 0.126, 0.548, 3), SIMD2(7, 1), 6),
        Sample("VF-26 red", SIMD4(0.24, 0.46, 0.58, 3), SIMD4(0.827, 0.055, 0.037, 3), SIMD2(8, 1), 0),
        Sample("R26 silver", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.705, 0.712, 0.73, 2), SIMD2(9, 1), 10),
        Sample("MAC-26 graphite", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.194, 0.196, 0.211, 3), SIMD2(10, 1), 6),
        Sample("W17 turquoise", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.02, 0.826, 0.747, 2), SIMD2(0, 1), 16),
        Sample("W17 nose ink", SIMD4(-1.7, 0.534, 0.031, 1), SIMD4(0.056, 0.056, 0.056, 2), SIMD2(0, 1), 9),
        Sample("RB22 painted sun", SIMD4(0.24, 0.46, 0.58, 1), SIMD4(0.946, 0.684, 0.014, 2), SIMD2(3, 1), 0),
        Sample("RB22 red print", SIMD4(0.24, 0.46, 0.58, 3), SIMD4(0.784, 0.095, 0.034, 2), SIMD2(3, 1), 18),
        Sample("RB22 white print", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.989, 0.989, 0.989, 2), SIMD2(3, 1), 7),
        Sample("RB22 side return", SIMD4(0.26, 0.157, 0.546, 2), SIMD4(0.052, 0.138, 0.315, 2), SIMD2(3, 1), 17),
        Sample("RB22 exposed fin", SIMD4(0.24, 0.46, 0.58, 9), SIMD4(0.06, 0.088, 0.109, 2), SIMD2(3, 1), 8),
        Sample("RB22 floor", SIMD4(0.24, 0.46, 0.58, 10), SIMD4(0.06, 0.088, 0.109, 2), SIMD2(3, 1), 17),
        Sample("RB22 mirror", SIMD4(0.24, 0.46, 0.58, 18), SIMD4(0.057, 0.086, 0.088, 2), SIMD2(3, 1), 8),
        Sample("R26 red field", SIMD4(0.711, 0.492, 0.711, 2), SIMD4(0.928, 0.012, 0.012, 2), SIMD2(9, 1), 11),
        Sample("R26 wordmark", SIMD4(0.271, 0.488, 0.616, 2), SIMD4(0.08, 0.08, 0.08, 2), SIMD2(9, 1), 9),
        Sample("R26 nose transfer", SIMD4(-2.641, 0.311, 0.11, 1), SIMD4(0.918, 0.06, 0.08, 2), SIMD2(9, 1), 18),
        Sample("RB22 alternate finish", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.07, 0.18, 0.49, 2), SIMD2(3, 0), 2)
    ]

    func testTrackMaterialRoutingOnAvailableMetalDevice() throws {
        guard let device = MTLCreateSystemDefaultDevice() else {
            throw XCTSkip("Host has no Metal device. Source and resource checks still run.")
        }
        let program = try shader() + """

        kernel void atelierProbe(device const float4 *inputs [[buffer(0)]],
                                 device uint4 *result [[buffer(1)]],
                                 texture2d<float> atlas [[texture(0)]],
                                 texture3d<float> opticalResponse [[texture(1)]],
                                 uint i [[thread_position_in_grid]]) {
            float4 p = inputs[3*i], ink = inputs[3*i+1], team = inputs[3*i+2];
            float id = circuitFinish(p.xyz, ink.xyz, float3(.776f,.78f,.784f), p.w, ink.w, team.x, team.y);
            float row = (480.5f + id) / FILM_ROWS;
            float coating = FILM_TABLE(float3(32.5f/64.f,row,.5f)).x;
            result[i] = uint4(uint(id), uint(FILM_ROWS), uint(IS_TRACK), uint(as_type<ushort>(half(coating))));
        }
        """
        let library = try device.makeLibrary(source: program, options: nil)
        let fn = try XCTUnwrap(library.makeFunction(name: "atelierProbe"))
        let pipeline = try device.makeComputePipelineState(function: fn)
        let atlas = try XCTUnwrap(device.makeTexture(descriptor: .texture2DDescriptor(
            pixelFormat: .r8Unorm, width: 4096, height: 1, mipmapped: false)))
        let desc = MTLTextureDescriptor()
        desc.textureType = .type3D
        desc.pixelFormat = .rgba16Float
        desc.width = 64
        desc.height = 516
        desc.depth = 5
        desc.storageMode = device.hasUnifiedMemory ? .shared : .managed
        desc.usage = .shaderRead
        let volume = try XCTUnwrap(device.makeTexture(descriptor: desc))
        let raw = try Data(contentsOf: project.appendingPathComponent("Paddock/Resources/Track/Atelier.coat"))
        guard raw.count == 64 * 516 * 5 * 8 else { return XCTFail("Invalid optical volume") }
        raw.withUnsafeBytes { (bytes: UnsafeRawBufferPointer) in
            volume.replace(region: MTLRegionMake3D(0, 0, 0, 64, 516, 5), mipmapLevel: 0, slice: 0,
                           withBytes: bytes.baseAddress!, bytesPerRow: 64 * 8, bytesPerImage: 516 * 64 * 8)
        }
        let samples = cases.flatMap { item in
            [item.pointAndPart, item.pigmentAndRecipe, SIMD4<Float>(item.teamAndRace.x, item.teamAndRace.y, 0, 0)]
        }
        let output = try XCTUnwrap(device.makeBuffer(length: MemoryLayout<SIMD4<UInt32>>.stride * cases.count,
                                                     options: .storageModeShared))
        let queue = try XCTUnwrap(device.makeCommandQueue())
        let command = try XCTUnwrap(queue.makeCommandBuffer())
        let encoder = try XCTUnwrap(command.makeComputeCommandEncoder())
        encoder.setComputePipelineState(pipeline)
        samples.withUnsafeBytes { encoder.setBytes($0.baseAddress!, length: $0.count, index: 0) }
        encoder.setBuffer(output, offset: 0, index: 1)
        encoder.setTexture(atlas, index: 0)
        encoder.setTexture(volume, index: 1)
        encoder.dispatchThreadgroups(MTLSize(width: cases.count, height: 1, depth: 1),
                                     threadsPerThreadgroup: MTLSize(width: 1, height: 1, depth: 1))
        encoder.endEncoding()
        command.commit()
        command.waitUntilCompleted()
        if let error = command.error { throw error }
        XCTAssertEqual(command.status, .completed)
        let results = output.contents().bindMemory(to: SIMD4<UInt32>.self, capacity: cases.count)
        for (index, item) in cases.enumerated() {
            let value = results[index]
            XCTAssertEqual(value.x, item.expected, item.label)
            XCTAssertEqual(value.y, 516, item.label)
            XCTAssertEqual(value.z, 1, item.label)
            let offset = ((2 * 516 + 480 + Int(item.expected)) * 64 + 32) * 8
            let expected = Int(raw[offset]) + 256 * Int(raw[offset + 1])
            XCTAssertLessThanOrEqual(abs(Int(value.w) - expected), 2, item.label)
        }
    }
    #endif
}
