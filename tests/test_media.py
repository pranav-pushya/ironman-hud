import ctypes
import unittest
from unittest.mock import Mock

import numpy as np

from holo.media import Input, PeaceMediaControl, WindowsMedia


def hand(gesture="PEACE"):
    points = np.tile([100., 200.], (21, 1))
    for index, point in {9: (100, 100), 5: (75, 120), 17: (125, 130),
                         4: (50, 160), 8: (75, 30), 6: (75, 100),
                         12: (100, 20), 10: (100, 90), 16: (125, 170),
                         14: (125, 140), 20: (150, 180), 18: (150, 140)}.items():
        points[index] = point
    if gesture == "OPEN":
        points[16], points[20] = (125, 40), (150, 50)
    elif gesture == "PINCH":
        points[4] = points[8]
    elif gesture == "POINT":
        points[12] = (100, 170)
    elif gesture == "FIST":
        points[8], points[12] = (75, 170), (100, 170)
    return points


class PeaceGestureTests(unittest.TestCase):
    def setUp(self):
        self.backend = Mock()
        self.control = PeaceMediaControl(self.backend, log=lambda message: None)

    def observe(self, start, end, gesture="PEACE"):
        results = []
        for step in range(start, end):
            points = None if gesture is None else hand(gesture)
            results.append(self.control.update(points, step / 10))
        return results

    def test_hold_fires_once_until_deliberate_release(self):
        self.assertEqual(sum(self.observe(0, 30)), 1)
        self.observe(30, 35, "OPEN")
        self.assertEqual(sum(self.observe(35, 50)), 1)
        self.assertEqual(self.backend.toggle.call_count, 2)

    def test_brief_peace_other_gestures_and_pinch_do_not_toggle(self):
        self.observe(0, 4)
        for index, gesture in enumerate(("OPEN", "PINCH", "POINT", "FIST")):
            self.observe(4 + index * 12, 16 + index * 12, gesture)
        self.backend.toggle.assert_not_called()

    def test_tracking_loss_does_not_rearm_latched_gesture(self):
        self.observe(0, 10)
        self.observe(10, 20, None)
        self.observe(20, 40)
        self.backend.toggle.assert_called_once()

    def test_stale_or_missing_tracking_breaks_pending_hold(self):
        self.observe(0, 4)
        self.control.tick(1)
        self.observe(10, 14)
        self.backend.toggle.assert_not_called()
        self.observe(14, 15, None)
        self.observe(15, 19)
        self.backend.toggle.assert_not_called()

    def test_brief_flicker_does_not_rearm_or_accumulate_release_time(self):
        self.observe(0, 10)
        for start in (10, 15, 20):
            self.observe(start, start + 2, "OPEN")
            self.observe(start + 2, start + 5)
        self.backend.toggle.assert_called_once()

    def test_send_failure_is_latched_until_release(self):
        self.backend.toggle.side_effect = OSError("Media key blocked")
        self.assertEqual(sum(self.observe(0, 30)), 0)
        self.backend.toggle.assert_called_once()


class MediaKeyTests(unittest.TestCase):
    def test_native_input_size_and_matched_key_events(self):
        backend = WindowsMedia.__new__(WindowsMedia)
        backend.send_input = Mock(return_value=2)
        backend.toggle()
        count, events, size = backend.send_input.call_args.args
        self.assertEqual(size, 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)
        self.assertEqual(count, 2)
        self.assertEqual([event.type for event in events], [1, 1])
        self.assertEqual([event.data.keyboard.key for event in events], [0xB3, 0xB3])
        self.assertEqual([event.data.keyboard.flags for event in events], [1, 3])

    def test_partial_send_releases_key_and_reports_failure(self):
        backend = WindowsMedia.__new__(WindowsMedia)
        backend.send_input = Mock(return_value=1)
        with self.assertRaises(OSError):
            backend.toggle()
        self.assertEqual(backend.send_input.call_count, 2)
        self.assertEqual(backend.send_input.call_args.args[0], 1)


if __name__ == "__main__":
    unittest.main()
