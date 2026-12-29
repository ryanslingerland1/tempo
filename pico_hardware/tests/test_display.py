"""Native glyph packing/clipping tests with the Viper functions run in Python."""
import ast
from pathlib import Path
import types
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]


def load_display():
    tree=ast.parse((ROOT/'device/lcd.py').read_text()); body=[]
    for node in tree.body:
        if isinstance(node,(ast.FunctionDef,ast.ClassDef,ast.Assign)):
            if isinstance(node,ast.FunctionDef): node.decorator_list=[]
            body.append(node)
    scope={'ptr8':memoryview,'ptr16':lambda b:memoryview(b).cast('H'),'gc':types.SimpleNamespace(collect=lambda:None),
           'time':types.SimpleNamespace(ticks_ms=lambda:1000,ticks_diff=lambda a,b:a-b)}
    exec(compile(ast.Module(body=body,type_ignores=[]),'lcd.py','exec'),scope)
    return scope


class DisplayTests(unittest.TestCase):
    def test_native_menu_fonts_reuse_fixed_arena(self):
        scope=load_display()
        display=scope['Display'].__new__(scope['Display'])
        display.ui_workspace=bytearray(48000); display.ui_fonts={}; display.ui_used=0
        original=open
        def local_open(path,*args):
            return original(ROOT/'device'/path,*args)
        with patch('builtins.open',local_open):
            for size in list(range(8,33))*2:
                font=display.font(size)
                self.assertEqual(font.base,size)
                self.assertTrue(font.coverage)
                self.assertIs(font.raw.obj,display.ui_workspace)
                self.assertIs(display.font(size),font)

    def test_coverage_blends_on_existing_background(self):
        scope=load_display(); buf=bytearray(428*64*2)
        scope['coverage_glyph'](buf,bytearray([0b00011011]),0,4,1,1,10,4,8,8,0xFFFF,0,428)
        pixels=memoryview(buf).cast('H')
        colors=list(pixels[4*428+10:4*428+14])
        self.assertEqual(colors[0],0); self.assertEqual(colors[-1],0xFFFF)
        self.assertEqual(len(set(colors)),4)
        # Covering a gray pixel blends with that gray rather than a fixed cream.
        scope['coverage_glyph'](buf,bytearray([0b00011011]),0,4,1,1,10,4,8,8,0xFFFF,0,428)
        self.assertNotEqual(pixels[4*428+11],colors[1])

    def test_dirty_rectangle_and_rotation_preserve_source(self):
        scope=load_display(); source=bytearray(428*64*2); pixels=memoryview(source).cast('H')
        for i in range(len(pixels)): pixels[i]=i
        output=bytearray(12)
        scope['pack_pixels'](source,output,10,3,2,0)
        self.assertEqual(list(memoryview(output).cast('H')),[10,11,12,438,439,440])
        scope['pack_pixels'](source,output,10,3,2,1)
        self.assertEqual(list(memoryview(output).cast('H')),[440,439,438,12,11,10])
        self.assertEqual(pixels[10],10)

    def test_in_place_compact_then_reverse(self):
        scope=load_display()
        source=bytearray(428*64*2)
        pixels=memoryview(source).cast('H')
        for i in range(len(pixels)): pixels[i]=i
        expected=[440,439,438,12,11,10]
        scope['pack_pixels'](source,source,10,3,2,0)
        scope['reverse_pixels'](source,6)
        self.assertEqual(list(pixels[:6]),expected)

    def test_bitmap_scaling_and_clipping(self):
        scope=load_display(); atlas=bytearray([0b10000001,0b00011000])
        for size in (8,16,24):
            for x,y in ((10,4),(-3,-2),(424,61)):
                buf=bytearray(428*64*2)
                scope['bitmap_glyph'](buf,atlas,0,8,2,1,x,y,size,8,0x00F8,0,428)
                pixels=memoryview(buf).cast('H'); expected=set()
                factor=size//8
                for gx,gy in ((0,0),(7,0),(3,1),(4,1)):
                    for sy in range(factor):
                        for sx in range(factor):
                            px,py=x+gx*factor+sx,y+gy*factor+sy
                            if 0<=px<428 and 0<=py<64: expected.add(py*428+px)
                self.assertEqual({i for i,v in enumerate(pixels) if v},expected)

    def test_all_font_assets_and_faces(self):
        scope=load_display(); fonts=list((ROOT/'device/fonts').glob('*.bin'))
        self.assertEqual(len(fonts),29)
        widths=[]
        for path in fonts:
            font=scope['Font'](str(path))
            self.assertEqual(len(font.raw),103+95*font.stride*font.height)
            self.assertLessEqual(font.line_height(42 if not path.stem.startswith('ui_') else font.base),64)
            if not path.stem.startswith('ui_'): widths.append(font.width('Reading',26))
        self.assertGreater(len(set(widths)),1)

    def test_word_one_transfer_and_footer_throttling(self):
        scope=load_display(); display=scope['Display'].__new__(scope['Display'])
        font=scope['Font'](str(ROOT/'device/fonts/helvetica.bin'))
        display.font=lambda *args:font
        display.bg=0; display.muted=3; display.accent=4; display.origin_y=0
        display.fb=types.SimpleNamespace(fill=lambda c:None)
        display.text=lambda *args,**kw:None
        sends,lines=[],[]
        display.send=lambda *args:sends.append(args)
        display.line=lambda *args:lines.append(args)
        display.word_bounds=None; display.last_status=None; display.last_title=None; display.last_status_at=0
        display.word('reading','Reading | 1000 WPM | 1/100')
        self.assertEqual(len(sends),1); self.assertLessEqual(sends[0][1],64)
        sends.clear(); lines.clear()
        display.word('next','Reading | 1000 WPM | 2/100')
        self.assertEqual(len(sends),1); self.assertEqual(lines,[])
        display.word('next','Paused | 1000 WPM | 2/100')
        self.assertTrue(lines)


if __name__=='__main__': unittest.main()
