import SwiftUI
import MetalKit
import simd

private extension CarStudy {
    static let grid: [CarStudy] = {
        guard let url = Bundle.main.url(forResource: "Atelier", withExtension: "json"),
              let data = try? Data(contentsOf: url) else { return [] }
        return (try? decode(data)) ?? []
    }()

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
        .init(yaw: 0, pitch: .pi/2, zoom: 2.89, center: SIMD3(0.448, 0.555, 0)),
        .init(yaw: -.pi/2, pitch: -0.00285, zoom: 2.67, center: SIMD3(-1.62, 0.468, 0)),
        .init(yaw: .pi/2, pitch: 0.136, zoom: 1.895, center: SIMD3(0.3, 0.41, 0)),
        .init(yaw: 0, pitch: -.pi/2, zoom: 1.01, center: SIMD3(-0.08, 0.4, 0)),
        .init(yaw: -1.03, pitch: 0.448, zoom: 3.85, center: SIMD3(-0.32, 0.477, 0.449)),
        .init(yaw: -0.27, pitch: 0.116, zoom: 5.25, center: SIMD3(-1.645, 0.348, 0.86)),
        .init(yaw: -0.68, pitch: 0.45, zoom: 0.71, center: SIMD3(-0.18, 0.49, 0))
    ]
    var radial: SIMD3<Float> { SIMD3(sin(yaw)*cos(pitch), sin(pitch), cos(yaw)*cos(pitch)) }
    var right: SIMD3<Float> { SIMD3(cos(yaw), 0, -sin(yaw)) }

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
        case 11: height = 5.96 / 1.6
        default: height = 2.93 + 1.88 * abs(sin(pitch)*sin(yaw))
        }
        return max(5.96, aspect * height) / zoom
    }
}

private struct OrbitUniforms {
    var eye, focus, axis, settings, base, secondary, trim, geometry: SIMD4<Float>
    var stage = SIMD4<Float>.zero
    var inspection = SIMD4<Float>.zero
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

@MainActor
private final class ModelStage: MTKView {
    private var queue: MTLCommandQueue?
    private var pipeline: MTLRenderPipelineState?
    private var reflectionPipeline: MTLRenderPipelineState?
    private var localPipeline: MTLRenderPipelineState?
    private var backdropTextures: [MTLTexture?] = []
    var darkStudio = false
    var inspectionPosition: Float?
    private var reflectionTarget: MTLTexture?
    private var localTarget: MTLTexture?
    private var reflectionDepth: MTLTexture?
    private var depthState: MTLDepthStencilState?
    private var archive = Data()
    private var directory: [MeshBlock] = []
    private var lightArchive = Data()
    private var lightRanges: [Range<Int>] = []
    private var lightBuffer: MTLBuffer?
    private var fieldArchive = Data()
    private var fieldRanges: [Range<Int>] = []
    private var carField: MTLTexture?
    private var wetArchive = Data()
    private var wetRanges: [Range<Int>] = []
    private var wetLamps: MTLTexture?
    private var common: MeshBuffer?
    private var model: MeshBuffer?
    private var atlas: MTLTexture?
    private var probe: MTLTexture?
    private var displayLook: MTLTexture?
    private var floorLight: MTLTexture?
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

    func prepare() throws {
        guard let device, let library = device.makeDefaultLibrary(),
              let commands = device.makeCommandQueue(),
              let source = Bundle.main.url(forResource: "Atelier", withExtension: "mesh"),
              let irradiance = Bundle.main.url(forResource: "Atelier", withExtension: "light"),
              let lighting = Bundle.main.url(forResource: "Atelier", withExtension: "ibl"),
              let colour = Bundle.main.url(forResource: "Atelier", withExtension: "look"),
              let distances = Bundle.main.url(forResource: "Atelier", withExtension: "field"),
              let visibility = Bundle.main.url(forResource: "Atelier", withExtension: "wet"),
              let shadows = Bundle.main.url(forResource: "Atelier", withExtension: "shade"),
              let image = Bundle.main.url(forResource: "Insignia", withExtension: "png")
        else { throw AtelierError.unavailable }
        archive = try Data(contentsOf: source, options: .mappedIfSafe)
        directory = try MeshBlock.directory(in: archive, models: CarStudy.grid.count)
        lightArchive = try Data(contentsOf: irradiance, options: .mappedIfSafe)
        lightRanges = try MeshBlock.lightRanges(in: lightArchive, mesh: archive, blocks: directory)
        fieldArchive = try Data(contentsOf: distances, options: .mappedIfSafe)
        fieldRanges = try AssemblyField.reflection.ranges(in: fieldArchive, lighting: lightArchive, models: lightRanges.count)
        wetArchive = try Data(contentsOf: visibility, options: .mappedIfSafe)
        wetRanges = try AssemblyField.wet.ranges(in: wetArchive, lighting: lightArchive, models: lightRanges.count)
        common = try MeshBuffer(device: device, data: archive, block: directory[0])
        queue = commands
        atlas = try MTKTextureLoader(device: device).newTexture(URL: image, options: [
            .SRGB: false, .generateMipmaps: true, .origin: MTKTextureLoader.Origin.topLeft
        ])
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
        let lostLight = try Data(contentsOf: shadows, options: .mappedIfSafe)
        let floorHeight = 256 * CarStudy.grid.count
        let descriptorR8 = MTLTextureDescriptor.texture2DDescriptor(
            pixelFormat: .r8Unorm, width: 512, height: floorHeight, mipmapped: false)
        guard lostLight.count == 512 * floorHeight, let field = device.makeTexture(descriptor: descriptorR8)
        else { throw AtelierError.unavailable }
        try lostLight.withUnsafeBytes { data in
            guard let start = data.baseAddress else { throw AtelierError.unavailable }
            field.replace(region: MTLRegionMake2D(0, 0, 512, floorHeight), mipmapLevel: 0,
                          withBytes: start, bytesPerRow: 512)
        }
        floorLight = field
        isOpaque = false
        layer.isOpaque = false
        backgroundColor = .clear
        isPaused = true
        enableSetNeedsDisplay = true
        preferredFramesPerSecond = 30
        clearColor = MTLClearColorMake(0, 0, 0, 0)
        colorPixelFormat = .bgra8Unorm
        depthStencilPixelFormat = .depth32Float
        sampleCount = device.supportsTextureSampleCount(4) ? 4 : 1
        let descriptor = MTLRenderPipelineDescriptor()
        descriptor.vertexFunction = library.makeFunction(name: "paddockCarVertex")
        descriptor.fragmentFunction = library.makeFunction(name: "paddockCarFragment")
        descriptor.colorAttachments[0].pixelFormat = colorPixelFormat
        descriptor.depthAttachmentPixelFormat = depthStencilPixelFormat
        descriptor.rasterSampleCount = 1
        reflectionPipeline = try device.makeRenderPipelineState(descriptor: descriptor)
        // RGB stores the uncompressed light returned by the car. A stores
        // signed distance from the focal plane, in metres.
        descriptor.colorAttachments[0].pixelFormat = .rgba16Float
        localPipeline = try? device.makeRenderPipelineState(descriptor: descriptor)
        descriptor.colorAttachments[0].pixelFormat = colorPixelFormat
        // The main pass draws back to front. The empty set sits at the far
        // depth and the floor carries premultiplied reflection and shadow.
        descriptor.rasterSampleCount = sampleCount
        let attachment = descriptor.colorAttachments[0]!
        attachment.isBlendingEnabled = true
        attachment.sourceRGBBlendFactor = .one
        attachment.destinationRGBBlendFactor = .oneMinusSourceAlpha
        attachment.sourceAlphaBlendFactor = .one
        attachment.destinationAlphaBlendFactor = .oneMinusSourceAlpha
        pipeline = try device.makeRenderPipelineState(descriptor: descriptor)
        let loader = MTKTextureLoader(device: device)
        backdropTextures = ["hero-stage", "front-stage"].map { key in
            guard let url = Bundle.main.url(forResource: key, withExtension: "jpg",
                                             subdirectory: "AtelierStills") else { return nil }
            return try? loader.newTexture(URL: url, options: [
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
    }

    func apply(_ item: Int, _ finish: PaintChoice, preset: Int, sequence: Int, spin: Bool) throws {
        guard let device, directory.indices.contains(item + 1), CarStudy.grid.indices.contains(item),
              lightRanges.indices.contains(item), fieldRanges.indices.contains(item), wetRanges.indices.contains(item) else {
            throw AtelierError.unavailable
        }
        if item != self.item {
            let range = lightRanges[item]
            let storage = lightArchive.withUnsafeBytes { bytes -> MTLBuffer? in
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
            let field = try upload(.reflection, data: fieldArchive, range: fieldRanges[item])
            let lamps = try upload(.wet, data: wetArchive, range: wetRanges[item])
            model = try MeshBuffer(device: device, data: archive, block: directory[item + 1])
            carField = field
            wetLamps = lamps
            lightBuffer = storage
            if self.item >= 0 && !freeCamera && (camera == 3 || camera == 9) {
                orbit.center.x += Float(CarStudy.grid[self.item].wheelbase - CarStudy.grid[item].wheelbase)/1000
            }
            if !freeCamera && camera == 11 { orbit = .feature(of: CarStudy.grid[item]) }
            self.item = item
            accessibilityValue = CarStudy.grid[item].team + " " + CarStudy.grid[item].code
        }
        self.finish = finish
        if sequence != self.sequence {
            self.sequence = sequence
            camera = preset
            freeCamera = false
            orbit = preset == 11 ? .feature(of: CarStudy.grid[item]) : OrbitCamera.presets[preset]
            if camera == 3 || camera == 9 {
                orbit.center.x += Float(3390 - CarStudy.grid[item].wheelbase)/1000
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

    private func prepareReflection(width: Int, height: Int, local: Bool) -> MTLRenderPassDescriptor? {
        guard let device, width >= 16, height >= 16 else { return nil }
        // Both half-size passes run in sequence and clear the depth attachment.
        if reflectionDepth?.width != width || reflectionDepth?.height != height {
            let depth = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: depthStencilPixelFormat,
                width: width, height: height, mipmapped: false)
            depth.usage = .renderTarget
            depth.storageMode = .private
            reflectionDepth = device.makeTexture(descriptor: depth)
            reflectionTarget = nil
            localTarget = nil
        }
        if (local ? localTarget : reflectionTarget) == nil {
            let color = MTLTextureDescriptor.texture2DDescriptor(
                pixelFormat: local ? .rgba16Float : colorPixelFormat,
                width: width, height: height, mipmapped: true)
            color.usage = [.renderTarget, .shaderRead]
            color.storageMode = .private
            color.mipmapLevelCount = 4
            if local {
                localTarget = device.makeTexture(descriptor: color)
            } else {
                reflectionTarget = device.makeTexture(descriptor: color)
            }
        }
        guard let target = local ? localTarget : reflectionTarget, let reflectionDepth else { return nil }
        let pass = MTLRenderPassDescriptor()
        pass.colorAttachments[0].texture = target
        pass.colorAttachments[0].clearColor = clearColor
        pass.colorAttachments[0].loadAction = .clear
        pass.colorAttachments[0].storeAction = .store
        pass.depthAttachment.texture = reflectionDepth
        pass.depthAttachment.loadAction = .clear
        pass.depthAttachment.clearDepth = 1
        pass.depthAttachment.storeAction = .dontCare
        return pass
    }

    override func draw(_ rect: CGRect) {
        guard let pipeline, let common, let model, let atlas, let probe, let displayLook, let carField, let wetLamps, let lightBuffer,
              let buffer = queue?.makeCommandBuffer(),
              let pass = currentRenderPassDescriptor, let screen = currentDrawable else { return }
        if fitOnDraw && drawableSize.width > 0 && drawableSize.height > 0 {
            fitOnDraw = false
            if drawableSize.height > drawableSize.width * 0.9 {
                orbit = OrbitCamera(yaw: -0.99, pitch: 0.57, zoom: 1.20, center: SIMD3(-0.27, 0.39, 0))
            }
        }
        if rotating {
            let now = CACurrentMediaTime()
            if previousTime > 0 { orbit.yaw += Float(min(0.08, now-previousTime))*0.38 }
            previousTime = now
        }
        let distance: Float = camera == 5 ? 9.5 : 9
        let lens = (2 * distance) / span
        let car = CarStudy.grid[item]
        let ortho = [1,2,4,7].contains(camera)
        var u = OrbitUniforms(eye: SIMD4(orbit.center + orbit.radial*distance, lens),
            focus: SIMD4(orbit.center, lens*aspect), axis: SIMD4(orbit.right, Float(camera)),
            settings: SIMD4(Float(car.row), finish.special ? 1 : 0, Float(finish.gloss), Float(finish.finish(for: car))),
            base: CarStudy.rgb(finish.color ?? car.base), secondary: CarStudy.rgb(car.second), trim: CarStudy.rgb(car.trim),
            geometry: SIMD4(Float(3390 - car.wheelbase)/1000, Float(car.sweep)/1000,
                            camera == 10 ? 1 : 0, ortho ? 1 : 0))
        if let inspectionPosition {
            u.inspection = SIMD4(inspectionPosition, 0, 0, 1)
        }
        u.secondary.w = Float(car.wingHeight)/1000
        u.trim.w = Float(car.wingBow)/1000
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
            encoder.setVertexBuffer(lightBuffer, offset: 0, index: 2)
            // Use the same pipeline and depth state for the whole pass.
            // stage.z selects the set (-1), body with local reflections
            // (-.25), fallback (0), nearby surfaces (.25) or floor mirror (1).
            let wet = camera == 5
            if u.stage.z <= 0, (wet || darkStudio), !ortho, camera != 10,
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
        if u.geometry.z == 0, let localPipeline,
           let nearby = prepareReflection(width: width / 2, height: height / 2, local: true), let localTarget {
            u.stage.z = 0.25
            if encode(nearby, localPipeline), let blit = buffer.makeBlitCommandEncoder() {
                blit.generateMipmaps(for: localTarget)
                blit.endEncoding()
                localScene = localTarget
            }
        }
        if u.geometry.z == 0, u.eye.y > 0.02, orbit.radial.y < 0.82, let reflectionPipeline,
           let reflected = prepareReflection(width: width / 2, height: height / 2, local: false), let reflectionTarget {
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
        buffer.commit()
    }
}

private struct StageBridge: UIViewRepresentable {
    @Environment(\.colorScheme) private var theme
    let item: Int
    let finish: PaintChoice
    let preset, sequence: Int
    let spin: Bool
    let inspectionPosition: Float?
    let manipulated, reset, failed: () -> Void

    func makeUIView(context: Context) -> ModelStage {
        let view = ModelStage(frame: .zero, device: MTLCreateSystemDefaultDevice())
        do { try view.prepare() } catch { DispatchQueue.main.async { failed() } }
        return view
    }

    func updateUIView(_ view: ModelStage, context: Context) {
        view.darkStudio = theme == .dark
        view.inspectionPosition = inspectionPosition
        view.manipulated = manipulated
        view.reset = reset
        do { try view.apply(item, finish, preset: preset, sequence: sequence, spin: spin) }
        catch { DispatchQueue.main.async { failed() } }
    }

    static func dismantleUIView(_ view: ModelStage, coordinator: ()) {
        view.isPaused = true
        view.manipulated = nil
        view.reset = nil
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
    @State private var failed = false
    @State private var showStills = false
    @State private var inspecting = false
    @State private var lampPosition = 0.0
    @State private var paints: [String: PaintChoice] = [:]
    @AppStorage("paddock.atelier.model.v2") private var selected = "mercedes"
    private var item: Int { CarStudy.grid.firstIndex { $0.id == selected } ?? 0 }
    private var car: CarStudy { CarStudy.grid[item] }
    private var choice: PaintChoice {
        get { paints[car.id] ?? car.factory() }
        nonmutating set { paints[car.id] = newValue }
    }
    private var current: String { choice.color ?? car.base }
    private var paint: Binding<Color> {
        Binding(get: { CarStudy.swatch(current) }, set: { color in
            var r: CGFloat = 0, g: CGFloat = 0, b: CGFloat = 0, a: CGFloat = 1
            if UIColor(color).getRed(&r, green: &g, blue: &b, alpha: &a) {
                let bytes = [r,g,b].map { Int((min(1,max(0,$0))*255).rounded()) }
                choice.color = String(format: "%02x%02x%02x", bytes[0], bytes[1], bytes[2])
            }
        })
    }

    var body: some View {
        Group {
            if failed || CarStudy.grid.isEmpty {
                ContentUnavailableView("车模暂时无法显示", systemImage: "car.side")
                    .onAppear { immersive = false }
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
                                        teamPicker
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
        .fullScreenCover(isPresented: $showStills) {
            AtelierPrints(car: car, viewpoint: preset, paint: choice)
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

    private var photos: some View {
        Button {
            spin = false
            showStills = true
        } label: {
            Image(systemName: "camera.aperture").frame(width: 44, height: 44)
        }
        .glassEffect(.regular.interactive(), in: .circle)
        .accessibilityLabel("光追样片")
        .accessibilityIdentifier("atelier-photos")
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
        let grid = CarStudy.grid
        selected = grid[(item + step + grid.count) % grid.count].id
    }

    private var teamPicker: some View {
        HStack(spacing: 0) {
            Button { select(-1) } label: {
                Image(systemName: "chevron.left").frame(width: 44, height: 44)
            }
            .accessibilityLabel("上一车队").accessibilityIdentifier("atelier-previous")
            Menu {
                ForEach(CarStudy.grid) { model in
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
                    Text(verbatim: car.team).font(.subheadline.bold()).lineLimit(1).minimumScaleFactor(0.65)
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

    private var title: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                teamPicker.layoutPriority(1)
                Spacer(minLength: 0)
                Text(verbatim: car.year + " / " + car.number)
                    .font(.caption.bold()).monospacedDigit().fontDesign(.monospaced)
                    .foregroundStyle(.secondary).lineLimit(1).minimumScaleFactor(0.65)
                expand
            }
            HStack(alignment: .center, spacing: 10) {
                VStack(alignment: .leading, spacing: 0) {
                    Text(verbatim: car.code).font(.system(.largeTitle, design: .default, weight: .black))
                        .italic().tracking(-1.5).lineLimit(1).minimumScaleFactor(0.56)
                    Text(LocalizedStringKey(car.signature)).font(.caption).foregroundStyle(.secondary)
                        .lineLimit(2).minimumScaleFactor(0.76)
                }.layoutPriority(1)
                Spacer(minLength: 0)
                VStack(alignment: .trailing, spacing: 4) {
                    Text(choice.special ? LocalizedStringKey(car.special) : "赛季涂装").font(.subheadline.bold())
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
        StageBridge(item: item, finish: choice, preset: preset, sequence: sequence,
                    spin: spin && phase == .active && !reduceMotion,
                    inspectionPosition: inspecting ? Float(lampPosition) : nil,
                    manipulated: { spin = false; free = true }, reset: { move(0) }, failed: { failed = true })
            .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    private func move(_ index: Int) {
        spin = false
        free = false
        preset = index
        sequence += 1
    }

    private var viewpoints: some View {
        let names: [LocalizedStringKey] = ["全车", "侧面", "俯视", "前翼", "座舱", "正面", "车尾", "底盘", "进气口", "轮毂", "分解", "特写"]
        return GlassEffectContainer(spacing: 4) {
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
            Picker("涂装", selection: Binding(get: { choice.special }, set: { choice.special = $0 })) {
                Text("常规").tag(false)
                Text("分站设计").tag(true)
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
                                choice = mix.paint(special: choice.special)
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
                Button("恢复原漆") { choice = car.factory(special: choice.special) }
                    .font(.footnote).lineLimit(1).minimumScaleFactor(0.75).frame(minHeight: 44).accessibilityIdentifier("atelier-factory")
            }
            HStack(spacing: 0) {
                ForEach(car.swatches, id: \.self) { hex in
                    Button {
                        choice.color = hex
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
