"""Exercise panel attachment, repeat handling, and the shipped audio cues."""
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import Mock
import importlib.util
import wave

import numpy as np

from holo.helmet import HelmetController, HelmetState


@skipUnless(importlib.util.find_spec("gltf"), "requires optional helmet packages")
class AssemblyTests(TestCase):
    def test_face_tracking_reads_camera_and_closed_helmet_covers_hud(self):
        from holo.helmet.session import FittedHelmet

        session = FittedHelmet.__new__(FittedHelmet)
        session.auto_deploy = False
        session.taps = session.voice = None
        session.tracker, session.filter, session.renderer, session.controls = (Mock() for _ in range(4))
        session.controller = HelmetController()
        raw = np.zeros((4,4,3), np.uint8)
        hud = np.full_like(raw, 127)
        self.assertIs(session.composite(raw, 0., background=hud), hud)
        session.controller = HelmetController(initially_closed=True)
        session.composite(raw, 1., background=hud)
        session.tracker.process.assert_called_with(raw, 1.)
        session.renderer.fitted_frame.assert_called_once_with(
            raw, session.pose, session.controls.fit, 1., background=hud)

    def test_moving_parts_stay_rigid_and_every_front_insert_changes_finish(self):
        from holo.helmet import Faceplate
        from holo.helmet.armor import Armor
        from holo.helmet.fitting import HelmetFit

        armor = Armor()
        panels = dict((fold.name, node) for node, fold in armor.motion.panels)
        for t in np.linspace(.02, .98, 33):
            armor.motion.apply(float(t), HelmetFit())
            for name, panel in panels.items():
                np.testing.assert_allclose(tuple(panel.get_scale()), (1,1,1), atol=1e-5, err_msg=name)
            self.assertEqual(panels["optics"].get_mat(), panels["faceplate"].get_mat())
        for finish, index in [(Faceplate.CHROME, 4), (Faceplate.SILVER, 3)]:
            armor.select(finish)
            self.assertEqual(len(armor.plates), 6)
            for plate in armor.plates:
                self.assertEqual(plate.get_shader_input("finish").get_vector().x, index)

    def test_right_ear_leads_and_retraction_retraces_the_same_transforms(self):
        from holo.helmet.armor import Armor
        from holo.helmet.fitting import HelmetFit

        armor = Armor()
        fit = HelmetFit()
        motion = armor.motion
        def at(t):
            motion.apply(t, fit)
            return {node.get_name(): (node.is_hidden(), tuple(node.get_mat().get_row(3)))
                    for node, _ in motion.panels}

        first = at(.055)
        self.assertFalse(first["right_ear_guard"][0])
        self.assertTrue(first["left_ear_guard"][0])
        self.assertTrue(first["faceplate"][0])
        middle = at(.68)
        self.assertFalse(middle["faceplate"][0])
        self.assertEqual(middle["faceplate"], middle["optics"])
        at(1)
        self.assertTrue(all(node.get_transform().is_identity() and not node.is_hidden()
                            for node, _ in motion.panels))
        self.assertTrue(motion.occluder.is_hidden())
        self.assertEqual(middle, at(.68))
        self.assertEqual(first, at(.055))
        self.assertTrue(all(hidden for hidden, _ in at(0).values()))

    def test_shadow_and_antialiasing_preserve_the_camera_background(self):
        from holo.helmet.preview import ShellPreview

        target = np.full((64,64,3), 200, np.uint8)
        tile = np.zeros((64,64,4), np.uint8)
        tile[16:40,15:50] = (24,40,60,255)
        receiver = np.int32([[[20,15]],[[43,15]],[[43,51]],[[20,51]]])
        ShellPreview._contact_shadow(target, tile[:,:,3], receiver)
        self.assertLess(target[40,32,0], 200)
        self.assertTrue((target[40,:16]==200).all())

        preview = ShellPreview.__new__(ShellPreview)
        preview.buffer = Mock()
        preview.buffer.get_fb_properties.return_value.get_multisamples.return_value = 0
        preview._resolve_edges(tile, target)
        self.assertTrue((target[10,10]==200).all())
        np.testing.assert_array_equal(target[25,32], [24,40,60])
        self.assertTrue(24 < target[25,14,0] < 200)

    def test_held_j_does_not_reopen_or_replay_sound_after_closure(self):
        from holo.helmet.session import FittedHelmet

        session = FittedHelmet.__new__(FittedHelmet)
        session.controller = HelmetController()
        session.pose = None
        session.audio = Mock()
        session.last_j = -float("inf")
        session.key(ord("j"), 0)
        session.audio.play.assert_not_called()
        session.pose = object()
        for t in np.arange(.5, 2.6, .1):
            session.key(ord("j"), t)
        self.assertEqual(session.controller.snapshot(2.6).state, HelmetState.CLOSED)
        session.audio.play.assert_called_once_with(HelmetState.CLOSING)
        session.key(ord("J"), 3.)
        self.assertEqual(session.controller.snapshot(4.5).state, HelmetState.OPEN)
        self.assertEqual(session.audio.play.call_count, 2)
        session.audio.play.assert_called_with(HelmetState.OPENING)


class AudioTests(TestCase):
    def test_shipped_cues_match_the_motion_duration_and_have_headroom(self):
        assets = Path(__file__).resolve().parents[1] / "holo/helmet/assets"
        cues = []
        for name in ("deploy.wav", "retract.wav"):
            with wave.open(str(assets/name), "rb") as sample:
                self.assertEqual((sample.getnchannels(),sample.getsampwidth()),(1,2))
                self.assertAlmostEqual(sample.getnframes()/sample.getframerate(), HelmetController().duration)
                cues.append(np.frombuffer(sample.readframes(sample.getnframes()), dtype="<i2"))
                self.assertTrue(2000 < abs(cues[-1]).max() < 32000)
        self.assertFalse(np.array_equal(*cues))
