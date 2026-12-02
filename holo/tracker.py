#dev/creator=tubakhxn
from __future__ import annotations

import math
import os
import threading
from collections import deque
from typing import NamedTuple
import urllib.request
import numpy as np
import cv2

MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
             "hand_landmarker/float16/1/hand_landmarker.task")

class OneEuro:
    def __init__(self, mincutoff=1.0, beta=9.0, dcutoff=1.0):
        self.mc, self.beta, self.dc = mincutoff, beta, dcutoff
        self.x = None
        self.dx = None
        self.t = None

    @staticmethod
    def _a(dt, fc):
        tau = 1.0 / (2 * math.pi * fc)
        return 1.0 / (1.0 + tau / dt)

    def reset(self):
        self.x = None

    def __call__(self, x, t):
        if self.x is None:
            self.x, self.dx, self.t = x.copy(), np.zeros_like(x), t
            return x
        dt = max(1e-3, t - self.t)
        dx = (x - self.x) / dt
        self.dx = self._a(dt, self.dc) * dx + (1 - self._a(dt, self.dc)) * self.dx
        cutoff = self.mc + self.beta * np.abs(self.dx)
        a = 1.0 / (1.0 + (1.0 / (2 * math.pi * cutoff)) / dt)
        self.x = a * x + (1 - a) * self.x
        self.t = t
        return self.x.copy()

class HandResult:
    def __init__(self, lm, score, label):
        self.lm = lm
        self.score = score
        self.label = label

class HandTracker:
    def __init__(self, model_dir, log=print, complexity=0, max_width=480):
        self.log = log
        self.backend = None
        self._legacy = None
        self._task = None
        self.max_width = max_width
        import mediapipe as mp
        self.mp = mp
        if hasattr(mp, "solutions") and hasattr(mp.solutions, "hands"):
            self._legacy = mp.solutions.hands.Hands(
                static_image_mode=False, max_num_hands=1, model_complexity=complexity,
                min_detection_confidence=0.55, min_tracking_confidence=0.5)
            self.backend = "mediapipe-solutions (bundled model)"
        else:
            self._init_tasks(model_dir)
            self.backend = "mediapipe-tasks HandLandmarker"

    def _init_tasks(self, model_dir):
        from mediapipe.tasks import python as mpt
        from mediapipe.tasks.python import vision
        os.makedirs(model_dir, exist_ok=True)
        path = os.path.join(model_dir, "hand_landmarker.task")
        if not os.path.exists(path):
            self.log("Downloading hand landmark model (one time, ~7 MB)...")
            try:
                tmp = path + ".part"
                urllib.request.urlretrieve(MODEL_URL, tmp)
                os.replace(tmp, path)
            except Exception as e:
                raise RuntimeError(
                    "Could not download the hand model (%s).\nDownload it manually from:\n  %s\n"
                    "and save it as:\n  %s" % (e, MODEL_URL, path))
        opts = vision.HandLandmarkerOptions(
            base_options=mpt.BaseOptions(model_asset_path=path),
            running_mode=vision.RunningMode.VIDEO, num_hands=1,
            min_hand_detection_confidence=0.55, min_tracking_confidence=0.5)
        self._task = vision.HandLandmarker.create_from_options(opts)

    def process(self, bgr, ts_ms):
        h, w = bgr.shape[:2]
        if w > self.max_width:
            bgr = cv2.resize(bgr, (self.max_width, int(h * self.max_width / w)), interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        if self._legacy is not None:
            rgb.flags.writeable = False
            r = self._legacy.process(rgb)
            if not r.multi_hand_landmarks:
                return None
            lm = np.array([[p.x, p.y] for p in r.multi_hand_landmarks[0].landmark], np.float32)
            sc, lab = 0.9, ""
            if r.multi_handedness:
                c = r.multi_handedness[0].classification[0]
                sc, lab = c.score, c.label
            return HandResult(lm, float(sc), lab)
        img = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb)
        r = self._task.detect_for_video(img, int(ts_ms))
        if not r.hand_landmarks:
            return None
        lm = np.array([[p.x, p.y] for p in r.hand_landmarks[0]], np.float32)
        c = r.handedness[0][0]
        return HandResult(lm, float(c.score), c.category_name)

    def close(self):
        try:
            if self._legacy:
                self._legacy.close()
            if self._task:
                self._task.close()
        except Exception:
            pass

class HandSample(NamedTuple):
    timestamp: float
    result: HandResult | None
    mirrored: bool


class AsyncTracker:

    def __init__(self, tracker, *, keep_samples=False):
        self.tr = tracker
        self.cv = threading.Condition()
        self.frame, self.ts, self.res, self.seq, self.run = None, 0, None, 0, True
        self.mirror = self.result_mirrored = False
        self.result_timestamp = 0.
        self.samples = deque(maxlen=32) if keep_samples else None
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def submit(self, frame, ts_ms, *, mirror=False):
        with self.cv:
            if not self.run:
                return
            self.frame, self.ts, self.mirror = frame, ts_ms, mirror
            self.cv.notify()

    def _loop(self):
        while self.run:
            with self.cv:
                if self.frame is None:
                    self.cv.wait(0.1)
                f, ts, mirror, self.frame = self.frame, self.ts, self.mirror, None
            if f is None:
                continue
            try:
                r = self.tr.process(cv2.flip(f, 1) if mirror else f, ts)
            except Exception:
                r = None
            with self.cv:
                self.res = r
                self.result_mirrored = mirror
                self.result_timestamp = ts / 1000.
                if self.samples is not None:
                    self.samples.append(HandSample(ts/1000., r, mirror))
                self.seq += 1
                self.cv.notify_all()

    def latest(self):
        with self.cv:
            return self.res, self.seq

    def latest_timed(self):
        with self.cv:
            return self.res, self.seq, self.result_timestamp

    def take_samples(self, mirror):
        with self.cv:
            batch = list(self.samples)
            self.samples.clear()
            result = self.res if self.result_mirrored == mirror else None
            return result, self.seq, batch

    def close(self):
        with self.cv:
            self.run = False
            self.frame = None
            self.cv.notify()
        self.thread.join()
