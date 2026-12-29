"""NV3007 LCD driver, using the pinout/init from the working screen test."""
from machine import Pin, SPI
import time
import framebuf
import micropython
import gc

WIDTH = 428
HEIGHT = 142
Y_OFFSET = 12
STRIP_HEIGHT = 64
WHITE = 0xFFFF
BLACK = 0
RED = 0x00F8  # RGB565 red, byte-swapped for direct SPI writes.
ROTATE_180 = True


@micropython.viper
def pack_pixels(source, target, x: int, width: int, height: int, rotate: int):
    """Pack a dirty rectangle for one SPI write, including optional rotation."""
    src = ptr16(source)
    dst = ptr16(target)
    output = 0
    step = 1
    if rotate:
        step = -1
    for row in range(height):
        if rotate:
            source_index = (height - 1 - row) * 428 + x + width - 1
        else:
            source_index = row * 428 + x
        for column in range(width):
            dst[output] = src[source_index]
            output += 1
            source_index += step


@micropython.viper
def reverse_pixels(buf, count: int):
    pixels = ptr16(buf)
    left = 0
    right = count - 1
    while left < right:
        value = int(pixels[left])
        pixels[left] = pixels[right]
        pixels[right] = value
        left += 1
        right -= 1


@micropython.viper
def bitmap_glyph(buf, atlas, offset: int, cell: int, height: int, stride: int,
                 x: int, y: int, size: int, base: int, ink: int, left: int, right: int):
    pixels = ptr16(buf)
    masks = ptr8(atlas)
    dh = (height * size + base - 1) // base
    dw = (cell * size + base - 1) // base
    for dy in range(dh):
        py = y + dy
        if py >= 0 and py < 64:
            sy = dy * base // size
            for dx in range(dw):
                px = x + dx
                if px >= left and px < right and px >= 0 and px < 428:
                    sx = dx * base // size
                    if int(masks[offset + sy * stride + (sx >> 3)]) & (128 >> (sx & 7)):
                        pixels[py * 428 + px] = ink


@micropython.viper
def coverage_glyph(buf, atlas, offset: int, cell: int, height: int, stride: int,
                   x: int, y: int, size: int, base: int, ink: int, left: int, right: int):
    """Four-level antialiasing, blended onto the actual panel/background pixel."""
    pixels = ptr16(buf)
    masks = ptr8(atlas)
    fg = ((ink & 255) << 8) | ((ink >> 8) & 255)
    dh = (height * size + base - 1) // base
    dw = (cell * size + base - 1) // base
    for dy in range(dh):
        py = y + dy
        if py >= 0 and py < 64:
            sy = dy * base // size
            for dx in range(dw):
                px = x + dx
                if px >= left and px < right and px >= 0 and px < 428:
                    sx = dx * base // size
                    alpha = (int(masks[offset + sy * stride + (sx >> 2)]) >> (6 - (sx & 3) * 2)) & 3
                    if alpha == 3:
                        pixels[py * 428 + px] = ink
                    elif alpha:
                        old = int(pixels[py * 428 + px])
                        bg = ((old & 255) << 8) | ((old >> 8) & 255)
                        red = (((fg >> 11) & 31) * alpha + ((bg >> 11) & 31) * (3-alpha) + 1) // 3
                        green = (((fg >> 5) & 63) * alpha + ((bg >> 5) & 63) * (3-alpha) + 1) // 3
                        blue = ((fg & 31) * alpha + (bg & 31) * (3-alpha) + 1) // 3
                        value = (red << 11) | (green << 5) | blue
                        pixels[py * 428 + px] = ((value & 255) << 8) | (value >> 8)


def rgb565(value):
    r, g, b = int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16)
    color = ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
    return ((color & 255) << 8) | (color >> 8)


def blend(fg, bg, amount):
    return '#' + ''.join('%02x' % round(int(fg[i:i+2], 16) * amount + int(bg[i:i+2], 16) * (1-amount))
                         for i in (1, 3, 5))


class Font:
    def __init__(self, path, workspace=None):
        with open(path, 'rb') as file:
            header = file.read(103)
            if header[:4] not in (b'TF01', b'TF02') or len(header) != 103:
                raise ValueError('Invalid LCD font')
            self.coverage = header[:4] == b'TF02'
            self.base, self.height, self.cell, self.stride = header[4:8]
            self.glyph_bytes = self.height * self.stride
            length = 103 + 95 * self.glyph_bytes
            if workspace is not None:
                if length > len(workspace):
                    raise ValueError('LCD font exceeds reserved workspace')
                self.raw = memoryview(workspace)[:length]
            else:
                self.raw = bytearray(length)
            self.raw[:103] = header
            view = memoryview(self.raw)[103:]
            offset = 0
            while offset < len(view):
                count = file.readinto(view[offset:])
                if not count:
                    raise ValueError('Truncated LCD font')
                offset += count

    def advance(self, char, size):
        code = ord(char)
        code = code if 32 <= code < 127 else 63
        return max(1, (self.raw[8 + code - 32] * size + self.base // 2) // self.base)

    def width(self, text, size):
        return sum(self.advance(char, size) for char in text)

    def line_height(self, size):
        return (self.height * size + self.base - 1) // self.base


def init():
    global CS, DC, RST, spi

    # -------------------------
    # PINS
    # -------------------------
    CS  = Pin(17, Pin.OUT, value=1)
    DC  = Pin(20, Pin.OUT, value=1)
    RST = Pin(21, Pin.OUT, value=1)

    spi = SPI(
        0,
        baudrate=50_000_000,
        polarity=0,
        phase=0,
        sck=Pin(18),
        mosi=Pin(19)
    )

    # -------------------------
    # HARDWARE RESET
    # -------------------------
    RST.value(1)
    time.sleep_ms(100)

    RST.value(0)
    time.sleep_ms(100)

    RST.value(1)
    time.sleep_ms(150)


    # -------------------------
    # NV3007 2.79" INIT
    # -------------------------

    commands = [
        (0xFF, b'\xA5'),
        (0x9A, b'\x08'),
        (0x9B, b'\x08'),
        (0x9C, b'\xB0'),
        (0x9D, b'\x16'),
        (0x9E, b'\xC4'),

        (0x8F, b'\x55\x04'),
        (0x84, b'\x90'),
        (0x83, b'\x7B'),
        (0x85, b'\x33'),

        (0x60, b'\x00'),
        (0x70, b'\x00'),
        (0x61, b'\x02'),
        (0x71, b'\x02'),
        (0x62, b'\x04'),
        (0x72, b'\x04'),

        (0x6C, b'\x29'),
        (0x7C, b'\x29'),
        (0x6D, b'\x31'),
        (0x7D, b'\x31'),
        (0x6E, b'\x0F'),
        (0x7E, b'\x0F'),

        (0x66, b'\x21'),
        (0x76, b'\x21'),
        (0x68, b'\x3A'),
        (0x78, b'\x3A'),

        (0x63, b'\x07'),
        (0x73, b'\x07'),
        (0x64, b'\x05'),
        (0x74, b'\x05'),
        (0x65, b'\x02'),
        (0x75, b'\x02'),

        (0x67, b'\x23'),
        (0x77, b'\x23'),
        (0x69, b'\x08'),
        (0x79, b'\x08'),
        (0x6A, b'\x13'),
        (0x7A, b'\x13'),
        (0x6B, b'\x13'),
        (0x7B, b'\x13'),

        (0x6F, b'\x00'),
        (0x7F, b'\x00'),

        (0x50, b'\x00'),
        (0x52, b'\xD6'),
        (0x53, b'\x08'),
        (0x54, b'\x08'),
        (0x55, b'\x1E'),
        (0x56, b'\x1C'),

        (0xA0, b'\x2B\x24\x00'),
        (0xA1, b'\x87'),
        (0xA2, b'\x86'),

        (0xA5, b'\x00'),
        (0xA6, b'\x00'),
        (0xA7, b'\x00'),

        (0xA8, b'\x36'),
        (0xA9, b'\x7E'),
        (0xAA, b'\x7E'),

        (0xB9, b'\x85'),
        (0xBA, b'\x84'),
        (0xBB, b'\x83'),
        (0xBC, b'\x82'),
        (0xBD, b'\x81'),
        (0xBE, b'\x80'),

        (0xBF, b'\x01'),
        (0xC0, b'\x02'),
        (0xC1, b'\x00'),
        (0xC2, b'\x00'),
        (0xC3, b'\x00'),

        (0xC4, b'\x33'),
        (0xC5, b'\x7E'),
        (0xC6, b'\x7E'),

        (0xC8, b'\x33\x33'),

        (0xC9, b'\x68'),
        (0xCA, b'\x69'),
        (0xCB, b'\x6A'),
        (0xCC, b'\x6B'),

        (0xCD, b'\x33\x33'),

        (0xCE, b'\x6C'),
        (0xCF, b'\x6D'),
        (0xD0, b'\x6E'),
        (0xD1, b'\x6F'),

        (0xAB, b'\x03\x67'),
        (0xAC, b'\x03\x6B'),
        (0xAD, b'\x03\x68'),
        (0xAE, b'\x03\x6C'),

        (0xB3, b'\x00'),
        (0xB4, b'\x00'),
        (0xB5, b'\x00'),

        (0xB6, b'\x32'),
        (0xB7, b'\x7E'),
        (0xB8, b'\x7E'),

        (0xE0, b'\x00'),
        (0xE1, b'\x03\x0F'),
        (0xE2, b'\x04'),
        (0xE3, b'\x01'),
        (0xE4, b'\x0E'),
        (0xE5, b'\x01'),
        (0xE6, b'\x19'),
        (0xE7, b'\x10'),
        (0xE8, b'\x10'),

        (0xEA, b'\x12'),
        (0xEB, b'\xD0'),
        (0xEC, b'\x04'),
        (0xED, b'\x07'),
        (0xEE, b'\x07'),
        (0xEF, b'\x09'),

        (0xF0, b'\xD0'),
        (0xF1, b'\x0E'),
        (0xF9, b'\x17'),

        (0xF2, b'\x2C\x1B\x0B\x20'),

        (0xE9, b'\x29'),

        (0x35, b'\x00'),
        (0x44, b'\x00\x10'),
        (0x46, b'\x10'),

        (0xFF, b'\x00'),
    ]

    print("Sending initialization...")

    for c, d in commands:
        cmd(c, d)

    # RGB565
    cmd(0x3A, b'\x05')

    # Sleep out
    cmd(0x11)
    time.sleep_ms(200)

    # Display ON
    cmd(0x29)
    time.sleep_ms(100)

    # Inversion ON


    print("Initialization complete")
    # Rotate display 90 degrees into landscape
    cmd(0x36, b'\x60')



# Send a display command and optional data.
def cmd(c, data=b''):
    CS.value(0)
    DC.value(0)
    spi.write(bytes([c]))
    if data:
        DC.value(1)
        spi.write(data)
    CS.value(1)


class Display:
    def __init__(self):
        init()
        self.buf = bytearray(WIDTH * STRIP_HEIGHT * 2)
        self.tx = self.buf  # All callers redraw before sending; pack in place.
        self.reading_font_workspace = bytearray(30000)
        # Exact-size UI glyphs live in a fixed arena. Cache eviction reuses this
        # allocation instead of fragmenting the Pico heap with variable fonts.
        self.ui_workspace = bytearray(48000)
        self.ui_fonts = {}
        self.ui_used = 0
        self.fb = framebuf.FrameBuffer(self.buf, WIDTH, STRIP_HEIGHT, framebuf.RGB565)
        self.fonts = {}
        self.font_keys = []
        self.origin_y = 0
        self.colors = None
        self.theme({'bg': '#f7f4ed', 'fg': '#202020', 'accent': '#c02a2a'})

    def font(self, size=12, face='Helvetica', reading=False):
        if not reading:
            native = max(8, min(32, round(size)))
            if native not in self.ui_fonts:
                path = 'fonts/ui_%d.bin' % native
                with open(path, 'rb') as file:
                    header = file.read(8)
                length = 103 + 95 * header[5] * header[7]
                if self.ui_used + length > len(self.ui_workspace):
                    self.ui_fonts.clear()
                    self.ui_used = 0
                    gc.collect()
                view = memoryview(self.ui_workspace)[self.ui_used:self.ui_used+length]
                self.ui_fonts[native] = Font(path, view)
                self.ui_used += length
            return self.ui_fonts[native]
        name = face.lower()
        if name not in self.fonts:
            # Evict before loading a new face to keep peak heap use bounded.
            if reading:
                for old in list(self.font_keys):
                    if not old.startswith('ui_'):
                        del self.fonts[old]
                        self.font_keys.remove(old)
            while len(self.font_keys) >= 8:
                del self.fonts[self.font_keys.pop(0)]
            gc.collect()
            self.fonts[name] = Font('fonts/' + name + '.bin', self.reading_font_workspace if reading else None)
            self.font_keys.append(name)
        return self.fonts[name]

    def send(self, y, height, x=0, width=WIDTH):
        # Forward compaction is overlap-safe; reverse only after compaction.
        pack_pixels(self.buf, self.buf, x, width, height, 0)
        if ROTATE_180:
            reverse_pixels(self.buf, width * height)
        if ROTATE_180:
            y, x = HEIGHT - y - height, WIDTH - x - width
        x1, y0 = x + width - 1, y + Y_OFFSET
        y1 = y0 + height - 1
        cmd(0x2A, bytes([x >> 8, x & 255, x1 >> 8, x1 & 255]))
        cmd(0x2B, bytes([y0 >> 8, y0 & 255, y1 >> 8, y1 & 255]))
        CS.value(0)
        DC.value(0)
        spi.write(b'\x2C')
        DC.value(1)
        spi.write(memoryview(self.tx)[:width * height * 2])
        CS.value(1)

    def drop_fonts(self):
        self.fonts.clear()
        self.font_keys=[]
        self.ui_fonts.clear()
        self.ui_used = 0
        gc.collect()

    def theme(self, value=False):
        if isinstance(value, bool):
            value = {'bg': '#000000' if value else '#f7f4ed',
                     'fg': '#ffffff' if value else '#202020', 'accent': '#d62f2f'}
        colors = (value['bg'], value['fg'], value['accent'])
        if colors != self.colors:
            self.colors = colors
            self.bg, self.fg, self.accent = [rgb565(c) for c in colors]
            self.soft = rgb565(blend(colors[1], colors[0], .07))
            self.muted = rgb565(blend(colors[1], colors[0], .65))
            self.track = rgb565(blend(colors[1], colors[0], .2))
            self.clear()

    def clear(self):
        self.word_bounds = None
        self.last_status = None
        self.last_status_at = time.ticks_ms()
        self.last_title = None
        self.fb.fill(self.bg)
        for y in range(0, HEIGHT, STRIP_HEIGHT):
            self.send(y, min(STRIP_HEIGHT, HEIGHT - y))
        self.origin_y = 0

    def panel(self, x, y, width, height, color=None, radius=4):
        color = self.soft if color is None else color
        y -= self.origin_y
        radius = max(0, min(radius, width // 2, height // 2))
        self.fb.fill_rect(int(x + radius), int(y), int(width - radius*2), int(height), color)
        self.fb.fill_rect(int(x), int(y + radius), int(width), int(height - radius*2), color)
        if radius:
            for cx, cy in ((x+radius,y+radius), (x+width-radius-1,y+radius),
                           (x+radius,y+height-radius-1), (x+width-radius-1,y+height-radius-1)):
                self.fb.ellipse(int(cx), int(cy), int(radius), int(radius), color, True)

    def measure(self, text, size=12, face='Helvetica', reading=False):
        return self.font(size, face, reading).width(text, size)

    def ellipsis(self, value, size, width, face='Helvetica', reading=False):
        value = str(value).replace('\n', ' ')
        font = self.font(size, face, reading)
        if font.width(value, size) <= width:
            return value
        lo, hi = 0, len(value)
        while lo < hi:
            middle = (lo + hi + 1) // 2
            if font.width(value[:middle] + '...', size) <= width:
                lo = middle
            else:
                hi = middle - 1
        return value[:lo].rstrip() + '...'

    def text(self, x, y, value, size=12, color=None, anchor='w', width=None,
             face='Helvetica', reading=False, clip=None):
        size = max(1, round(size))
        font = self.font(size, face, reading)
        value = str(value)
        if width is not None:
            value = self.ellipsis(value, size, width, face, reading)
        actual_width, height = font.width(value, size), font.line_height(size)
        if anchor in ('center', 'n'):
            x -= actual_width // 2
        elif anchor == 'e':
            x -= actual_width
        if anchor not in ('nw', 'n'):
            y -= height // 2
        if y + height <= self.origin_y or y >= self.origin_y + STRIP_HEIGHT:
            return
        ink = self.fg if color is None else color
        left, right = clip if clip else (0, WIDTH)
        for char in value:
            code = ord(char)
            code = code if 32 <= code < 127 else 63
            offset = 103 + (code - 32) * font.glyph_bytes
            glyph_width = (font.cell * size + font.base - 1) // font.base
            if x < right and x + glyph_width > left:
                draw_glyph = coverage_glyph if font.coverage else bitmap_glyph
                draw_glyph(self.buf, font.raw, offset, font.cell, font.height, font.stride,
                             int(x), int(y - self.origin_y), size, font.base, ink, int(left), int(right))
            x += font.advance(char, size)

    def progress(self, x, y, width, fraction, color=None, track=None):
        self.panel(x, y, width, 3, self.track if track is None else track, 1)
        if fraction:
            self.panel(x, y, max(3, int(width * max(0, min(1, fraction)))), 3,
                       self.accent if color is None else color, 1)

    def page(self, draw):
        self.word_bounds = None
        self.last_title = self.last_status = None
        for y in range(0, HEIGHT, STRIP_HEIGHT):
            self.origin_y = y
            self.fb.fill(self.bg)
            draw(self)
            self.send(y, min(STRIP_HEIGHT, HEIGHT-y))
        self.origin_y = 0

    def region(self, draw, x, y, width, height):
        for top in range(y, y+height, STRIP_HEIGHT):
            self.origin_y = top
            self.fb.fill(self.bg)
            draw(self)
            self.send(top, min(STRIP_HEIGHT, y+height-top), x, width)
        self.origin_y = 0

    def line(self, text, y, selected=False):
        self.origin_y = y
        self.fb.fill(self.bg)
        if selected:
            self.fb.fill_rect(0, 0, WIDTH, 16, self.fg)
        self.text(8, y+8, text, 9, self.bg if selected else self.muted, width=412)
        self.send(y, 16)
        self.origin_y = 0

    def menu(self, title, rows, selected, footer=''):
        def draw(display):
            display.text(16, 20, title, 15, width=396)
            first = max(0, min(selected-1, len(rows)-4))
            for i, label in enumerate(rows[first:first+4]):
                active = first+i == selected
                y = 34+i*23
                display.panel(12,y,404,22,display.fg if active else display.bg)
                display.text(24,y+11,label,12,display.bg if active else display.fg,width=380)
        self.page(draw)

    def glyph_text(self, value, x, y, scale=1, color=None, pivot=-1):
        self.text(x, y+self.origin_y, value, 8*scale, color, anchor='nw')

    def word(self, word, status, orp=True, context='', size=26, face='Helvetica', title='', around=None):
        font = self.font(size, face, True)
        letters = [i for i, char in enumerate(word) if char.isalpha()]
        n = len(letters)
        p = 0 if n <= 1 else 1 if n <= 5 else 2 if n <= 9 else 3 if n <= 13 else 4
        pivot = letters[p] if letters else 0
        while size > 1:
            before = font.width(word[:pivot], size)
            middle = font.advance(word[pivot], size)
            after = font.width(word[pivot+1:], size)
            if (max(before+middle//2, after+middle//2) if orp else font.width(word,size)//2) <= 196:
                break
            size -= 1
        before = font.width(word[:pivot],size)
        middle = font.advance(word[pivot],size)
        height = font.line_height(size)
        x = 214-before-middle//2 if orp else (WIDTH-font.width(word,size))//2
        top = max(24, 63-height//2-2)
        bottom = min(116, top+height+4)
        left = max(0, x-2)
        right = min(WIDTH, x+font.width(word,size)+3)
        if context or around:
            left, right = 0, WIDTH
        bounds = (left, top, right, bottom)
        if self.word_bounds is not None:
            left, top = min(left,self.word_bounds[0]), min(top,self.word_bounds[1])
            right, bottom = max(right,self.word_bounds[2]), max(bottom,self.word_bounds[3])
        self.origin_y = top
        self.fb.fill(self.bg)
        if context:
            self.text(214,63,context, min(14,size),self.muted,'center',width=412,face=face,reading=True)
            self.panel(x-2,top,font.width(word,size)+4,bottom-top,self.bg,0)
        if around and not orp:
            small = min(round(size*14/26),size)
            lword, rword = around
            lx, rx = x-18, x+font.width(word,size)+18
            if lx-font.width(lword,small) >= 16 and rx+font.width(rword,small) <= 412:
                self.text(lx,63,lword,small,self.muted,'e',face=face,reading=True)
                self.text(rx,63,rword,small,self.muted,face=face,reading=True)
        if orp:
            self.text(x,63,word[:pivot],size,face=face,reading=True)
            self.text(x+before,63,word[pivot],size,self.accent,face=face,reading=True)
            self.text(x+before+middle,63,word[pivot+1:],size,face=face,reading=True)
        else:
            self.text(x,63,word,size,face=face,reading=True)
        self.send(top,bottom-top,left,right-left)
        self.origin_y = 0
        self.word_bounds = bounds
        if title != self.last_title:
            self.line(title,0)
            self.last_title = title
        now = time.ticks_ms()
        mode = status.split('|')[0:2]
        previous = self.last_status.split('|')[0:2] if self.last_status else None
        if status != self.last_status and (mode != previous or time.ticks_diff(now,self.last_status_at)>=250):
            self.line(status,126)
            self.last_status, self.last_status_at = status, now
