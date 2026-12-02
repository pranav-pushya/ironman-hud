"""Behavioral checks: no camera or live volume changes required."""
import unittest

from holo.volume import PinchVolumeControl


class FakeVolume:
    def __init__(self, level=0.5):
        self.level = level
        self.writes = []
        self.changed = False

    def refresh(self):
        changed, self.changed = self.changed, False
        return changed

    def get_level(self):
        return self.level

    def get_mute(self):
        return True

    def set_level(self, level):
        self.level = level
        self.writes.append(level)


def hand(y=0, pinched=True, fist=False):
    points = [[100.0, 200.0 + y] for _ in range(21)]
    points[9] = [100.0, 100.0 + y]
    points[5] = [75.0, 115.0 + y]
    points[17] = [125.0, 125.0 + y]
    points[4] = [105.0 if pinched else 170.0, 50.0 + y]
    points[8] = [100.0, 50.0 + y]
    if fist:
        points[4] = [105.0, 180.0 + y]
        points[8] = [100.0, 180.0 + y]
    return points


class VolumeGestureTests(unittest.TestCase):
    def setUp(self):
        self.backend = FakeVolume()
        self.control = PinchVolumeControl(self.backend, log=lambda message: None)

    def sample(self, now, y=0, **kwargs):
        self.control.update(hand(y, **kwargs), now, 500)

    def engage(self, start=0):
        for offset in (0, 0.1, 0.2, 0.3, 0.4):
            self.sample(start + offset)
        self.assertEqual(self.control.state, "ADJUSTING")
        self.assertEqual(self.backend.writes, [])

    def test_open_hand_fist_and_brief_pinch_do_not_change_volume(self):
        self.sample(0, pinched=False)
        self.sample(0.1, fist=True)
        self.sample(0.2)
        self.sample(0.3, y=-50)
        self.sample(0.4, pinched=False)
        self.assertEqual(self.backend.writes, [])

    def test_up_increases_down_decreases_and_preserves_mute(self):
        self.engage()
        self.sample(0.5, y=-30)
        self.assertGreater(self.backend.level, 0.5)
        self.sample(0.6, y=30)
        self.assertLess(self.backend.level, self.backend.writes[0])
        self.assertTrue(self.control.muted)

    def test_jitter_is_ignored_and_changes_stay_in_range(self):
        self.engage()
        self.sample(0.5, y=-2)
        self.assertEqual(self.backend.writes, [])
        for i in range(6, 31):
            self.sample(i / 10, y=-min(250, (i - 5) * 20))
        self.assertEqual(self.backend.level, 1.0)
        self.assertTrue(all(0 <= level <= 1 for level in self.backend.writes))
        for left, right in zip([0.5] + self.backend.writes, self.backend.writes):
            self.assertLessEqual(abs(right - left), 0.081)

    def test_pinch_while_repositioning_and_sideways_drag_do_not_change_volume(self):
        for index in range(10):
            self.sample(index / 10, index * 12)
        self.assertEqual(self.control.state, "HOLD")
        self.assertEqual(self.backend.writes, [])
        self.control.reset()
        self.engage(1.0)
        for i in range(5):
            sideways = [[x + 24 * i, y + 2 * i] for x, y in hand()]
            self.control.update(sideways, 1.5 + .08 * i, 500)
        self.assertEqual(self.backend.writes, [])

    def test_release_and_tracking_loss_require_new_hold(self):
        self.engage()
        self.sample(0.5, y=-30)
        count = len(self.backend.writes)
        self.control.update(None, 0.6, 500)
        self.sample(0.7, y=-100)
        self.assertEqual(len(self.backend.writes), count)
        self.sample(0.8, pinched=False)
        self.assertEqual(self.control.state, "READY")

    def test_stale_tracking_and_sudden_jumps_disengage(self):
        self.engage()
        self.control.tick(0.7)
        self.assertEqual(self.control.state, "READY")
        self.sample(0.8, y=-100)
        self.assertEqual(self.backend.writes, [])
        self.control.reset()
        self.engage(1.0)
        self.sample(1.5, y=-100)
        self.assertEqual(self.control.state, "READY")
        self.assertEqual(self.backend.writes, [])

    def test_pause_and_external_volume_or_device_change_disengage(self):
        self.engage()
        self.control.toggle()
        self.sample(0.5, y=-50)
        self.assertEqual(self.backend.writes, [])
        self.control.toggle()
        self.control.reset()
        self.engage(1.0)
        self.backend.level = 0.25
        self.control.tick(1.7)
        self.assertEqual(self.control.state, "READY")
        self.assertEqual(self.control.level, 0.25)
        self.backend.changed = True
        self.control.tick(2.3)
        self.assertEqual(self.control.state, "READY")

    def test_audio_error_disables_control_without_crashing(self):
        self.engage()

        def fail(level):
            raise OSError("Device disconnected")

        self.backend.set_level = fail
        self.sample(0.5, y=-30)
        self.assertFalse(self.control.available)
        self.assertEqual(self.control.state, "READY")


if __name__ == "__main__":
    unittest.main()
