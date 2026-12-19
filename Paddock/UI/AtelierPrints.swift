import SwiftUI
import UIKit
import AVKit
import Combine

/// Path-traced circuit views and registered season paints. The live paint and
/// camera state stay in the Metal view underneath the full-screen cover.
struct AtelierPrints: View {
    let car: CarStudy
    @Environment(\.dismiss) private var dismiss
    @State private var angle: Int
    @State private var showPaints: Bool
    @State private var paintIndex: Int
    @State private var comparing = false
    @State private var playing = false
    private let files = ["hero", "front", "cockpit", "feature"]
    private let names: [LocalizedStringKey] = ["全车", "正面", "座舱", "特写"]

    init(car: CarStudy, viewpoint: Int, paint: PaintChoice) {
        self.car = car
        _angle = State(initialValue: [5: 1, 4: 2, 11: 3][viewpoint] ?? 0)
        let match = car.mix(for: paint).flatMap { car.mixes.firstIndex(of: $0) }
        _paintIndex = State(initialValue: match ?? 0)
        // Mix prints use the season artwork. Keep the circuit views as the
        // default for a circuit repaint to avoid mislabelling its graphics.
        _showPaints = State(initialValue: !paint.special && match != nil)
    }

    private var photoName: LocalizedStringKey {
        showPaints ? LocalizedStringKey(car.mixes[paintIndex].name) : names[angle]
    }

    private var url: URL? {
        let stem = car.code.replacingOccurrences(of: " ", with: "-")
        let image = showPaints ? "mix\(paintIndex + 1)" : files[angle]
        return Bundle.main.url(forResource: stem + "-" + image, withExtension: "jpg",
                               subdirectory: "AtelierStills")
    }

    private var film: URL? {
        guard car.id == "mercedes" else { return nil }
        return Bundle.main.url(forResource: "W17-motion", withExtension: "mp4",
                               subdirectory: "AtelierStills")
    }

    var body: some View {
        Group {
            if playing, let film {
                AtelierFilm(url: film) { playing = false }
            } else if comparing {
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
            HStack(spacing: 16) {
                VStack(alignment: .leading, spacing: 4) {
                    Text(verbatim: car.team + "  " + car.code)
                        .font(.headline).lineLimit(2).minimumScaleFactor(0.7)
                    HStack(spacing: 6) {
                        if showPaints {
                            let mix = car.mixes[paintIndex]
                            Text("赛季涂装")
                            Text(LocalizedStringKey(CarStudy.finishes[mix.recipe]))
                            Text(verbatim: "\(mix.gloss)%").fontDesign(.monospaced).monospacedDigit()
                        } else {
                            Text("原漆光追样片")
                            Text(LocalizedStringKey(angle == 3 ? car.signature : car.special))
                        }
                    }
                    .font(.caption).foregroundStyle(.secondary)
                }
                Spacer(minLength: 0)
                Button { showPaints.toggle() } label: {
                    Image(systemName: showPaints ? "photo.on.rectangle" : "paintpalette")
                        .font(.headline).frame(width: 44, height: 44)
                }
                .glassEffect(.regular.interactive(), in: .circle)
                .accessibilityLabel(showPaints ? Text("原漆光追样片") : Text("车队特调"))
                .accessibilityIdentifier("atelier-print-paints")
                Button { dismiss() } label: {
                    Image(systemName: "xmark").font(.headline).frame(width: 44, height: 44)
                }
                .glassEffect(.regular.interactive(), in: .circle)
                .accessibilityLabel("关闭样片")
                .accessibilityIdentifier("atelier-close-print")
            }
            .padding(.horizontal, 18).padding(.top, 6)

            if let url, let image = UIImage(contentsOfFile: url.path) {
                PrintCanvas(image: image)
                    // All three season paints have exactly the same lens.
                    // Keep the inspection zoom and pan when switching them.
                    .id(showPaints ? "mix" : files[angle])
                    .accessibilityIdentifier("atelier-print")
                    .accessibilityLabel(Text("\(car.code) \(Text(photoName))"))
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                ContentUnavailableView("样片暂时无法显示", systemImage: "photo")
            }
            VStack(spacing: 8) {
                if showPaints {
                    Picker("车队特调", selection: $paintIndex) {
                        ForEach(car.mixes.indices, id: \.self) { i in
                            Text(LocalizedStringKey(car.mixes[i].name)).tag(i)
                        }
                    }
                    .pickerStyle(.segmented)
                    .accessibilityIdentifier("atelier-print-mixes")
                } else {
                    Picker("样片视角", selection: $angle) {
                        ForEach(names.indices, id: \.self) { i in
                            Text(names[i]).tag(i)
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
                            Label("光追短片", systemImage: "play.fill")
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
}

/// This silent camera pass is opt-in. Returning preserves the selected still.
private struct AtelierFilm: View {
    let url: URL
    let close: () -> Void
    @State private var player: AVPlayer?
    @State private var failed = false
    @State private var started = false
    @Environment(\.scenePhase) private var phase

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Text(verbatim: "Mercedes-AMG  W17").font(.headline)
                    .accessibilityIdentifier(started ? "atelier-film" : "atelier-film-loading")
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
                    .accessibilityLabel("光追短片")
                    .onReceive(player.publisher(for: \.timeControlStatus).receive(on: RunLoop.main)) { status in
                        if status == .playing { started = true }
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
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func makeUIView(context: Context) -> ZoomablePrint {
        let scroll = ZoomablePrint()
        scroll.setImage(image)
        return scroll
    }

    func updateUIView(_ scroll: ZoomablePrint, context: Context) {
        scroll.reduceMotion = reduceMotion
        scroll.updateImage(image)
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
        accessibilityIdentifier = "atelier-print"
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
