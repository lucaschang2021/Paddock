import SwiftUI
import UIKit
import ImageIO

enum Appearance: String, CaseIterable, Identifiable {
    case system, light, dark
    var id: Self { self }

    var title: String {
        switch self {
        case .system: "跟随系统"
        case .light: "浅色"
        case .dark: "深色"
        }
    }

    var scheme: ColorScheme? {
        switch self {
        case .system: nil
        case .light: .light
        case .dark: .dark
        }
    }
}

extension Color {
    init(paddockHex hex: String) {
        let rgb = UInt32(hex.trimmingCharacters(in: CharacterSet(charactersIn: "#")), radix: 16) ?? 0
        self.init(.sRGB, red: Double(rgb >> 16 & 255) / 255,
                  green: Double(rgb >> 8 & 255) / 255, blue: Double(rgb & 255) / 255, opacity: 1)
    }

    static let pearl = Color(paddockHex: "F5F5F7")
    static let paddockRed = Color(paddockHex: "E10600")
    static let charcoal = Color(paddockHex: "141417")
    static let silverArrow = Color(paddockHex: "C0C4C8")
}

extension View {
    func timingType() -> some View {
        fontDesign(.monospaced).monospacedDigit()
    }
}

struct LiveryMist: View {
    let accent: Color
    var companion: Color = .silverArrow
    var immersive = false
    var showsMark = true
    var waitingForIndex = false
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase
    @State private var lowPower = ProcessInfo.processInfo.isLowPowerModeEnabled

    private var pauseBackdrop: Bool {
        #if MUSE_INTEGRATION && targetEnvironment(simulator)
        // Keep the background phase repeatable in the timing test. The card
        // still runs its normal Metal renderer and interactive reflection.
        let process = ProcessInfo.processInfo
        if process.arguments.contains("-ephemeral-radar"),
           process.environment["PADDOCK_PUSH_REPLAY_DAY"] == "2026-12-19",
           process.environment["PADDOCK_API_BASE_URL"] == "https://127.0.0.1:19443" { return true }
        #endif
        return waitingForIndex || reduceMotion || lowPower || scenePhase != .active
    }

    var body: some View {
        let base: Color = scheme == .dark ? .black : .pearl
        let paper = base.mix(with: companion, by: immersive ? 0.14 : 0.04)
        let wash = paper.mix(with: accent, by: immersive ? 0.47 : 0.16)
        let ink = paper.mix(with: companion, by: immersive ? 0.57 : 0.22)
        let edge = paper.mix(with: accent, by: immersive ? 0.28 : 0.09)
        ZStack(alignment: .topLeading) {
            TimelineView(.animation(minimumInterval: 1.0 / 12, paused: pauseBackdrop)) { tick in
                let phase = reduceMotion ? 0 : tick.date.timeIntervalSinceReferenceDate / 11
                let x = Float(0.53 + 0.13 * sin(phase))
                let y = Float(0.46 + 0.10 * cos(phase))
                MeshGradient(width: 3, height: 3, points: [
                    [0, 0], [0.5, 0], [1, 0],
                    [0, 0.5], [x, y], [1, 0.5],
                    [0, 1], [0.5, 1], [1, 1]
                ], colors: [
                    ink, edge, wash,
                    paper, paper, edge,
                    wash, ink, paper
                ])
            }
            .ignoresSafeArea()

            if showsMark {
                Image("paddock-mark")
                .resizable().renderingMode(.template).scaledToFit()
                .foregroundStyle(Color.paddockRed)
                .frame(width: immersive ? 40 : 26)
                .padding(.top, immersive ? 17 : 12)
                .padding(.leading, 22)
            }
        }
        .accessibilityHidden(true)
        .allowsHitTesting(false)
        .onReceive(NotificationCenter.default.publisher(for: .NSProcessInfoPowerStateDidChange)) { _ in
            lowPower = ProcessInfo.processInfo.isLowPowerModeEnabled
        }
    }
}

extension DropEvent {
    var posterInk: Color {
        guard isSample, let ink = UIColor(named: "\(posterName)-ink") else {
            return Color(paddockHex: accentHex).mix(with: .silverArrow, by: 0.5)
        }
        return Color(uiColor: ink)
    }
}

struct AppearanceMenu: View {
    let garage: Garage
    var body: some View {
        @Bindable var garage = garage
        GlassEffectContainer {
            Menu {
                Picker("外观", selection: $garage.appearance) {
                    ForEach(Appearance.allCases) { item in
                        Text(LocalizedStringKey(item.title)).tag(item.rawValue)
                    }
                }
                .pickerStyle(.inline)
            } label: {
                Image(systemName: "circle.lefthalf.filled")
                    .font(.title3.weight(.semibold))
                    .foregroundStyle(.primary)
                    .frame(width: 48, height: 48)
                    .glassEffect(.regular.interactive(), in: .circle)
            }
            .buttonStyle(.plain)
            .accessibilityLabel("外观设置")
            .accessibilityValue(Text(LocalizedStringKey((Appearance(rawValue: garage.appearance) ?? .system).title)))
            .accessibilityIdentifier("appearance-menu")
        }
    }
}

private final class PosterRedirectGuard: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping @Sendable (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

/// Separate from the API client. A poster never receives the user's API
/// session or notification receipt. One bounded fetch serves every surface.
private actor PublisherImages {
    static let shared = PublisherImages()
    private let cache = NSCache<NSURL, UIImage>()
    private var pending = [URL: Task<UIImage?, Never>]()
    private let session: URLSession

    private init() {
        let config = URLSessionConfiguration.ephemeral
        config.httpCookieStorage = nil
        config.httpShouldSetCookies = false
        config.urlCredentialStorage = nil
        config.urlCache = nil
        config.httpMaximumConnectionsPerHost = 3
        config.timeoutIntervalForRequest = 5
        config.timeoutIntervalForResource = 7
        session = URLSession(configuration: config, delegate: PosterRedirectGuard(), delegateQueue: nil)
        cache.totalCostLimit = 24 * 1024 * 1024
        cache.countLimit = 16
    }

    func image(for url: URL) async -> UIImage? {
        if let ready = cache.object(forKey: url as NSURL) { return ready }
        if let loading = pending[url] { return await loading.value }
        let loading = Task { [session] in await Self.download(url, session: session) }
        pending[url] = loading
        let result = await loading.value
        pending[url] = nil
        if let result, let pixels = result.cgImage {
            cache.setObject(result, forKey: url as NSURL, cost: pixels.bytesPerRow * pixels.height)
        }
        return result
    }

    private static func download(_ url: URL, session: URLSession) async -> UIImage? {
        let limit = 3 * 1024 * 1024
        var request = URLRequest(url: url)
        request.setValue("image/webp,image/jpeg,image/png", forHTTPHeaderField: "Accept")
        do {
            let (stream, response) = try await session.bytes(for: request)
            guard let http = response as? HTTPURLResponse, http.statusCode == 200, http.url == url,
                  ["image/jpeg", "image/png", "image/webp"].contains(http.mimeType ?? ""),
                  http.expectedContentLength <= Int64(limit) else { return nil }
            var bytes = Data()
            bytes.reserveCapacity(Int(max(0, http.expectedContentLength)))
            for try await byte in stream {
                guard bytes.count < limit else { return nil }
                bytes.append(byte)
            }
            guard let src = CGImageSourceCreateWithData(bytes as CFData, nil),
                  CGImageSourceGetCount(src) == 1, CGImageSourceGetStatus(src) == .statusComplete,
                  let props = CGImageSourceCopyPropertiesAtIndex(src, 0, nil) as? [CFString: Any],
                  let width = props[kCGImagePropertyPixelWidth] as? Int,
                  let height = props[kCGImagePropertyPixelHeight] as? Int,
                  (240...8192).contains(width), (120...8192).contains(height),
                  width * height <= 24_000_000 else { return nil }
            let options: [CFString: Any] = [kCGImageSourceCreateThumbnailFromImageAlways: true,
                                            kCGImageSourceCreateThumbnailWithTransform: true,
                                            kCGImageSourceShouldCacheImmediately: true,
                                            kCGImageSourceThumbnailMaxPixelSize: 1280]
            guard let pixels = CGImageSourceCreateThumbnailAtIndex(src, 0, options as CFDictionary) else { return nil }
            return UIImage(cgImage: pixels)
        } catch { return nil }
    }
}

/// Resolve only the current publisher URL. Keep layout and ticket actions
/// available during a slow load, with no flash of an unrelated prior image.
private struct PublisherArtwork<Fallback: View>: View {
    let url: URL
    let wide: Bool
    let detail: Bool
    @ViewBuilder let fallback: () -> Fallback
    @State private var finished: URL?
    @State private var image: UIImage?

    var body: some View {
        Group {
            if finished == url, image == nil {
                fallback()
            } else {
                Color.secondary.opacity(0.1)
                    .aspectRatio(wide ? 16.0 / 9.0 : 1, contentMode: .fit)
                    .overlay {
                        if finished == url, let image {
                            Image(uiImage: image).resizable().scaledToFill()
                                .accessibilityLabel("活动主视觉")
                                .accessibilityIdentifier("event-official-artwork")
                                .accessibilityHidden(!detail)
                        }
                    }
                    .clipped()
            }
        }
        .task(id: url) {
            let loaded = await PublisherImages.shared.image(for: url)
            guard !Task.isCancelled else { return }
            image = loaded
            finished = url
        }
    }
}

struct CoverArt: View {
    let event: DropEvent
    var feature = false
    var detail = false
    var allowPreview = true

    var body: some View {
        if let url = event.remotePosterURL {
            PublisherArtwork(url: url, wide: feature, detail: detail) { localCover }
                .clipShape(.rect(cornerRadius: feature ? 14 : 9))
        } else { localCover }
    }

    @ViewBuilder private var localCover: some View {
        if feature && allowPreview && event.canPreviewSlab {
            StudioFace(print: StudioPrint(event: event, record: nil))
                .accessibilityElement(children: .ignore)
                .accessibilityLabel("纪念卡预览")
                .accessibilityIdentifier("event-preview-artwork")
                .accessibilityHidden(!detail)
        } else {
            LetteredCover(event: event, feature: feature, allowPreview: allowPreview)
        }
    }
}

private struct LetteredCover: View {
    let event: DropEvent
    let feature: Bool
    let allowPreview: Bool

    var body: some View {
        Color.clear
            .aspectRatio(feature ? 1.46 : 1, contentMode: .fit)
            .overlay {
                GeometryReader { geometry in
                    let width = geometry.size.width
                    ZStack(alignment: .bottomLeading) {
                        EventArtwork(event: event, localOnly: true, allowPreview: allowPreview)
                            .frame(width: width, height: geometry.size.height)
                            .clipped()
                        LinearGradient(colors: [.clear, .black.opacity(0.08), .black.opacity(0.82)],
                                       startPoint: .top, endPoint: .bottom)
                        VStack(alignment: .leading, spacing: feature ? 6 : 4) {
                            HStack(spacing: 6) {
                                Rectangle().fill(Color(paddockHex: event.accentHex))
                                    .frame(width: feature ? 22 : 12, height: 3)
                                Text(verbatim: (event.isSample ? "SAMPLE · " : "") + event.edition)
                                    .font(.system(size: feature ? 11 : 9, weight: .bold, design: .monospaced))
                                    .tracking(1.3)
                            }
                            Text(verbatim: event.coverTitle)
                                .font(.system(size: width * (feature ? 0.135 : 0.163), weight: .black))
                                .fontWidth(.condensed)
                                .italic().tracking(-width * 0.0035)
                                .lineSpacing(-width * 0.012)
                                .lineLimit(3)
                                .minimumScaleFactor(0.7)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        .foregroundStyle(.white)
                        .padding(feature ? 18 : 12)
                    }
                }
            }
            .clipShape(.rect(cornerRadius: feature ? 14 : 9))
            .accessibilityHidden(true)
    }
}

struct EventArtwork: View {
    let event: DropEvent
    var relief: String?
    var localOnly = false
    var allowPreview = true
    var body: some View {
        if event.isSample {
            Image(event.posterName).resizable().scaledToFill()
        } else if !localOnly, let url = event.remotePosterURL {
            PublisherArtwork(url: url, wide: false, detail: false) { localArtwork }
        } else { localArtwork }
    }

    /// Use the same reviewed art on square directory covers, plan thumbnails
    /// and the mini bar without running the full interactive foil at grid size.
    @ViewBuilder private var localArtwork: some View {
        if allowPreview, event.canPreviewSlab, relief == nil {
            let edition = StudioPrint(event: event, record: nil)
            if let asset = edition.direction.asset.flatMap({ SlabEdition.photograph(for: $0) }) {
                Image(asset).resizable().scaledToFill()
            } else if let car = edition.cut?.mount.vehicle {
                placeholder.overlay {
                    Image(car).resizable().scaledToFit().padding(3)
                }
            } else {
                Image(edition.thumbnailPlate).resizable().scaledToFill()
            }
        } else { placeholder }
    }
    private var placeholder: some View {
        LinearGradient(colors: [event.posterInk, .charcoal, .black], startPoint: .topLeading, endPoint: .bottomTrailing)
            .overlay(alignment: .trailing) {
                if let relief, !relief.isEmpty {
                    GeometryReader { geometry in
                        Text(verbatim: relief)
                            .font(.system(size: geometry.size.width * 0.31, weight: .black, design: .serif))
                            .lineLimit(1).minimumScaleFactor(0.55)
                            .foregroundStyle(event.posterInk.mix(with: .white, by: 0.44))
                            .frame(width: geometry.size.width * 0.66, height: geometry.size.height)
                            .frame(maxWidth: .infinity, alignment: .trailing)
                    }.accessibilityHidden(true)
                }
            }
    }
}
