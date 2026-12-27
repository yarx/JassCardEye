"""The harder pictures a detector is asked besides the recorded ones: the same frame, darker, blurred, warmer,
noisier or further away.

A recorded session shows a model only the light and the distance of that evening. Each condition is worked into
the frame at the size the model reads, so every model gets the same pixels. HOT is a warm lamp the camera left
warm; FAR shrinks the scene to three quarters on a grey ground.
"""
from __future__ import annotations

SIZE = 640
AS_RECORDED = "clean"

DARK_GAMMA = 1.7
BLUR_SIGMA, BLUR_KERNEL = 1.6, 11
HOT_BGR = (0.75, 0.883, 1.0)
NOISE_SIGMA = 0.045 * 255
FAR_SIZE, FAR_GREY = 480, round(0.35 * 255)


def dark(frame, _number: int):
    import cv2
    import numpy as np

    curve = (np.arange(256) / 255) ** DARK_GAMMA * 255
    return cv2.LUT(frame, curve.round().astype(np.uint8))


def blur(frame, _number: int):
    import cv2

    return cv2.GaussianBlur(frame, (BLUR_KERNEL, BLUR_KERNEL), BLUR_SIGMA)


def hot(frame, _number: int):
    import numpy as np

    return (frame * np.float32(HOT_BGR)).round().astype(np.uint8)


def noise(frame, number: int):
    import cv2
    import numpy as np

    cv2.setRNGSeed(number)
    grain = cv2.randn(np.empty(frame.shape, np.float32), (0, 0, 0), (NOISE_SIGMA,) * 3)
    return (frame + grain).round().clip(0, 255).astype(np.uint8)


def far(frame, _number: int):
    import cv2

    margin = (SIZE - FAR_SIZE) // 2
    small = cv2.resize(frame, (FAR_SIZE, FAR_SIZE), interpolation=cv2.INTER_AREA)
    return cv2.copyMakeBorder(small, *(margin,) * 4, cv2.BORDER_CONSTANT, value=(FAR_GREY,) * 3)


HARDER = {"dark": dark, "blur": blur, "hot": hot, "noise": noise, "far": far}
CONDITIONS = (AS_RECORDED, *HARDER)


def under(condition: str, frame, number: int):
    import cv2

    if condition == AS_RECORDED:
        return frame
    return HARDER[condition](cv2.resize(frame, (SIZE, SIZE), interpolation=cv2.INTER_LINEAR), number)
