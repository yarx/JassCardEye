package ch.yarx.jasscardeye

import android.content.Context

// Port of src/app/ios/Sources/RecognitionVariant.swift.

/**
 * The three approaches of the thesis. Only C is pursued: it is what a release bundles and what the app is
 * built around. A and B stay in the code and remain trainable - a build that bundles their models offers
 * them in the settings.
 *
 *   C  one detector per deck, which knows that deck's cards only: boxes and labels in a single pass.
 *   A  one classifier over the whole framing square: a label, no localisation.
 *   B  two stages: a locator finds the card, a classifier reads the rectified crop.
 */
enum class RecognitionVariant(val id: String) {
    C("c"),
    A("a"),
    B("b");

    val displayName: String
        get() = when (this) {
            C -> "C · Detektor"
            A -> "A · Klassifikation"
            B -> "B · Zweistufig"
        }

    /**
     * The model(s) this variant needs in the assets to read [deck], by base name (`JassCardEye-<name>.tflite`).
     * C has one model per deck; A and B read every deck with the same ones.
     */
    fun requiredModels(deck: JassDeck): List<String> = when (this) {
        C -> listOf("c-${deck.id}")
        A -> listOf("a")
        B -> listOf("b1", "b2")
    }

    /** Whether the models in [present] let this variant read at least one deck. */
    fun canRun(present: Set<String>): Boolean = JassDeck.entries.any { present.containsAll(requiredModels(it)) }
}

/**
 * What is actually in the APK. `src/training/export.py --format litert` writes the models into
 * `assets/models/`, so which variants can run is decided at launch from the files present - a variant
 * whose models were never exported simply does not appear in the picker, exactly as on iOS.
 */
class ModelCatalog(private val context: Context) {

    /** Base names of every bundled model, e.g. `["c-french", "c-german"]`. */
    fun bundledModelNames(): Set<String> =
        (context.assets.list(FOLDER) ?: emptyArray())
            .filter { it.startsWith(PREFIX) && it.endsWith(".tflite") }
            .map { it.removePrefix(PREFIX).removeSuffix(".tflite") }
            .toSet()

    /**
     * Variants that can read at least one deck, in the fixed order C, A, B. A deck whose model is missing does
     * not hide the variant: the session says so, rather than running another model.
     */
    fun availableVariants(): List<RecognitionVariant> {
        val present = bundledModelNames()
        return RecognitionVariant.entries.filter { it.canRun(present) }
    }

    /**
     * Builds the recogniser of a variant for a deck, loading its model(s) from the assets. Throws when a model
     * is missing or fails to load, so the caller can show why there is no recognition.
     */
    fun makeRecognizer(variant: RecognitionVariant, deck: JassDeck): CardRecognizer {
        val models = variant.requiredModels(deck)
        return when (variant) {
            RecognitionVariant.C -> load(models[0]) { DetectorRecognizer(it) }
            RecognitionVariant.A -> load(models[0]) { ClassifierRecognizer(it) }
            RecognitionVariant.B -> load(models[0]) { locator -> load(models[1]) { TwoStageRecognizer(locator, it) } }
        }
    }

    /** Loads a model and hands it to [build] - and closes it again if anything after the load fails. */
    private inline fun <T> load(name: String, build: (LiteRtModel) -> T): T {
        val model = LiteRtModel.load(context, name)
        return try { build(model) } catch (error: Throwable) { model.close(); throw error }
    }

    companion object {
        const val FOLDER = "models"
        const val PREFIX = "JassCardEye-"
    }
}
