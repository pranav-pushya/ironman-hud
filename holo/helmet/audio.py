"""Asynchronous local WAV playback for accepted live transitions."""
from pathlib import Path

from .model import HelmetState


class HelmetAudio:
    def __init__(self):
        import winsound
        self.device = winsound
        self.active = False
        self.enabled = True

    def play(self, state):
        if not self.enabled:
            return
        name = "deploy.wav" if state == HelmetState.CLOSING else "retract.wav"
        path = Path(__file__).with_name("assets") / name
        try:
            self.device.PlaySound(str(path), self.device.SND_FILENAME |
                                  self.device.SND_ASYNC | self.device.SND_NODEFAULT)
            self.active = True
        except (RuntimeError, OSError) as error:
            self.enabled = False
            print("Helmet audio unavailable:", error)

    def close(self):
        if self.active:
            self.device.PlaySound(None, 0)
            self.active = False
