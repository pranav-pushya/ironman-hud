"""Exercise activation races and animation timing without a camera or microphone."""
import unittest

from holo.helmet import Faceplate, HelmetController, HelmetState, Trigger


class HelmetControllerTests(unittest.TestCase):
    def test_closes_and_opens_at_elapsed_time_independent_of_frame_rate(self):
        control = HelmetController(duration=2)
        self.assertTrue(control.toggle(Trigger.KEYBOARD, 10))
        self.assertEqual(control.snapshot(11).assembly, .5)
        self.assertEqual(control.snapshot(15).state, HelmetState.CLOSED)
        self.assertTrue(control.toggle(Trigger.RIGHT_EARCUP, 16))
        self.assertEqual(control.snapshot(17).assembly, .5)
        self.assertEqual(control.snapshot(18).state, HelmetState.OPEN)
        self.assertEqual(control.snapshot(20).assembly, 0)

    def test_concurrent_inputs_do_not_restart_or_reverse_animation(self):
        control = HelmetController()
        self.assertTrue(control.toggle(Trigger.VOICE, 0))
        self.assertFalse(control.toggle(Trigger.KEYBOARD, .1))
        self.assertFalse(control.toggle(Trigger.RIGHT_EARCUP, .2))
        self.assertEqual(control.last_source, Trigger.VOICE)
        self.assertEqual(control.snapshot(1.4).state, HelmetState.CLOSED)

    def test_cooldown_blocks_duplicate_short_transitions(self):
        control = HelmetController(duration=.1, cooldown=.6)
        self.assertTrue(control.toggle(Trigger.KEYBOARD, 0))
        self.assertFalse(control.toggle(Trigger.VOICE, .2))
        self.assertTrue(control.toggle(Trigger.VOICE, .7))

    def test_color_change_preserves_assembly_and_rejects_unknown_color(self):
        control = HelmetController(duration=2)
        control.toggle(Trigger.KEYBOARD, 10)
        control.select_faceplate(Faceplate.CHROME)
        frame = control.snapshot(11)
        self.assertEqual(frame.assembly, .5)
        self.assertEqual(frame.faceplate, Faceplate.CHROME)
        with self.assertRaises(ValueError):
            control.select_faceplate("unknown")
        self.assertEqual(control.snapshot(12).faceplate, Faceplate.CHROME)

    def test_invalid_clocks_and_durations_are_rejected(self):
        for duration in (0, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                HelmetController(duration=duration)
        with self.assertRaises(ValueError):
            HelmetController().snapshot(float("nan"))


if __name__ == "__main__":
    unittest.main()
