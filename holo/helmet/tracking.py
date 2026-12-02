"""Fit the MediaPipe canonical face (cm) to landmarks in an unmirrored BGR image."""
import math

import cv2
import numpy as np

from .model import FacePose


# Selected vertices from MediaPipe's Apache-2.0 canonical_face_model.obj.
# https://github.com/google-ai-edge/mediapipe/tree/master/mediapipe/modules/face_geometry/data
# Right/left below follow the subject. Canonical axes: X subject-left,
# Y up, Z toward the nose. Camera axes: X image-right, Y down, Z forward.
LANDMARK_IDS = (1, 10, 152, 33, 263, 133, 362, 61, 291, 127, 356, 168)
CANONICAL = np.array([
    (0, -1.126865, 7.475604), (0, 8.261778, 4.481535), (0, -9.403378, 4.264492),
    (-4.445859, 2.663991, 3.173422), (4.445859, 2.663991, 3.173422),
    (-1.856432, 2.585245, 3.757904), (1.856432, 2.585245, 3.757904),
    (-2.456206, -4.342621, 4.283884), (2.456206, -4.342621, 4.283884),
    (-7.743095, 2.364999, -2.005167), (7.743095, 2.364999, -2.005167),
    (0, 3.271027, 5.236015),
], dtype=np.float64)


def intrinsics(width, height):
    # Same pinhole approximation is used for tracking and rendering.
    focal = float(width)
    return np.array([[focal, 0, width / 2], [0, focal, height / 2], [0, 0, 1.]])


def estimate_pose(points, width, height, timestamp):
    span = float(np.ptp(points, axis=0).max())
    if span < 16 or not np.isfinite(points).all():
        return None
    camera = intrinsics(width, height)
    tolerance = max(3.0, .065 * span)
    ok, rot, pos, inliers = cv2.solvePnPRansac(
        CANONICAL, points, camera, None, reprojectionError=tolerance,
        flags=cv2.SOLVEPNP_EPNP)
    if not ok or inliers is None or len(inliers) < 8:
        return None
    keep = inliers.ravel()
    rot, pos = cv2.solvePnPRefineLM(CANONICAL[keep], points[keep], camera, None, rot, pos)
    transform = np.eye(4)
    transform[:3, :3] = cv2.Rodrigues(rot)[0]
    transform[:3, 3] = pos.ravel()
    if not np.isfinite(transform).all() or pos[2, 0] <= 10 or transform[2, 2] >= 0:
        return None
    return FacePose(timestamp, tuple(transform.ravel()), len(keep) / len(points))


class MeshFaceTracker:
    def __init__(self, stills=False):
        import mediapipe as mp
        self.mesh = mp.solutions.face_mesh.FaceMesh(static_image_mode=stills, max_num_faces=1)
        self.last_frame_time = None

    def process(self, bgr_frame, timestamp):
        # Across a pause or a seek, the previous frame's tracking region can
        # point at an entirely different part of the new frame.
        if self.last_frame_time is not None and not 0 <= timestamp - self.last_frame_time <= .5:
            self.mesh.reset()
        self.last_frame_time = timestamp
        h, w = bgr_frame.shape[:2]
        sample = bgr_frame
        if w > 640:
            sample = cv2.resize(sample, (640, max(1, round(h * 640 / w))), interpolation=cv2.INTER_AREA)
        result = self.mesh.process(cv2.cvtColor(sample, cv2.COLOR_BGR2RGB))
        if not result.multi_face_landmarks:
            return None
        landmarks = result.multi_face_landmarks[0].landmark
        pixels = np.array([(landmarks[i].x * w, landmarks[i].y * h) for i in LANDMARK_IDS])
        return estimate_pose(pixels, w, h, timestamp)

    def close(self):
        self.mesh.close()


class PoseFilter:
    """Smooth translation and rotation on their own spaces; expire stale observations."""
    grace = .15

    def __init__(self):
        self.last = None

    def update(self, observation, now):
        if self.last and (now < self.last.timestamp or now - self.last.timestamp > self.grace):
            self.last = None
        if observation is None:
            return self.last
        if self.last is None:
            self.last = observation
            return observation

        old = np.reshape(self.last.matrix, (4, 4))
        new = np.reshape(observation.matrix, (4, 4))
        rotation = cv2.Rodrigues(old[:3, :3].T @ new[:3, :3])[0]
        translation = new[:3, 3] - old[:3, 3]
        # Follow deliberate movement quickly while damping sub-centimetre jitter.
        motion = max(np.linalg.norm(rotation) / .12, np.linalg.norm(translation) / 2)
        tau = .065 / (1 + min(motion, 5))
        alpha = -math.expm1(-(now - self.last.timestamp) / tau)
        result = old.copy()
        result[:3, :3] = old[:3, :3] @ cv2.Rodrigues(alpha * rotation)[0]
        result[:3, 3] += alpha * translation
        self.last = FacePose(now, tuple(result.ravel()), observation.confidence)
        return self.last
