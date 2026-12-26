import SwiftUI

/// The same print master is used for the wall, inspection and offline sharing.
struct StudioFace: View {
    let print: StudioPrint
    private let input: SIMD3<Float>
    var inspecting = false
    @Environment(\.wallMotion) private var source
    @Environment(\.accessibilityReduceMotion) private var reduce
    @Environment(\.displayScale) private var displayScale
    @State private var consumer = UUID()
    @State private var visible = false

    init(print: StudioPrint, light: SIMD3<Float> = .zero, inspecting: Bool = false) {
        self.print = print
        self.input = light
        self.inspecting = inspecting
    }

    private var light: SIMD3<Float> {
        if reduce { return .zero }
        guard !inspecting, !print.proof, visible, let value = source?.light else { return input }
        return SIMD3(Float(value.horizontal), Float(value.vertical), Float(value.highlight))
    }

    private var photograph: String? {
        print.direction.asset.flatMap { SlabEdition.photograph(for: $0) }
    }

    private var bleed: CGFloat {
        // The KLCC spires start three pixels below the top of the photograph.
        if print.plate == .klcc { return 1 }
        if print.plate == .silverstone { return 1.006 }
        if print.plate != nil { return 1.04 }
        return print.proof ? 1.018 : 1.04 + print.phase * 0.08
    }

    private var parallax: CGFloat {
        if print.plate == .klcc { return 0 }
        if print.plate == .silverstone { return 0.002 }
        return min(CGFloat(print.direction.parallax), (bleed - 1) * 0.48)
    }

    var body: some View {
        Color.clear.aspectRatio(KeepsakeCard.aspect, contentMode: .fit).overlay {
            GeometryReader { g in
                let w = g.size.width
                let h = g.size.height
                ZStack {
                    Color(paddockHex: print.direction.ink)
                    if let cut = print.cut, let car = cut.mount.vehicle {
                        VehicleStock(cut: cut, car: car, light: light, live: inspecting || visible,
                                     engraved: print.finish == .apex)
                    } else if let cut = print.cut {
                        let grating = cut.grating
                        InlayStock(cut: cut, pair: print.thumbnailPlate)
                            .equatable()
                            .layerEffect(ShaderLibrary.studioVarnish(.float2(g.size),
                                .float3(light.x, light.y, light.z), .float(print.foilPlate),
                                .float3(grating.x, grating.y, grating.z)),
                                maxSampleOffset: CGSize(width: 1.4, height: 1.4),
                                isEnabled: inspecting || visible)
                    } else if let art = photograph, let finish = print.finish {
                        Image(art).resizable().scaledToFill()
                            .frame(width: w, height: h)
                            .clipped()
                            .layerEffect(ShaderLibrary.printedStock(.float2(g.size),
                                .float3(light.x, light.y, light.z), .float(Float(finish.rawValue)),
                                .float(Float(displayScale))),
                                maxSampleOffset: CGSize(width: 1, height: 1), isEnabled: inspecting || visible)
                        if !inspecting && !visible {
                            StationaryPress(finish: finish)
                        }
                    } else if let art = photograph {
                        Image(art).resizable().scaledToFill()
                            .frame(width: w, height: h)
                            .clipped()
                            .layerEffect(ShaderLibrary.studioVarnish(.float2(g.size),
                                .float3(light.x, light.y, light.z), .float(print.foilPlate), .float3(0, 1, 0)),
                                maxSampleOffset: CGSize(width: 1.4, height: 1.4), isEnabled: inspecting || visible)
                            .scaleEffect(bleed)
                            .offset(x: CGFloat(light.x) * w * parallax, y: CGFloat(light.y) * h * parallax)
                    } else {
                        engravedField
                    }
                    if print.finish == nil && source == nil && !inspecting && print.cut?.mount.vehicle == nil {
                        TransferFoil(plate: print.plate, cut: print.cut)
                    }
                    if !print.proof && print.plate == nil && print.fingerprint == nil { editionLines }
                    if print.finish == nil {
                        LinearGradient(colors: [.clear, .white.opacity(0.03), Color(paddockHex: print.direction.foil).opacity(0.32 + print.direction.reflection * Double(light.z)),
                                                .white.opacity(0.27), .clear],
                                       startPoint: UnitPoint(x: -0.38 + Double(light.x) * 0.85 + print.phase * 0.35, y: 0.72),
                                       endPoint: UnitPoint(x: 0.62 + Double(light.x) * 0.85 + print.phase * 0.35, y: Double(light.y) * 0.42))
                            .blendMode(.softLight)
                    }
                    if print.finish == .apex {
                        StudyLettering(master: print, finish: .apex, width: w, height: h)
                    } else if let cut = print.cut, cut.mount.vehicle != nil {
                        VehicleLettering(master: print, width: w)
                    } else if let cut = print.cut {
                        if cut.mount == .gold {
                            CornerInlay(cut: cut, light: light, live: inspecting || visible)
                                .frame(width: w * 0.39, height: w * 0.38)
                                .offset(x: w * 0.246, y: -h * 0.036)
                        } else {
                            TwinInlay(cut: cut, light: light, live: inspecting || visible)
                                .frame(width: w * 0.255, height: w * 0.435)
                                .offset(y: -h * 0.044)
                        }
                        InlayLettering(master: print, cut: cut, width: w)
                    } else if let plate = print.plate {
                        SlabLettering(edition: plate, master: print, width: w)
                    } else if let finish = print.finish, finish.conceptPhoto != nil {
                        StudyLettering(master: print, finish: finish, width: w, height: h)
                    } else {
                        typography(w: w, h: h)
                    }
                    if !print.proof || print.plate != nil || print.cut != nil {
                        FoilRegister(key: print.fingerprint ?? print.serial,
                                     light: light, live: inspecting || visible)
                            .frame(width: w * 0.87, height: w * 0.01)
                            .offset(y: h * 0.473)
                    }
                }
                .frame(width: w, height: h)
                .clipped().clipShape(.rect(cornerRadius: w * 0.043))
            }
        }
        .onScrollVisibilityChange(threshold: 0.12) { active in
            guard !inspecting, !print.proof, let source else { return }
            visible = active
            source.show(consumer, active)
        }
        .onDisappear {
            if visible { source?.show(consumer, false); visible = false }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel([print.title, print.subject, print.proof ? AppLanguage.text(print.caption) : print.caption, print.serial].joined(separator: "，"))
    }

    @ViewBuilder private func typography(w: CGFloat, h: CGFloat) -> some View {
        let city = print.direction.layout == .popup
        let wide = print.direction.layout == .watch
        VStack(alignment: city ? .trailing : .leading, spacing: h * 0.023) {
            HStack {
                Text("PADDOCK").tracking(w * 0.005)
                Spacer()
                Text(verbatim: (print.proof ? "SAMPLE · ED. " : "ED. ") + print.serial)
            }.font(.custom("SpaceMono-Bold", fixedSize: w * 0.026))
                .padding(.horizontal, w * 0.015).padding(.vertical, h * 0.009)
            Spacer(minLength: 0)
            VStack(alignment: city ? .trailing : .leading, spacing: h * 0.017) {
                Text(verbatim: print.subject).font(.custom("SpaceMono-Bold", fixedSize: w * 0.029))
                    .tracking(w * 0.002).lineLimit(1)
                Text(verbatim: print.title)
                    .font(.custom(print.direction.font,
                                  fixedSize: w * (wide ? 0.147 : 0.109)))
                    .lineSpacing(-h * 0.04).lineLimit(3).minimumScaleFactor(0.42)
                Text(verbatim: print.proof ? AppLanguage.text(print.caption) : print.caption).font(.system(size: w * 0.028, weight: .semibold)).timingType()
                    .lineLimit(3).minimumScaleFactor(0.72)
            }
            .multilineTextAlignment(city ? .trailing : .leading)
            .padding(w * 0.014)
            .frame(maxWidth: wide ? w : w * 0.62, alignment: city ? .trailing : .leading)
        }
        .foregroundStyle(city ? Color.black : .white)
        .padding(w * 0.042)
        .background { archiveContrast(city: city, wide: wide) }
    }

    // Keep the falloff on the original photograph, independent of the
    // title and the changing length of the localized edition label.
    private func archiveContrast(city: Bool, wide: Bool) -> some View {
        let paper = city ? Color(paddockHex: "EFE6D6") : Color.black
        return ZStack {
            if wide {
                LinearGradient(colors: [.black.opacity(0.82), .black.opacity(0.43), .clear],
                    startPoint: .bottom, endPoint: UnitPoint(x: 0.5, y: 0.24))
            } else {
                LinearGradient(stops: [.init(color: paper.opacity(city ? 0.94 : 0.59), location: 0),
                    .init(color: paper.opacity(city ? 0.79 : 0.41), location: 0.37),
                    .init(color: .clear, location: 0.77)],
                    startPoint: city ? .trailing : .leading, endPoint: city ? .leading : .trailing)
            }
            LinearGradient(colors: [paper.opacity(city ? 0.91 : 0.75), .clear],
                startPoint: .top, endPoint: UnitPoint(x: 0.5, y: 0.25))
        }
    }

    private var editionLines: some View {
        Canvas { ctx, size in
            let w = size.width, h = size.height
            for index in 0..<9 {
                let x = w * (0.57 + 0.035 * Double(index))
                var path = Path()
                path.move(to: CGPoint(x: x, y: -h * 0.1))
                path.addQuadCurve(to: CGPoint(x: w * (0.65 + print.phase * 0.4), y: h * 1.1),
                                  control: CGPoint(x: w * print.phase, y: h * 0.5))
                ctx.stroke(path, with: .color(.white.opacity(0.15)), lineWidth: w * 0.0018)
            }
        }
    }

    private var engravedField: some View {
        Canvas { ctx, size in
            let w = size.width, h = size.height
            let foil = Color(paddockHex: print.direction.foil).mix(with: .white, by: 0.62)
            ctx.fill(Path(CGRect(origin: .zero, size: size)), with: .linearGradient(
                Gradient(colors: [.black, Color(paddockHex: print.direction.ink).mix(with: .black, by: 0.32)]),
                startPoint: .zero, endPoint: CGPoint(x: w, y: h)))
            if let key = print.fingerprint {
                // Each hex digit controls a separate contour. Keep the left half
                // quiet for long event names, including languages without spaces.
                let values = key.compactMap { $0.hexDigitValue }.map { CGFloat($0) / 15 }
                ctx.translateBy(x: w * 0.78, y: h * 0.49)
                for (i, v) in values.enumerated() {
                    let r = w * (0.042 + 0.009 * CGFloat(i))
                    var line = Path()
                    let count: Int
                    switch print.theme {
                    case .appearance: count = 3
                    case .popup: count = 4
                    case .sponsor: count = 5
                    case .fan: count = 12
                    case .exhibition: count = 6
                    case .watch: count = 2
                    case .collaboration: count = 8
                    }
                    for j in 0...96 {
                        let a = CGFloat(j) * .pi / 48
                        let wave = cos(a * CGFloat(count) + CGFloat(i) * 0.14)
                        let radius = r * (1 + (0.08 + 0.14 * v) * wave)
                        let point = CGPoint(x: radius * cos(a), y: radius * sin(a))
                        if j == 0 { line.move(to: point) } else { line.addLine(to: point) }
                    }
                    ctx.stroke(line, with: .color(foil.opacity(0.38 + 0.5 * Double(v))),
                               lineWidth: w * (0.001 + 0.002 * v))
                }
                return
            }
            ctx.translateBy(x: w * (0.67 + 0.12 * print.phase), y: h * 0.47)
            ctx.rotate(by: .degrees(-18 + print.phase * 32))
            for i in 0..<32 {
                let r = w * (0.06 + 0.009 * Double(i))
                var p = Path()
                switch print.direction.layout {
                case .sponsor:
                    p.addEllipse(in: CGRect(x: -r, y: -r * 0.45, width: 2*r, height: r * 0.9))
                    ctx.rotate(by: .degrees(3))
                case .exhibition:
                    p.addRoundedRect(in: CGRect(x: -r, y: -r, width: 1.45*r, height: 2*r),
                                     cornerSize: CGSize(width: r * 0.55, height: r * 0.55))
                case .collaboration:
                    p.move(to: CGPoint(x: -r, y: -h * 0.6))
                    p.addLine(to: CGPoint(x: r, y: 0))
                    p.addLine(to: CGPoint(x: -r, y: h * 0.6))
                default:
                    for j in 0..<12 {
                        let a = Double(j) * .pi / 6
                        let radius = j.isMultiple(of: 2) ? r : 0.61*r
                        let v = CGPoint(x: cos(a)*radius, y: sin(a)*radius)
                        if j == 0 { p.move(to: v) } else { p.addLine(to: v) }
                    }
                    p.closeSubpath()
                }
                ctx.stroke(p, with: .color(foil.opacity(0.74)), lineWidth: w * 0.002)
            }
        }
    }
}

/// A fixed print angle for ImageRenderer. Keep the main foil motifs when
/// sharing a still, without relying on a live scene or a shader pass.
private struct TransferFoil: View {
    let plate: SlabEdition?
    let cut: SlabCut?
    static let tints = ["74B5E8", "8467AD", "E998B7", "F1C476", "5FCCBE", "8BB8FD"]
        .map { Color(paddockHex: $0) }

    var body: some View {
        Canvas { context, size in
            context.scaleBy(x: size.width, y: size.height)
            let sheen = GraphicsContext.Shading.linearGradient(Gradient(colors: Self.tints),
                startPoint: CGPoint(x: 0, y: 0.34), endPoint: CGPoint(x: 1, y: 0.66))
            if plate == .munich || plate == .silverstone {
                if plate == .munich {
                    context.opacity = 0.19
                    let visor = Path(roundedRect: CGRect(x: 0.277, y: 0.288, width: 0.446, height: 0.281),
                        cornerSize: CGSize(width: 0.095, height: 0.083), style: .continuous)
                    context.fill(visor, with: sheen)
                }
                for i in 1...7 {
                    let dy = CGFloat(i) * 0.003
                    let floor = Path(ellipseIn: CGRect(x: 0.14, y: 0.846 - dy, width: 0.72, height: 2 * dy))
                    context.opacity = 0.03
                    context.fill(floor, with: sheen)
                }
            } else if let cut, cut.mount.vehicle == nil {
                let gold = cut.mount == .gold
                let dark = cut.mount == .graphite
                let columns = gold ? 42 : dark ? 11 : 28
                let step = 1.0 / CGFloat(columns)
                let height = step * CGFloat(KeepsakeCard.aspect)
                let rows = Int(0.78 / height)
                let finish = gold ? GraphicsContext.Shading.color(Color(paddockHex: "EAB452")) : sheen
                for row in 0..<rows {
                    for col in 0..<columns {
                        let x = CGFloat(col) * step
                        if dark && (0.23...0.68).contains(x) { continue }
                        let y = CGFloat(row) * height
                        let angle = Double(row) * 5.61 + Double(col) * 2.91 + cut.register * 6.28
                        let glint = pow(max(0, cos(angle)), 4)
                        let reverse = !gold && (row + col).isMultiple(of: 2)
                        var shape = Path()
                        shape.move(to: CGPoint(x: x, y: y))
                        shape.addLine(to: CGPoint(x: x + step, y: y))
                        if gold { shape.addLine(to: CGPoint(x: x + step * 0.81, y: y + step * 1.4)) }
                        shape.addLine(to: CGPoint(x: reverse ? x + step : x, y: y + height))
                        shape.closeSubpath()
                        context.opacity = (gold ? 0.24 : 0.16) * (0.56 + glint)
                        context.fill(shape, with: finish)
                    }
                }
            }
        }
        .blendMode(cut?.mount == .double || cut?.mount == .gold ? .multiply : .screen)
    }
}

/// Only the metal catches this diffraction pass. Static exports use the
/// angular gradient underneath, including when no Metal context is present.
private struct Plating: ViewModifier {
    let light: SIMD3<Float>
    let seed: Double
    let size: CGSize
    let live: Bool

    func body(content: Content) -> some View {
        content.colorEffect(ShaderLibrary.stampFoil(.float2(size),
            .float3(light.x, light.y, light.z), .float(Float(seed))), isEnabled: live)
    }
}

private struct FoilRegister: View {
    let key: String
    let light: SIMD3<Float>
    let live: Bool

    var body: some View {
        GeometryReader { g in
            Canvas { context, size in
                let digits = key.compactMap { $0.hexDigitValue }
                let pitch = size.width * 0.24 / CGFloat(max(1, digits.count))
                let h = size.height
                var path = Path()
                for (i, digit) in digits.enumerated() {
                    let length = h * (0.25 + CGFloat(digit) * 0.05)
                    let x = size.width * 0.38 + pitch * CGFloat(i)
                    path.addRect(CGRect(x: x, y: (h - length) / 2, width: pitch * 0.57, height: length))
                }
                for start in [0.0, 0.64] {
                    path.addRect(CGRect(x: start * size.width, y: h * 0.37,
                                        width: size.width * 0.36, height: h * 0.26))
                }
                context.fill(path, with: .linearGradient(
                    Gradient(colors: [.gray, .white, Color(paddockHex: "8CA7D1"), .white, .gray]),
                    startPoint: .zero, endPoint: CGPoint(x: size.width, y: 0)))
            }
            .modifier(Plating(light: light, seed: 0.2, size: g.size, live: live))
        }
    }
}

/// The two recesses share a graphite mount. Each has a separately cut fabric
/// panel, a bevel, a foil ring and a polished inner lip.
struct TwinInlay: View {
    let cut: SlabCut
    let light: SIMD3<Float>
    let live: Bool

    var body: some View {
        GeometryReader { g in
            let w = g.size.width, h = g.size.height
            let depth = h * 0.506
            ZStack {
                ForEach(0..<2, id: \.self) { i in
                    let seed = i == 0 ? cut.tilt : cut.register
                    window(width: w, height: depth, seed: seed, lower: i == 1)
                        .position(x: w / 2, y: i == 0 ? depth / 2 : h - depth / 2)
                }
            }
        }
    }

    private func window(width w: CGFloat, height h: CGFloat, seed: Double, lower: Bool) -> some View {
        let die = RoundedRectangle(cornerRadius: h * (0.26 + 0.23 * cut.pitch), style: .continuous)
        let foil = Color(paddockHex: cut.foil)
        let enamel = Color(paddockHex: cut.enamel)
        let graphite = Color(paddockHex: "24242C")
        let spectrum = AngularGradient(colors: [foil, .white, Color(paddockHex: "A690CA"),
            graphite, foil, Color(paddockHex: "819BBC"), .white, foil], center: .center)
        return ZStack {
            die.fill(LinearGradient(colors: [graphite, .black, .gray, graphite, .black],
                                    startPoint: .topLeading, endPoint: .bottomTrailing))
            die.strokeBorder(LinearGradient(colors: [.gray, .black, .white, .black],
                                            startPoint: .top, endPoint: .bottom), lineWidth: w * 0.009)
            die.inset(by: w * 0.045).stroke(spectrum, lineWidth: w * 0.047)
                .modifier(Plating(light: light, seed: seed, size: CGSize(width: w, height: h), live: live))
            ZStack {
                Image("slab-twill-v3").resizable().scaledToFill()
                    .frame(width: w, height: h).scaleEffect(1.45 + seed * 0.45)
                    .rotationEffect(.degrees((lower ? 105 : -35) + 56 * seed))
                HStack(spacing: w * 0.019) {
                    Rectangle().fill(enamel).frame(width: w * (0.09 + 0.23 * seed))
                    Rectangle().fill(foil).frame(width: w * 0.026)
                }
                .frame(height: 1.7 * h).rotationEffect(.degrees((lower ? -1 : 1) * (17 + 44 * cut.tilt)))
                .offset(x: w * (seed - 0.5) * 0.56)
                .opacity(lower ? 0.67 : 0.28).blendMode(.screen)
                RadialGradient(colors: [.clear, .black.opacity(0.12), .black.opacity(0.94)],
                               center: .center, startRadius: w * 0.19, endRadius: w * 0.43)
            }
            .frame(width: w, height: h).compositingGroup().clipShape(die.inset(by: w * 0.082))
            die.inset(by: w * 0.078).stroke(LinearGradient(colors: [.black, foil, .black],
                startPoint: .topLeading, endPoint: .bottomTrailing), lineWidth: w * 0.009)
        }.frame(width: w, height: h)
    }
}

private struct CornerDie: Shape {
    let bend: CGFloat

    func path(in rect: CGRect) -> Path {
        let x = rect.width * bend, y = rect.height * (0.95 - bend)
        var p = Path()
        p.move(to: .zero)
        p.addLine(to: CGPoint(x: rect.width, y: 0))
        p.addLine(to: CGPoint(x: rect.width, y: rect.height))
        p.addLine(to: CGPoint(x: x, y: rect.height))
        p.addLine(to: CGPoint(x: x, y: y))
        p.addLine(to: CGPoint(x: 0, y: y))
        p.closeSubpath()
        return p
    }
}

private struct CornerInlay: View {
    let cut: SlabCut
    let light: SIMD3<Float>
    let live: Bool

    var body: some View {
        GeometryReader { g in
            let w = g.size.width, h = g.size.height
            let die = CornerDie(bend: 0.31 + 0.19 * cut.tilt)
            let gold = Color(paddockHex: "CEA45E")
            ZStack {
                ZStack {
                    Image("slab-twill-v3").resizable().scaledToFill().frame(width: w, height: h)
                    Text(verbatim: String(cut.key.suffix(2)))
                        .font(.custom("ArchivoBlack-Regular", fixedSize: w * 0.91))
                        .lineLimit(1).fixedSize()
                        .foregroundStyle(Color(paddockHex: cut.enamel))
                        .rotationEffect(.degrees(-23 + 29 * cut.pitch))
                        .blendMode(.screen)
                }.frame(width: w, height: h).compositingGroup().clipShape(die)
                die.stroke(.black, lineWidth: w * 0.077)
                die.stroke(AngularGradient(colors: [gold, .white, .gray, gold, .white, gold],
                                           center: .center), lineWidth: w * 0.061)
                    .modifier(Plating(light: light, seed: cut.register, size: g.size, live: live))
                die.stroke(gold, lineWidth: w * 0.005)
            }.frame(width: w, height: h)
        }
    }
}

private struct InlayStock: View, Equatable {
    let cut: SlabCut
    let pair: String

    var body: some View {
        GeometryReader { g in
            let w = g.size.width, h = g.size.height
            let gold = cut.mount == .gold
            let dark = cut.mount == .graphite
            let foil = gold ? Color(paddockHex: "E4B75B") : Color(paddockHex: cut.foil)
            let enamel = Color(paddockHex: cut.enamel)
            ZStack {
                LinearGradient(colors: [.white, foil, .white, foil.mix(with: .white, by: 0.65)],
                               startPoint: .topLeading, endPoint: .bottomTrailing)
                if dark {
                    LinearGradient(colors: [.black, enamel, .black], startPoint: .topLeading, endPoint: .bottomTrailing)
                }
                Image(pair).resizable().scaledToFill()
                    .frame(width: w, height: h).clipped()
                    .scaleEffect(x: cut.mirrored ? -1 : 1, y: 1)
                    .scaleEffect(gold ? 1.08 : 1.04 + cut.tilt * 0.045)
                    .offset(x: gold ? w * 0.035 : 0, y: -h * 0.018)
                    .mask(LinearGradient(colors: [.white, .white, gold ? .clear : .white],
                                         startPoint: .leading, endPoint: UnitPoint(x: 0.65, y: 0)))
                    .opacity(dark ? 0.6 : 1)
                    .blendMode(dark ? .luminosity : .multiply)
                let paper = dark ? Color(paddockHex: "121318") : Color.white
                LinearGradient(stops: [.init(color: paper, location: 0),
                    .init(color: paper.opacity(0.76), location: 0.065),
                    .init(color: .clear, location: 0.16), .init(color: .clear, location: 0.57),
                    .init(color: paper, location: 0.80), .init(color: paper, location: 1)],
                    startPoint: .top, endPoint: .bottom)
                Canvas { context, size in
                    for (i, code) in cut.key.compactMap({ $0.hexDigitValue }).enumerated() {
                        let v = CGFloat(code) / 15
                        let x = CGFloat(i) * 0.003
                        var curve = Path()
                        curve.move(to: CGPoint(x: w * (0.30 + x), y: 0))
                        curve.addCurve(to: CGPoint(x: w * (0.70 - x), y: h * 0.82),
                            control1: CGPoint(x: w * (0.58 + v * 0.12), y: h * 0.34),
                            control2: CGPoint(x: w * (0.32 - cut.tilt * 0.08), y: h * 0.58))
                        context.stroke(curve, with: .color(enamel.opacity(0.3)), lineWidth: w * 0.0009)
                    }
                }
                .overlay { Rectangle().fill(enamel).frame(height: h * 0.006).offset(y: h * 0.314) }
                .mask(LinearGradient(colors: [.white, .white, .clear, .white, .white],
                                     startPoint: .leading, endPoint: .trailing))
            }
            .frame(width: w, height: h).clipped().compositingGroup()
        }
    }
}

private struct InlayLettering: View {
    let master: StudioPrint
    let cut: SlabCut
    let width: CGFloat

    var body: some View {
        let w = width
        VStack(spacing: 0) {
            HStack {
                Text(verbatim: "Paddock").font(.custom("InstrumentSerif-Italic", fixedSize: w * 0.052))
                Spacer()
                Text(verbatim: master.serial).font(.custom("SpaceMono-Bold", fixedSize: w * 0.022)).timingType()
            }
            Spacer(minLength: 0)
            VStack(spacing: w * 0.003) {
                Text(verbatim: master.title).font(.custom(master.direction.font, fixedSize: w * 0.056))
                    .lineLimit(1).minimumScaleFactor(0.4).allowsTightening(true)
                    // Optical centring between the enamel rule and the fixed
                    // date line, allowing for tall italic capitals.
                    .offset(y: w * 0.010)
                HStack {
                    Text(verbatim: master.subject)
                    Spacer(minLength: w * 0.016)
                    Text(verbatim: master.printedDay ?? "").timingType().layoutPriority(1)
                }
                .font(.custom("SpaceMono-Bold", fixedSize: w * 0.022)).lineLimit(1).minimumScaleFactor(0.65)
            }
            .frame(height: w * 0.1)
        }
        .foregroundStyle(cut.mount == .graphite ? Color.white : Color(paddockHex: cut.enamel).mix(with: .black, by: 0.66))
        .padding(.horizontal, w * 0.043).padding(.top, w * 0.01).padding(.bottom, w * 0.027)
    }
}

/// ImageRenderer does not depend on a GPU layer. Keep the sculpted patterns
/// visible in its neutral print, even with the motion source disconnected.
private struct StationaryPress: View {
    let finish: SlabFinish
    var cut: SlabCut? = nil

    var body: some View {
        Canvas { context, size in
            guard size.width > 1 else { return }
            // As in the shader, one unit is the width of the physical card.
            let h = size.height / size.width
            context.scaleBy(x: size.width, y: size.width)
            switch finish {
            case .apex:
                if let cut { Self.track(&context, height: h, cut: cut) }
            case .silverstone:
                Self.dials(&context, height: h)
            case .crown:
                Self.crescents(&context, height: h)
            default: break
            }
        }
    }

    private static func track(_ context: inout GraphicsContext, height: CGFloat, cut: SlabCut) {
        let colours: [String]
        let pitch: CGFloat
        switch cut.trackScreen {
        case .chequered:
            colours = ["83A9BD", "38B9B9", "DCE4EF", "5F8696"]
            pitch = 1 / (36 + 12 * cut.tilt)
        case .dots:
            colours = ["FD4872", "FFAA56", "9A5199", "F58E65"]
            pitch = 1 / (79 + 22 * cut.tilt)
        case .pinstripe:
            colours = ["B27642", "FFDB8C", "C0712A", "FFEDBE"]
            pitch = 1 / (93 + 18 * cut.tilt)
        }
        let inks = colours.map { Color(paddockHex: $0) }
        let foil = GraphicsContext.Shading.linearGradient(Gradient(colors: inks),
            startPoint: CGPoint(x: 0, y: -0.25), endPoint: CGPoint(x: 1, y: 0.3))
        context.translateBy(x: cut.mirrored ? 1 : 0, y: height * 0.442)
        context.scaleBy(x: cut.mirrored ? -1 : 1, y: 1)
        let bend = 0.281 + 0.056 * cut.register
        let centre = 0.224 + 0.041 * cut.pitch
        let amplitude = 0.045 + cut.tilt * 0.062

        func curve(_ offset: Double, fluted: Bool = false) -> Path {
            var path = Path()
            for i in 0...192 {
                let angle = Double(min(96, max(0, i - 48))) * .pi / 96
                let arm = Double(max(0, abs(i - 96) - 48)) / 62
                let arc = arm - min(angle, .pi - angle) * (centre + offset)
                let ripple = fluted ? 0.0037 * sin(arc * 49 + cut.register * 6) : 0
                let radius = centre + offset - ripple
                let x = bend - radius * sin(angle) + arm
                let wave = sin(6.1 * (x - bend) + 0.14 + 0.79 * cut.register)
                let y = -radius * cos(angle) - amplitude * wave
                let point = CGPoint(x: x, y: y)
                if i == 0 { path.move(to: point) } else { path.addLine(to: point) }
            }
            return path
        }

        let count = Int(0.159 / pitch)
        for band in -count...count {
            let offset = Double(band) * Double(pitch)
            guard abs(offset + 0.008) > 0.029 else { continue }
            let density = exp(-pow((offset - 0.063) / 0.041, 2)) + 0.82 * exp(-pow((offset + 0.072) / 0.048, 2))
            let path = curve(offset, fluted: cut.trackScreen == .pinstripe)
            context.opacity = 0.54 * density
            switch cut.trackScreen {
            case .chequered:
                let phase: CGFloat = band.isMultiple(of: 2) ? 0 : pitch
                context.stroke(path, with: foil, style: StrokeStyle(lineWidth: pitch * 0.82,
                    dash: [pitch * 0.82, pitch * 1.18], dashPhase: phase))
            case .dots:
                let diameter = pitch * (0.172 + 0.566 * density)
                context.stroke(path, with: foil, style: StrokeStyle(lineWidth: diameter,
                    lineCap: .round, dash: [0.0001, pitch]))
            case .pinstripe:
                context.stroke(path, with: foil, lineWidth: pitch * 0.20)
            }
        }
        context.opacity = 0.60
        for band in -4...1 { context.stroke(curve(Double(band) / 153), with: foil, lineWidth: 0.0022) }
        context.opacity = 0.78
        for side in [-1.0, 1.0] {
            context.stroke(curve(-0.008 + side * 0.027), with: foil, lineWidth: 0.0034)
            context.stroke(curve(-0.008 + side * 0.032), with: foil, lineWidth: 0.0013)
        }
    }

    private static func dials(_ context: inout GraphicsContext, height: CGFloat) {
        let gold = Color(paddockHex: "DDB57C")
        for side in [false, true] {
            var dial = context
            dial.translateBy(x: side ? 1 : 0, y: 0)
            dial.scaleBy(x: side ? -1 : 1, y: 1)
            dial.clip(to: Path(CGRect(x: 0, y: 0, width: 0.236, height: height * 0.38)))
            dial.translateBy(x: -0.042, y: height * 0.416)
            for i in 0...42 {
                let a = -Double(i) * .pi / 90
                let r = i.isMultiple(of: 5) ? 0.11 : 0.128
                var tick = Path()
                tick.move(to: CGPoint(x: r * cos(a), y: r * sin(a)))
                tick.addLine(to: CGPoint(x: 0.145 * cos(a), y: 0.145 * sin(a)))
                dial.stroke(tick, with: .color(gold.opacity(0.62)), lineWidth: 0.0014)
            }
            for r in [0.1478, 0.1542] {
                let circle = CGRect(x: -r, y: -r, width: r * 2, height: r * 2)
                dial.stroke(Path(ellipseIn: circle), with: .color(gold.opacity(0.65)), lineWidth: 0.00168)
            }
            for phase in [-31.0, 31.0] {
                for i in 19...36 {
                    let r = (Double(i) + 0.5) / 112
                    var ring = Path()
                    for j in 0...106 {
                        let a = -Double(j) * .pi / 212
                        let radius = r - 0.012 * cos(18 * a + phase * r)
                        let pt = CGPoint(x: radius * cos(a), y: radius * sin(a))
                        if j == 0 { ring.move(to: pt) } else { ring.addLine(to: pt) }
                    }
                    dial.stroke(ring, with: .color(gold.opacity(phase > 0 ? 0.29 : 0.17)), lineWidth: 0.0015)
                }
            }
        }
    }

    private static func crescents(_ context: inout GraphicsContext, height: CGFloat) {
        for n in 26...55 {
            let ring = Double(n) + 0.5
            let r = ring / 94.0
            let crest = exp(-pow((r - 0.373) / 0.045, 2)) + 0.81 * exp(-pow((r - 0.476) / 0.037, 2))
            let d = (0.224 + 0.512 * crest) / 94.0
            var row = Path()
            for i in -58...32 {
                let a = (Double(i) + 0.5) / ring
                let x = r * cos(a)
                let y = height * 0.67 + r * sin(a)
                guard x > 0.237, x <= 0.5, y > height * 0.1, y < height * 0.897 else { continue }
                for centre in [0.5 - x, 0.5 + x] {
                    row.addEllipse(in: CGRect(x: centre - d/2, y: y - d/2, width: d, height: d))
                }
            }
            let ink = Color(paddockHex: r > 0.425 ? "DDB57C" : "7ADBC8")
            context.fill(row, with: .color(ink.opacity(0.24 + 0.43 * crest)))
        }
    }
}

/// The empty car is its own die cut. Background diffraction is confined
/// to the exposed ink and chrome even where it shows through suspension.
private struct VehicleStock: View {
    let cut: SlabCut
    let car: String
    let light: SIMD3<Float>
    let live: Bool
    let engraved: Bool
    @Environment(\.displayScale) private var displayScale

    var body: some View {
        GeometryReader { g in
            let w = g.size.width, h = g.size.height
            let ink = cut.mount == .ink
            let span = (ink ? 0.79 : 0.73) + 0.045 * cut.pitch
            ZStack {
                if engraved {
                    ZStack {
                        Color(paddockHex: "0D0D11")
                            .colorEffect(ShaderLibrary.hairpinStock(.float2(g.size),
                                .float3(light.x, light.y, light.z),
                                .float3(Float(cut.tilt), Float(cut.pitch), Float(cut.register)),
                                .float(Float(cut.trackScreen.rawValue)),
                                .float(Float(displayScale))), isEnabled: live)
                        if !live {
                            StationaryPress(finish: .apex, cut: cut)
                                .mask(LinearGradient(stops: [
                                    .init(color: .white.opacity(0.12), location: 0.06),
                                    .init(color: .white, location: 0.16),
                                    .init(color: .white, location: 0.69),
                                    .init(color: .white.opacity(0.09), location: 0.81)
                                ], startPoint: .top, endPoint: .bottom))
                        }
                    }.hueRotation(.degrees(cut.paintRotation ?? 0))
                } else {
                    VehicleGround(cut: cut)
                        .equatable()
                        .colorEffect(ShaderLibrary.circuitLacquer(.float2(g.size),
                            .float3(light.x, light.y, light.z), .float(Float(cut.register)), .float(ink ? 0 : 1)),
                            isEnabled: live)
                    if !live && !ink {
                        LinearGradient(colors: TransferFoil.tints, startPoint: .topLeading, endPoint: .bottomTrailing)
                            .opacity(0.42).blendMode(.overlay)
                    }
                }
                vehicle(width: w * span)
                    // The overhead car has a wider rear wing. Reserve room
                    // for its raised corner under either serial stamp.
                    .rotationEffect(.degrees(ink ? 0 : -4 - 3 * cut.tilt))
                    .scaleEffect(x: cut.mirrored ? -1 : 1, y: 1)
                    .offset(x: w * (0.065 * (cut.tilt - 0.5) + (engraved ? 0 : CGFloat(light.x) * 0.008)),
                            y: h * ((ink ? -0.088 : -0.075) + (engraved ? 0 : CGFloat(light.y) * 0.005)))
                LinearGradient(stops: [.init(color: .clear, location: 0.67),
                                       .init(color: .black.opacity(0.18), location: 0.74),
                                       .init(color: Color(paddockHex: "0A0B10"), location: 0.97)],
                               startPoint: .top, endPoint: .bottom)
                    .frame(width: w, height: h)
            }
            .frame(width: w, height: h, alignment: .top).clipped()
        }
    }

    private func vehicle(width: CGFloat) -> some View {
        let image = Image(car)
        let roll = cut.mirrored ? -light.x : light.x
        return image.resizable().scaledToFit().frame(width: width)
            .hueRotation(.degrees(cut.paintRotation ?? 0))
            .padding(3)
            .layerEffect(ShaderLibrary.vehicleLacquer(.float(Float(width)),
                .float3(roll, light.y, light.z), .float(Float(cut.register)), .float(engraved ? 1 : 0)),
                maxSampleOffset: CGSize(width: 2.4, height: 2.4), isEnabled: live)
            .background {
                if !live {
                    image.renderingMode(.template).resizable().scaledToFit()
                        .frame(width: width * 1.01)
                        .foregroundStyle(LinearGradient(colors: [Color(paddockHex: cut.foil), .white,
                            Color(paddockHex: "9EACDB"), .white], startPoint: .topLeading, endPoint: .bottomTrailing))
                }
            }
    }
}

private struct VehicleGround: View, Equatable {
    let cut: SlabCut

    var body: some View {
        GeometryReader { g in
            let w = g.size.width, h = g.size.height
            if cut.mount == .ink {
                Image("slab-ink-wash-v3").resizable().scaledToFill()
                    .frame(width: w, height: h)
                    .scaleEffect(x: cut.mirrored ? -1 : 1, y: 1)
                    .scaleEffect(1 + 0.13 * cut.register)
                    .hueRotation(.degrees(120 * (cut.pitch - 0.5))).clipped()
            } else {
                circuit(width: w, height: h)
            }
        }.compositingGroup()
    }

    private func circuit(width w: CGFloat, height h: CGFloat) -> some View {
        let bevel = w * 0.026
        let chrome = [Color(paddockHex: "242331"), Color(paddockHex: "CEDFE7"),
                      Color.white, Color(paddockHex: "726F81"), Color(paddockHex: "E4C4B7"),
                      Color(paddockHex: "ABBFE0"), Color(paddockHex: "2E3041")]
        return ZStack {
            AngularGradient(colors: [Color(paddockHex: "500A38"), Color(paddockHex: "ED3A94"),
                Color(paddockHex: "4F0A36"), Color(paddockHex: "F15BA8"), Color(paddockHex: "500A38")],
                center: .center)
            Canvas { context, size in
                let road = Color(paddockHex: "10121A")
                let metal = GraphicsContext.Shading.linearGradient(Gradient(colors: chrome),
                    startPoint: CGPoint(x: 0, y: size.height * 0.85),
                    endPoint: CGPoint(x: size.width, y: size.height * 0.15))
                context.fill(Path(CGRect(origin: .zero, size: size)), with: metal)
                context.translateBy(x: size.width / 2, y: size.height / 2)
                context.scaleBy(x: size.width * (cut.mirrored ? -1 : 1), y: size.height)
                var turn = Path()
                turn.move(to: CGPoint(x: 0.67, y: -0.22))
                turn.addCurve(to: CGPoint(x: -0.31, y: -0.29),
                              control1: CGPoint(x: 0.25, y: 0.32 + cut.tilt * 0.2),
                              control2: CGPoint(x: -0.08, y: -0.51))
                turn.addCurve(to: CGPoint(x: 0.28, y: 0.61),
                              control1: CGPoint(x: -0.64, y: 0.05),
                              control2: CGPoint(x: 0.17, y: 0.12 + 0.17 * cut.pitch))
                context.stroke(turn, with: .color(road), lineWidth: 0.22)
                context.stroke(turn, with: .color(.white), lineWidth: 0.123)
                context.stroke(turn, with: .color(road), lineWidth: 0.091)
                context.stroke(turn, with: .color(Color(paddockHex: cut.foil)), lineWidth: 0.016)
            }
            .clipShape(.rect(cornerRadius: w * 0.052))
            .overlay {
                RoundedRectangle(cornerRadius: w * 0.052)
                    .strokeBorder(LinearGradient(colors: chrome, startPoint: .topLeading,
                                                 endPoint: .bottomTrailing), lineWidth: w * 0.006)
            }
            .padding(bevel)
        }
    }
}

/// Fixed print coordinates keep the artwork and its imprint in register.
/// The longer venue and timing details remain on the reverse of the studies.
private struct StudyLettering: View {
    let master: StudioPrint
    let finish: SlabFinish
    let width: CGFloat
    let height: CGFloat

    private var w: CGFloat { width }
    private var h: CGFloat { height }
    private var title: String { master.title.replacingOccurrences(of: "\n", with: " ") }
    private var accent: Color {
        switch finish {
        case .crown: Color(paddockHex: "E7C690")
        case .shanghai: Color(paddockHex: "791A0A")
        case .startingGrid: Color(paddockHex: "C6D4E6")
        default: Color(paddockHex: master.direction.foil)
        }
    }

    private func mark(_ text: String, size: CGFloat = 0.019, tracking: CGFloat = 0.003) -> some View {
        Text(verbatim: text).font(.custom("SpaceMono-Bold", fixedSize: w * size))
            .tracking(w * tracking).timingType().lineLimit(1).minimumScaleFactor(0.57)
    }

    private var rule: some View {
        Rectangle().fill(accent).frame(height: w * 0.00135).opacity(0.75)
    }

    var body: some View {
        ZStack {
            if finish == .shanghai {
                let paper = Color(paddockHex: "F8ECDE")
                LinearGradient(colors: [paper.opacity(0), paper.opacity(0.94)],
                               startPoint: UnitPoint(x: 0.5, y: 0.85), endPoint: .bottom)
                HStack(spacing: w * 0.022) {
                    rule
                    mark(master.subject, size: 0.026, tracking: 0.005).layoutPriority(1)
                    Rectangle().fill(accent).frame(width: w * 0.0016, height: w * 0.035)
                    Text(verbatim: title.uppercased())
                        .font(.custom("BarlowCondensed-BoldItalic", fixedSize: w * 0.057))
                        .lineLimit(1).fixedSize()
                    rule
                }.foregroundStyle(accent)
                 .padding(.horizontal, w * 0.05).position(x: w * 0.5, y: h * 0.926)
            } else {
                if finish == .startingGrid {
                    LinearGradient(colors: [.black.opacity(0.66), .clear], startPoint: .top,
                                   endPoint: UnitPoint(x: 0.5, y: 0.14))
                }
                LinearGradient(colors: [.clear, .black.opacity(0.87)],
                               startPoint: UnitPoint(x: 0.5, y: finish == .crown ? 0.75 : 0.822),
                               endPoint: .bottom)
                let cup = finish == .crown
                let apex = finish == .apex
                Text(verbatim: cup ? title : title.uppercased())
                    .font(.custom(cup ? "InstrumentSerif-Italic" : "BarlowCondensed-BoldItalic",
                                  fixedSize: w * (cup ? 0.078 : 0.068)))
                    .lineLimit(1).minimumScaleFactor(0.4).allowsTightening(true)
                    .foregroundStyle(LinearGradient(colors: [.white, cup ? accent : Color(paddockHex: "D0D2DA")],
                                                    startPoint: .top, endPoint: .bottom))
                    .frame(width: w * 0.90)
                    .position(x: w * 0.5, y: h * (cup ? 0.844 : (apex ? 0.822 : 0.881)))
                HStack(spacing: w * 0.022) {
                    rule
                    mark(master.subject, size: 0.020, tracking: 0.006).layoutPriority(1)
                    if let day = master.printedDay {
                        mark(day, size: 0.020, tracking: 0.001).layoutPriority(2)
                    }
                    rule
                }
                .frame(width: w * (apex ? 0.82 : 0.53)).foregroundStyle(accent)
                .position(x: w * 0.5, y: h * (apex ? 0.913 : 0.951))
            }
            HStack {
                mark("PADDOCK", size: 0.021, tracking: 0.005)
                Spacer(minLength: w * 0.4)
                mark(finish == .apex ? master.serial : "SAMPLE / " + master.serial, tracking: 0.001)
            }.foregroundStyle(accent)
             .padding(.horizontal, w * 0.038)
             .position(x: w * 0.5, y: h * 0.065)
        }
    }
}

/// A pair of offset die-cut enamel nameplates, leaving the centre open.
private struct VehicleLettering: View {
    let master: StudioPrint
    let width: CGFloat

    private func stamp(_ value: String) -> some View {
        Text(verbatim: value).font(.custom("SpaceMono-Bold", fixedSize: width * 0.022))
            .tracking(width * 0.002).timingType().lineLimit(1).minimumScaleFactor(0.7)
    }

    var body: some View {
        let w = width
        let foil = Color(paddockHex: master.direction.foil)
        VStack(spacing: 0) {
            HStack {
                stamp("PADDOCK")
                Spacer(minLength: w * 0.26)
                stamp(master.serial)
            }
            .padding(.horizontal, w * 0.048).frame(height: w * 0.061)
            .background {
                Canvas { context, size in
                    let h = size.height
                    for side in [false, true] {
                        var path = Path()
                        let edge = side ? w : 0
                        let span = side ? -w * 0.34 : w * 0.24
                        path.move(to: CGPoint(x: edge, y: 0))
                        path.addLine(to: CGPoint(x: edge + span, y: 0))
                        path.addLine(to: CGPoint(x: edge + span * 0.84, y: h))
                        path.addLine(to: CGPoint(x: edge, y: h))
                        path.closeSubpath()
                        context.fill(path, with: .color(Color(paddockHex: "12131B")))
                        context.stroke(path, with: .color(foil), lineWidth: w * 0.002)
                    }
                }
            }
            Spacer(minLength: 0)
            VStack(spacing: w * 0.002) {
                Text(verbatim: master.title.uppercased())
                    .font(.custom("BarlowCondensed-BoldItalic", fixedSize: w * 0.072))
                    .lineLimit(1).minimumScaleFactor(0.4)
                HStack {
                    stamp(master.subject)
                    if let day = master.printedDay {
                        Spacer(minLength: w * 0.018)
                        stamp(day).layoutPriority(1)
                    }
                }.foregroundStyle(foil)
            }
            .padding(.horizontal, w * 0.052).padding(.bottom, w * 0.032)
            .frame(maxWidth: .infinity)
            .background(LinearGradient(colors: [.clear, .black.opacity(0.92)], startPoint: .top, endPoint: .bottom))
        }.foregroundStyle(.white)
    }
}

struct StudioProof: View {
    let edition: StudioPrint
    @Environment(PosterMotionSource.self) private var motion
    @State private var consumer = UUID()
    @State private var visible = false
    var body: some View {
        let light = visible ? motion.light : PosterLight()
        StudioFace(print: edition, light: SIMD3(Float(light.horizontal), Float(light.vertical), Float(light.highlight)),
                   inspecting: visible)
            .onScrollVisibilityChange(threshold: 0.15) { visible = $0; motion.show(consumer, $0) }
            .onDisappear { motion.show(consumer, false) }
    }
}

struct StudioGallery: View {
    var garage: Garage? = nil
    @Environment(\.dismiss) private var dismiss
    @State private var inspecting: StudioPrint?
    var body: some View {
        NavigationStack {
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 22) {
                    Text("设计样张 · 不计入到场收藏").font(.subheadline).foregroundStyle(.secondary)
                    if let garage {
                        PublishedProofShelf(garage: garage).id(garage.key)
                    } else {
                        CurrentStudioSource()
                    }
                    ForEach(StudioPrint.gallery) { edition in
                        Button { inspecting = edition } label: {
                            VStack(alignment: .leading, spacing: 8) {
                                if inspecting == nil { StudioProof(edition: edition) }
                                else { StudioFace(print: edition) }
                                Text(LocalizedStringKey(edition.theme.rawValue)).font(.headline)
                            }
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel(Text(edition.title))
                        .accessibilityHint("打开独立卡片查看器")
                        .accessibilityIdentifier("studio-" + edition.serial)
                    }
                }.padding(20)
            }.navigationTitle("Card Studio")
            .fullScreenCover(item: $inspecting) { edition in
                CardInspector(title: edition.title.replacingOccurrences(of: "\n", with: " "),
                              label: AppLanguage.format("%@，设计样张 %@", edition.title, edition.serial),
                              closeLabel: "返回 Card Studio", onClose: { inspecting = nil }) { light in
                    StudioFace(print: edition, light: light, inspecting: true)
                } reverse: { light in
                    StudioReverse(edition: edition, light: light)
                } actions: {
                    Text("ED. " + edition.serial).font(.caption.monospaced())
                }
                .modifier(PosterMotionScope())
            }
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("完成") { dismiss() } } }
        }
    }
}


struct StudioReverse: View {
    let edition: StudioPrint
    let light: SIMD3<Float>

    private var engraving: Float {
        if let cut = edition.cut { return Float(cut.register) }
        if let plate = edition.plate { return plate.varnish / 12 }
        return Float(edition.phase)
    }

    private var details: String {
        if edition.caption == "设计样张" { return edition.printedDay ?? "" }
        return AppLanguage.text(edition.caption)
    }

    var body: some View {
        GeometryReader { g in
            let w = g.size.width
            ZStack(alignment: .leading) {
                Rectangle().fill(.white).colorEffect(ShaderLibrary.reverseStock(.float2(g.size),
                    .float3(light.x, light.y, light.z), .color(Color(paddockHex: edition.direction.foil)), .float(engraving)))
                Text(verbatim: edition.serial)
                    .font(.custom(edition.direction.font, fixedSize: w * 0.245))
                    .lineLimit(1).minimumScaleFactor(0.21)
                    .foregroundStyle(Color(paddockHex: edition.direction.foil).opacity(0.16))
                    .frame(width: w * 0.31).padding(.trailing, w * 0.055)
                    .frame(maxWidth: .infinity, alignment: .trailing)
                VStack(alignment: .leading, spacing: w * 0.019) {
                    HStack {
                        Text("PADDOCK").tracking(w * 0.005)
                        Spacer()
                        Text("ED. " + edition.serial)
                    }.font(.custom("SpaceMono-Bold", fixedSize: w * 0.031))
                    Spacer()
                    Text(edition.subject).font(.system(size: w * 0.033, weight: .semibold)).tracking(1)
                        .lineLimit(1).minimumScaleFactor(0.72)
                    Text(edition.title.replacingOccurrences(of: "\n", with: " "))
                        .font(.custom(edition.direction.font, fixedSize: w * 0.082)).lineLimit(1).minimumScaleFactor(0.6)
                    if !details.isEmpty {
                        Text(verbatim: details).font(.system(size: w * 0.035))
                            .timingType().lineLimit(3).minimumScaleFactor(0.7)
                    }
                    Spacer()
                    Text(AppLanguage.text(edition.theme.rawValue) + " · " + AppLanguage.text("设计样张")).font(.system(size: w * 0.03))
                }.foregroundStyle(.white).padding(w * 0.052)
            }.clipShape(.rect(cornerRadius: w * 0.042))
        }
    }
}


/// The type is set against the quiet area of each full-bleed artwork. Fixed print
/// geometry also applies to exported images. The surrounding reader uses Dynamic Type.
private struct SlabLettering: View {
    let edition: SlabEdition
    let master: StudioPrint
    let width: CGFloat
    private var w: CGFloat { width }

    private func label(_ text: String, size: CGFloat = 0.022, tracking: CGFloat = 0.002) -> some View {
        Text(verbatim: text).font(.custom("SpaceMono-Bold", fixedSize: w * size))
            .tracking(w * tracking).timingType().lineLimit(1).minimumScaleFactor(0.57)
    }

    private func line(_ text: String, _ scale: CGFloat) -> some View {
        Text(verbatim: text).font(.custom(master.direction.font, fixedSize: w * scale))
            .lineLimit(1).minimumScaleFactor(0.55).allowsTightening(true)
    }

    private var imprint: String {
        (master.subject.hasPrefix("SAMPLE") ? "SAMPLE  /  " : "") + master.serial
    }

    @ViewBuilder var body: some View {
        switch edition {
        case .munich:
            VStack(spacing: 0) {
                HStack {
                    label("PADDOCK", tracking: 0.006)
                    Spacer()
                    label("MUNICH   /   DE", tracking: 0.003)
                }
                Spacer(minLength: 0)
                HStack(alignment: .lastTextBaseline) {
                    line("THE FORMULA 1 EXHIBITION", 0.059)
                    Spacer(minLength: w * 0.02)
                    VStack(alignment: .trailing, spacing: w * 0.004) {
                        label(master.printedDay ?? "", size: 0.022)
                            .foregroundStyle(Color(paddockHex: "FF9066"))
                        label(imprint, size: 0.018)
                    }
                }
            }.foregroundStyle(Color(paddockHex: "F5F1ED")).padding(w * 0.042)
             .background(LinearGradient(colors: [.black.opacity(0.77), .clear, .clear, .black.opacity(0.9)],
                                        startPoint: .top, endPoint: .bottom))
        case .silverstone:
            VStack(spacing: 0) {
                label("PADDOCK", size: 0.019, tracking: 0.007)
                line("Silverstone", 0.108)
                label("MUSEUM  POP-UP", size: 0.023, tracking: 0.008)
                    .foregroundStyle(Color(paddockHex: "E7C992"))
                Spacer(minLength: 0)
                HStack {
                    label("11–31  DEC  2026")
                    Spacer()
                    label(imprint, size: 0.019)
                }
            }.foregroundStyle(Color(paddockHex: "FFF1D7"))
             .padding(.horizontal, w * 0.048).padding(.vertical, w * 0.035)
             .background(LinearGradient(colors: [.black.opacity(0.58), .clear, .clear, .black.opacity(0.75)],
                                        startPoint: .top, endPoint: .bottom))
        case .silver:
            VStack(alignment: .leading, spacing: 0) {
                label("PADDOCK   /   01", tracking: 0.004).foregroundStyle(Color(paddockHex: "86F9DA"))
                Spacer(minLength: 0)
                VStack(alignment: .leading, spacing: -w * 0.034) {
                    line("SILVER", 0.145)
                    line("ARROWS", 0.145)
                }
                label("SHANGHAI", size: 0.025, tracking: 0.009).padding(.top, w * 0.012)
                Spacer(minLength: 0)
                label(imprint, size: 0.019)
            }.foregroundStyle(Color(paddockHex: "E6FFF9"))
             .frame(width: w * 0.405, alignment: .leading).padding(w * 0.048)
             .frame(maxWidth: .infinity, alignment: .leading)
        case .kit:
            VStack(alignment: .trailing, spacing: 0) {
                label("02  /  PADDOCK", tracking: 0.004)
                Spacer(minLength: 0)
                VStack(alignment: .trailing, spacing: -w * 0.019) {
                    line("TEAM", 0.108)
                    line("ISSUE", 0.108)
                }
                Rectangle().frame(height: w * 0.003).padding(.vertical, w * 0.018)
                label("TRAVEL  COLLECTION", size: 0.023)
                Spacer(minLength: 0)
                label(imprint, size: 0.018)
            }.foregroundStyle(Color(paddockHex: "0C231D"))
             .frame(width: w * 0.36, alignment: .trailing).padding(w * 0.048)
             .frame(maxWidth: .infinity, alignment: .trailing)
        case .coffee:
            VStack(spacing: 0) {
                label("PADDOCK", tracking: 0.006)
                Spacer(minLength: 0)
                label("THE BUND", tracking: 0.003)
                VStack(spacing: -w * 0.028) {
                    line("Pit Stop", 0.108)
                    line("Café", 0.146)
                }.foregroundStyle(Color(paddockHex: "882C11"))
                Spacer(minLength: 0)
                label(imprint, size: 0.017, tracking: 0)
            }.foregroundStyle(Color(paddockHex: "3C2116"))
             .frame(width: w * 0.30).padding(.vertical, w * 0.054).padding(.leading, w * 0.034)
             .frame(maxWidth: .infinity, alignment: .leading)
        case .monza:
            VStack(alignment: .trailing, spacing: 0) {
                label("PADDOCK     /     MONZA", tracking: 0.004)
                line("TIFOSI", 0.172)
                label("NOTTE DI GARA", size: 0.026, tracking: 0.006)
                label(imprint, size: 0.018).padding(.top, w * 0.018)
                Spacer(minLength: 0)
            }.foregroundStyle(Color(paddockHex: "FFE5B8"))
             .frame(width: w * 0.46, alignment: .trailing).padding(w * 0.046)
             .frame(maxWidth: .infinity, alignment: .trailing)
        case .klcc:
            VStack(alignment: .leading, spacing: 0) {
                label("PADDOCK  /  KLCC", tracking: 0.004)
                Spacer(minLength: 0)
                label("PETRONAS", size: 0.024, tracking: 0.007)
                VStack(alignment: .leading, spacing: -w * 0.024) {
                    line("FROM TRACK", 0.088)
                    line("TO YOU", 0.128)
                        .foregroundStyle(Color(paddockHex: "FFCB58"))
                }.padding(.vertical, w * 0.008)
                label("THE CHAMPIONS EDITION", size: 0.022, tracking: 0.001)
                label("11–13  DEC  2026", size: 0.024, tracking: 0.003)
                    .padding(.top, w * 0.024)
                Spacer(minLength: 0)
                label(imprint, size: 0.019)
            }.foregroundStyle(Color(paddockHex: "FFF3CD"))
             .frame(width: w * 0.35, alignment: .leading).padding(w * 0.042)
             .frame(maxWidth: .infinity, alignment: .trailing)
        case .woking:
            VStack(alignment: .leading, spacing: 0) {
                label("PADDOCK   /   WOKING", tracking: 0.003)
                Spacer(minLength: 0)
                label("McLAREN RACING CLUB", size: 0.022).foregroundStyle(Color(paddockHex: "FFAB63"))
                VStack(alignment: .leading, spacing: -w * 0.027) {
                    line("Member", 0.113)
                    line("Day", 0.113)
                }
                label(master.printedDay ?? "", size: 0.025).padding(.top, w * 0.01)
                Spacer(minLength: 0)
                label(imprint, size: 0.019)
            }.foregroundStyle(Color(paddockHex: "FFF2DE"))
             .frame(width: w * 0.35, alignment: .leading).padding(w * 0.05)
             .frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}
