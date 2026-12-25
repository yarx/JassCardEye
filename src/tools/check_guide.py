"""Checks that the guide «So legst du die Karten» is drawn the same in both apps and on the website.

  python3 src/tools/check_guide.py

GuideView.swift is the reference. Cards, positions, angles, sizes and times are read from it and compared
with GuideScreen.kt and the website's card-guide.ts and card-guide.html; the guide-* animations expected in
styles.css are worked out from its times. A value that cannot be found counts as a difference. Standard
library only.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SWIFT = ROOT / "src/app/ios/Sources/GuideView.swift"
SWIFT_DECK = ROOT / "src/app/ios/Sources/JassScoring.swift"
KOTLIN = ROOT / "src/app/android/app/src/main/java/ch/yarx/jasscardeye/GuideScreen.kt"
WEB_SCENE = ROOT / "src/web/src/app/card-guide.ts"
WEB_DRAWING = ROOT / "src/web/src/app/card-guide.html"
WEB_STYLES = ROOT / "src/web/src/styles.css"

NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def find(pattern: str, text: str, what: str) -> str:
    match = re.search(pattern, text, re.DOTALL)
    if not match:
        raise LookupError(f"{what} not found")
    return match.group(1)


def numbers(text: str) -> list[float]:
    return [float(number) for number in NUMBER.findall(re.sub(r"(?<=\d)f\b", "", text))]


def triples(text: str) -> list[tuple[float, ...]]:
    values = numbers(text)
    return list(zip(values[::3], values[1::3], values[2::3], strict=True))


def swift_scene(text: str) -> dict[str, object]:
    def constant(name: str) -> float:
        return numbers(find(rf"static let {name} = ([\d.]+)", text, name))[0]

    return {
        "cards": re.findall(r'GuideCard\(role: "(\w+)", rank: "(\w+)"\)', text),
        "stacked": triples(find(r"static let stacked = \[(.*?)\n    \]", text, "stacked")),
        "scattered": triples(find(r"static let scattered = \[(.*?)\n    \]", text, "scattered")),
        "phone size": numbers(find(r"static let size = CGSize\((.*?)\)", text, "size")),
        "screen": numbers(find(r"static let screen = CGRect\((.*?)\)", text, "screen")),
        "card size": numbers(find(r"static let card = CGSize\((.*?)\)", text, "card")),
        "landing curve": numbers(find(r"landingCurve = (.*?1\)\))", text, "landingCurve")),
        "loop seconds": constant("loopSeconds"),
        "first card": constant("firstCardPhase"),
        "card interval": constant("cardInterval"),
        "landing duration": constant("landingDuration"),
        "fade": constant("fadePhase"),
        "finished": constant("finishedPhase"),
        "drop height": constant("dropHeight"),
        "lifted scale": constant("liftedScale"),
    }


def kotlin_scene(text: str) -> dict[str, object]:
    def constant(name: str) -> float:
        return numbers(find(rf"const val {name} = ([\d.]+)", text, name))[0]

    return {
        "cards": re.findall(r'GuideCard\("(\w+)", "(\w+)"\)', text),
        "stacked": triples(find(r"val stacked = listOf\((.*?)\n    \)", text, "stacked")),
        "scattered": triples(find(r"val scattered = listOf\((.*?)\n    \)", text, "scattered")),
        "phone size": numbers(find(r"val size = Size\((.*?)\)", text, "size")),
        "screen": numbers(find(r"val screen = Rect\((.*?)\)\)", text, "screen")),
        "card size": numbers(find(r"val card = Size\((.*?)\)", text, "card")),
        "landing curve": numbers(find(r"landingCurve = CubicBezierEasing\((.*?)\)", text, "landingCurve")),
        "loop seconds": constant("LOOP_MILLIS") / 1000,
        "first card": constant("FIRST_CARD_PHASE"),
        "card interval": constant("CARD_INTERVAL"),
        "landing duration": constant("LANDING_DURATION"),
        "fade": constant("FADE_PHASE"),
        "finished": constant("FINISHED_PHASE"),
        "drop height": constant("DROP_HEIGHT"),
        "lifted scale": constant("LIFTED_SCALE"),
    }


def web_scene(scene: str, drawing: str) -> dict[str, object]:
    return {
        "cards": re.findall(r"suit: '(\w+)', rank: '(\w+)'", scene),
        "stacked": triples(find(r"stackedPlacements: Placement\[\] = \[(.*?)\n\]", scene, "stackedPlacements")),
        "scattered": triples(find(r"scatteredPlacements: Placement\[\] = \[(.*?)\n\]", scene, "scatteredPlacements")),
        "phone size": numbers(find(r'viewBox="0 0 ([\d.]+ [\d.]+)" class="mt-3 w-full"', drawing, "phone viewBox")),
        "screen": numbers(find(r'<svg x="[^>]*viewBox="([^"]+)"', drawing, "screen viewBox")),
        "card size": numbers(find(r"cardSize = \{(.*?)\}", scene, "cardSize")),
    }


def expected_styles(scene: dict[str, object]) -> dict[str, str]:
    def percent(phase: float) -> str:
        return f"{round(phase * 100, 4):g}%"

    loop = f"{scene['loop seconds']:g}s"
    curve = ", ".join(f"{value:g}" for value in scene["landing curve"])
    lifted = f"opacity: 0; translate: 0 -{scene['drop height']:g}px; scale: {scene['lifted scale']:g};"
    styles = {
        "--animate-guide-pile": f"guide-pile {loop} linear infinite",
        "@keyframes guide-pile": f"0%, {percent(scene['fade'])} {{ opacity: 1; }} 100% {{ opacity: 0; }}",
    }
    count = len(scene["cards"])
    for index in range(count):
        card = index + 1
        takeoff = scene["first card"] + index * scene["card interval"]
        landed = percent(takeoff + scene["landing duration"])
        next_takeoff = percent(takeoff + scene["card interval"])
        appears = f"0% {{ opacity: 0; }} {landed}, 100% {{ opacity: 1; }}"
        replaced = f"0% {{ opacity: 0; }} {landed} {{ opacity: 1; }} {next_takeoff}, 100% {{ opacity: 0; }}"
        styles |= {
            f"--animate-guide-card-{card}": f"guide-card-{card} {loop} linear infinite",
            f"--animate-guide-frame-{card}": f"guide-frame-{card} {loop} step-end infinite",
            f"--animate-guide-counter-{card}": f"guide-counter-{card} {loop} step-end infinite",
            f"@keyframes guide-card-{card}": (
                f"0% {{ {lifted} }} "
                f"{percent(takeoff)} {{ {lifted} animation-timing-function: cubic-bezier({curve}); }} "
                f"{landed}, 100% {{ opacity: 1; translate: 0 0; scale: 1; }}"
            ),
            f"@keyframes guide-frame-{card}": appears if card == count else replaced,
            f"@keyframes guide-counter-{card}": appears,
        }
    return styles


def actual_styles(text: str) -> dict[str, str]:
    compact = re.sub(r"\s+", " ", text)
    animations = re.findall(r"(--animate-guide-[\w-]+): ([^;]+);", compact)
    keyframes = re.findall(r"(@keyframes guide-[\w-]+) \{ ((?:[^{}]+\{[^{}]*\} ?)+)\}", compact)
    return {name: body.strip() for name, body in animations + keyframes}


def differences(where: str, expected: dict[str, object], actual: dict[str, object]) -> list[str]:
    return [
        f"{where}: {name} is {actual.get(name, 'missing')}, expected {expected.get(name, 'nothing')}"
        for name in sorted(expected.keys() | actual.keys())
        if expected.get(name) != actual.get(name)
    ]


def main() -> int:
    try:
        reference = swift_scene(SWIFT.read_text(encoding="utf-8"))
        kotlin = kotlin_scene(KOTLIN.read_text(encoding="utf-8"))
        web = web_scene(WEB_SCENE.read_text(encoding="utf-8"), WEB_DRAWING.read_text(encoding="utf-8"))
        deck_suits = re.findall(r'"(\w+)"', find(r"static let suits = \[(.*?)\]", SWIFT_DECK.read_text(encoding="utf-8"), "suits"))
    except (LookupError, ValueError) as problem:
        print(f"check_guide: {problem}", file=sys.stderr)
        return 1

    problems = differences(KOTLIN.name, reference, kotlin)
    problems += differences(WEB_SCENE.name, {name: reference[name] for name in web}, web)
    problems += differences(WEB_STYLES.name, expected_styles(reference), actual_styles(WEB_STYLES.read_text(encoding="utf-8")))
    if sorted(role for role, _ in reference["cards"]) != sorted(deck_suits):
        problems.append(f"{SWIFT.name}: the cards do not show each suit of a deck once: {reference['cards']}")
    if not len(reference["cards"]) == len(reference["stacked"]) == len(reference["scattered"]):
        problems.append(f"{SWIFT.name}: not every card has a place in both pictures")

    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        return 1
    print("The guide is drawn the same in both apps and on the website.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
