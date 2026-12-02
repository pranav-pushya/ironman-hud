"""Deliberate peace-sign gesture for the Windows play/pause media key."""
import ctypes
from ctypes import wintypes
import os

from .gestures import GestureRecognizer, SteadyHold, palm_size, two_finger_position


class KeyboardInput(ctypes.Structure):
    _fields_ = [("key", wintypes.WORD), ("scan", wintypes.WORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("extra", ctypes.c_size_t)]


class MouseInput(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG),
                ("data", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class InputData(ctypes.Union):
    _fields_ = [("keyboard", KeyboardInput), ("mouse", MouseInput)]


class Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("data", InputData)]


class WindowsMedia:
    def __init__(self):
        if os.name != "nt":
            raise OSError("Media keys require Windows.")
        self.send_input = ctypes.WinDLL("user32", use_last_error=True).SendInput
        self.send_input.argtypes = (wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int)
        self.send_input.restype = wintypes.UINT

    def toggle(self):
        # A matched key-down/key-up pair behaves like the keyboard media button.
        events = (Input * 2)()
        for event in events:
            event.type = 1  # INPUT_KEYBOARD
            event.data.keyboard.key = 0xB3  # VK_MEDIA_PLAY_PAUSE
            event.data.keyboard.flags = 1  # KEYEVENTF_EXTENDEDKEY
        events[1].data.keyboard.flags |= 2  # KEYEVENTF_KEYUP
        sent = self.send_input(2, events, ctypes.sizeof(Input))
        if sent != 2:
            if sent == 1:
                self.send_input(1, ctypes.byref(events[1]), ctypes.sizeof(Input))
            raise OSError("Windows could not deliver the play/pause media key.")


class PeaceMediaControl:
    HOLD_SECONDS = 0.6
    RELEASE_SECONDS = 0.35
    SAMPLE_TIMEOUT = 0.25

    def __init__(self, backend, log=print):
        self.backend = backend
        self.log = log
        self.recognizer = GestureRecognizer()
        self._hold = SteadyHold()
        self._released_since = None
        self._last_sample = None
        self._latched = False
        self.failed = False

    @property
    def latched(self):
        return self._latched

    def tick(self, now):
        if self._last_sample is not None and now - self._last_sample > self.SAMPLE_TIMEOUT:
            self._hold.reset()
            self._released_since = None

    def update(self, points, now, *, scrolling=False, peace_pose=None):
        self.failed = False
        self.tick(now)
        self._last_sample = now
        if points is None:
            # Occlusion is not a deliberate release. Keep the one-shot latch.
            self._hold.reset()
            self._released_since = None
            return False
        if peace_pose is None:
            peace_pose = self.recognizer.classify(points) == "PEACE"
        if not peace_pose:
            self._hold.reset()
            if self._released_since is None:
                self._released_since = now
            if now - self._released_since >= self.RELEASE_SECONDS:
                self._latched = False
            return False
        self._released_since = None
        if self._latched:
            return False
        if scrolling:
            self._hold.reset()
            return False
        center, scale = two_finger_position(points), palm_size(points)
        if self._hold.observe(center, scale, now, .12) < self.HOLD_SECONDS:
            return False
        self._latched = True
        try:
            self.backend.toggle()
            self.log("Play/pause media command sent.")
            return True
        except OSError as error:
            self.failed = True
            self.log("[WARNING] Media control unavailable: %s" % error)
            return False
