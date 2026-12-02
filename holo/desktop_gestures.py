"""Recognize desktop actions from fresh, pixel-space hand landmarks."""
from collections import deque
from dataclasses import dataclass
import math

import numpy as np

from .gestures import _d, extended_fingers, palm_size


@dataclass(frozen=True)
class DesktopAction:
    name: str
    value: int | tuple[float, float] | None = None


def desktop_pose(points, palm):
    fingers = extended_fingers(points)
    thumb = points[4]
    distances = [_d(thumb, points[tip]) / palm for tip in (8, 12, 16, 20)]
    closest = min(range(len(distances)), key=distances.__getitem__)
    if distances[closest] < .27:
        tip = (8, 12, 16, 20)[closest]
        if closest == 0 and (fingers[0] or _d(points[8], points[5]) > .35 * palm):
            return "VOLUME"
        if closest in (1, 2):
            next_distance = sorted(distances)[1]
            clear_pinch = (next_distance - distances[closest] >= .07
                           and _d(points[tip], points[0]) >= .80 * palm
                           and _d(points[tip], points[9]) >= .42 * palm)
            if clear_pinch:
                return "LEFT_CLICK" if closest == 1 else "RIGHT_CLICK"

    if not any(fingers):
        dx, dy = thumb - points[2]
        length = math.hypot(dx, dy)
        path = _d(thumb, points[3]) + _d(points[3], points[2])
        straight = length > .35 * palm and length >= .88 * path
        if straight:
            if abs(dy) > 1.15 * abs(dx) and _d(thumb, points[5]) > .30 * palm:
                return "BRIGHTER" if dy < 0 else "DIMMER"
            return "OTHER"
        return "FIST"

    return {
        (True, False, False, False): "POINT",
        (True, True, True, False): "THREE",
        (True, True, True, True): "OPEN",
    }.get(fingers, "OTHER")


class DesktopGestures:
    SAMPLE_GAP = .25
    RELEASE = .25
    HOLDS = {"FIST": ("mute", 1.), "BRIGHTER": ("brightness", .65),
             "DIMMER": ("brightness", .65), "LEFT_CLICK": ("left_click", .18),
             "RIGHT_CLICK": ("right_click", .18)}

    def __init__(self):
        self.reset()

    def reset(self):
        self.last_sample = None
        self.latched = None
        self._interrupt()

    def _interrupt(self):
        self.pose = self.started = self.released = None
        self.cursor = self.tip = None
        self.motion = deque()

    def _emit(self, name, value=None):
        self.latched = self.pose
        return DesktopAction(name, value)

    def update(self, points, now, width, height, *, desktop=False, mute=True):
        """Return the observed pose and at most one action for this sample."""
        if self.last_sample is not None and now - self.last_sample > self.SAMPLE_GAP:
            self._interrupt()
        self.last_sample = now
        if points is None:
            self._interrupt()
            return None, None

        palm = palm_size(points)
        pose = desktop_pose(points, palm)
        if pose != self.pose:
            self.pose, self.started = pose, now
            self.motion.clear()
            self.tip = self.cursor = None
        elapsed = now - self.started

        if self.latched is not None:
            if self.latched == pose:
                self.released = None
                return pose, None
            if self.released is None:
                self.released = now
            if now - self.released < self.RELEASE:
                return pose, None
            self.latched = self.released = None

        if pose in self.HOLDS:
            action, hold = self.HOLDS[pose]
            enabled = mute if pose == "FIST" else desktop
            if enabled and elapsed >= hold:
                step = {"BRIGHTER": 10, "DIMMER": -10}.get(pose)
                return pose, self._emit(action, step)
        if desktop and pose in ("THREE", "OPEN"):
            return pose, self._movement(points, now, palm)
        if desktop and pose == "POINT":
            return pose, self._pointer(points[8], elapsed, width, height)
        return pose, None

    def _pointer(self, tip, elapsed, width, height):
        if elapsed < .16:
            return None
        if self.tip is None:
            self.tip = self.cursor = tip.copy()
            return None
        if _d(self.tip, tip) > .18 * width:
            self.tip = self.cursor = tip.copy()
            return None
        self.tip = tip.copy()
        previous = self.cursor
        self.cursor = previous + .38 * (tip - previous)
        dx, dy = self.cursor - previous
        return DesktopAction("pointer", (float(dx / width), float(dy / height)))

    def _movement(self, points, now, palm):
        center = np.mean(points[[0, 5, 9, 13, 17]], axis=0)
        width = _d(points[5], points[17])
        length = _d(points[0], points[9])
        self.motion.append((now, center, palm, width, length))
        while now - self.motion[0][0] > .55:
            self.motion.popleft()
        start, origin, size, old_width, old_length = self.motion[0]
        dx, dy = center - origin
        if len(self.motion) >= 3 and now - start >= .13:
            if (abs(dx) >= 1.20 * size and abs(dx) >= 1.8 * abs(dy)
                    and .72 * size <= palm <= 1.33 * size):
                action = "switch_apps" if self.pose == "OPEN" else "switch_windows"
                return self._emit(action, 1 if dx > 0 else -1)
            if (self.pose == "OPEN" and width >= 1.32 * old_width and length >= 1.32 * old_length
                    and palm >= 1.38 * size and math.hypot(dx, dy) < .75 * size):
                return self._emit("minimize")

        if self.pose == "THREE":
            # A moving hand must settle before it is eligible for a hold.
            if math.hypot(dx, dy) > .35 * size or not .85 * size <= palm <= 1.15 * size:
                self.started = now
            if now - self.started >= .85:
                return self._emit("task_view")
        return None
