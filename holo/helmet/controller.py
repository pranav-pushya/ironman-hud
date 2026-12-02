"""One animation clock for all activation methods; no device or engine imports."""
import math

from .model import Faceplate, HelmetFrame, HelmetState, Trigger


class HelmetController:
    def __init__(self, duration=1.4, cooldown=0.6, *, initially_closed=False):
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("Animation duration must be positive and finite")
        if not math.isfinite(cooldown) or cooldown < 0:
            raise ValueError("Cooldown must be nonnegative and finite")
        self.duration = duration
        self.cooldown = cooldown
        self.faceplate = Faceplate.SILVER
        self.state = HelmetState.CLOSED if initially_closed else HelmetState.OPEN
        self._started = None
        self._last_trigger = -math.inf
        self.last_source = None

    def select_faceplate(self, faceplate):
        self.faceplate = Faceplate(faceplate)

    def snapshot(self, now):
        if not math.isfinite(now):
            raise ValueError("Use a finite monotonic timestamp")
        progress = 0.0 if self._started is None else min(1.0, max(0.0, (now - self._started) / self.duration))
        if self.state == HelmetState.CLOSING:
            assembly = progress
            if progress >= 1:
                self.state = HelmetState.CLOSED
        elif self.state == HelmetState.OPENING:
            assembly = 1.0 - progress
            if progress >= 1:
                self.state = HelmetState.OPEN
        else:
            assembly = float(self.state == HelmetState.CLOSED)
        return HelmetFrame(self.state, assembly, self.faceplate)

    def toggle(self, source, now):
        source = Trigger(source)
        self.snapshot(now)
        if self.state in (HelmetState.CLOSING, HelmetState.OPENING):
            return False
        if now - self._last_trigger < self.cooldown:
            return False
        self.state = HelmetState.CLOSING if self.state == HelmetState.OPEN else HelmetState.OPENING
        self._started = self._last_trigger = now
        self.last_source = source
        return True
