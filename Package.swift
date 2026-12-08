// swift-tools-version: 5.9
import PackageDescription
let package = Package(
    name: "ZhiliaoDesktopCoreVerification",
    platforms: [.macOS(.v14), .iOS(.v17)],
    targets: [
        .target(name: "ZhiliaoMobile", path: "Sources/Core"),
        .testTarget(name: "ZhiliaoMobileTests", dependencies: ["ZhiliaoMobile"], path: "Tests")
    ]
)
