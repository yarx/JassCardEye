package ch.yarx.jasscardeye

import java.io.File
import java.util.Base64
import kotlin.math.abs
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ColorCorrectionTest {

    private val cases: List<List<String>> by lazy {
        val file = generateSequence(File("").absoluteFile) { it.parentFile }
            .map { File(it, "src/tools/color_correction_cases.txt") }
            .first { it.exists() }
        file.readLines().filter { it.isNotBlank() }.map { it.split(" ") }
    }

    private fun triple(words: List<String>): List<Double>? = if (words[0] == "none") null else words.map { it.toDouble() }

    private fun assertClose(expected: List<Double>?, actual: List<Double>?, what: String) {
        if (expected == null || actual == null) {
            assertEquals(what, expected, actual)
            return
        }
        expected.zip(actual).forEach { (e, a) -> assertTrue("$what: expected $expected, got $actual", abs(e - a) <= TOLERANCE) }
    }

    @Test
    fun theCaseFileHasEveryKindOfCase() {
        assertTrue(cases.any { it[0] == "positions" })
        assertTrue(cases.any { it[0] == "step" })
    }

    @Test
    fun samplePositionsAgreeWithTheReference() {
        for (words in cases.filter { it[0] == "positions" }) {
            val expected = words.drop(2).map { it.toInt() }.toIntArray()
            assertArrayEquals("positions ${words[1]}", expected, ColorCorrection.samplePositions(words[1].toInt()))
        }
    }

    @Test
    fun whiteGainsAndWindowAgreeWithTheReference() {
        for (words in cases.filter { it[0] == "step" }) {
            val before = triple(words.subList(2, 5))!!
            val samples = Base64.getDecoder().decode(words[6]).map { it.toInt() and 0xFF }.toIntArray()
            val correction = ColorCorrection(ColorGains(before[0], before[1], before[2]), words[5].toInt())
            val white = correction.observe(samples)?.let { listOf(it.red, it.green, it.blue) }
            val gains = with(correction.gains) { listOf(red, green, blue) }
            assertClose(triple(words.subList(7, 10)), white, "step ${words[1]}: white")
            assertClose(triple(words.subList(10, 13)), gains, "step ${words[1]}: gains")
            assertEquals("step ${words[1]}: frames until smoothing", words[13].toInt(), correction.framesUntilSmoothing)
        }
    }

    @Test
    fun theMatrixScalesEachChannelByItsGainAndKeepsAlpha() {
        val matrix = ColorCorrection.matrix(ColorGains(0.9, 1.0, 1.1))
        assertArrayEquals(
            floatArrayOf(0.9f, 0f, 0f, 0f, 0f, 0f, 1f, 0f, 0f, 0f, 0f, 0f, 1.1f, 0f, 0f, 0f, 0f, 0f, 1f, 0f),
            matrix, 0f,
        )
    }

    @Test
    fun resetStartsANewEstimate() {
        val correction = ColorCorrection(ColorGains(0.9, 1.0, 1.1), 0)
        correction.reset()
        assertEquals(ColorGains.IDENTITY, correction.gains)
        assertEquals(ColorCorrection.RESTART_FRAMES, correction.framesUntilSmoothing)
    }

    @Test
    fun aChangedLightKeepsTheGainsAndOpensTheWindow() {
        val correction = ColorCorrection(ColorGains(0.9, 1.0, 1.1), 0)
        correction.lightChanged()
        assertEquals(ColorGains(0.9, 1.0, 1.1), correction.gains)
        assertEquals(ColorCorrection.RESTART_FRAMES, correction.framesUntilSmoothing)
    }

    companion object {
        private const val TOLERANCE = 1e-9
    }
}
