"""Load the segmented helmet and select its faceplate finish."""
from pathlib import Path

import gltf
from panda3d.core import Filename, MaterialAttrib, NodePath, Shader, Texture, TexturePool

from .model import Faceplate
from .assembly import Assembly


ASSETS = Path(__file__).with_name("assets")
FINISH_IDS = {"gasket": 0, "shell": 1, "trim": 2, "face": 3, "lens": 5, "emitter": 6, "inset": 7}


class Armor:
    def __init__(self):
        def filename(name):
            return Filename.from_os_specific(str(ASSETS / name))

        self.root = NodePath(gltf.load_model(filename("helmet.glb")))
        shader = Shader.load(Shader.SL_GLSL, filename("armor.vert"), filename("armor.frag"))
        if not shader:
            raise RuntimeError("Could not load the helmet material shaders")
        self.root.set_shader(shader)
        for name, asset in (("finishResponse", "finish-response.png"), ("faceGrain", "face-grain.png")):
            texture = TexturePool.load_texture(filename(asset))
            if not texture:
                raise RuntimeError(f"Could not load helmet material: {asset}")
            texture.set_wrap_u(Texture.WM_clamp)
            texture.set_wrap_v(Texture.WM_clamp)
            texture.set_minfilter(Texture.FT_linear_mipmap_linear)
            texture.set_magfilter(Texture.FT_linear)
            self.root.set_shader_input(name, texture)
        self.plates = []
        for geom in self.root.find_all_matches("**/+GeomNode"):
            material = geom.node().get_geom_state(0).get_attrib(MaterialAttrib).get_material().get_name()
            geom.set_shader_input("finish", FINISH_IDS[material])
            if material == "face":
                self.plates.append(geom)
        if not self.plates:
            raise RuntimeError("Helmet asset is missing the faceplate")
        self.faceplate = Faceplate.SILVER
        self.root.set_shader_input("chromeLens", 0.)
        self.motion = Assembly(self.root)
        self.root.set_shader_input("assembly", 1.)
        self.root.set_shader_input("eyeLight", 1.)
        self.root.set_shader_input("feedPlane", (0.,0.,0.,1.))
        self.root.set_shader_input("feedSphere", (0.,0.,0.,-1.))
        self.reflections = Texture("blurred room reflections")
        self.reflections.setup_2d_texture(64, 24, Texture.T_unsigned_byte, Texture.F_rgb8)
        self.reflections.set_minfilter(Texture.FT_linear)
        self.reflections.set_magfilter(Texture.FT_linear)
        self.reflections.set_wrap_u(Texture.WM_repeat)
        self.reflections.set_wrap_v(Texture.WM_clamp)
        self.reflections.set_ram_image(bytes([128]) * (64*24*3))
        self.root.set_shader_input("room", self.reflections)
        self.motion.occluder.hide()

    def select(self, faceplate):
        if faceplate != self.faceplate:
            for plate in self.plates:
                plate.set_shader_input("finish", 3 if faceplate == Faceplate.SILVER else 4)
            self.root.set_shader_input("chromeLens", float(faceplate == Faceplate.CHROME))
            self.faceplate = faceplate
