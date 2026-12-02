#dev/creator=tubakhxn
import argparse
import os
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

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
from holo.gestures import GestureRecognizer, interaction_points
from holo.hud import HandHUD
from holo.tracker import HandTracker, OneEuro, AsyncTracker
from holo.volume import WindowsVolume, PinchVolumeControl, PreviewVolume, draw_volume_panel
from holo.media import WindowsMedia, PeaceMediaControl
from holo.desktop_gestures import DesktopGestures
from holo.windows_desktop import WindowsDesktop
from holo.gesture_feedback import ACTION_TITLES, GestureFeedback, gesture_hint
from holo.camera_privacy import CAMERA_STATUS, FRAME_TIMEOUT, CameraPrivacy

class Camera:

    def __init__(self, index, w, h):
        self.backend = None
        self.frame, self.lock = None, threading.Lock()
        self.frame_at = 0.
        self.fresh = False
        self.on_frame = None
        self.stop = threading.Event()
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self._run, args=(index, w, h), daemon=True)
        self.thread.start()
        self.ready.wait(6.)
        if self.frame is None:
            self.release()
            if self.backend is None:
                raise RuntimeError("Cannot open webcam #%d. Close other apps using it, check Windows camera "
                                   "privacy settings, or try --camera 1." % index)
            raise RuntimeError("Webcam opened but delivered no frames.")

    @staticmethod
    def _open(index, w, h, backend):
        cap = cv2.VideoCapture(index, backend)
        if not cap.isOpened():
            cap.release()
            return None
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return cap

    def _run(self, index, w, h):
        cap = None
        try:
            backends = (cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY) if os.name == "nt" else (cv2.CAP_ANY,)
            for backend in backends:
                if self.stop.is_set():
                    return
                cap = self._open(index, w, h, backend)
                if cap is not None:
                    self.backend = int(cap.get(cv2.CAP_PROP_BACKEND))
                    break
            else:
                return
            last_frame = time.perf_counter()
            while not self.stop.is_set():
                if cap is None:
                    cap = self._open(index, w, h, self.backend)
                    if cap is None:
                        self.stop.wait(2.)
                        continue
                    last_frame = time.perf_counter()
                ok, frame = cap.read()
                captured_at = time.perf_counter()
                if ok and frame is not None:
                    last_frame = captured_at
                    with self.lock:
                        self.frame, self.fresh, self.frame_at = frame, True, captured_at
                        on_frame = self.on_frame
                    self.ready.set()
                    if on_frame is not None:
                        on_frame(frame, captured_at)
                elif captured_at - last_frame >= 1.5:
                    cap.release()
                    cap = None
                    self.stop.wait(.5)
                else:
                    self.stop.wait(.01)
        finally:
            self.ready.set()
            if cap is not None:
                cap.release()

    def read(self):
        ok, frame, captured_at = self.read_timed()
        return ok and time.perf_counter() - captured_at < FRAME_TIMEOUT, frame

    def read_timed(self):
        for _ in range(6):
            with self.lock:
                if self.fresh or self.stop.is_set():
                    self.fresh = False
                    return not self.stop.is_set(), self.frame, self.frame_at
            time.sleep(0.003)
        with self.lock:
            self.fresh = False
            return not self.stop.is_set(), self.frame, self.frame_at

    def release(self):
        self.stop.set()
        self.thread.join(timeout=1.)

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


def desktop_action(action, desktop, volume):
    """Run one action and return any feedback to show in the overlay."""
    if action.name == "mute":
        muted = volume.toggle_mute()
        return ("Muted" if muted else "Unmuted", "Windows audio")
    if action.name == "brightness":
        if desktop.start_brightness(action.value):
            return ("Brightness up" if action.value > 0 else "Brightness down", "Adjusting display")
    elif action.name == "pointer":
        desktop.move_pointer(action.value)
    elif action.name == "scroll":
        if desktop.scroll_foreground(action.value):
            return ("Scrolling up" if action.value > 0 else "Scrolling down", "Active window")
        return ("Scroll unavailable", "Focus a visible window")
    elif action.name in ("left_click", "right_click"):
        right = action.name == "right_click"
        desktop.click(right=right)
        return ("Right click" if right else "Left click", "Mouse")
    elif action.name in ("switch_apps", "switch_windows"):
        apps = action.name == "switch_apps"
        desktop.switch(action.value, apps=apps)
        return ("Switched app" if apps else "Switched window", "Windows desktop")
    elif action.name == "minimize":
        desktop.minimize()
        return ("Window minimized", "Windows desktop")
    elif action.name == "task_view":
        desktop.task_view()
        return ("Task View", "Shortcut sent to Windows")
    return None


def preview_action(action, volume):
    if action.name == "mute":
        return ("Mute" if volume.toggle_mute() else "Unmute", "Detected")
    if action.name == "brightness":
        return ("Brightness up" if action.value > 0 else "Brightness down", "Detected")
    if action.name == "scroll":
        return ("Scroll up" if action.value > 0 else "Scroll down", "Detected")
    return (ACTION_TITLES[action.name], "Detected")


def draw_gesture_status(image, status, heading):
    card_width = min(470, image.shape[1] - 20)
    if card_width < 260:
        return
    cv2.rectangle(image, (10, 10), (10 + card_width, 85), (27, 23, 14), -1)
    cv2.rectangle(image, (10, 10), (10 + card_width, 85), CYAN, 1)
    text(image, heading, (22, 30), CYAN, .42)
    text(image, status[0], (22, 54), (243, 247, 248), .63)
    text(image, status[1], (22, 75), CYAN, .42)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--video", help="process a video file instead of the webcam")
    ap.add_argument("--out", help="write rendered result to this mp4 (headless unless --show)")
    ap.add_argument("--show", action="store_true", help="show a window while rendering a file")
    ap.add_argument("--quality", type=int, choices=(0, 1), help="hand model: 0 fast, 1 accurate (desktop default)")
    ap.add_argument("--no-mirror", action="store_true", help="do not mirror the webcam image")
    ap.add_argument("--max-frames", type=int, default=0)
    ap.add_argument("--dump-frames", type=str, default="", help="comma list of frame indexes to save as PNG")
    ap.add_argument("--background", action="store_true", help="run webcam gestures without a HUD window; Ctrl+C stops")
    ap.add_argument("--no-volume", action="store_true", help="disable system volume control")
    ap.add_argument("--no-media", action="store_true", help="disable peace-sign play/pause gestures")
    ap.add_argument("--desktop", action="store_true", help="enable desktop gestures for mouse, windows and brightness")
    ap.add_argument("--gesture-check", action="store_true", help="show webcam recognition without sending any system actions")
    ap.add_argument("--no-helmet-sound", action="store_true", help="mute the live helmet movement sounds")
    ap.add_argument("--no-helmet-voice", action="store_true", help="leave the microphone off in live helmet mode")
    modes = ap.add_mutually_exclusive_group()
    modes.add_argument("--helmet-preview", action="store_true", help="display the rotating 3D shell sample")
    modes.add_argument("--helmet", action="store_true", help="wear the 3D helmet (J toggles, C changes finish, G adjusts fit)")
    ap.add_argument("--faceplate", choices=("brushed-silver", "black-chrome"), default="brushed-silver",
                    help="starting faceplate finish in helmet mode")
    ap.add_argument("--helmet-fit", type=Path, default=Path(ROOT) / "captures" / "helmet-fit.json",
                    help="local fit settings for --helmet")
    args = ap.parse_args()
    if args.gesture_check and (args.background or args.video or args.out or args.helmet or args.helmet_preview):
        ap.error("--gesture-check needs the live webcam HUD")
    if args.background and (args.helmet_preview or args.helmet):
        ap.error("helmet modes need video output or the HUD window")
    if args.background and (args.video or args.out or args.show or (args.no_volume and args.no_media and not args.desktop)):
        ap.error("--background requires webcam gestures; omit video/output options and enable volume, media or desktop control")

    live = args.video is None
    headless = args.background or (bool(args.out) and not args.show)
    mirror = live and not args.no_mirror
    win = None
    volume = None
    media = None
    if args.gesture_check:
        volume = PinchVolumeControl(PreviewVolume())
        media = PeaceMediaControl(SimpleNamespace(toggle=lambda: None), log=lambda _: None)
    if live and not args.no_media and not args.gesture_check:
        try:
            media = PeaceMediaControl(WindowsMedia())
            print("Media gestures ON: hold index + middle still for 0.6s, then lower fingers before repeating.", flush=True)
        except OSError as error:
            print("[WARNING] Media control unavailable:", error, flush=True)
    if live and not args.no_volume and not args.gesture_check:
        try:
            volume = PinchVolumeControl(WindowsVolume())
            print("Volume gestures ON: pinch thumb + index for a moment, then move up/down. Release to stop.", flush=True)
        except Exception as error:
            print("[WARNING] Volume control unavailable: %s\nRun run.bat to install audio dependencies." % error, flush=True)
    desktop = None
    desktop_enabled = args.gesture_check
    if live and not args.gesture_check and (args.desktop or not headless):
        try:
            desktop = WindowsDesktop()
            desktop_enabled = args.desktop
            print("Desktop gestures ON." if desktop_enabled else "Press D in the HUD to enable desktop gestures.", flush=True)
        except OSError as error:
            print("[WARNING] Desktop control unavailable:", error, flush=True)
    if args.background and volume is None and media is None and not desktop_enabled:
        return 1
    if args.background:
        print("Background mode: webcam stays active. Press Ctrl+C in this console to stop.", flush=True)
    W, H = args.width, args.height
    if not headless:
        from holo.display import open_window
        win = open_window("Gesture Check" if args.gesture_check else "Holographic Hand Tracking HUD", W, H)
    splash(win, W, H, "Initialising hand tracker...", 0.25)
    try:
        accuracy = args.quality if args.quality is not None else int(args.desktop or args.gesture_check or not live)
        tracker = HandTracker(os.path.join(ROOT, "models"), log=print, complexity=accuracy,
                              max_width=640 if args.desktop or args.gesture_check else 480)
    except Exception as e:
        print("\n[ERROR] Hand tracker failed to start:\n%s\n" % e)
        return 1
    print("Tracker backend:", tracker.backend)
    splash(win, W, H, "Opening camera..." if live else "Opening video...", 0.6)
    try:
        src = Camera(args.camera, W, H) if live else VideoFile(args.video)
    except Exception as e:
        print("\n[ERROR] %s\n" % e)
        tracker.close()
        if win:
            win.close()
        return 1
    ok, f0 = src.read()
    if not ok or f0 is None:
        print("[ERROR] No frames available.")
        src.release()
        tracker.close()
        if win:
            win.close()
        return 1
    H0, W0 = f0.shape[:2]
    max_frame_width = (640.0 if args.desktop else 480.0) if args.background else 960.0
    sc = min(1.0, max_frame_width / W0)
    W, H = int(W0 * sc) // 2 * 2, int(H0 * sc) // 2 * 2
    splash(win, W, H, "Building interface...", 0.9)

    comp, hud = (None, None) if args.background else (Compositor(W, H), HandHUD(W, H))
    filt, rec = OneEuro(), GestureRecognizer()
    desktop_gestures = DesktopGestures() if volume or desktop or media else None
    interactive_helmet = args.helmet and live and not headless
    atr = AsyncTracker(tracker, keep_samples=interactive_helmet) if live else None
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
    last_camera_frame = None
    from collections import deque
    lab_hist, face_inv = deque(maxlen=15), False
    overlay = None
    feedback = GestureFeedback()
    practice_status = CAMERA_STATUS["open"]
    camera_privacy = CameraPrivacy() if live else None
    camera_status = CAMERA_STATUS["checking"]
    can_read_shutter = live and os.name == "nt" and src.backend == cv2.CAP_DSHOW
    shutter_checked = False
    read_shutter = None
    camera_resumed_until = 0.
    camera_open_since = 0.
    pose = None
    hand_detected = False
    latest_observed_at = 0.
    if not args.gesture_check and (volume or media or desktop):
        try:
            from holo.volume_overlay import VolumeOverlay
            overlay = VolumeOverlay()
        except (ImportError, OSError) as error:
            print("Volume overlay unavailable:", error, flush=True)
    preview = None
    fitted = None
    try:
        if args.helmet_preview or args.helmet:
            try:
                if args.helmet:
                    from holo.helmet.session import FittedHelmet
                    fitted = FittedHelmet(W, H, args.helmet_fit, args.faceplate,
                                          sound=live and not headless and os.name == "nt" and not args.no_helmet_sound,
                                          auto_deploy=not live or headless, earcup=interactive_helmet,
                                          voice=interactive_helmet and os.name == "nt" and not args.no_helmet_voice)
                    print("Helmet ready. J deploys/retracts, C changes the faceplate, G shows fit controls.")
                    if interactive_helmet:
                        # Feed the same hand tracker from camera capture so a tap
                        # and its release can both be observed between HUD frames.
                        src.on_frame = lambda image, at: atr.submit(image, int(at*1000), mirror=mirror)
                        print("Double-tap your right earcup with your index finger to toggle the helmet.")
                else:
                    from holo.helmet.preview import ShellPreview
                    preview = ShellPreview(W, H)
            except (ImportError, RuntimeError, OSError, ValueError) as error:
                print("Helmet preview unavailable:", error)
                if isinstance(error, ImportError):
                    print(r"Install with .\.venv\Scripts\python.exe -m pip install -r requirements-helmet.txt")
                return 1
        while True:
            if live:
                ok, frame, captured_at = src.read_timed()
            else:
                ok, frame = src.read()
            if not ok or frame is None:
                break
            now = time.perf_counter()
            camera_open = True
            camera_changed = False
            camera_notice = None
            if camera_privacy:
                if can_read_shutter and not shutter_checked and now - captured_at < FRAME_TIMEOUT:
                    shutter_checked = True
                    try:
                        from holo.windows_camera_privacy import shutter_reader
                        read_shutter = shutter_reader(args.camera)
                    except (ImportError, OSError):
                        pass  # Use the feed when the optional Windows property is unavailable.
                previous_state = camera_privacy.state
                camera_state = camera_privacy.update(frame, captured_at, now, read_shutter)
                if camera_state == "unavailable":
                    read_shutter = None
                    shutter_checked = False
                camera_open = camera_state == "open"
                camera_changed = camera_state != previous_state
                if camera_changed:
                    camera_status = CAMERA_STATUS[camera_state]
                    if camera_open:
                        camera_open_since = int(captured_at * 1000) / 1000.
                        if previous_state == "closed":
                            camera_status = ("Camera shutter open", camera_status[1])
                        if previous_state != "checking":
                            camera_resumed_until = now + 1.5
                    if not camera_open or previous_state != "checking":
                        camera_notice = camera_status
                        print(camera_notice[0] + ".", flush=True)
            camera_frame = frame
            if camera_privacy and camera_state == "unavailable":
                frame = np.zeros_like(frame)
            if frame.shape[1] != W or frame.shape[0] != H:
                frame = cv2.resize(frame, (W, H), interpolation=cv2.INTER_AREA)
            raw = frame
            if mirror:
                frame = cv2.flip(frame, 1)
            t = (n / src.fps) if not live else now
            dt = 1 / 30.0 if t_prev is None else max(1e-3, min(0.2, t - t_prev))
            t_prev = t
            if volume:
                volume.tick(now)
            if media:
                media.tick(now)
            if overlay:
                try:
                    overlay.tick(now)
                except OSError as error:
                    print("Gesture overlay unavailable:", error, flush=True)
                    overlay.close()
                    overlay = None
            notice = None
            if desktop and not desktop_gestures.brightness_is_held(now):
                desktop.stop_brightness()

            hand_samples = ()
            if interactive_helmet:
                res, seq, hand_samples = atr.take_samples(mirror)
                observed_at = hand_samples[-1].timestamp if hand_samples else 0.
                hand_samples = [sample for sample in hand_samples
                                if camera_open and sample.timestamp >= camera_open_since]
            elif live:
                if camera_open and camera_frame is not last_camera_frame:
                    atr.submit(frame, int(captured_at * 1000))
                    last_camera_frame = camera_frame
                res, seq, observed_at = atr.latest_timed()
            else:
                res, seq = tracker.process(frame, int(t * 1000)), n
                observed_at = now
            if not camera_open or observed_at < camera_open_since:
                res = None
            if seq != last_seq or (camera_changed and not camera_open):
                last_seq = seq
                latest_observed_at = observed_at
                # Handedness confidence does not measure landmark quality.
                # Gate OS actions on a recent, suitably framed observation instead.
                points = interaction_points(res.lm, W, H) if res is not None and now - observed_at <= .25 else None
                hand_detected = res is not None
                click_pose = False
                if desktop_gestures:
                    # Match physical movement even when the HUD view is unmirrored.
                    controls = points
                    if points is not None and not mirror:
                        controls = points.copy()
                        controls[:, 0] = W - controls[:, 0]
                    pose, action = desktop_gestures.update(
                        controls, now, W, H, desktop=desktop_enabled,
                        mute=bool(volume and volume.enabled and volume.available),
                        playback_latched=bool(media and media.latched),
                        volume_engaged=bool(volume and volume.state == "ADJUSTING"),
                    )
                    if desktop and not desktop_gestures.brightness_is_held(now):
                        desktop.stop_brightness()
                    click_pose = desktop_enabled and pose in ("LEFT_CLICK", "RIGHT_CLICK")
                    if action:
                        try:
                            if args.gesture_check:
                                notice = preview_action(action, volume)
                            else:
                                notice = desktop_action(action, desktop, volume) or notice
                        except (OSError, RuntimeError) as error:
                            print("[WARNING] Desktop gesture:", error, flush=True)
                            notice = ("Action unavailable", "See console for details")
                if volume:
                    # Only fresh landmarks may change system volume.
                    # HUD grace/smoothing must never prolong a lost gesture.
                    increasing = volume.update(None if click_pose else points, now, H)
                    if increasing is not None and args.gesture_check:
                        notice = ("Volume %d%%" % round(volume.level * 100), "Detected (preview level)")
                    if overlay and increasing is not None:
                        try:
                            overlay.show(volume.level, increasing, volume.muted, now)
                            feedback.notice_until = now + .85
                        except OSError as error:
                            print("Volume overlay unavailable:", error, flush=True)
                            overlay.close()
                            overlay = None
                scrolling = bool(desktop_gestures and desktop_enabled and desktop_gestures.scroll.active)
                if media:
                    if media.update(None if click_pose else points, now, scrolling=scrolling, peace_pose=pose == "TWO"):
                        notice = ("Play / pause", "Detected" if args.gesture_check else "Media key sent")
                    elif media.failed:
                        notice = ("Playback unavailable", "Windows rejected the media key")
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
            if desktop and desktop_gestures.brightness_is_held(now):
                try:
                    brightness = desktop.poll_brightness()
                    if brightness is not None:
                        notice = ("Brightness %d%%" % brightness, "Screen")
                except OSError as error:
                    print("[WARNING]", error, flush=True)
                    notice = ("Brightness unavailable", "This display is not controllable")
            tracker_fresh = live and camera_open and latest_observed_at >= max(now - .25, camera_open_since)
            hint = None
            if tracker_fresh and pose is not None:
                hint = gesture_hint(pose, desktop_gestures, volume, media, desktop_enabled)
            message = feedback.update(hint, notice, now)
            if args.gesture_check:
                if message:
                    practice_status = message
                elif hint is None and now >= feedback.notice_until:
                    practice_status = CAMERA_STATUS["open"]
                    if tracker_fresh and hand_detected:
                        practice_status = ("Hand outside tracking area", "Keep wrist and fingertips in view")
            if args.background and camera_notice:
                message = camera_notice
            if message and overlay:
                try:
                    overlay.show_notice(*message, now)
                except OSError as error:
                    print("Gesture overlay unavailable:", error, flush=True)
                    overlay.close()
                    overlay = None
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
                hud_alpha = hud.alpha if hud_on else 0.0
                if fitted:
                    # The HUD uses display coordinates; the face and armor use
                    # raw camera coordinates. Put the HUD behind the metal.
                    layer = cv2.flip(L, 1) if mirror else L
                    background = comp.compose(raw, layer, hud_alpha)
                    scene = fitted.composite(raw, t, background=background, hand_samples=hand_samples)
                    out = cv2.flip(scene, 1) if mirror else scene
                else:
                    scene = preview.composite(frame, t) if preview else frame
                    out = comp.compose(scene, L, hud_alpha)
                if live and not args.no_volume and not args.gesture_check:
                    draw_volume_panel(out, volume)
                if fitted:
                    fitted.controls.draw(out, fitted.pose, mirror)
                camera_status_visible = live and (not camera_open or now < camera_resumed_until)
                if args.gesture_check:
                    status = camera_status if camera_status_visible else practice_status
                    draw_gesture_status(out, status, "GESTURE CHECK  /  SYSTEM ACTIONS OFF")
                elif camera_status_visible:
                    draw_gesture_status(out, camera_status, "WEBCAM")
            if writer:
                writer.write(out)
            if n in dump and out is not None:
                cv2.imwrite(os.path.join(ROOT, "captures", "frame_%04d.png" % n), out)
            if win:
                k, closed = win.show(out)
                if closed or k in (27, ord("q"), ord("Q")):
                    break
                if fitted and k >= 0:
                    fitted.key(k, time.perf_counter() if live else t)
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
                elif k in (ord("d"), ord("D")) and desktop:
                    desktop_enabled = not desktop_enabled
                    desktop.stop_brightness()
                    desktop_gestures.reset()
                    print("Desktop gestures %s." % ("ON" if desktop_enabled else "OFF"), flush=True)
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
        if desktop:
            desktop.close()
        if interactive_helmet:
            src.on_frame = None
        if fitted:
            fitted.close()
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
