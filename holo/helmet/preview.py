"""Draw the Phase 1 rotating shell sample over the existing HUD camera frame."""
from math import cos, pi, sin

import cv2
import numpy as np
from panda3d.core import (
    AmbientLight, Camera, DirectionalLight, FrameBufferProperties, Geom,
    GeomNode, GeomTriangles, GeomVertexData, GeomVertexFormat, GeomVertexWriter,
    GraphicsEngine, GraphicsOutput, GraphicsPipe, GraphicsPipeSelection, NodePath,
    OrthographicLens, Texture, Vec3, WindowProperties,
)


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

    def __init__(self, width, height):
        self.size = max(1, min(320, width, int(height * .65)))
        self.engine = GraphicsEngine()
        pipe = GraphicsPipeSelection.get_global_ptr().make_default_pipe()
        if not pipe:
            raise RuntimeError("Panda3D could not open a graphics driver")
        props = FrameBufferProperties()
        props.set_rgba_bits(8, 8, 8, 8)
        props.set_depth_bits(16)
        self.buffer = self.engine.make_output(
            pipe, "shell preview", 0, props, WindowProperties.size(self.size, self.size),
            GraphicsPipe.BF_refuse_window)
        if not self.buffer:
            raise RuntimeError("Panda3D could not create an offscreen 3D buffer")
        self.buffer.set_clear_color((0, 0, 0, 0))
        self.buffer.set_clear_color_active(True)
        self.texture = Texture()
        self.buffer.add_render_texture(self.texture, GraphicsOutput.RTM_copy_ram, GraphicsOutput.RTP_color)
        self.scene = NodePath("preview scene")
        self.shell = self.scene.attach_new_node(sample_shell())
        lens = OrthographicLens()
        lens.set_film_size(2.4, 2.4)
        camera = self.scene.attach_new_node(Camera("preview camera"))
        camera.node().set_lens(lens)
        camera.set_y(-5)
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
        self.engine.render_frame()
        raw = self.texture.get_ram_image_as("BGRA")
        # Texture allocation can be padded by the graphics driver.
        rgba = np.frombuffer(raw, dtype=np.uint8).reshape(
            self.texture.get_y_size(), self.texture.get_x_size(), 4)
        tile = rgba[:self.size, :self.size][::-1]
        h, w = frame.shape[:2]
        x, y = (w - self.size) // 2, (h - self.size) // 2
        out = frame.copy()  # The tracking worker still owns a reference to frame.
        cv2.copyTo(tile[:, :, :3], tile[:, :, 3], out[y:y+self.size, x:x+self.size])
        return out

    def close(self):
        self.engine.remove_window(self.buffer)
        self.scene.remove_node()
