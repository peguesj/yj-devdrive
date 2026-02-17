import Foundation
import CoreGraphics
import AppKit

enum AppIconGenerator {
    static let sizes: [Int] = [16, 32, 128, 256, 512, 1024]

    static func generateAll(outputDir: String) {
        let fm = FileManager.default
        try? fm.createDirectory(atPath: outputDir, withIntermediateDirectories: true)

        for size in sizes {
            if let image = generateIcon(size: size, monochrome: false) {
                let path = "\(outputDir)/icon_\(size)x\(size).png"
                savePNG(image: image, to: path)
            }
            // @2x variants for smaller sizes
            if size <= 512 {
                if let image = generateIcon(size: size * 2, monochrome: false) {
                    let path = "\(outputDir)/icon_\(size)x\(size)@2x.png"
                    savePNG(image: image, to: path)
                }
            }
        }

        // Monochrome template for NSStatusItem
        if let mono = generateIcon(size: 22, monochrome: true) {
            let path = "\(outputDir)/menubar_template.png"
            savePNG(image: mono, to: path)
        }
        if let mono2x = generateIcon(size: 44, monochrome: true) {
            let path = "\(outputDir)/menubar_template@2x.png"
            savePNG(image: mono2x, to: path)
        }
    }

    static func generateIcon(size: Int, monochrome: Bool) -> CGImage? {
        let s = CGFloat(size)
        let colorSpace = CGColorSpaceCreateDeviceRGB()
        guard let ctx = CGContext(
            data: nil, width: size, height: size,
            bitsPerComponent: 8, bytesPerRow: 0,
            space: colorSpace,
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
        ) else { return nil }

        // Rounded rectangle (squircle approximation)
        let inset: CGFloat = s * 0.05
        let rect = CGRect(x: inset, y: inset, width: s - inset * 2, height: s - inset * 2)
        let radius = s * 0.2237 // Apple squircle radius ratio
        let path = CGPath(roundedRect: rect, cornerWidth: radius, cornerHeight: radius, transform: nil)

        ctx.addPath(path)
        ctx.clip()

        if monochrome {
            ctx.setFillColor(CGColor(gray: 0, alpha: 1))
            ctx.fill(CGRect(x: 0, y: 0, width: s, height: s))
        } else {
            // Gradient: deep blue (#1a1a2e) to teal (#16a085)
            let colors = [
                CGColor(red: 0x16 / 255.0, green: 0xa0 / 255.0, blue: 0x85 / 255.0, alpha: 1),
                CGColor(red: 0x1a / 255.0, green: 0x1a / 255.0, blue: 0x2e / 255.0, alpha: 1)
            ] as CFArray
            if let gradient = CGGradient(colorsSpace: colorSpace, colors: colors, locations: [0, 1]) {
                ctx.drawLinearGradient(
                    gradient,
                    start: CGPoint(x: s / 2, y: 0),
                    end: CGPoint(x: s / 2, y: s),
                    options: []
                )
            }
        }

        // Draw SF Symbol centered
        let symbolSize = s * 0.5
        let symbolName = monochrome ? "externaldrive.fill" : "externaldrive.fill.badge.arrow.up"
        if let symbolImage = NSImage(systemSymbolName: symbolName, accessibilityDescription: nil) {
            let config = NSImage.SymbolConfiguration(pointSize: symbolSize, weight: .medium)
            let configured = symbolImage.withSymbolConfiguration(config) ?? symbolImage
            let rep = configured.representations.first
            let symbolW = rep?.pixelsWide ?? Int(symbolSize)
            let symbolH = rep?.pixelsHigh ?? Int(symbolSize)
            let drawRect = NSRect(
                x: (s - CGFloat(symbolW)) / 2,
                y: (s - CGFloat(symbolH)) / 2,
                width: CGFloat(symbolW),
                height: CGFloat(symbolH)
            )

            // Render NSImage into CGContext
            NSGraphicsContext.saveGraphicsState()
            let nsCtx = NSGraphicsContext(cgContext: ctx, flipped: false)
            NSGraphicsContext.current = nsCtx
            let tintColor: NSColor = monochrome ? .white : .white
            let tinted = configured.copy() as! NSImage
            tinted.lockFocus()
            tintColor.set()
            NSRect(origin: .zero, size: tinted.size).fill(using: .sourceAtop)
            tinted.unlockFocus()
            tinted.draw(in: drawRect, from: .zero, operation: .sourceOver, fraction: 1.0)
            NSGraphicsContext.restoreGraphicsState()
        }

        return ctx.makeImage()
    }

    static func savePNG(image: CGImage, to path: String) {
        let url = URL(fileURLWithPath: path)
        guard let dest = CGImageDestinationCreateWithURL(url as CFURL, "public.png" as CFString, 1, nil) else { return }
        CGImageDestinationAddImage(dest, image, nil)
        CGImageDestinationFinalize(dest)
    }
}
