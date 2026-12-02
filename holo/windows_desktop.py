"""Windows actions used by the desktop gestures."""
import ctypes as c
from ctypes import wintypes as w
import os
import subprocess
import time

from .media import Input


BRIGHTNESS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$monitors = @(
    Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightness |
    Where-Object Active
)
$screen = $monitors | Select-Object -First 1
if (!$screen) { throw 'No active screen exposes Windows brightness control.' }
$methods = Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightnessMethods |
    Where-Object InstanceName -EQ $screen.InstanceName | Select-Object -First 1
if (!$methods) { throw 'Windows found no brightness controls for the active screen.' }
$current = [int]$screen.CurrentBrightness
$target = [Math]::Max(0, [Math]::Min(100, $current + STEP))
$levels = @($screen.Level | Where-Object {
    ($_ -gt $current -and STEP -gt 0) -or ($_ -lt $current -and STEP -lt 0)
})
if ($levels.Count) {
    $target = $levels | Sort-Object { [Math]::Abs([int]$_ - $target) } | Select-Object -First 1
} elseif ($screen.Levels -gt 0) {
    $target = $current
}
if ($target -ne $current) {
    $result = Invoke-CimMethod -InputObject $methods -MethodName WmiSetBrightness -Arguments @{
        Timeout = [uint32]0
        Brightness = [byte]$target
    }
    if ($null -ne $result.ReturnValue -and $result.ReturnValue -ne 0) {
        throw 'The display rejected the brightness change.'
    }
    # Some drivers return no status. Report the level Windows actually applied.
    for ($i = 0; $i -lt 5; $i++) {
        $applied = (Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightness |
            Where-Object InstanceName -EQ $screen.InstanceName | Select-Object -First 1).CurrentBrightness
        if ($null -ne $applied -and $applied -ne $current) {
            Write-Output $applied
            exit
        }
        Start-Sleep -Milliseconds 80
    }
    throw 'The display did not report a brightness change.'
}
Write-Output $target
"""


def bind(dll, name, result, *args):
    function = getattr(dll, name)
    function.restype, function.argtypes = result, args
    return function


class WindowsDesktop:
    def __init__(self):
        if os.name != "nt":
            raise OSError("Desktop gestures require Windows.")
        user = c.WinDLL("user32", use_last_error=True)
        kernel = c.WinDLL("kernel32", use_last_error=True)
        dwm = c.WinDLL("dwmapi", use_last_error=True)
        self.send_input = bind(user, "SendInput", w.UINT, w.UINT, c.POINTER(Input), c.c_int)
        self.foreground = bind(user, "GetForegroundWindow", w.HWND)
        self.activate = bind(user, "SetForegroundWindow", w.BOOL, w.HWND)
        self.show_window = bind(user, "ShowWindowAsync", w.BOOL, w.HWND, c.c_int)
        self.is_minimized = bind(user, "IsIconic", w.BOOL, w.HWND)
        self.visible = bind(user, "IsWindowVisible", w.BOOL, w.HWND)
        self.get_title_size = bind(user, "GetWindowTextLengthW", c.c_int, w.HWND)
        self.get_window = bind(user, "GetWindow", w.HWND, w.HWND, w.UINT)
        self.get_style = bind(user, "GetWindowLongW", w.LONG, w.HWND, c.c_int)
        self.get_window_process = bind(user, "GetWindowThreadProcessId", w.DWORD, w.HWND, c.POINTER(w.DWORD))
        self.get_attribute = bind(dwm, "DwmGetWindowAttribute", w.LONG, w.HWND, w.DWORD, c.c_void_p, w.DWORD)
        self.get_cursor = bind(user, "GetCursorPos", w.BOOL, c.POINTER(w.POINT))
        self.set_cursor = bind(user, "SetCursorPos", w.BOOL, c.c_int, c.c_int)
        self.screen_metric = bind(user, "GetSystemMetrics", c.c_int, c.c_int)
        self.key_state = bind(user, "GetAsyncKeyState", c.c_short, c.c_int)
        self.open_process = bind(kernel, "OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
        self.process_image = bind(kernel, "QueryFullProcessImageNameW", w.BOOL, w.HANDLE, w.DWORD,
                                  w.LPWSTR, c.POINTER(w.DWORD))
        self.close_handle = bind(kernel, "CloseHandle", w.BOOL, w.HANDLE)
        self.window_callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        self.enum_windows = bind(user, "EnumWindows", w.BOOL, self.window_callback, w.LPARAM)
        self.window_order = []
        self.app_order = []
        self.remainder = (0., 0.)
        self.brightness = None
        self.brightness_started = 0.

    @staticmethod
    def key(code, release=False):
        event = Input(type=1)
        event.data.keyboard.key = code
        event.data.keyboard.flags = (2 if release else 0) | (1 if code == 0x5B else 0)
        return event

    def send(self, *events):
        batch = (Input * len(events))(*events)
        sent = self.send_input(len(events), batch, c.sizeof(Input))
        if sent != len(events):
            # Release any keys/buttons that may have gone down in a partial batch.
            for event in events[sent:] if sent else ():
                is_key_up = event.type == 1 and event.data.keyboard.flags & 2
                is_mouse_up = event.type == 0 and event.data.mouse.flags in (0x0004, 0x0010)
                if is_key_up or is_mouse_up:
                    self.send_input(1, c.byref(event), c.sizeof(Input))
            raise OSError("Windows did not accept the desktop input.")

    def modifier_down(self):
        return any(self.key_state(key) & 0x8000 for key in (0x10, 0x11, 0x12, 0x5B, 0x5C))

    def task_view(self):
        if self.modifier_down():
            raise OSError("Release the keyboard modifier keys before opening Task View.")
        self.send(self.key(0x5B), self.key(0x09), self.key(0x09, True), self.key(0x5B, True))

    def click(self, right=False):
        down, up = Input(), Input()
        down.data.mouse.flags, up.data.mouse.flags = (0x0008, 0x0010) if right else (0x0002, 0x0004)
        self.send(down, up)

    def move_pointer(self, delta):
        dx, dy = delta
        # Relative motion allows the hand to re-center with the finger lowered.
        tx = dx * self.screen_metric(0) * 2.5 + self.remainder[0]
        ty = dy * self.screen_metric(1) * 2.5 + self.remainder[1]
        x, y = round(tx), round(ty)
        self.remainder = tx - x, ty - y
        if not (x or y):
            return
        cursor = w.POINT()
        if not self.get_cursor(c.byref(cursor)) or not self.set_cursor(cursor.x + x, cursor.y + y):
            raise OSError("Windows did not accept the pointer movement.")

    def minimize(self):
        hwnd = self.foreground()
        if not hwnd or not self.get_title_size(hwnd) or not self.show_window(hwnd, 6):
            raise OSError("No foreground window could be minimized.")

    def _app_key(self, hwnd):
        pid = w.DWORD()
        self.get_window_process(hwnd, c.byref(pid))
        process = self.open_process(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if process:
            try:
                path = c.create_unicode_buffer(1024)
                size = w.DWORD(len(path))
                if self.process_image(process, 0, path, c.byref(size)):
                    return path.value.casefold()
            finally:
                self.close_handle(process)
        return pid.value

    def _windows(self, active):
        windows = []

        @self.window_callback
        def visit(hwnd, _):
            style = self.get_style(hwnd, -20)  # GWL_EXSTYLE
            explicit_app = style & 0x40000  # WS_EX_APPWINDOW
            ordinary = not (style & (0x80 | 0x08000000)) and not self.get_window(hwnd, 4)
            if (hwnd == active or explicit_app or ordinary) and self.visible(hwnd) and self.get_title_size(hwnd):
                cloaked = w.DWORD()
                self.get_attribute(hwnd, 14, c.byref(cloaked), c.sizeof(cloaked))
                if not cloaked.value:
                    windows.append(hwnd)
            return True

        self.enum_windows(visit, 0)
        return windows

    @staticmethod
    def _next(order, choices, current, direction):
        # Preserve order between swipes as Windows changes the foreground/Z order.
        order[:] = [item for item in order if item in choices]
        order.extend(item for item in choices if item not in order)
        if not order or (len(order) == 1 and current in order):
            raise OSError("No other open target.")
        if current not in order:
            return order[0 if direction > 0 else -1]
        return order[(order.index(current) + direction) % len(order)]

    def switch(self, direction, *, apps=False):
        active = self.foreground()
        windows = self._windows(active)
        if apps:
            groups = {}
            for hwnd in windows:
                groups.setdefault(self._app_key(hwnd), hwnd)
            app = self._next(self.app_order, groups, self._app_key(active), direction)
            target = groups[app]
        else:
            target = self._next(self.window_order, windows, active, direction)

        if self.is_minimized(target):
            self.show_window(target, 9)  # SW_RESTORE
        if self.activate(target):
            return
        if not self.modifier_down():
            # Microsoft documents Alt as releasing the shell's foreground lock.
            try:
                self.send(self.key(0x12))
                if self.activate(target):
                    return
            finally:
                self.send(self.key(0x12, True))
        raise OSError("Windows did not allow the target window to take focus.")

    def start_brightness(self, step):
        if self.brightness is not None:
            return False
        if step not in (-10, 10):
            raise ValueError("Unexpected brightness step.")
        command = BRIGHTNESS_SCRIPT.replace("STEP", str(step))
        self.brightness = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self.brightness_started = time.monotonic()
        return True

    def poll_brightness(self):
        if self.brightness is None:
            return None
        if self.brightness.poll() is None:
            if time.monotonic() - self.brightness_started < 8:
                return None
            self.close()
            raise OSError("The display brightness request timed out.")
        process, self.brightness = self.brightness, None
        output, error = process.communicate()
        if process.returncode or not output.strip().isdecimal():
            raise OSError("Windows brightness control is unavailable for this display. " + error.strip())
        return int(output.strip())

    def close(self):
        if self.brightness is not None:
            process, self.brightness = self.brightness, None
            if process.poll() is None:
                process.kill()
            process.communicate()
