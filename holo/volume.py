"""Windows master volume and an intentional pinch-and-drag gesture."""
import math
import os


def clamp(value):
    return max(0.0, min(1.0, value))


class WindowsVolume:
    """Access the default playback device independently of window focus."""

    def __init__(self):
        if os.name != "nt":
            raise RuntimeError("System volume control is supported on Windows only.")
        from pycaw.pycaw import AudioUtilities

        self._audio = AudioUtilities
        self._device_id = None
        self._endpoint = None
        self.refresh()

    def refresh(self):
        device = self._audio.GetSpeakers()
        if device is None:
            raise RuntimeError("No default audio output device is available.")
        changed = device.id != self._device_id
        if changed:
            self._endpoint = device.EndpointVolume
            self._device_id = device.id
        return changed

    def get_level(self):
        return float(self._endpoint.GetMasterVolumeLevelScalar())

    def get_mute(self):
        return bool(self._endpoint.GetMute())

    def set_mute(self, muted):
        self._endpoint.SetMute(int(muted), None)

    def set_level(self, level):
        # Preserve the user's mute setting; this controls the volume slider only.
        self._endpoint.SetMasterVolumeLevelScalar(clamp(level), None)


class PinchVolumeControl:
    HOLD_SECONDS = 0.35
    SAMPLE_TIMEOUT = 0.25
    WRITE_INTERVAL = 0.06

    def __init__(self, backend, log=print):
        self.backend = backend
        self.log = log
        self.enabled = True
        self.available = True
        self.level = backend.get_level()
        self.muted = backend.get_mute()
        self._last_poll = None
        self._last_write = None
        self._last_sample = None
        self.reset()

    def reset(self):
        self._pinch_since = None
        self._anchor_y = None
        self._previous_y = None
        self._anchor_level = None
        self.state = "READY"

    def toggle(self):
        self.enabled = not self.enabled
        self.reset()

    def toggle_mute(self):
        self.backend.refresh()
        muted = not self.backend.get_mute()
        self.backend.set_mute(muted)
        self.muted = muted
        self.reset()
        return muted

    def _fail(self, error):
        self.available = False
        self.reset()
        self.log("[WARNING] Volume control stopped: %s" % error)

    def tick(self, now):
        """Stop promptly on stale tracking; keep the slider/device in sync."""
        if self._last_sample is not None and now - self._last_sample > self.SAMPLE_TIMEOUT:
            self.reset()
        if not self.available or not self.enabled:
            return
        if self._last_poll is None or now - self._last_poll >= 0.5:
            try:
                changed = self.backend.refresh()
                level = self.backend.get_level()
                if changed or abs(level - self.level) > 0.02:
                    self.reset()
                self.level = level
                self.muted = self.backend.get_mute()
                self._last_poll = now
            except Exception as error:
                self._fail(error)

    @staticmethod
    def _distance(a, b):
        return math.hypot(float(a[0] - b[0]), float(a[1] - b[1]))

    def update(self, points, now, frame_height):
        self.tick(now)
        if points is None or not self.enabled or not self.available:
            self.reset()
            return
        self._last_sample = now
        palm = max(self._distance(points[0], points[9]),
                   1.25 * self._distance(points[5], points[17]), 1.0)
        pinch = self._distance(points[4], points[8]) / palm
        # Hysteresis avoids flickering. A curled index/fist must not engage it.
        threshold = 0.42 if self._pinch_since is not None else 0.28
        extended = (self._distance(points[8], points[0]) > 0.9 * palm
                    and self._distance(points[8], points[5]) > 0.35 * palm)
        if not extended or pinch >= threshold:
            self.reset()
            return
        y = float(points[4][1] + points[8][1]) / (2.0 * frame_height)
        if self._pinch_since is None:
            self._pinch_since = now
            self.state = "HOLD"
            return
        if now - self._pinch_since < self.HOLD_SECONDS:
            return
        if self._anchor_y is None:
            try:
                self.level = self.backend.get_level()
            except Exception as error:
                self._fail(error)
                return
            self._anchor_y = self._previous_y = y
            self._anchor_level = self.level
            self._last_write = now
        self.state = "ADJUSTING"
        if abs(y - self._previous_y) > 0.16:
            # A sudden tracker jump or a different hand needs a fresh hold.
            self.reset()
            return
        self._previous_y = y
        elapsed = now - self._last_write
        if elapsed < self.WRITE_INTERVAL:
            return
        desired = clamp(self._anchor_level + (self._anchor_y - y) * 2.0)
        if abs(desired - self.level) < 0.02:
            return
        # Limit motion-driven changes to 80 percentage points per second.
        step = 0.8 * min(elapsed, 0.1)
        level = round(clamp(self.level + max(-step, min(step, desired - self.level))), 2)
        try:
            self.backend.set_level(level)
            increasing = level > self.level
            self.level = level
            self._last_write = now
            return increasing
        except Exception as error:
            self._fail(error)


def draw_volume_panel(image, control):
    import cv2
    from .fx import CYAN, ORANGE, WHITE, text

    width = min(360, image.shape[1] - 24)
    if width < 180 or image.shape[0] < 120:
        return
    x, y = image.shape[1] - width - 12, 12
    cv2.rectangle(image, (x, y), (x + width, y + 98), (25, 20, 12), -1)
    color = ORANGE if control and control.state == "ADJUSTING" else CYAN
    cv2.rectangle(image, (x, y), (x + width, y + 98), color, 1)
    if control is None or not control.available:
        title, hint = "VOLUME UNAVAILABLE", "See console for audio setup details"
    elif not control.enabled:
        title, hint = "VOLUME PAUSED", "Press V to enable hand volume control"
    else:
        title = "VOLUME %d%%%s" % (round(control.level * 100), "  MUTED" if control.muted else "")
        hint = {"READY": "Pinch thumb + index; hold briefly",
                "HOLD": "Keep pinching to engage...",
                "ADJUSTING": "ADJUSTING: up / down; release to stop"}[control.state]
        cv2.rectangle(image, (x + 12, y + 40), (x + width - 12, y + 47), (65, 65, 65), -1)
        end = x + 12 + int((width - 24) * clamp(control.level))
        cv2.rectangle(image, (x + 12, y + 40), (end, y + 47), color, -1)
    text(image, title, (x + 12, y + 26), color, 0.52)
    text(image, hint, (x + 12, y + 68), WHITE, 0.4)
    footer = "V: pause / resume volume" if control and control.available else "Reconnect audio, then restart the app"
    text(image, footer, (x + 12, y + 87), CYAN, 0.38)
