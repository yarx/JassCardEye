import Foundation

@main
enum ColorCorrectionCheck {

    static var failures = 0
    static let tolerance = 1e-9

    static func check(_ ok: Bool, _ what: @autoclosure () -> String) {
        if !ok { print("FAIL: \(what())"); failures += 1 }
    }

    static func triple(_ words: ArraySlice<String>) -> [Double]? {
        words.first == "none" ? nil : words.map { Double($0)! }
    }

    static func close(_ a: [Double]?, _ b: [Double]?) -> Bool {
        guard let a, let b else { return a == nil && b == nil }
        return zip(a, b).allSatisfy { abs($0 - $1) <= tolerance }
    }

    static func main() {
        let path = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "src/tools/color_correction_cases.txt"
        guard let text = try? String(contentsOfFile: path, encoding: .utf8) else {
            print("FAIL: cannot read \(path)")
            exit(1)
        }
        var cases = 0
        for line in text.split(separator: "\n") where !line.isEmpty {
            let words = line.split(separator: " ").map(String.init)
            cases += 1
            switch words[0] {
            case "positions":
                let expected = words[2...].map { Int($0)! }
                check(ColorCorrection.samplePositions(side: Int(words[1])!) == expected, "positions \(words[1])")
            case "table":
                let expected = words[2...].map { UInt8($0)! }
                check(ColorCorrection.lookupTable(gain: Double(words[1])!) == expected, "table \(words[1])")
            case "step":
                let before = triple(words[2..<5])!
                guard let samples = Data(base64Encoded: words[6]) else {
                    check(false, "step \(words[1]): samples are not base64")
                    continue
                }
                var correction = ColorCorrection(gains: ColorGains(red: before[0], green: before[1], blue: before[2]),
                                                 framesUntilSmoothing: Int(words[5])!)
                let white = correction.observe([UInt8](samples)).map { [$0.red, $0.green, $0.blue] }
                let gains = [correction.gains.red, correction.gains.green, correction.gains.blue]
                check(close(white, triple(words[7..<10])), "step \(words[1]): white \(String(describing: white))")
                check(close(gains, triple(words[10..<13])), "step \(words[1]): gains \(gains)")
                check(correction.framesUntilSmoothing == Int(words[13])!,
                      "step \(words[1]): \(correction.framesUntilSmoothing) frames until smoothing")
            default:
                check(false, "unknown case \(words[0])")
            }
        }
        print("\(cases) cases, \(failures) failures")
        exit(failures == 0 && cases > 0 ? 0 : 1)
    }
}
