#dev/creator=tubakhxn
import cv2

class CvWindow:
    def __init__(self, title, w, h):
        self.title = title
        cv2.namedWindow(title, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(title, w, h)
        self._closed = False

    def show(self, img):
        cv2.imshow(self.title, img)
        k = cv2.waitKey(1) & 0xFF
        try:
            if cv2.getWindowProperty(self.title, cv2.WND_PROP_VISIBLE) < 1:
                self._closed = True
        except cv2.error:
            pass
        return -1 if k == 255 else k, self._closed

    def close(self):
        cv2.destroyAllWindows()

class TkWindow:
    def __init__(self, title, w, h):
        import tkinter as tk
        self.tk = tk
        self.root = tk.Tk()
        self.root.title(title)
        self.lbl = tk.Label(self.root, bd=0)
        self.lbl.pack()
        self.key = -1
        self._closed = False
        self.root.bind("<Key>", self._on_key)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _on_key(self, e):
        if e.keysym == "Escape":
            self.key = 27
        elif e.char:
            self.key = ord(e.char.lower())

    def _on_close(self):
        self._closed = True

    def show(self, img):
        ok, buf = cv2.imencode(".ppm", img[..., ::-1])
        if ok:
            ph = self.tk.PhotoImage(data=buf.tobytes())
            self.lbl.configure(image=ph)
            self.lbl.image = ph
        self.root.update()
        k, self.key = self.key, -1
        return k, self._closed

    def close(self):
        try:
            self.root.destroy()
        except Exception:
            pass

def open_window(title, w, h):
    try:
        win = CvWindow(title, w, h)
        win.show(__import__("numpy").zeros((h, w, 3), "uint8"))
        return win
    except cv2.error:
        return TkWindow(title, w, h)
