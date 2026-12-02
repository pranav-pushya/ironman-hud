"""Verify the published GLB can be regenerated and retains independent armor parts."""
import json
from pathlib import Path
import struct
import tempfile
import unittest

import numpy as np

from tools.build_helmet import TARGET, design, write_glb


class ArmorAssetTests(unittest.TestCase):
    def test_asset_matches_source_and_has_separately_addressable_parts(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "helmet.glb"
            write_glb(design(), output)
            actual = TARGET.read_bytes()
            self.assertEqual(output.read_bytes(), actual)
        signature, version, length, json_size = struct.unpack_from("<4sIII", actual)
        self.assertEqual((signature, version, length), (b"glTF", 2, len(actual)))
        doc = json.loads(actual[20:20 + json_size])
        roots = {doc["nodes"][i]["name"] for i in doc["scenes"][0]["nodes"]}
        self.assertTrue({"crown","inner_shell","jaw","faceplate","optics",
                         "left_cheek","right_cheek","left_ear_guard","right_ear_guard",
                         "left_rear","right_rear","collar"} <= roots)
        binary = memoryview(actual)[28 + json_size:]
        def values(index, dtype):
            acc = doc["accessors"][index]
            view = doc["bufferViews"][acc["bufferView"]]
            return np.frombuffer(binary[view["byteOffset"]:][:view["byteLength"]], dtype)
        for mesh in doc["meshes"]:
            prim = mesh["primitives"][0]
            normals = values(prim["attributes"]["NORMAL"], "<f4").reshape(-1, 3)
            positions = values(prim["attributes"]["POSITION"], "<f4").reshape(-1, 3)
            self.assertTrue(np.isfinite(positions).all(), mesh["name"])
            np.testing.assert_allclose(np.linalg.norm(normals, axis=1), 1, atol=.002, err_msg=mesh["name"])
            self.assertLess(values(prim["indices"], "<u4").max(), len(positions))
            if doc["materials"][prim["material"]]["name"] == "face":
                grain_uv = values(prim["attributes"]["TEXCOORD_0"], "<f4").reshape(-1, 2)
                self.assertEqual(len(grain_uv), len(positions))
                self.assertTrue(((grain_uv >= 0) & (grain_uv <= 1)).all(), mesh["name"])
