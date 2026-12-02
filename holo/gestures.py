#dev/creator=tubakhxn
from collections import Counter, deque
import math
import numpy as np

NAMES = {"OPEN": "OPEN PALM", "FIST": "CLOSED FIST", "POINT": "POINTING", "PEACE": "PEACE SIGN",
         "THUMB": "THUMB UP", "PINCH": "PINCH", "NONE": "TRACKING"}

def _d(a, b):
    return math.hypot(float(a[0]) - float(b[0]), float(a[1]) - float(b[1]))


def palm_size(points):
    return max(_d(points[0], points[9]), 1.25 * _d(points[5], points[17]), 1.0)


def palm_center(points):
    return np.mean(np.asarray(points)[[0, 5, 9, 13, 17]], axis=0)


class SteadyHold:
    """Measure a quiet pose relative to hand size, independent of camera distance."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.since = None
        self.samples = 0

    def observe(self, center, scale, now, radius):
        if (self.since is None or _d(center, self.center) > radius * self.scale
                or not .83 * self.scale <= scale <= 1.20 * self.scale):
            self.center, self.scale, self.since = center, scale, now
            self.samples = 0
        self.samples += 1
        return now - self.since if self.samples >= 3 else 0.

    def skip(self, duration):
        if self.since is not None:
            self.since += duration


def interaction_points(landmarks, width, height):
    """Reject hands too small or clipped to issue reliable desktop input."""
    if landmarks.shape != (21, 2) or not np.isfinite(landmarks).all():
        return None
    palm = landmarks[[0, 5, 9, 13, 17]]
    if np.any((palm < .005) | (palm > .995)) or np.any((landmarks < -.04) | (landmarks > 1.04)):
        return None
    points = landmarks * np.asarray([width, height], dtype=np.float32)
    return points if palm_size(points) >= .04 * min(width, height) else None


def two_finger_position(points):
    """Blend the fingertips with the palm to ignore small bends in either finger."""
    return .65 * (points[8] + points[12]) / 2 + .35 * (points[0] + points[9]) / 2


def extended_fingers(points):
    wrist = points[0]
    return tuple(_d(points[tip], wrist) > 1.12 * _d(points[pip], wrist)
                 for tip, pip in ((8, 6), (12, 10), (16, 14), (20, 18)))


def volume_pinch(points, scale, *, engaged=False):
    """Recognize a thumb/index pinch, including a bent index in an OK sign."""
    thumb, index = points[4], points[8]
    distance = _d(thumb, index)
    if distance >= (.42 if engaged else .29) * scale:
        return False
    if _d(index, points[0]) <= .71 * scale or _d(index, points[5]) <= .30 * scale:
        return False
    # Near the curled fingers a fist or a click looks like several pinches.
    if _d(index, points[9]) <= .30 * scale:
        return False
    closest_other = min(_d(thumb, points[tip]) for tip in (12, 16, 20))
    margin = -.08 if engaged else .045
    return closest_other >= distance + margin * scale


class Metrics:
    pass

class GestureRecognizer:
    def __init__(self, window=7, switch_votes=4):
        self.hist = deque(maxlen=window)
        self.votes = switch_votes
        self.current = "NONE"
        self.angle = 0.0
        self.open_s = 0.0

    def reset(self):
        self.hist.clear()
        self.current = "NONE"

    def _raw(self, p, P):
        w = p[0]
        ext = extended_fingers(p)
        index, middle, ring, pinky = ext
        thumb_ext = _d(p[4], p[17]) > _d(p[3], p[17]) * 1.04 and _d(p[4], p[5]) > 0.42 * P
        self.thumb_ext = bool(thumb_ext)
        pinch = _d(p[4], p[8]) < 0.27 * P and _d(p[8], w) > 0.72 * P and (middle or ring or pinky or True)
        if pinch:
            return "PINCH"
        if all(ext):
            return "OPEN"
        if index and middle and not ring and not pinky:
            return "PEACE"
        if index and not middle and not ring and not pinky:
            return "POINT"
        if not any(ext):
            v = p[4] - p[2]
            up = v[1] < 0 and abs(v[0]) < abs(v[1]) * 1.4
            if thumb_ext and up and _d(p[4], w) > 1.05 * P:
                return "THUMB"
            return "FIST"
        return "NONE"

    def classify(self, p):
        """Classify one observation without retaining a gesture after release."""
        P = palm_size(p)
        return self._raw(p, P)

    def update(self, p):
        P = palm_size(p)
        raw = self._raw(p, P)
        self.hist.append(raw)
        cand, n = Counter(self.hist).most_common(1)[0]
        if self.current == "NONE" or (cand != self.current and n >= self.votes):
            self.current = cand
        m = Metrics()
        m.palm = P
        ratios = [_d(p[t], p[0]) / P for t in (8, 12, 16, 20)]
        m.openness = float(np.clip((np.mean(ratios) - 0.9) / 1.0, 0, 1))
        v1, v2 = p[4] - p[2], p[8] - p[5]
        ang = math.degrees(math.atan2(v1[0] * v2[1] - v1[1] * v2[0], float(np.dot(v1, v2))))
        self.angle += (ang - self.angle) * 0.35
        m.ti_angle = self.angle
        tv = p[4] - p[2]
        m.thumb_dir = 1.0 if tv[0] >= 0 else -1.0
        m.thumb_elev = math.degrees(math.atan2(-tv[1], abs(tv[0]) + 1e-6))
        m.thumb_ext = getattr(self, 'thumb_ext', False)
        m.pinch = _d(p[4], p[8]) / P
        up = p[9] - p[0]
        m.roll = math.degrees(math.atan2(up[0], -up[1]))
        return self.current, m
