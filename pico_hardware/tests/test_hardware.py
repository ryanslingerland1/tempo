"""USB service and MicroPython controller tests, without touching user data."""
import ast
import json
import os
from pathlib import Path
import queue
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import bookmanager as bm
import mac_helper
from bridge import LibraryService
from device import config


class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        for folder in ('books/nested','flashcards','data'):
            (self.root/folder).mkdir(parents=True)
        self.patches=[patch.object(bm,'DATA_DIR',self.root/'data')]
        for field,name in [('PROGRESS_FILE','progress.json'),('SETTINGS_FILE','settings.json'),
                           ('STATS_FILE','stats.json'),('FLASHCARD_SESSIONS_FILE','flashcard_sessions.json')]:
            self.patches.append(patch.object(bm,field,self.root/'data'/name))
        for item in self.patches: item.start()
        content='%%TEMPO-META%%\nTitle: A very long book title that scrolls past the label area to reveal its author\nAuthor: Writer\n\n\u200cChapter One\n\n'+' '.join('word%d'%i for i in range(120))+'.\n\nFinal paragraph.'
        (self.root/'books/nested/test.txt').write_text(content)
        (self.root/'flashcards/deck.json').write_text(json.dumps({'cards':[{'front':'Q','back':'A'},{'front':'Q2','back':'A2'}]}))
        self.service=LibraryService(self.root)

    def tearDown(self):
        for item in reversed(self.patches): item.stop()
        self.temp.cleanup()


class ContentTests(Fixture):
    def test_protocol_library_chunk_and_resume(self):
        self.assertEqual(self.service.handle('hello',{})['version'],2)
        listing=self.service.handle('list',{})
        self.assertEqual([e['kind'] for e in listing['entries']],['back','sort','folder'])
        listing=self.service.handle('list',{'folder':'nested'})
        self.assertTrue(listing['entries'][2]['name'].endswith(' - Writer'))
        self.assertEqual(listing['entries'][2]['status'],'unread')
        book=self.service.handle('open',{'key':'nested/test.txt'})
        self.assertEqual(book['position'],0)
        chunk=self.service.handle('chunk',{'start':0})
        self.assertEqual(len(chunk['words']),40)
        self.assertTrue(chunk['words'][0][2])
        self.assertEqual(chunk['words'][0][3],1)
        self.assertNotIn('\u200c',chunk['words'][0][0])
        self.service.handle('save',{'position':81,'wpm':350,'theme':'ORP Night','started':True,'finished':False})
        resumed=self.service.handle('open',{'key':'nested/test.txt'})
        self.assertEqual((resumed['position'],resumed['wpm'],resumed['theme']),(81,350,'ORP Night'))
        self.assertEqual(self.service.handle('home',{})['resume']['key'],'nested/test.txt')
        chapters=self.service.handle('chapters',{})
        self.assertEqual(chapters['total'],2)
        self.assertEqual(chapters['entries'][1]['position'],0)

    def test_status_sorts_and_finished_reread(self):
        for name in ('unread','reading','finished'):
            (self.root/'books'/(name+'.txt')).write_text('One two three.')
        bm.save_progress('reading.txt',0,300,'Classic',started=True)
        bm.save_progress('finished.txt',2,400,'Sepia',finished=True)
        self.service.settings['book_sort_mode']='in_progress'
        result=self.service.handle('list',{'start':3})
        self.assertEqual(result['entries'][0]['status'],'in_progress')
        self.service.settings['book_sort_mode']='finished'
        result=self.service.handle('list',{'start':3})
        self.assertEqual(result['entries'][0]['status'],'finished')
        self.assertEqual(result['entries'][0]['progress'],1)
        opened=self.service.handle('open',{'key':'finished.txt'})
        self.assertEqual(opened['position'],0)
        self.assertTrue(opened['finished'])
        self.assertEqual(self.service.handle('home',{})['resume']['key'],'reading.txt')
        focus=self.service.handle('list',{'focus':'finished.txt'})
        self.assertEqual(focus['entries'][focus['selected']-focus['start']]['key'],'finished.txt')

    def test_nested_legacy_keys_and_metadata(self):
        bm.save_progress('test.txt',19,450,'Georgia',started=True)
        opened=self.service.handle('open',{'key':'nested/test.txt'})
        self.assertEqual(opened['position'],19)
        self.service.handle('save',{'position':20,'wpm':450,'theme':'Classic','started':True,'finished':False})
        self.assertEqual(bm.load_progress('nested/test.txt')[0],20)

    def test_settings_validate_and_persist(self):
        result=self.service.handle('settings',{'values':{'menu_font_size':16,'font_family':'Georgia','reading_font_size':42,'show_book_title':True,'default_theme':'Sepia','unknown':True}})
        self.assertEqual(result['font_family'],'Georgia')
        self.assertNotIn('unknown',result)
        self.service.handle('settings',{'values':{'reading_font_size':999}})
        self.assertEqual(bm.load_settings()['reading_font_size'],42)

    def test_deck_completion_reset_and_stats(self):
        self.assertEqual(self.service.handle('deck',{'key':'deck.json'})['remaining'],2)
        self.assertEqual(self.service.handle('card',{'known':False})['remaining'],2)
        self.assertEqual(self.service.handle('card',{'known':True})['remaining'],1)
        self.assertEqual(self.service.handle('card',{'known':True})['remaining'],0)
        self.assertEqual(self.service.handle('deck',{'key':'deck.json'})['remaining'],0)
        self.assertEqual(self.service.handle('deck_info',{'key':'deck.json'})['mastered'],2)
        self.assertEqual(self.service.handle('deck',{'key':'deck.json','reset':True})['remaining'],2)
        self.assertEqual(self.service.handle('stats',{})['flashcards_reviewed'],3)

    def test_pagination_and_path_access(self):
        for i in range(13):
            (self.root/'books'/('%02d.txt'%i)).write_text('words')
        result=self.service.handle('list',{'start':4,'limit':4})
        self.assertEqual(result['total'],16)
        self.assertEqual(len(result['entries']),4)
        with self.assertRaises(ValueError): self.service.handle('open',{'key':'../../outside.txt'})
        with self.assertRaises(ValueError): self.service.handle('list',{'category':'../data'})

    def test_usb_fragmented_request_transport(self):
        master,slave=os.openpty()
        helper=mac_helper.Helper.__new__(mac_helper.Helper)
        helper.port=os.ttyname(slave); helper.outgoing=queue.Queue(); helper.messages=queue.Queue(); helper.stop=threading.Event()
        with patch.object(mac_helper,'LibraryService',return_value=self.service):
            worker=threading.Thread(target=helper.run); worker.start(); time.sleep(.05)
            request=json.dumps({'id':7,'op':'open','args':{'key':'nested/test.txt'}}).encode()+b'\n'
            os.write(master,request[:13]); os.write(master,request[13:])
            received=b''; deadline=time.monotonic()+3; found=None
            import select
            while time.monotonic()<deadline and found is None:
                if select.select([master],[],[],.1)[0]:
                    received+=os.read(master,8192)
                    while b'\n' in received:
                        line,_,received=received.partition(b'\n'); message=json.loads(line)
                        if message.get('id')==7: found=message
            helper.stop.set(); worker.join(2)
        os.close(master); os.close(slave)
        self.assertTrue(found['ok'])


class FakeLCD:
    def __init__(self):
        self.calls=[]; self.texts=[]; self.bg=0; self.fg=65535; self.soft=2; self.muted=3; self.accent=4; self.track=5
    def theme(self,value=False): self.calls.append(('theme',value))
    def drop_fonts(self): pass
    def clear(self): self.calls.append(('clear',))
    def text(self,x,y,value,*args,**kw): self.texts.append(str(value))
    def panel(self,*args,**kw): pass
    def progress(self,*args,**kw): pass
    def font(self,size=12,*args):
        return types.SimpleNamespace(width=lambda text,sz: max(1,len(text)*sz//2),line_height=lambda sz: sz+2,advance=lambda char,sz:max(1,sz//2))
    def measure(self,text,size=12,*args): return len(text)*size//2
    def ellipsis(self,text,size,width,*args): return text[:max(1,width//max(1,size//2))]
    def page(self,draw): draw(self)
    def region(self,draw,*args): self.calls.append(('region',args)); draw(self)
    def word(self,*args): self.calls.append(('word',args))
    def menu(self,*args): self.calls.append(('menu',args))


class FirmwareTests(Fixture):
    def setUp(self):
        super().setUp(); self.clock=1000
        fake_time=types.SimpleNamespace(ticks_ms=lambda:self.clock,ticks_diff=lambda a,b:a-b,ticks_add=lambda a,b:a+b,sleep_ms=lambda ms:None)
        source=ast.parse((ROOT/'device/main.py').read_text()); source.body.pop(); namespace={}
        with patch.dict(sys.modules,{'lcd':types.SimpleNamespace(Display=FakeLCD),'config':config,'time':fake_time}):
            exec(compile(source,'device/main.py','exec'),namespace)
        self.app=namespace['Tempo']()
        self.app.link=types.SimpleNamespace(connected=True,events=[],last_seen=self.clock,
            rpc=lambda op,**args:self.service.handle(op,args),poll=types.SimpleNamespace(poll=lambda ms:[]))
        self.app.open_book('nested/test.txt')

    def advance(self,ms):
        self.clock+=ms; self.app.link.last_seen=self.clock; self.app.tick()

    def test_home_help_and_menu_settings(self):
        self.app.home(); self.assertEqual(len(self.app.rows()),6)
        self.app.index=5; self.app.tap('center')
        self.assertEqual(self.app.screen,'help')
        self.assertTrue(all(title in self.app.lcd.texts for title,_ in config.HELP_PAGES))
        self.app.tap('right'); self.assertEqual(self.app.help_index,1)
        self.app.tap('center'); self.app.index=4; self.app.tap('center')
        index=next(i+1 for i,spec in enumerate(config.SETTING_SPECS) if spec['key']=='reading_font_size')
        self.app.index=index; self.app.tap('center')
        self.assertEqual(bm.load_settings()['reading_font_size'],30)

    def test_running_controls_pause_themes_and_seek(self):
        self.app.start(); speed=self.app.wpm; pos=self.app.position
        self.app.tap('right'); self.app.tap('left'); self.app.hold('left')
        self.app.event({'key':'left','down':True})
        self.assertEqual((self.app.wpm,self.app.position),(speed,pos))
        self.assertNotIn('left',self.app.held)
        self.app.tap('center'); self.assertFalse(self.app.running)
        self.app.tap('right'); self.assertEqual(self.app.wpm,speed+25)
        self.app.tap('center'); self.advance(100); self.app.tap('center')
        self.assertEqual(self.app.theme,'Night')
        self.app.event({'key':'right','down':True}); self.advance(501)
        self.assertEqual(self.app.position,pos+10)
        self.app.event({'key':'right','down':False}); self.assertFalse(self.app.running)
        self.app.hold('center'); self.assertEqual(self.app.screen,'home')
        self.assertEqual(self.app.lcd.calls[-1][0] if self.app.lcd.calls else '', 'theme')

    def test_single_word_finishes_once_status_and_back(self):
        (self.root/'books/nested/one.txt').write_text('End.')
        self.app.open_book('nested/one.txt'); self.app.start()
        self.advance(self.app.word_delay+1)
        self.assertEqual(self.app.screen,'finished'); self.assertFalse(self.app.running)
        self.assertEqual(bm.load_book_status('nested/one.txt'),'finished')
        stats=bm.load_stats(); self.app.tick(); self.assertEqual(stats,bm.load_stats())
        self.app.tap('center')
        self.assertEqual(self.app.screen,'library')
        self.assertEqual(self.app.entries[self.app.index-self.app.page_start]['key'],'nested/one.txt')

    def test_queued_usb_hold_preserves_gesture(self):
        self.app.screen='settings'; self.app.index=1
        self.app.event({'key':'center','down':True,'at_ms':1000})
        self.app.event({'key':'center','down':False,'at_ms':1800})
        self.assertEqual(self.app.screen,'home')

    def test_home_selection_only_draws_changed_regions(self):
        self.app.home(); self.app.index=1; self.app.lcd.calls.clear()
        self.app.tap('right')
        regions=[args for kind,args in self.app.lcd.calls if kind=='region']
        self.assertEqual(regions,[(276,10,144,22),(276,35,144,22)])

    def test_chapters_sort_flashcard_controls(self):
        self.app.library('books','nested'); self.app.index=2
        self.app.tap('center'); self.app.tap('center')
        self.assertEqual(self.app.screen,'chapters')
        self.app.index=1; self.app.tap('center'); self.assertEqual(self.app.position,0)
        self.app.deck_key='deck.json'; self.app.open_deck()
        self.app.tap('right'); self.assertEqual(self.app.card['remaining'],2)
        self.app.tap('center'); self.assertTrue(self.app.flipped)
        self.app.tap('left'); self.assertEqual(self.app.card['remaining'],1)

    def test_marquee_dwell_and_disconnect(self):
        self.app.library('books','nested'); self.app.index=2; self.app.render()
        self.assertFalse(self.app.marquee_moving)
        self.advance(1001); self.assertTrue(self.app.marquee_moving)
        self.assertGreater(self.app.marquee_offset,0)
        self.app.open_book('nested/test.txt'); self.app.start()
        self.clock+=4000; self.app.tick()
        self.assertEqual(self.app.screen,'waiting'); self.assertFalse(self.app.running)


if __name__=='__main__': unittest.main()
