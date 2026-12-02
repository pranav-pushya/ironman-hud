"""Double taps use capture time and the physical ear, including mirrored video."""
from dataclasses import replace
from importlib.util import find_spec
from unittest import TestCase, skipUnless
from unittest.mock import Mock

import numpy as np

from holo.helmet.earcup import EarcupTaps
from holo.helmet.fitting import HelmetFit
from holo.helmet.model import FacePose, HelmetState, Trigger
from holo.helmet.tracking import intrinsics
from holo.tracker import AsyncTracker, HandResult, HandSample


class EarcupTests(TestCase):
    width, height = 960, 540
    fit = HelmetFit()

    def pose(self, t):
        matrix = np.diag([1.,-1.,-1.,1.])
        matrix[2,3] = 65.
        return FacePose(t,tuple(matrix.ravel()),1.)

    def sample(self, t, distance, mirror=False, ear=0):
        if distance is None:
            return HandSample(t,None,mirror)
        point = self.fit.ears(self.pose(t),self.width,self.height)[ear]
        span = intrinsics(self.width,self.height)[0,0]*self.fit.ear_span/65.
        point[1] += distance*span
        lm = np.zeros((21,2))
        lm[8] = point/[self.width,self.height]
        if mirror:
            lm[8,0] = 1.-lm[8,0]
        return HandSample(t,HandResult(lm,.96,"Right"),mirror)

    def run_taps(self, steps, mirror=False, ear=0):
        taps = EarcupTaps()
        return [taps.update([self.sample(t,d,mirror,ear)],self.pose(t),self.fit,
                            self.width,self.height,t) for t,d in steps]

    def test_two_contacts_toggle_once_on_either_display_orientation(self):
        steps = [(0,.32),(.1,.09),(.16,.17),(.22,.27),(.31,.10),(.42,.30),(.54,.30)]
        for mirror in (False, True):
            with self.subTest(mirror=mirror):
                self.assertEqual(self.run_taps(steps,mirror),[False]*5+[True,False])
                self.assertFalse(any(self.run_taps(steps,mirror,ear=1)))

    def test_holding_jitter_lost_hand_and_slow_taps_do_not_toggle(self):
        sequences = [
            [(0,.3),(.1,.09),(.28,.16),(.45,.12),(.55,.26),(.65,.09),(.78,.30)],
            [(0,.3),(.1,.10),(.17,.17),(.24,.13),(.34,.18),(.45,.3)],
            [(0,.3),(.1,.09),(.18,.30),(.23,None),(.30,.3),(.34,.09),(.45,.30)],
            [(0,.3),(.1,.09),(.18,.30),(.99,.3),(1.10,.09),(1.20,.30)],
            [(0,.1),(.12,.30),(.21,.09),(.31,.30)],
        ]
        for sequence in sequences:
            with self.subTest(sequence=sequence):
                self.assertFalse(any(self.run_taps(sequence)))

    def test_capture_batch_survives_slow_render_and_loss_of_face_resets_pair(self):
        taps = EarcupTaps()
        def update(batch,now,pose):
            return taps.update([self.sample(t,d) for t,d in batch],pose,self.fit,
                               self.width,self.height,now)
        self.assertFalse(update([(0,.30)],0,self.pose(0)))
        self.assertFalse(update([(.04,.08),(.13,.3)],.19,self.pose(.19)))
        self.assertTrue(update([(.23,.09),(.32,.30)],.38,self.pose(.38)))
        self.assertFalse(update([(.42,.08),(.51,.3)],.55,self.pose(.55)))
        self.assertFalse(update([], .62, None))
        self.assertFalse(update([(.67,.30),(.70,.08),(.77,.30)],.78,self.pose(.78)))

    def test_moving_the_head_under_a_stationary_finger_is_not_a_double_tap(self):
        taps = EarcupTaps()
        for t, shift in ((0,0),(.10,6),(.20,0),(.30,6),(.40,0)):
            pose = self.pose(t)
            matrix = np.array(pose.matrix).reshape(4,4)
            matrix[1,3] = shift
            self.assertFalse(taps.update([self.sample(t,.29)],replace(pose,matrix=tuple(matrix.ravel())),
                                         self.fit,self.width,self.height,t))

    @skipUnless(find_spec("gltf"),"requires optional helmet packages")
    def test_voice_and_double_tap_share_one_transition_and_sound(self):
        from holo.helmet.controller import HelmetController
        from holo.helmet.session import FittedHelmet

        session = FittedHelmet.__new__(FittedHelmet)
        session.controller = HelmetController()
        session.auto_deploy = False
        session.taps = EarcupTaps()
        session.tracker,session.filter,session.renderer,session.audio = [Mock() for _ in range(4)]
        session.controls = Mock(fit=self.fit)
        session.voice = Mock()
        raw = np.zeros((self.height,self.width,3),np.uint8)
        for t,d in [(0,.30),(.1,.08),(.2,.30),(.3,.08),(.4,.30)]:
            session.filter.update.return_value = self.pose(t)
            session.voice.poll.return_value = Trigger.VOICE if t==.4 else None
            session.composite(raw,t,hand_samples=[self.sample(t,d)])
        session.audio.play.assert_called_once_with(HelmetState.CLOSING)
        self.assertEqual(session.controller.last_source,Trigger.VOICE)
        session.voice.poll.return_value = None
        for t,d in [(2,.30),(2.1,.08),(2.2,.30),(2.3,.08),(2.4,.30)]:
            session.filter.update.return_value = self.pose(t)
            session.composite(raw,t,hand_samples=[self.sample(t,d,mirror=True)])
        self.assertEqual(session.controller.last_source,Trigger.RIGHT_EARCUP)
        self.assertEqual(session.controller.snapshot(4.).state,HelmetState.OPEN)
        self.assertEqual(session.audio.play.call_count,2)


class CaptureTests(TestCase):
    def test_worker_keeps_intermediate_hits_and_their_original_mirror_state(self):
        tracker = Mock()
        tracker.process.side_effect = ['first',None,'last']
        worker = AsyncTracker(tracker,keep_samples=True)
        frame = np.arange(12,dtype=np.uint8).reshape(2,2,3)
        try:
            for i,mirror in enumerate((False,True,False),start=1):
                worker.submit(frame,i*70,mirror=mirror)
                with worker.cv:
                    self.assertTrue(worker.cv.wait_for(lambda: worker.seq==i,timeout=2))
            latest,seq,items = worker.take_samples(False)
            self.assertEqual((latest,seq),('last',3))
            self.assertEqual(items,[HandSample(.07,'first',False),HandSample(.14,None,True),
                                    HandSample(.21,'last',False)])
            np.testing.assert_array_equal(tracker.process.call_args_list[1].args[0],frame[:,::-1])
            self.assertEqual(worker.take_samples(True),(None,3,[]))
        finally:
            worker.close()
