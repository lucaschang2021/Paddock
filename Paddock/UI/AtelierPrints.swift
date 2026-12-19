import SwiftUI
import UIKit

/// Fixed, path-traced views of the circuit design. The user's live paint and
/// camera state stay in the Metal view underneath the full-screen cover.
struct AtelierPrints: View {
    let car: CarStudy
    @Environment(\.dismiss) private var dismiss
    @State private var angle: Int
    @State private var comparing = false
    private let files = ["hero", "front", "cockpit"]
    private let names: [LocalizedStringKey] = ["全车", "正面", "座舱"]

    init(car: CarStudy, viewpoint: Int) {
        self.car = car
        _angle = State(initialValue: viewpoint == 5 ? 1 : viewpoint == 4 ? 2 : 0)
    }

    private var url: URL? {
        let stem = car.code.replacingOccurrences(of: " ", with: "-")
        return Bundle.main.url(forResource: stem + "-" + files[angle], withExtension: "jpg",
                               subdirectory: "AtelierStills")
    }

    var body: some View {
        Group {
            if comparing {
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
                    HStack(spacing: 7) {
                        Text("原漆光追样片")
                        Text(LocalizedStringKey(car.special))
                    }
                    .font(.caption).foregroundStyle(.secondary)
                }
                Spacer(minLength: 0)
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
                    .id(url)
                    .accessibilityIdentifier("atelier-print")
                    .accessibilityLabel(Text("\(car.code) \(Text(names[angle]))"))
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                ContentUnavailableView("样片暂时无法显示", systemImage: "photo")
            }
            VStack(spacing: 8) {
                Picker("样片视角", selection: $angle) {
                    ForEach(names.indices, id: \.self) { i in
                        Text(names[i]).tag(i)
                    }
                }
                .pickerStyle(.segmented)
                .accessibilityIdentifier("atelier-print-views")
                HStack(spacing: 14) {
                    Text("双击或捏合查看细节").font(.caption).foregroundStyle(.secondary)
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
    }
}

private final class ZoomablePrint: UIScrollView, UIScrollViewDelegate {
    var reduceMotion = false
    private let printView = UIImageView()
    private var fitted = CGSize.zero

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
