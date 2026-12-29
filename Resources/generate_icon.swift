import CoreGraphics
import Foundation
import ImageIO
import UniformTypeIdentifiers

let outIcns = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "AppIcon.icns"

func renderPNG(size: Int) -> Data {
    let s = CGFloat(size)
    let cs = CGColorSpaceCreateDeviceRGB()
    let cg = CGContext(
        data: nil,
        width: size,
        height: size,
        bitsPerComponent: 8,
        bytesPerRow: 0,
        space: cs,
        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
    )!

    // Background rounded squircle
    let inset = s * 0.08
    let rect = CGRect(x: inset, y: inset, width: s - inset * 2, height: s - inset * 2)
    let path = CGPath(roundedRect: rect, cornerWidth: s * 0.22, cornerHeight: s * 0.22, transform: nil)
    cg.saveGState()
    cg.addPath(path)
    cg.clip()

    let c1 = CGColor(colorSpace: cs, components: [0.06, 0.36, 0.88, 1.0])!
    let c2 = CGColor(colorSpace: cs, components: [0.04, 0.68, 0.82, 1.0])!
    let grad = CGGradient(colorsSpace: cs, colors: [c1, c2] as CFArray, locations: [0.0, 1.0])!
    cg.drawLinearGradient(grad, start: CGPoint(x: 0, y: s), end: CGPoint(x: s, y: 0), options: [])

    // Subtle highlight border
    cg.setStrokeColor(CGColor(colorSpace: cs, components: [1.0, 1.0, 1.0, 0.22])!)
    cg.setLineWidth(max(1, s * 0.025))
    cg.addPath(path)
    cg.strokePath()

    // Wi-Fi arcs
    let cx = s * 0.5
    let cy = s * 0.34
    let white = CGColor(colorSpace: cs, components: [1.0, 1.0, 1.0, 1.0])!
    cg.setStrokeColor(white)
    cg.setLineCap(.round)
    for r in [s * 0.16, s * 0.27, s * 0.38] {
        cg.setLineWidth(max(1.5, s * 0.058))
        cg.addArc(center: CGPoint(x: cx, y: cy), radius: r, startAngle: CGFloat.pi * 0.22, endAngle: CGFloat.pi * 0.78, clockwise: false)
        cg.strokePath()
    }

    // Center dot
    let dotR = max(1.5, s * 0.055)
    cg.setFillColor(white)
    cg.fillEllipse(in: CGRect(x: cx - dotR, y: cy - dotR, width: dotR * 2, height: dotR * 2))

    // Green verified badge
    let badgeR = s * 0.13
    let bx = s * 0.74
    let by = s * 0.24
    cg.setFillColor(CGColor(colorSpace: cs, components: [0.12, 0.78, 0.42, 1.0])!)
    cg.fillEllipse(in: CGRect(x: bx - badgeR, y: by - badgeR, width: badgeR * 2, height: badgeR * 2))
    cg.setStrokeColor(white)
    cg.setLineWidth(max(1.2, s * 0.036))
    cg.move(to: CGPoint(x: bx - badgeR * 0.45, y: by))
    cg.addLine(to: CGPoint(x: bx - badgeR * 0.10, y: by - badgeR * 0.35))
    cg.addLine(to: CGPoint(x: bx + badgeR * 0.50, y: by + badgeR * 0.35))
    cg.strokePath()
    cg.restoreGState()

    let img = cg.makeImage()!
    let mutData = NSMutableData()
    let dest = CGImageDestinationCreateWithData(mutData as CFMutableData, UTType.png.identifier as CFString, 1, nil)!
    CGImageDestinationAddImage(dest, img, nil)
    CGImageDestinationFinalize(dest)
    return mutData as Data
}

// Build valid Apple ICNS container directly with PNG chunks
let entries: [(String, Int)] = [
    ("icp5", 32),
    ("icp6", 64),
    ("ic07", 128),
    ("ic08", 256),
    ("ic09", 512),
    ("ic10", 1024),
    ("ic11", 32),
    ("ic12", 64),
    ("ic13", 256),
    ("ic14", 512)
]

var chunks = Data()
for (tag, sz) in entries {
    let png = renderPNG(size: sz)
    chunks.append(contentsOf: tag.utf8)
    var chunkLen = UInt32(8 + png.count).bigEndian
    chunks.append(Data(bytes: &chunkLen, count: 4))
    chunks.append(png)
}

var icns = Data()
icns.append(contentsOf: "icns".utf8)
var totalLen = UInt32(8 + chunks.count).bigEndian
icns.append(Data(bytes: &totalLen, count: 4))
icns.append(chunks)

try icns.write(to: URL(fileURLWithPath: outIcns))
print("Generated AppIcon.icns (\(icns.count) bytes) at \(outIcns)")
