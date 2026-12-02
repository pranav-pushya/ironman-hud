"""Windows master volume and an intentional pinch-and-drag gesture."""
import os

from .gestures import SteadyHold, _d, palm_center, palm_size, volume_pinch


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


class PreviewVolume:
    """In-memory audio endpoint for practicing gestures without system input."""
    def __init__(self):
        self.level = 0.5
        self.muted = False

    def refresh(self):
        return False

    def get_level(self):
        return self.level

    def set_level(self, level):
        self.level = level

    def get_mute(self):
        return self.muted

    def set_mute(self, muted):
        self.muted = muted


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
        self._hold = SteadyHold()
        self.reset()

    def reset(self):
        self._hold.reset()
        self._anchor = None
        self._previous = None
        self._size = None
        self._vertical_intent = False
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

    def update(self, points, now, frame_height):
        self.tick(now)
        if points is None or not self.enabled or not self.available:
            self.reset()
            return
        self._last_sample = now
        palm = palm_size(points)
        if not volume_pinch(points, palm, engaged=self._anchor is not None):
            self.reset()
            return
        # Moving the pinch itself should not change volume if the palm stays put.
        center = palm_center(points)
        if self._anchor is None:
            self.state = "HOLD"
            if self._hold.observe(center, palm, now, .18) < self.HOLD_SECONDS:
                return
            try:
                self.level = self.backend.get_level()
            except Exception as error:
                self._fail(error)
                return
            self._anchor = self._previous = center
            self._size = palm
            self._anchor_level = self.level
            self._last_write = now
        self.state = "ADJUSTING"
        if (_d(center, self._previous) > min(.16 * frame_height, .95 * self._size)
                or not .75 * self._size <= palm <= 1.32 * self._size):
            # A sudden tracker jump or a different hand needs a fresh hold.
            self.reset()
            return
        self._previous = center
        elapsed = now - self._last_write
        if elapsed < self.WRITE_INTERVAL:
            return
        dx, dy = center - self._anchor
        if abs(dx) > .7 * self._size and abs(dx) > abs(dy):
            self.reset()
            return
        dead_zone = max(.13 * self._size, .01 * frame_height)
        if not self._vertical_intent and abs(dy) < dead_zone:
            return
        if abs(dy) < .8 * abs(dx):
            return
        self._vertical_intent = True
        travel = dy if abs(dy) >= dead_zone else 0.
        desired = clamp(self._anchor_level - travel / frame_height * 2.0)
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
