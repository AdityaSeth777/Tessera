// Draws the DMG window background: an arrow from the app to Applications and the first-launch
// steps for an app that isn't notarized.
//
//   swiftc -O background.swift -o background && ./background <out.png> <scale 1|2>
//
// The window is 640 x 440 points (macapp/dmg/settings.py places the icons to match).
// build_dmg.sh renders 1x and 2x and joins them into one HiDPI TIFF with tiffutil.
import AppKit

let args = CommandLine.arguments
guard args.count == 3, let scale = Double(args[2]), scale >= 1 else {
    FileHandle.standardError.write("usage: background <out.png> <scale>\n".data(using: .utf8)!)
    exit(2)
}
let W = 640.0, H = 440.0
let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(W * scale), pixelsHigh: Int(H * scale),
                           bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                           colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
rep.size = NSSize(width: W, height: H)
NSGraphicsContext.saveGraphicsState()
let ctx = NSGraphicsContext(bitmapImageRep: rep)!.cgContext
// Flip so y grows downward, like Finder's icon positions; a flipped NSGraphicsContext makes
// AppKit text draw upright in it.
ctx.translateBy(x: 0, y: H)
ctx.scaleBy(x: 1, y: -1)
NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: true)

// Background: soft vertical gradient.
NSGradient(starting: NSColor(srgbRed: 0.985, green: 0.985, blue: 0.99, alpha: 1),
           ending: NSColor(srgbRed: 0.93, green: 0.94, blue: 0.955, alpha: 1))!
    .draw(in: NSRect(x: 0, y: 0, width: W, height: H), angle: -90)

// Arrow between the icons (icons are centred at x 170 and 470, y 150).
let arrow = NSBezierPath()
arrow.move(to: NSPoint(x: 262, y: 150))
arrow.line(to: NSPoint(x: 368, y: 150))
arrow.lineWidth = 5
arrow.lineCapStyle = .round
NSColor(srgbRed: 0.04, green: 0.52, blue: 1.0, alpha: 1).setStroke()
arrow.stroke()
let head = NSBezierPath()
head.move(to: NSPoint(x: 352, y: 136))
head.line(to: NSPoint(x: 372, y: 150))
head.line(to: NSPoint(x: 352, y: 164))
head.lineWidth = 5
head.lineCapStyle = .round
head.lineJoinStyle = .round
head.stroke()

func draw(_ text: String, x: Double, y: Double, width: Double, size: Double, weight: NSFont.Weight,
          color: NSColor = NSColor(srgbRed: 0.11, green: 0.11, blue: 0.12, alpha: 1), center: Bool = false) -> Double {
    let para = NSMutableParagraphStyle()
    para.alignment = center ? .center : .left
    para.lineSpacing = 2
    let attrs: [NSAttributedString.Key: Any] = [.font: NSFont.systemFont(ofSize: size, weight: weight),
                                                .foregroundColor: color, .paragraphStyle: para]
    let s = NSAttributedString(string: text, attributes: attrs)
    let bounds = s.boundingRect(with: NSSize(width: width, height: 400), options: [.usesLineFragmentOrigin])
    s.draw(with: NSRect(x: x, y: y, width: width, height: ceil(bounds.height)), options: [.usesLineFragmentOrigin])
    return y + bounds.height
}

_ = draw("Drag Tessera to Applications", x: 0, y: 34, width: W, size: 19, weight: .semibold, center: true)

// Steps panel.
let panel = NSBezierPath(roundedRect: NSRect(x: 36, y: 254, width: W - 72, height: 156), xRadius: 12, yRadius: 12)
NSColor(white: 1, alpha: 0.85).setFill()
panel.fill()
NSColor(white: 0, alpha: 0.08).setStroke()
panel.lineWidth = 1
panel.stroke()

var y = draw("The first time you open Tessera", x: 56, y: 268, width: W - 112, size: 14, weight: .semibold)
let grey = NSColor(srgbRed: 0.24, green: 0.24, blue: 0.26, alpha: 1)
let steps = [
    "Open Tessera from your Applications folder. macOS says it can't check it for malicious software, because Tessera isn't notarized by Apple. Click Done.",
    "Open System Settings › Privacy & Security, scroll down, and click Open Anyway next to \u{201C}Tessera\u{201D}. Confirm with your password.",
    "Tessera opens. You only do this once.",
]
for (i, step) in steps.enumerated() {
    _ = draw("\(i + 1).", x: 58, y: y + 8, width: 20, size: 12.5, weight: .semibold, color: grey)
    y = draw(step, x: 78, y: y + 8, width: W - 136, size: 12.5, weight: .regular, color: grey)
}

NSGraphicsContext.restoreGraphicsState()
guard let png = rep.representation(using: .png, properties: [:]) else { exit(1) }
try png.write(to: URL(fileURLWithPath: args[1]))
