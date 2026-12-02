"""Transient, click-through volume indicator on the active Windows monitor."""
import ctypes as c
from ctypes import wintypes as w
import tkinter as tk
from PIL import Image, ImageDraw, ImageFont, ImageTk


class MonitorInfo(c.Structure):
    _fields_ = [('size', w.DWORD), ('monitor', w.RECT), ('work', w.RECT), ('flags', w.DWORD)]


def bind(dll, name, result, *args):
    function = getattr(dll, name)
    function.restype, function.argtypes = result, args
    return function


user = c.WinDLL('user32', use_last_error=True)
foreground = bind(user, 'GetForegroundWindow', w.HWND)
monitor_for = bind(user, 'MonitorFromWindow', w.HANDLE, w.HWND, w.DWORD)
monitor_info = bind(user, 'GetMonitorInfoW', w.BOOL, w.HANDLE, c.POINTER(MonitorInfo))
position = bind(user, 'SetWindowPos', w.BOOL, w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT)
set_dpi_context = bind(user, 'SetThreadDpiAwarenessContext', c.c_void_p, c.c_void_p)
parent = bind(user, 'GetParent', w.HWND, w.HWND)
get_style = bind(user, 'GetWindowLongPtrW', c.c_ssize_t, w.HWND, c.c_int)
set_style = bind(user, 'SetWindowLongPtrW', c.c_ssize_t, w.HWND, c.c_int, c.c_ssize_t)


class VolumeOverlay:
    width, height = 320, 80

    def __init__(self):
        self.label_font = ImageFont.truetype('segoeui.ttf', 17)
        self.number_font = ImageFont.truetype('seguisb.ttf', 24)
        # Background mode has no other GUI initialization for display scaling.
        self.previous_dpi_context = set_dpi_context(-4)
        self.root = None
        try:
            self.root = tk.Tk()
            self.root.withdraw()
            self.root.title('Gesture volume')
            self.root.overrideredirect(True)
            self.root.attributes('-topmost', True)
            self.root.attributes('-transparentcolor', 'black')
            self.label = tk.Label(self.root, borderwidth=0, background='black')
            self.label.pack()
            self.root.geometry('%dx%d' % (self.width, self.height))
            self.root.update_idletasks()
            self.hwnd = parent(self.root.winfo_id()) or self.root.winfo_id()
            # TOOLWINDOW | TRANSPARENT | NOACTIVATE
            set_style(self.hwnd, -20, get_style(self.hwnd, -20) | 0x80 | 0x20 | 0x08000000)
            self.expires = 0
            self.image = None
        except (OSError, tk.TclError) as error:
            self.close()
            raise OSError(str(error)) from error

    def show(self, level, increasing, muted, now):
        level = max(0.0, min(1.0, level))
        image = Image.new('RGB', (self.width, self.height))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((0, 0, 319, 79), 16, fill='#101c24', outline='#416775')
        accent = '#39dcf1'
        title = 'Volume up' if increasing else 'Volume down'
        draw.text((20, 27), title + ('  ·  Muted' if muted else ''), font=self.label_font,
                  fill='#ecf5f7', anchor='lm')
        draw.text((300, 27), f'{round(level * 100)}%', font=self.number_font, fill=accent, anchor='rm')
        draw.rounded_rectangle((20, 54, 299, 62), 4, fill='#384951')
        pixels = round(280 * level)
        if pixels:
            draw.rounded_rectangle((20, 54, 19 + pixels, 62), min(4, pixels // 2), fill=accent)
        self._display(image, now)

    def show_media(self, now):
        self.show_notice('Play / pause', 'Media command sent', now)

    def show_notice(self, title, detail, now):
        image = Image.new('RGB', (self.width, self.height))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((0, 0, 319, 79), 16, fill='#101c24', outline='#416775')
        title_font = self._fit_font(draw, title, self.number_font)
        detail_font = self._fit_font(draw, detail, self.label_font)
        draw.text((20, 25), title, font=title_font, fill='#39dcf1', anchor='lm')
        draw.text((20, 57), detail, font=detail_font, fill='#ecf5f7', anchor='lm')
        self._display(image, now)

    def _fit_font(self, draw, value, font):
        width = draw.textlength(value, font=font)
        available = self.width - 40
        return font if width <= available else font.font_variant(size=int(font.size * available / width))

    def _display(self, image, now):
        try:
            self.image = ImageTk.PhotoImage(image, master=self.root)
            self.label.configure(image=self.image)
            self.root.attributes('-alpha', 1.0)
            self.root.update_idletasks()
            self.root.deiconify()
        except tk.TclError as error:
            raise OSError(str(error)) from error
        info = MonitorInfo(size=c.sizeof(MonitorInfo))
        if not monitor_info(monitor_for(foreground(), 1), c.byref(info)):
            raise c.WinError(c.get_last_error())
        area = info.work
        x = (area.left + area.right - self.width) // 2
        y = area.bottom - self.height - 28
        if not position(self.hwnd, -1, x, y, self.width, self.height, 0x0050):
            raise c.WinError(c.get_last_error())
        self.expires = now + 1.5

    def tick(self, now):
        # Tk services the overlay even when no OpenCV window is present.
        try:
            self.root.update()
            if self.expires:
                remaining = self.expires - now
                if remaining <= 0:
                    self.root.withdraw()
                    self.expires = 0
                else:
                    position(self.hwnd, -1, 0, 0, 0, 0, 0x0013)
                    self.root.attributes('-alpha', min(1.0, remaining / 0.25))
        except tk.TclError as error:
            raise OSError(str(error)) from error

    def close(self):
        if self.root is not None:
            try:
                self.root.destroy()
            except tk.TclError:
                pass
            self.root = None
        if self.previous_dpi_context:
            set_dpi_context(self.previous_dpi_context)
