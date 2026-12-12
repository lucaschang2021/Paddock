import SwiftUI
import MetalKit
import simd

private struct Study: Decodable, Identifiable {
    let id, team, code, base, second, trim, special, number: String
    static let grid: [Study] = {
        guard let url = Bundle.main.url(forResource: "Atelier", withExtension: "json"),
              let data = try? Data(contentsOf: url),
              let rows = try? JSONDecoder().decode([Study].self, from: data),
              rows.map(\.id) == TeamLivery.allCases.filter({ $0 != .official }).map(\.rawValue)
        else { return [] }
        return rows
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

// Only local preferences. Does not write to the user's garage, attendance records or event API.
private struct PaintChoice: Codable, Equatable {
    var special = true
    var color: String?
    var gloss = 0.79
}
private struct OrbitCamera {
    var yaw: Float = -0.715
    var pitch: Float = 0.355
    var zoom: Float = 1
    var center = SIMD3<Float>(-0.268, 0.385, 0)
    static let presets: [OrbitCamera] = [
        .init(), .init(yaw: 0, pitch: 0.105, center: SIMD3(0, 0.42, 0)),
        .init(yaw: 0, pitch: .pi/2, zoom: 1.02, center: SIMD3(0, 0.38, 0)),
        .init(yaw: -.pi/2, pitch: 1.12, zoom: 2.61, center: SIMD3(-2.305, 0.155, 0)),
        .init(yaw: -0.67, pitch: 0.8, zoom: 3.1, center: SIMD3(-0.19, 0.555, 0))
    ]
    var radial: SIMD3<Float> { SIMD3(sin(yaw)*cos(pitch), sin(pitch), cos(yaw)*cos(pitch)) }
    var right: SIMD3<Float> { SIMD3(cos(yaw), 0, -sin(yaw)) }
    func span(aspect: Float) -> Float {
        max(5.96, aspect * (2.93 + 1.88 * abs(sin(pitch)*sin(yaw)))) / zoom
    }
}

private struct OrbitUniforms {
    var eye, focus, axis, settings, base, secondary, trim: SIMD4<Float>
}

private enum AtelierError: Error { case unavailable }

@MainActor
private final class ModelStage: MTKView {
    private var queue: MTLCommandQueue?
    private var pipeline: MTLRenderPipelineState?
    private var depthState: MTLDepthStencilState?
    private var geometry: MTLBuffer?
    private var atlas: MTLTexture?
    private var indexOffset = 0, indexCount = 0
    private var item = 0
    private var finish = PaintChoice()
    private var orbit = OrbitCamera()
    private var sequence = -1
    private var previousTime: CFTimeInterval = 0
    private var rotating = false
    var manipulated: (() -> Void)?
    var reset: (() -> Void)?

    func prepare() throws {
        guard let device, let library = device.makeDefaultLibrary(),
              let commands = device.makeCommandQueue(),
              let source = Bundle.main.url(forResource: "Atelier", withExtension: "mesh"),
              let image = Bundle.main.url(forResource: "Insignia", withExtension: "png")
        else { throw AtelierError.unavailable }
        let data = try Data(contentsOf: source, options: .mappedIfSafe)
        guard data.count >= 16 else { throw AtelierError.unavailable }
        let header = data.withUnsafeBytes { $0.loadUnaligned(as: SIMD4<UInt32>.self) }
        indexOffset = 16 + Int(header.z)*32
        indexCount = Int(header.w)
        guard header.x == 0x50444631, header.y == 1, indexCount > 0, indexCount % 3 == 0,
              indexOffset+indexCount*4 == data.count else { throw AtelierError.unavailable }
        geometry = data.withUnsafeBytes {
            device.makeBuffer(bytes: $0.baseAddress!, length: $0.count, options: .storageModeShared)
        }
        queue = commands
        atlas = try MTKTextureLoader(device: device).newTexture(URL: image, options: [
            .SRGB: false, .generateMipmaps: true, .origin: MTKTextureLoader.Origin.topLeft
        ])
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
        descriptor.rasterSampleCount = sampleCount
        pipeline = try device.makeRenderPipelineState(descriptor: descriptor)
        let depth = MTLDepthStencilDescriptor()
        depth.depthCompareFunction = .less
        depth.isDepthWriteEnabled = true
        depthState = device.makeDepthStencilState(descriptor: depth)
        guard geometry != nil, depthState != nil else { throw AtelierError.unavailable }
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

    func apply(_ item: Int, _ finish: PaintChoice, preset: Int, sequence: Int, spin: Bool) {
        self.item = item
        self.finish = finish
        if sequence != self.sequence {
            self.sequence = sequence
            orbit = OrbitCamera.presets[preset]
        }
        if rotating != spin {
            rotating = spin
            previousTime = 0
            isPaused = !spin
            enableSetNeedsDisplay = !spin
        }
        setNeedsDisplay()
    }

    @objc private func restore() { reset?() }
    @objc private func drag(_ gesture: UIPanGestureRecognizer) {
        let delta = gesture.translation(in: self)
        gesture.setTranslation(.zero, in: self)
        if gesture.state == .began { manipulated?() }
        if gesture.numberOfTouches > 1 {
            let units = orbit.span(aspect: Float(bounds.width/max(1, bounds.height))) / Float(max(1, bounds.width))
            let offset = orbit.right * Float(delta.x) - simd_cross(orbit.radial, orbit.right) * Float(delta.y)
            orbit.center = simd_clamp(orbit.center - units*offset, SIMD3(-2.6,-0.35,-1.1), SIMD3(2.6,1.35,1.1))
        } else {
            orbit.yaw -= Float(delta.x)*0.009
            orbit.pitch += Float(delta.y)*0.009
        }
        setNeedsDisplay()
    }

    @objc private func pinch(_ gesture: UIPinchGestureRecognizer) {
        if gesture.state == .began { manipulated?() }
        orbit.zoom = min(5, max(0.65, orbit.zoom * Float(gesture.scale)))
        gesture.scale = 1
        setNeedsDisplay()
    }

    override func draw(_ rect: CGRect) {
        guard let pipeline, let geometry, let atlas, let buffer = queue?.makeCommandBuffer(),
              let pass = currentRenderPassDescriptor, let screen = currentDrawable,
              let encoder = buffer.makeRenderCommandEncoder(descriptor: pass) else { return }
        if rotating {
            let now = CACurrentMediaTime()
            if previousTime > 0 { orbit.yaw += Float(min(0.08, now-previousTime))*0.38 }
            previousTime = now
        }
        let aspect = Float(drawableSize.width/max(1,drawableSize.height))
        let lens = 18 / orbit.span(aspect: aspect)
        let car = Study.grid[item]
        var u = OrbitUniforms(eye: SIMD4(orbit.center + orbit.radial*9, lens),
            focus: SIMD4(orbit.center, lens*aspect), axis: SIMD4(orbit.right, 0),
            settings: SIMD4(Float(item), finish.special ? 1 : 0, Float(finish.gloss), 0),
            base: Study.rgb(finish.color ?? car.base), secondary: Study.rgb(car.second), trim: Study.rgb(car.trim))
        encoder.setRenderPipelineState(pipeline)
        encoder.setDepthStencilState(depthState)
        encoder.setVertexBuffer(geometry, offset: 16, index: 0)
        encoder.setVertexBytes(&u, length: MemoryLayout<OrbitUniforms>.stride, index: 1)
        encoder.setFragmentBytes(&u, length: MemoryLayout<OrbitUniforms>.stride, index: 1)
        encoder.setFragmentTexture(atlas, index: 0)
        encoder.drawIndexedPrimitives(type: .triangle, indexCount: indexCount, indexType: .uint32,
                                      indexBuffer: geometry, indexBufferOffset: indexOffset)
        encoder.endEncoding()
        buffer.present(screen)
        buffer.commit()
    }
}

private struct StageBridge: UIViewRepresentable {
    let item: Int
    let finish: PaintChoice
    let preset, sequence: Int
    let spin: Bool
    let manipulated, reset, failed: () -> Void

    func makeUIView(context: Context) -> ModelStage {
        let view = ModelStage(frame: .zero, device: MTLCreateSystemDefaultDevice())
        do { try view.prepare() } catch { DispatchQueue.main.async { failed() } }
        return view
    }

    func updateUIView(_ view: ModelStage, context: Context) {
        view.manipulated = manipulated
        view.reset = reset
        view.apply(item, finish, preset: preset, sequence: sequence, spin: spin)
    }

    static func dismantleUIView(_ view: ModelStage, coordinator: ()) {
        view.isPaused = true
        view.manipulated = nil
        view.reset = nil
    }
}

struct Atelier: View {
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var phase
    @Environment(\.colorScheme) private var theme
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @AppStorage("paddock.atelier.paint.v1") private var saved = Data()
    @AppStorage("paddock.atelier.team") private var team = "mercedes"
    @State private var preset = 0
    @State private var sequence = 0
    @State private var free = false
    @State private var spin = false
    @State private var failed = false
    @State private var immersive = false
    @State private var paints: [String: PaintChoice] = [:]
    private var item: Int { Study.grid.firstIndex { $0.id == team } ?? 0 }
    private var car: Study { Study.grid[item] }
    private var choice: PaintChoice {
        get { paints[car.id] ?? PaintChoice() }
        nonmutating set { paints[car.id] = newValue }
    }
    private var current: String { choice.color ?? car.base }
    private var paint: Binding<Color> {
        Binding(get: { Study.swatch(current) }, set: { color in
            var r: CGFloat = 0, g: CGFloat = 0, b: CGFloat = 0, a: CGFloat = 1
            if UIColor(color).getRed(&r, green: &g, blue: &b, alpha: &a) {
                let bytes = [r,g,b].map { Int((min(1,max(0,$0))*255).rounded()) }
                choice.color = String(format: "%02x%02x%02x", bytes[0], bytes[1], bytes[2])
            }
        })
    }

    var body: some View {
        NavigationStack {
            Group {
                if failed || Study.grid.isEmpty {
                    ContentUnavailableView("车模暂时无法显示", systemImage: "car.side")
                } else {
                    GeometryReader { geo in
                        let compact = geo.size.height < 450
                        VStack(spacing: 0) {
                            if !immersive && !compact { title }
                            stage
                            viewpoints
                            if !immersive && !compact {
                                Divider()
                                if typeSize.isAccessibilitySize || geo.size.height < 635 {
                                    ScrollView { tools }.frame(height: min(230,geo.size.height*0.36))
                                } else { tools }
                            }
                        }
                        .background(backdrop)
                    }
                }
            }
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button { dismiss() } label: { Image(systemName: "xmark") }
                        .accessibilityLabel("关闭车模馆").accessibilityIdentifier("atelier-close")
                }
                if !Study.grid.isEmpty {
                    ToolbarItem(placement: .principal) {
                        Menu {
                            ForEach(Study.grid) { entry in
                                Button {
                                    team = entry.id
                                    move(0)
                                } label: {
                                    if entry.id == car.id { Label(entry.team, systemImage: "checkmark") }
                                    else { Text(verbatim: entry.team) }
                                }
                                .accessibilityIdentifier("team-" + entry.id)
                            }
                        } label: {
                            HStack(spacing: 7) {
                                Circle().fill(Study.swatch(car.trim)).frame(width: 10, height: 10)
                                Text(verbatim: car.team).font(.headline).lineLimit(1).minimumScaleFactor(0.7)
                                Image(systemName: "chevron.down").font(.caption.bold())
                            }.foregroundStyle(.primary).frame(minHeight: 44)
                        }
                        .accessibilityIdentifier("atelier-team")
                    }
                    ToolbarItem(placement: .topBarTrailing) {
                        Button { immersive.toggle() } label: {
                            Image(systemName: immersive ? "arrow.down.right.and.arrow.up.left" : "arrow.up.left.and.arrow.down.right")
                        }.accessibilityLabel(immersive ? "显示调色板" : "全屏查阅").accessibilityIdentifier("atelier-full")
                    }
                }
            }
        }
        .onAppear { paints = (try? JSONDecoder().decode([String:PaintChoice].self, from: saved)) ?? [:] }
        .onChange(of: paints) { _, value in
            if let data = try? JSONEncoder().encode(value) { saved = data }
        }
    }

    private var title: some View {
        HStack(alignment: .top) {
            VStack(alignment: .leading, spacing: 3) {
                Text(verbatim: "2026  /  NO. " + car.number).font(.caption.bold()).monospacedDigit().fontDesign(.monospaced)
                Text(verbatim: car.code).font(.system(size: 50, weight: .black)).italic().tracking(-2.5)
                    .lineLimit(1).minimumScaleFactor(0.5)
            }.layoutPriority(1)
            Spacer(minLength: 10)
            VStack(alignment: .trailing, spacing: 5) {
                Text(choice.special ? LocalizedStringKey(car.special) : "赛季涂装").font(.subheadline.bold())
                Text(choice.special && item != 0 ? "分站概念设计" : "非官方车模").font(.caption).foregroundStyle(.secondary)
            }.multilineTextAlignment(.trailing).lineLimit(2)
        }
        .padding(.horizontal, 21).padding(.top, 11)
        .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
    }

    private var backdrop: some View {
        let dark = theme == .dark
        return LinearGradient(colors: (dark ? ["141417","393e43","1b1d21","141417","141417"]
                                              : ["f5f5f7","fafafb","d7dade","f5f5f7","f5f5f7"]).map(Study.swatch),
                            startPoint: .top, endPoint: .bottom).ignoresSafeArea()
    }

    private var stage: some View {
        StageBridge(item: item, finish: choice, preset: preset, sequence: sequence,
                    spin: spin && phase == .active && !reduceMotion,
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
        let names: [LocalizedStringKey] = ["全车", "侧面", "俯视", "前翼", "座舱"]
        return GlassEffectContainer(spacing: 9) {
            HStack(spacing: 6) {
                ScrollView(.horizontal) {
                    HStack(spacing: 0) {
                        ForEach(names.indices, id: \.self) { index in
                            Button { move(index) } label: {
                                Text(names[index]).font(.footnote.weight(.medium))
                                    .padding(.horizontal, 7).frame(minWidth: 44, minHeight: 44)
                                    .foregroundStyle(!free && index == preset ? Color(uiColor: .systemBackground) : .primary)
                                    .background(!free && index == preset ? Color.primary : .clear, in: Capsule())
                            }
                            .accessibilityIdentifier("atelier-view-\(index)")
                        }
                    }.padding(3).glassEffect(.regular, in: .capsule)
                }.scrollIndicators(.hidden).frame(height: 53)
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
        VStack(alignment: .leading, spacing: 13) {
            Picker("涂装", selection: Binding(get: { choice.special }, set: { choice.special = $0 })) {
                Text("常规").tag(false)
                Text("分站限定").tag(true)
            }.pickerStyle(.segmented).accessibilityIdentifier("atelier-edition")
            HStack {
                Text("车漆").font(.subheadline.bold())
                Text(verbatim: "#" + current.uppercased()).font(.caption.monospaced()).foregroundStyle(.secondary)
                Spacer()
                Button("恢复原漆") { choice = PaintChoice(special: choice.special) }
                    .font(.footnote).accessibilityIdentifier("atelier-factory")
            }
            HStack(spacing: 0) {
                ForEach(["f1eee6","373b42","cf2033","ee752a","04bda1","2558cd"],id: \.self) { hex in
                    Button {
                        choice.color = hex
                    } label: {
                        Circle().fill(Study.swatch(hex).gradient).frame(width: 31, height: 31)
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
        .padding(.horizontal, 21).padding(.vertical, 14)
    }
}
