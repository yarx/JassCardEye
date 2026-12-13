package ch.yarx.jasscardeye

import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min

data class ColorGains(val red: Double, val green: Double, val blue: Double) {
    companion object {
        val IDENTITY = ColorGains(1.0, 1.0, 1.0)
    }
}

data class ColorWhite(val red: Double, val green: Double, val blue: Double)

class ColorCorrection(gains: ColorGains = ColorGains.IDENTITY, framesUntilSmoothing: Int = RESTART_FRAMES) {
    var gains: ColorGains = gains
        private set
    var framesUntilSmoothing: Int = framesUntilSmoothing
        private set

    fun reset() {
        gains = ColorGains.IDENTITY
        framesUntilSmoothing = RESTART_FRAMES
    }

    fun lightChanged() {
        framesUntilSmoothing = RESTART_FRAMES
    }

    fun observe(samples: IntArray): ColorWhite? {
        val white = white(samples) ?: return null
        val target = gainsTowards(white)
        if (framesUntilSmoothing > 0) {
            gains = target
            framesUntilSmoothing -= 1
        } else {
            gains = ColorGains(
                gains.red + SMOOTHING * (target.red - gains.red),
                gains.green + SMOOTHING * (target.green - gains.green),
                gains.blue + SMOOTHING * (target.blue - gains.blue),
            )
        }
        return white
    }

    companion object {
        const val GRID = 64
        const val CLIPPED = 250
        const val DARK = 64
        const val CHROMA = 0.3
        const val BRIGHTEST = 0.1
        const val MINIMUM_CANDIDATES = 0.01
        const val GAIN_MINIMUM = 0.67
        const val GAIN_MAXIMUM = 1.5
        const val SMOOTHING = 0.1
        const val RESTART_FRAMES = 15

        fun samplePositions(side: Int): IntArray = IntArray(GRID) { ((2 * it + 1) * side) / (2 * GRID) }

        fun white(samples: IntArray): ColorWhite? {
            val count = samples.size / 3
            val candidates = IntArray(samples.size)
            var found = 0
            for (index in 0 until count) {
                val red = samples[3 * index]
                val green = samples[3 * index + 1]
                val blue = samples[3 * index + 2]
                val high = max(red, max(green, blue))
                val low = min(red, min(green, blue))
                if (high < CLIPPED && high >= DARK && (high - low).toDouble() <= CHROMA * high) {
                    candidates[3 * found] = red
                    candidates[3 * found + 1] = green
                    candidates[3 * found + 2] = blue
                    found += 1
                }
            }
            if (found < max(1, ceil(MINIMUM_CANDIDATES * count).toInt())) return null
            val keys = IntArray(found) { candidates[3 * it] + candidates[3 * it + 1] + candidates[3 * it + 2] }
            keys.sortDescending()
            val threshold = keys[max(1, floor(BRIGHTEST * found).toInt()) - 1]
            var red = 0.0
            var green = 0.0
            var blue = 0.0
            var chosen = 0
            for (index in 0 until found) {
                val r = candidates[3 * index]
                val g = candidates[3 * index + 1]
                val b = candidates[3 * index + 2]
                if (r + g + b >= threshold) {
                    red += r
                    green += g
                    blue += b
                    chosen += 1
                }
            }
            return ColorWhite(red / chosen, green / chosen, blue / chosen)
        }

        fun gainsTowards(white: ColorWhite): ColorGains {
            val mean = (white.red + white.green + white.blue) / 3
            fun limited(gain: Double) = min(GAIN_MAXIMUM, max(GAIN_MINIMUM, gain))
            return ColorGains(limited(mean / white.red), limited(mean / white.green), limited(mean / white.blue))
        }

        fun matrix(gains: ColorGains): FloatArray = floatArrayOf(
            gains.red.toFloat(), 0f, 0f, 0f, 0f,
            0f, gains.green.toFloat(), 0f, 0f, 0f,
            0f, 0f, gains.blue.toFloat(), 0f, 0f,
            0f, 0f, 0f, 1f, 0f,
        )
    }
}
