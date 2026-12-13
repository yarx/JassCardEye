import Accelerate
import CoreGraphics
import CoreVideo

final class ColorCorrector: @unchecked Sendable {
    private var pool: CVPixelBufferPool?
    private var poolSide = 0
    private let alphaTable = ColorCorrection.lookupTable(gain: 1)

    struct Square {
        let left: Int
        let top: Int
        let side: Int
    }

    static func square(of buffer: CVPixelBuffer, region: CGRect) -> Square? {
        guard CVPixelBufferGetPixelFormatType(buffer) == kCVPixelFormatType_32BGRA else { return nil }
        let width = CVPixelBufferGetWidth(buffer), height = CVPixelBufferGetHeight(buffer)
        let crop = FrameGeometry.crop(region, in: CGRect(x: 0, y: 0, width: width, height: height))
        let side = Int(min(crop.width, crop.height))
        let left = Int(crop.minX), top = height - Int(crop.maxY)
        guard side >= ColorCorrection.grid, left >= 0, top >= 0, left + side <= width, top + side <= height else {
            return nil
        }
        return Square(left: left, top: top, side: side)
    }

    static func samples(of buffer: CVPixelBuffer, square: Square) -> [UInt8] {
        CVPixelBufferLockBaseAddress(buffer, .readOnly)
        defer { CVPixelBufferUnlockBaseAddress(buffer, .readOnly) }
        guard let base = CVPixelBufferGetBaseAddress(buffer) else { return [] }
        let bytesPerRow = CVPixelBufferGetBytesPerRow(buffer)
        let pixels = base.assumingMemoryBound(to: UInt8.self)
        let positions = ColorCorrection.samplePositions(side: square.side)
        var samples = [UInt8]()
        samples.reserveCapacity(positions.count * positions.count * 3)
        for row in positions {
            let rowStart = (square.top + row) * bytesPerRow
            for column in positions {
                let pixel = rowStart + (square.left + column) * 4
                samples.append(pixels[pixel + 2])
                samples.append(pixels[pixel + 1])
                samples.append(pixels[pixel])
            }
        }
        return samples
    }

    func corrected(_ buffer: CVPixelBuffer, square: Square, gains: ColorGains) -> CVPixelBuffer? {
        guard let target = pooledBuffer(side: square.side) else { return nil }
        let redTable = ColorCorrection.lookupTable(gain: gains.red)
        let greenTable = ColorCorrection.lookupTable(gain: gains.green)
        let blueTable = ColorCorrection.lookupTable(gain: gains.blue)
        CVPixelBufferLockBaseAddress(buffer, .readOnly)
        CVPixelBufferLockBaseAddress(target, [])
        defer {
            CVPixelBufferUnlockBaseAddress(target, [])
            CVPixelBufferUnlockBaseAddress(buffer, .readOnly)
        }
        guard let sourceBase = CVPixelBufferGetBaseAddress(buffer),
              let targetBase = CVPixelBufferGetBaseAddress(target) else { return nil }
        let sourceRow = CVPixelBufferGetBytesPerRow(buffer)
        var source = vImage_Buffer(data: sourceBase + square.top * sourceRow + square.left * 4,
                                   height: vImagePixelCount(square.side), width: vImagePixelCount(square.side),
                                   rowBytes: sourceRow)
        var destination = vImage_Buffer(data: targetBase, height: vImagePixelCount(square.side),
                                        width: vImagePixelCount(square.side),
                                        rowBytes: CVPixelBufferGetBytesPerRow(target))
        let status = vImageTableLookUp_ARGB8888(&source, &destination, blueTable, greenTable, redTable, alphaTable,
                                                vImage_Flags(kvImageNoFlags))
        return status == kvImageNoError ? target : nil
    }

    private func pooledBuffer(side: Int) -> CVPixelBuffer? {
        if pool == nil || poolSide != side {
            let attributes: [String: Any] = [
                kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
                kCVPixelBufferWidthKey as String: side,
                kCVPixelBufferHeightKey as String: side,
                kCVPixelBufferIOSurfacePropertiesKey as String: [String: Any](),
                kCVPixelBufferMetalCompatibilityKey as String: true,
            ]
            var created: CVPixelBufferPool?
            CVPixelBufferPoolCreate(nil, nil, attributes as CFDictionary, &created)
            pool = created
            poolSide = side
        }
        guard let pool else { return nil }
        var buffer: CVPixelBuffer?
        guard CVPixelBufferPoolCreatePixelBuffer(nil, pool, &buffer) == kCVReturnSuccess else { return nil }
        return buffer
    }
}
