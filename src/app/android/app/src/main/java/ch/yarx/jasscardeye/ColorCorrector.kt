package ch.yarx.jasscardeye

import android.graphics.Bitmap
import android.graphics.ColorMatrixColorFilter

class ColorCorrector {
    private var row = IntArray(0)

    fun samples(square: Bitmap): IntArray {
        val side = minOf(square.width, square.height)
        val positions = ColorCorrection.samplePositions(side)
        if (row.size < square.width) row = IntArray(square.width)
        val samples = IntArray(positions.size * positions.size * 3)
        var index = 0
        for (y in positions) {
            square.getPixels(row, 0, square.width, 0, y, square.width, 1)
            for (x in positions) {
                val pixel = row[x]
                samples[index] = (pixel shr 16) and 0xFF
                samples[index + 1] = (pixel shr 8) and 0xFF
                samples[index + 2] = pixel and 0xFF
                index += 3
            }
        }
        return samples
    }

    fun filter(gains: ColorGains): ColorMatrixColorFilter = ColorMatrixColorFilter(ColorCorrection.matrix(gains))
}
