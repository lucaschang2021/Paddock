import SwiftUI
import UIKit
import AVKit
import AVFoundation
import Combine

private extension AtelierAngle {
    var label: LocalizedStringKey {
        switch self {
        case .hero: "全车"
        case .front: "正面"
        case .cockpit: "座舱"
        case .feature: "特写"
        case .side: "侧面"
        case .angle: "赛道机位"
        case .survey: "结构机位"
        }
    }
}

/// The live paint and camera stay underneath the full-screen cover. The two
/// collections each keep their camera and paint selections while browsing.
struct AtelierPrints: View {
    let series: AtelierSeries
    let car: CarStudy
    let prints: AtelierAlbum
    @Environment(\.dismiss) private var dismiss
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.verticalSizeClass) private var vertical
    @ScaledMetric(relativeTo: .subheadline) private var selectorLineHeight: CGFloat = 20
    @State private var angle: AtelierAngle
    @State private var showPaints: Bool
    @State private var paintIndex: Int
    @State private var comparing = false
    @State private var playing = false

    init(series: AtelierSeries, car: CarStudy, prints: AtelierAlbum, viewpoint: Int, paint: PaintChoice,
         sidepods: AtelierSidepods) {
        self.init(series: series, car: car, prints: prints, viewpoint: viewpoint, paint: paint,
                  bodywork: sidepods.bodywork)
    }

    init(series: AtelierSeries, car: CarStudy, prints: AtelierAlbum, viewpoint: Int, paint: PaintChoice,
         bodywork: AtelierBodywork = .original) {
        self.series = series
        self.car = car
        self.prints = prints
        let first = prints.opening(for: car, viewpoint: viewpoint, paint: paint, bodywork: bodywork)
        _angle = State(initialValue: first.angle)
        _paintIndex = State(initialValue: first.mix)
        _showPaints = State(initialValue: first.showPaints)
    }

    private var photoName: LocalizedStringKey {
        showPaints ? LocalizedStringKey(car.mixes[paintIndex].name) : angle.label
    }

    private var imageKey: String {
        showPaints ? AtelierAlbum.mixName(paintIndex) : angle.rawValue
    }

    private var lightPass: Bool {
        !showPaints && (series == .track || angle == .feature || car.id != "mercedes")
    }

    private var film: URL? {
        series.film(for: car, lightPass: lightPass)
    }

    var body: some View {
        Group {
            if playing, let film {
                AtelierFilm(url: film, series: series, car: car, lightPass: lightPass) { playing = false }
            } else if series == .studio && comparing {
                FinishComparison { comparing = false }
            } else {
                album
            }
        }
        .background(Color.black.ignoresSafeArea())
        .preferredColorScheme(.dark)
    }

    private var album: some View {
        VStack(spacing: 0) {
            header
            if let url = prints.images[imageKey], let image = UIImage(contentsOfFile: url.path) {
                let identifier = series == .track ? "atelier-track-print-" + url.deletingPathExtension().lastPathComponent : "atelier-print"
                PrintCanvas(image: image, identifier: identifier)
                    // Only the three paint studies share a camera and zoom.
                    .id(showPaints ? "mix" : angle.rawValue)
                    .accessibilityIdentifier(identifier)
                    .accessibilityLabel(Text("\(car.code) \(Text(photoName))"))
                    .accessibilityHint("双击或捏合查看细节")
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                ContentUnavailableView("样片暂时无法显示", systemImage: "photo")
            }
            if series == .track {
                trackControls
            } else {
                studioControls
            }
        }
    }

    private var header: some View {
        HStack(spacing: 10) {
            VStack(alignment: .leading, spacing: 4) {
                Text(verbatim: car.team + "  " + car.code)
                    .font(.headline).lineLimit(2).minimumScaleFactor(0.7)
                if let kit = prints.kit {
                    let body = kit.printBodywork(at: showPaints ? nil : angle)
                    Text(LocalizedStringKey(kit.label(for: body))).font(.caption.weight(.medium))
                        .accessibilityIdentifier("atelier-print-" + kit.identifier)
                }
                HStack(spacing: 6) {
                    if showPaints {
                        let mix = car.mixes[paintIndex]
                        Text(LocalizedStringKey(series == .track ? "非官方渲染" : "赛季涂装"))
                        Text(LocalizedStringKey(CarStudy.finishes[mix.recipe]))
                        Text(verbatim: "\(mix.gloss)%").fontDesign(.monospaced).monospacedDigit()
                    } else if angle == .angle {
                        Text("非官方渲染 · 机位参考大奖赛公开照片")
                    } else {
                        Text(LocalizedStringKey(series == .track ? "非官方渲染" : "原漆光追样片"))
                        Text(LocalizedStringKey(angle == .feature || angle == .survey ? car.signature : car.special))
                    }
                }
                .font(.caption).foregroundStyle(.secondary)
                .lineLimit(showPaints ? 1 : 2).minimumScaleFactor(0.75)
            }
            Spacer(minLength: 0)
            GlassEffectContainer(spacing: 4) {
                HStack(spacing: 8) {
                    if !prints.mixes.isEmpty && !prints.angles.isEmpty {
                        paintToggle
                    }
                    Button { dismiss() } label: {
                        Image(systemName: "xmark").font(.headline).frame(width: 44, height: 44)
                    }
                    .glassEffect(.regular.interactive(), in: .circle)
                    .accessibilityLabel("关闭样片")
                    .accessibilityIdentifier("atelier-close-print")
                }
            }
        }
        .padding(.horizontal, 18).padding(.top, 6)
    }

    private var paintToggle: some View {
        let factory: LocalizedStringKey = series == .track ? "赛道涂装" : "原漆光追样片"
        let title: LocalizedStringKey = showPaints ? factory : "车队特调"
        return Button { showPaints.toggle() } label: {
            HStack(spacing: 6) {
                Image(systemName: showPaints ? "photo.on.rectangle" : "paintpalette")
                if series == .track && !typeSize.isAccessibilitySize {
                    Text(title).lineLimit(1).minimumScaleFactor(0.8)
                }
            }
            .font(.subheadline.weight(.semibold)).padding(.horizontal, 12)
            .frame(minWidth: 44, minHeight: 44).contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .glassEffect(.regular.interactive(), in: .capsule)
        .accessibilityLabel(Text(title))
        .accessibilityIdentifier("atelier-print-paints")
    }

    private var trackControls: some View {
        VStack(spacing: 8) {
            GlassEffectContainer(spacing: 4) {
                HStack(spacing: 10) {
                    trackStrip
                    if film != nil {
                        Button { playing = true } label: {
                            Image(systemName: "play.fill").frame(width: 44, height: 44)
                        }
                        .glassEffect(.regular.interactive(), in: .circle)
                        .accessibilityLabel("检漆短片")
                        .accessibilityIdentifier("atelier-play")
                    }
                }
            }
            if vertical != .compact && !typeSize.isAccessibilitySize {
                Text("双击或捏合查看细节").font(.caption).foregroundStyle(.secondary)
            }
        }
        .frame(maxWidth: 680).padding(.horizontal, 16).padding(.bottom, 10)
    }

    private var trackStrip: some View {
        ScrollViewReader { proxy in
            ScrollView(.horizontal) {
                HStack(spacing: 2) {
                    if showPaints {
                        ForEach(prints.mixes, id: \.self) { i in
                            printButton(LocalizedStringKey(car.mixes[i].name), key: AtelierAlbum.mixName(i)) {
                                paintIndex = i
                            }
                        }
                    } else {
                        ForEach(prints.angles, id: \.self) { camera in
                            printButton(camera.label, key: camera.rawValue) { angle = camera }
                        }
                    }
                }
                .padding(4)
            }
            .defaultScrollAnchor(.center, for: .alignment)
            .scrollIndicators(.hidden)
            .frame(height: max(52, selectorLineHeight + 20))
            .clipShape(Capsule())
            .glassEffect(.regular, in: .capsule)
            .accessibilityIdentifier(showPaints ? "atelier-print-mixes" : "atelier-print-views")
            .onChange(of: imageKey, initial: true) { _, key in
                proxy.scrollTo(key, anchor: .center)
            }
            .onChange(of: typeSize) { _, _ in
                proxy.scrollTo(imageKey, anchor: .center)
            }
        }
    }

    private func printButton(_ title: LocalizedStringKey, key: String, select: @escaping () -> Void) -> some View {
        let active = key == imageKey
        return Button(action: select) {
            Text(title).font(.subheadline.weight(.medium)).fixedSize()
                .padding(.horizontal, 12).frame(minWidth: 44, minHeight: 44)
                .foregroundStyle(active ? Color.black : .white)
                .background(active ? Color.white : .clear, in: Capsule())
                .contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("atelier-print-choice-" + key)
        .accessibilityAddTraits(active ? .isSelected : [])
        .id(key)
    }

    private var studioControls: some View {
        VStack(spacing: 8) {
            if showPaints {
                Picker("车队特调", selection: $paintIndex) {
                    ForEach(prints.mixes, id: \.self) { i in
                        Text(LocalizedStringKey(car.mixes[i].name)).tag(i)
                    }
                }
                .pickerStyle(.segmented)
                .accessibilityIdentifier("atelier-print-mixes")
            } else {
                Picker("样片视角", selection: $angle) {
                    ForEach(prints.angles, id: \.self) { camera in
                        Text(camera.label).tag(camera)
                    }
                }
                .pickerStyle(.segmented)
                .accessibilityIdentifier("atelier-print-views")
            }
            if film != nil {
                Text("双击或捏合查看细节").font(.caption).foregroundStyle(.secondary)
            }
            HStack(spacing: 8) {
                if film != nil {
                    Button { playing = true } label: {
                        Label(LocalizedStringKey(lightPass ? "检漆短片" : "光追短片"), systemImage: "play.fill")
                            .font(.subheadline.weight(.medium))
                            .padding(.horizontal, 14).frame(minHeight: 44)
                    }
                    .glassEffect(.regular.interactive(), in: .capsule)
                    .accessibilityIdentifier("atelier-play")
                } else {
                    Text("双击或捏合查看细节").font(.caption).foregroundStyle(.secondary)
                }
                Spacer(minLength: 0)
                Button { comparing = true } label: {
                    Label("同色试漆", systemImage: "circle.lefthalf.filled")
                        .font(.subheadline.weight(.medium))
                        .padding(.horizontal, 14).frame(minHeight: 44)
                }
                .glassEffect(.regular.interactive(), in: .capsule)
                .accessibilityIdentifier("atelier-compare")
            }
        }
        .frame(maxWidth: 460).padding(.horizontal, 20).padding(.bottom, 12)
    }
}

/// This silent camera pass is opt-in. Returning preserves the selected still.
private struct AtelierFilm: View {
    let url: URL
    let series: AtelierSeries
    let car: CarStudy
    let lightPass: Bool
    let close: () -> Void
    @State private var player: AVPlayer?
    @State private var duration = 0.0
    @State private var failed = false
    @State private var started = false
    @Environment(\.scenePhase) private var phase

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Text(verbatim: car.team + "  " + car.code).font(.headline)
                    .lineLimit(2).minimumScaleFactor(0.75)
                    .accessibilityIdentifier(started ? "atelier-film" : "atelier-film-loading")
                if let kit = series.kit(for: car) {
                    Text(LocalizedStringKey(kit.label(for: .original))).font(.caption).foregroundStyle(.secondary)
                }
                Spacer(minLength: 0)
                Button(action: close) {
                    Image(systemName: "chevron.left").font(.headline).frame(width: 44, height: 44)
                }
                .glassEffect(.regular.interactive(), in: .circle)
                .accessibilityLabel("返回样片")
                .accessibilityIdentifier("atelier-film-close")
            }
            .padding(.horizontal, 18).padding(.top, 6)
            if let player {
                VideoPlayer(player: player)
                    .accessibilityIdentifier("atelier-player")
                    .accessibilityLabel(LocalizedStringKey(lightPass ? "检漆短片" : "光追短片"))
                    .onReceive(player.publisher(for: \.timeControlStatus).receive(on: RunLoop.main)) { status in
                        if status == .playing { started = true }
                    }
                if series == .track {
                    // Native playback controls handle pausing and scrubbing.
                    // Track films have independent lengths and camera moves.
                    TimelineView(.periodic(from: .now, by: 0.1)) { _ in
                        let elapsed = player.currentTime().seconds
                        let seconds = elapsed.isFinite ? min(max(0, elapsed), duration) : 0
                        Text(verbatim: String(format: "%.2f / %.2f s", seconds, duration))
                            .font(.footnote).fontDesign(.monospaced).monospacedDigit()
                            .foregroundStyle(.secondary)
                            .accessibilityIdentifier("atelier-film-time")
                    }
                    .padding(.vertical, 10)
                } else if lightPass {
                    InspectionFrames(player: player)
                }
            } else if failed {
                ContentUnavailableView("样片暂时无法显示", systemImage: "film")
            } else {
                ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .task {
            do {
                let asset = AVURLAsset(url: url)
                guard try await asset.load(.isPlayable) else { failed = true; return }
                if series == .track {
                    let length = try await asset.load(.duration)
                    guard length.seconds.isFinite, length.seconds > 0 else { failed = true; return }
                    duration = length.seconds
                }
                guard !Task.isCancelled else { return }
                let movie = AVPlayer(playerItem: AVPlayerItem(asset: asset))
                movie.isMuted = true
                player = movie
                if phase == .active { movie.play() }
            } catch { failed = true }
        }
        .onChange(of: phase) { _, current in
            if current != .active { player?.pause() }
        }
        .onDisappear { player?.pause() }
    }
}

/// Each exposure advances the real 84 mm strip by 50 mm. Read the
/// player's presentation time so seeking and pausing stay in register.
private struct InspectionFrames: View {
    let player: AVPlayer
    @State private var observation: Any?
    @State private var frame = 0
    private static let fps: CMTimeScale = 30
    private static let lastFrame = 140

    var body: some View {
        let distance = String(format: "%+.2f m", Double(frame - 70) / 20)
        GlassEffectContainer {
            HStack(spacing: 14) {
                Button { step(-1) } label: {
                    Image(systemName: "backward.frame.fill").frame(width: 44, height: 44)
                }
                .accessibilityLabel("上一帧")
                .accessibilityIdentifier("atelier-prior-frame")
                .disabled(frame == 0)
                Text("检漆灯").font(.footnote.bold())
                Text(verbatim: distance)
                    .monospacedDigit().fontDesign(.monospaced)
                    .accessibilityIdentifier("atelier-film-position")
                Button { step(1) } label: {
                    Image(systemName: "forward.frame.fill").frame(width: 44, height: 44)
                }
                .accessibilityLabel("下一帧")
                .accessibilityIdentifier("atelier-next-frame")
                .disabled(frame == Self.lastFrame)
            }
            .foregroundStyle(.primary)
            .lineLimit(1).minimumScaleFactor(0.7)
            .padding(.horizontal, 10).padding(.vertical, 3)
            .glassEffect(.regular, in: .capsule)
        }
        .padding(.bottom, 10)
        .onAppear {
            guard observation == nil else { return }
            let tick = CMTime(value: 1, timescale: Self.fps)
            observation = player.addPeriodicTimeObserver(forInterval: tick, queue: .main) { instant in
                let seconds = instant.seconds
                guard seconds.isFinite else { return }
                Task { @MainActor in
                    frame = min(Self.lastFrame, max(0, Int((seconds * Double(Self.fps) + 0.00001).rounded(.down))))
                }
            }
        }
        .onDisappear {
            if let observation {
                player.removeTimeObserver(observation)
                self.observation = nil
            }
        }
    }

    private func step(_ increment: Int) {
        player.pause()
        frame = min(Self.lastFrame, max(0, frame + increment))
        player.seek(to: CMTime(value: CMTimeValue(frame), timescale: Self.fps),
                    toleranceBefore: .zero, toleranceAfter: .zero)
    }
}

/// The same car, coating colour, lights and lens for all six samples.
/// Neither picker writes to the user's paint collection.
private struct FinishComparison: View {
    let close: () -> Void
    @State private var left = 1
    @State private var right = 2

    private func plate(_ index: Int) -> UIImage? {
        let key = "Finish-" + CarStudy.finishSamples[index]
        guard let url = Bundle.main.url(forResource: key, withExtension: "jpg",
                                        subdirectory: "AtelierStills") else { return nil }
        return UIImage(contentsOfFile: url.path)
    }

    private func menu(_ title: LocalizedStringKey, selection: Binding<Int>) -> some View {
        Picker(title, selection: selection) {
            ForEach(CarStudy.finishes.indices, id: \.self) { index in
                Text(LocalizedStringKey(CarStudy.finishes[index])).tag(index)
            }
        }
        .pickerStyle(.menu)
        .tint(.primary)
        .frame(minHeight: 44)
        .glassEffect(.regular.interactive(), in: .capsule)
    }

    var body: some View {
        VStack(spacing: 10) {
            HStack {
                VStack(alignment: .leading, spacing: 4) {
                    Text("同色试漆").font(.headline)
                    HStack(spacing: 5) {
                        Text(verbatim: "W17  /  #7294A7")
                        Text("光泽")
                        Text(verbatim: "79%")
                    }
                    .font(.caption).fontDesign(.monospaced).monospacedDigit()
                    .foregroundStyle(.secondary)
                }
                Spacer(minLength: 0)
                Button(action: close) {
                    Image(systemName: "chevron.left").font(.headline).frame(width: 44, height: 44)
                }
                .glassEffect(.regular.interactive(), in: .circle)
                .accessibilityLabel("返回样片")
                .accessibilityIdentifier("atelier-compare-close")
            }
            .padding(.horizontal, 18).padding(.top, 6)
            if let first = plate(left), let second = plate(right) {
                FinishWipe(first: first, second: second)
            } else {
                ContentUnavailableView("样片暂时无法显示", systemImage: "photo")
            }
            HStack {
                menu("左侧漆面", selection: $left).accessibilityIdentifier("atelier-compare-left")
                Spacer(minLength: 0)
                menu("右侧漆面", selection: $right).accessibilityIdentifier("atelier-compare-right")
            }
            .frame(maxWidth: 480).padding(.horizontal, 16).padding(.bottom, 10)
        }
    }
}

private struct FinishWipe: View {
    let first: UIImage
    let second: UIImage
    @Environment(\.horizontalSizeClass) private var horizontal
    @Environment(\.verticalSizeClass) private var vertical
    @State private var split = 0.5

    var body: some View {
        VStack(spacing: 4) {
            GeometryReader { view in
                let width = max(1, view.size.width)
                let seam = width * CGFloat(split)
                ZStack(alignment: .leading) {
                    Image(uiImage: second).resizable().scaledToFill()
                        .frame(width: width, height: view.size.height).clipped()
                    Image(uiImage: first).resizable().scaledToFill()
                        .frame(width: width, height: view.size.height).clipped()
                        .mask(alignment: .leading) { Rectangle().frame(width: seam) }
                    Rectangle().fill(.white).frame(width: 1).offset(x: seam - 0.5)
                }
                .contentShape(Rectangle())
                .gesture(DragGesture(minimumDistance: 0).onChanged { value in
                    split = Double(min(1, max(0, value.location.x / width)))
                })
                .accessibilityHidden(true)
            }
            .aspectRatio(horizontal == .compact && vertical == .regular ? 1 : 1.6, contentMode: .fit)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            Slider(value: $split, in: 0...1) { Text("拖动分界线比较车漆") }
                .accessibilityIdentifier("atelier-compare-slider")
                .tint(.white)
                .frame(maxWidth: 480).padding(.horizontal, 24)
            Text("拖动分界线比较车漆").font(.caption).foregroundStyle(.secondary)
        }
    }
}

private struct PrintCanvas: UIViewRepresentable {
    let image: UIImage
    let identifier: String
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func makeUIView(context: Context) -> ZoomablePrint {
        let scroll = ZoomablePrint()
        scroll.setImage(image)
        scroll.accessibilityIdentifier = identifier
        return scroll
    }

    func updateUIView(_ scroll: ZoomablePrint, context: Context) {
        scroll.reduceMotion = reduceMotion
        scroll.updateImage(image)
        scroll.accessibilityIdentifier = identifier
    }
}

private final class ZoomablePrint: UIScrollView, UIScrollViewDelegate {
    var reduceMotion = false
    private let printView = UIImageView()
    private var fitted = CGSize.zero

    func updateImage(_ image: UIImage) {
        guard printView.image !== image else { return }
        if printView.image?.size != image.size { fitted = .zero }
        printView.image = image
        setNeedsLayout()
    }

    func setImage(_ image: UIImage) {
        delegate = self
        contentInsetAdjustmentBehavior = .never
        showsVerticalScrollIndicator = false
        showsHorizontalScrollIndicator = false
        isAccessibilityElement = true
        accessibilityTraits = .image
        printView.image = image
        printView.frame = CGRect(origin: .zero, size: image.size)
        addSubview(printView)
        let twice = UITapGestureRecognizer(target: self, action: #selector(toggleZoom(_:)))
        twice.numberOfTapsRequired = 2
        addGestureRecognizer(twice)
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        guard bounds.size != fitted, bounds.width > 0, bounds.height > 0,
              let size = printView.image?.size else { return }
        fitted = bounds.size
        let scale = min(bounds.width / size.width, bounds.height / size.height)
        minimumZoomScale = min(1, scale)
        maximumZoomScale = max(1, 6 * scale)
        zoomScale = 1
        printView.frame = CGRect(origin: .zero, size: size)
        contentSize = size
        minimumZoomScale = scale
        zoomScale = scale
        centerImage()
        contentOffset = CGPoint(x: -contentInset.left, y: -contentInset.top)
    }

    private func centerImage() {
        let x = max((bounds.width - printView.frame.width) / 2, 0)
        let y = max((bounds.height - printView.frame.height) / 2, 0)
        contentInset = UIEdgeInsets(top: y, left: x, bottom: y, right: x)
    }

    func viewForZooming(in scrollView: UIScrollView) -> UIView? { printView }
    func scrollViewDidZoom(_ scrollView: UIScrollView) { centerImage() }

    @objc private func toggleZoom(_ gesture: UITapGestureRecognizer) {
        if zoomScale > minimumZoomScale * 1.01 {
            setZoomScale(minimumZoomScale, animated: !reduceMotion)
        } else {
            let point = gesture.location(in: printView)
            let factor = min(maximumZoomScale, minimumZoomScale * 2.8)
            let size = CGSize(width: bounds.width / factor, height: bounds.height / factor)
            zoom(to: CGRect(x: point.x - size.width / 2, y: point.y - size.height / 2,
                            width: size.width, height: size.height), animated: !reduceMotion)
        }
    }
}
