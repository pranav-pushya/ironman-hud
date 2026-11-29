#dev/creator=tubakhxn
import math
from collections import deque
import cv2
import numpy as np
from . import fx
from .fx import (CYAN, TURQ, ORANGE, ORB, RED, WHITE, GREEN, PALE, dim, polar, Plasma, paste_add,
                 text, pixel_text, fill_poly)

LW = [1.0]
OUTC = (240, 214, 110)

def line(i, a, b, c, th=1): fx.line(i, a, b, c, th * LW[0])
def circle(i, c, r, col, th=1): fx.circle(i, c, r, col, th * LW[0] if th > 0 else -1)
def arc(i, c, r, a0, a1, col, th=1): fx.arc(i, c, r, a0, a1, col, th * LW[0])
def poly(i, p, col, th=1, closed=False): fx.poly(i, p, col, th * LW[0], closed)
def tick_arc(i, c, r0, r1, a0, a1, st, col, th=1, major=0, ml=1.6): fx.tick_arc(i, c, r0, r1, a0, a1, st, col, th * LW[0], major, ml)
def rrect_arc(i, c, ri, ro, a0, a1, col, th=1, fill=None): fx.rrect_arc(i, c, ri, ro, a0, a1, col, th * LW[0], fill)
def radial_cell(i, c, r, d, ln, wd, col, th=1, fill=None): fx.radial_cell(i, c, r, d, ln, wd, col, th * LW[0], fill)
from .gestures import NAMES

CONN = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11),
        (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17)]
FINGERS = [(1, 2, 3, 4), (5, 6, 7, 8), (9, 10, 11, 12), (13, 14, 15, 16), (17, 18, 19, 20)]
TIPS = (4, 8, 12, 16, 20)

def catmull(pts, n=9):
    pts = np.asarray(pts, np.float32)
    p = np.vstack([pts[0], pts, pts[-1]])
    t = np.linspace(0, 1, n, endpoint=False)[:, None]
    out = []
    for i in range(1, len(p) - 2):
        p0, p1, p2, p3 = p[i - 1], p[i], p[i + 1], p[i + 2]
        out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t ** 2
                          + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    out.append(pts[-1][None])
    return np.vstack(out)

def ease(cur, tgt, k):
    return cur + (tgt - cur) * k

class HandHUD:
    def __init__(self, w, h):
        self.w, self.h = w, h
        LW[0] = max(1.0, w / 900.0)
        self.layer = np.zeros((h, w, 3), np.uint8)
        self.plasma = Plasma()
        self.pts = None
        self.alpha = 0.0
        self.P = 150.0
        self.rvec = np.array([0.0, -1.0])
        self.sc = 1.0
        self.gest = "NONE"
        self.m = None
        self.conf = 0.0
        self.trails = [deque(maxlen=16) for _ in TIPS]
        self.spec = deque([0.3] * 40, maxlen=40)
        self.prev_c = None
        self.speed = 0.0
        self.pulse = 0.0
        self.last_gest = "NONE"
        self.elev = 0.0
        self.tdir = 1.0
        self.big = 0.0
        self._dt = 1 / 30.0
        self.spin = 0.0
        self.big_on = False
        self.t1 = self.t2 = False
        self.g1 = self.g2 = 0.0
        self.rot_prev = None
        self.rot_unw = 0.0

    def update(self, pts, gest, m, conf, present, dt, t):
        self._dt = dt
        target = 1.0 if present else 0.0
        self.alpha = ease(self.alpha, target, 1 - math.exp(-(8.0 if present else 4.0) * dt))
        if not present:
            return
        self.pts, self.gest, self.m, self.conf = pts, gest, m, conf
        c = pts[[0, 1, 5, 9, 13, 17]].mean(0)
        self.P = ease(self.P, m.palm, 0.2)
        v = pts[9] - pts[0]
        n = np.hypot(*v)
        if n > 1e-3:
            self.rvec = ease(self.rvec, v / n, 0.22)
            self.rvec /= max(1e-6, np.hypot(*self.rvec))
        if self.prev_c is not None and dt > 0:
            sp = np.hypot(*(c - self.prev_c)) / dt / self.P
            self.speed = ease(self.speed, min(sp, 4.0), 0.3)
        self.prev_c = c
        self.elev = ease(self.elev, m.thumb_elev, 0.25)
        self.tdir = ease(self.tdir, m.thumb_dir, 0.3)
        self.pulse = max(0.0, self.pulse - dt * 1.6)
        if gest != self.last_gest:
            self.pulse, self.last_gest = 1.0, gest
        for tr, i in zip(self.trails, TIPS):
            tr.append(pts[i].copy())
        self.spec.append(min(1.0, 0.25 + 0.55 * m.openness + 0.25 * self.speed))

    def render(self, t, show_hud=True, show_lm=True, extras=False):
        L = self.layer
        L[:] = 0
        if not show_hud:
            return L
        if self.pts is None or self.alpha < 0.02:
            self._idle(L, t)
            return L
        pts = self.pts
        C = pts[[0, 1, 5, 9, 13, 17]].mean(0)
        rot = math.degrees(math.atan2(self.rvec[1], self.rvec[0])) + 90.0
        R = 0.50 * self.P
        self.sc = 1.0
        if self.rot_prev is None:
            self.rot_prev = rot
        d = (rot - self.rot_prev + 180) % 360 - 180
        self.rot_prev = rot
        self.rot_unw += d
        self.spin += self._dt * (40 + 420 * min(self.speed, 3.0))
        self._palm_hud(L, C, R, rot, t, self.alpha)
        self._fingers(L, pts, C, R, t, show_lm, extras)
        A = self._gauge(L, C, R, t)
        self._outer_hud(L, C, R, rot, t, A)
        self._gesture_fx(L, pts, C, R, rot, t, self.alpha)
        if extras:
            self._trails(L)
            self._side_panel(L, pts, C, R, t, self.alpha)
        if self.alpha < 0.98:
            cv2.convertScaleAbs(L, L, alpha=max(0.0, self.alpha))
        return L

    def _palm_hud(self, L, C, R, rot, t, a):
        g = self.gest
        main = CYAN if g != "FIST" else (80, 170, 255)
        pul = 1.0 + 0.25 * self.pulse
        th = np.radians(np.linspace(0, 360, 240, endpoint=False))
        deg = np.degrees(th)
        bump = np.zeros_like(deg)
        for c0, wd, hgt in ((-90, 26, 0.07), (20, 20, 0.05), (160, 22, 0.06), (230, 16, 0.045)):
            d = (deg - (c0 + rot) + 180) % 360 - 180
            bump += hgt * np.clip((1 - np.abs(d) / wd) * 5, 0, 1)
        r = R * 1.0 * (1 + bump)
        pts = np.stack([C[0] + r * np.cos(th), C[1] + r * np.sin(th)], 1)
        poly(L, pts, dim(TURQ, 1.0), 2, True)
        circle(L, C, R * 0.90, dim(TURQ, 0.85), 2)
        w1 = rot + 18 * math.sin(t * 0.6)
        for s, e, th2 in ((200, 292, 0.06), (-72, -20, 0.045), (28, 62, 0.06), (95, 150, 0.06)):
            arc(L, C, R * 0.835, s + w1, e + w1, dim(main, 0.95 * pul), R * th2)
        for i in range(18):
            ang = rot - 62 + i * 3.6 + 4 * math.sin(t * 1.3)
            lvl = 0.55 + 0.45 * (math.sin(t * 3.0 + i * 0.6) > -0.2)
            radial_cell(L, C, R * 0.70, ang, R * 0.09, R * 0.03, dim(TURQ, lvl), 1, dim(TURQ, lvl * 0.7))
        for i in range(10):
            s = rot + t * 14 + i * 36
            arc(L, C, R * 0.64, s, s + 12, dim(CYAN, 0.8), 2)
        arc(L, C, R * 0.92, rot + 120 + t * 20, rot + 160 + t * 20, WHITE, 2)
        arc(L, C, R * 0.60, rot - 75, rot - 30, WHITE, 2)
        lvl = self.m.openness
        rrect_arc(L, C, R * 0.46, R * 0.56, rot - 150, rot - 62, dim(TURQ, 0.9), 2)
        n = 24
        for i in range(n):
            ang = rot - 148 + i * (84 / (n - 1))
            on = i / (n - 1) <= lvl + 0.04
            line(L, polar(C, R * 0.47, ang), polar(C, R * (0.54 if i % 4 == 0 else 0.51), ang),
                 WHITE if on else dim(WHITE, 0.25), 1)
        lit = int(round(np.clip((self.conf - 0.5) / 0.5, 0, 1) * 4))
        for i in range(4):
            p = polar(C, R * 1.12, rot - 90 - 15 + i * 10)
            circle(L, p, max(2, R * 0.025), WHITE if i < lit else dim(WHITE, 0.2), -1)
        orb = ORB if g != "FIST" else (60, 110, 255)
        ro = R * 0.31
        D = max(8, int(2 * ro * (1 + 0.04 * math.sin(t * 4))))
        e = self.plasma.edges(t + (0.0 if g != "FIST" else t * 0.8))
        patch = cv2.resize(e, (D, D), interpolation=cv2.INTER_AREA if D < 128 else cv2.INTER_LINEAR)
        ang = self.rot_unw * 2.0 + self.spin
        M = cv2.getRotationMatrix2D((D / 2, D / 2), -ang, 1.0)
        patch = cv2.warpAffine(patch, M, (D, D), flags=cv2.INTER_LINEAR)
        img = (patch[..., None] * np.array(orb, np.float32) * (0.8 + 0.2 * self.pulse)).clip(0, 255).astype(np.uint8)
        paste_add(L, img, C[0], C[1])
        circle(L, C, D / 2, dim(orb, 0.8), 1)
        for k in range(12):
            a_k = ang + k * 30
            line(L, polar(C, D / 2 + 3, a_k), polar(C, D / 2 + (R * 0.07 if k % 3 == 0 else R * 0.035), a_k), dim(orb, 0.9), 1)

    def _fingers(self, L, pts, C, R, t, show_lm, extras):
        P = self.P
        act = min(1.0, self.speed * 0.4)
        for fi, f in enumerate(FINGERS):
            dv = pts[f[0]] - C
            dv = dv / (np.hypot(*dv) + 1e-6)
            chain = [C + dv * R * 0.93] + [pts[i] for i in f]
            curve = catmull(chain, 10)
            m = len(curve)
            tang = np.gradient(curve, axis=0)
            nrm = np.stack([-tang[:, 1], tang[:, 0]], 1)
            nrm /= (np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-6)
            u = np.linspace(0, 1, m)
            amp = (0.022 + 0.03 * act) * P
            off = amp * np.sin(2 * np.pi * (u * 1.1) - t * 1.8 + fi * 1.7) * (4 * u * (1 - u))
            off += 0.35 * amp * np.sin(2 * np.pi * (u * 2.4) - t * 2.9 + fi) * (4 * u * (1 - u))
            poly(L, curve + nrm * off[:, None], ORANGE, 1)
        if extras:
            for i, j in CONN:
                line(L, pts[i], pts[j], dim(CYAN, 0.35), 1)
        if show_lm:
            rr = max(3.5, P * 0.03)
            for i in range(21):
                circle(L, pts[i], rr, GREEN, 1)

    def _trails(self, L):
        for tr in self.trails:
            n = len(tr)
            for i in range(1, n):
                f = i / n
                line(L, tr[i - 1], tr[i], dim(ORANGE, 0.15 + 0.85 * f), 1 + int(2 * f))

    def _gauge(self, L, C, R, t):
        elev = self.elev
        e = math.radians(elev)
        d = np.array([self.tdir * math.cos(e), -math.sin(e)])
        d /= np.hypot(*d) + 1e-9
        A = math.degrees(math.atan2(d[1], d[0]))
        flat = 1 - min(abs(elev), 85) / 85.0
        G = C + d * R * 1.62
        rg = R * (0.85 + 1.0 * flat)
        G = np.clip(G, [rg * 0.5, rg * 0.5], [self.w - rg * 0.5, self.h - rg * 0.5])
        n_cells, pitch = 12, 8.5
        for i in range(n_cells):
            an = A - pitch * (n_cells - 1) / 2 + i * pitch
            radial_cell(L, G, rg, an, rg * 0.15, rg * 0.085, RED, 1.4)
        if self.g2 > 0.3:
            for ci in (8, 10):
                an = A - pitch * (n_cells - 1) / 2 + ci * pitch
                radial_cell(L, G, rg, an, rg * 0.15, rg * 0.15, OUTC, 1)
        nA = 1 + int(round(4.6 * flat))
        ca = -90 + 40 * flat
        c0 = (G[0], G[1] - R * 0.38 * (1 - flat))
        for i in range(nA):
            arc(L, c0, R * (0.20 + 0.18 * i), ca - 52, ca + 52, ORANGE, 2)
        arc(L, c0, R * (0.20 + 0.18 * min(1, nA - 1)), ca + 5, ca + 58, CYAN, 2)
        for k in range(3):
            s0 = 120 + k * 42 + 6 * math.sin(t * 1.5)
            arc(L, G, rg * 0.45, s0, s0 + 12, CYAN, 2)
        pixel_text(L, "%d" % int(round(elev)) + "o", (G[0], G[1] + R * (0.24 + 0.45 * (1 - flat))),
                   max(2, int(R * 0.027)), WHITE)
        return A

    def _outer_hud(self, L, C, R, rot, t, A):
        facing = getattr(self.m, "facing", True)
        allowed = facing and self.gest not in ("PINCH", "POINT", "FIST")
        el = self.elev
        if not allowed:
            self.t1 = self.t2 = False
        else:
            if el >= 20.0:
                self.t1 = True
            elif el < 18.5:
                self.t1 = False
            if el > 60.5:
                self.t2 = True
            elif el < 59.5:
                self.t2 = False
        dt = self._dt
        w1, w2 = (self.t1 and not self.t2), self.t2
        self.g1 = min(1.0, self.g1 + dt / 0.16) if w1 else max(0.0, self.g1 - dt / 0.09)
        self.g2 = min(1.0, self.g2 + dt / 0.16) if w2 else max(0.0, self.g2 - dt / 0.09)
        self.big = max(self.g1, self.g2)
        col = OUTC
        Rb = R * 1.9
        e1 = self.g1 * self.g1 * (3 - 2 * self.g1)
        e2 = self.g2 * self.g2 * (3 - 2 * self.g2)
        if e1 > 0.01:
            a0 = A + 46
            span = 110.0 * e1
            arc(L, C, Rb, a0, a0 + span, col, 1)
            i = 0
            while i * 7.5 <= span:
                ang = a0 + i * 7.5
                line(L, polar(C, Rb, ang), polar(C, Rb - R * (0.13 if i % 4 == 0 else 0.07), ang), col, 1)
                i += 1
            for ang in (a0, a0 + span):
                line(L, polar(C, Rb - R * 0.1, ang), polar(C, Rb + R * 0.1, ang), col, 1)
            hf = 16 * e1
            c = A - 19 + 4 * math.sin(t * 0.5)
            rrect_arc(L, C, R * 1.95, R * 2.2, c - hf, c + hf, col, 1.4)
            hs = 5 * e1
            rrect_arc(L, C, R * 1.95, R * 2.08, A + 125 - hs, A + 125 + hs, col, 1.2)
            self._bars(L, C, R, A + 3 + 3 * math.sin(t * 0.4), 12, 3.6, 2.15, 0.28, 0.50, e1, t, 2)
        if e2 > 0.01:
            a0 = A + 28
            span = 304.0 * min(1.0, e2 / 0.6)
            arc(L, C, Rb, a0, a0 + span, col, 1)
            i = 0
            while i * 7.5 <= span:
                ang = a0 + i * 7.5
                line(L, polar(C, Rb, ang), polar(C, Rb - R * (0.13 if i % 4 == 0 else 0.07), ang), col, 1)
                i += 1
            for ctr, spn, rin, rout, st, dbl in ((-77, 32, 2.10, 2.30, 0.25, False),
                                                 (77, 56, 2.14, 2.40, 0.40, True),
                                                 (148, 34, 2.06, 2.28, 0.55, False)):
                pr = float(np.clip((e2 - st) / 0.3, 0, 1))
                if pr <= 0:
                    continue
                c = A + ctr + 7 * math.sin(t * 0.45 + ctr)
                hf = spn / 2 * pr
                rrect_arc(L, C, R * rin, R * rout, c - hf, c + hf, col, 1.4)
                if dbl:
                    arc(L, C, R * (rin - 0.08), c - hf, c + hf, col, 1)
            self._bars(L, C, R, A + 142 + 6 * math.sin(t * 0.35), 26, 2.2, 2.30, 0.14, 0.60, e2, t, 0)
            self._bars(L, C, R, A + 92 + 6 * math.sin(t * 0.35), 9, 4.0, 2.48, 0.28, 0.62, e2, t, 5)
            if self.pts is not None and e2 > 0.6:
                d = self.pts[4] - self.pts[3]
                d = d / (np.hypot(*d) + 1e-6)
                radial_cell(L, self.pts[4] + d * R * 0.32, 0, 45, R * 0.2, R * 0.2, col, 1)

    def _bars(self, L, C, R, cc, n, step, base, lo, hi, e, t, seed):
        for j in range(n):
            dl = abs(j - (n - 1) / 2) / (n / 2) * 0.35
            vis = float(np.clip((e - dl) / 0.65, 0, 1))
            if vis <= 0:
                continue
            ang = cc + (j - (n - 1) / 2) * step
            v = 0.5 + 0.28 * math.sin(t * 2.6 + j * 0.9 + seed) + 0.22 * math.sin(t * 4.1 + j * 1.7)
            v = float(np.clip(0.55 * v + 0.45 * self.spec[(j * 3) % len(self.spec)], 0, 1))
            ln = R * (lo + (hi - lo) * v) * vis
            line(L, polar(C, R * base, ang), polar(C, R * base + ln, ang), OUTC, 1)

    def _side_panel(self, L, pts, C, R, t, a):
        m = self.m
        Rb = R * 2.05
        right = C[0] < self.w / 2
        px = C[0] + (Rb + 26 if right else -Rb - 190)
        px = float(np.clip(px, 12, self.w - 185))
        py = float(np.clip(C[1] + Rb * 0.35, 120, self.h - 110))
        Rr = float(np.clip(R * 0.55, 34, 70))
        rc = (px + Rr + 4, py - Rr - 14)
        circle(L, rc, Rr, dim(TURQ, 0.8), 1)
        circle(L, rc, Rr * 0.5, dim(TURQ, 0.5), 1)
        line(L, (rc[0] - Rr, rc[1]), (rc[0] + Rr, rc[1]), dim(TURQ, 0.35), 1)
        line(L, (rc[0], rc[1] - Rr), (rc[0], rc[1] + Rr), dim(TURQ, 0.35), 1)
        sw = (t * 160) % 360
        for k in range(10):
            arc(L, rc, Rr * 0.97, sw - k * 4, sw - k * 4 + 4, dim(CYAN, 1.0 - k * 0.1), 2)
        line(L, rc, polar(rc, Rr, sw), CYAN, 1)
        for i in TIPS:
            v = (pts[i] - C) / (self.P * 2.1)
            if np.hypot(*v) > 1:
                v = v / np.hypot(*v)
            circle(L, (rc[0] + v[0] * Rr, rc[1] + v[1] * Rr), 2.2, ORANGE, -1)
        rows = [("GESTURE", NAMES.get(self.gest, "TRACKING")),
                ("OPENNESS", "%d%%" % round(m.openness * 100)),
                ("T-I ANGLE", "%.0f deg" % abs(m.ti_angle)),
                ("ROLL", "%+.0f deg" % m.roll),
                ("PALM", "%d px" % round(m.palm)),
                ("CONF", "%d%%" % round(self.conf * 100))]
        y = py + 6
        line(L, (px, y - 12), (px + 170, y - 12), dim(CYAN, 0.7), 1)
        for k, v in rows:
            text(L, k, (px, y + 8), dim(CYAN, 0.9), 0.38)
            text(L, v, (px + 80, y + 8), WHITE, 0.4)
            y += 18
        anchor = polar(C, Rb, 0 if right else 180)
        line(L, anchor, (px + (0 if right else 170), py - 12), dim(CYAN, 0.45), 1)

    def _gesture_fx(self, L, pts, C, R, rot, t, a):
        g = self.gest
        if g == "POINT" and not getattr(self.m, "thumb_ext", False):
            p = pts[8]
            r = R * 0.28 * (1 + 0.1 * math.sin(t * 6))
            for k in range(4):
                s = t * 120 + k * 90
                arc(L, p, r, s, s + 50, ORANGE, 2)
            line(L, (p[0] - r * 1.6, p[1]), (p[0] - r * 0.5, p[1]), CYAN, 1)
            line(L, (p[0] + r * 0.5, p[1]), (p[0] + r * 1.6, p[1]), CYAN, 1)
        elif g == "PINCH":
            p4, p8 = pts[4], pts[8]
            line(L, p4, p8, WHITE, 2)
            mid = (p4 + p8) / 2
            rr = R * (0.12 + 0.2 * ((t * 1.8) % 1.0))
            circle(L, mid, rr, dim(ORANGE, 1.0 - ((t * 1.8) % 1.0) * 0.8), 2)
        elif g == "PEACE":
            p8, p12 = pts[8], pts[12]
            for p in (p8, p12):
                for k in range(3):
                    arc(L, p, R * (0.14 + 0.09 * k + 0.05 * math.sin(t * 5 - k)), rot - 130, rot - 50, CYAN, 2)
            line(L, p8, p12, dim(CYAN, 0.8), 1)
        elif g == "THUMB":
            for k in range(3):
                circle(L, C, R * (1.15 + 0.1 * k + 0.12 * ((t * 1.2 + k * .3) % 1)), dim(GREEN, 0.8 - 0.2 * k), 2)
        elif g == "FIST":
            for k in range(8):
                ang = rot + k * 45 + t * 60
                line(L, polar(C, R * 1.12, ang), polar(C, R * 1.2, ang), (80, 120, 255), 2)

    def _idle(self, L, t):
        c = (self.w / 2, self.h / 2)
        r = min(self.w, self.h) * 0.16
        for i in range(3):
            arc(L, c, r * (0.6 + 0.2 * i), t * (40 + 30 * i) * (-1) ** i, t * (40 + 30 * i) * (-1) ** i + 70, dim(CYAN, 0.8), 2)
        tick_arc(L, c, r * 1.1, r * 1.17, 0, 360, 10, dim(TURQ, 0.6), 1, 3)
        s = "SHOW YOUR HAND"
        (tw, _), _ = cv2.getTextSize(s, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 1)

    def status(self, L, fps, tracking, hud_on, lm_on, backend):
        w, h = self.w, self.h
        for (x, y, sx, sy) in ((14, 14, 1, 1), (w - 14, 14, -1, 1), (14, h - 14, 1, -1), (w - 14, h - 14, -1, -1)):
            line(L, (x, y), (x + 26 * sx, y), dim(CYAN, 0.7), 1)
            line(L, (x, y), (x, y + 26 * sy), dim(CYAN, 0.7), 1)
        text(L, "HOLO-HAND // CV INTERFACE", (30, 36), dim(CYAN, 0.9), 0.5)
        text(L, "FPS %02d" % round(fps), (30, 58), WHITE, 0.45)
        col = GREEN if tracking else ORANGE
        circle(L, (w - 150, 32), 5, col, -1)
        text(L, "TRACKING" if tracking else "SEARCHING", (w - 136, 37), col, 0.5)
        text(L, "[H] HUD %s  [L] JOINTS %s  [E] EXTRAS  [M] MIRROR  [S] SHOT  [Q] QUIT" % (
            "ON" if hud_on else "OFF", "ON" if lm_on else "OFF"), (30, h - 26), dim(WHITE, 0.65), 0.38)
