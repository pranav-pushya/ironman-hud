"""Interactive desktop check. Run from the repo with python -m tests.desktop_overlay_check."""
import ctypes
import time

from PIL import ImageGrab
from holo.volume_overlay import VolumeOverlay, foreground, user, w


def main():
    user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    panel = VolumeOverlay()
    try:
        original_focus = foreground()
        for level, increasing in ((0.64, True), (0.26, False)):
            now = time.monotonic()
            panel.show(level, increasing, False, now)
            time.sleep(0.2)
            rect = w.RECT()
            assert user.GetWindowRect(w.HWND(panel.hwnd), ctypes.byref(rect))
            # Read only the bar's interior. Test the filled and empty portions.
            cyan = (57, 220, 241)
            expected = (cyan, cyan if increasing else (56, 73, 81))
            deadline = time.monotonic() + 2
            while True:
                panel.tick(now + 0.3)
                bar = ImageGrab.grab((rect.left + 30, rect.top + 58, rect.left + 170,
                                      rect.top + 59), include_layered_windows=True, all_screens=True)
                actual = (bar.getpixel((0, 0)), bar.getpixel((130, 0)))
                if all(max(abs(a-b) for a, b in zip(pixel, target)) < 12
                       for pixel, target in zip(actual, expected)):
                    break
                assert time.monotonic() < deadline, (level, actual, expected)
                time.sleep(.05)
            assert original_focus == foreground()
            # WindowFromPoint should see the app underneath the filled bar.
            hit = user.WindowFromPoint(w.POINT(rect.left + 30, rect.top + 58))
            assert hit != panel.hwnd
            panel.tick(now + 1.4)
            panel.tick(now + 1.6)
            assert not user.IsWindowVisible(w.HWND(panel.hwnd))
        print("Verified on-screen fill in both directions, focus, click-through and dismissal.")
    finally:
        panel.close()


if __name__ == "__main__":
    main()
