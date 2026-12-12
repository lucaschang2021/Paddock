import SwiftUI

/// The same print master is used for the wall, inspection and offline sharing.
struct StudioFace: View {
    let print: StudioPrint
    var light: SIMD3<Float> = .zero
    var inspecting = false

    var body: some View {
        Color.clear.aspectRatio(KeepsakeCard.aspect, contentMode: .fit).overlay {
            GeometryReader { g in
                let w = g.size.width
                let h = g.size.height
                ZStack {
                    Color(paddockHex: print.direction.ink)
                    if let art = print.direction.asset {
                        Image(art).resizable().scaledToFill()
                            .frame(width: w, height: h)
                            .clipped()
                            .layerEffect(ShaderLibrary.studioVarnish(.float2(g.size),
                                .float3(light.x, light.y, light.z), .float(print.foilPlate)),
                                maxSampleOffset: CGSize(width: 1.4, height: 1.4), isEnabled: inspecting)
                            .scaleEffect(print.plate != nil ? 1.04 : print.proof ? 1.018 : 1.04 + print.phase * 0.08)
                            .offset(x: CGFloat(light.x) * w * print.direction.parallax, y: CGFloat(light.y) * h * print.direction.parallax)
                    } else {
                        engravedField
                    }
                    if !print.proof && print.plate == nil && print.fingerprint == nil { editionLines }
                    LinearGradient(colors: [.clear, .white.opacity(0.03), Color(paddockHex: print.direction.foil).opacity(0.32 + print.direction.reflection * Double(light.z)),
                                            .white.opacity(0.27), .clear],
                                   startPoint: UnitPoint(x: -0.38 + Double(light.x) * 0.85 + print.phase * 0.35, y: 0.72),
                                   endPoint: UnitPoint(x: 0.62 + Double(light.x) * 0.85 + print.phase * 0.35, y: Double(light.y) * 0.42))
                        .blendMode(.softLight)
                    if let plate = print.plate {
                        SlabLettering(edition: plate, master: print, width: w)
                    } else {
                        typography(w: w, h: h)
                    }
                }
                .frame(width: w, height: h)
                .clipped().clipShape(.rect(cornerRadius: w * 0.043))
            }
        }.accessibilityElement(children: .ignore)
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
                .background(city ? Color(paddockHex: "EFE6D6") : Color.black.opacity(0.54))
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
            .background(city ? Color(paddockHex: "EFE6D6").opacity(0.95) : Color.black.opacity(wide ? 0.43 : 0.3))
            .frame(maxWidth: wide ? w : w * 0.62, alignment: city ? .trailing : .leading)
        }
        .foregroundStyle(city ? Color.black : .white)
        .padding(w * 0.042)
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

private struct StudioProof: View {
    let edition: StudioPrint
    @Environment(PosterMotionSource.self) private var motion
    @State private var consumer = UUID()
    @State private var visible = false
    var body: some View {
        let light = visible ? motion.light : PosterLight()
        StudioFace(print: edition, light: SIMD3(Float(light.horizontal), Float(light.vertical), Float(light.highlight)))
            .onScrollVisibilityChange(threshold: 0.15) { visible = $0; motion.show(consumer, $0) }
            .onDisappear { motion.show(consumer, false) }
    }
}

struct StudioGallery: View {
    @Environment(\.dismiss) private var dismiss
    @State private var inspecting: StudioPrint?
    var body: some View {
        NavigationStack {
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 22) {
                    Text("设计样张 · 不计入到场收藏").font(.subheadline).foregroundStyle(.secondary)
                    ForEach(StudioPrint.concepts) { edition in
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


private struct StudioReverse: View {
    let edition: StudioPrint
    let light: SIMD3<Float>
    var body: some View {
        GeometryReader { g in
            let w = g.size.width
            ZStack(alignment: .leading) {
                Rectangle().fill(.white).colorEffect(ShaderLibrary.reverseStock(.float2(g.size),
                    .float3(light.x, light.y, light.z), .color(Color(paddockHex: edition.direction.foil)), .float(Float(edition.phase))))
                Text(verbatim: edition.serial)
                    .font(.custom(edition.direction.font, fixedSize: w * 0.36))
                    .foregroundStyle(Color(paddockHex: edition.foil).opacity(0.24))
                    .frame(maxWidth: .infinity, alignment: .trailing)
                VStack(alignment: .leading, spacing: w * 0.019) {
                    HStack {
                        Text("PADDOCK").tracking(w * 0.005)
                        Spacer()
                        Text("ED. " + edition.serial)
                    }.font(.custom("SpaceMono-Bold", fixedSize: w * 0.031))
                    Spacer()
                    Text(edition.subject).font(.system(size: w * 0.033, weight: .semibold)).tracking(1)
                    Text(edition.title.replacingOccurrences(of: "\n", with: " "))
                        .font(.custom(edition.direction.font, fixedSize: w * 0.082)).lineLimit(1).minimumScaleFactor(0.6)
                    Text(AppLanguage.text(edition.caption)).font(.system(size: w * 0.035))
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
