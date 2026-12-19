// swift-tools-version: 5.10
import PackageDescription

// Run the app's actual reader and persistence code on macOS without booting a simulator.
let package = Package(
    name: "PaddockReader",
    platforms: [.macOS(.v14)],
    targets: [
        .target(name: "PaddockReader", path: "Paddock",
                exclude: ["App", "UI", "Fonts", "Info.plist", "PushTrial.entitlements", "Assets.xcassets", "en.lproj", "zh-Hans.lproj", "zh-Hant.lproj"], sources: ["Domain", "Data"],
                resources: [.copy("Resources/WorldCities.sqlite")]),
        .testTarget(name: "PaddockReaderTests", dependencies: ["PaddockReader"], path: "tests/PaddockReaderTests")
    ]
)
