package ch.yarx.jasscardeye

import androidx.annotation.StringRes
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.withInfiniteAnimationFrameMillis
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Cancel
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.State
import androidx.compose.runtime.produceState
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.MotionDurationScale
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Paint
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.graphics.painter.Painter
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.withSaveLayer
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextMeasurer
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.flow.collectLatest
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.min
import kotlin.math.sin

// Port of src/app/ios/Sources/GuideView.swift.

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun GuideSheet(deck: JassDeck, onDismiss: () -> Unit) {
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = Color.Black,
    ) {
        SheetHeader(stringResource(R.string.guide_title), onDismiss)
        Column(
            Modifier
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp, vertical = 12.dp)
                .navigationBarsPadding(),
            verticalArrangement = Arrangement.spacedBy(24.dp),
        ) {
            val cards = GuideScene.cards.map { DrawnCard(it.rank, it.suit(deck)?.let { suit -> painterResource(suitDrawable(suit)) }) }
            Row(Modifier.clearAndSetSemantics { }, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                GuideExample(GuideVerdict.GOOD, Modifier.weight(1f)) { StackedPicture(cards, it) }
                GuideExample(GuideVerdict.BAD, Modifier.weight(1f)) { ScatteredPicture(cards, it) }
            }
            Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
                GuideRule(R.string.guide_stack_title, R.string.guide_stack_text)
                GuideRule(R.string.guide_beside_title, R.string.guide_beside_text)
                GuideRule(R.string.guide_frame_title, R.string.guide_frame_text)
            }
        }
    }
}

@Composable
private fun GuideRule(@StringRes title: Int, @StringRes text: Int) {
    Column(Modifier.semantics(mergeDescendants = true) { }, verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Text(stringResource(title), style = JassType.callout.copy(fontWeight = FontWeight.SemiBold), color = Color.White)
        Text(stringResource(text), style = JassType.callout, color = JassColors.Secondary)
    }
}

private enum class GuideVerdict(@StringRes val title: Int, val symbol: ImageVector, val color: Color) {
    GOOD(R.string.guide_good, Icons.Filled.CheckCircle, JassColors.Green),
    BAD(R.string.guide_bad, Icons.Filled.Cancel, JassColors.Red),
}

@Composable
private fun GuideExample(verdict: GuideVerdict, modifier: Modifier, picture: @Composable (Modifier) -> Unit) {
    Column(modifier, horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Icon(verdict.symbol, contentDescription = null, tint = verdict.color, modifier = Modifier.size(20.dp))
            Text(stringResource(verdict.title), style = JassType.headline, color = verdict.color, maxLines = 1)
        }
        picture(Modifier.fillMaxWidth().aspectRatio(GuideScene.size.width / GuideScene.size.height))
    }
}

@Composable
private fun StackedPicture(cards: List<DrawnCard>, modifier: Modifier) {
    val textMeasurer = rememberTextMeasurer()
    val phase = guidePhase()
    Canvas(modifier) {
        drawPhone(outline = JassColors.Green) {
            drawFaded(GuideScene.screen, GuideScene.pileOpacity(phase.value)) {
                GuideScene.stacked.forEachIndexed { index, placement ->
                    val landing = GuideScene.landing(index, phase.value)
                    if (landing > 0f) drawCard(cards[index], placement, landing, textMeasurer)
                }
                GuideScene.framedCard(phase.value)?.let { framed ->
                    val bounds = GuideScene.stacked[framed].bounds
                    drawRoundRect(JassColors.Green, bounds.topLeft, bounds.size, CornerRadius(4f), Stroke(3f))
                }
                val counted = GuideScene.countedCards(phase.value)
                if (counted > 0) drawCounter(counted, textMeasurer)
            }
        }
    }
}

@Composable
private fun ScatteredPicture(cards: List<DrawnCard>, modifier: Modifier) {
    val textMeasurer = rememberTextMeasurer()
    Canvas(modifier) {
        drawPhone(outline = JassColors.Red) {
            cards.zip(GuideScene.scattered).forEach { (card, placement) ->
                drawCard(card, placement, landing = 1f, textMeasurer)
            }
        }
    }
}

@Composable
private fun guidePhase(): State<Float> = produceState(0f) {
    val systemAnimations = coroutineContext[MotionDurationScale]
    snapshotFlow { systemAnimations?.scaleFactor != 0f }.collectLatest { animationsEnabled ->
        if (animationsEnabled) {
            val start = withInfiniteAnimationFrameMillis { it }
            while (true) {
                withInfiniteAnimationFrameMillis { value = GuideScene.phase(it - start) }
            }
        } else {
            value = GuideScene.FINISHED_PHASE
        }
    }
}

private class DrawnCard(val rank: String, val mark: Painter?)

private class GuideCard(private val role: String, val rank: String) {
    fun suit(deck: JassDeck): JassSuit? = JassSuit.playing(role, deck)
}

private class CardPlacement(val x: Float, val y: Float, val degrees: Float) {
    val bounds: Rect
        get() {
            val radians = Math.toRadians(abs(degrees).toDouble()).toFloat()
            val card = GuideScene.card
            val width = card.width * cos(radians) + card.height * sin(radians)
            val height = card.width * sin(radians) + card.height * cos(radians)
            return Rect(Offset(x - width / 2, y - height / 2), Size(width, height))
        }
}

private object GuideScene {
    val size = Size(160f, 220f)
    val screen = Rect(Offset(6f, 14f), Size(148f, 192f))
    val card = Size(58f, 90f)
    const val DROP_HEIGHT = 40f
    const val LIFTED_SCALE = 1.15f

    val cards = listOf(
        GuideCard("clubs", "6"),
        GuideCard("hearts", "9"),
        GuideCard("spades", "7"),
        GuideCard("diamonds", "8"),
    )
    val stacked = listOf(
        CardPlacement(75f, 101f, -6f),
        CardPlacement(84f, 93f, 5f),
        CardPlacement(76f, 99f, -3f),
        CardPlacement(86f, 94f, 8f),
    )
    val scattered = listOf(
        CardPlacement(46f, 66f, -12f),
        CardPlacement(112f, 63f, 9f),
        CardPlacement(46f, 154f, 10f),
        CardPlacement(138f, 150f, -16f),
    )

    private const val LOOP_MILLIS = 7000L
    private const val FIRST_CARD_PHASE = 0.05f
    private const val CARD_INTERVAL = 0.2f
    private const val LANDING_DURATION = 0.06f
    private const val FADE_PHASE = 0.96f
    const val FINISHED_PHASE = 0.9f

    private val landingCurve = CubicBezierEasing(0.215f, 0.61f, 0.355f, 1f)

    fun phase(elapsedMillis: Long): Float = (elapsedMillis % LOOP_MILLIS) / LOOP_MILLIS.toFloat()

    fun landing(index: Int, phase: Float): Float =
        landingCurve.transform(((phase - takeoff(index)) / LANDING_DURATION).coerceIn(0f, 1f))

    fun countedCards(phase: Float): Int = cards.indices.count { phase >= takeoff(it) + LANDING_DURATION }

    fun framedCard(phase: Float): Int? {
        val counted = countedCards(phase)
        val nextCardIsFlying = counted < cards.size && phase >= takeoff(counted)
        return if (counted == 0 || nextCardIsFlying) null else counted - 1
    }

    fun pileOpacity(phase: Float): Float = min(1f, (1f - phase) / (1f - FADE_PHASE))

    private fun takeoff(index: Int): Float = FIRST_CARD_PHASE + index * CARD_INTERVAL
}

private fun DrawScope.drawPhone(outline: Color, screenContent: DrawScope.() -> Unit) {
    scale(size.width / GuideScene.size.width, size.height / GuideScene.size.height, pivot = Offset.Zero) {
        val bodyOrigin = Offset(1f, 1f)
        val bodySize = Size(GuideScene.size.width - 2f, GuideScene.size.height - 2f)
        drawRoundRect(Color.Black, bodyOrigin, bodySize, CornerRadius(18f))
        drawRoundRect(outline, bodyOrigin, bodySize, CornerRadius(18f), Stroke(2f))
        drawRoundRect(JassColors.Grey30, Offset(68f, 6f), Size(24f, 3f), CornerRadius(1.5f))

        val screenPath = Path().apply { addRoundRect(RoundRect(GuideScene.screen, CornerRadius(8f))) }
        drawPath(screenPath, JassColors.Grey20)
        clipPath(screenPath) { screenContent() }
    }
}

private fun DrawScope.drawCard(card: DrawnCard, placement: CardPlacement, landing: Float, textMeasurer: TextMeasurer) {
    withTransform({
        translate(placement.x, placement.y)
        rotate(placement.degrees, pivot = Offset.Zero)
        translate(0f, -GuideScene.DROP_HEIGHT * (1f - landing))
        val liftedScale = GuideScene.LIFTED_SCALE + (1f - GuideScene.LIFTED_SCALE) * landing
        scale(liftedScale, liftedScale, pivot = Offset.Zero)
    }) {
        val face = Rect(Offset(-29f, -45f), GuideScene.card)
        drawFaded(face.inflate(1f), landing) {
            drawRoundRect(Color.White, face.topLeft, face.size, CornerRadius(6f))
            drawRoundRect(JassColors.Grey60, face.topLeft, face.size, CornerRadius(6f), Stroke(1f))
            drawNumber(card.rank, Offset(-19f, -32f), Color.Black, textMeasurer)
            card.mark?.let { mark ->
                translate(-18f, -13f) {
                    with(mark) { draw(Size(36f, 36f)) }
                }
            }
        }
    }
}

private inline fun DrawScope.drawFaded(bounds: Rect, opacity: Float, content: () -> Unit) {
    drawContext.canvas.withSaveLayer(bounds, Paint().apply { alpha = opacity }) { content() }
}

private fun DrawScope.drawCounter(count: Int, textMeasurer: TextMeasurer) {
    drawRoundRect(Color.Black, Offset(63f, 172f), Size(34f, 26f), CornerRadius(13f))
    drawNumber("$count", Offset(80f, 185f), JassColors.Green, textMeasurer)
}

private fun DrawScope.drawNumber(number: String, center: Offset, color: Color, textMeasurer: TextMeasurer) {
    val text = textMeasurer.measure(number, TextStyle(fontSize = 18f.toSp(), fontWeight = FontWeight.Bold))
    drawText(text, color, center - Offset(text.size.width / 2f, text.size.height / 2f))
}
