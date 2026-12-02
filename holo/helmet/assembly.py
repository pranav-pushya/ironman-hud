"""Reversible helmet choreography in the fitted shell's local coordinates."""
from dataclasses import dataclass
from math import sin, pi

from panda3d.core import ColorWriteAttrib, Vec3, Vec4


def eased(progress, start, end):
    t = max(0., min(1., (progress-start)/(end-start)))
    return t*t*(3.-2.*t)


@dataclass(frozen=True)
class Fold:
    name: str
    start: float
    end: float
    pivot: tuple
    origin: tuple | str
    hpr: tuple
    feed: tuple  # Direction in which metal clears its housing, in bind space.
    arc: tuple = (0., 0., 0.)


def panel_motion():
    for side, s, delay in (("right", -1, 0.), ("left", 1, .075)):
        yield Fold(side+"_ear_guard", delay,.23+delay, (.76*s,.04,-.12), side,
                   (s*14,0,s*8), (0,-.35,-1))
        yield Fold(side+"_rear", .055+delay,.43+delay, (.63*s,.40,.03), side,
                   (-s*27,6,0), (0,1,.25))
        yield Fold(side+"_crown_wing", .105+delay,.52+delay,
                   (.67*s,0,.42), (.76*s,.03,.16), (0,0,s*30), (-s,.12,1))
        yield Fold(side+"_temple", .155+delay,.47+delay, (.70*s,-.33,.22),
                   (.77*s,-.04,.10), (s*26,0,s*9), (0,-1,.24))
        yield Fold(side+"_yoke", .20+delay,.55+delay, (.72*s,-.23,-.23), side,
                   (s*22,-8,s*5), (-s,-.72,-.65), (.012*s,-.02,-.03))
        yield Fold(side+"_cheek", .31+delay,.67+delay, (.57*s,-.47,-.23),
                   (.72*s,-.29,-.23), (s*32,-8,s*7), (-s,-.4,-.18),
                   (.020*s,-.028,-.025))
        # Opposed leaves slide behind the malar plates, turn about the cheek
        # hinges, then mesh on the centerline after the chin has docked.
        yield Fold(side+"_nasal", .445+delay*.48,.835+delay*.24,
                   (.36*s,-.74,-.27), (.59*s,-.47,-.27), (s*62,4,s*5),
                   (-s,-.12,-.02), (.018*s,-.07,0))
    yield Fold("crown", .25,.57, (0,-.29,.81), (0,-.08,.83),
               (0,21,0), (0,-1,-.55))
    yield Fold("jaw", .34,.70, (0,-.46,-.78), (0,-.29,-.65),
               (0,26,0), (0,-.6,-1), (0,-.045,-.09))
    yield Fold("collar", .40,.75, (0,.05,-.83), (0,.06,-.65),
               (0,8,0), (0,-.45,-1))
    # Both layers rotate about the same brow hinge and seat against one stop.
    for name in ("faceplate", "optics"):
        yield Fold(name, .46,.918, (0,-.53,.53), (0,-.39,.64),
                   (0,-32,0), (0,-.10,-1), (0,-.047,.025))


class Assembly:
    def __init__(self, root):
        self.root = root
        self.liner = root.find("inner_shell")
        self.panels = []
        self.gates = {}
        for fold in panel_motion():
            node = root.find(fold.name)
            if node.is_empty():
                raise ValueError(f"Missing helmet panel: {fold.name}")
            self.panels.append((node, fold))
            axis = Vec3(*fold.feed)
            # Measure all eight box corners in bind space. The optic and brow
            # use the same feed plane so the lens can never lead its housing.
            bounds = root.find("faceplate").get_tight_bounds() if fold.name == "optics" else node.get_tight_bounds()
            low, high = bounds
            ends = [axis.dot(Vec3(x,y,z)) for x in (low.x,high.x)
                    for y in (low.y,high.y) for z in (low.z,high.z)]
            pivot = Vec3(*fold.pivot)
            reach = max((Vec3(x,y,z)-pivot).length() for x in (low.x,high.x)
                        for y in (low.y,high.y) for z in (low.z,high.z))
            self.gates[fold.name] = (axis, min(ends)-.015, max(ends)+.015, reach)
        # A clear depth-only head prevents rear plates showing through the
        # wearer's face while the front is open. Render before the armor.
        self.occluder = self.liner.copy_to(root)
        self.occluder.set_name("head_depth")
        self.occluder.set_scale(.84,.84,.90)
        self.occluder.set_attrib(ColorWriteAttrib.make(ColorWriteAttrib.C_off), 10)
        self.occluder.set_shader_off(10)
        self.occluder.set_bin("background", 0)
        self.last = None

    def apply(self, progress, fit):
        if self.last == (progress, fit):
            return
        self.last = (progress, fit)
        self.root.set_shader_input("assembly", float(progress))
        self.root.set_shader_input("eyeLight", eased(progress,.921,.984))
        if progress == 1:
            self.occluder.hide()
        else:
            self.occluder.show()
        # Convert the calibrated real earcup anchors to the mesh's local axes.
        ears = {
            side: Vec3(sign * .78*fit.ear_span/fit.width,
                       (fit.center_forward-fit.ear_forward)*1.54/fit.depth,
                       (fit.ear_up-fit.center_up)*2/fit.height)
            for side,sign in (("right",-1),("left",1))
        }
        for node, fold in self.panels:
            t = eased(progress,fold.start,fold.end)
            if t <= 0:
                node.hide()
                node.clear_transform()
                continue
            node.show()
            if t >= 1:
                node.clear_transform()
                node.set_shader_input("feedPlane", Vec4(0,0,0,1))
                node.set_shader_input("feedSphere", Vec4(0,0,0,-1))
                continue
            remaining = 1.-t
            pivot = Vec3(*fold.pivot)
            origin = ears[fold.origin] if isinstance(fold.origin,str) else Vec3(*fold.origin)
            target = origin*remaining + pivot*t + Vec3(*fold.arc)*sin(pi*t)
            # Feed rigid metal from inside its housing, then travel the final
            # fraction at full extension. Never scale the armor or its features.
            axis, lo, hi, reach = self.gates[fold.name]
            extension = eased(progress, fold.start, fold.start+.78*(fold.end-fold.start))
            # Wrap the carriers out from their pivots. A planar cut through a
            # curved rear plate would expose stray fragments under the chin.
            wraps = fold.name.endswith(("_ear_guard", "_rear", "_yoke", "_crown_wing", "_temple"))
            plane = Vec4(*axis, lo+(hi-lo)*extension) if not wraps and extension < 1 else Vec4(0,0,0,1)
            sphere = Vec4(*pivot, reach*extension) if wraps and extension < 1 else Vec4(0,0,0,-1)
            node.set_shader_input("feedPlane", plane)
            node.set_shader_input("feedSphere", sphere)
            seat = eased(t,.72,.935) * (1.-eased(t,.935,1.))
            target.y -= .014*seat
            node.set_hpr(*(angle*remaining for angle in fold.hpr))
            node.set_pos(target - node.get_mat().xform_vec(pivot))
