"""Windows actions used by the desktop gestures."""
import ctypes as c
from ctypes import wintypes as w
import os
from queue import Empty, Queue
import subprocess
from threading import Thread
import time

from .media import Input


BRIGHTNESS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
function Set-BrightnessStep([int]$step) {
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
$target = [Math]::Max(0, [Math]::Min(100, $current + $step))
$levels = @($screen.Level | Where-Object {
    ($_ -gt $current -and $step -gt 0) -or ($_ -lt $current -and $step -lt 0)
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
            return "VALUE:$applied"
        }
        Start-Sleep -Milliseconds 80
    }
    throw 'The display did not report a brightness change.'
}
return "LIMIT:$target"
}

while ($null -ne ($line = [Console]::ReadLine())) {
    if ($line -notin @('10', '-10')) { continue }
    try {
        [Console]::WriteLine((Set-BrightnessStep ([int]$line)))
    } catch {
        [Console]::WriteLine('ERROR:' + ($_.Exception.Message -replace '[\r\n]+', ' '))
    }
}
"""


def read_brightness_results(stream, results):
    with stream:
        for line in stream:
            results.put(line.strip())


def bind(dll, name, result, *args):
    function = getattr(dll, name)
    function.restype, function.argtypes = result, args
    return function


class WindowsDesktop:
    SHELL_WINDOWS = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}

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
        self.window_at = bind(user, "WindowFromPoint", w.HWND, w.POINT)
        self.ancestor = bind(user, "GetAncestor", w.HWND, w.HWND, w.UINT)
        self.client_rect = bind(user, "GetClientRect", w.BOOL, w.HWND, c.POINTER(w.RECT))
        self.client_to_screen = bind(user, "ClientToScreen", w.BOOL, w.HWND, c.POINTER(w.POINT))
        self.get_class = bind(user, "GetClassNameW", c.c_int, w.HWND, w.LPWSTR, c.c_int)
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
        self.brightness_results = None
        self.brightness_pending = None
        self.brightness_blocked = None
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

    def scroll_foreground(self, steps):
        """Deliver wheel movement inside the foreground app and preserve cursor position."""
        active = self.foreground()
        if not active or self.modifier_down():
            return False
        rect = w.RECT()
        if not self.client_rect(active, c.byref(rect)):
            return False
        inside = None
        for x, y in ((.50, .55), (.35, .55), (.65, .55), (.50, .70)):
            point = w.POINT(rect.left + int(x * (rect.right - rect.left)),
                            rect.top + int(y * (rect.bottom - rect.top)))
            if self.client_to_screen(active, c.byref(point)):
                hovered = self.window_at(point)
                if hovered and (hovered == active or self.ancestor(hovered, 2) == active):
                    inside = point
                    break
        cursor = w.POINT()
        if inside is None or not self.get_cursor(c.byref(cursor)) or self.foreground() != active:
            return False
        wheel = Input()
        wheel.data.mouse.flags = 0x0800  # MOUSEEVENTF_WHEEL
        wheel.data.mouse.data = c.c_uint32(steps * 120).value
        if cursor.x == inside.x and cursor.y == inside.y:
            self.send(wheel)
            return True
        # Native Chromium wheel handling requires real input. Batch aim, scroll
        # and restore so Windows won't interleave physical input between them.
        origin_x, origin_y, width, height = (self.screen_metric(index) for index in (76, 77, 78, 79))
        if width <= 0 or height <= 0:
            return False

        def move(point):
            event = Input()
            event.data.mouse.flags = 0xE001  # ABSOLUTE | VIRTUALDESK | MOVE_NOCOALESCE | MOVE
            event.data.mouse.x = int((point.x - origin_x + .5) * 65536 / width)
            event.data.mouse.y = int((point.y - origin_y + .5) * 65536 / height)
            return event

        if self.foreground() != active:
            return False
        try:
            self.send(move(inside), wheel, move(cursor))
        except OSError:
            self.set_cursor(cursor.x, cursor.y)
            raise
        return True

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
        deadline = time.monotonic() + .15
        while not self.is_minimized(hwnd):
            if time.monotonic() >= deadline:
                raise OSError("Windows did not confirm that the window was minimized.")
            time.sleep(.01)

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
                name = c.create_unicode_buffer(128)
                self.get_class(hwnd, name, len(name))
                if name.value in self.SHELL_WINDOWS:
                    return True
                pid = w.DWORD()
                self.get_window_process(hwnd, c.byref(pid))
                if pid.value == os.getpid() and hwnd != active:
                    return True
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

        self._activate_target(target)

    def _wait_for_foreground(self, target, seconds):
        deadline = time.monotonic() + seconds
        while True:
            if self.foreground() == target:
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(.01)

    def _activate_target(self, target):
        if self.is_minimized(target):
            self.show_window(target, 9)  # SW_RESTORE
        # Activation and restore may complete asynchronously across processes.
        if self.activate(target) and self._wait_for_foreground(target, .09):
            return
        if not self.modifier_down():
            # Microsoft documents Alt as releasing the shell's foreground lock.
            self.send(self.key(0x12))
            try:
                deadline = time.monotonic() + .06
                while not self.key_state(0x12) & 0x8000 and time.monotonic() < deadline:
                    time.sleep(.01)
                self.activate(target)
            finally:
                self.send(self.key(0x12, True))
            if self._wait_for_foreground(target, .12):
                return
        raise OSError("Windows did not allow the target window to take focus.")

    def start_brightness(self, step):
        if step not in (-10, 10):
            raise ValueError("Unexpected brightness step.")
        if self.brightness_pending is not None or self.brightness_blocked == step:
            return False
        if self.brightness is None:
            self.brightness = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", BRIGHTNESS_SCRIPT],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            self.brightness_results = Queue()
            Thread(target=read_brightness_results, args=(self.brightness.stdout, self.brightness_results),
                   daemon=True).start()
        try:
            self.brightness.stdin.write(f"{step}\n")
            self.brightness.stdin.flush()
        except OSError:
            self.close()
            self.brightness_blocked = step
            raise OSError("The Windows brightness worker stopped responding.") from None
        self.brightness_pending = step
        self.brightness_started = time.monotonic()
        return True

    def poll_brightness(self):
        if self.brightness_pending is None:
            return None
        step = self.brightness_pending
        try:
            result = self.brightness_results.get_nowait()
        except Empty:
            if self.brightness.poll() is None and time.monotonic() - self.brightness_started < 8:
                return None
            self.close()
            self.brightness_blocked = step
            raise OSError("The display brightness request timed out.")
        self.brightness_pending = None
        status, _, value = result.partition(":")
        if status not in ("VALUE", "LIMIT") or not value.isdecimal():
            self.close()
            self.brightness_blocked = step
            raise OSError("Windows brightness control is unavailable for this display. " + (value or result))
        if status == "LIMIT":
            self.brightness_blocked = step
        return int(value)

    def stop_brightness(self):
        """Cancel an outstanding step and unblock a future hold at a limit."""
        if self.brightness_pending is not None:
            self.close()
        self.brightness_blocked = None

    def close(self):
        self.brightness_pending = self.brightness_blocked = None
        self.brightness_results = None
        if self.brightness is not None:
            process, self.brightness = self.brightness, None
            if process.poll() is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
            process.stdin.close()
