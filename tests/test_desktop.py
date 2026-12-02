import unittest
from unittest.mock import Mock

import numpy as np

from holo.desktop_gestures import DesktopGestures
from holo.windows_desktop import WindowsDesktop


def hand(pose):
    points = np.full((21, 2), (240., 300.))
    fingers = {
        "FIST": (), "UP": (), "DOWN": (), "OPEN": (8, 12, 16, 20),
        "THREE": (8, 12, 16), "PEACE": (8, 12), "POINT": (8,),
        "LEFT": (8,), "RIGHT": (8,), "VOLUME": (8,),
    }[pose]
    for base, pip, tip, x in ((5, 6, 8, 211), (9, 10, 12, 232),
                              (13, 14, 16, 254), (17, 18, 20, 272)):
        points[base] = (x, 225)
        points[pip] = (x, 194)
        points[tip] = (x, 151 if tip in fingers else 231)
    points[2], points[3], points[4] = (187, 268), (188, 243), (214, 234)
    if pose == "OPEN":
        points[4] = (165, 222)
    elif pose == "UP":
        points[3], points[4] = (188, 234), (188, 212)
    elif pose == "DOWN":
        points[3], points[4] = (188, 298), (188, 324)
    elif pose in ("LEFT", "RIGHT", "VOLUME"):
        tip = {"LEFT": 12, "RIGHT": 16, "VOLUME": 8}[pose]
        points[tip, 1] = 170
        points[4] = points[tip] + (1, 0)
    return points


class DesktopGestureTests(unittest.TestCase):
    def setUp(self):
        self.control = DesktopGestures()
        self.now = 0.

    def feed(self, pose, frames, *, desktop=True, mute=True, motion=lambda i: 0, scale=lambda i: 1):
        commands = []
        for frame in range(frames):
            points = None if pose is None else hand(pose)
            if points is not None:
                center = np.mean(points[[0, 5, 9, 13, 17]], axis=0)
                points = center + (points - center) * scale(frame) + (motion(frame), 0)
            _, command = self.control.update(points, self.now, 640, 480, desktop=desktop, mute=mute)
            self.now += .05
            if command:
                commands.append((command.name, command.value))
        return commands

    def test_fist_mutes_once_and_requires_release_after_tracking_loss(self):
        self.assertEqual(self.feed("FIST", 19, desktop=False), [])
        self.assertEqual(self.feed("FIST", 25, desktop=False), [("mute", None)])
        self.feed(None, 12)
        self.assertEqual(self.feed("FIST", 30), [])
        self.feed("PEACE", 8)
        self.assertEqual(self.feed("FIST", 27), [("mute", None)])

    def test_thumb_direction_does_not_mute_and_desktop_can_be_disabled(self):
        self.assertEqual(self.feed("UP", 20, desktop=False), [])
        self.feed("PEACE", 8)
        self.assertEqual(self.feed("UP", 20), [("brightness", 10)])
        self.feed("PEACE", 8)
        self.assertEqual(self.feed("DOWN", 20), [("brightness", -10)])
        self.feed("PEACE", 8)
        self.assertEqual(self.feed("FIST", 30, mute=False), [])

    def test_two_click_targets_and_volume_gesture_are_distinct(self):
        self.assertEqual(self.feed("LEFT", 15), [("left_click", None)])
        self.feed("PEACE", 8)
        self.assertEqual(self.feed("RIGHT", 15), [("right_click", None)])
        self.feed("PEACE", 8)
        self.assertEqual(self.feed("VOLUME", 25), [])

    def test_swipe_and_hold_trigger_different_three_finger_actions(self):
        self.assertEqual(self.feed("THREE", 12, motion=lambda i: -18 * i), [("switch_windows", -1)])
        self.assertEqual(self.feed("THREE", 25), [])
        self.feed("PEACE", 8)
        self.assertEqual(self.feed("THREE", 25), [("task_view", None)])

    def test_open_palm_distinguishes_swipe_from_approach(self):
        self.assertEqual(self.feed("OPEN", 25), [])
        self.assertEqual(self.feed("OPEN", 13, motion=lambda i: 17 * i), [("switch_apps", 1)])
        self.feed("PEACE", 8)
        self.assertEqual(self.feed("OPEN", 13, scale=lambda i: 1 + .08 * i), [("minimize", None)])

    def test_pointer_is_clutched_and_does_not_jump_on_reentry(self):
        self.assertEqual(self.feed("POINT", 3), [])
        moved = self.feed("POINT", 8, motion=lambda i: 4 * i)
        self.assertTrue(moved)
        self.assertTrue(all(name == "pointer" and delta[0] > 0 for name, delta in moved))
        self.assertEqual(self.feed(None, 4), [])
        self.assertEqual(self.feed("POINT", 4, motion=lambda i: -130), [])


class WindowSwitchTests(unittest.TestCase):
    def test_windows_remain_in_order_and_reverse_swipe_returns(self):
        backend = WindowsDesktop.__new__(WindowsDesktop)
        backend.window_order, backend.app_order = [], []
        backend.foreground = Mock(side_effect=[1, 2, 3])
        backend._windows = Mock(side_effect=[[1, 2, 3], [2, 1, 3], [3, 2, 1]])
        backend.is_minimized = Mock(return_value=False)
        backend.activate = Mock(return_value=True)
        for direction in (1, 1, -1):
            backend.switch(direction)
        self.assertEqual([call.args[0] for call in backend.activate.call_args_list], [2, 3, 2])

    def test_apps_skip_other_windows_from_same_program(self):
        backend = WindowsDesktop.__new__(WindowsDesktop)
        backend.window_order, backend.app_order = [], []
        backend.foreground = Mock(return_value=1)
        backend._windows = Mock(return_value=[1, 2, 3])
        backend._app_key = lambda hwnd: "editor" if hwnd in (1, 2) else "browser"
        backend.is_minimized = Mock(return_value=True)
        backend.show_window = Mock(return_value=True)
        backend.activate = Mock(return_value=True)
        backend.switch(1, apps=True)
        backend.show_window.assert_called_once_with(3, 9)
        backend.activate.assert_called_once_with(3)
