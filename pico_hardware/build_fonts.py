"""Build compact local LCD glyph atlases from the Mac's installed font faces.

Pillow is required only for this build step. Fonts remain local build outputs.
The helper and Pico do not depend on Pillow at runtime.
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
FACES = {
    'Helvetica': '/System/Library/Fonts/Helvetica.ttc',
    'Courier': '/System/Library/Fonts/Courier.ttc',
    'Georgia': '/System/Library/Fonts/Supplemental/Georgia.ttf',
    'Menlo': '/System/Library/Fonts/Menlo.ttc',
}


def atlas(path, size, output, coverage=False):
    font = ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.BASIC)
    ascent, descent = font.getmetrics()
    height = ascent + descent
    advances = [max(1, round(font.getlength(chr(code)))) for code in range(32, 127)]
    cell = max(advances) + 2
    pixels_per_byte = 4 if coverage else 8
    stride = (cell + pixels_per_byte - 1) // pixels_per_byte
    data = bytearray((b'TF02' if coverage else b'TF01') + bytes((size, height, cell, stride)) + bytes(advances))
    for code in range(32, 127):
        image = Image.new('L', (cell, height))
        ImageDraw.Draw(image).text((1, ascent), chr(code), font=font, fill=255, anchor='ls')
        for y in range(height):
            for byte in range(stride):
                value = 0
                for bit in range(pixels_per_byte):
                    x = byte * pixels_per_byte + bit
                    pixel = image.getpixel((x, y)) if x < cell else 0
                    if coverage:
                        value |= min(3, (pixel + 42) // 85) << (6 - bit * 2)
                    elif pixel >= 100:
                        value |= 128 >> bit
                data.append(value)
    output.write_bytes(data)


def build():
    folder = ROOT / 'device' / 'fonts'
    folder.mkdir(exist_ok=True)
    for size in range(8, 33):
        atlas(FACES['Helvetica'], size, folder / ('ui_%d.bin' % size), coverage=True)
    for name, path in FACES.items():
        atlas(path, 42, folder / (name.lower() + '.bin'))
    print('Built', len(list(folder.glob('*.bin'))), 'local font atlases:',
          sum(p.stat().st_size for p in folder.glob('*.bin')), 'bytes')


if __name__ == '__main__':
    build()
