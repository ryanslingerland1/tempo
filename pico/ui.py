"""Shared drawing primitives for Tempo's compact Mac interface."""
import tkinter as tk
from tkinter import font as tkfont
from math import cos, sin, pi

UI_FONT = 'Helvetica'


class ScrollingLabel(tk.Canvas):
    """Clip long book names to their row and reveal them after a short dwell."""
    DWELL_MS = 1000
    FRAME_MS = 35
    END_PAUSE_MS = 1200

    def __init__(self, parent, value, width, height, font, foreground, background,
                 selected=False, scale=1, on_click=None):
        super().__init__(parent, width=width, height=height, highlightthickness=0,
                         bd=0, bg=background, takefocus=False, xscrollincrement=1)
        self.full_text = ' '.join(str(value).split())
        measure = tkfont.Font(self, font=font)
        self.total_width = measure.measure(self.full_text) + 4
        self.viewport_width = width
        self.offset = 0
        self.direction = 1
        self.step = 40 * scale * self.FRAME_MS / 1000
        self.selected = selected
        self.hovered = False
        self.job = None
        self.started = False
        self.disposed = False
        short = self.full_text
        while short and measure.measure(short + '…') > width - 4:
            short = short[:-1]
        self.short_text = short.rstrip() + '…'
        self.label = self.create_text(2, height / 2, text=self.short_text,
                                      anchor='w', font=font, fill=foreground)
        self.configure(scrollregion=(0, 0, max(width, self.total_width), height))
        self.bind('<Enter>', lambda _event: self.set_hovered(True))
        self.bind('<Leave>', lambda _event: self.set_hovered(False))
        if on_click:
            self.bind('<Button-1>', lambda _event: on_click())
        self._reconcile()

    def _cancel(self):
        if self.job is not None:
            self.after_cancel(self.job)
            self.job = None

    def set_hovered(self, hovered):
        self.hovered = hovered
        self._reconcile()

    def _reconcile(self):
        if self.disposed:
            return
        if self.selected or self.hovered:
            if self.job is None and not self.started:
                self.job = self.after(self.DWELL_MS, self._begin)
        else:
            self._cancel()
            self.started = False
            self.offset = 0
            self.direction = 1
            self.itemconfigure(self.label, text=self.short_text)
            self.xview_moveto(0)

    def _begin(self):
        self.job = None
        if self.disposed or not (self.selected or self.hovered):
            return
        self.started = True
        self.itemconfigure(self.label, text=self.full_text)
        self.job = self.after(self.FRAME_MS, self._advance)

    def _advance(self):
        self.job = None
        if self.disposed or not (self.selected or self.hovered):
            return
        end = max(0, self.total_width - self.viewport_width)
        self.offset = max(0, min(end, self.offset + self.direction * self.step))
        self.xview_moveto(self.offset / self.total_width)
        at_end = self.offset >= end if self.direction > 0 else self.offset <= 0
        if at_end:
            self.direction *= -1
        self.job = self.after(self.END_PAUSE_MS if at_end else self.FRAME_MS, self._advance)

    def destroy(self):
        self.disposed = True
        self._cancel()
        super().destroy()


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
    def __init__(self, parent, theme, draw, height=142, text_scale=1):
        super().__init__(parent, width=1, height=1, highlightthickness=0, bd=0, bg=theme['bg'])
        self.colors = dict(paper=theme['bg'], ink=theme['fg'], accent=theme['accent'],
                           muted=blend(theme['fg'], theme['bg'], .65),
                           soft=blend(theme['fg'], theme['bg'], .07),
                           line=blend(theme['fg'], theme['bg'], .16))
        self.design_height = height
        self.text_scale = text_scale
        self.draw = draw
        self.scale = 1
        self.ox = self.oy = 0
        self.scrolling_labels = []
        self.pack(fill='both', expand=True)
        self.bind('<Configure>', self.redraw)

    def redraw(self, _event=None):
        width, height = self.winfo_width(), self.winfo_height()
        if width <= 1 or height <= 1:
            return
        self.scale = min(width / 428, height / self.design_height)
        self.ox = (width - 428 * self.scale) / 2
        self.oy = (height - self.design_height * self.scale) / 2
        for label in self.scrolling_labels:
            label.destroy()
        self.scrolling_labels.clear()
        self.delete('all')
        self.draw(self)

    def color(self, value):
        return self.colors.get(value, value)

    def font(self, size, family=UI_FONT, weight='normal'):
        return tkfont.Font(self, family=family, size=-max(1, round(size * self.scale * self.text_scale)), weight=weight)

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
            font=(family, -max(1, round(size * self.scale * self.text_scale)), weight), tags=tag)

    def panel(self, x, y, width, height, color='soft', radius=5, tag=()):
        return rounded_rectangle(self, self.ox + x * self.scale, self.oy + y * self.scale,
                                 width * self.scale, height * self.scale,
                                 self.color(color), radius * self.scale, tag)

    def scrolling_text(self, x, y, value, width, selected=False, tag=(), on_click=None):
        value = ' '.join(str(value).split())
        foreground, background = ('paper', 'ink') if selected else ('ink', 'paper')
        if self.font(12).measure(value) <= (width - 4) * self.scale:
            self.text(x, y, value, 12, foreground, tag=tag)
            return
        height = round(min(22 * self.scale, max(20 * self.scale, self.font(12).metrics('linespace') + 2 * self.scale)))
        label = ScrollingLabel(self, value, round(width * self.scale),
            height, (UI_FONT, -max(1, round(12 * self.scale * self.text_scale))),
            self.color(foreground), self.color(background), selected, self.scale, on_click)
        self.scrolling_labels.append(label)
        self.create_window(self.ox + x * self.scale, self.oy + y * self.scale,
                           window=label, anchor='w', width=round(width * self.scale),
                           height=height, tags=tag)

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
