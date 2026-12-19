import SwiftUI
import UIKit

/// Fixed, path-traced views of the circuit design. The user's live paint and
/// camera state stay in the Metal view underneath the full-screen cover.
struct AtelierPrints: View {
    let car: CarStudy
    @Environment(\.dismiss) private var dismiss
    @State private var angle: Int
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
                Text("双击或捏合查看细节")
                    .font(.caption).foregroundStyle(.secondary)
            }
            .frame(maxWidth: 460).padding(.horizontal, 20).padding(.bottom, 12)
        }
        .background(Color.black.ignoresSafeArea())
        .preferredColorScheme(.dark)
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
