"""Face-tracked helmet for the existing webcam and video loop."""
from contextlib import ExitStack

from .controller import HelmetController
from .earcup import EarcupTaps
from .fitting import FitControls
from .model import Faceplate, HelmetState, Trigger
from .preview import ShellPreview
from .tracking import MeshFaceTracker, PoseFilter


class FittedHelmet:
    def __init__(self, width, height, profile, faceplate=Faceplate.SILVER, *, sound=False,
                 auto_deploy=False, earcup=False, voice=False):
        self.controls = FitControls(profile)
        self.controller = HelmetController()
        self.controller.select_faceplate(faceplate)
        self.filter = PoseFilter()
        self.pose = None
        self.auto_deploy = auto_deploy
        self.last_j = -float("inf")
        self.audio = None
        self.taps = EarcupTaps() if earcup else None
        self.voice = None
        with ExitStack() as resources:
            self.tracker = MeshFaceTracker()
            resources.callback(self.tracker.close)
            self.renderer = ShellPreview(width, height, fitted=True)
            resources.callback(self.renderer.close)
            if sound:
                from .audio import HelmetAudio
                self.audio = HelmetAudio()
                resources.callback(self.audio.close)
            if voice:
                from .voice import JarvisVoice
                self.voice = JarvisVoice()
                resources.callback(self.voice.close)
            self.resources = resources.pop_all()

    def composite(self, raw, now, *, background=None, hand_samples=()):
        self.pose = self.filter.update(self.tracker.process(raw, now), now)
        if self.voice:
            command = self.voice.poll(now)
            if command:
                self.activate(command, now)
        if self.taps:
            height, width = raw.shape[:2]
            if self.taps.update(hand_samples, self.pose, self.controls.fit, width, height, now):
                self.activate(Trigger.RIGHT_EARCUP, now)
        if self.auto_deploy and self.pose is not None:
            self.auto_deploy = False
            self.activate(Trigger.PLAYBACK, now)
        state = self.controller.snapshot(now)
        if self.pose is not None and state.assembly > 0:
            self.renderer.armor.select(state.faceplate)
            return self.renderer.fitted_frame(raw, self.pose, self.controls.fit, state.assembly,
                                              background=background)
        return raw if background is None else background

    def activate(self, source, now):
        if self.pose is None and self.controller.snapshot(now).state == HelmetState.OPEN:
            return False
        accepted = self.controller.toggle(source, now)
        if accepted and self.audio:
            self.audio.play(self.controller.state)
        return accepted

    def key(self, k, now):
        if k in (ord("j"), ord("J")):
            # Window backends send repeat key-down events while J is held.
            if now-self.last_j >= .35:
                self.activate(Trigger.KEYBOARD, now)
            self.last_j = now
        elif k in (ord("c"), ord("C")):
            finish = Faceplate.CHROME if self.controller.faceplate == Faceplate.SILVER else Faceplate.SILVER
            self.controller.select_faceplate(finish)
            print("Faceplate:", finish.value)
        else:
            self.controls.key(k)

    def close(self):
        self.resources.close()
