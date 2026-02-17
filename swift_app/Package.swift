// swift-tools-version: 5.10
import PackageDescription

let package = Package(
    name: "DevDrive",
    platforms: [.macOS(.v14)],
    targets: [
        .executableTarget(
            name: "DevDrive",
            path: "Sources/DevDrive",
            resources: [
                .process("Assets.xcassets")
            ]
        )
    ]
)
