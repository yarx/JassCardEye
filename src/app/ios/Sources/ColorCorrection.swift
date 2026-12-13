import Foundation

struct ColorGains: Equatable, Sendable {
    var red: Double
    var green: Double
    var blue: Double

    static let identity = ColorGains(red: 1, green: 1, blue: 1)
}

struct ColorWhite: Equatable, Sendable {
    var red: Double
    var green: Double
    var blue: Double
}

struct ColorCorrection: Sendable {
    static let grid = 64
    static let clipped = 250
    static let dark = 64
    static let chroma = 0.3
    static let brightest = 0.1
    static let minimumCandidates = 0.01
    static let gainMinimum = 0.67
    static let gainMaximum = 1.5
    static let smoothing = 0.1
    static let restartFrames = 15

    private(set) var gains: ColorGains
    private(set) var framesUntilSmoothing: Int

    init(gains: ColorGains = .identity, framesUntilSmoothing: Int = restartFrames) {
        self.gains = gains
        self.framesUntilSmoothing = framesUntilSmoothing
    }

    mutating func reset() {
        self = ColorCorrection()
    }

    mutating func lightChanged() {
        framesUntilSmoothing = Self.restartFrames
    }

    @discardableResult
    mutating func observe(_ samples: [UInt8]) -> ColorWhite? {
        guard let white = Self.white(of: samples) else { return nil }
        let target = Self.gains(towards: white)
        if framesUntilSmoothing > 0 {
            gains = target
            framesUntilSmoothing -= 1
        } else {
            gains = ColorGains(red: gains.red + Self.smoothing * (target.red - gains.red),
                               green: gains.green + Self.smoothing * (target.green - gains.green),
                               blue: gains.blue + Self.smoothing * (target.blue - gains.blue))
        }
        return white
    }

    static func samplePositions(side: Int) -> [Int] {
        (0..<grid).map { ((2 * $0 + 1) * side) / (2 * grid) }
    }

    static func white(of samples: [UInt8]) -> ColorWhite? {
        let count = samples.count / 3
        var candidates: [(red: Int, green: Int, blue: Int)] = []
        candidates.reserveCapacity(count)
        for index in 0..<count {
            let red = Int(samples[3 * index]), green = Int(samples[3 * index + 1]), blue = Int(samples[3 * index + 2])
            let high = max(red, green, blue), low = min(red, green, blue)
            if high < clipped && high >= dark && Double(high - low) <= chroma * Double(high) {
                candidates.append((red, green, blue))
            }
        }
        guard candidates.count >= max(1, Int((minimumCandidates * Double(count)).rounded(.up))) else { return nil }
        let keys = candidates.map { $0.red + $0.green + $0.blue }.sorted(by: >)
        let threshold = keys[max(1, Int((brightest * Double(candidates.count)).rounded(.down))) - 1]
        var red = 0.0, green = 0.0, blue = 0.0
        var chosen = 0
        for candidate in candidates where candidate.red + candidate.green + candidate.blue >= threshold {
            red += Double(candidate.red)
            green += Double(candidate.green)
            blue += Double(candidate.blue)
            chosen += 1
        }
        return ColorWhite(red: red / Double(chosen), green: green / Double(chosen), blue: blue / Double(chosen))
    }

    static func gains(towards white: ColorWhite) -> ColorGains {
        let mean = (white.red + white.green + white.blue) / 3
        func limited(_ gain: Double) -> Double { min(gainMaximum, max(gainMinimum, gain)) }
        return ColorGains(red: limited(mean / white.red), green: limited(mean / white.green),
                          blue: limited(mean / white.blue))
    }

    static func lookupTable(gain: Double) -> [UInt8] {
        (0..<256).map { UInt8(min(255, (Double($0) * gain + 0.5).rounded(.down))) }
    }
}
