"""Transient, click-through Windows volume indicator on the active monitor."""
import ctypes as c
from ctypes import wintypes as w

from PIL import Image, ImageDraw, ImageFont


class MonitorInfo(c.Structure):
    _fields_ = [("size", w.DWORD), ("monitor", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]


class BitmapHeader(c.Structure):
    _fields_ = [("size", w.DWORD), ("width", w.LONG), ("height", w.LONG),
                ("planes", w.WORD), ("depth", w.WORD), ("compression", w.DWORD),
                ("image_size", w.DWORD), ("xppm", w.LONG), ("yppm", w.LONG),
                ("colors", w.DWORD), ("important", w.DWORD)]


class Blend(c.Structure):
    _fields_ = [(field, w.BYTE) for field in ("operation", "flags", "opacity", "use_alpha")]


def bind(dll, name, result, *args):
    function = getattr(dll, name)
    function.restype, function.argtypes = result, args
    return function


user = c.WinDLL("user32", use_last_error=True)
gdi = c.WinDLL("gdi32", use_last_error=True)
create = bind(user, "CreateWindowExW", w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD,
              c.c_int, c.c_int, c.c_int, c.c_int, w.HWND, w.HMENU, w.HINSTANCE, c.c_void_p)
position = bind(user, "SetWindowPos", w.BOOL, w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT)
present = bind(user, "UpdateLayeredWindow", w.BOOL, w.HWND, w.HDC, c.POINTER(w.POINT),
               c.POINTER(w.SIZE), w.HDC, c.POINTER(w.POINT), w.DWORD, c.POINTER(Blend), w.DWORD)
foreground = bind(user, "GetForegroundWindow", w.HWND)
monitor_for = bind(user, "MonitorFromWindow", w.HANDLE, w.HWND, w.DWORD)
monitor_info = bind(user, "GetMonitorInfoW", w.BOOL, w.HANDLE, c.POINTER(MonitorInfo))
make_dc = bind(gdi, "CreateCompatibleDC", w.HDC, w.HDC)
make_bitmap = bind(gdi, "CreateDIBSection", w.HBITMAP, w.HDC, c.POINTER(BitmapHeader),
                   w.UINT, c.POINTER(c.c_void_p), w.HANDLE, w.DWORD)
select = bind(gdi, "SelectObject", w.HANDLE, w.HDC, w.HANDLE)
delete_dc = bind(gdi, "DeleteDC", w.BOOL, w.HDC)
delete_bitmap = bind(gdi, "DeleteObject", w.BOOL, w.HANDLE)
show_window = bind(user, "ShowWindow", w.BOOL, w.HWND, c.c_int)
destroy = bind(user, "DestroyWindow", w.BOOL, w.HWND)
peek = bind(user, "PeekMessageW", w.BOOL, c.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT)
dispatch = bind(user, "DispatchMessageW", c.c_ssize_t, c.POINTER(w.MSG))


class VolumeOverlay:
    width, height = 320, 80
    # LAYERED | TRANSPARENT | TOOLWINDOW | NOACTIVATE
    styles = 0x00080000 | 0x20 | 0x80 | 0x08000000

    def __init__(self):
        self.label = ImageFont.truetype("segoeui.ttf", 17)
        self.number = ImageFont.truetype("seguisb.ttf", 24)
        self.hwnd = create(self.styles, "STATIC", "Gesture volume", 0x80000000,
                           0, 0, self.width, self.height, None, None, None, None)
        if not self.hwnd:
            raise c.WinError(c.get_last_error())
        self.expires = 0
        self.dc = make_dc(None)
        self.bits = c.c_void_p()
        header = BitmapHeader(size=c.sizeof(BitmapHeader), width=self.width, height=-self.height,
                              planes=1, depth=32)
        self.bitmap = make_bitmap(self.dc, c.byref(header), 0, c.byref(self.bits), None, 0)
        self.original = select(self.dc, self.bitmap) if self.dc and self.bitmap else None
        if not self.original:
            error = c.WinError(c.get_last_error())
            self.close()
            raise error
        self.location = w.POINT()
        self.message = w.MSG()

    def _present(self, alpha):
        # Windows composites this surface directly, even without a GUI event loop.
        if not present(self.hwnd, None, c.byref(self.location), c.byref(w.SIZE(self.width, self.height)),
                       self.dc, c.byref(w.POINT()), 0, c.byref(Blend(0, 0, alpha, 1)), 2):
            raise c.WinError(c.get_last_error())

    def show(self, level, increasing, muted, now):
        percent = round(100 * level)
        image = Image.new("RGBA", (self.width, self.height))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((0, 0, 319, 79), 16, fill="#101c24", outline="#416775")
        accent = "#39dcf1"
        title = "Volume up" if increasing else "Volume down"
        draw.text((20, 27), title + ("  ·  Muted" if muted else ""), font=self.label,
                  fill="#ecf5f7", anchor="lm")
        draw.text((300, 27), f"{percent}%", font=self.number, fill=accent, anchor="rm")
        draw.rounded_rectangle((20, 54, 299, 62), 4, fill="#384951")
        pixels = round(280 * level)
        if pixels:
            draw.rounded_rectangle((20, 54, 19 + pixels, 62), min(4, pixels // 2), fill=accent)
        pixels = image.tobytes("raw", "BGRA")
        c.memmove(self.bits, pixels, len(pixels))
        info = MonitorInfo(size=c.sizeof(MonitorInfo))
        if not monitor_info(monitor_for(foreground(), 1), c.byref(info)):
            raise c.WinError(c.get_last_error())
        area = info.work
        x = (area.left + area.right - self.width) // 2
        self.location = w.POINT(x, area.bottom - self.height - 28)
        self._present(255)
        if not position(self.hwnd, -1, x, area.bottom - self.height - 28,
                        self.width, self.height, 0x0050):  # TOPMOST, SHOWWINDOW | NOACTIVATE
            raise c.WinError(c.get_last_error())
        self.expires = now + 1.5

    def tick(self, now):
        # Service this window without consuming the camera HUD's keyboard events.
        while peek(c.byref(self.message), self.hwnd, 0, 0, 1):
            dispatch(c.byref(self.message))
        if self.expires:
            remaining = self.expires - now
            if remaining <= 0:
                show_window(self.hwnd, 0)
                self.expires = 0
            elif remaining < 0.25:
                self._present(round(255 * remaining / 0.25))

    def close(self):
        if self.original:
            select(self.dc, self.original)
        if self.bitmap:
            delete_bitmap(self.bitmap)
        if self.dc:
            delete_dc(self.dc)
        destroy(self.hwnd)
