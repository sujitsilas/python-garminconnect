// Build a native icon set with the dashboard's pulse mark.
import AppKit

let target = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
for base in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let side = base * scale
        let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: side, pixelsHigh: side,
            bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
            colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
        NSGraphicsContext.saveGraphicsState()
        let context = NSGraphicsContext(bitmapImageRep: rep)!
        NSGraphicsContext.current = context
        context.cgContext.scaleBy(x: CGFloat(side) / 100, y: CGFloat(side) / 100)
        let frame = NSBezierPath(roundedRect: NSRect(x: 6, y: 6, width: 88, height: 88), xRadius: 21, yRadius: 21)
        let gradient = NSGradient(starting: NSColor(srgbRed: 0.08, green: 0.22, blue: 0.23, alpha: 1),
                                  ending: NSColor(srgbRed: 0.025, green: 0.095, blue: 0.14, alpha: 1))!
        gradient.draw(in: frame, angle: -90)
        let pulse = NSBezierPath()
        pulse.move(to: NSPoint(x: 19, y: 45))
        for (x,y) in [(31,45),(42,71),(55,30),(66,54),(75,54)] {
            pulse.line(to: NSPoint(x: x, y: y))
        }
        pulse.lineJoinStyle = .round
        pulse.lineCapStyle = .round
        pulse.lineWidth = 7
        NSColor(srgbRed: 0.48, green: 0.96, blue: 0.82, alpha: 1).setStroke()
        pulse.stroke()
        NSColor.white.setFill()
        NSBezierPath(ovalIn: NSRect(x: 71, y: 48.5, width: 11, height: 11)).fill()
        NSGraphicsContext.restoreGraphicsState()
        let suffix = scale == 2 ? "@2x" : ""
        let file = "icon_\(base)x\(base)\(suffix).png"
        try rep.representation(using: .png, properties: [:])!.write(to: target.appendingPathComponent(file))
    }
}
