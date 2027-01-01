import QuartzCore
import SwiftUI
import simd

/// A perspective projection shared by the two print faces and the rounded, bevelled rim.
private struct CardProjection {
    let width: Double
    let pose: CardOrientation
    var height: Double { width / KeepsakeCard.aspect }
    var radius: Double { width * 0.042 }
    var halfDepth: Double { width * 0.005 }
    var camera: Double { width * 3.2 }

    func point(_ p: SIMD3<Double>) -> CGPoint {
        let v = pose.rotation.act(p)
        let scale = 1 / (1 - v.z / camera)
        return CGPoint(x: width / 2 + v.x * scale, y: height / 2 + v.y * scale)
    }

    func face(back: Bool) -> ProjectionTransform {
        let side = back ? -1.0 : 1.0
        let u = pose.rotation.act(SIMD3(side, 0, 0))
        let v = pose.rotation.act(SIMD3(0, 1, 0))
        let origin = pose.rotation.act(SIMD3(-width * side / 2, -height / 2, halfDepth * side))
        let w = 1 - origin.z / camera
        var m = CATransform3DIdentity
        m.m11 = u.x - width / 2 * u.z / camera
        m.m12 = u.y - height / 2 * u.z / camera
        m.m14 = -u.z / camera
        m.m21 = v.x - width / 2 * v.z / camera
        m.m22 = v.y - height / 2 * v.z / camera
        m.m24 = -v.z / camera
        m.m41 = origin.x + width / 2 * w
        m.m42 = origin.y + height / 2 * w
        m.m44 = w
        return ProjectionTransform(m)
    }

    // Each ring follows the same corner centres. The sloping outer rings catch a thin highlight.
    func rim(in context: GraphicsContext, light: PosterLight) {
        let lamp = simd_normalize(SIMD3(-0.48 + light.horizontal * 0.4, -0.62 + light.vertical * 0.4, 0.80))
        let eye = SIMD3(0.0, 0, camera)
        let halfVector = simd_normalize(lamp + SIMD3(0, 0, 1))
        let bevel = halfDepth * 0.51
        let rings: [(inset: Double, z: Double)] = [(0, halfDepth), (-bevel, halfDepth - bevel),
                                                    (-bevel, -halfDepth + bevel), (0, -halfDepth)]
        var boundary: [(p: SIMD2<Double>, n: SIMD2<Double>)] = []
        for corner in 0..<4 {
            let center = SIMD2((corner == 0 || corner == 3 ? 1.0 : -1.0) * (width / 2 - radius),
                               (corner < 2 ? 1.0 : -1.0) * (height / 2 - radius))
            for step in 0...8 {
                let angle = (Double(corner) + Double(step) / 8) * .pi / 2
                let n = SIMD2(cos(angle), sin(angle))
                boundary.append((center + radius * n, n))
            }
        }
        for layer in 0..<3 {
            let a = rings[layer], b = rings[layer + 1]
            for index in boundary.indices {
                let s = boundary[index], t = boundary[(index + 1) % boundary.count]
                let n = simd_normalize(s.n + t.n)
                let bevelSlope = (b.inset - a.inset) / (b.z - a.z)
                let normal = pose.rotation.act(simd_normalize(SIMD3(n.x, n.y, bevelSlope)))
                let midpoint = (s.p + t.p) / 2
                let center = pose.rotation.act(SIMD3(midpoint.x, midpoint.y, (a.z + b.z) / 2))
                guard simd_dot(normal, eye - center) > 0 else { continue }
                let diffuse = max(0, simd_dot(normal, lamp))
                let polish = pow(max(0, simd_dot(normal, halfVector)), 14)
                let silver = min(1, (layer == 1 ? 0.22 : 0.39) + diffuse * 0.37 + polish * 0.32)
                func vertex(_ v: (p: SIMD2<Double>, n: SIMD2<Double>), _ ring: (inset: Double, z: Double)) -> CGPoint {
                    let xy = v.p - v.n * ring.inset
                    return point(SIMD3(xy.x, xy.y, ring.z))
                }
                var strip = Path()
                strip.move(to: vertex(s, a))
                strip.addLine(to: vertex(t, a))
                strip.addLine(to: vertex(t, b))
                strip.addLine(to: vertex(s, b))
                strip.closeSubpath()
                context.fill(strip, with: .color(Color(red: silver * 0.94, green: silver * 0.97, blue: silver)))
            }
        }
    }
}

private struct KeepsakeReverse: View {
    let event: DropEvent
    let record: AttendanceRecord?
    let light: SIMD3<Float>
    let master: StudioPrint
    let print: KeepsakePrint
    let inlay: SlabCut?

    var body: some View {
        GeometryReader { geometry in
            let size = geometry.size
            let w = size.width
            let mounted = inlay != nil
            let date = event.keepsakeDate(record: record)
            ZStack(alignment: .leading) {
                Rectangle().fill(.white).colorEffect(ShaderLibrary.reverseStock(.float2(size),
                    .float3(light.x, light.y, light.z), .color(Color(paddockHex: event.accentHex)), .float(print.variation.z)))
                if let inlay {
                    TwinInlay(cut: inlay, light: light, live: true)
                        .frame(width: w * 0.21, height: w * 0.376)
                        .padding(.trailing, w * 0.056)
                        .frame(maxWidth: .infinity, alignment: .trailing)
                } else {
                    Text(verbatim: KeepsakePrint.imprint(for: event))
                    .font(.custom(print.subject.typeface, fixedSize: w * 0.36))
                    .lineLimit(1).minimumScaleFactor(0.6)
                    .frame(width: w * 0.58).rotationEffect(.degrees(-12))
                    .foregroundStyle(Color(white: 0.82).opacity(0.08 + 0.08 * Double(light.z)))
                    .frame(maxWidth: .infinity, alignment: .trailing).accessibilityHidden(true)
                }
                VStack(alignment: .leading, spacing: w * 0.015) {
                    HStack {
                        Text("PADDOCK").tracking(w * 0.006)
                        Spacer()
                        Text(event.isSample ? "SAMPLE" : master.proof ? "设计样张" : "参与纪念卡")
                    }
                    .font(.custom("SpaceMono-Bold", fixedSize: w * 0.031))
                    Spacer(minLength: 0)
                    VStack(alignment: .leading, spacing: w * (mounted ? 0.012 : 0.015)) {
                        Text(event.displayTitle)
                            .font(.system(size: w * (mounted ? 0.057 : 0.067), weight: .semibold, design: .serif))
                            .lineLimit(3).minimumScaleFactor(0.55)
                        if !event.location.isEmpty { Text(event.displayLocation).lineLimit(2) }
                        if let day = record?.localDate { Text(day).timingType() }
                        else if !date.isEmpty { Text(date).timingType().lineLimit(2) }
                        if let note = record?.note, !note.isEmpty { Text(note).italic().lineLimit(2) }
                    }.padding(.trailing, mounted ? w * 0.253 : 0)
                     .minimumScaleFactor(0.7)
                    Spacer(minLength: 0)
                    HStack(alignment: .lastTextBaseline) {
                        Text(LocalizedStringKey(event.typeTitle))
                        Spacer()
                        Text(verbatim: event.edition)
                            .font(.custom("SpaceMono-Bold", fixedSize: w * 0.031)).lineLimit(1)
                    }
                    .foregroundStyle(Color(white: 0.79))
                }
                .font(.system(size: w * (mounted ? 0.033 : 0.039)))
                .padding(.horizontal, w * 0.055).padding(.vertical, w * 0.046)
            }
            .foregroundStyle(.white)
            .clipShape(.rect(cornerRadius: w * 0.042))
        }
    }
}

struct KeepsakeInspector: View {
    let event: DropEvent
    let record: AttendanceRecord?
    let onClose: () -> Void
    var actionTitle: LocalizedStringKey = "活动详情"
    var closeLabel = "返回收藏墙"
    let readEvent: () -> Void
    @State private var shareImage: UIImage?
    @State private var sharing = false

    var body: some View {
        // Freeze decoding outside the per-frame pose and Core Motion closures.
        let master = StudioPrint(event: event, record: record)
        let print = KeepsakePrint(event: event)
        let inset = master.plate == .munich || master.plate == .silverstone
        let inlay = master.cut ?? (inset ? SlabCut(event: event) : nil)
        let visit = record?.personalPrintDay != nil ? master.printedDay.map { AppLanguage.format("记录于 %@", $0) } : nil
        CardInspector(title: event.displayTitle, label: [event.displayTitle, event.displayLocation, event.keepsakeDate(record: record), visit ?? ""]
            .filter { !$0.isEmpty }.joined(separator: "，"), closeLabel: closeLabel, onClose: onClose) { light in
            StudioFace(print: master, light: light, inspecting: true)
        } reverse: { light in
            KeepsakeReverse(event: event, record: record, light: light, master: master, print: print, inlay: inlay)
        } actions: {
            if record != nil {
                Button {
                    let face = StudioFace(print: master)
                        .frame(width: 640, height: 640 / KeepsakeCard.aspect)
                    let renderer = ImageRenderer(content: face)
                    renderer.scale = 2
                    shareImage = renderer.uiImage
                    sharing = shareImage != nil
                } label: { Image(systemName: "square.and.arrow.up").frame(width: 46, height: 46) }
                .accessibilityLabel("分享纪念卡").accessibilityIdentifier("share-keepsake")
            }
            Button(actionTitle, action: readEvent)
                .padding(.horizontal, 14).frame(minHeight: 44)
                .glassEffect(.regular.interactive(), in: .capsule)
                .accessibilityIdentifier("keepsake-event-details")
        }
        .sheet(isPresented: $sharing) { if let shareImage { CardShareSheet(image: shareImage) } }
    }
}

/// A turn only needs a frame source while the card is moving. Keep the frame
/// callbacks out of the generic inspector's async task and its cancellation path.
@MainActor @Observable
private final class CardTurnDriver {
    private(set) var pose = CardOrientation()
    @ObservationIgnored private var link: CADisplayLink?
    @ObservationIgnored private var start = CardOrientation().rotation
    @ObservationIgnored private var target = CardOrientation().rotation
    @ObservationIgnored private var began: CFTimeInterval = 0

    // The run loop retains the link, which retains its target. Never retain the
    // driver through that chain, even when the inspector is removed mid-frame.
    @MainActor private final class Tick: NSObject {
        weak var owner: CardTurnDriver?

        @objc func advance(_ sender: CADisplayLink) {
            guard let owner else { sender.invalidate(); return }
            owner.advance(sender)
        }
    }

    func cancel() {
        link?.invalidate()
        link = nil
    }

    func finish() {
        guard link != nil else { return }
        cancel()
        pose.rotation = target
    }

    func drag(dx: Double, dy: Double, width: Double) {
        cancel()
        pose.drag(dx: dx, dy: dy, width: width)
    }

    func twist(_ angle: Double) {
        cancel()
        pose.turn(angle: angle, axis: SIMD3(0, 0, 1))
    }

    func flip(reduceMotion: Bool) {
        // A second tap reverses the pending turn, even before the halfway point.
        let facing = link == nil ? pose.normal.z : target.act(SIMD3(0, 0, 1)).z
        aim(at: simd_quatd(angle: facing >= 0 ? .pi : 0, axis: SIMD3(0, 1, 0)),
            reduceMotion: reduceMotion)
    }

    func aim(at destination: simd_quatd, reduceMotion: Bool) {
        cancel()
        guard !reduceMotion else { pose.rotation = destination; return }
        start = pose.rotation
        target = destination
        began = CACurrentMediaTime()
        let tick = Tick()
        tick.owner = self
        let next = CADisplayLink(target: tick, selector: #selector(Tick.advance(_:)))
        next.preferredFrameRateRange = CAFrameRateRange(minimum: 30, maximum: 60, preferred: 60)
        link = next
        next.add(to: .main, forMode: .common)
    }

    private func advance(_ sender: CADisplayLink) {
        guard sender === link else { return }
        let t = max(0, (sender.targetTimestamp - began) / 0.32)
        guard t < 1 else { finish(); return }
        pose.rotation = simd_slerp(start, target, t * t * (3 - 2 * t))
    }
}

@MainActor
struct CardInspector<Front: View, Reverse: View, Actions: View>: View {
    let title: String
    let label: String
    let closeLabel: String
    let onClose: () -> Void
    @ViewBuilder let front: (SIMD3<Float>) -> Front
    @ViewBuilder let reverse: (SIMD3<Float>) -> Reverse
    @ViewBuilder let actions: () -> Actions
    @Environment(PosterMotionSource.self) private var source
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.dynamicTypeSize) private var type
    @Environment(\.verticalSizeClass) private var vertical
    @Environment(\.colorScheme) private var scheme
    @State private var consumer = UUID()
    @Environment(\.scenePhase) private var phase
    @State private var turn = CardTurnDriver()
    @State private var lastDrag = CGSize.zero
    @State private var lastTwist = 0.0
    private var pose: CardOrientation { turn.pose }

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Button(action: onClose) { Image(systemName: "chevron.backward").frame(width: 46, height: 46) }
                    .glassEffect(.regular.interactive(), in: .circle)
                    .accessibilityLabel(Text(LocalizedStringKey(closeLabel))).accessibilityIdentifier("close-detail")
                Spacer()
                actions()
            }
            .buttonStyle(.plain).padding(.horizontal, 20)
            if vertical == .compact {
                HStack(spacing: 8) {
                    stage
                    ScrollView { controls }.frame(maxWidth: 235)
                }
            } else {
                stage
                if type.isAccessibilitySize {
                    ScrollView { controls }.frame(maxHeight: 215)
                } else { controls }
            }
        }
        .background {
            RadialGradient(colors: scheme == .dark ? [Color(white: 0.16), .black] : [Color(white: 0.97), Color(white: 0.87)],
                           center: .center, startRadius: 30, endRadius: 540).ignoresSafeArea()
        }
        .toolbar(.hidden, for: .navigationBar)
        .onAppear { source.show(consumer, true) }
        .onDisappear { turn.cancel(); source.show(consumer, false) }
        .onChange(of: phase) { _, value in
            if value != .active {
                turn.finish()
                lastDrag = .zero
                lastTwist = 0
            }
        }
        .onChange(of: reduceMotion) { _, enabled in
            if enabled { turn.finish() }
        }
    }

    private var controls: some View {
        VStack(spacing: 11) {
            Text(title).font(.headline).multilineTextAlignment(.center)
            Text("拖动旋转 · 双指扭转").font(.subheadline).foregroundStyle(.secondary)
            HStack(spacing: 12) {
                Button { turn.flip(reduceMotion: reduceMotion) } label: { Label("翻面", systemImage: "arrow.triangle.2.circlepath") }
                    .accessibilityIdentifier("keepsake-flip")
                Button { turn.aim(at: CardOrientation().rotation, reduceMotion: reduceMotion) } label: { Label("复位", systemImage: "arrow.counterclockwise") }
                    .disabled(abs(pose.rotation.real) > 0.999999)
                    .accessibilityIdentifier("keepsake-reset")
            }
            .buttonStyle(.glass).controlSize(.large)
        }.padding(.horizontal, 16).padding(.bottom, 22)
    }

    private var stage: some View {
        GeometryReader { bounds in
            let width = max(1, min(640, bounds.size.width / 1.21, bounds.size.height / 1.21))
            let shape = CardProjection(width: width, pose: pose)
            let sensor = source.light
            let facing = pose.normal.z
            ZStack {
                Canvas { context, canvas in
                    context.translateBy(x: (canvas.width - shape.width) / 2, y: (canvas.height - shape.height) / 2)
                    shape.rim(in: context, light: sensor)
                }
                .frame(width: width * 1.21, height: width * 1.21)
                if facing > shape.halfDepth / shape.camera {
                    front(reduceMotion ? .zero : pose.illumination(from: sensor, back: false))
                        .frame(width: width, height: shape.height)
                        .projectionEffect(shape.face(back: false))
                } else if facing < -shape.halfDepth / shape.camera {
                    reverse(reduceMotion ? .zero : pose.illumination(from: sensor, back: true))
                        .frame(width: width, height: shape.height)
                        .projectionEffect(shape.face(back: true))
                }
            }
            .frame(width: width, height: shape.height)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(Text(label))
            .accessibilityValue(Text(LocalizedStringKey(pose.sideName)))
            .accessibilityHint("上下轻扫转动四分之一圈，或使用翻面按钮")
            .accessibilityAdjustableAction { direction in
                let angle = direction == .increment ? Double.pi / 2 : -Double.pi / 2
                turn.aim(at: simd_quatd(angle: angle, axis: SIMD3(0, 1, 0)) * pose.rotation,
                         reduceMotion: reduceMotion)
            }
            .accessibilityIdentifier("keepsake-face")
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .contentShape(.rect)
            .gesture(DragGesture(minimumDistance: 2, coordinateSpace: .global)
                .onChanged { value in
                    turn.drag(dx: value.translation.width - lastDrag.width,
                              dy: value.translation.height - lastDrag.height, width: width)
                    lastDrag = value.translation
                }.onEnded { _ in lastDrag = .zero })
            .simultaneousGesture(RotateGesture().onChanged { value in
                turn.twist(value.rotation.radians - lastTwist)
                lastTwist = value.rotation.radians
            }.onEnded { _ in lastTwist = 0 })
        }
    }
}
