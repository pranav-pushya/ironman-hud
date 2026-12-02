"""Recognize desktop actions from fresh, pixel-space hand landmarks."""
from collections import deque
from dataclasses import dataclass
from itertools import pairwise
import math

from .gestures import SteadyHold, _d, extended_fingers, palm_center, palm_size, two_finger_position, volume_pinch


@dataclass(frozen=True)
class DesktopAction:
    name: str
    value: int | tuple[float, float] | None = None


def desktop_pose(points, palm):
    fingers = extended_fingers(points)
    thumb = points[4]
    dx, dy = thumb - points[2]
    length = math.hypot(dx, dy)
    path = _d(thumb, points[3]) + _d(points[3], points[2])
    thumb_out = length > .32 * palm and length >= .76 * path
    distances = [_d(thumb, points[tip]) / palm for tip in (8, 12, 16, 20)]
    closest = min(range(len(distances)), key=distances.__getitem__)
    if closest == 0 and volume_pinch(points, palm):
        return "VOLUME"
    if distances[closest] < .27:
        tip = (8, 12, 16, 20)[closest]
        if closest in (1, 2):
            next_distance = sorted(distances)[1]
            margin, wrist, center = (.04, .73, .32) if closest == 2 else (.07, .80, .42)
            clear_pinch = (next_distance - distances[closest] >= margin
                           and _d(points[tip], points[0]) >= wrist * palm
                           and _d(points[tip], points[9]) >= center * palm)
            if clear_pinch:
                return "LEFT_CLICK" if closest == 1 else "RIGHT_CLICK"

    if (fingers == (False, False, False, True) and thumb_out
            and _d(points[4], points[20]) > palm
            and _d(thumb, points[5]) > .35 * palm):
        return "RIGHT_CLICK"

    # A slightly bent or diagonal thumb is common when the fist turns side-on.
    # Ignore a marginal finger extension, but keep real pointing poses separate.
    strong_fingers = any(_d(points[tip], points[0]) > 1.23 * _d(points[pip], points[0])
                         for tip, pip in ((8, 6), (12, 10), (16, 14), (20, 18)))
    if thumb_out and min(distances) > .22 and sum(fingers) <= 1 and not strong_fingers:
        if abs(dy) > .78 * abs(dx):
            return "BRIGHTER" if dy < 0 else "DIMMER"
        if not any(fingers):
            return "OTHER"
    if not any(fingers):
        return "FIST"

    return {
        (True, False, False, False): "POINT",
        (True, True, False, False): "TWO",
        (True, True, True, False): "THREE",
        (True, True, True, True): "OPEN",
    }.get(fingers, "OTHER")


class TwoFingerScroll:
    RELEASE = .24
    MOTION_GRACE = .14
    STEP_INTERVAL = .065

    def __init__(self):
        self.settle = SteadyHold()
        self.reset()

    def reset(self):
        self.settle.reset()
        self.ready = False
        self.origin = self.previous = None
        self.last_seen = self.first_seen = self.last_step = None
        self.last_motion = None
        self.travel = 0.
        self.active = False

    def update(self, points, now, scale):
        if points is None:
            if self.last_seen is not None and now - self.last_seen >= self.RELEASE:
                self.reset()
            return 0
        if self.last_seen is not None:
            gap = now - self.last_seen
            if gap >= self.RELEASE:
                self.reset()
            elif gap > self.MOTION_GRACE:
                # A short occlusion must not generate scroll from a reappearing hand.
                self.origin = self.previous = None
                self.travel = 0.
                self.settle.reset()
                self.ready = False
        self.last_seen = now
        center = two_finger_position(points)
        if not self.ready:
            if self.settle.observe(center, scale, now, .13) < .14:
                return 0
            self.ready = True
        if self.previous is None:
            self.origin = self.previous = center
            self.first_seen, self.scale = now, scale
            return 0
        dx, dy = center - self.previous
        self.previous = center
        if math.hypot(dx, dy) > .95 * self.scale or not .73 * self.scale <= scale <= 1.34 * self.scale:
            self.origin = self.previous = None
            self.travel = 0.
            self.settle.reset()
            self.ready = False
            return 0
        if not self.active:
            x, y = center - self.origin
            elapsed = now - self.first_seen
            if .08 <= elapsed <= .65 and abs(y) >= .35 * self.scale and abs(y) > 1.45 * abs(x):
                self.active = True
                self.last_step = self.last_motion = now
                return -1 if y > 0 else 1
            if elapsed > .65 or abs(x) > .42 * self.scale:
                self.origin, self.first_seen, self.scale = center, now, scale
            return 0
        if abs(dy) <= .018 * self.scale or abs(dy) < 1.15 * abs(dx):
            if self.last_motion is not None and now - self.last_motion > .16:
                self.travel = 0.
            return 0
        if self.last_motion is not None and now - self.last_motion > .16:
            self.travel = 0.
        self.last_motion = now
        if self.travel * dy < 0:
            self.travel = 0.
        self.travel += dy / self.scale
        if abs(self.travel) < .24 or now - self.last_step < self.STEP_INTERVAL:
            return 0
        steps = max(-3, min(3, int(self.travel / .24)))
        self.travel -= steps * .24
        self.last_step = now
        return -steps


class DesktopGestures:
    SAMPLE_GAP = .25
    RELEASE = .25
    MISSING_RELEASE = .50
    MOTION_GRACE = .14
    HOLD_GRACE = .10
    OFFSCREEN_REARM = {"RIGHT_CLICK", "THREE", "OPEN"}
    BRIGHTNESS_STEPS = {"BRIGHTER": 10, "DIMMER": -10}
    BRIGHTNESS_HOLD = .65
    BRIGHTNESS_INTERVAL = .35
    HOLDS = {"FIST": ("mute", 1.), "LEFT_CLICK": ("left_click", .18),
             "RIGHT_CLICK": ("right_click", .18)}

    def __init__(self):
        self.scroll = TwoFingerScroll()
        self.steady = SteadyHold()
        self.reset()

    def reset(self):
        self.last_sample = None
        self.latched = None
        self.missing_since = None
        self.scroll.reset()
        self._interrupt()

    def _interrupt(self):
        self.steady.reset()
        self.pose = self.released = None
        self.cursor = self.tip = None
        self.motion = deque()
        self.motion_seen = None
        self.motion_ready = False
        self.push_since = None
        self.hold_pause = None
        self.last_brightness_step = None

    def brightness_is_held(self, now):
        return (self.last_brightness_step is not None and self.last_sample is not None
                and now - self.last_sample <= self.SAMPLE_GAP)

    def _emit(self, name, value=None):
        self.latched = self.pose
        return DesktopAction(name, value)

    def update(self, points, now, width, height, *, desktop=False, mute=True,
               playback_latched=False, volume_engaged=False):
        """Return the observed pose and at most one action for this sample."""
        if self.last_sample is not None and now - self.last_sample > self.SAMPLE_GAP:
            self._interrupt()
        self.last_sample = now
        if points is None:
            self.last_brightness_step = None
            self.scroll.update(None, now, None)
            if self.missing_since is None:
                self.missing_since = now
            if self.latched in self.OFFSCREEN_REARM and now - self.missing_since >= self.MISSING_RELEASE:
                self.latched = None
            if self.motion_seen is not None and now - self.motion_seen <= self.MOTION_GRACE:
                # Keep the swipe baseline across motion blur. A hold must restart.
                self.steady.reset()
                self.push_since = None
                return None, None
            if self._pause_hold(now):
                return None, None
            self._interrupt()
            return None, None

        if (self.latched in self.OFFSCREEN_REARM and self.missing_since is not None
                and now - self.missing_since >= self.MISSING_RELEASE):
            self.latched = None
        self.missing_since = None
        palm = palm_size(points)
        pose = "VOLUME" if volume_engaged and volume_pinch(points, palm, engaged=True) else desktop_pose(points, palm)
        if not desktop or pose != self.pose:
            self.last_brightness_step = None
        if (desktop and pose != self.pose and self.motion_seen is not None
                and now - self.motion_seen <= self.MOTION_GRACE):
            # A briefly curled finger must not turn an ongoing swipe into a
            # different gesture or reset its travel distance.
            self.steady.reset()
            self.push_since = None
            return pose, None
        if pose not in self.HOLDS and pose != self.pose and self._pause_hold(now):
            return pose, None
        if pose != self.pose:
            self.pose = pose
            self.motion.clear()
            self.motion_seen = None
            self.motion_ready = False
            self.push_since = None
            self.steady.reset()
            self.tip = self.cursor = None
        elif self.hold_pause is not None:
            pause = now - self.hold_pause
            if pause > self.HOLD_GRACE:
                self.steady.reset()
            else:
                self.steady.skip(pause)
        self.hold_pause = None
        can_scroll = desktop and not playback_latched and self.latched is None and pose == "TWO"
        steps = self.scroll.update(points if can_scroll else None, now, palm)
        if steps:
            return pose, DesktopAction("scroll", steps)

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
            radius = .16 if action in ("left_click", "right_click") else .19
            if enabled and self.steady.observe(palm_center(points), palm, now, radius) >= hold:
                return pose, self._emit(action)
        if desktop and pose in self.BRIGHTNESS_STEPS:
            previous = self.last_brightness_step
            if previous is None:
                if self.steady.observe(palm_center(points), palm, now, .19) < self.BRIGHTNESS_HOLD:
                    return pose, None
            elif now - previous < self.BRIGHTNESS_INTERVAL:
                return pose, None
            self.last_brightness_step = now
            return pose, DesktopAction("brightness", self.BRIGHTNESS_STEPS[pose])
        if desktop and pose in ("THREE", "OPEN"):
            return pose, self._movement(points, now, palm, width)
        if desktop and pose == "POINT":
            return pose, self._pointer(points[8], now, palm, width, height)
        return pose, None

    def _pause_hold(self, now):
        if self.pose not in self.HOLDS or self.latched is not None:
            return False
        if self.hold_pause is None:
            self.hold_pause = now
        return now - self.hold_pause <= self.HOLD_GRACE

    def _pointer(self, tip, now, palm, width, height):
        if self.tip is None:
            if self.steady.observe(tip, palm, now, .15) < .15:
                return None
            self.tip = self.cursor = tip.copy()
            return None
        if _d(self.tip, tip) > min(.18 * width, .95 * palm):
            self.tip = self.cursor = None
            self.steady.reset()
            return None
        self.tip = tip.copy()
        previous = self.cursor
        if _d(tip, previous) < max(1.0, .036 * palm):
            return None
        self.cursor = previous + .38 * (tip - previous)
        dx, dy = self.cursor - previous
        return DesktopAction("pointer", (float(dx / width), float(dy / height)))

    def _movement(self, points, now, palm, frame_width):
        center = palm_center(points)
        width = _d(points[5], points[17])
        length = _d(points[0], points[9])
        if self.motion and _d(center, self.motion[-1][1]) > 1.35 * palm:
            self.motion.clear()
            self.motion_ready = False
            self.push_since = None
            self.steady.reset()
        self.motion_seen = now
        quiet = self.steady.observe(center, palm, now, .17)
        if not self.motion_ready:
            if quiet < .14:
                return None
            self.motion_ready = True
        self.motion.append((now, center, palm, width, length))
        while now - self.motion[0][0] > .8:
            self.motion.popleft()
        start, origin, size, old_width, old_length = self.motion[0]
        dx, dy = center - origin
        if len(self.motion) >= 3 and now - start >= .13:
            swipe_distance = max(.05 * frame_width, min(.88 * size, .12 * frame_width))
            sideways_travel = sum(abs(b[1][0] - a[1][0]) for a, b in pairwise(self.motion))
            if (abs(dx) >= swipe_distance and abs(dx) >= 1.35 * abs(dy)
                    and abs(dx) >= .70 * sideways_travel
                    and .68 * size <= palm <= 1.40 * size):
                action = "switch_apps" if self.pose == "OPEN" else "switch_windows"
                return self._emit(action, 1 if dx > 0 else -1)
            forward = (self.pose == "OPEN" and width >= 1.29 * old_width and length >= 1.29 * old_length
                       and palm >= 1.36 * size and math.hypot(dx, dy) < .65 * size)
            if forward:
                if self.push_since is None:
                    self.push_since = now
                if now - self.push_since >= .05:
                    return self._emit("minimize")
            else:
                self.push_since = None

        if self.pose == "THREE" and quiet >= .85:
            return self._emit("task_view")
        return None
