import SwiftUI

struct GuideView: View {
    let deck: JassDeck
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 24) {
                    HStack(spacing: 12) {
                        GuideExample(verdict: .good) { StackedPicture(deck: deck) }
                        GuideExample(verdict: .bad) { ScatteredPicture(deck: deck) }
                    }
                    .accessibilityHidden(true)

                    VStack(alignment: .leading, spacing: 14) {
                        GuideRule(title: String(localized: "guide.stack_title", defaultValue: "Eine nach der anderen."),
                                  text: String(localized: "guide.stack_text", defaultValue: "Leg jede Karte auf die vorherige. Leicht verschoben ist gut."))
                        GuideRule(title: String(localized: "guide.beside_title", defaultValue: "Nicht nebeneinander."),
                                  text: String(localized: "guide.beside_text", defaultValue: "Sonst weiss die App nicht, welche Karte oben liegt."))
                        GuideRule(title: String(localized: "guide.frame_title", defaultValue: "Ganz im Bild."),
                                  text: String(localized: "guide.frame_text", defaultValue: "Halte das Telefon von oben über den Stapel, bis alle Ecken der obersten Karte zu sehen sind."))
                    }
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 12)
            }
            .scrollBounceBehavior(.basedOnSize)
            .navigationTitle(String(localized: "guide.title", defaultValue: "So legst du die Karten"))
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button(String(localized: "common.done", defaultValue: "Fertig")) { dismiss() }
                }
            }
        }
    }
}

private struct GuideRule: View {
    let title: String
    let text: String

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(title).font(.callout.weight(.semibold))
            Text(text).font(.callout).foregroundStyle(.secondary)
        }
        .fixedSize(horizontal: false, vertical: true)
        .accessibilityElement(children: .combine)
    }
}

private enum GuideVerdict {
    case good, bad

    var title: String {
        switch self {
        case .good: return String(localized: "guide.good", defaultValue: "So")
        case .bad: return String(localized: "guide.bad", defaultValue: "Nicht so")
        }
    }

    var symbol: String {
        switch self {
        case .good: return "checkmark.circle.fill"
        case .bad: return "xmark.circle.fill"
        }
    }

    var color: Color {
        switch self {
        case .good: return .green
        case .bad: return .red
        }
    }
}

private struct GuideExample<Picture: View>: View {
    let verdict: GuideVerdict
    @ViewBuilder let picture: Picture

    var body: some View {
        VStack(spacing: 8) {
            Label(verdict.title, systemImage: verdict.symbol)
                .font(.headline)
                .foregroundStyle(verdict.color)
                .lineLimit(1)
                .minimumScaleFactor(0.7)
            picture
                .aspectRatio(GuideScene.size.width / GuideScene.size.height, contentMode: .fit)
        }
        .frame(maxWidth: .infinity)
    }
}

private struct StackedPicture: View {
    let deck: JassDeck
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var start = Date()

    var body: some View {
        TimelineView(.animation(paused: reduceMotion)) { timeline in
            let phase = reduceMotion ? GuideScene.finishedPhase : GuideScene.phase(after: timeline.date.timeIntervalSince(start))
            Canvas { context, size in
                context.drawPhone(fitting: size, outline: .green) { screen in
                    screen.opacity = GuideScene.pileOpacity(at: phase)
                    screen.drawLayer { pile in
                        for (index, placement) in GuideScene.stacked.enumerated() {
                            let landing = GuideScene.landing(ofCard: index, at: phase)
                            guard landing > 0 else { continue }
                            pile.drawCard(GuideScene.cards[index], of: deck, at: placement, landing: landing)
                        }
                        if let framed = GuideScene.framedCard(at: phase) {
                            pile.stroke(Path(roundedRect: GuideScene.stacked[framed].bounds, cornerRadius: 4),
                                        with: .color(.green), lineWidth: 3)
                        }
                        let counted = GuideScene.countedCards(at: phase)
                        if counted > 0 { pile.drawCounter(counted) }
                    }
                }
            }
        }
    }
}

private struct ScatteredPicture: View {
    let deck: JassDeck

    var body: some View {
        Canvas { context, size in
            context.drawPhone(fitting: size, outline: .red) { screen in
                for (card, placement) in zip(GuideScene.cards, GuideScene.scattered) {
                    screen.drawCard(card, of: deck, at: placement, landing: 1)
                }
            }
        }
    }
}

private struct GuideCard {
    let role: String
    let rank: String
}

private struct CardPlacement {
    let x: Double
    let y: Double
    let degrees: Double

    var bounds: CGRect {
        let radians = abs(degrees) * .pi / 180
        let width = GuideScene.card.width * cos(radians) + GuideScene.card.height * sin(radians)
        let height = GuideScene.card.width * sin(radians) + GuideScene.card.height * cos(radians)
        return CGRect(x: x - width / 2, y: y - height / 2, width: width, height: height)
    }
}

private enum GuideScene {
    static let size = CGSize(width: 160, height: 220)
    static let screen = CGRect(x: 6, y: 14, width: 148, height: 192)
    static let card = CGSize(width: 58, height: 90)
    static let dropHeight = 40.0
    static let liftedScale = 1.15

    static let cards = [
        GuideCard(role: "clubs", rank: "6"),
        GuideCard(role: "hearts", rank: "9"),
        GuideCard(role: "spades", rank: "7"),
        GuideCard(role: "diamonds", rank: "8"),
    ]
    static let stacked = [
        CardPlacement(x: 75, y: 101, degrees: -6),
        CardPlacement(x: 84, y: 93, degrees: 5),
        CardPlacement(x: 76, y: 99, degrees: -3),
        CardPlacement(x: 86, y: 94, degrees: 8),
    ]
    static let scattered = [
        CardPlacement(x: 46, y: 66, degrees: -12),
        CardPlacement(x: 112, y: 63, degrees: 9),
        CardPlacement(x: 46, y: 154, degrees: 10),
        CardPlacement(x: 138, y: 150, degrees: -16),
    ]

    static let loopSeconds = 7.0
    static let firstCardPhase = 0.05
    static let cardInterval = 0.2
    static let landingDuration = 0.06
    static let fadePhase = 0.96
    static let finishedPhase = 0.9

    private static let landingCurve = UnitCurve.bezier(startControlPoint: UnitPoint(x: 0.215, y: 0.61),
                                                       endControlPoint: UnitPoint(x: 0.355, y: 1))

    static func phase(after seconds: Double) -> Double {
        max(0, seconds).truncatingRemainder(dividingBy: loopSeconds) / loopSeconds
    }

    static func landing(ofCard index: Int, at phase: Double) -> Double {
        let progress = (phase - takeoff(ofCard: index)) / landingDuration
        return landingCurve.value(at: min(max(progress, 0), 1))
    }

    static func countedCards(at phase: Double) -> Int {
        cards.indices.filter { phase >= takeoff(ofCard: $0) + landingDuration }.count
    }

    static func framedCard(at phase: Double) -> Int? {
        let counted = countedCards(at: phase)
        let nextCardIsFlying = counted < cards.count && phase >= takeoff(ofCard: counted)
        return counted == 0 || nextCardIsFlying ? nil : counted - 1
    }

    static func pileOpacity(at phase: Double) -> Double {
        min(1, (1 - phase) / (1 - fadePhase))
    }

    private static func takeoff(ofCard index: Int) -> Double {
        firstCardPhase + Double(index) * cardInterval
    }
}

private extension Color {
    static let guideSpeaker = Color(white: 0.3)
    static let guideScreen = Color(white: 0.2)
    static let guideCardEdge = Color(white: 0.6)
}

private extension GraphicsContext {
    func drawPhone(fitting size: CGSize, outline: Color, screenContent: (inout GraphicsContext) -> Void) {
        var phone = self
        phone.scaleBy(x: size.width / GuideScene.size.width, y: size.height / GuideScene.size.height)
        let body = Path(roundedRect: CGRect(origin: .zero, size: GuideScene.size).insetBy(dx: 1, dy: 1), cornerRadius: 18)
        phone.fill(body, with: .color(.black))
        phone.stroke(body, with: .color(outline), lineWidth: 2)
        phone.fill(Path(roundedRect: CGRect(x: 68, y: 6, width: 24, height: 3), cornerRadius: 1.5), with: .color(.guideSpeaker))

        let screenPath = Path(roundedRect: GuideScene.screen, cornerRadius: 8)
        phone.fill(screenPath, with: .color(.guideScreen))
        var screen = phone
        screen.clip(to: screenPath)
        screenContent(&screen)
    }

    func drawCard(_ card: GuideCard, of deck: JassDeck, at placement: CardPlacement, landing: Double) {
        var layer = self
        layer.opacity *= landing
        layer.translateBy(x: placement.x, y: placement.y)
        layer.rotate(by: .degrees(placement.degrees))
        layer.translateBy(x: 0, y: -GuideScene.dropHeight * (1 - landing))
        let liftedScale = GuideScene.liftedScale + (1 - GuideScene.liftedScale) * landing
        layer.scaleBy(x: liftedScale, y: liftedScale)

        layer.drawLayer { face in
            let outline = Path(roundedRect: CGRect(x: -29, y: -45, width: GuideScene.card.width, height: GuideScene.card.height), cornerRadius: 6)
            face.fill(outline, with: .color(.white))
            face.stroke(outline, with: .color(.guideCardEdge), lineWidth: 1)
            face.draw(Text(card.rank).font(.system(size: 18, weight: .bold)).foregroundColor(.black), at: CGPoint(x: -19, y: -32))
            if let suit = JassSuit.playing(card.role, in: deck) {
                face.draw(Image(suit.token), in: CGRect(x: -18, y: -13, width: 36, height: 36))
            }
        }
    }

    func drawCounter(_ count: Int) {
        fill(Path(roundedRect: CGRect(x: 63, y: 172, width: 34, height: 26), cornerRadius: 13), with: .color(.black))
        draw(Text(verbatim: "\(count)").font(.system(size: 18, weight: .bold)).foregroundColor(.green), at: CGPoint(x: 80, y: 185))
    }
}
