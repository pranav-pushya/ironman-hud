"""Read-only baseline for the existing camera/hand/HUD pipeline.

Run: python -m holo.helmet.benchmark --camera 0 --frames 180
No audio writes, keyboard hooks or microphone access. JSON reports stay local.
"""
import argparse
import json
from pathlib import Path
import platform
import time

import cv2
import numpy as np


def summary(samples):
    values = np.asarray(samples, dtype=float) * 1000
    return {"mean_ms": round(float(values.mean()), 3),
            "p95_ms": round(float(np.percentile(values, 95)), 3)}


def run(args):
    # Reuse production capture and hand tracking. Do not start the main app.
    from main import Camera, ROOT
    from holo.fx import Compositor
    from holo.gestures import GestureRecognizer
    from holo.hud import HandHUD
    from holo.tracker import AsyncTracker, HandTracker, OneEuro
    from holo.volume import WindowsVolume

    source = tracker = async_tracker = None
    audio = None
    audio_before = None
    audio_error = None
    try:
        try:
            audio = WindowsVolume()
            audio_before = (audio.get_level(), audio.get_mute())
        except Exception as error:
            audio_error = str(error)
        source = Camera(args.camera, 1280, 720) if args.camera is not None else None
        tracker = HandTracker(str(Path(ROOT) / "models"), log=lambda msg: None)
        async_tracker = AsyncTracker(tracker)
        width, height = 960, 540
        hud, compositor = HandHUD(width, height), Compositor(width, height)
        recognizer, smooth = GestureRecognizer(), OneEuro()
        capture_times, render_times, loop_times = [], [], []
        last_seq, fresh_results, hand_results = -1, 0, 0
        points = metrics = None
        confidence = 0.0
        last_hand = -float("inf")
        for index in range(args.warmup + args.frames):
            begin = time.perf_counter()
            if source:
                ok, frame = source.read()
                if not ok or frame is None:
                    raise RuntimeError("Camera stopped delivering frames")
                frame = cv2.flip(cv2.resize(frame, (width, height)), 1)
            else:
                frame = np.full((height, width, 3), 35, np.uint8)
            captured = time.perf_counter()
            async_tracker.submit(frame, int(captured * 1000))
            result, seq = async_tracker.latest()
            measured = index >= args.warmup
            if seq != last_seq:
                last_seq = seq
                fresh_results += int(measured)
                if result is not None:
                    hand_results += int(measured)
                    points = smooth(result.lm * np.array([width, height]), captured)
                    _, metrics = recognizer.update(points)
                    metrics.facing = True
                    confidence, last_hand = result.score, captured
            present = captured - last_hand <= .4
            hud.update(points if present else None, recognizer.current if present else "NONE",
                       metrics if present else None, confidence, present, 1 / 30, captured)
            draw_start = time.perf_counter()
            output = compositor.compose(frame, hud.render(captured, True, True, False), hud.alpha)
            if output.shape != (height, width, 3) or output.dtype != np.uint8:
                raise RuntimeError("Invalid HUD output")
            end = time.perf_counter()
            if measured:
                capture_times.append(captured - begin)
                render_times.append(end - draw_start)
                loop_times.append(end - begin)
        audio_after = (audio.get_level(), audio.get_mute()) if audio else None
        if audio_before is not None and (abs(audio_before[0] - audio_after[0]) > .001
                                         or audio_before[1] != audio_after[1]):
            raise RuntimeError("Audio state changed during the read-only check; retry without external audio changes")
        return {
            "source": "camera" if source else "synthetic",
            "camera": args.camera, "python": platform.python_version(),
            "resolution": [width, height], "frames": args.frames, "warmup": args.warmup,
            "scope": "capture + async hand submission/results + HUD compose; no window, face tracker or audio writes",
            "loop_fps": round(len(loop_times) / sum(loop_times), 2),
            "capture": summary(capture_times), "hud_render": summary(render_times),
            "loop": summary(loop_times), "fresh_hand_results": fresh_results,
            "detected_hand_results": hand_results,
            "audio_readback": "unchanged" if audio else "unavailable",
            "audio_error": audio_error,
        }
    finally:
        if async_tracker:
            async_tracker.close()
            async_tracker.thread.join(timeout=3)
        if tracker and (not async_tracker or not async_tracker.thread.is_alive()):
            tracker.close()
        if source:
            source.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera", type=int, help="omit for a synthetic frame source")
    parser.add_argument("--frames", type=int, default=180)
    parser.add_argument("--warmup", type=int, default=30)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.frames <= 0 or args.warmup < 0:
        parser.error("frames must be positive; warmup must be nonnegative")
    try:
        report = run(args)
    except Exception as error:
        print("Baseline check failed:", error)
        return 1
    payload = json.dumps(report, indent=2)
    print(payload)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(payload + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
