"""Mac content/storage service for the approved hardware snapshot (protocol 2)."""
from pathlib import Path
import unicodedata
import bisect

import bookmanager as bm
from reader import RSVPReader
from device.config import BOOK_SORT_LABELS, SETTING_SPECS

ROOT = Path(__file__).resolve().parent


def screen_text(text):
    text = str(text).replace('\u200b', '').replace('\u200c', '')
    for old, new in [('’', "'"), ('‘', "'"), ('“', '"'), ('”', '"'), ('—', '-'), ('–', '-'), ('…', '...'), ('←', '<'), ('→', '>'), ('›', '>'), ('·', '|')]:
        text = text.replace(old, new)
    return unicodedata.normalize('NFKD', text).encode('ascii', 'replace').decode('ascii')


class LibraryService:
    def __init__(self, root=ROOT):
        self.root = Path(root).resolve()
        self.book = None
        self.cards = None
        self.settings = bm.load_settings()
        self.stats = bm.load_stats()
        self.counts = {}

    def path(self, key, category):
        base = (self.root / category).resolve()
        path = (base / key).resolve()
        if not path.is_relative_to(base):
            raise ValueError('Path is outside the library')
        return path

    def progress(self):
        return bm.read_json(bm.PROGRESS_FILE) if bm.PROGRESS_FILE.exists() else {}

    def record(self, path, records=None):
        records = self.progress() if records is None else records
        key = str(path.relative_to(self.root / 'books'))
        return records.get(key, records.get(path.name, {}))

    @staticmethod
    def status(record):
        if record.get('finished', False):
            return 'finished'
        return 'in_progress' if record.get('started', record.get('position', 0) > 0) else 'unread'

    def count(self, path):
        stat = path.stat()
        key = (str(path), stat.st_size, stat.st_mtime_ns)
        if key not in self.counts:
            self.counts[key] = bm.book_word_count(path)
        return self.counts[key]

    def fraction(self, path, record):
        if self.status(record) == 'finished':
            return 1
        if self.status(record) == 'unread':
            return 0
        return max(0, min(1, record.get('position', 0) / max(1, self.count(path))))

    def book_entry(self, path, records):
        title, author = bm.peek_book_meta(path)
        record = self.record(path, records)
        return {'kind': 'book', 'name': screen_text(f'{title} - {author}' if author else title),
                'key': str(path.relative_to(self.root / 'books')), 'dir': False,
                'title': screen_text(title), 'status': self.status(record),
                '_title': title.casefold(), '_author': (author or '').casefold(),
                '_recent': record.get('last_read', 0)}

    def handle(self, op, args):
        if op == 'state':
            return {}  # Local USB diagnostic, used only by opt-in board tests.
        if op == 'hello':
            return {'version': 2}
        if op == 'home':
            records = self.progress()
            candidates = [(self.record(p, records).get('last_read', 0), p)
                          for p in (self.root/'books').rglob('*.txt')
                          if self.status(self.record(p, records)) == 'in_progress']
            resume = None
            if candidates:
                _, path = max(candidates, key=lambda item: item[0])
                entry = self.book_entry(path, records)
                record = self.record(path, records)
                resume = {'key': entry['key'], 'title': entry['title'],
                          'progress': self.fraction(path, record), 'wpm': record.get('wpm', 300)}
            return {'resume': resume}
        if op == 'list':
            category = args.get('category', 'books')
            if category not in ('books', 'flashcards'):
                raise ValueError('Unknown library')
            folder = self.path(args.get('folder', ''), category)
            base = self.root / category
            entries = [{'kind': 'back', 'name': 'Back', 'dir': True,
                        'key': str(folder.parent.relative_to(base)) if folder != base else ''}]
            if category == 'books':
                entries.append({'kind': 'sort', 'name': 'Sort by', 'dir': False,
                                'key': '', 'detail': BOOK_SORT_LABELS.get(self.settings.get('book_sort_mode'), BOOK_SORT_LABELS['recent'])[6:]})
            files = []
            records = self.progress()
            for path in sorted(folder.iterdir(), key=lambda p: p.name.casefold()):
                if path.is_dir() and path.resolve().is_relative_to(base):
                    entries.append({'kind': 'folder', 'name': screen_text(path.name),
                                    'key': str(path.relative_to(base)), 'dir': True, 'detail': 'Folder'})
                elif path.suffix == ('.txt' if category == 'books' else '.json'):
                    if category == 'books':
                        files.append(self.book_entry(path, records))
                    else:
                        files.append({'kind': 'deck', 'name': screen_text(bm.read_json(path).get('title',path.stem)),
                                      'key': str(path.relative_to(base)), 'dir': False})
            mode = self.settings.get('book_sort_mode', 'recent')
            if category == 'books':
                if mode == 'author':
                    files.sort(key=lambda e: (not bool(e['_author']), e['_author'], e['_title']))
                elif mode == 'title':
                    files.sort(key=lambda e: e['_title'])
                elif mode in ('in_progress', 'finished'):
                    order = ('in_progress','unread','finished') if mode == 'in_progress' else ('finished','in_progress','unread')
                    files.sort(key=lambda e: (order.index(e['status']), -e['_recent'], e['_title']))
                else:
                    files.sort(key=lambda e: (-e['_recent'], e['_title']))
            entries.extend(files)
            start = max(0,int(args.get('start',0)))
            limit = max(1,min(5,int(args.get('limit',4))))
            selected = None
            if args.get('focus'):
                selected = next((i for i,e in enumerate(entries) if e.get('key') == args['focus'] and e.get('kind') == 'book'),0)
                start = (selected // limit) * limit
            page = entries[start:start+limit]
            for entry in page:
                if entry['kind'] == 'book':
                    path = self.path(entry['key'],'books')
                    entry['progress'] = self.fraction(path,self.record(path,records))
                for key in list(entry):
                    if key.startswith('_'):
                        del entry[key]
            return {'entries': page, 'total':len(entries), 'start':start, 'selected':selected if selected is not None else start}
        if op == 'sort':
            modes = list(BOOK_SORT_LABELS)
            current = self.settings.get('book_sort_mode','recent')
            self.settings['book_sort_mode'] = modes[(modes.index(current)+1)%len(modes)] if current in modes else 'recent'
            bm.save_settings(self.settings)
            return {'mode':self.settings['book_sort_mode']}
        if op == 'open':
            path = self.path(args['key'],'books')
            words,title,author,ends,chapters = bm.load_book(path)
            record = self.record(path)
            state = self.status(record)
            position = 0 if state == 'finished' else record.get('position',0)
            self.book = {'key':str(path.relative_to(self.root/'books')), 'words':words,
                         'chapters':chapters, 'chapter_positions':[p for p,_ in chapters]}
            self.pacing = RSVPReader(words,paragraph_ends=ends)
            return {'key':self.book['key'], 'title':screen_text(title), 'total':len(words),
                    'position':max(0,min(int(position),len(words)-1)),
                    'wpm':max(25,min(1000,int(record.get('wpm',self.settings.get('default_wpm',300))))),
                    'theme':record.get('theme') or self.settings.get('default_theme','Classic'),
                    'started':state!='unread', 'finished':state=='finished', 'chapters':len(chapters)}
        if op == 'chunk':
            if not self.book:
                raise ValueError('Open a book first')
            start = max(0,int(args['start']))
            result = []
            positions = self.book['chapter_positions']
            for index in range(start,min(start+40,len(self.book['words']))):
                self.pacing.position = index
                result.append([screen_text(self.book['words'][index]), self.pacing.pause_multiplier(),
                               index in positions, bisect.bisect_right(positions,index)])
            return {'start':start,'words':result}
        if op == 'save':
            if self.book:
                position = max(0,min(int(args['position']),len(self.book['words'])-1))
                bm.save_progress(self.book['key'],position,int(args['wpm']),args['theme'],
                                 started=args.get('started'),finished=args.get('finished'))
            return {}
        if op == 'chapters':
            chapters = self.book['chapters'] if self.book else []
            entries = [{'kind':'back','name':'Back','position':None}]+[
                {'kind':'chapter','position':p,'name':screen_text(t)} for p,t in chapters]
            start=max(0,int(args.get('start',0))); limit=max(1,min(5,int(args.get('limit',4))))
            return {'entries':entries[start:start+limit],'total':len(entries)}
        if op == 'settings':
            if 'values' in args:
                for spec in SETTING_SPECS:
                    key=spec['key']
                    if key in args['values'] and args['values'][key] in spec['options']:
                        self.settings[key]=args['values'][key]
                bm.save_settings(self.settings)
            return self.settings
        if op == 'stats':
            self.stats['total_words_read'] += max(0,int(args.get('words',0)))
            self.stats['total_seconds_read'] += max(0,float(args.get('seconds',0)))
            bm.save_stats(self.stats)
            return self.stats
        if op == 'deck_info':
            path=self.path(args['key'],'flashcards')
            cards,title=bm.load_cards(path)
            metrics=bm.load_flashcard_metrics(path,default_total=len(cards))
            return dict(metrics,title=screen_text(title))
        if op == 'deck':
            path=self.path(args['key'],'flashcards')
            cards,title=bm.load_cards(path)
            self.deck_path=path
            if args.get('reset'):
                bm.reset_flashcard_session(path)
            self.cards,self.card_index=bm.load_flashcard_session(path,cards)
            self.card_total=len(cards)
            self.deck_title=screen_text(title)
            return self.card_data()
        if op == 'card':
            if self.cards:
                if args['known']:
                    self.cards.pop(self.card_index)
                else:
                    self.card_index+=1
                self.card_index=self.card_index%len(self.cards) if self.cards else 0
                bm.save_flashcard_session(self.deck_path,self.cards,self.card_index,self.card_total)
                bm.record_flashcard_result()
                self.stats=bm.load_stats()
            return self.card_data()
        raise ValueError('Unknown operation: '+op)

    def card_data(self):
        card=self.cards[self.card_index] if self.cards else {'front':'Deck complete!','back':''}
        return {'title':self.deck_title,'remaining':len(self.cards),
                'front':screen_text(card['front']),'back':screen_text(card['back'])}
