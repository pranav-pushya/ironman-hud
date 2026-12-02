"""Human-readable feedback for the same poses that control the desktop."""


POSE_HINTS = {
    "POINT": ("Pointing", "Steady one finger, then move"),
    "TWO": ("Two fingers", "Move to scroll or hold for playback"),
    "THREE": ("Three fingers", "Hold for Task View or swipe sideways"),
    "OPEN": ("Open palm", "Steady first, then swipe or push"),
    "FIST": ("Closed fist", "Hold still to toggle mute"),
    "LEFT_CLICK": ("Left-click pinch", "Hold your fingertips together"),
    "RIGHT_CLICK": ("Right click pose", "Hold your hand steady"),
    "BRIGHTER": ("Thumbs up", "Hold to brighten the display"),
    "DIMMER": ("Thumbs down", "Hold to dim the display"),
    "VOLUME": ("Volume pinch", "Hold thumb + index steady"),
    "OTHER": ("Hand detected", "Show a clear gesture"),
}


ACTION_TITLES = {
    "mute": "Toggle mute", "pointer": "Move pointer", "scroll": "Scroll",
    "left_click": "Left click", "right_click": "Right click",
    "switch_apps": "Switch apps", "switch_windows": "Switch windows",
    "minimize": "Minimize window", "task_view": "Open Task View",
}


def gesture_hint(pose, gestures, volume, media, desktop_enabled):
    title, detail = POSE_HINTS.get(pose, POSE_HINTS["OTHER"])
    if pose == "VOLUME":
        if not volume or not volume.enabled or not volume.available:
            detail = "Volume control is unavailable"
        elif volume.state == "ADJUSTING":
            detail = "Move up or down to change volume"
    elif pose == "TWO":
        if desktop_enabled and gestures.scroll.active:
            detail = "Move vertically to scroll"
        elif media and media.latched:
            detail = "Lower fingers before repeating"
        elif not desktop_enabled:
            detail = "Hold for play / pause" if media else "Media control is off"
        elif not media:
            detail = "Steady first, then move to scroll"
    elif pose == "FIST" and (not volume or not volume.enabled or not volume.available):
        detail = "Volume control is unavailable"
    elif pose == gestures.latched:
        detail = "Release the pose before repeating"
    elif not desktop_enabled and pose not in ("FIST", "OTHER"):
        detail = "Use run-desktop.bat for this action"
    elif pose in ("BRIGHTER", "DIMMER") and gestures.last_brightness_step is not None:
        detail = "Open palm to stop adjusting"
    return title, detail


class GestureFeedback:
    """Stabilize text and let action results briefly take priority over hints."""

    def __init__(self):
        self.candidate = None
        self.since = 0.
        self.last_hint_at = 0.
        self.last_hint = None
        self.notice_until = 0.
        self.last_notice = None
        self.notice_at = 0.

    def update(self, hint, notice, now):
        if hint != self.candidate:
            self.candidate, self.since = hint, now
        if notice and (notice != self.last_notice or now - self.notice_at >= .45):
            self.last_notice, self.notice_at = notice, now
            self.notice_until = now + .85
            return notice
        if not hint or now < self.notice_until or now - self.since < .10:
            return None
        if hint != self.last_hint or now - self.last_hint_at >= .85 or self.notice_at > self.last_hint_at:
            self.last_hint, self.last_hint_at = hint, now
            return hint
        return None
