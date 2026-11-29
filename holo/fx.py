#dev/creator=tubakhxn
import cv2
import numpy as np

SH = 4
K = 1 << SH
CYAN = (255, 232, 30)
TURQ = (190, 226, 64)
ORANGE = (25, 125, 255)
ORB = (20, 168, 255)
RED = (50, 60, 255)
WHITE = (255, 255, 255)
GREEN = (130, 232, 165)
PALE = (255, 236, 170)

def dim(c, f):
    return tuple(int(max(0, min(255, v * f))) for v in c)

def _p(x, y):
    return (int(round(x * K)), int(round(y * K)))

def _t(th):
    return max(1, int(round(th)))

def line(img, a, b, col, th=1):
    cv2.line(img, _p(*a), _p(*b), col, _t(th), cv2.LINE_AA, SH)

def circle(img, c, r, col, th=1):
    cv2.circle(img, _p(*c), max(1, int(round(r * K))), col, _t(th) if th > 0 else -1, cv2.LINE_AA, SH)

def arc(img, c, r, a0, a1, col, th=1):
    rr = max(1, int(round(r * K)))
    cv2.ellipse(img, _p(*c), (rr, rr), 0, a0, a1, col, _t(th), cv2.LINE_AA, SH)

def poly(img, pts, col, th=1, closed=False):
    a = np.round(np.asarray(pts, np.float64) * K).astype(np.int32).reshape(-1, 1, 2)
    cv2.polylines(img, [a], closed, col, _t(th), cv2.LINE_AA, SH)

def fill_poly(img, pts, col):
    a = np.round(np.asarray(pts, np.float64) * K).astype(np.int32).reshape(-1, 1, 2)
    cv2.fillPoly(img, [a], col, cv2.LINE_AA, SH)

def polar(c, r, deg):
    a = np.radians(deg)
    return (c[0] + r * np.cos(a), c[1] + r * np.sin(a))

def tick_arc(img, c, r0, r1, a0, a1, step, col, th=1, major=0, major_len=1.6):
    n = int((a1 - a0) / step) + 1
    for i in range(n):
        a = a0 + i * step
        ln = major_len if (major and i % major == 0) else 1.0
        line(img, polar(c, r0, a), polar(c, r0 + (r1 - r0) * ln, a), col, th)

def rrect_arc(img, c, r_in, r_out, a0, a1, col, th=1, fill=None):
    n = max(6, int(abs(a1 - a0) / 4))
    ang = np.linspace(a0, a1, n)
    out = [polar(c, r_out, a) for a in ang]
    inn = [polar(c, r_in, a) for a in ang[::-1]]
    pts = out + inn
    if fill is not None:
        fill_poly(img, pts, fill)
    poly(img, pts, col, th, closed=True)

def radial_cell(img, c, r, deg, length, width, col, th=1, fill=None):
    d = np.radians(deg)
    rad = np.array([np.cos(d), np.sin(d)])
    tan = np.array([-rad[1], rad[0]])
    ctr = np.array(polar(c, r, deg))
    pts = [ctr + rad * length / 2 + tan * width / 2, ctr + rad * length / 2 - tan * width / 2,
           ctr - rad * length / 2 - tan * width / 2, ctr - rad * length / 2 + tan * width / 2]
    if fill is not None:
        fill_poly(img, pts, fill)
    poly(img, pts, col, th, closed=True)

def text(img, s, org, col=WHITE, scale=0.42, th=1):
    cv2.putText(img, s, (int(org[0]), int(org[1])), cv2.FONT_HERSHEY_SIMPLEX, scale, col, th, cv2.LINE_AA)

_G = {
    "0": [".###.", "#...#", "#..##", "#.#.#", "##..#", "#...#", ".###."],
    "1": ["..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "2": [".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"],
    "3": [".###.", "#...#", "....#", "..##.", "....#", "#...#", ".###."],
    "4": ["...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."],
    "5": ["#####", "#....", "####.", "....#", "....#", "#...#", ".###."],
    "6": ["..##.", ".#...", "#....", "####.", "#...#", "#...#", ".###."],
    "7": ["#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."],
    "8": [".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."],
    "9": [".###.", "#...#", "#...#", ".####", "....#", "...#.", ".##.."],
    "-": [".....", ".....", ".....", "#####", ".....", ".....", "....."],
    "+": [".....", "..#..", "..#..", "#####", "..#..", "..#..", "....."],
    "%": ["##..#", "##.#.", "..#..", "..#..", ".#.##", "#..##", "....."],
    "o": ["##...", "##...", ".....", ".....", ".....", ".....", "....."],
}

def pixel_text(img, s, center, px, col=WHITE):
    gw = 6 * px
    total = len(s) * gw - px
    x0 = center[0] - total / 2
    y0 = center[1] - 3.5 * px
    for i, ch in enumerate(s):
        g = _G.get(ch)
        if not g:
            continue
        for r, row in enumerate(g):
            for cc, v in enumerate(row):
                if v == "#":
                    x = x0 + i * gw + cc * px
                    y = y0 + r * px
                    cv2.rectangle(img, (int(x), int(y)), (int(x + px - 1), int(y + px - 1)), col, -1)

class Plasma:
    N = 96

    def __init__(self, seed=7):
        rng = np.random.default_rng(seed)

        def field():
            f = rng.standard_normal((self.N, self.N)).astype(np.float32)
            f = cv2.GaussianBlur(f, (0, 0), 6) * 1.0 + cv2.GaussianBlur(
                rng.standard_normal((self.N, self.N)).astype(np.float32), (0, 0), 3.0) * 0.35
            return (f - f.mean()) / (f.std() + 1e-6)

        self.f1, self.f2 = field(), field()
        yy, xx = np.mgrid[0:self.N, 0:self.N].astype(np.float32)
        r = np.hypot(xx - self.N / 2 + .5, yy - self.N / 2 + .5) / (self.N / 2)
        self.disc = np.clip((1.0 - r) * 14, 0, 1)

    def edges(self, t):
        v = np.cos(t * 0.7) * self.f1 + np.sin(t * 0.7) * self.f2
        q = np.floor(v * 1.25).astype(np.int16)
        e = (q != np.roll(q, 1, 0)) | (q != np.roll(q, 1, 1))
        return e.astype(np.float32) * self.disc

def paste_add(dst, patch, cx, cy):
    h, w = patch.shape[:2]
    x0, y0 = int(cx - w / 2), int(cy - h / 2)
    X0, Y0 = max(0, x0), max(0, y0)
    X1, Y1 = min(dst.shape[1], x0 + w), min(dst.shape[0], y0 + h)
    if X1 <= X0 or Y1 <= Y0:
        return
    roi = dst[Y0:Y1, X0:X1]
    cv2.add(roi, patch[Y0 - y0:Y1 - y0, X0 - x0:X1 - x0], roi)

class Compositor:
    def __init__(self, w, h):
        self.w, self.h = w, h
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        r = np.hypot((xx - w / 2) / (w / 2), (yy - h / 2) / (h / 2))
        v = np.clip(1.06 - 0.2 * r ** 2, 0.6, 1.0)
        self.vig = np.repeat((v * 255).astype(np.uint8)[..., None], 3, 2)

    def compose(self, frame, layer, hud_alpha):
        base = cv2.convertScaleAbs(frame, alpha=1.0 - 0.45 * hud_alpha)
        if hud_alpha > 0.01:
            base = cv2.multiply(base, self.vig, scale=1 / 255.0)
        small = cv2.resize(layer, (0, 0), fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
        g = cv2.addWeighted(cv2.GaussianBlur(small, (0, 0), 1.6), 0.05,
                            cv2.GaussianBlur(small, (0, 0), 5.0), 0.08, 0)
        glow = cv2.resize(g, (self.w, self.h), interpolation=cv2.INTER_LINEAR)
        k = 255 - layer.max(axis=2)
        base = cv2.multiply(base, cv2.merge([k, k, k]), scale=1 / 255.0)
        return cv2.add(cv2.add(base, layer), glow)
