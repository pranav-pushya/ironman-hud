import unittest
from unittest.mock import Mock

from holo.desktop_gestures import DesktopAction, DesktopGestures
from holo.gesture_feedback import GestureFeedback, POSE_HINTS, gesture_hint
from holo.volume import PinchVolumeControl, PreviewVolume
from main import desktop_action, preview_action


class GestureFeedbackTests(unittest.TestCase):
    def test_pose_hint_appears_before_action_and_action_result_takes_priority(self):
        feedback = GestureFeedback()
        pose = ("Thumbs up", "Hold to brighten the display")
        result = ("Brightness 60%", "Screen")
        self.assertIsNone(feedback.update(pose, None, 1.0))
        self.assertEqual(feedback.update(pose, None, 1.15), pose)
        self.assertEqual(feedback.update(pose, result, 1.30), result)
        self.assertIsNone(feedback.update(pose, None, 1.7))
        self.assertEqual(feedback.update(pose, None, 2.3), pose)

    def test_empty_feed_and_one_frame_poses_do_not_flash(self):
        feedback = GestureFeedback()
        for now in (1., 1.11, 2., 4.):
            self.assertIsNone(feedback.update(None, None, now))
        self.assertIsNone(feedback.update(("Fist", "Hold"), None, 4.01))
        self.assertIsNone(feedback.update(("Open palm", "Swipe"), None, 4.05))

    def test_recognized_poses_provide_hints_including_when_control_is_disabled(self):
        gestures = DesktopGestures()
        volume = PinchVolumeControl(PreviewVolume())
        for pose in POSE_HINTS:
            with self.subTest(pose=pose):
                title, detail = gesture_hint(pose, gestures, volume, None, True)
                self.assertTrue(title and detail)
        self.assertIn("run-desktop", gesture_hint("OPEN", gestures, volume, None, False)[1])

    def test_preview_reports_actions_using_only_an_in_memory_volume_endpoint(self):
        endpoint = PreviewVolume()
        preview = PinchVolumeControl(endpoint)
        self.assertEqual(preview_action(DesktopAction("mute"), preview)[0], "Mute")
        self.assertTrue(endpoint.muted)
        self.assertEqual(preview_action(DesktopAction("brightness", 10), preview)[0], "Brightness up")
        self.assertEqual(preview_action(DesktopAction("scroll", -1), preview)[0], "Scroll down")


class ActionRoutingTests(unittest.TestCase):
    def test_desktop_routes_each_action_and_reports_scroll_failure(self):
        desktop, volume = Mock(), Mock()
        cases = (
            ("mute", None, volume.toggle_mute, (), {}),
            ("brightness", 10, desktop.start_brightness, (10,), {}),
            ("brightness", -10, desktop.start_brightness, (-10,), {}),
            ("pointer", (.01, -.02), desktop.move_pointer, ((.01, -.02),), {}),
            ("scroll", -1, desktop.scroll_foreground, (-1,), {}),
            ("left_click", None, desktop.click, (), {"right": False}),
            ("right_click", None, desktop.click, (), {"right": True}),
            ("switch_apps", 1, desktop.switch, (1,), {"apps": True}),
            ("switch_windows", -1, desktop.switch, (-1,), {"apps": False}),
            ("minimize", None, desktop.minimize, (), {}),
            ("task_view", None, desktop.task_view, (), {}),
        )
        for name, value, method, args, kwargs in cases:
            with self.subTest(name=name, value=value):
                method.reset_mock()
                desktop_action(DesktopAction(name, value), desktop, volume)
                method.assert_called_once_with(*args, **kwargs)
        desktop.scroll_foreground.return_value = False
        self.assertEqual(desktop_action(DesktopAction("scroll", 1), desktop, volume)[0], "Scroll unavailable")
