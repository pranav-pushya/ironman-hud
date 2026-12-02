import unittest
import ctypes
from queue import Queue
from unittest.mock import Mock

import numpy as np

from holo.desktop_gestures import DesktopGestures
from holo.gestures import interaction_points
from holo.media import PeaceMediaControl
from holo.windows_desktop import WindowsDesktop, w


def hand(pose):
    points = np.full((21, 2), (240., 300.))
    fingers = {
        "FIST": (), "UP": (), "DOWN": (), "OPEN": (8, 12, 16, 20),
        "THREE": (8, 12, 16), "PEACE": (8, 12), "POINT": (8,),
        "LEFT": (8,), "RIGHT": (8,), "VOLUME": (8,), "SHAKA": (20,),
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
    elif pose == "SHAKA":
        points[3], points[4] = (166, 266), (144, 260)
    elif pose in ("LEFT", "RIGHT", "VOLUME"):
        tip = {"LEFT": 12, "RIGHT": 16, "VOLUME": 8}[pose]
        points[tip, 1] = 170
        points[4] = points[tip] + (1, 0)
    return points


class DesktopGestureTests(unittest.TestCase):
    def setUp(self):
        self.control = DesktopGestures()
        self.now = 0.

    def feed(self, pose, frames, *, desktop=True, mute=True, motion=lambda i: 0, vertical=lambda i: 0,
             scale=lambda i: 1, transform=lambda points: points):
        commands = []
        for frame in range(frames):
            points = None if pose is None else transform(hand(pose))
            if points is not None:
                center = np.mean(points[[0, 5, 9, 13, 17]], axis=0)
                points = center + (points - center) * scale(frame) + (motion(frame), vertical(frame))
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

    def test_brightness_repeats_in_both_directions_and_open_palm_stops_it(self):
        up = self.feed("UP", 38)
        self.assertGreaterEqual(len(up), 3)
        self.assertTrue(all(command == ("brightness", 10) for command in up))
        self.assertTrue(self.control.brightness_is_held(self.now))
        self.assertEqual(self.feed("OPEN", 1), [])
        self.assertFalse(self.control.brightness_is_held(self.now))
        self.assertEqual(self.feed("UP", 12), [])  # A fresh hold must settle again.
        down = self.feed("DOWN", 37)
        self.assertGreaterEqual(len(down), 3)
        self.assertTrue(all(command == ("brightness", -10) for command in down))
        self.feed(None, 1)
        self.assertFalse(self.control.brightness_is_held(self.now))

    def test_brightness_stops_when_camera_samples_go_stale(self):
        self.feed("UP", 22)
        self.assertTrue(self.control.brightness_is_held(self.now))
        self.now += .30
        self.assertFalse(self.control.brightness_is_held(self.now))
        self.assertEqual(self.feed("UP", 2), [])

    def test_two_click_targets_and_volume_gesture_are_distinct(self):
        self.assertEqual(self.feed("LEFT", 15), [("left_click", None)])
        self.feed("PEACE", 8)
        self.assertEqual(self.feed("RIGHT", 15), [("right_click", None)])
        self.feed("PEACE", 8)
        self.assertEqual(self.feed("VOLUME", 25), [])

    def test_engaged_volume_does_not_steal_a_clear_left_click(self):
        points = hand("LEFT")
        points[8] = points[12] + (-17., 0.)
        pose, action = self.control.update(points, 0., 640, 480, desktop=True, volume_engaged=True)
        self.assertEqual(pose, "LEFT_CLICK")
        self.assertIsNone(action)

    def test_shaka_right_click_rearms_with_a_deliberate_offscreen_release(self):
        self.assertEqual(self.feed("SHAKA", 16), [("right_click", None)])
        self.feed(None, 2)
        self.assertEqual(self.feed("SHAKA", 12), [])
        self.feed(None, 12)
        self.assertEqual(self.feed("SHAKA", 12), [("right_click", None)])

    def test_tilted_thumb_still_changes_brightness(self):
        angle = np.deg2rad(49)
        rotation = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
        skew = lambda points: (points - points[0]) @ rotation + points[0]
        self.assertEqual(self.feed("UP", 18, transform=skew), [("brightness", 10)])
        self.feed("PEACE", 8)
        self.assertEqual(self.feed("DOWN", 18, transform=skew), [("brightness", -10)])

    def test_swipe_and_hold_trigger_different_three_finger_actions(self):
        self.feed("THREE", 5)
        self.assertEqual(self.feed("THREE", 12, motion=lambda i: -18 * i), [("switch_windows", -1)])
        self.assertEqual(self.feed("THREE", 25), [])
        self.feed("PEACE", 8)
        self.assertEqual(self.feed("THREE", 25), [("task_view", None)])

    def test_open_palm_distinguishes_swipe_from_approach(self):
        self.assertEqual(self.feed("OPEN", 25), [])
        self.assertEqual(self.feed("OPEN", 13, motion=lambda i: 17 * i), [("switch_apps", 1)])
        self.feed("PEACE", 8)
        self.feed("OPEN", 5)
        self.assertEqual(self.feed("OPEN", 13, scale=lambda i: 1 + .08 * i), [("minimize", None)])

    def test_short_swipe_survives_a_missing_sample_or_a_misread_finger(self):
        self.feed("OPEN", 5)
        self.feed("OPEN", 3, motion=lambda i: 8 * i)
        self.feed(None, 1)
        self.assertEqual(self.feed("OPEN", 5, motion=lambda i: 30 + 12 * i), [("switch_apps", 1)])
        self.feed(None, 12)
        self.feed("THREE", 5)
        self.feed("THREE", 3, motion=lambda i: -8 * i)
        self.feed("PEACE", 1, motion=lambda i: -24)
        self.assertEqual(self.feed("THREE", 5, motion=lambda i: -30 - 12 * i), [("switch_windows", -1)])

    def test_pointer_is_clutched_and_does_not_jump_on_reentry(self):
        self.assertEqual(self.feed("POINT", 3), [])
        moved = self.feed("POINT", 8, motion=lambda i: 4 * i)
        self.assertTrue(moved)
        self.assertTrue(all(name == "pointer" and delta[0] > 0 for name, delta in moved))
        self.assertEqual(self.feed(None, 4), [])
        self.assertEqual(self.feed("POINT", 4, motion=lambda i: -130), [])

    def test_pointer_absorbs_small_jitter_and_a_hold_tolerates_one_misread(self):
        self.assertEqual(self.feed("POINT", 16, motion=lambda i: i % 2), [])
        self.feed("FIST", 14)
        self.feed("PEACE", 1)
        self.assertEqual(self.feed("FIST", 15), [("mute", None)])

    def test_raising_or_repositioning_the_hand_does_not_act_as_a_command(self):
        for pose in ("LEFT", "RIGHT", "SHAKA", "FIST", "UP", "DOWN", "POINT", "OPEN", "THREE"):
            with self.subTest(pose=pose):
                self.control.reset()
                self.assertEqual(self.feed(pose, 26, motion=lambda i: 8 * i), [])

    def test_diagonal_swipe_and_transient_depth_glitch_do_not_trigger(self):
        self.feed("OPEN", 5)
        self.assertEqual(self.feed("OPEN", 12, scale=lambda i: 1.55 if i == 5 else 1), [])
        self.assertEqual(self.feed("OPEN", 8, motion=lambda i: i * 15, vertical=lambda i: i * 14), [])


class TwoFingerTests(unittest.TestCase):
    def setUp(self):
        self.desktop = DesktopGestures()
        self.media_key = Mock()
        self.media = PeaceMediaControl(self.media_key, log=lambda _: None)
        self.time = 0.

    def sample(self, position=(0, 0), pose="PEACE"):
        points = None if pose is None else hand(pose) + position
        _, action = self.desktop.update(points, self.time, 640, 480, desktop=True,
                                        playback_latched=self.media.latched)
        self.media.update(points, self.time, scrolling=self.desktop.scroll.active)
        self.time += .05
        return action

    def test_scroll_both_ways_and_no_playback_after_stopping_in_same_pose(self):
        self.assertTrue(all(self.sample() is None for _ in range(5)))
        out = [self.sample((0, i * 8)) for i in range(12)]
        self.assertTrue(any(a and a.name == "scroll" and a.value < 0 for a in out))
        out = [self.sample((0, 88 - i * 8)) for i in range(1, 11)]
        self.assertTrue(any(a and a.name == "scroll" and a.value > 0 for a in out))
        self.assertTrue(all(self.sample((0, 8)) is None for _ in range(16)))
        self.media_key.toggle.assert_not_called()
        for _ in range(9):
            self.sample(pose="FIST")
        for _ in range(15):
            self.sample()
        self.media_key.toggle.assert_called_once()

    def test_still_hold_toggles_once_and_later_motion_needs_a_new_pose(self):
        self.assertTrue(all(self.sample((i % 2, 0)) is None for i in range(16)))
        self.media_key.toggle.assert_called_once()
        self.assertTrue(all(self.sample((0, i * 8)) is None for i in range(10)))

    def test_horizontal_motion_and_missing_frames_do_not_create_scroll(self):
        self.assertTrue(all(self.sample((i * 8, 0)) is None for i in range(10)))
        for _ in range(8):
            self.sample(pose=None)
        self.assertIsNone(self.sample((0, 130)))
        self.media_key.toggle.assert_not_called()

    def test_raising_two_fingers_while_moving_does_not_scroll_or_pause(self):
        self.assertTrue(all(self.sample((0, i * 9)) is None for i in range(22)))
        self.media_key.toggle.assert_not_called()

    def test_actions_require_a_readable_hand_inside_the_camera(self):
        points = hand("PEACE") / np.asarray([640, 480])
        self.assertIsNotNone(interaction_points(points, 640, 480))
        outside = points.copy()
        outside[8, 1] = -.10
        self.assertIsNone(interaction_points(outside, 640, 480))
        self.assertIsNone(interaction_points(points * .1 + .4, 640, 480))


class WindowSwitchTests(unittest.TestCase):
    def test_scroll_uses_the_visible_foreground_and_restores_cursor_in_one_batch(self):
        backend = WindowsDesktop.__new__(WindowsDesktop)
        backend.foreground = Mock(return_value=100)
        backend.modifier_down = Mock(return_value=False)
        backend.window_at = Mock(return_value=101)
        backend.ancestor = Mock(return_value=100)
        backend.screen_metric = {76: -500, 77: 0, 78: 1500, 79: 900}.__getitem__

        def client_rect(_, out):
            frame = ctypes.cast(out, ctypes.POINTER(w.RECT)).contents
            frame.right, frame.bottom = 800, 600
            return True

        def screen(_, out):
            point = ctypes.cast(out, ctypes.POINTER(w.POINT)).contents
            point.x -= 500
            return True

        def cursor(out):
            point = ctypes.cast(out, ctypes.POINTER(w.POINT)).contents
            point.x, point.y = 750, 120
            return True

        backend.client_rect, backend.client_to_screen, backend.get_cursor = client_rect, screen, cursor
        backend.send = Mock()
        self.assertTrue(backend.scroll_foreground(-2))
        aim, wheel, restore = (event.data.mouse for event in backend.send.call_args.args)
        self.assertEqual([aim.flags, wheel.flags, restore.flags], [0xE001, 0x0800, 0xE001])
        self.assertEqual(ctypes.c_int32(wheel.data).value, -240)
        self.assertEqual(aim.x, int(400.5 * 65536 / 1500))
        self.assertEqual(restore.x, int(1250.5 * 65536 / 1500))
        backend.send.reset_mock()
        backend.foreground.side_effect = [100, 102]
        self.assertFalse(backend.scroll_foreground(1))
        backend.send.assert_not_called()
        backend.foreground.side_effect = None
        backend.ancestor.return_value = 999
        self.assertFalse(backend.scroll_foreground(1))
        backend.send.assert_not_called()

    def test_windows_remain_in_order_and_reverse_swipe_returns(self):
        backend = WindowsDesktop.__new__(WindowsDesktop)
        backend.window_order, backend.app_order = [], []
        backend.foreground = Mock(side_effect=[1, 2, 3])
        backend._windows = Mock(side_effect=[[1, 2, 3], [2, 1, 3], [3, 2, 1]])
        backend._activate_target = Mock()
        for direction in (1, 1, -1):
            backend.switch(direction)
        self.assertEqual([call.args[0] for call in backend._activate_target.call_args_list], [2, 3, 2])

    def test_apps_skip_other_windows_from_same_program(self):
        backend = WindowsDesktop.__new__(WindowsDesktop)
        backend.window_order, backend.app_order = [], []
        backend.foreground = Mock(return_value=1)
        backend._windows = Mock(return_value=[1, 2, 3])
        backend._app_key = lambda hwnd: "editor" if hwnd in (1, 2) else "browser"
        backend.is_minimized = Mock(return_value=True)
        backend.show_window = Mock(return_value=True)
        backend.activate = Mock(return_value=True)
        backend._wait_for_foreground = Mock(return_value=True)
        backend.switch(1, apps=True)
        backend.show_window.assert_called_once_with(3, 9)
        backend.activate.assert_called_once_with(3)

    def test_switch_retries_when_windows_reports_success_without_moving_focus(self):
        backend = WindowsDesktop.__new__(WindowsDesktop)
        backend.is_minimized = Mock(return_value=False)
        backend.activate = Mock(return_value=True)
        backend._wait_for_foreground = Mock(side_effect=[False, True])
        backend.modifier_down = Mock(return_value=False)
        backend.key_state = Mock(return_value=0x8000)
        backend.send = Mock()
        backend._activate_target(8)
        self.assertEqual(backend.activate.call_count, 2)
        self.assertEqual([call.args[0].data.keyboard.flags for call in backend.send.call_args_list], [0, 2])

    def brightness_worker(self):
        backend = WindowsDesktop.__new__(WindowsDesktop)
        backend.brightness = Mock()
        backend.brightness.poll.return_value = None
        backend.brightness_results = Queue()
        backend.brightness_pending = None
        backend.brightness_blocked = None
        return backend

    def test_brightness_never_queues_a_followup_while_windows_is_busy(self):
        backend = self.brightness_worker()
        self.assertTrue(backend.start_brightness(-10))
        self.assertFalse(backend.start_brightness(10))
        backend.brightness_results.put("VALUE:70")
        self.assertEqual(backend.poll_brightness(), 70)
        backend.brightness.stdin.write.assert_called_once_with("-10\n")
        self.assertTrue(backend.start_brightness(10))

    def test_releasing_brightness_cancels_the_pending_process(self):
        backend = self.brightness_worker()
        worker = backend.brightness
        self.assertTrue(backend.start_brightness(10))
        backend.stop_brightness()
        worker.kill.assert_called_once()
        self.assertIsNone(backend.poll_brightness())
        self.assertIsNone(backend.brightness)

    def test_brightness_limit_stops_retries_until_pose_released(self):
        backend = self.brightness_worker()
        self.assertTrue(backend.start_brightness(10))
        backend.brightness_results.put("LIMIT:100")
        self.assertEqual(backend.poll_brightness(), 100)
        self.assertFalse(backend.start_brightness(10))
        backend.stop_brightness()
        self.assertTrue(backend.start_brightness(-10))
