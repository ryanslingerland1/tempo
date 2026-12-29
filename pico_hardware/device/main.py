"""Tempo hardware port: the approved Mac controls and UI, streamed over USB."""
import sys
import select
import json
import time
import gc
from lcd import Display
from config import THEMES, INTERFACE_THEME, HELP_PAGES, SETTING_SPECS, BOOK_STATUS_LABELS

HOLD_MS = 500
DOUBLE_MS = 300
PAGE_SIZE = 4


class Link:
    def __init__(self):
        self.poll = select.poll()
        self.poll.register(sys.stdin, select.POLLIN)
        self.buffer = ''
        self.events = []
        self.sequence = 0
        self.last_seen = time.ticks_ms()
        self.connected = False

    def receive(self):
        if not self.poll.poll(0):
            return None
        char = sys.stdin.read(1)
        if not char:
            return None
        if char != '\n':
            if len(self.buffer) < 16384:
                self.buffer += char
            else:
                self.buffer = ''
            return None
        line, self.buffer = self.buffer, ''
        try:
            message = json.loads(line)
        except ValueError:
            print('__TEMPO_DIAG__ invalid USB packet, bytes=%d' % len(line))
            return None
        if not isinstance(message, dict):
            return None
        self.last_seen = time.ticks_ms()
        if 'key' in message or message.get('disconnect') or message.get('inspect'):
            if len(self.events) < 40:
                self.events.append(message)
        return message

    def rpc(self, op, **args):
        self.sequence += 1
        request_id = self.sequence
        print(json.dumps({'id': request_id, 'op': op, 'args': args}))
        start = time.ticks_ms()
        while time.ticks_diff(time.ticks_ms(), start) < 4000:
            message = self.receive()
            if message and message.get('id') == request_id:
                if not message.get('ok'):
                    raise ValueError(message.get('error', 'Mac helper error'))
                self.connected = True
                return message['data']
            if not self.poll.poll(0):
                time.sleep_ms(1)
        self.connected = False
        raise OSError('Mac helper did not respond: '+op)


class Tempo:
    def __init__(self):
        self.lcd = Display()
        self.link = Link()
        self.screen = 'waiting'
        self.previous_screen = None
        self.running = False
        self.book = None
        self.held = {}
        self.pending_center = None
        self.pending_action = None
        self.index = 0
        self.page_start = 0
        self.words_read = 0
        self.seconds_read = 0
        self.last_save = time.ticks_ms()
        self.settings = {}
        self.chunk = []
        self.chunk_start = 0
        self.resume = None
        self.category = 'books'
        self.folder = ''
        self.marquee_offset = 0
        self.marquee_moving = False
        self.lcd.menu('Tempo Pico', ['Waiting for Mac helper...'], -1)

    def ui_size(self, base):
        value = self.settings.get('menu_font_size',12)
        return max(7,round(base * (value if value in (10,12,14,16) else 12) / 12))

    def home(self):
        self.running = False
        self.pending_center = None
        self.pending_action = None
        self.screen = 'home'
        self.index = 0
        self.resume = self.link.rpc('home')['resume']
        self.render()

    def save(self):
        if self.book and self.link.connected:
            self.link.rpc('save',position=self.position,wpm=self.wpm,theme=self.theme,
                          started=self.book_started or self.position > 0,finished=self.book_finished)
        if (self.words_read or self.seconds_read) and self.link.connected:
            self.link.rpc('stats',words=self.words_read,seconds=self.seconds_read)
            self.words_read = 0
            self.seconds_read = 0
        self.last_save = time.ticks_ms()

    def rows(self):
        if self.screen == 'home':
            return ['Continue reading' if self.resume else 'Browse books','Books','Flashcards','Stats','Settings','Help']
        if self.screen in ('library','chapters'):
            return self.entries
        if self.screen == 'settings':
            rows = [{'name':'Back','detail':'<'}]
            for spec in SETTING_SPECS:
                value = self.settings.get(spec['key'],spec.get('default',spec['options'][0]))
                rows.append({'name':spec['label'],'detail':spec['format'](value)})
            return rows
        if self.screen == 'deck_options':
            return [{'name':name} for name in ('Resume deck','Reset deck','Back')]
        if self.screen == 'reset':
            return [{'name':name} for name in ('Cancel','Reset deck')]
        return []

    def header(self,d,title,detail=''):
        d.text(16,20,title,self.ui_size(15),width=205)
        d.text(412,20,detail,self.ui_size(8),d.muted,'e',width=180)

    def wrapped(self,text,size,width,face='Helvetica',reading=False):
        lines=[]
        line=''
        for word in text.split():
            trial=word if not line else line+' '+word
            if self.lcd.measure(trial,size,face,reading) <= width:
                line=trial
                continue
            if line:
                lines.append(line)
                line=''
            while word and self.lcd.measure(word,size,face,reading)>width:
                end=1
                while end<len(word) and self.lcd.measure(word[:end+1],size,face,reading)<=width:
                    end+=1
                lines.append(word[:end]); word=word[end:]
            line=word
        if line or not lines:
            lines.append(line)
        return lines

    def draw_resume(self,d):
        active=self.index==0
        bg,fg=(d.fg,d.bg) if active else (d.soft,d.fg)
        d.panel(8,10,258,122,bg,6)
        d.text(22,28,'CONTINUE READING' if self.resume else 'YOUR NEXT GOOD READ',self.ui_size(9),fg)
        title=self.resume['title'] if self.resume else 'Ready when you are.'
        size=self.ui_size(20)
        while size>8:
            lines=self.wrapped(title,size,232)
            if min(2,len(lines))*d.font(size).line_height(size)<=52:
                break
            size-=1
        lines=self.wrapped(title,size,232)
        if len(lines)>2:
            lines=[lines[0],d.ellipsis(lines[1]+'...',size,232)]
        h=d.font(size).line_height(size)
        for i,line in enumerate(lines):
            d.text(22,40+i*h,line,size,fg,'nw')
        meta=('%d%% complete | %d WPM' % (round(self.resume['progress']*100),self.resume['wpm'])) if self.resume else 'Choose a book from your library'
        d.text(22,102,meta,self.ui_size(11),fg,width=232)
        d.text(251,121,'Continue >' if self.resume else 'Browse books >',self.ui_size(11),fg,'e')
        if self.resume:
            d.progress(22,120,104,self.resume['progress'],fg,d.soft if active else d.track)
    def draw_home_nav(self,d,index):
        nav=min(self.ui_size(15),18)
        name=self.rows()[index]
        y=10+(index-1)*25
        chosen=self.index==index
        d.panel(276,y,144,22,d.fg if chosen else d.bg,4)
        d.text(288,y+11,name,nav,d.bg if chosen else d.fg,width=110)
        if chosen:
            d.text(408,y+11,'>',nav,d.bg,'e')

    def draw_home(self,d):
        self.draw_resume(d)
        for index in range(1,6):
            self.draw_home_nav(d,index)

    def render_selection(self,previous):
        """Move highlights without retransmitting the unchanged screen."""
        if self.screen=='home':
            # Update the small navigation rows first. The resume tile is only
            # touched when focus enters or leaves it.
            for index in (previous,self.index):
                if index:
                    self.lcd.region(lambda d:self.draw_home_nav(d,index),276,10+(index-1)*25,144,22)
            if previous==0 or self.index==0:
                self.lcd.region(self.draw_resume,8,10,258,122)
        elif self.screen=='library':
            for index in (previous,self.index):
                row=self.entries[index-self.page_start]
                y=34+(index-self.page_start)*23
                self.lcd.region(lambda d:self.draw_row(d,row,index,y),12,y,404,22)
            self.lcd.region(lambda d:self.header(d,'Books' if self.category=='books' else 'Flashcards',
                            '%d / %d' % (self.index+1,self.total)),232,8,180,24)
        else:
            self.render(); return
        self.marquee_at=time.ticks_ms()
        self.marquee_due=time.ticks_add(self.marquee_at,1000)
        self.marquee_offset=0
        self.marquee_direction=1
        self.marquee_moving=False

    def draw_row(self,d,row,index,y,scroll=0):
        active=index==self.index
        fg=d.bg if active else d.fg
        muted=fg if active else d.muted
        d.panel(12,y,404,22,d.fg if active else d.bg,4)
        size=self.ui_size(12)
        name=row['name']
        kind=row.get('kind','')
        width=228 if kind=='book' else 245 if row.get('detail') else 365
        if kind=='book' and scroll is not None and self.marquee_moving and active:
            d.text(24-int(scroll),y+11,name,size,fg,clip=(24,252))
        else:
            d.text(24,y+11,name,size,fg,width=width)
        if kind=='book':
            d.text(322,y+11,BOOK_STATUS_LABELS[row['status']],self.ui_size(9),muted,'e',width=62)
            d.progress(339,y+10,52,row['progress'],fg,d.soft if active else d.track)
        elif row.get('detail'):
            d.text(391,y+11,row['detail'],self.ui_size(11),muted,'e',width=112)
        elif kind=='back':
            d.text(391,y+11,'<',self.ui_size(11),muted,'e')
        elif kind=='chapter':
            d.text(391,y+11,'Word %d' % (row['position']+1),self.ui_size(10),muted,'e',width=100)
        if active:
            d.text(405,y+11,'>',self.ui_size(13),fg,'e')

    def draw_list(self,d):
        title={'library':'Books' if self.category=='books' else 'Flashcards','chapters':'Chapters',
               'settings':'Settings','deck_options':'Deck actions','reset':'Reset this deck?'}[self.screen]
        rows=self.rows()
        total=self.total if self.screen in ('library','chapters') else len(rows)
        self.header(d,title,'%d / %d' % (self.index+1,total))
        summary=None
        if self.screen=='deck_options':
            info=self.deck_info
            rate=info['mastered']*100//info['total'] if info['total'] else 0
            summary='%d mastered | %d remaining | %d%% complete' % (info['mastered'],info['remaining'],rate)
        elif self.screen=='reset':
            summary="Reset this deck's saved progress and start again?"
        if summary:
            d.text(16,39,summary,self.ui_size(10),d.muted,width=396)
        visible=3 if summary else 4
        if self.screen in ('library','chapters'):
            start=self.page_start
        else:
            start=max(0,min(self.index-visible//2,len(rows)-visible))
            rows=rows[start:start+visible]
        for offset,row in enumerate(rows[:visible]):
            self.draw_row(d,row,start+offset,(53 if summary else 34)+offset*23)

    def draw_help(self,d):
        for index,(title,_) in enumerate(HELP_PAGES):
            x=12+index*102
            chosen=index==self.help_index
            d.panel(x,8,96,22,d.fg if chosen else d.bg,4)
            d.text(x+48,19,title,self.ui_size(12),d.bg if chosen else d.muted,'center',width=84)
        for index,(key,action) in enumerate(HELP_PAGES[self.help_index][1]):
            y=34+index*23
            d.panel(12,y,404,22)
            d.text(24,y+11,key,self.ui_size(12),width=145)
            d.text(404,y+11,action,self.ui_size(11),d.muted,'e',width=228)

    def draw_stats(self,d):
        self.header(d,'Stats','LIFETIME')
        stats=self.stats
        values=(('%.1f' % (stats['total_seconds_read']/3600),'READING HOURS'),
                (str(stats['total_words_read']),'WORDS READ'),(str(stats['flashcards_reviewed']),'CARDS REVIEWED'))
        for i,(value,label) in enumerate(values):
            x=12+i*138
            d.panel(x,35,128,82,radius=6)
            size=self.ui_size(24)
            while size>8 and d.measure(value,size)>104:
                size-=1
            d.text(x+12,69,value,size)
            d.text(x+12,99,label,self.ui_size(8),d.muted,width=104)

    def draw_card(self,d):
        self.header(d,'Flashcards','%d LEFT' % self.card['remaining'])
        d.panel(12,34,404,85,radius=6)
        if not self.card['remaining']:
            d.text(214,74,'Deck complete!',self.ui_size(22),anchor='center')
            return
        d.text(25,47,'ANSWER' if self.flipped else 'QUESTION',self.ui_size(8),d.muted)
        text=self.card['back'] if self.flipped else self.card['front']
        size=self.ui_size(22)
        while size>1:
            lines=self.wrapped(text,size,370)
            if len(lines)*d.font(size).line_height(size)<=54:
                break
            size-=1
        lines=self.wrapped(text,size,370)
        h=d.font(size).line_height(size)
        y=84-(h*len(lines))//2
        for line in lines:
            d.text(214,y,line,size,anchor='n'); y+=h

    def draw_finished(self,d):
        d.text(214,43,'Book finished',self.ui_size(24),anchor='center')
        d.text(214,72,self.book['title'],self.ui_size(12),d.muted,'center',width=396)
        d.panel(104,96,220,30,d.fg,5)
        d.text(214,111,'Back to library',self.ui_size(13),d.bg,'center')

    def render(self):
        theme=next((theme for theme in THEMES if theme['name']==self.theme),THEMES[0]) if self.screen=='read' else INTERFACE_THEME
        self.lcd.theme(theme)
        if self.screen=='read':
            if self.previous_screen!='read':
                self.lcd.clear()
            entry=self.current()
            progress=('%d%%' % ((self.position+1)*100//self.book['total'])) if self.settings.get('progress_display')=='percent' else '%d/%d' % (self.position+1,self.book['total'])
            chapter='Ch %d/%d | ' % (entry[3],self.book['chapters']) if self.book.get('chapters') else ''
            minutes=((self.book['total']-self.position)*60//self.wpm)//60
            status='%s | %d WPM | %dm left | %s%s' % ('Seeking' if self.seeking else 'Reading' if self.running else 'Paused',self.wpm,minutes,chapter,progress)
            context=self.context() if self.seeking else ''
            local=self.position-self.chunk_start
            around=(self.chunk[local-1][0],self.chunk[local+1][0]) if not theme.get('single_word') and 0<local<len(self.chunk)-1 else None
            self.lcd.word(entry[0],status,theme.get('orp',False),context,
                          self.settings.get('reading_font_size',26),self.settings.get('font_family','Helvetica'),
                          self.book['title'] if self.settings.get('show_book_title',False) else '',around)
        else:
            draw={'home':self.draw_home,'library':self.draw_list,'chapters':self.draw_list,'settings':self.draw_list,
                  'deck_options':self.draw_list,'reset':self.draw_list,'help':self.draw_help,
                  'stats':self.draw_stats,'cards':self.draw_card,'finished':self.draw_finished}.get(self.screen)
            self.marquee_moving=False
            if draw:
                self.lcd.page(draw)
            self.marquee_at=time.ticks_ms()
            self.marquee_due=time.ticks_add(self.marquee_at,1000)
            self.marquee_offset=0
            self.marquee_direction=1
            self.marquee_moving=False
        self.previous_screen=self.screen

    def library(self,category,folder='',focus=None):
        self.category,self.folder=category,folder
        self.screen='library'
        self.index=0
        if focus:
            result=self.link.rpc('list',category=category,folder=folder,focus=focus,limit=PAGE_SIZE)
            self.index=result.get('selected',0)
            self.page_start=result['start']
            self.entries,self.total=result['entries'],result['total']
            self.render()
        else:
            self.load_page()

    def load_page(self):
        self.page_start=(self.index//PAGE_SIZE)*PAGE_SIZE
        if self.screen=='chapters':
            result=self.link.rpc('chapters',start=self.page_start,limit=PAGE_SIZE)
        else:
            result=self.link.rpc('list',category=self.category,folder=self.folder,start=self.page_start,limit=PAGE_SIZE)
        self.entries,self.total=result['entries'],result['total']
        self.render()

    def current(self):
        if not self.chunk_start<=self.position<self.chunk_start+len(self.chunk):
            self.chunk_start=max(0,self.position-8)
            result=self.link.rpc('chunk',start=self.chunk_start)
            self.chunk=result['words']
            gc.collect()
        return self.chunk[self.position-self.chunk_start]

    def context(self):
        local=self.position-self.chunk_start
        return ' '.join(entry[0] for entry in self.chunk[max(0,local-3):local+4])

    def open_book(self,key,render=True):
        self.return_context=(self.category,self.folder,self.index) if self.screen=='library' else None
        self.book=self.link.rpc('open',key=key)
        self.position,self.wpm=self.book['position'],self.book['wpm']
        self.book_started,self.book_finished=self.book['started'],self.book['finished']
        self.theme=self.book['theme'] if self.book['theme'] in [theme['name'] for theme in THEMES] else 'Classic'
        self.chunk=[]
        self.screen='read'
        self.running=False
        self.seeking=False
        self.opened_at=time.ticks_ms()
        if render:
            self.render()

    def back_to_library(self):
        key=self.book['key']
        folder=key.rsplit('/',1)[0] if '/' in key else ''
        self.library('books',folder,focus=key)

    def pause(self):
        self.running=False
        self.pending_center=None
        self.pending_action=None
        self.save()
        self.render()

    def start(self):
        self.pending_center=None
        self.pending_action=None
        self.seeking=False
        self.book_started=True
        self.book_finished=False
        self.running=True
        self.schedule()
        self.render()

    def schedule(self):
        self.word_delay=int(60000/self.wpm*self.current()[1])
        self.due=time.ticks_add(time.ticks_ms(),self.word_delay)

    def center_book(self,key,deck=False):
        action='deck' if deck else 'book'
        if self.pending_center is not None and self.pending_action==action and self.pending_key==key:
            self.pending_center=None
            self.pending_action=None
            if deck:
                self.deck_key=key
                self.deck_info=self.link.rpc('deck_info',key=key)
                self.screen='deck_options'; self.index=0; self.render()
            else:
                self.open_book(key,False)
                self.screen='chapters'; self.index=0; self.load_page()
        else:
            self.pending_key=key
            self.pending_action=action
            self.pending_center=time.ticks_ms()

    def tap(self,key):
        if self.screen=='read':
            if self.running:
                if key=='center': self.pause()
            elif key!='center':
                self.wpm=max(25,min(1000,self.wpm+(-25 if key=='left' else 25)))
                self.save(); self.render()
            elif self.pending_center is not None:
                self.pending_center=None; self.pending_action=None
                names=[theme['name'] for theme in THEMES]
                self.theme=names[(names.index(self.theme)+1)%len(names)]
                self.save(); self.render()
            else:
                self.pending_center=time.ticks_ms(); self.pending_action='read'
            return
        if self.screen=='finished':
            if key=='center': self.back_to_library()
            return
        if self.screen=='cards':
            if key=='center':
                self.flipped=not self.flipped
            else:
                self.card=self.link.rpc('card',known=key=='left')
                self.flipped=False
            self.render(); return
        if self.screen=='help':
            if key=='center': self.home()
            else:
                self.help_index=(self.help_index+(-1 if key=='left' else 1))%len(HELP_PAGES)
                self.render()
            return
        if self.screen in ('stats','error'):
            self.home(); return
        if key!='center':
            self.pending_center=None; self.pending_action=None
            previous=self.index
            total=self.total if self.screen in ('library','chapters') else len(self.rows())
            if total:
                self.index=(self.index+(-1 if key=='left' else 1))%total
                if self.screen in ('library','chapters') and self.index//PAGE_SIZE!=self.page_start//PAGE_SIZE:
                    self.load_page(); return
            self.render_selection(previous); return
        if self.screen=='home':
            if self.index==0:
                if self.resume: self.center_book(self.resume['key'])
                else: self.library('books')
            elif self.index in (1,2): self.library('books' if self.index==1 else 'flashcards')
            elif self.index==3:
                self.stats=self.link.rpc('stats'); self.screen='stats'; self.render()
            elif self.index==4:
                self.screen='settings'; self.index=0; self.render()
            else:
                self.screen='help'; self.help_index=0; self.render()
        elif self.screen=='library' and self.total:
            entry=self.entries[self.index-self.page_start]
            kind=entry['kind']
            if kind=='back':
                if not self.folder or self.folder=='.': self.home()
                else: self.library(self.category,entry['key'])
            elif kind=='sort': self.link.rpc('sort'); self.load_page()
            elif kind=='folder': self.library(self.category,entry['key'])
            else: self.center_book(entry['key'],kind=='deck')
        elif self.screen=='chapters':
            entry=self.entries[self.index-self.page_start]
            if entry['kind']=='back':
                if self.return_context:
                    category,folder,_=self.return_context; self.library(category,folder)
                else: self.home()
            else:
                self.position=entry['position']; self.screen='read'; self.seeking=False
                self.save(); self.render()
        elif self.screen=='deck_options':
            if self.index==0: self.open_deck()
            elif self.index==1: self.screen='reset'; self.index=0; self.render()
            else: self.library('flashcards',self.folder)
        elif self.screen=='reset':
            if self.index==1: self.open_deck(True)
            else: self.screen='deck_options'; self.index=0; self.render()
        elif self.screen=='settings':
            if self.index==0: self.home()
            else:
                spec=SETTING_SPECS[self.index-1]
                options=spec['options']
                current=self.settings.get(spec['key'],spec.get('default',options[0]))
                self.settings[spec['key']]=options[(options.index(current)+1)%len(options)] if current in options else options[0]
                self.settings=self.link.rpc('settings',values=self.settings)
                self.render()

    def open_deck(self,reset=False):
        self.card=self.link.rpc('deck',key=self.deck_key,reset=reset)
        self.flipped=False
        self.screen='cards'; self.render()

    def hold(self,key):
        self.pending_center=None; self.pending_action=None
        if self.screen=='read':
            if self.running: return
            if key=='center': self.save(); self.home()
            else:
                self.position=max(0,min(self.book['total']-1,self.position+(-10 if key=='left' else 10)))
                self.seeking=True; self.render()
        elif self.screen=='finished':
            if key=='center': self.back_to_library()
        elif key=='center':
            self.save()
            if self.screen in ('home','library'):
                self.screen='idle'; self.lcd.menu('Tempo paused',['Restart the helper to continue.'],-1)
            else: self.home()

    def event(self,event):
        if event.get('inspect'):
            self.link.rpc('state',screen=self.screen,index=self.index,running=self.running,
                          position=self.position if self.book else None,wpm=self.wpm if self.book else None,
                          theme=self.theme if self.book else None,help_index=getattr(self,'help_index',0),
                          free_heap=gc.mem_free() if hasattr(gc,'mem_free') else 0,
                          flipped=getattr(self,'flipped',False))
            return
        if event.get('disconnect'):
            self.disconnect(); return
        key=event.get('key')
        if key not in ('left','center','right'): return
        if event['down']:
            if self.screen=='read' and self.running and key!='center': return
            if key not in self.held:
                self.held[key]=[time.ticks_ms(),False,time.ticks_ms(),event.get('at_ms')]
        elif key in self.held:
            _,did_hold,_,pressed_at=self.held.pop(key)
            # USB events may queue while a menu is drawing. Preserve the actual
            # gesture duration even when press and release are drained together.
            released_at=event.get('at_ms')
            if not did_hold and pressed_at is not None and released_at is not None and released_at-pressed_at>=HOLD_MS:
                did_hold=True
                self.hold(key)
            if not did_hold: self.tap(key)
            elif self.screen=='read' and self.seeking and key!='center':
                self.seeking=False; self.save(); self.render()

    def disconnect(self):
        self.running=False
        self.held={}
        self.pending_center=None; self.pending_action=None
        self.link.connected=False
        self.screen='waiting'
        self.lcd.drop_fonts()
        self.lcd.theme(INTERFACE_THEME)
        self.lcd.menu('Tempo Pico',['Mac helper disconnected.','Reading paused. Reopen the helper.'],-1)

    def finish(self):
        self.running=False
        self.book_started=True; self.book_finished=True
        self.pending_center=None; self.pending_action=None
        self.save()
        self.screen='finished'; self.render()

    def scroll_tick(self,now):
        if self.screen!='library' or not self.total: return
        entry=self.entries[self.index-self.page_start]
        if entry.get('kind')!='book': return
        end=self.lcd.measure(entry['name'],self.ui_size(12))-228
        if end<=0 or time.ticks_diff(now,self.marquee_due)<0: return
        self.marquee_moving=True
        self.marquee_offset=max(0,min(end,self.marquee_offset+2*self.marquee_direction))
        at_end=self.marquee_offset>=end if self.marquee_direction>0 else self.marquee_offset<=0
        if at_end: self.marquee_direction*=-1
        self.marquee_due=time.ticks_add(now,1200 if at_end else 50)
        y=34+(self.index-self.page_start)*23
        self.lcd.region(lambda d:self.draw_row(d,entry,self.index,y,self.marquee_offset),12,y,404,22)

    def tick(self):
        for _ in range(512):
            if not self.link.poll.poll(0): break
            self.link.receive()
        while self.link.events:
            self.event(self.link.events.pop(0))
        now=time.ticks_ms()
        if time.ticks_diff(now,self.link.last_seen)>3500:
            self.disconnect(); return
        for key,state in list(self.held.items()):
            if not state[1] and time.ticks_diff(now,state[0])>=HOLD_MS:
                state[1]=True; state[2]=now; self.hold(key)
            elif state[1] and key!='center' and time.ticks_diff(now,state[2])>=120:
                state[2]=now; self.hold(key)
        if self.pending_center is not None and time.ticks_diff(now,self.pending_center)>=DOUBLE_MS:
            action,key=self.pending_action,getattr(self,'pending_key',None)
            self.pending_center=None; self.pending_action=None
            if action=='read' and self.screen=='read': self.start()
            elif action=='book': self.open_book(key)
            elif action=='deck': self.deck_key=key; self.open_deck()
        if self.screen=='read':
            minutes=self.settings.get('sleep_timer',0)
            if minutes and self.running and time.ticks_diff(now,self.opened_at)>=minutes*60000:
                self.pause(); self.home(); return
            if self.running and time.ticks_diff(now,self.due)>=0:
                self.words_read+=1
                self.seconds_read+=self.word_delay/1000
                if self.position>=self.book['total']-1: self.finish()
                else:
                    self.position+=1
                    if self.current()[2] and self.settings.get('chapter_auto_pause',True): self.pause()
                    else: self.schedule(); self.render()
            if self.running and time.ticks_diff(now,self.last_save)>5000: self.save()
        self.scroll_tick(now)

    def step(self):
        try:
            if not self.link.connected:
                self.link.rpc('hello')
                self.link.events=[]
                self.settings=self.link.rpc('settings')
                self.book=None
                self.held={}
                self.home()
            self.tick()
        except Exception as error:
            print('__TEMPO_DIAG__ '+str(error))
            self.running=False; self.held={}; self.pending_center=None; self.pending_action=None
            self.lcd.drop_fonts()
            if not self.link.connected:
                self.disconnect(); time.sleep_ms(250)
            else:
                self.screen='error'; self.lcd.theme(INTERFACE_THEME)
                self.lcd.menu('Could not open content',[str(error)[:50]],-1)

    def run(self):
        while True:
            self.step()
            time.sleep_ms(2)


if __name__=='__main__':
    Tempo().run()
