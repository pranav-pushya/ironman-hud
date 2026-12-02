import unittest
from contextlib import redirect_stdout
from io import StringIO
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

import main
from holo.camera_privacy import CameraPrivacy


class CameraPrivacyTests(unittest.TestCase):
    def setUp(self):
        self.privacy = CameraPrivacy()
        self.clear = np.full((24, 32, 3), 45, dtype=np.uint8)
        self.blank = np.full_like(self.clear, 16)

    def test_driver_state_takes_priority_over_the_image(self):
        self.assertEqual(self.privacy.update(self.clear, 1., 1., lambda: True), "closed")
        self.assertEqual(self.privacy.update(self.blank, 1.2, 1.2, lambda: False), "open")

    def test_blank_frames_debounce_and_recover(self):
        self.assertEqual(self.privacy.update(self.clear, 1., 1.), "checking")
        self.assertEqual(self.privacy.update(self.clear, 1.3, 1.3), "open")
        self.assertEqual(self.privacy.update(self.blank, 1.5, 1.5), "open")
        self.assertEqual(self.privacy.update(self.clear, 2., 2.), "open")
        self.assertEqual(self.privacy.update(self.blank, 2.2, 2.2), "open")
        self.assertEqual(self.privacy.update(self.blank, 2.9, 2.9), "covered")
        self.assertEqual(self.privacy.update(self.clear, 3.1, 3.1), "covered")
        self.assertEqual(self.privacy.update(self.clear, 3.4, 3.4), "open")

    def test_dark_scene_with_visible_detail_stays_open(self):
        self.blank[:, 16:] = 6
        for at in (1., 1.3, 1.7, 2.):
            state = self.privacy.update(self.blank, at, at)
        self.assertEqual(state, "open")

    def test_reused_frame_times_out_without_querying_the_shutter(self):
        reader = Mock(return_value=False)
        self.assertEqual(self.privacy.update(self.clear, 1., 1., reader), "open")
        self.assertEqual(self.privacy.update(self.clear, 1., 1.5, reader), "open")
        self.assertEqual(self.privacy.update(self.clear, 1., 2., reader), "unavailable")
        reader.assert_called_once_with()
        self.assertEqual(self.privacy.update(self.clear, 2.2, 2.2, reader), "open")

    def test_capture_reopens_after_reads_fail(self):
        capture = main.Camera.__new__(main.Camera)
        capture.frame = None
        capture.on_frame = None
        capture.ready = main.threading.Event()
        capture.stop = main.threading.Event()
        capture.lock = main.threading.Lock()
        first = Mock()
        first.get.return_value = main.cv2.CAP_DSHOW
        first.read.side_effect = [(True, self.clear), (False, None), (False, None)]
        reopened = Mock()

        def recovered_frame():
            capture.stop.set()
            return True, self.blank

        reopened.read.side_effect = recovered_frame
        clock = Mock()
        clock.perf_counter.side_effect = [1., 1.1, 1.9, 2.7, 3.3, 3.4]
        with (patch.object(main, "time", clock), patch.object(capture, "_open", side_effect=[first, reopened]) as open_camera):
            capture._run(0, 32, 24)
        self.assertEqual(open_camera.call_count, 2)
        self.assertIs(capture.frame, self.blank)
        first.release.assert_called_once_with()
        reopened.release.assert_called_once_with()

    def test_background_stays_quiet_with_no_hand_and_notifies_once_per_transition(self):
        clear = [self.clear.copy() for _ in range(10)]
        blocked = [self.blank.copy() for _ in range(10)]
        frames = clear + blocked + clear
        clock = Mock()
        source = Mock(backend=0)
        tracker = Mock()
        sequence = 0

        def read_timed():
            nonlocal sequence
            timestamp = 1. + sequence * .2
            clock.perf_counter.return_value = timestamp
            frame = frames[sequence]
            sequence += 1
            return True, frame, timestamp

        source.read.return_value = (True, self.clear)
        source.read_timed.side_effect = read_timed
        tracker.latest_timed.side_effect = lambda: (None, sequence, clock.perf_counter())
        overlay = Mock()
        overlay_module = SimpleNamespace(VolumeOverlay=lambda: overlay)
        args = ["main.py", "--background", "--desktop", "--no-media", "--no-volume",
                "--max-frames", str(len(frames))]
        with (patch.object(main.sys, "argv", args), patch.object(main, "time", clock),
              patch.object(main, "Camera", return_value=source), patch.object(main, "HandTracker"),
              patch.object(main, "AsyncTracker", return_value=tracker), patch.object(main, "WindowsDesktop"),
              patch.dict(main.sys.modules, {"holo.volume_overlay": overlay_module}), redirect_stdout(StringIO())):
            clock.perf_counter.return_value = 0.
            self.assertEqual(main.main(), 0)
        self.assertEqual([call.args[0] for call in overlay.show_notice.call_args_list],
                         ["Camera looks covered", "Camera open"])
        self.assertGreater(tracker.submit.call_args_list[-1].args[1], 5000)
