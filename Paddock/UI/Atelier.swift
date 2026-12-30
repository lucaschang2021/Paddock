import SwiftUI
import MetalKit
import simd
#if targetEnvironment(simulator)
import OSLog
#endif

private extension AtelierSeries {
    private static let trackCars = (try? AtelierSeries.track.catalogue()) ?? []
    private static let studioCars = (try? AtelierSeries.studio.catalogue()) ?? []
    private static let trackAlbums = trackCars.map { AtelierAlbum(series: .track, car: $0) }
    private static let studioAlbums = studioCars.map { AtelierAlbum(series: .studio, car: $0) }
    func album(at index: Int) -> AtelierAlbum {
        self == .track ? Self.trackAlbums[index] : Self.studioAlbums[index]
    }
    var grid: [CarStudy] { self == .track ? Self.trackCars : Self.studioCars }
    var name: LocalizedStringKey { self == .track ? "赛道版" : "创意版" }
}

private extension CarStudy {
    static func rgb(_ hex: String) -> SIMD4<Float> {
        let v = UInt32(hex, radix: 16) ?? 0
        return SIMD4(Float((v >> 16) & 255)/255, Float((v >> 8) & 255)/255, Float(v & 255)/255, 1)
    }
    static func swatch(_ hex: String) -> Color {
        let c = rgb(hex)
        return Color(red: Double(c.x), green: Double(c.y), blue: Double(c.z))
    }
}

private struct OrbitCamera {
    var yaw: Float = -0.733
    var pitch: Float = 0.318
    var zoom: Float = 1.015
    var center = SIMD3<Float>(-0.268, 0.408, 0)
    static let presets: [OrbitCamera] = [
        .init(), .init(yaw: 0, pitch: 0, zoom: 1.05, center: SIMD3(-0.08, 0.46, 0)),
        .init(yaw: 0, pitch: .pi/2, zoom: 1.045, center: SIMD3(-0.08, 0.38, 0)),
        .init(yaw: -.pi/2, pitch: 1.034, zoom: 3.87, center: SIMD3(-2.356, 0.172, 0)),
        .init(yaw: 0, pitch: .pi/2, zoom: 4.27*1.6/2.37, center: SIMD3(0.44, 0.51, 0)),
        .init(yaw: -.pi/2, pitch: -0.00285, zoom: 2.67, center: SIMD3(-1.62, 0.468, 0)),
        .init(yaw: .pi/2, pitch: 0.136, zoom: 1.895, center: SIMD3(0.3, 0.41, 0)),
        .init(yaw: 0, pitch: -.pi/2, zoom: 1.01, center: SIMD3(-0.08, 0.4, 0)),
        .init(yaw: -1.03, pitch: 0.448, zoom: 3.85, center: SIMD3(-0.32, 0.477, 0.449)),
        .init(yaw: -0.27, pitch: 0.116, zoom: 5.25, center: SIMD3(-1.645, 0.348, 0.86)),
        .init(yaw: -0.68, pitch: 0.45, zoom: 0.71, center: SIMD3(-0.18, 0.49, 0))
    ]
    static func preset(_ index: Int, series: AtelierSeries) -> OrbitCamera {
        guard series == .track else { return presets[index] }
        switch index {
        case 0: return .init(zoom: 1)
        case 1: return .init(yaw: 0, pitch: 0, zoom: 1, center: SIMD3(-0.22, 0.48, 0))
        case 2: return .init(yaw: 0, pitch: .pi/2, zoom: 1, center: SIMD3(-0.22, 0.38, 0))
        case 3: return .init(yaw: -.pi/2, pitch: 1.034, zoom: 3.73, center: SIMD3(-2.456, 0.186, 0))
        case 4: return .init(yaw: 0, pitch: .pi/2 - 0.073, zoom: 4.27*1.6/2.339, center: SIMD3(0.421, 0.655, 0.021))
        case 5: return .init(yaw: -.pi/2, pitch: 0.01525914, zoom: 5.96 / 2.172, center: SIMD3(-1.62, 0.404, 0))
        default: return presets[index]
        }
    }

    var radial: SIMD3<Float> { SIMD3(sin(yaw)*cos(pitch), sin(pitch), cos(yaw)*cos(pitch)) }
    var right: SIMD3<Float> { SIMD3(cos(yaw), 0, -sin(yaw)) }

    // The 6 finish studies share one short camera in vehicle coordinates.
    // Its physical offset matters at this scale, especially on the mirror housing.
    static let paintOffset = SIMD3<Float>(-1.403, 2.171, 1.799)
    static var sidepod: OrbitCamera {
        let v = paintOffset
        return OrbitCamera(yaw: atan2(v.x, v.z), pitch: asin(v.y / simd_length(v)),
                           zoom: 5.96 / 1.43, center: SIMD3(0.013, 0.589, 0.421))
    }

    static func feature(of car: CarStudy) -> OrbitCamera {
        let detail = car.closeup
        return OrbitCamera(yaw: detail.yaw, pitch: detail.pitch, zoom: 5.96 / detail.span,
                           center: SIMD3(detail.centre[0], detail.centre[1], detail.centre[2]))
    }

    func span(aspect: Float, preset: Int) -> Float {
        let height: Float
        switch preset {
        case 4: height = 4.27
        case 5: height = 3.44
        case 6: height = 3.32
        case 9: height = 5.24
        case 11, 12: height = 5.96 / 1.6
        default: height = 2.93 + 1.88 * abs(sin(pitch)*sin(yaw))
        }
        return max(5.96, aspect * height) / zoom
    }
}

private struct OrbitUniforms {
    var eye, focus, axis, settings, base, secondary, trim, geometry: SIMD4<Float>
    var stage = SIMD4<Float>.zero
    var inspection = SIMD4<Float>.zero
    var tracing = SIMD4<Float>.zero
}

private struct ReflectionCamera: Equatable {
    let eye, focus, axis: SIMD4<Float>
    let item: Int
    let bodywork: AtelierBodywork
}

private struct MeshBuffer {
    let buffer: MTLBuffer
    let block: MeshBlock

    init(device: MTLDevice, data: Data, block: MeshBlock) throws {
        guard block.validIndices(in: data),
              let storage = data.withUnsafeBytes({ bytes -> MTLBuffer? in
                  guard let pointer = bytes.baseAddress else { return nil }
                  return device.makeBuffer(bytes: pointer.advanced(by: block.offset),
                                           length: block.size, options: .storageModeShared)
              }) else { throw AtelierError.unavailable }
        self.block = block
        buffer = storage
    }

    func encode(_ encoder: MTLRenderCommandEncoder) {
        encoder.setVertexBuffer(buffer, offset: 0, index: 0)
        encoder.drawIndexedPrimitives(type: .triangle, indexCount: block.indexCount,
            indexType: block.indexSize == 2 ? .uint16 : .uint32, indexBuffer: buffer,
            indexBufferOffset: block.indexOffset)
    }
}

// Every render state in this set uses the same immutable car row.
private struct CarProgram {
    let row: Int
    let main: MTLRenderPipelineState
    let mirror, radiance, intersections: MTLRenderPipelineState?
}

/// The loader finishes every write before handing these Metal resources
/// to the renderer. After that, all render passes only read from them.
private struct CarAssembly: @unchecked Sendable {
    let program: CarProgram
    let bodywork: AtelierBodywork
    let common, model: MeshBuffer
    let atlas, floorLight, carField, wetLamps, rayMap: MTLTexture
    let lightBuffer: MTLBuffer
    let rayBounds: SIMD4<Float>
}

/// Serialise PNG decoding and ray expansion, including during rapid taps.
/// A second 4K plate must not start decoding while a cancelled one is in flight.
private actor AssemblyLoader {
    private let device: MTLDevice
    private let series: AtelierSeries
    private let grid: [CarStudy]
    private let sampleCount: Int
    private var recent: [CarProgram] = []
    private var archives: AtelierArchives?
    private var common: MeshBuffer?
    private var currentPlate: (row: Int, texture: MTLTexture)?

    init(device: MTLDevice, series: AtelierSeries, grid: [CarStudy], sampleCount: Int) {
        self.device = device
        self.series = series
        self.grid = grid
        self.sampleCount = sampleCount
    }

    // Pipelines depend on livery coordinates, not the selected inspection
    // light, paint finish, camera or the removable Bahrain hardware.
    private func program(for row: Int) throws -> CarProgram {
        if let cached = recent.first(where: { $0.row == row }) { return cached }
        guard let library = device.makeDefaultLibrary() else { throw AtelierError.unavailable }
        #if targetEnvironment(simulator)
        let log = Logger(subsystem: "app.paddock.ios", category: "AtelierFrame")
        log.notice("Specialize paint row \(row, privacy: .public)")
        #endif
        let descriptor = MTLRenderPipelineDescriptor()
        let constants = MTLFunctionConstantValues()
        var model = Float(row), track = series == .track
        constants.setConstantValue(&model, type: .float, index: 0)
        constants.setConstantValue(&track, type: .bool, index: 1)
        let fragment = try library.makeFunction(name: "paddockCarFragment", constantValues: constants)
        descriptor.vertexFunction = library.makeFunction(name: "paddockCarVertex")
        descriptor.fragmentFunction = fragment
        descriptor.colorAttachments[0].pixelFormat = .bgra8Unorm
        descriptor.depthAttachmentPixelFormat = .depth32Float
        descriptor.rasterSampleCount = 1
        let reflectionPipeline = try device.makeRenderPipelineState(descriptor: descriptor)
        // The RGB target stores linear light. During orbit A holds focal
        // depth, and at rest it records the coverage of the return ray.
        descriptor.colorAttachments[0].pixelFormat = .rgba16Float
        try Task.checkCancellation()
        let localPipeline = try? device.makeRenderPipelineState(descriptor: descriptor)
        var rayPipeline: MTLRenderPipelineState?
        if localPipeline != nil,
           series.archive("rays") != nil,
           let shader = library.makeFunction(name: "paddockRayFragment") {
            descriptor.fragmentFunction = shader
            descriptor.colorAttachments[1].pixelFormat = .rgba16Float
            rayPipeline = try? device.makeRenderPipelineState(descriptor: descriptor)
            descriptor.colorAttachments[1].pixelFormat = .invalid
            descriptor.fragmentFunction = fragment
        }
        descriptor.colorAttachments[0].pixelFormat = .bgra8Unorm
        // The main pass draws back to front. The empty set sits at the far
        // depth and the floor carries premultiplied reflection and shadow.
        descriptor.rasterSampleCount = sampleCount
        let attachment = descriptor.colorAttachments[0]!
        attachment.isBlendingEnabled = true
        attachment.sourceRGBBlendFactor = .one
        attachment.destinationRGBBlendFactor = .oneMinusSourceAlpha
        attachment.sourceAlphaBlendFactor = .one
        attachment.destinationAlphaBlendFactor = .oneMinusSourceAlpha
        try Task.checkCancellation()
        let pipeline = try device.makeRenderPipelineState(descriptor: descriptor)
        let result = CarProgram(row: row, main: pipeline, mirror: reflectionPipeline,
                                radiance: localPipeline, intersections: rayPipeline)
        if recent.count == 3 { recent.removeFirst() }
        recent.append(result)
        #if targetEnvironment(simulator)
        log.notice("Paint row \(row, privacy: .public) ready")
        #endif
        return result
    }

    private func plate(for car: CarStudy) throws -> MTLTexture {
        let row = series == .track ? car.row : 0
        if let currentPlate, currentPlate.row == row { return currentPlate.texture }
        currentPlate = nil
        guard let url = series.artwork(for: car) else { throw AtelierError.unavailable }
        let plate = try MTKTextureLoader(device: device).newTexture(URL: url, options: [
            .SRGB: false, .generateMipmaps: true, .origin: MTKTextureLoader.Origin.topLeft,
            .textureUsage: NSNumber(value: MTLTextureUsage.shaderRead.rawValue),
            .textureStorageMode: NSNumber(value: MTLStorageMode.private.rawValue)
        ])
        guard plate.width == (series == .track ? 4096 : 2048),
              plate.height == (series == .track ? 3072 : 2048) else { throw AtelierError.unavailable }
        currentPlate = (row, plate)
        return plate
    }

    func assemble(_ item: Int, bodywork: AtelierBodywork) throws -> CarAssembly {
        try Task.checkCancellation()
        return try autoreleasepool {
            guard grid.indices.contains(item) else { throw AtelierError.unavailable }
            let car = grid[item]
            if case .fitted(let kit) = bodywork, series.kit(for: car) != kit {
                throw AtelierError.unavailable
            }
            let shaders = try program(for: car.row)
            try Task.checkCancellation()
            if archives?.bodywork != bodywork {
                common = nil
                archives = nil
                let files = try AtelierArchives(series: series, grid: grid, bodywork: bodywork,
                                                 useRays: shaders.intersections != nil)
                try Task.checkCancellation()
                common = try MeshBuffer(device: device, data: files.mesh, block: files.blocks[0])
                archives = files
            }
            try Task.checkCancellation()
            guard let common, let files = archives else { throw AtelierError.unavailable }
            let index = try files.modelIndex(for: item)
            let range = files.lightRanges[index]
            let storage = files.light.withUnsafeBytes { bytes -> MTLBuffer? in
                guard let address = bytes.baseAddress else { return nil }
                return device.makeBuffer(bytes: address.advanced(by: range.lowerBound),
                                         length: range.count, options: .storageModeShared)
            }
            guard let storage else { throw AtelierError.unavailable }
            // Keep only the active assembly on the GPU. A fresh texture
            // protects the last frame of the old car if it is still in flight.
            func upload(_ field: AssemblyField, data: Data, range: Range<Int>) throws -> MTLTexture {
                let volume = MTLTextureDescriptor()
                volume.textureType = .type3D
                volume.pixelFormat = field.channels == 4 ? .rgba8Unorm : .r8Unorm
                volume.width = field.width
                volume.height = field.height
                volume.depth = field.depth
                volume.usage = .shaderRead
                guard let texture = device.makeTexture(descriptor: volume) else { throw AtelierError.unavailable }
                let stride = field.width * field.channels
                try data.withUnsafeBytes { source in
                    guard let base = source.baseAddress else { throw AtelierError.unavailable }
                    let region = MTLRegionMake3D(0, 0, 0, field.width, field.height, field.depth)
                    texture.replace(region: region, mipmapLevel: 0, slice: 0,
                                    withBytes: base.advanced(by: range.lowerBound),
                                    bytesPerRow: stride, bytesPerImage: stride * field.height)
                }
                return texture
            }
            let field = try upload(series.reflection, data: files.field, range: files.fieldRanges[index])
            let ground = try upload(.floor, data: files.shade, range: files.floorRanges[index])
            let lamps = try upload(.wet, data: files.wet, range: files.wetRanges[index])
            var map: MTLTexture?
            var bounds = SIMD4<Float>.zero
            try Task.checkCancellation()
            if let rayIndex = files.rays, let packet = try? rayIndex.packet(for: index, wheelbase: car.wheelbase) {
                try Task.checkCancellation()
                let shape = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .rgba16Sint,
                    width: RayIndex.width, height: packet.height, mipmapped: false)
                shape.usage = .shaderRead
                map = device.makeTexture(descriptor: shape)
                if let map {
                    try packet.bytes.withUnsafeBytes { bytes in
                        guard let address = bytes.baseAddress else { throw AtelierError.unavailable }
                        map.replace(region: MTLRegionMake2D(0, 0, RayIndex.width, packet.height),
                                    mipmapLevel: 0, withBytes: address, bytesPerRow: RayIndex.width * RayIndex.stride)
                    }
                    bounds = SIMD4(Float(packet.frontEnd), Float(packet.limit), Float(3390-car.wheelbase)/1000, 0)
                }
            }
            if map == nil {
                // Bind a compatible integer texture for the fallback shader.
                // A zero bound count disables traversal on this device.
                let empty = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .rgba16Sint,
                    width: 1, height: 1, mipmapped: false)
                empty.usage = .shaderRead
                map = device.makeTexture(descriptor: empty)
            }
            guard let map else { throw AtelierError.unavailable }
            let model = try MeshBuffer(device: device, data: files.mesh, block: files.blocks[index + 1])
            try Task.checkCancellation()
            let atlas = try plate(for: car)
            try Task.checkCancellation()
            return CarAssembly(program: shaders, bodywork: bodywork, common: common, model: model, atlas: atlas, floorLight: ground,
                               carField: field, wetLamps: lamps, rayMap: map,
                               lightBuffer: storage, rayBounds: bounds)
        }
    }
}

@MainActor
private final class ModelStage: MTKView {
    private var series = AtelierSeries.track
    private var grid: [CarStudy] { series.grid }
    private var queue: MTLCommandQueue?
    private struct Selection {
        let item, preset, sequence: Int
        let bodywork: AtelierBodywork
        let finish: PaintChoice
        let spin: Bool
    }

    private var loader: AssemblyLoader?
    private var loading: Task<Void, Never>?
    private var pending: Selection?
    private var generation = 0
    private var assembly: CarAssembly?
    private let indicator = UIActivityIndicatorView(style: .medium)
    var failed: ((AtelierBodywork) -> Void)?
    private var coneTarget: MTLTexture?
    private var triangleTarget: MTLTexture?
    private var cachedCamera: ReflectionCamera?
    private var backdropTextures: [MTLTexture?] = []
    var darkStudio = false
    var inspectionPosition: Float?
    private var reflectionTarget: MTLTexture?
    private var localTarget: MTLTexture?
    private var reflectionDepth: MTLTexture?
    private var depthState: MTLDepthStencilState?

    private var probe: MTLTexture?
    private var displayLook: MTLTexture?
    private var opticalResponse: MTLTexture?

    private var item = -1
    private var camera = 0
    private var freeCamera = false
    private var finish = PaintChoice()
    private var orbit = OrbitCamera()
    private var sequence = -1
    private var fitOnDraw = false
    private var previousTime: CFTimeInterval = 0
    private var rotating = false
    var manipulated: (() -> Void)?
    var reset: (() -> Void)?

    func prepare(series: AtelierSeries) throws {
        self.series = series
        guard let device,
              let commands = device.makeCommandQueue(),
              let lighting = series.archive("ibl"),
              let colour = series.archive("look"),
              let optical = series.coating()
        else { throw AtelierError.unavailable }
        queue = commands

        let radiance = try Data(contentsOf: lighting, options: .mappedIfSafe)
        let levels = MTLTextureDescriptor.texture2DDescriptor(
            pixelFormat: .rgba8Unorm, width: 1024, height: 512, mipmapped: true)
        levels.mipmapLevelCount = 8
        levels.usage = .shaderRead
        guard let environment = device.makeTexture(descriptor: levels) else { throw AtelierError.unavailable }
        try radiance.withUnsafeBytes { source in
            guard let bytes = source.baseAddress else { throw AtelierError.unavailable }
            var offset = 0
            for i in 0..<8 {
                let w = 1024 >> i, h = 512 >> i
                guard offset + w*h*4 <= source.count else { throw AtelierError.unavailable }
                environment.replace(region: MTLRegionMake2D(0, 0, w, h), mipmapLevel: i,
                                    withBytes: bytes.advanced(by: offset), bytesPerRow: w*4)
                offset += w*h*4
            }
            guard offset == source.count else { throw AtelierError.unavailable }
        }
        probe = environment
        let table = try Data(contentsOf: colour, options: .mappedIfSafe)
        let edge = 32
        let cube = MTLTextureDescriptor()
        cube.textureType = .type3D
        cube.pixelFormat = .rgba8Unorm
        cube.width = edge
        cube.height = edge
        cube.depth = edge
        cube.usage = .shaderRead
        guard table.count == edge * edge * edge * 4, let transform = device.makeTexture(descriptor: cube)
        else { throw AtelierError.unavailable }
        try table.withUnsafeBytes { source in
            guard let bytes = source.baseAddress else { throw AtelierError.unavailable }
            transform.replace(region: MTLRegionMake3D(0, 0, 0, edge, edge, edge), mipmapLevel: 0, slice: 0,
                              withBytes: bytes, bytesPerRow: edge * 4, bytesPerImage: edge * edge * 4)
        }
        displayLook = transform
        let coefficients = try Data(contentsOf: optical.url, options: .mappedIfSafe)
        let panel = MTLTextureDescriptor()
        panel.textureType = .type3D
        panel.pixelFormat = .rgba16Float
        panel.width = 64
        panel.height = optical.height
        panel.depth = 5
        panel.usage = .shaderRead
        let pitch = panel.width * 8
        guard coefficients.count == pitch * panel.height * panel.depth,
              let response = device.makeTexture(descriptor: panel) else { throw AtelierError.unavailable }
        try coefficients.withUnsafeBytes { source in
            guard let bytes = source.baseAddress else { throw AtelierError.unavailable }
            response.replace(region: MTLRegionMake3D(0, 0, 0, panel.width, panel.height, panel.depth),
                             mipmapLevel: 0, slice: 0, withBytes: bytes,
                             bytesPerRow: pitch, bytesPerImage: pitch * panel.height)
        }
        opticalResponse = response
        isOpaque = false
        layer.isOpaque = false
        backgroundColor = .clear
        isPaused = true
        enableSetNeedsDisplay = true
        preferredFramesPerSecond = 30
        clearColor = MTLClearColorMake(0, 0, 0, 0)
        colorPixelFormat = .bgra8Unorm
        depthStencilPixelFormat = .depth32Float
        #if targetEnvironment(simulator)
        autoResizeDrawable = false
        sampleCount = 1
        frameLog.notice("Preparing the Metal passes")
        #else
        sampleCount = device.supportsTextureSampleCount(4) ? 4 : 1
        #endif
        let backdropLoader = MTKTextureLoader(device: device)
        backdropTextures = ["hero-stage", "front-stage"].map { key in
            guard let url = Bundle.main.url(forResource: key, withExtension: "jpg",
                                             subdirectory: "AtelierStills") else { return nil }
            return try? backdropLoader.newTexture(URL: url, options: [
                .SRGB: false, .generateMipmaps: true, .origin: MTKTextureLoader.Origin.topLeft
            ])
        }
        let depth = MTLDepthStencilDescriptor()
        depth.depthCompareFunction = .less
        depth.isDepthWriteEnabled = true
        depthState = device.makeDepthStencilState(descriptor: depth)
        guard depthState != nil else { throw AtelierError.unavailable }
        let pan = UIPanGestureRecognizer(target: self, action: #selector(drag(_:)))
        pan.maximumNumberOfTouches = 2
        addGestureRecognizer(pan)
        addGestureRecognizer(UIPinchGestureRecognizer(target: self, action: #selector(pinch(_:))))
        let tap = UITapGestureRecognizer(target: self, action: #selector(restore))
        tap.numberOfTapsRequired = 2
        addGestureRecognizer(tap)
        isAccessibilityElement = true
        accessibilityLabel = AppLanguage.text("三维赛车")
        accessibilityHint = AppLanguage.text("单指旋转，双指缩放或平移，轻点两下复位")
        accessibilityIdentifier = "atelier-stage"
        indicator.translatesAutoresizingMaskIntoConstraints = false
        indicator.hidesWhenStopped = true
        addSubview(indicator)
        NSLayoutConstraint.activate([
            indicator.centerXAnchor.constraint(equalTo: centerXAnchor),
            indicator.centerYAnchor.constraint(equalTo: centerYAnchor)
        ])
        #if targetEnvironment(simulator)
        frameLog.notice("Stage textures ready")
        #endif
        loader = AssemblyLoader(device: device, series: series, grid: grid, sampleCount: sampleCount)
    }

    func apply(_ item: Int, _ finish: PaintChoice, bodywork: AtelierBodywork, preset: Int, sequence: Int, spin: Bool) {
        guard let loader else { return }
        let request = Selection(item: item, preset: preset, sequence: sequence,
                                bodywork: bodywork, finish: finish, spin: spin)
        if item == self.item, assembly?.bodywork == bodywork {
            display(request)
            return
        }
        let alreadyLoading = pending?.item == item && pending?.bodywork == bodywork
        pending = request
        // Gestures on the controls during loading update the desired camera
        // or finish without restarting work on the same vehicle.
        guard !alreadyLoading else { return }
        generation += 1
        let revision = generation
        loading?.cancel()
        assembly = nil
        cachedCamera = nil
        accessibilityValue = nil
        rotating = false
        isPaused = true
        enableSetNeedsDisplay = true
        isUserInteractionEnabled = false
        indicator.startAnimating()
        setNeedsDisplay()
        loading = Task(priority: .userInitiated) { @MainActor [weak self] in
            do {
                let result = try await loader.assemble(item, bodywork: bodywork)
                try Task.checkCancellation()
                guard let self, self.generation == revision, let latest = self.pending else { return }
                self.assembly = result
                self.loading = nil
                self.pending = nil
                self.indicator.stopAnimating()
                self.isUserInteractionEnabled = true
                self.display(latest)
            } catch {
                guard !Task.isCancelled, let self, self.generation == revision else { return }
                self.loading = nil
                self.pending = nil
                self.indicator.stopAnimating()
                self.failed?(bodywork)
            }
        }
    }

    func stop() {
        isPaused = true
        redrawAfterCompletion = false
        loading?.cancel()
        loading = nil
        pending = nil
        loader = nil
        assembly = nil
        indicator.stopAnimating()
        manipulated = nil
        reset = nil
        failed = nil
    }

    private func display(_ selection: Selection) {
        let item = selection.item, preset = selection.preset, sequence = selection.sequence
        let spin = selection.spin
        if item != self.item {
            if self.item >= 0 && !freeCamera && (camera == 3 || camera == 9) {
                orbit.center.x += Float(grid[self.item].wheelbase - grid[item].wheelbase)/1000
            }
            if !freeCamera && camera == 11 { orbit = .feature(of: grid[item]) }
            self.item = item
            accessibilityValue = nil
        }
        if finish != selection.finish {
            // A frame from the previous paint may still be in flight.
            generation += 1
            accessibilityValue = nil
            finish = selection.finish
        }
        if sequence != self.sequence {
            self.sequence = sequence
            accessibilityValue = nil
            camera = preset
            freeCamera = false
            switch preset {
            case 11: orbit = .feature(of: grid[item])
            case 12: orbit = .sidepod
            default: orbit = OrbitCamera.preset(preset, series: series)
            }
            if camera == 3 || camera == 9 {
                orbit.center.x += Float(3390 - grid[item].wheelbase)/1000
            }
            fitOnDraw = preset == 0
        }
        if rotating != spin {
            rotating = spin
            previousTime = 0
            isPaused = !spin
            enableSetNeedsDisplay = !spin
        }
        setNeedsDisplay()
    }

    private var aspect: Float { Float(drawableSize.width / max(1, drawableSize.height)) }
    private var span: Float { orbit.span(aspect: aspect, preset: freeCamera ? -1 : camera) }

    private func unlockCamera() {
        if !freeCamera {
            let previous = span
            freeCamera = true
            orbit.zoom *= span / max(0.01, previous)
        }
        fitOnDraw = false
        manipulated?()
    }

    @objc private func restore() { reset?() }
    @objc private func drag(_ gesture: UIPanGestureRecognizer) {
        let delta = gesture.translation(in: self)
        gesture.setTranslation(.zero, in: self)
        fitOnDraw = false
        if gesture.state == .began { unlockCamera() }
        if gesture.numberOfTouches > 1 {
            let units = span / Float(max(1, bounds.width))
            let offset = orbit.right * Float(delta.x) - simd_cross(orbit.radial, orbit.right) * Float(delta.y)
            orbit.center = simd_clamp(orbit.center - units*offset, SIMD3(-3.5,-0.55,-1.9), SIMD3(3.5,1.95,1.9))
        } else {
            orbit.yaw -= Float(delta.x)*0.009
            orbit.pitch += Float(delta.y)*0.009
        }
        setNeedsDisplay()
    }

    @objc private func pinch(_ gesture: UIPinchGestureRecognizer) {
        if gesture.state == .began { unlockCamera() }
        fitOnDraw = false
        orbit.zoom = min(8, max(0.54, orbit.zoom * Float(gesture.scale)))
        gesture.scale = 1
        setNeedsDisplay()
    }

    private enum Layer { case mirror, radiance, intersections }

    private func prepareReflection(width: Int, height: Int, layer: Layer) -> MTLRenderPassDescriptor? {
        guard let device, width >= 16, height >= 16 else { return nil }
        // All offscreen passes run in sequence and clear the depth attachment.
        if reflectionDepth?.width != width || reflectionDepth?.height != height {
            let depth = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: depthStencilPixelFormat,
                width: width, height: height, mipmapped: false)
            depth.usage = .renderTarget
            depth.storageMode = .private
            reflectionDepth = device.makeTexture(descriptor: depth)
            reflectionTarget = nil
            localTarget = nil
            coneTarget = nil
            triangleTarget = nil
            cachedCamera = nil
        }
        let prior: MTLTexture?
        switch layer {
        case .mirror: prior = reflectionTarget
        case .radiance: prior = localTarget
        case .intersections: prior = coneTarget
        }
        let target: MTLTexture
        if let prior {
            target = prior
        } else {
            let color = MTLTextureDescriptor.texture2DDescriptor(
                pixelFormat: layer == .mirror ? colorPixelFormat : .rgba16Float,
                width: width, height: height, mipmapped: true)
            color.usage = [.renderTarget, .shaderRead]
            color.storageMode = .private
            color.mipmapLevelCount = layer == .intersections ? 7 : 4
            guard let texture = device.makeTexture(descriptor: color) else { return nil }
            target = texture
            switch layer {
            case .mirror: reflectionTarget = target
            case .radiance: localTarget = target
            case .intersections: coneTarget = target
            }
        }
        guard let reflectionDepth else { return nil }
        let pass = MTLRenderPassDescriptor()
        pass.colorAttachments[0].texture = target
        pass.colorAttachments[0].clearColor = clearColor
        pass.colorAttachments[0].loadAction = .clear
        pass.colorAttachments[0].storeAction = .store
        if layer == .intersections {
            // Store the triangle and two barycentric weights next to the
            // hit-distance cone. Keys must never be filtered or mipmapped.
            if triangleTarget == nil {
                let keys = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .rgba16Float,
                    width: width, height: height, mipmapped: false)
                keys.storageMode = .private
                keys.usage = [.renderTarget, .shaderRead]
                triangleTarget = device.makeTexture(descriptor: keys)
            }
            guard let triangleTarget else { return nil }
            pass.colorAttachments[1].texture = triangleTarget
            pass.colorAttachments[1].clearColor = clearColor
            pass.colorAttachments[1].loadAction = .clear
            pass.colorAttachments[1].storeAction = .store
        }
        pass.depthAttachment.texture = reflectionDepth
        pass.depthAttachment.loadAction = .clear
        pass.depthAttachment.clearDepth = 1
        pass.depthAttachment.storeAction = .dontCare
        return pass
    }

    // Coalesce updates before asking CAMetalLayer for another drawable.
    // In particular, never wait on the main actor for a previous GPU frame.
    private var submittedFrames = 0
    private var redrawAfterCompletion = false
    #if targetEnvironment(simulator)
    private let frameLimit = 1
    private let frameLog = Logger(subsystem: "app.paddock.ios", category: "AtelierFrame")

    override func layoutSubviews() {
        super.layoutSubviews()
        guard !autoResizeDrawable, bounds.width > 0, bounds.height > 0 else { return }
        // Bound the simulator's fragment cost without substituting a still
        // or removing the ray, radiance, mirror or final material passes.
        let scale = min(1.5, 720 / max(bounds.width, bounds.height))
        let size = CGSize(width: (bounds.width * scale).rounded(.up),
                          height: (bounds.height * scale).rounded(.up))
        if drawableSize != size {
            drawableSize = size
            setNeedsDisplay()
        }
    }
    #else
    private let frameLimit = 2
    #endif

    private func submit(_ buffer: MTLCommandBuffer) {
        submittedFrames += 1
        #if targetEnvironment(simulator)
        let index = item
        let start = CACurrentMediaTime()
        let width = Int(drawableSize.width), height = Int(drawableSize.height)
        frameLog.notice("Submit row \(index, privacy: .public) at \(width, privacy: .public) x \(height, privacy: .public)")
        #endif
        buffer.addCompletedHandler { [weak self] command in
            #if targetEnvironment(simulator)
            let state = command.status.rawValue
            let elapsed = Int((CACurrentMediaTime() - start) * 1000)
            #endif
            Task { @MainActor [weak self] in
                guard let self else { return }
                self.submittedFrames -= 1
                #if targetEnvironment(simulator)
                self.frameLog.notice("Finish row \(index, privacy: .public), status \(state, privacy: .public), \(elapsed, privacy: .public) ms")
                #endif
                if self.redrawAfterCompletion {
                    self.redrawAfterCompletion = false
                    self.setNeedsDisplay()
                }
            }
        }
        buffer.commit()
    }

    override func draw(_ rect: CGRect) {
        guard submittedFrames < frameLimit else {
            redrawAfterCompletion = true
            return
        }
        redrawAfterCompletion = false
        guard let probe, let displayLook, let opticalResponse,
              let buffer = queue?.makeCommandBuffer(),
              let pass = currentRenderPassDescriptor, let screen = currentDrawable else { return }
        guard let assembly else {
            // Clear the last drawable while a new chassis is being decoded.
            // Its previous plate must never appear under the new team name.
            guard pending != nil, let encoder = buffer.makeRenderCommandEncoder(descriptor: pass) else { return }
            encoder.endEncoding()
            buffer.present(screen)
            submit(buffer)
            return
        }
        guard grid.indices.contains(item), assembly.program.row == grid[item].row else { return }
        let pipeline = assembly.program.main
        let reflectionPipeline = assembly.program.mirror
        let localPipeline = assembly.program.radiance
        let rayPipeline = assembly.program.intersections
        let common = assembly.common, model = assembly.model, atlas = assembly.atlas
        let carField = assembly.carField, wetLamps = assembly.wetLamps, floorLight = assembly.floorLight
        let lightBuffer = assembly.lightBuffer, rayMap = assembly.rayMap, rayBounds = assembly.rayBounds
        if fitOnDraw && drawableSize.width > 0 && drawableSize.height > 0 {
            fitOnDraw = false
            if drawableSize.height > drawableSize.width * 0.9 {
                orbit = OrbitCamera(yaw: -0.99, pitch: 0.57, zoom: series == .track ? 1.18 : 1.20, center: SIMD3(-0.27, 0.39, 0))
            }
        }
        if rotating {
            let now = CACurrentMediaTime()
            if previousTime > 0 { orbit.yaw += Float(min(0.08, now-previousTime))*0.38 }
            previousTime = now
        }
        let frontDistance: Float = series == .track ? 5.5706485 : 9.5
        let distance: Float = camera == 12 ? simd_length(OrbitCamera.paintOffset) : (camera == 5 ? frontDistance : 9)
        let lens = (2 * distance) / span
        let car = grid[item]
        // AMR26 keeps its original atlas and row. Only the fitted R26 uses 9.25.
        let row = assembly.bodywork.metalRow(car.row)
        let ortho = [1,2,4,7].contains(camera)
        var u = OrbitUniforms(eye: SIMD4(orbit.center + orbit.radial*distance, lens),
            focus: SIMD4(orbit.center, lens*aspect), axis: SIMD4(orbit.right, Float(camera)),
            settings: SIMD4(row, finish.special ? 1 : 0, Float(finish.gloss), Float(finish.finish(for: car))),
            base: CarStudy.rgb(finish.color ?? car.base), secondary: CarStudy.rgb(car.second), trim: CarStudy.rgb(car.trim),
            geometry: SIMD4(Float(3390 - car.wheelbase)/1000, Float(car.sweep)/1000,
                            camera == 10 ? 1 : 0, ortho ? 1 : 0))
        if let inspectionPosition {
            u.inspection = SIMD4(inspectionPosition, 0, 0, 1)
        }
        u.secondary.w = Float(car.wingHeight)/1000
        u.trim.w = Float(car.wingBow)/1000
        var cone: MTLTexture?
        func encode(_ target: MTLRenderPassDescriptor, _ state: MTLRenderPipelineState,
                    mirror: MTLTexture? = nil, localScene: MTLTexture? = nil) -> Bool {
            guard let encoder = buffer.makeRenderCommandEncoder(descriptor: target) else { return false }
            encoder.setRenderPipelineState(state)
            encoder.setDepthStencilState(depthState)
            encoder.setFragmentTexture(probe, index: 1)
            encoder.setFragmentTexture(mirror ?? atlas, index: 2)
            encoder.setFragmentTexture(floorLight, index: 3)
            encoder.setFragmentTexture(backdropTextures[1] ?? atlas, index: 4)
            encoder.setFragmentTexture(localScene ?? atlas, index: 5)
            encoder.setFragmentTexture(displayLook, index: 6)
            encoder.setFragmentTexture(carField, index: 7)
            encoder.setFragmentTexture(wetLamps, index: 8)
            encoder.setFragmentTexture(opticalResponse, index: 9)
            encoder.setFragmentTexture(rayMap, index: 10)
            encoder.setFragmentTexture(cone ?? atlas, index: 11)
            let keyMap = u.stage.z == 0.25 && cone != nil ? triangleTarget : nil
            encoder.setFragmentTexture(keyMap ?? atlas, index: 12)
            encoder.setVertexBuffer(lightBuffer, offset: 0, index: 2)
            // Use the same pipeline and depth state for the whole pass.
            // stage.z selects the set (-1), body with local reflections
            // (-.25), fallback (0), nearby surfaces (.25), ray intersections
            // (.375) or floor mirror (1).
            let wet = camera == 5
            if u.stage.z <= 0, (wet || darkStudio), ![1, 7, 10].contains(camera),
               let plate = backdropTextures[wet ? 1 : 0] {
                var lighting = u
                lighting.stage.z = -1
                lighting.stage.w = wet ? 1 : 0
                encoder.setVertexBuffer(common.buffer, offset: 0, index: 0)
                encoder.setVertexBytes(&lighting, length: MemoryLayout<OrbitUniforms>.stride, index: 1)
                encoder.setFragmentTexture(plate, index: 0)
                encoder.setFragmentBytes(&lighting, length: MemoryLayout<OrbitUniforms>.stride, index: 1)
                encoder.drawPrimitives(type: .triangle, vertexStart: 0, vertexCount: 3)
            }
            encoder.setVertexBytes(&u, length: MemoryLayout<OrbitUniforms>.stride, index: 1)
            encoder.setFragmentBytes(&u, length: MemoryLayout<OrbitUniforms>.stride, index: 1)
            encoder.setFragmentTexture(atlas, index: 0)
            common.encode(encoder)
            encoder.setVertexBufferOffset(4 * common.block.vertexCount, index: 2)
            model.encode(encoder)
            encoder.endEncoding()
            return true
        }
        let width = screen.texture.width, height = screen.texture.height
        var mirror: MTLTexture?, localScene: MTLTexture?
        // Reuse intersections when the paint or inspection light changes.
        // During rotation, drag and pinch keep the cheaper signed distances.
        let moving = rotating || (gestureRecognizers?.contains {
            $0.state == .began || $0.state == .changed
        } ?? false)
        if !moving, u.geometry.z == 0, width >= 128, height >= 128, rayBounds.y > 0,
           let rayPipeline, localPipeline != nil,
           let rays = prepareReflection(width: width / 2, height: height / 2, layer: .intersections), let coneTarget {
            let key = ReflectionCamera(eye: u.eye, focus: u.focus, axis: u.axis, item: item, bodywork: assembly.bodywork)
            if key != cachedCamera {
                cachedCamera = nil
                u.stage.z = 0.375
                u.tracing = rayBounds
                if encode(rays, rayPipeline), let blit = buffer.makeBlitCommandEncoder() {
                    blit.generateMipmaps(for: coneTarget)
                    blit.endEncoding()
                    cachedCamera = key
                }
            }
            if cachedCamera == key {
                cone = coneTarget
                u.tracing.w = 1
            }
        }
        if u.geometry.z == 0, let localPipeline,
           let nearby = prepareReflection(width: width / 2, height: height / 2, layer: .radiance), let localTarget {
            u.stage.z = 0.25
            if encode(nearby, localPipeline), let blit = buffer.makeBlitCommandEncoder() {
                blit.generateMipmaps(for: localTarget)
                blit.endEncoding()
                localScene = localTarget
            }
        }
        if u.geometry.z == 0, u.eye.y > 0.02, orbit.radial.y < 0.82, let reflectionPipeline,
           let reflected = prepareReflection(width: width / 2, height: height / 2, layer: .mirror), let reflectionTarget {
            u.stage.z = 1
            if encode(reflected, reflectionPipeline), let blit = buffer.makeBlitCommandEncoder() {
                blit.generateMipmaps(for: reflectionTarget)
                blit.endEncoding()
                mirror = reflectionTarget
            }
        }
        let ground: Float = mirror == nil ? 0 : (camera == 5 ? 2 : 1)
        u.stage = SIMD4(1 / Float(width), 1 / Float(height), localScene == nil ? 0 : -0.25, ground)
        guard encode(pass, pipeline, mirror: mirror, localScene: localScene) else { return }
        buffer.present(screen)
        // A new plate can be visible one frame after the SwiftUI title.
        // Announce the selection only once Metal has finished this frame.
        if accessibilityValue == nil {
            let appearance = generation, revision = sequence
            let collection = AppLanguage.text(series == .track ? "赛道版" : "创意版")
            let tint = finish.color.map { " #" + $0.uppercased() } ?? ""
            let body = series.kit(for: car).map { " " + AppLanguage.text($0.label(for: assembly.bodywork)) } ?? ""
            let name = collection + body + tint + " " + car.team + " " + car.code
            let bodywork = assembly.bodywork
            buffer.addCompletedHandler { [weak self] completed in
                let finished = completed.status == .completed
                Task { @MainActor [weak self] in
                    guard let self, self.assembly != nil, self.generation == appearance, self.sequence == revision else { return }
                    if finished { self.accessibilityValue = name }
                    else { self.failed?(bodywork) }
                }
            }
        }
        submit(buffer)
    }
}

private struct StageBridge: UIViewRepresentable {
    @Environment(\.colorScheme) private var theme
    let series: AtelierSeries
    let item: Int
    let bodywork: AtelierBodywork
    let finish: PaintChoice
    let preset, sequence: Int
    let spin: Bool
    let inspectionPosition: Float?
    let manipulated, reset: () -> Void
    let failed: (AtelierBodywork) -> Void

    func makeUIView(context: Context) -> ModelStage {
        let view = ModelStage(frame: .zero, device: MTLCreateSystemDefaultDevice())
        do { try view.prepare(series: series) } catch { DispatchQueue.main.async { failed(.original) } }
        return view
    }

    func updateUIView(_ view: ModelStage, context: Context) {
        view.darkStudio = theme == .dark
        view.inspectionPosition = inspectionPosition
        view.manipulated = manipulated
        view.reset = reset
        view.failed = failed
        view.apply(item, finish, bodywork: bodywork, preset: preset, sequence: sequence, spin: spin)
    }

    static func dismantleUIView(_ view: ModelStage, coordinator: ()) {
        view.stop()
    }
}

struct Atelier: View {
    @Binding var immersive: Bool
    @Environment(\.scenePhase) private var phase
    @Environment(\.colorScheme) private var theme
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @AppStorage("paddock.atelier.paint.v1") private var saved = Data()
    @State private var preset = 0
    @State private var sequence = 0
    @State private var free = false
    @State private var spin = false
    @State private var failed: AtelierSeries?
    @State private var bodywork = AtelierBodywork.original
    @State private var failedKit: AtelierKit?
    @State private var showStills = false
    @State private var inspecting = false
    @State private var lampPosition = 0.0
    @State private var paints: [String: PaintChoice] = [:]
    @AppStorage("paddock.atelier.model.v2") private var selected = "mercedes"
    @AppStorage("paddock.atelier.series.v1") private var series = AtelierSeries.track
    private var grid: [CarStudy] { series.grid }
    private var item: Int { grid.firstIndex { $0.id == selected } ?? 0 }
    private var car: CarStudy { grid[item] }
    private var currentBodywork: AtelierBodywork {
        guard case .fitted(let kit) = bodywork, series.kit(for: car) == kit else { return .original }
        return bodywork
    }
    private var fitAlert: Binding<Bool> {
        Binding(get: { failedKit != nil }, set: { if !$0 { failedKit = nil } })
    }
    private var choice: PaintChoice {
        get { paints[series.paintKey(for: car)] ?? car.factory() }
        nonmutating set { paints[series.paintKey(for: car)] = newValue }
    }
    private var current: String { choice.color ?? car.base }
    private var paint: Binding<Color> {
        Binding(get: { CarStudy.swatch(current) }, set: { color in
            var r: CGFloat = 0, g: CGFloat = 0, b: CGFloat = 0, a: CGFloat = 1
            if UIColor(color).getRed(&r, green: &g, blue: &b, alpha: &a) {
                let bytes = [r,g,b].map { Int((min(1,max(0,$0))*255).rounded()) }
                let hex = String(format: "%02x%02x%02x", bytes[0], bytes[1], bytes[2])
                choice = series.tinting(choice, color: hex)
            }
        })
    }

    var body: some View {
        Group {
            if failed == series || grid.isEmpty {
                VStack {
                    GlassEffectContainer(spacing: 4) {
                        HStack(spacing: 8) {
                            if !grid.isEmpty { teamPicker(compact: false) }
                            seriesPicker
                            if !grid.isEmpty { photos }
                        }
                    }
                    ContentUnavailableView("车模暂时无法显示", systemImage: "car.side")
                }
                .onAppear { immersive = false }
                .onChange(of: selected) { _, _ in failed = nil }
            } else {
                GeometryReader { geo in
                    let compact = geo.size.height < 430
                    VStack(spacing: 0) {
                        if !immersive && !compact { title }
                        stage
                            .ignoresSafeArea(.container, edges: immersive ? .vertical : [])
                            .overlay(alignment: .topTrailing) {
                                if immersive || compact {
                                    HStack {
                                        teamPicker(compact: true)
                                        Spacer()
                                        inspectionButton
                                        photos
                                        expand
                                    }.padding(.horizontal, 16).padding(.top, 6)
                                }
                            }
                            .overlay(alignment: .bottom) {
                                VStack(spacing: 0) {
                                    if inspecting { inspectionRail }
                                    if immersive { viewpoints }
                                }
                            }
                        if !immersive { viewpoints }
                        if !immersive && !compact {
                            Divider()
                            if typeSize.isAccessibilitySize || geo.size.height < 665 {
                                ScrollView { tools }.frame(height: min(220,geo.size.height*0.35))
                            } else { tools }
                        }
                    }
                    .background(backdrop)
                }
            }
        }
        .onAppear { paints = (try? JSONDecoder().decode([String:PaintChoice].self, from: saved)) ?? [:] }
        .onChange(of: paints) { _, value in
            if let data = try? JSONEncoder().encode(value) { saved = data }
        }
        .onChange(of: selected) { _, _ in bodywork = .original }
        .onChange(of: series) { _, _ in bodywork = .original }
        .alert(LocalizedStringKey(failedKit?.loadFailure.title ?? ""),
               isPresented: fitAlert) {
            Button("好", role: .cancel) {}
        } message: {
            Text(LocalizedStringKey(failedKit?.loadFailure.fallback ?? ""))
        }
        .fullScreenCover(isPresented: $showStills) {
            if !grid.isEmpty {
                AtelierPrints(series: series, car: car, prints: series.album(at: item),
                              viewpoint: preset, paint: choice, bodywork: currentBodywork)
            }
        }
    }

    private var inspectionButton: some View {
        Button { inspecting.toggle() } label: {
            Image(systemName: inspecting ? "lightbulb.fill" : "lightbulb")
                .frame(width: 44, height: 44)
        }
        .glassEffect(.regular.interactive(), in: .circle)
        .accessibilityLabel("检漆灯")
        .accessibilityHint("沿车身移动条形灯")
        .accessibilityAddTraits(inspecting ? .isSelected : [])
        .accessibilityIdentifier("atelier-lamp")
    }

    private var inspectionRail: some View {
        let distance = String(format: "%+.2f m", lampPosition)
        return GlassEffectContainer {
            HStack(spacing: 10) {
                Text("检漆灯").font(.footnote.bold()).lineLimit(1).minimumScaleFactor(0.75)
                Slider(value: $lampPosition, in: -3.5...3.5, step: 0.01)
                    .tint(.primary)
                    .accessibilityLabel("检漆灯位置")
                    .accessibilityHint("从车头移向车尾")
                    .accessibilityValue(distance)
                    .accessibilityIdentifier("atelier-lamp-position")
                Text(verbatim: distance)
                    .font(.caption).monospacedDigit().fontDesign(.monospaced)
                    .lineLimit(1).minimumScaleFactor(0.75)
            }
            .padding(.horizontal, 16)
            .frame(maxWidth: 380, minHeight: 50)
            .glassEffect(.regular, in: .capsule)
        }
        .padding(.horizontal, 16)
        .padding(.bottom, 4)
    }

    @ViewBuilder private var photos: some View {
        if !series.album(at: item).images.isEmpty {
            Button {
                spin = false
                showStills = true
            } label: {
                Image(systemName: series == .track ? "photo.stack" : "camera.aperture")
                    .frame(width: 44, height: 44)
            }
            .glassEffect(.regular.interactive(), in: .circle)
            .accessibilityLabel(series == .track ? Text("赛道相册") : Text("光追样片"))
            .accessibilityIdentifier("atelier-photos")
        }
    }

    private var expand: some View {
        Button { immersive.toggle() } label: {
            Image(systemName: immersive ? "arrow.down.right.and.arrow.up.left" : "arrow.up.left.and.arrow.down.right")
                .frame(width: 44, height: 44)
        }
        .glassEffect(.regular.interactive(), in: .circle)
        .accessibilityLabel(immersive ? "显示调色板" : "全屏查阅")
        .accessibilityIdentifier("atelier-full")
    }

    private func select(_ step: Int) {
        selected = grid[(item + step + grid.count) % grid.count].id
    }

    private var seriesChoices: some View {
        ForEach(AtelierSeries.allCases, id: \.self) { option in
            Button {
                failed = nil
                series = option
                move(preset)
            } label: {
                if option == series {
                    Label(option.name, systemImage: "checkmark")
                } else {
                    Text(option.name)
                }
            }
            .accessibilityIdentifier("atelier-series-" + option.rawValue)
        }
    }

    private var seriesPicker: some View {
        Menu {
            seriesChoices
        } label: {
            HStack(spacing: 5) {
                Text(series.name).font(.subheadline.bold()).lineLimit(1).minimumScaleFactor(0.7)
                Image(systemName: "chevron.down").font(.caption2.bold())
            }
            .padding(.horizontal, 13).frame(minHeight: 44).contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .glassEffect(.regular.interactive(), in: .capsule)
        .accessibilityLabel("车型版本").accessibilityValue(Text(series.name))
        .accessibilityIdentifier("atelier-series")
    }

    private func teamPicker(compact: Bool) -> some View {
        HStack(spacing: 0) {
            Button { select(-1) } label: {
                Image(systemName: "chevron.left").frame(width: 44, height: 44)
            }
            .accessibilityLabel("上一车队").accessibilityIdentifier("atelier-previous")
            Menu {
                if compact { Section("车型版本") { seriesChoices } }
                ForEach(grid) { model in
                    Button {
                        selected = model.id
                    } label: {
                        if car.id == model.id {
                            Label(model.team + " · " + model.code, systemImage: "checkmark")
                        } else {
                            Text(verbatim: model.team + " · " + model.code)
                        }
                    }.accessibilityIdentifier("atelier-car-" + model.id)
                }
            } label: {
                HStack(spacing: 6) {
                    Circle().fill(CarStudy.swatch(car.id == "mercedes" ? car.trim : car.base)).frame(width: 9, height: 9)
                    VStack(spacing: 0) {
                        Text(verbatim: compact ? car.code : car.team).font(.subheadline.bold())
                        if compact { Text(series.name).font(.caption2).foregroundStyle(.secondary) }
                    }
                    .lineLimit(1).minimumScaleFactor(0.65)
                    Image(systemName: "chevron.down").font(.caption2)
                }
                .frame(minHeight: 44).contentShape(Rectangle())
            }
            .accessibilityLabel("选择车队").accessibilityValue(car.team)
            .accessibilityIdentifier("atelier-team")
            Button { select(1) } label: {
                Image(systemName: "chevron.right").frame(width: 44, height: 44)
            }
            .accessibilityLabel("下一车队").accessibilityIdentifier("atelier-next")
        }
        .buttonStyle(.plain)
        .font(.footnote.bold())
        .glassEffect(.regular.interactive(), in: .capsule)
    }

    private var liveryName: LocalizedStringKey {
        if choice.special { return LocalizedStringKey(car.special) }
        return series == .track ? "自选车漆" : "赛季涂装"
    }

    private var title: some View {
        VStack(alignment: .leading, spacing: 6) {
            GlassEffectContainer(spacing: 4) {
                HStack(spacing: 8) {
                    teamPicker(compact: false)
                    Spacer(minLength: 0)
                    seriesPicker
                    expand
                }
            }
            HStack(alignment: .center, spacing: 10) {
                VStack(alignment: .leading, spacing: 0) {
                    Text(verbatim: car.code).font(.system(.largeTitle, design: .default, weight: .black))
                        .italic().tracking(-1.5).lineLimit(1).minimumScaleFactor(0.56)
                    Text(LocalizedStringKey(car.signature)).font(.caption).foregroundStyle(.secondary)
                        .lineLimit(2).minimumScaleFactor(0.76)
                }.layoutPriority(1)
                Spacer(minLength: 0)
                VStack(alignment: .trailing, spacing: 1) {
                    Text(verbatim: car.year + " / " + car.number)
                        .font(.caption2.bold()).monospacedDigit().fontDesign(.monospaced).foregroundStyle(.secondary)
                    Text(liveryName).font(.subheadline.bold())
                        .accessibilityIdentifier(choice.special ? "atelier-special" : "atelier-season")
                    Text("非官方车模").font(.caption).foregroundStyle(.secondary)
                }.multilineTextAlignment(.trailing).lineLimit(2).minimumScaleFactor(0.76)
                inspectionButton
                photos
            }.padding(.horizontal, 5)
        }
        .padding(.horizontal, 16).padding(.top, 8)
        .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
    }

    private var backdrop: some View {
        let ramp = theme == .dark
            ? ["141417","343337","141417","29282a","595652","29282a","141417","141417","141417"]
            : ["f5f5f7","ffffff","f5f5f7","d9dbdf","fbfbfa","d9dbdf","f5f5f7","ececef","f5f5f7"]
        return MeshGradient(width: 3, height: 3, points: [
            [0,0], [0.5,0], [1,0], [0,0.5], [0.5,0.4], [1,0.5], [0,1], [0.5,1], [1,1]
        ], colors: ramp.map(CarStudy.swatch)).ignoresSafeArea()
    }

    private var stage: some View {
        let active = series, row = item
        return StageBridge(series: active, item: row, bodywork: currentBodywork, finish: choice, preset: preset, sequence: sequence,
                    spin: spin && phase == .active && !reduceMotion && !showStills,
                    inspectionPosition: inspecting ? Float(lampPosition) : nil,
                    manipulated: { spin = false; free = true }, reset: { move(0) }, failed: { body in
                        guard series == active, item == row else { return }
                        if case .fitted(let kit) = body {
                            guard currentBodywork == body else { return }
                            bodywork = .original
                            failedKit = kit
                        } else {
                            failed = active
                        }
                    })
            .id(active)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    private func move(_ index: Int) {
        spin = false
        free = false
        preset = index
        sequence += 1
    }

    @ViewBuilder private var viewpoints: some View {
        let names: [LocalizedStringKey] = ["全车", "侧面", "俯视", "前翼", "座舱", "正面", "车尾", "底盘", "进气口", "轮毂", "分解", "特写", "侧箱"]
        if let kit = series.kit(for: car) {
            Picker(LocalizedStringKey(kit.name), selection: Binding(get: { currentBodywork }, set: { bodywork = $0 })) {
                Text(LocalizedStringKey(kit.label(for: .original))).tag(AtelierBodywork.original)
                Text(LocalizedStringKey(kit.label(for: .fitted(kit)))).tag(AtelierBodywork.fitted(kit))
            }
            .pickerStyle(.segmented)
            .frame(maxWidth: 360)
            .padding(.horizontal, 15)
            .accessibilityIdentifier("atelier-" + kit.identifier)
        }
        GlassEffectContainer(spacing: 4) {
            HStack(spacing: 9) {
                ScrollView(.horizontal) {
                    HStack(spacing: 0) {
                        ForEach(names.indices, id: \.self) { index in
                            Button { move(index) } label: {
                                Text(names[index]).font(.footnote.weight(.medium))
                                    .padding(.horizontal, 7).frame(minWidth: 44, minHeight: 44)
                                    .foregroundStyle(!free && index == preset ? Color(uiColor: .systemBackground) : .primary)
                                    .background(!free && index == preset ? Color(uiColor: .label) : .clear, in: Capsule())
                                    .contentShape(Capsule())
                            }
                            .accessibilityIdentifier("atelier-view-\(index)")
                            .accessibilityAddTraits(!free && index == preset ? .isSelected : [])
                        }
                    }.padding(.horizontal, 4)
                }
                .accessibilityIdentifier("atelier-views")
                .scrollIndicators(.hidden)
                .frame(height: 52)
                .clipShape(Capsule())
                .glassEffect(.regular, in: .capsule)
                if !reduceMotion {
                    Button {
                        spin.toggle()
                        if spin { free = true }
                    } label: { Image(systemName: spin ? "pause.fill" : "rotate.3d").frame(width: 44,height: 44) }
                        .glassEffect(.regular.interactive(), in: .circle)
                        .accessibilityLabel(spin ? "暂停旋转" : "自动旋转").accessibilityIdentifier("atelier-spin")
                }
                Button { move(0) } label: { Image(systemName: "arrow.counterclockwise").frame(width: 44,height: 44) }
                    .glassEffect(.regular.interactive(), in: .circle)
                    .accessibilityLabel("复位镜头").accessibilityIdentifier("atelier-reset")
            }
            .buttonStyle(.plain).padding(.horizontal, 15).padding(.vertical, 8)
        }
    }

    private var tools: some View {
        VStack(alignment: .leading, spacing: 6) {
            Picker("涂装", selection: Binding(get: { choice.special }, set: { choice = series.selecting(choice, special: $0) })) {
                if series == .track {
                    Text("自选车漆").tag(false)
                    Text("赛道涂装").tag(true)
                } else {
                    Text("常规").tag(false)
                    Text("分站设计").tag(true)
                }
            }.pickerStyle(.segmented).accessibilityIdentifier("atelier-edition")
            HStack {
                Menu {
                    ForEach(CarStudy.finishes.indices, id: \.self) { index in
                        Button {
                            choice.recipe = index
                        } label: {
                            let name = LocalizedStringKey(CarStudy.finishes[index])
                            if index == choice.finish(for: car) {
                                Label(name, systemImage: "checkmark")
                            } else {
                                Text(name)
                            }
                        }.accessibilityIdentifier("atelier-finish-\(index)")
                    }
                    Section("车队特调") {
                        ForEach(car.mixes.indices, id: \.self) { i in
                            let mix = car.mixes[i]
                            Button {
                                choice = mix.paint(special: series == .studio && choice.special)
                            } label: {
                                Text(LocalizedStringKey(mix.name))
                                Text(LocalizedStringKey(CarStudy.finishes[mix.recipe]))
                            }
                            .accessibilityIdentifier("atelier-mix-\(i)")
                        }
                    }
                } label: {
                    HStack(spacing: 4) {
                        Text(LocalizedStringKey(CarStudy.finishes[choice.finish(for: car)])).font(.subheadline.bold())
                        Image(systemName: "chevron.down").font(.caption2)
                    }
                    .lineLimit(1).minimumScaleFactor(0.74).frame(minHeight: 44)
                }
                .menuOrder(.fixed)
                .accessibilityLabel("漆面")
                .accessibilityValue(Text(LocalizedStringKey(CarStudy.finishes[choice.finish(for: car)])))
                .accessibilityIdentifier("atelier-material")
                VStack(alignment: .leading, spacing: 2) {
                    if let mix = car.mix(for: choice) {
                        Text(LocalizedStringKey(mix.name)).font(.caption.weight(.medium))
                            .lineLimit(1).minimumScaleFactor(0.74)
                    }
                    Text(verbatim: "#" + current.uppercased()).font(.caption.monospaced()).foregroundStyle(.secondary)
                }
                Spacer()
                Button("恢复原漆") { choice = car.factory(special: series == .track || choice.special) }
                    .font(.footnote).lineLimit(1).minimumScaleFactor(0.75).frame(minHeight: 44).accessibilityIdentifier("atelier-factory")
            }
            HStack(spacing: 0) {
                ForEach(car.swatches, id: \.self) { hex in
                    Button {
                        choice = series.tinting(choice, color: hex)
                    } label: {
                        Circle().fill(CarStudy.swatch(hex).gradient).frame(width: 31, height: 31)
                            .overlay { if current == hex { Circle().stroke(.primary,lineWidth: 2).padding(-4) } }
                            .frame(maxWidth: .infinity,minHeight: 44)
                    }
                    .accessibilityLabel("#" + hex.uppercased())
                    .accessibilityIdentifier("paint-" + hex)
                }
                ColorPicker("自选车漆",selection: paint,supportsOpacity: false).labelsHidden().frame(minWidth: 44,minHeight: 44)
            }.buttonStyle(.plain)
            HStack {
                Text("光泽").font(.subheadline.bold())
                Slider(value: Binding(get: { choice.gloss }, set: { choice.gloss = $0 }), in: 0...1)
                    .tint(.primary).accessibilityLabel("车漆光泽")
                Text(choice.gloss,format: .percent.precision(.fractionLength(0))).font(.caption.monospacedDigit())
            }
            Text("单指旋转，双指缩放或平移，轻点两下复位").font(.caption).foregroundStyle(.secondary)
        }
        .padding(.horizontal, 19).padding(.vertical, 9)
    }
}
