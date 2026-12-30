// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "ReefCore",
    platforms: [.iOS(.v17), .macOS(.v14)],
    products: [.library(name: "ReefCore", targets: ["ReefCore"])],
    targets: [
        .target(name: "ReefCore"),
        .testTarget(name: "ReefCoreTests", dependencies: ["ReefCore"])
    ]
)
