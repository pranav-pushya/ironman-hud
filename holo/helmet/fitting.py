"""Fit dimensions in the canonical face's approximate centimetre coordinate system."""
import json
from dataclasses import asdict, dataclass, replace
from math import isfinite
from pathlib import Path

import cv2
import numpy as np

from .tracking import intrinsics


@dataclass(frozen=True)
class HelmetFit:
    # Starting proportions estimated from the front, turned and nodding reference views.
    width: float = 26.4
    height: float = 27.8
    depth: float = 27.1
    center_up: float = 3.8
    center_forward: float = -6.3
    ear_span: float = 23.2
    ear_up: float = 1.9
    ear_forward: float = -6.9

    def __post_init__(self):
        for field, value in asdict(self).items():
            low, high = (8, 52) if field in ("width", "height", "depth", "ear_span") else (-20, 20)
            if type(value) not in (int, float) or not isfinite(value) or not low <= value <= high:
                raise ValueError(f"Invalid helmet fit value for {field} (range {low} to {high})")

    def adjusted(self, field, amount):
        try:
            return replace(self, **{field: round(getattr(self, field) + amount, 1)})
        except ValueError:
            return self

    def transform(self):
        # Shell geometry looks along -Y, with extents +/-.78 X, +/-.77 Y and ~1 Z.
        return np.array([[self.width / 1.56, 0, 0, 0],
                         [0, 0, self.height / 2, self.center_up],
                         [0, -self.depth / 1.54, 0, self.center_forward],
                         [0, 0, 0, 1]])

    def ears(self, pose, width, height):
        # Subject's right ear projects to image-left in a frontal, unmirrored photo.
        points = np.array([[-self.ear_span/2, self.ear_up, self.ear_forward, 1],
                           [self.ear_span/2, self.ear_up, self.ear_forward, 1]])
        camera = points @ np.asarray(pose.matrix).reshape(4, 4)[:3].T
        pixels = camera @ intrinsics(width, height).T
        return pixels[:, :2] / pixels[:, 2:]

    @classmethod
    def load(cls, path: Path):
        if not path.exists():
            return cls()
        fields = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(fields, dict) or fields.keys() - cls.__dataclass_fields__.keys():
            raise ValueError("Unknown fields or invalid helmet fit file")
        return cls(**fields)

    def save(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        pending = path.with_suffix(".tmp")
        pending.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")
        pending.replace(path)


class FitControls:
    fields = tuple(HelmetFit.__dataclass_fields__)

    def __init__(self, path):
        self.path = path
        self.fit = HelmetFit.load(path)
        self.guides = False
        self.selected = 0
        self.message = ""

    def key(self, k):
        if k in (ord("g"), ord("G")):
            self.guides = not self.guides
        elif self.guides:
            if k == 9:
                self.selected = (self.selected + 1) % len(self.fields)
            elif k in (ord("["), ord("]")):
                self.fit = self.fit.adjusted(self.fields[self.selected], .5 if k == ord("]") else -.5)
                self.message = ""
            elif k in (ord("k"), ord("K")):
                try:
                    self.fit.save(self.path)
                    self.message = "Saved"
                except OSError as exc:
                    self.message = "Could not save"
                    print("Could not save helmet fit:", exc)

    def draw(self, frame, pose, mirrored):
        if not self.guides:
            return
        h, w = frame.shape[:2]
        if pose:
            for label, (x, y) in zip(("R", "L"), self.fit.ears(pose, w, h)):
                point = (round(w-1-x if mirrored else x), round(y))
                cv2.drawMarker(frame, point, (255, 235, 55), cv2.MARKER_CROSS, 14, 2)
                cv2.putText(frame, label, (point[0]+7, point[1]), 0, .5, (255, 235, 55), 1)
        field = self.fields[self.selected]
        lines = (f"{field}: {getattr(self.fit, field):.1f} cm   {self.message}",
                 "Tab: field   [ ]: adjust   K: save   G: hide")
        for i, line in enumerate(lines):
            xy = (12, h-30+i*20)
            cv2.putText(frame, line, xy, 0, .50, (0, 0, 0), 3, cv2.LINE_AA)
            cv2.putText(frame, line, xy, 0, .50, (230, 245, 255), 1, cv2.LINE_AA)
