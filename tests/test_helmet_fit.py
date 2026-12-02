import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from holo.helmet.fitting import FitControls, HelmetFit
from holo.helmet.model import FacePose
from holo.helmet.tracking import CANONICAL, PoseFilter, estimate_pose, intrinsics


def face_at(t, x=0., yaw=0.):
    transform = np.eye(4)
    transform[:3, :3] = cv2.Rodrigues(np.array([0., yaw, 0.]))[0] @ np.diag([1., -1., -1.])
    transform[:3, 3] = [x, 2, 80]
    return FacePose(t, tuple(transform.ravel()), 1.)


class FittingTests(unittest.TestCase):
    def test_recovers_pose_under_turn_with_one_bad_landmark(self):
        pose = face_at(0, -7, .6)
        matrix = np.reshape(pose.matrix, (4, 4))
        pixels = cv2.projectPoints(CANONICAL, cv2.Rodrigues(matrix[:3, :3])[0],
                                   matrix[:3, 3], intrinsics(960, 540), None)[0].reshape(-1, 2)
        pixels[1] += [90, 75]
        result = estimate_pose(pixels, 960, 540, 0)
        np.testing.assert_allclose(result.matrix, pose.matrix, atol=.001)
        self.assertIsNone(estimate_pose(pixels * 0, 960, 540, 1))

    def test_jitter_reduced_and_rotation_stays_rigid(self):
        filter_ = PoseFilter()
        filter_.update(face_at(0), 0)
        smoothed = filter_.update(face_at(.03, .3, .04), .03)
        matrix = np.reshape(smoothed.matrix, (4, 4))
        self.assertTrue(0 < matrix[0, 3] < .3)
        np.testing.assert_allclose(matrix[:3, :3].T @ matrix[:3, :3], np.eye(3), atol=1e-6)

    def test_hold_expires_then_reacquires_at_new_position(self):
        filter_ = PoseFilter()
        first, next_ = face_at(0), face_at(.7, 12, -.5)
        self.assertEqual(filter_.update(first, 0), first)
        self.assertEqual(filter_.update(None, .10), first)
        self.assertIsNone(filter_.update(None, .21))
        self.assertEqual(filter_.update(next_, .7), next_)

    def test_ear_anchors_respect_head_pose_and_subject_right(self):
        fit = HelmetFit()
        near = fit.ears(face_at(0), 960, 540)
        turned = fit.ears(face_at(1, yaw=.7), 960, 540)
        self.assertLess(near[0, 0], near[1, 0])
        self.assertGreater(near[1, 0] - near[0, 0], turned[1, 0] - turned[0, 0])

    def test_fit_controls_persist_and_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fit.json"
            controls = FitControls(path)
            initial = controls.fit
            controls.key(ord("g"))
            controls.key(ord("]"))
            controls.key(9)
            controls.key(ord("["))
            controls.key(ord("k"))
            restored = FitControls(path).fit
            self.assertEqual(restored.width, initial.width + .5)
            self.assertEqual(restored.height, initial.height - .5)
            self.assertEqual(restored.depth, initial.depth)
