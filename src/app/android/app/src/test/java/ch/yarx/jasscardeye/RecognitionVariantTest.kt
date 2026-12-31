package ch.yarx.jasscardeye

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Which models a session needs, by variant and deck - the same names `src/training/export.py` writes on both platforms. */
class RecognitionVariantTest {

    @Test
    fun theDetectorHasOneModelPerDeck() {
        assertEquals(listOf("c-french"), RecognitionVariant.C.requiredModels(JassDeck.FRENCH))
        assertEquals(listOf("c-german"), RecognitionVariant.C.requiredModels(JassDeck.GERMAN))
        assertEquals(JassDeck.entries.size, JassDeck.entries.map { RecognitionVariant.C.requiredModels(it) }.toSet().size)
    }

    @Test
    fun theOtherVariantsReadEveryDeckWithTheSameModels() {
        for (deck in JassDeck.entries) {
            assertEquals(listOf("a"), RecognitionVariant.A.requiredModels(deck))
            assertEquals(listOf("b1", "b2"), RecognitionVariant.B.requiredModels(deck))
        }
    }

    @Test
    fun aReleaseOffersNoChoiceOfVariant() {
        val bundled = setOf("c-french", "c-german")
        assertEquals(listOf(RecognitionVariant.C), RecognitionVariant.entries.filter { it.canRun(bundled) })
    }

    @Test
    fun aMissingDeckDoesNotHideTheVariantAndAMissingStageDoes() {
        assertTrue(RecognitionVariant.C.canRun(setOf("c-german")))
        assertFalse(RecognitionVariant.C.canRun(setOf("c")))
        assertFalse(RecognitionVariant.B.canRun(setOf("b1")))
    }
}
