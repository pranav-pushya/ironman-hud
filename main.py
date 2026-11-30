#dev/creator=tubakhxn
import argparse
import os
import sys
import threading
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

try:
    import cv2
    import numpy as np
    import mediapipe
except ImportError as e:
    print("\n[ERROR] Missing dependency: %s\nRun run.bat (Windows) or: pip install -r requirements.txt\n" % e)
    sys.exit(1)

from holo.fx import Compositor, text, CYAN, dim
from holo.gestures import GestureRecognizer
from holo.hud import HandHUD
from holo.tracker import HandTracker, OneEuro, AsyncTracker
from holo.volume import WindowsVolume, PinchVolumeControl, draw_volume_panel

class Camera:

    def __init__(self, index, w, h):
        cap = None
        for backend in ((cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY) if os.name == "nt" else (cv2.CAP_ANY,)):
            c = cv2.VideoCapture(index, backend)
            if c.isOpened():
                cap = c
                break
            c.release()
        if cap is None:
            raise RuntimeError("Cannot open webcam #%d. Close other apps using it, check Windows camera "
                               "privacy settings, or try --camera 1." % index)
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self.cap, self.frame, self.ok, self.lock = cap, None, True, threading.Lock()
        self.fresh = False
        threading.Thread(target=self._run, daemon=True).start()
        t0 = time.time()
        while self.frame is None and time.time() - t0 < 6:
            time.sleep(0.02)
        if self.frame is None:
            raise RuntimeError("Webcam opened but delivered no frames.")

    def _run(self):
        fails = 0
        while self.ok:
            r, f = self.cap.read()
            if r:
                fails = 0
                with self.lock:
                    self.frame, self.fresh = f, True
            else:
                fails += 1
                time.sleep(0.01)
                if fails > 300:
                    self.ok = False

    def read(self):
        for _ in range(6):
            with self.lock:
                if self.fresh or not self.ok:
                    self.fresh = False
                    return self.ok, self.frame
            time.sleep(0.003)
        return self.ok, self.frame

    def release(self):
        self.ok = False
        time.sleep(0.05)
        self.cap.release()

class VideoFile:
    def __init__(self, path):
        self.cap = cv2.VideoCapture(path)
        if not self.cap.isOpened():
            raise RuntimeError("Cannot open video file: %s" % path)
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 30.0
        self.n = 0

    def read(self):
        r, f = self.cap.read()
        self.n += 1
        return r, f

    def release(self):
        self.cap.release()

def splash(win, w, h, msg, p):
    img = np.zeros((h, w, 3), np.uint8)
    text(img, "HOLOGRAPHIC HAND TRACKING HUD", (w // 2 - 250, h // 2 - 30), CYAN, 0.9, 2)
    text(img, msg, (w // 2 - 250, h // 2 + 10), (255, 255, 255), 0.55)
    cv2.rectangle(img, (w // 2 - 250, h // 2 + 30), (w // 2 + 250, h // 2 + 38), dim(CYAN, 0.4), 1)
    cv2.rectangle(img, (w // 2 - 250, h // 2 + 30), (w // 2 - 250 + int(500 * p), h // 2 + 38), CYAN, -1)
    if win:
        win.show(img)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--video", help="process a video file instead of the webcam")
    ap.add_argument("--out", help="write rendered result to this mp4 (headless unless --show)")
    ap.add_argument("--show", action="store_true", help="show a window while rendering a file")
    ap.add_argument("--quality", type=int, default=0, choices=(0, 1), help="hand model: 0 fast (default live), 1 accurate")
    ap.add_argument("--no-mirror", action="store_true", help="do not mirror the webcam image")
    ap.add_argument("--max-frames", type=int, default=0)
    ap.add_argument("--dump-frames", type=str, default="", help="comma list of frame indexes to save as PNG")
    ap.add_argument("--background", action="store_true", help="run webcam volume gestures without a HUD window; Ctrl+C stops")
    ap.add_argument("--no-volume", action="store_true", help="disable system volume control")
    ap.add_argument("--helmet-preview", action="store_true", help="display the rotating 3D shell sample")
    args = ap.parse_args()
    if args.background and args.helmet_preview:
        ap.error("--helmet-preview needs video output or the HUD window")
    if args.background and (args.video or args.out or args.show or args.no_volume):
        ap.error("--background requires webcam volume control; do not combine it with --video, --out, --show or --no-volume")

    live = args.video is None
    headless = args.background or (bool(args.out) and not args.show)
    mirror = live and not args.no_mirror
    win = None
    volume = None
    if live and not args.no_volume:
        try:
            volume = PinchVolumeControl(WindowsVolume())
            print("Volume gestures ON: pinch thumb + index for a moment, then move up/down. Release to stop.", flush=True)
        except Exception as error:
            print("[WARNING] Volume control unavailable: %s\nRun run.bat to install audio dependencies." % error, flush=True)
            if args.background:
                return 1
    if args.background:
        print("Background mode: webcam stays active. Press Ctrl+C in this console to stop.", flush=True)
    W, H = args.width, args.height
    if not headless:
        from holo.display import open_window
        win = open_window("Holographic Hand Tracking HUD", W, H)
    splash(win, W, H, "Initialising hand tracker...", 0.25)
    try:
        tracker = HandTracker(os.path.join(ROOT, "models"), log=print, complexity=(1 if not live and args.quality == 0 else args.quality))
    except Exception as e:
        print("\n[ERROR] Hand tracker failed to start:\n%s\n" % e)
        return 1
    print("Tracker backend:", tracker.backend)
    splash(win, W, H, "Opening camera..." if live else "Opening video...", 0.6)
    try:
        src = Camera(args.camera, W, H) if live else VideoFile(args.video)
    except Exception as e:
        print("\n[ERROR] %s\n" % e)
        return 1
    ok, f0 = src.read()
    if not ok or f0 is None:
        print("[ERROR] No frames available.")
        return 1
    H0, W0 = f0.shape[:2]
    sc = min(1.0, (480.0 if args.background else 960.0) / W0)
    W, H = int(W0 * sc) // 2 * 2, int(H0 * sc) // 2 * 2
    splash(win, W, H, "Building interface...", 0.9)

    comp, hud = (None, None) if args.background else (Compositor(W, H), HandHUD(W, H))
    filt, rec = OneEuro(), GestureRecognizer()
    atr = AsyncTracker(tracker) if live else None
    writer = None
    if args.out:
        writer = cv2.VideoWriter(args.out, cv2.VideoWriter_fourcc(*"mp4v"), getattr(src, "fps", 30.0), (W, H))
    dump = {int(x) for x in args.dump_frames.split(",") if x.strip()}
    os.makedirs(os.path.join(ROOT, "captures"), exist_ok=True)

    hud_on, lm_on, extras = True, True, False
    fps, last, t_prev = 30.0, time.perf_counter(), None
    lost_since, present, grace = None, False, 0.4
    target = shown = m = None
    conf, last_seq, n = 0.0, -1, 0
    from collections import deque
    lab_hist, face_inv = deque(maxlen=15), False
    overlay = None
    if volume:
        try:
            from holo.volume_overlay import VolumeOverlay
            overlay = VolumeOverlay()
        except (ImportError, OSError) as error:
            print("Volume overlay unavailable:", error, flush=True)
    preview = None
    try:
        if args.helmet_preview:
            try:
                from holo.helmet.preview import ShellPreview
                preview = ShellPreview(W, H)
            except (ImportError, RuntimeError) as error:
                print("Helmet preview unavailable:", error)
                print(r"Install with .\.venv\Scripts\python.exe -m pip install -r requirements-helmet.txt")
                return 1
        while True:
            ok, frame = src.read()
            if not ok or frame is None:
                break
            if frame.shape[1] != W or frame.shape[0] != H:
                frame = cv2.resize(frame, (W, H), interpolation=cv2.INTER_AREA)
            if mirror:
                frame = cv2.flip(frame, 1)
            now = time.perf_counter()
            t = (n / src.fps) if not live else now
            dt = 1 / 30.0 if t_prev is None else max(1e-3, min(0.2, t - t_prev))
            t_prev = t
            if volume:
                volume.tick(now)
            if overlay:
                overlay.tick(now)

            if live:
                atr.submit(frame, int(now * 1000))
                res, seq = atr.latest()
            else:
                res, seq = tracker.process(frame, int(t * 1000)), n
            if seq != last_seq:
                last_seq = seq
                if volume:
                    # Only fresh, confident landmarks may change system volume.
                    # HUD grace/smoothing must never prolong a lost gesture.
                    points = res.lm * np.array([W, H], np.float32) if res is not None and res.score >= 0.55 else None
                    increasing = volume.update(points, now, H)
                    if overlay and increasing is not None:
                        try:
                            overlay.show(volume.level, increasing, volume.muted, now)
                        except OSError as error:
                            print("Volume overlay unavailable:", error, flush=True)
                            overlay.close()
                            overlay = None
                if res is not None:
                    lost_since, present = None, True
                    target = filt(res.lm * np.array([W, H], np.float32), t)
                    _, m = rec.update(target)
                    lab_hist.append(1 if str(res.label).lower().startswith("r") else -1)
                    v5, v17 = target[5] - target[0], target[17] - target[0]
                    cr = float(v5[0] * v17[1] - v5[1] * v17[0])
                    face = (cr > 0) == (sum(lab_hist) > 0)
                    if not mirror:
                        face = not face
                    m.facing = (not face) if face_inv else face
                    conf = res.score
                    if shown is None:
                        shown = target.copy()
                elif lost_since is None:
                    lost_since = t
            if present and lost_since is not None and t - lost_since > grace:
                present, shown = False, None
                filt.reset()
                rec.reset()
            if hud is not None and present and shown is not None:
                shown = shown + (target - shown) * (1 - np.exp(-dt * 16.0))
                hud.update(shown, rec.current, m, conf, True, dt, t)
            elif hud is not None:
                hud.update(None, "NONE", None, 0, False, dt, t)

            out = None
            if not args.background:
                L = hud.render(t, hud_on, lm_on, extras)
                scene = preview.composite(frame, t) if preview else frame
                out = comp.compose(scene, L, hud.alpha if hud_on else 0.0)
                if live and not args.no_volume:
                    draw_volume_panel(out, volume)
            if writer:
                writer.write(out)
            if n in dump and out is not None:
                cv2.imwrite(os.path.join(ROOT, "captures", "frame_%04d.png" % n), out)
            if win:
                k, closed = win.show(out)
                if closed or k in (27, ord("q"), ord("Q")):
                    break
                if k in (ord("h"), ord("H")):
                    hud_on = not hud_on
                elif k in (ord("l"), ord("L")):
                    lm_on = not lm_on
                elif k in (ord("e"), ord("E")):
                    extras = not extras
                elif k in (ord("f"), ord("F")):
                    face_inv = not face_inv
                elif k in (ord("m"), ord("M")) and live:
                    mirror = not mirror
                elif k in (ord("s"), ord("S")):
                    p = os.path.join(ROOT, "captures", time.strftime("holo_%Y%m%d_%H%M%S.png"))
                    cv2.imwrite(p, out)
                    print("Saved", p)
                elif k in (ord("v"), ord("V")) and volume:
                    volume.toggle()
            n += 1
            fps += (1.0 / max(1e-4, time.perf_counter() - last) - fps) * 0.1
            last = time.perf_counter()
            if args.max_frames and n >= args.max_frames:
                break
            if args.background:
                time.sleep(max(0.0, 1.0 / 30.0 - (time.perf_counter() - now)))
    except KeyboardInterrupt:
        pass
    finally:
        if preview:
            preview.close()
        if overlay:
            overlay.close()
        if atr:
            atr.close()
        src.release()
        tracker.close()
        if writer:
            writer.release()
        if win:
            win.close()
    print("Done. frames=%d avg_fps~%.1f" % (n, fps))
    return 0

if __name__ == "__main__":
    sys.exit(main())
