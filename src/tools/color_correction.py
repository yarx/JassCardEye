from __future__ import annotations

import argparse
import base64
import math
from pathlib import Path

GRID = 64
CLIPPED = 250
DARK = 64
CHROMA = 0.3
BRIGHTEST = 0.1
MIN_CANDIDATES = 0.01
GAIN_MIN = 0.67
GAIN_MAX = 1.5
SMOOTHING = 0.1
RESTART_FRAMES = 15

IDENTITY = (1.0, 1.0, 1.0)
CASES = Path(__file__).resolve().parents[2] / "src" / "tools" / "color_correction_cases.txt"
TOLERANCE = 1e-9

Gains = tuple[float, float, float]


def sample_positions(side: int, grid: int = GRID) -> list[int]:
    return [((2 * i + 1) * side) // (2 * grid) for i in range(grid)]


def white(samples: bytes) -> Gains | None:
    candidates = []
    count = len(samples) // 3
    for i in range(count):
        r, g, b = samples[3 * i], samples[3 * i + 1], samples[3 * i + 2]
        high, low = max(r, g, b), min(r, g, b)
        if high < CLIPPED and high >= DARK and (high - low) <= CHROMA * high:
            candidates.append((r, g, b))
    if len(candidates) < max(1, math.ceil(MIN_CANDIDATES * count)):
        return None
    keys = sorted((r + g + b for r, g, b in candidates), reverse=True)
    threshold = keys[max(1, math.floor(BRIGHTEST * len(candidates))) - 1]
    red = green = blue = 0.0
    chosen = 0
    for r, g, b in candidates:
        if r + g + b >= threshold:
            red += r
            green += g
            blue += b
            chosen += 1
    return red / chosen, green / chosen, blue / chosen


def target_gains(patch: Gains) -> Gains:
    mean = (patch[0] + patch[1] + patch[2]) / 3
    return tuple(min(GAIN_MAX, max(GAIN_MIN, mean / channel)) for channel in patch)


def step(gains: Gains, frames_until_smoothing: int, samples: bytes) -> tuple[Gains, int, Gains | None]:
    patch = white(samples)
    if patch is None:
        return gains, frames_until_smoothing, None
    target = target_gains(patch)
    if frames_until_smoothing > 0:
        return target, frames_until_smoothing - 1, patch
    return tuple(g + SMOOTHING * (t - g) for g, t in zip(gains, target)), 0, patch


def corrected(value: int, gain: float) -> int:
    return min(255, math.floor(value * gain + 0.5))


def lookup_table(gain: float) -> list[int]:
    return [corrected(value, gain) for value in range(256)]


def number(value: float) -> str:
    return repr(float(value))


def triple(values: Gains | None) -> list[str]:
    return ["none"] * 3 if values is None else [number(v) for v in values]


def parse_triple(words: list[str]) -> Gains | None:
    return None if words[0] == "none" else (float(words[0]), float(words[1]), float(words[2]))


def close(a: Gains | None, b: Gains | None) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return all(abs(x - y) <= TOLERANCE for x, y in zip(a, b))


def updated(line: str) -> str:
    words = line.split()
    if words[0] == "positions":
        side = int(words[1])
        return " ".join(["positions", str(side)] + [str(p) for p in sample_positions(side)])
    if words[0] == "table":
        gain = float(words[1])
        return " ".join(["table", words[1]] + [str(v) for v in lookup_table(gain)])
    if words[0] == "step":
        before = parse_triple(words[2:5])
        after, frames, patch = step(before, int(words[5]), base64.b64decode(words[6]))
        return " ".join(words[:7] + triple(patch) + triple(after) + [str(frames)])
    raise ValueError(f"unknown case: {words[0]}")


def check(lines: list[str]) -> list[str]:
    failures = []
    for line in lines:
        words = line.split()
        if words[0] == "positions":
            if [int(w) for w in words[2:]] != sample_positions(int(words[1])):
                failures.append(f"positions {words[1]}")
        elif words[0] == "table":
            if [int(w) for w in words[2:]] != lookup_table(float(words[1])):
                failures.append(f"table {words[1]}")
        elif words[0] == "step":
            before = parse_triple(words[2:5])
            after, frames, patch = step(before, int(words[5]), base64.b64decode(words[6]))
            if (not close(patch, parse_triple(words[7:10])) or not close(after, parse_triple(words[10:13]))
                    or frames != int(words[13])):
                failures.append(f"step {words[1]}: white {patch}, gains {after} and {frames} frames until "
                                f"smoothing, expected {words[7:14]}")
        else:
            failures.append(f"unknown case {words[0]}")
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(
        description="The colour correction both apps apply to the analysed square before the model, as a reference. "
                    "Checks the shared cases in src/tools/color_correction_cases.txt against it; the same cases are "
                    "checked by src/tools/check_color_correction.swift and by ColorCorrectionTest on Android.")
    parser.add_argument("--update", action="store_true",
                        help="recompute the expected values from this reference after a change of the algorithm")
    args = parser.parse_args()
    lines = [line for line in CASES.read_text().splitlines() if line.strip()]
    if args.update:
        CASES.write_text("\n".join(updated(line) for line in lines) + "\n")
        print(f"updated {len(lines)} cases in {CASES}")
        return 0
    if not lines:
        print(f"FAIL: no cases in {CASES}")
        return 1
    failures = check(lines)
    for failure in failures:
        print(f"FAIL: {failure}")
    print(f"{len(lines) - len(failures)} of {len(lines)} cases agree with the reference")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
