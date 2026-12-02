"""Draw the Phase 1 rotating shell sample over the existing HUD camera frame."""
from math import cos, pi, sin

import cv2
import numpy as np
from panda3d.core import (
    AmbientLight, AntialiasAttrib, Camera, DirectionalLight, FrameBufferProperties, Geom,
    GeomNode, GeomTriangles, GeomVertexData, GeomVertexFormat, GeomVertexWriter,
    GraphicsEngine, GraphicsOutput, GraphicsPipe, GraphicsPipeSelection, NodePath,
    Mat4, OrthographicLens, PerspectiveLens, Texture, Vec3, WindowProperties,
)
from .tracking import intrinsics


# Fitted head and neck inside the armor. Only these surfaces receive the
# contact shadow from deployed plates. Coordinates use the helmet's bind space.
_angles = np.linspace(0, 2*pi, 20, endpoint=False)
_SHADOW_RECEIVER = np.array([
    (rx*cos(a), depth+ry*sin(a), z, 1.)
    for z, rx, ry, depth in [(-1.30,.32,.29,.14), (-.82,.37,.40,.04),
                             (-.36,.60,.61,0), (.22,.65,.66,0), (.77,.44,.48,0)]
    for a in _angles
])


def sample_shell():
    # Cross sections from chin to crown. Duplicating panel vertices gives each
    # face its own normal and makes rotation/depth easy to see during testing.
    rings = [(-1, .33, .44), (-.72, .62, .61), (.04, .78, .77),
             (.56, .71, .73), (.86, .50, .55), (.98, .16, .21)]
    segments = 16
    data = GeomVertexData("panels", GeomVertexFormat.get_v3n3c4(), Geom.UH_static)
    vertices = GeomVertexWriter(data, "vertex")
    normals = GeomVertexWriter(data, "normal")
    colors = GeomVertexWriter(data, "color")
    triangles = GeomTriangles(Geom.UH_static)

    def point(ring, angle):
        height, width, depth = ring
        return Vec3(width * sin(angle), -depth * cos(angle), height)

    def polygon(points, color):
        normal = (points[1] - points[0]).cross(points[2] - points[0]).normalized()
        first = vertices.get_write_row()
        for vertex in points:
            vertices.add_data3(vertex)
            normals.add_data3(normal)
            colors.add_data4(*color, 1)
        for i in range(1, len(points) - 1):
            triangles.add_vertices(first, first + i, first + i + 1)

    for i in range(segments):
        a, b = (2 * pi * k / segments for k in (i, i + 1))
        for band, (low, high) in enumerate(zip(rings, rings[1:])):
            color = (.67, .71, .75) if cos((a+b)/2) > .55 and band < 4 else (.12, .14, .16)
            polygon([point(low, a), point(low, b), point(high, b), point(high, a)], color)
        for ring, top in [(rings[-1], True), (rings[0], False)]:
            edge = [point(ring, a), point(ring, b)]
            polygon([Vec3(0, 0, ring[0]), *(edge if top else reversed(edge))], (.12, .14, .16))

    geom = Geom(data)
    geom.add_primitive(triangles)
    node = GeomNode("shell sample")
    node.add_geom(geom)
    return node


class ShellPreview:
    """Own a small, transparent offscreen target. Only read back the shell area."""

    def __init__(self, width, height, *, fitted=False):
        self.armor = None
        if fitted:
            from .armor import Armor
            self.armor = Armor()
        self.size = max(1, min(320, width, int(height * .65)))
        self.width, self.height = (width, height) if fitted else (self.size, self.size)
        self.engine = GraphicsEngine()
        pipe = GraphicsPipeSelection.get_global_ptr().make_default_pipe()
        if not pipe:
            raise RuntimeError("Panda3D could not open a graphics driver")
        props = FrameBufferProperties()
        props.set_rgba_bits(8, 8, 8, 8)
        props.set_depth_bits(24 if fitted else 16)
        flags = GraphicsPipe.BF_refuse_window
        if fitted:
            props.set_multisamples(4)
            flags |= GraphicsPipe.BF_fb_props_optional
        self.buffer = self.engine.make_output(
            pipe, "shell preview", 0, props, WindowProperties.size(self.width, self.height),
            flags)
        if fitted and (not self.buffer or not self.buffer.get_fb_properties().get_alpha_bits()
                       or not self.buffer.get_fb_properties().get_depth_bits()):
            if self.buffer:
                self.engine.remove_window(self.buffer)
            props.set_multisamples(0)
            self.buffer = self.engine.make_output(
                pipe, "shell preview", 0, props, WindowProperties.size(self.width, self.height),
                GraphicsPipe.BF_refuse_window)
        if not self.buffer:
            raise RuntimeError("Panda3D could not create an offscreen 3D buffer")
        self.buffer.set_clear_color((0, 0, 0, 0))
        self.buffer.set_clear_color_active(True)
        self.texture = Texture()
        self.buffer.add_render_texture(self.texture, GraphicsOutput.RTM_copy_ram, GraphicsOutput.RTP_color)
        self.scene = NodePath("preview scene")
        if self.armor:
            self.scene.set_antialias(AntialiasAttrib.M_multisample)
            self.shell = self.armor.root
            self.shell.reparent_to(self.scene)
        else:
            self.shell = self.scene.attach_new_node(sample_shell())
        camera = self.scene.attach_new_node(Camera("preview camera"))
        if fitted:
            lens = PerspectiveLens()
            lens.set_film_size(width, height)
            lens.set_focal_length(float(intrinsics(width, height)[0, 0]))
            lens.set_near_far(1, 3000)
            self.fitted_lens = lens
        else:
            lens = OrthographicLens()
            lens.set_film_size(2.4, 2.4)
            camera.set_y(-5)
        camera.node().set_lens(lens)
        self.buffer.make_display_region().set_camera(camera)
        fill = AmbientLight("fill")
        fill.set_color((.40, .40, .40, 1))
        self.scene.set_light(self.scene.attach_new_node(fill))
        key = DirectionalLight("key")
        key.set_color((.87, .87, .87, 1))
        light = self.scene.attach_new_node(key)
        light.set_hpr(-25, -35, 0)
        self.scene.set_light(light)

    def composite(self, frame, seconds):
        self.shell.set_hpr(35 * seconds % 360, 8, 0)
        return self._overlay(frame)

    def fitted_frame(self, frame, pose, fit, assembly=1., *, background=None):
        backdrop = frame if background is None else background
        if pose is None or assembly <= 0:
            return backdrop
        self.armor.motion.apply(assembly, fit)
        # Fold the two peripheral views into a small periodic environment map.
        # Leave the face out of its own reflection and prefilter before upload.
        h, w = frame.shape[:2]
        margin = max(1, w//5)
        left = cv2.resize(frame[::4,:margin:4], (16,24), interpolation=cv2.INTER_AREA)
        right = cv2.resize(frame[::4,-margin::4], (16,24), interpolation=cv2.INTER_AREA)
        room = np.hstack((left[:,::-1], left, right[:,::-1], right))
        wrap = np.pad(room, ((0,0),(3,3),(0,0)), mode="wrap")
        room = cv2.GaussianBlur(wrap, (7,5), 1.5)[:,3:-3]
        self.armor.reflections.set_ram_image_as(room[::-1].tobytes(), "BGR")
        # OpenCV camera (right, down, forward) -> Panda (right, forward, up).
        cv_to_panda = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]])
        to_camera = np.reshape(pose.matrix, (4, 4)) @ fit.transform()
        world = cv_to_panda @ to_camera
        self.shell.set_mat(Mat4(*world.T.ravel()))
        camera = _SHADOW_RECEIVER @ to_camera[:3].T
        # Keep depth precision around the tracked head even on 16-bit
        # offscreen drivers. Thin lens layers must not fight for the same pixel.
        near = max(1.,.42*(float(camera[:,2].min())-.3*fit.depth))
        self.fitted_lens.set_near(near)
        pixels = camera @ intrinsics(w,h).T
        receiver = None
        if np.all(pixels[:,2] > 1):
            projection = pixels[:,:2]/pixels[:,2:]
            receiver = cv2.convexHull(np.rint(projection).astype(np.int32))
        return self._overlay(backdrop, receiver)

    def _overlay(self, frame, receiver=None):
        self.engine.render_frame()
        raw = self.texture.get_ram_image_as("BGRA")
        # Texture allocation can be padded by the graphics driver.
        rgba = np.frombuffer(raw, dtype=np.uint8).reshape(
            self.texture.get_y_size(), self.texture.get_x_size(), 4)
        tile = rgba[:self.height, :self.width][::-1]
        h, w = frame.shape[:2]
        x, y = (w - self.width) // 2, (h - self.height) // 2
        out = frame.copy()  # The tracking worker still owns a reference to frame.
        target = out[y:y+self.height, x:x+self.width]
        alpha = tile[:, :, 3]
        if self.armor:
            if receiver is not None:
                self._contact_shadow(target, alpha, receiver)
            self._resolve_edges(tile, target)
            if self.armor.motion.last[0] > .92:
                self._lens_glow(tile, target)
        else:
            cv2.copyTo(tile[:, :, :3], alpha, target)
        return out

    @staticmethod
    def _lens_glow(tile, target):
        # Only light emitted by the blue lens bleeds into the neighboring
        # metal and camera image. Bright walls and silver glints stay sharp.
        x, y, w, h = cv2.boundingRect(tile[:,:,3])
        if min(w,h) < 4:
            return
        patch = tile[y:y+h,x:x+w]
        half = cv2.resize(patch,(max(1,w//2),max(1,h//2)),interpolation=cv2.INTER_AREA)
        core = cv2.inRange(half,(186,155,0,200),(255,255,255,255))
        chroma = cv2.subtract(half[:,:,0],half[:,:,2])
        source = cv2.bitwise_and(chroma,core)
        spread = max(1.,w*.0075)
        halo = cv2.GaussianBlur(source,(0,0),spread)
        halo = cv2.resize(halo,(w,h),interpolation=cv2.INTER_LINEAR)
        tint = cv2.merge([halo,cv2.convertScaleAbs(halo,alpha=.73),cv2.convertScaleAbs(halo,alpha=.12)])
        region = target[y:y+h,x:x+w]
        cv2.addWeighted(region,1.,tint,1.10,0.,region)

    @staticmethod
    def _contact_shadow(target, alpha, receiver):
        x, y, w, h = cv2.boundingRect(receiver)
        x0, y0 = max(0,x), max(0,y)
        x1, y1 = min(target.shape[1],x+w), min(target.shape[0],y+h)
        if x1<=x0 or y1<=y0:
            return
        scale = max(1., min(18., w*.021))
        region = target[y0:y1,x0:x1]
        mask = np.zeros(region.shape[:2],np.uint8)
        cv2.fillConvexPoly(mask, receiver-(x0,y0), 255, lineType=cv2.LINE_AA)
        offset = np.float32([[1,0,.45*scale],[0,1,1.25*scale]])
        cast = cv2.warpAffine(alpha[y0:y1,x0:x1], offset, (region.shape[1],region.shape[0]))
        cast = cv2.GaussianBlur(cast,(0,0),scale, borderType=cv2.BORDER_CONSTANT)
        strength = cv2.multiply(cast, mask, scale=.22/255.)
        cv2.multiply(region, cv2.cvtColor(255-strength,cv2.COLOR_GRAY2BGR), region, scale=1/255.)

    def _resolve_edges(self, tile, target):
        # Offscreen drivers differ in MSAA support. On single-sample targets,
        # filter coverage only around the silhouette; keep the metalwork sharp.
        alpha = tile[:,:,3]
        if self.buffer.get_fb_properties().get_multisamples():
            partial = cv2.findNonZero(cv2.inRange(alpha, 1, 254))
            x = y = 0
            source = tile
        else:
            x, y, w, h = cv2.boundingRect(alpha)
            if not w:
                return
            x0, y0 = max(0, x-1), max(0, y-1)
            region = tile[y0:y+h+1, x0:x+w+1]
            source = cv2.GaussianBlur(region, (3,3), .68)
            partial = cv2.findNonZero(cv2.inRange(source[:,:,3], 1, 254))
            x, y = x0, y0
        if partial is not None:
            xx, yy = partial[:,0,:].T
            background = target[y+yy,x+xx].astype(np.uint16)
            uncovered = (255-source[yy,xx,3,None]).astype(np.uint16)
            # RGB has already been weighted by foreground coverage against black.
            mixed = np.minimum(255, source[yy,xx,:3] + (background*uncovered+127)//255)
        cv2.copyTo(tile[:,:,:3], alpha, target)
        if partial is not None:
            target[y+yy,x+xx] = mixed

    def close(self):
        self.engine.remove_window(self.buffer)
        self.scene.remove_node()
