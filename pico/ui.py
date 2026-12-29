"""Shared drawing primitives for Tempo's compact Mac interface."""
import tkinter as tk
from tkinter import font as tkfont
from math import cos, sin, pi

UI_FONT = 'Helvetica'


def rounded_rectangle(canvas, x, y, width, height, color, radius=5, tag=()):
    """Use explicit corner arcs so Tk's closed spline cannot kink at its seam."""
    radius = max(0, min(radius, width / 2, height / 2))
    points = []
    for cx, cy, start in ((x + width - radius, y + radius, -90),
                          (x + width - radius, y + height - radius, 0),
                          (x + radius, y + height - radius, 90),
                          (x + radius, y + radius, 180)):
        for step in range(9):
            angle = (start + step * 90 / 8) * pi / 180
            points.extend((cx + radius * cos(angle), cy + radius * sin(angle)))
    return canvas.create_polygon(*points, smooth=False, fill=color, outline='', tags=tag)


def blend(foreground, background, amount):
    fg = [int(foreground[i:i + 2], 16) for i in (1, 3, 5)]
    bg = [int(background[i:i + 2], 16) for i in (1, 3, 5)]
    return '#' + ''.join(f'{round(a * amount + b * (1 - amount)):02x}' for a, b in zip(fg, bg))


class Surface(tk.Canvas):
    """A responsive 428px-wide canvas using the home screen's design language."""
    def __init__(self, parent, theme, draw, height=142):
        super().__init__(parent, width=1, height=1, highlightthickness=0, bd=0, bg=theme['bg'])
        self.colors = dict(paper=theme['bg'], ink=theme['fg'], accent=theme['accent'],
                           muted=blend(theme['fg'], theme['bg'], .65),
                           soft=blend(theme['fg'], theme['bg'], .07),
                           line=blend(theme['fg'], theme['bg'], .16))
        self.design_height = height
        self.draw = draw
        self.scale = 1
        self.ox = self.oy = 0
        self.pack(fill='both', expand=True)
        self.bind('<Configure>', self.redraw)

    def redraw(self, _event=None):
        width, height = self.winfo_width(), self.winfo_height()
        if width <= 1 or height <= 1:
            return
        self.scale = min(width / 428, height / self.design_height)
        self.ox = (width - 428 * self.scale) / 2
        self.oy = (height - self.design_height * self.scale) / 2
        self.delete('all')
        self.draw(self)

    def color(self, value):
        return self.colors.get(value, value)

    def font(self, size, family=UI_FONT, weight='normal'):
        return tkfont.Font(self, family=family, size=-max(1, round(size * self.scale)), weight=weight)

    def ellipsis(self, value, size, width, family=UI_FONT, weight='normal'):
        value = ' '.join(str(value).split())
        font = self.font(size, family, weight)
        if font.measure(value) <= width * self.scale:
            return value
        while value and font.measure(value + '…') > width * self.scale:
            value = value[:-1]
        return value.rstrip() + '…'

    def text(self, x, y, value, size=12, color='ink', anchor='w',
             width=None, family=UI_FONT, weight='normal', tag=()):
        if width is not None:
            value = self.ellipsis(value, size, width, family, weight)
        return self.create_text(self.ox + x * self.scale, self.oy + y * self.scale,
            text=value, fill=self.color(color), anchor=anchor,
            font=(family, -max(1, round(size * self.scale)), weight), tags=tag)

    def panel(self, x, y, width, height, color='soft', radius=5, tag=()):
        return rounded_rectangle(self, self.ox + x * self.scale, self.oy + y * self.scale,
                                 width * self.scale, height * self.scale,
                                 self.color(color), radius * self.scale, tag)

    def header(self, title, detail=''):
        self.text(16, 20, title, 15, weight='bold', width=205)
        self.text(412, 20, detail, 8, 'muted', anchor='e', width=180)

    def footer(self, text):
        self.text(16, 135, text, 9, 'muted', width=396)

    def progress(self, x, y, width, fraction, color='accent', track='line', tag=()):
        self.panel(x, y, width, 3, track, radius=1.5, tag=tag)
        fraction = max(0, min(1, fraction))
        if fraction:
            self.panel(x, y, max(3, width * fraction), 3, color, radius=1.5, tag=tag)

    def bind_action(self, tag, callback):
        self.tag_bind(tag, '<Button-1>', lambda _event: callback())
