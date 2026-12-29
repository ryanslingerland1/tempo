"""Opt-in live Pico test. Uses disposable books/settings, never user progress."""
from pathlib import Path
import queue
import sys
import threading
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import mac_helper
from test_hardware import Fixture

logs=queue.Queue()


def wait_for(op,timeout=20):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        try: event=logs.get(timeout=.1)
        except queue.Empty: continue
        if event[0]==op: return event
    raise TimeoutError('Board did not request '+op)


def tap(helper,key):
    helper.outgoing.put({'key':key,'down':True})
    time.sleep(.09)
    helper.outgoing.put({'key':key,'down':False})
    time.sleep(.2)


def inspect(helper,screen):
    helper.outgoing.put({'inspect':True})
    result=wait_for('state')[1]
    assert result['screen']==screen,result
    print('State:',result,flush=True)
    return result


def hold(helper,key):
    helper.outgoing.put({'key':key,'down':True})
    time.sleep(.8)
    helper.outgoing.put({'key':key,'down':False})
    time.sleep(.2)


def main():
    fixture=Fixture(); fixture.setUp()
    (fixture.root/'books/nested/finish.txt').write_text('%%TEMPO-META%%\nTitle: Finish test\nAuthor: Test author\n\nFirst final.')
    service=fixture.service
    original=service.handle
    def record(op,args):
        result=original(op,args)
        logs.put((op,args,result))
        print('Board request:',op,flush=True)
        return result
    service.handle=record
    mac_helper.LibraryService=lambda:service
    helper=mac_helper.Helper.__new__(mac_helper.Helper)
    helper.port=sys.argv[1]; helper.reset='--reset' in sys.argv
    helper.outgoing=queue.Queue(); helper.messages=queue.Queue(); helper.stop=threading.Event()
    worker=threading.Thread(target=helper.run,daemon=True); worker.start()
    try:
        wait_for('home')
        time.sleep(.4)
        inspect(helper,'home')
        tap(helper,'right'); tap(helper,'center')
        listing=wait_for('list')[2]
        folder=next(i for i,e in enumerate(listing['entries']) if e['kind']=='folder')
        for _ in range(folder): tap(helper,'right')
        tap(helper,'center'); listing=wait_for('list')[2]
        target=next(i for i,e in enumerate(listing['entries']) if e.get('key')=='nested/finish.txt')
        for _ in range(target): tap(helper,'right')
        tap(helper,'center')
        wait_for('open'); wait_for('chunk')
        inspect(helper,'read')
        tap(helper,'center'); time.sleep(.4); tap(helper,'right')
        saved=wait_for('save')
        while not saved[1].get('finished'):
            saved=wait_for('save')
        assert saved[1]['finished'] and saved[1]['wpm']==300,saved
        stats=wait_for('stats')
        assert stats[1]['words']==2,stats
        inspect(helper,'finished')
        tap(helper,'center'); listing=wait_for('list')[2]
        assert any(e.get('status')=='finished' and e.get('progress')==1 for e in listing['entries'])
        selected=listing['selected']
        for _ in range(selected): tap(helper,'left')
        tap(helper,'center'); wait_for('list')
        tap(helper,'center'); wait_for('home')
        # Help: all four sections, no keyboard page or bottom hints.
        tap(helper,'left'); tap(helper,'center'); inspect(helper,'help')
        for index in range(1,4):
            tap(helper,'right'); assert inspect(helper,'help')['help_index']==index
        tap(helper,'center'); wait_for('home')
        # Settings: test font size and face changes on the real controller.
        tap(helper,'left'); tap(helper,'left'); tap(helper,'center')
        inspect(helper,'settings')
        from device.config import SETTING_SPECS
        index=next(i+1 for i,s in enumerate(SETTING_SPECS) if s['key']=='reading_font_size')
        for _ in range(index): tap(helper,'right')
        tap(helper,'center'); settings=wait_for('settings')[2]
        assert settings['reading_font_size']==30,settings
        tap(helper,'left'); tap(helper,'center'); settings=wait_for('settings')[2]
        assert settings['font_family']=='Courier',settings
        tap(helper,'left'); tap(helper,'center'); settings=wait_for('settings')[2]
        assert settings['menu_font_size']==14,settings
        hold(helper,'center'); wait_for('home')
        # Flashcards: Right keeps and Left marks known.
        tap(helper,'right'); tap(helper,'right'); tap(helper,'center'); wait_for('list')
        tap(helper,'right'); tap(helper,'center'); wait_for('deck')
        inspect(helper,'cards')
        tap(helper,'right'); assert wait_for('card')[2]['remaining']==2
        tap(helper,'left'); assert wait_for('card')[2]['remaining']==1
        tap(helper,'center'); assert inspect(helper,'cards')['flipped']
        import bookmanager as bm
        bm.save_progress('nested/test.txt',0,1000,'ORP Night',started=True,finished=False)
        hold(helper,'center'); wait_for('home')
        tap(helper,'center'); wait_for('open'); wait_for('chunk')
        tap(helper,'center'); time.sleep(4.5); tap(helper,'center')
        state=inspect(helper,'read')
        assert not state['running'] and state['position']>=40 and state['wpm']==1000,state
        hold(helper,'center'); wait_for('home')
        print('LIVE PASS: home, nested library, completion/stats once, status, controls, four Help tabs, font settings, flashcards, 1000 WPM chunk streaming.',flush=True)
    finally:
        helper.outgoing.put({'disconnect':True}); time.sleep(.2)
        helper.stop.set(); worker.join(3)
        while not helper.messages.empty(): print(helper.messages.get())
        fixture.tearDown()


if __name__=='__main__': main()
