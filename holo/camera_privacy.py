"""Track whether the live camera can be used for gestures."""

import cv2


FRAME_TIMEOUT = .75

CAMERA_STATUS = {
    "checking": ("Checking camera", "Waiting for a clear feed"),
    "closed": ("Camera shutter closed", "Open the shutter to resume gestures"),
    "covered": ("Camera looks covered", "Check the privacy shutter or lighting"),
    "unavailable": ("Camera feed unavailable", "Waiting for the camera to reconnect"),
    "open": ("Camera open", "Show one full hand to use gestures"),
}


class CameraPrivacy:
    def __init__(self):
        self.state = "checking"
        self._candidate = None
        self._since = 0.
        self._sampled_at = float("-inf")

    def update(self, frame, captured_at, now, read_shutter=None):
        if frame is None or now - captured_at >= FRAME_TIMEOUT:
            self._candidate = None
            self.state = "unavailable"
        elif captured_at - self._sampled_at >= .09:
            self._sampled_at = captured_at
            closed = read_shutter() if read_shutter else None
            if closed is not None:
                self._candidate = None
                self.state = "closed" if closed else "open"
            else:
                # A passive shutter can only be inferred from a sustained,
                # nearly black, featureless image. Darkness is ambiguous.
                sample = cv2.resize(frame, (32, 18), interpolation=cv2.INTER_AREA)
                darkest, brightest = int(sample.min()), int(sample.max())
                covered = brightest <= 25 and brightest - darkest <= 8
                candidate = "covered" if covered else "open"
                if candidate != self._candidate:
                    self._candidate, self._since = candidate, captured_at
                delay = .6 if covered else .2
                if captured_at - self._since >= delay:
                    self.state = candidate
        return self.state
