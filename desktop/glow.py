"""The thin border that shows Starfall has your mouse and keyboard. Your own pointer stays as it is."""
import tkinter as tk
from hud import style


class ControlGlow:
    def __init__(self, root):
        self.root = root
        self.window = tk.Toplevel(root)
        self.window.overrideredirect(True)
        self.window.configure(bg='#010101')
        self.window.attributes('-transparentcolor', '#010101')
        self.window.attributes('-topmost', True)
        self.canvas = tk.Canvas(self.window, bg='#010101', highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)
        self.window.withdraw()

    def show(self):
        w, h = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.window.geometry(f'{w}x{h}+0+0')
        self.canvas.delete('all')
        for inset, color, width in ((1, '#3a2a20', 6), (3, '#a9764f', 2)):  # warm, thin, out of the way
            self.canvas.create_rectangle(inset, inset, w - inset - 1, h - inset - 1, outline=color, width=width)
        self.window.deiconify()
        style(self.window, click_through=True)

    def hide(self):
        self.window.withdraw()

    def close(self):
        self.hide()
