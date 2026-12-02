"""Values shared by tracking, input and rendering without engine dependencies."""
from dataclasses import dataclass
from enum import Enum


class Faceplate(str, Enum):
    SILVER = "brushed-silver"
    CHROME = "black-chrome"


class HelmetState(str, Enum):
    OPEN = "open"
    CLOSING = "closing"
    CLOSED = "closed"
    OPENING = "opening"


class Trigger(str, Enum):
    PLAYBACK = "playback"
    KEYBOARD = "keyboard"
    VOICE = "voice"
    RIGHT_EARCUP = "right-earcup"


@dataclass(frozen=True)
class FacePose:
    """Tracked canonical-to-camera matrix stored row-major.

    Camera coordinates: +X right, +Y down, +Z forward; translation in cm.
    Mirroring is a display concern, not a change to subject left/right.
    """

    timestamp: float
    matrix: tuple[float, ...]
    confidence: float

    def __post_init__(self):
        if len(self.matrix) != 16:
            raise ValueError("Face pose requires a 4x4 matrix")


@dataclass(frozen=True)
class HelmetFrame:
    state: HelmetState
    assembly: float
    faceplate: Faceplate
