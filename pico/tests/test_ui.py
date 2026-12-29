"""Native Tk integration checks. Requires a graphical Mac session."""
import json
from pathlib import Path
import sys
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bookmanager as bm
import main as app
from ui import Surface


class InterfaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        for folder in ('books/nested', 'flashcards', 'data'):
            (self.base / folder).mkdir(parents=True)
        self.book = self.base / 'books' / 'long.txt'
        self.book.write_text('%%TEMPO-META%%\nTitle: A Very Long Book Title That Needs To Fit On A Small Screen\nAuthor: Test\n\n\u200cChapter One\n\n' + ' '.join(['before', 'recognition', 'after'] * 100) + '\n\n\u200cChapter Two\n\nFinal words.')
        self.deck = self.base / 'flashcards' / 'example.json'
        self.deck.write_text(json.dumps({'title': 'Example', 'cards': [
            {'front': 'What does RSVP mean?', 'back': 'Rapid serial visual presentation.'},
            {'front': 'A long prompt ' * 40, 'back': 'A very long answer ' * 30}]}))
        (self.base / 'data' / 'stats.json').write_text(json.dumps({
            'total_words_read': 123456789, 'total_seconds_read': 987654321,
            'flashcards_reviewed': 1234567}))
        self.patches = [patch.object(app, 'ROOT', self.base), patch.object(app, 'TOP_LEVEL_MENU_ITEMS', (
            ('Books', self.base/'books'), ('Flashcards', self.base/'flashcards'), ('Stats', None), ('Settings', None), ('Help', None)))]
        for field, name in [('PROGRESS_FILE','progress.json'), ('SETTINGS_FILE','settings.json'),
                            ('STATS_FILE','stats.json'), ('FLASHCARD_SESSIONS_FILE','flashcard_sessions.json')]:
            self.patches.append(patch.object(bm, field, self.base/'data'/name))
        self.patches.append(patch.object(bm, 'DATA_DIR', self.base/'data'))
        for p in self.patches:
            p.start()
        bm.save_progress(self.book.name, 38, 350, 'Classic')
        self.root = tk.Tk()
        self.ui = app.TempoApp(self.root)
        self.root.update()
        self.errors = []
        self.root.report_callback_exception = lambda kind, error, tb: self.errors.append(error)

    def tearDown(self):
        self.ui.cancel_sleep_timer()
        if self.ui.read_job:
            self.root.after_cancel(self.ui.read_job)
        self.root.destroy()
        for p in reversed(self.patches):
            p.stop()
        self.temp.cleanup()

    def check_page(self):
        self.root.update()
        self.assertEqual(self.errors, [])
        canvases = self.ui.content.winfo_children()
        self.assertEqual(len(canvases), 1)
        canvas = canvases[0]
        if self.ui.screen == 'read':
            self.assertTrue(self.ui.status.winfo_ismapped(), 'Reader footer must be visible')
            self.assertGreaterEqual(self.ui.status.winfo_height(), 10)
            self.assertGreater(self.ui.content.winfo_height(), 60)
        if isinstance(canvas, Surface):
            for item in canvas.find_all():
                box = canvas.bbox(item)
                if canvas.type(item) == 'text' and box:
                    self.assertGreaterEqual(box[0], -2, canvas.itemcget(item,'text'))
                    self.assertGreaterEqual(box[1], -2, canvas.itemcget(item,'text'))
                    self.assertLessEqual(box[2], canvas.winfo_width() + 2, canvas.itemcget(item,'text'))
                    self.assertLessEqual(box[3], canvas.winfo_height() + 2, canvas.itemcget(item,'text'))
        return canvas

    def test_pages_fit_all_themes_at_native_and_double_size(self):
        for geometry in ('428x142', '856x284'):
            self.root.geometry(geometry)
            for theme in range(len(app.THEMES)):
                self.ui.theme_index = theme
                self.ui.show_menu()
                self.check_page()
                self.ui.open_menu_folder(self.base/'books')
                self.check_page()
                self.ui.move_menu(2)
                self.check_page()
                self.ui.open_menu_folder(self.base/'flashcards')
                self.check_page()
                self.ui.show_chapters(self.book)
                self.check_page()
                self.ui.show_settings()
                for index in range(len(app.SETTING_SPECS) + 1):
                    self.ui.settings_index = index
                    self.ui.render_settings()
                    self.check_page()
                self.ui.show_stats()
                self.check_page()
                self.ui.show_deck_actions(self.deck)
                self.check_page()
                self.ui.deck_action_index = 1
                self.ui.select_deck_action()
                self.check_page()
                self.ui.start_cards(self.deck)
                self.check_page()
                self.ui.card_flipped = True
                self.ui.render_card()
                self.check_page()
                self.ui.card_index = 1
                self.ui.render_card()
                self.check_page()
                self.ui.cards = []
                self.ui.render_card()
                self.check_page()
                self.ui.start_book(self.book)
                self.ui.theme_index = theme
                self.ui.render_reading()
                self.check_page()
                self.ui.scrolling_preview = True
                self.ui.render_reading()
                self.check_page()
                self.ui.scrolling_preview = False

    def test_help_navigation_and_home_fit(self):
        self.ui.theme_index = 5
        for geometry in ('428x142', '856x284'):
            self.root.geometry(geometry)
            self.ui.show_menu()
            self.root.update()
            self.assertEqual(len(self.ui.menu_items), 6)
            self.ui.menu_index = 5
            self.ui.render_menu()
            self.root.update()
            canvas = self.ui.home_canvas
            for item in canvas.find_withtag('home-5'):
                box = canvas.bbox(item)
                self.assertGreaterEqual(box[1], 0)
                self.assertLessEqual(box[3], canvas.winfo_height())
            self.ui.tap('center')
            self.assertEqual(self.ui.screen, 'help')
            for index in range(len(app.HELP_PAGES)):
                self.assertEqual(self.ui.help_index, index)
                canvas = self.check_page()
                self.assertEqual(canvas.cget('bg'), app.INTERFACE_THEME['bg'])
                for tab, (label, _rows) in enumerate(app.HELP_PAGES):
                    texts = [item for item in canvas.find_withtag(f'help-tab-{tab}')
                             if canvas.type(item) == 'text']
                    self.assertEqual(len(texts), 1)
                    self.assertEqual(canvas.itemcget(texts[0], 'text'), label)
                    expected = canvas.colors['paper' if tab == index else 'muted']
                    self.assertEqual(canvas.itemcget(texts[0], 'fill'), expected)
                self.ui.tap('right')
            self.assertEqual(self.ui.help_index, 0)
            self.ui.tap('left')
            self.assertEqual(self.ui.help_index, len(app.HELP_PAGES)-1)
            self.ui.tap('center')
            self.assertEqual(self.ui.screen, 'menu')
            self.assertEqual(self.ui.menu_index, 5)
            self.ui.tap('center')
            self.ui.hold('center')
            self.assertEqual(self.ui.screen, 'menu')

    def test_book_authors_and_scrolling_name_lifecycle(self):
        other = self.base / 'books' / 'no_author.txt'
        other.write_text('A short book without metadata.')
        entries = dict((path, name) for name, path in self.ui.sorted_book_entries([self.book, other]))
        self.assertTrue(entries[self.book].endswith(' - Test'))
        self.assertEqual(entries[other], 'No Author')
        self.ui.open_menu_folder(self.base / 'books')
        canvas = self.check_page()
        label = next(item for item in canvas.scrolling_labels if item.full_text == entries[self.book])
        self.assertTrue(label.short_text.endswith('…'))
        self.assertFalse(label.started)
        self.assertIsNone(label.job)
        label.set_hovered(True)
        self.assertIsNotNone(label.job)
        self.assertFalse(label.started)  # Hover schedules the dwell; no immediate scroll.
        label._cancel()
        label._begin()
        self.assertEqual(label.itemcget(label.label, 'text'), entries[self.book])
        label._cancel()
        label._advance()
        self.assertGreater(label.offset, 0)
        label._cancel()
        label.offset = label.total_width - label.viewport_width - 1
        label._advance()
        self.assertEqual(label.offset, label.total_width - label.viewport_width)
        self.assertEqual(label.direction, -1)
        label.set_hovered(False)
        self.assertEqual(label.offset, 0)
        self.assertIsNone(label.job)
        self.assertEqual(label.itemcget(label.label, 'text'), label.short_text)
        # Selecting the same row starts a dwell without needing a mouse.
        self.ui.menu_index = next(i for i, (_, path) in enumerate(self.ui.menu_items) if path == self.book)
        self.ui.render_menu()
        canvas = self.check_page()
        selected = next(item for item in canvas.scrolling_labels if item.full_text == entries[self.book])
        self.assertTrue(selected.selected)
        self.assertIsNotNone(selected.job)
        selected.set_hovered(False)
        self.assertIsNotNone(selected.job)
        timer = selected.job
        self.root.geometry('856x284')
        self.root.update()
        self.assertTrue(selected.disposed)
        self.assertIsNone(selected.job)
        with self.assertRaises(tk.TclError):
            self.root.tk.call('after', 'info', timer)
        # Leaving the page destroys scrolling widgets and cancels their jobs.
        labels = list(canvas.scrolling_labels)
        self.ui.show_settings()
        self.check_page()
        self.assertTrue(all(item.disposed and item.job is None for item in labels))

    def test_book_finishes_after_last_word_and_returns_to_its_library(self):
        book = self.base / 'books' / 'nested' / 'ending.txt'
        book.write_text('%%TEMPO-META%%\nTitle: A finished book with a long title that should fit on the completion screen\n\nFirst final.')
        baseline = bm.load_stats()
        self.ui.settings['sleep_timer'] = 15
        self.ui.start_book(book)
        self.ui.theme_index = 5
        sleep_timer = self.ui.sleep_timer_job
        self.ui.resume_reading()
        first_delay = self.ui.last_scheduled_delay
        self.assertTrue(self.ui.reader.running)
        # Simulate the first word's timer expiring; reaching the last word
        # must not finish until that last word has had its own display time.
        self.root.after_cancel(self.ui.read_job)
        self.ui.advance_reading()
        self.assertEqual(self.ui.reader.position, 1)
        self.assertEqual(self.ui.screen, 'read')
        self.assertTrue(self.ui.reader.running)
        final_delay = self.ui.last_scheduled_delay
        self.assertIsNotNone(self.ui.read_job)
        self.root.after_cancel(self.ui.read_job)
        self.ui.advance_reading()
        self.assertEqual(self.ui.screen, 'finished')
        self.assertEqual(bm.load_book_status(book.name), 'finished')
        self.assertFalse(self.ui.reader.running)
        self.assertIsNone(self.ui.read_job)
        self.assertIsNone(self.ui.sleep_timer_job)
        self.assertIsNone(self.ui.pending_center_tap)
        with self.assertRaises(tk.TclError):
            self.root.tk.call('after', 'info', sleep_timer)
        self.assertEqual(bm.load_progress(book.name), (1, 300, 'ORP Night'))
        stats = bm.load_stats()
        self.assertEqual(stats['total_words_read'] - baseline['total_words_read'], 2)
        self.assertAlmostEqual(stats['total_seconds_read'] - baseline['total_seconds_read'],
                               first_delay + final_delay, places=5)
        for geometry in ('428x142', '856x284'):
            self.root.geometry(geometry)
            canvas = self.check_page()
            self.assertEqual(canvas.cget('bg'), app.INTERFACE_THEME['bg'])
            self.assertFalse(self.ui.status.winfo_ismapped())
            self.assertTrue(canvas.find_withtag('back-to-library'))
        self.ui.advance_reading()  # A stale callback cannot count the final word again.
        self.ui.finish_book()
        self.ui.tap('left')
        self.ui.tap('right')
        self.assertEqual(bm.load_stats(), stats)
        self.assertEqual(self.ui.screen, 'finished')
        self.ui.tap('center')
        self.check_page()
        self.assertEqual(self.ui.screen, 'menu')
        self.assertEqual(self.ui.menu_path, book.parent)
        self.assertEqual(self.ui.menu_items[self.ui.menu_index][1], book)

    def test_single_word_book_finishes_once_and_hold_center_returns_to_library(self):
        book = self.base / 'books' / 'one.txt'
        book.write_text('End.')
        baseline = bm.load_stats()['total_words_read']
        self.ui.start_book(book)
        self.ui.resume_reading()
        self.assertEqual(self.ui.screen, 'read')
        self.root.after_cancel(self.ui.read_job)
        self.ui.advance_reading()
        self.check_page()
        self.assertEqual(self.ui.screen, 'finished')
        self.assertEqual(self.ui.reader.position, 0)
        self.assertEqual(bm.load_stats()['total_words_read'], baseline + 1)
        self.ui.advance_reading()
        self.assertEqual(bm.load_stats()['total_words_read'], baseline + 1)
        self.ui.hold('center')
        self.check_page()
        self.assertEqual(self.ui.screen, 'menu')
        self.assertEqual(self.ui.menu_path, book.parent)

    def test_library_states_preview_finish_and_reread(self):
        book = self.base / 'books' / 'states.txt'
        book.write_text('First second last.')
        self.assertEqual(bm.load_book_status(book.name), 'unread')
        self.ui.start_book(book)
        self.ui.stop_reading()  # Merely previewing the first word is still unread.
        self.assertEqual(bm.load_book_status(book.name), 'unread')
        self.ui.resume_reading()
        self.ui.pause_reading()
        self.assertEqual(self.ui.reader.position, 0)
        self.assertEqual(bm.load_book_status(book.name), 'in_progress')
        self.ui.reader.position = len(self.ui.reader.words) - 1
        self.ui.resume_reading()
        self.root.after_cancel(self.ui.read_job)
        self.ui.advance_reading()
        self.assertEqual(bm.load_book_status(book.name), 'finished')
        self.assertEqual(self.ui.book_progress_fraction(book), 1)
        self.ui.return_to_menu()
        self.assertEqual(self.ui.resume_book['path'], self.book)  # Skip the finished book.
        self.ui.start_book(book)
        self.assertEqual(self.ui.reader.position, 0)  # Ready to reread.
        self.ui.stop_reading()
        self.assertEqual(bm.load_book_status(book.name), 'finished')
        self.ui.resume_reading()
        self.ui.pause_reading()
        self.assertEqual(bm.load_book_status(book.name), 'in_progress')

    def test_status_sorting_badges_and_persisted_sort(self):
        paths = [self.base / 'books' / name for name in ('alpha.txt', 'beta.txt', 'gamma.txt')]
        for path in paths:
            path.write_text('One two three four.')
        bm.save_progress(paths[1].name, 0, 300, 'Classic', started=True)
        bm.save_progress(paths[2].name, 3, 300, 'Night', finished=True)
        self.ui.book_sort_mode = 'in_progress'
        self.assertEqual([p for _, p in self.ui.sorted_book_entries(paths)], [paths[1], paths[0], paths[2]])
        self.ui.book_sort_mode = 'finished'
        self.assertEqual([p for _, p in self.ui.sorted_book_entries(paths)], [paths[2], paths[1], paths[0]])
        self.ui.book_sort_mode = 'recent'
        self.ui.open_menu_folder(self.base / 'books')
        self.ui.menu_index = 1
        self.ui.select_menu()
        self.assertEqual(self.ui.book_sort_mode, 'in_progress')
        self.assertEqual(bm.load_settings()['book_sort_mode'], 'in_progress')
        self.ui.select_menu()
        self.assertEqual(self.ui.book_sort_mode, 'finished')
        self.assertEqual(bm.load_settings()['book_sort_mode'], 'finished')
        for path, status in zip(paths, ('Unread', 'In progress', 'Finished')):
            self.ui.menu_index = next(i for i, (_, p) in enumerate(self.ui.menu_items) if p == path)
            self.ui.render_menu()
            canvas = self.check_page()
            badges = [i for i in canvas.find_withtag('book-status')
                      if f'row-{self.ui.menu_index}' in canvas.gettags(i)]
            self.assertEqual(len(badges), 1)
            self.assertEqual(canvas.itemcget(badges[0], 'text'), status)
        self.assertEqual(self.ui.book_progress_fraction(paths[0]), 0)
        self.assertEqual(self.ui.book_progress_fraction(paths[2]), 1)

    def test_legacy_progress_and_existing_save_api_remain_compatible(self):
        bm.PROGRESS_FILE.write_text(json.dumps({
            'old.txt': {'position': 12, 'wpm': 400, 'theme': 'Night', 'last_read': 1},
            'preview.txt': {'position': 0, 'wpm': 300, 'theme': 'Classic', 'last_read': 2},
        }))
        self.assertEqual(bm.load_book_status('old.txt'), 'in_progress')
        self.assertEqual(bm.load_book_status('preview.txt'), 'unread')
        self.assertEqual(bm.load_book_status('new.txt'), 'unread')
        self.assertEqual(bm.load_progress('old.txt'), (12, 400, 'Night'))
        bm.save_progress('old.txt', 12, 450, 'ORP')
        self.assertEqual(bm.load_book_status('old.txt'), 'in_progress')
        bm.save_progress('old.txt', 12, 450, 'ORP', finished=True)
        bm.save_progress('old.txt', 12, 500, 'ORP Night')
        self.assertEqual(bm.load_book_status('old.txt'), 'finished')
        self.assertEqual(bm.load_progress('old.txt'), (12, 500, 'ORP Night'))

    def test_font_size_defaults_persist_and_are_independent(self):
        indexes = {spec['key']: i + 1 for i, spec in enumerate(app.SETTING_SPECS)}
        self.assertEqual(self.ui.menu_font_scale(), 1)
        self.ui.start_book(self.book)
        self.ui.reader.words = ['Word']
        self.ui.reader.position = 0
        self.ui.render_reading()
        canvas = self.check_page()
        word = next(i for i in canvas.find_all() if canvas.type(i) == 'text' and canvas.itemcget(i, 'text') == 'Word')
        original_size = app.tkfont.Font(font=canvas.itemcget(word, 'font')).cget('size')
        self.ui.show_settings()
        self.ui.settings_index = indexes['menu_font_size']
        self.ui.select_setting()
        self.assertEqual(self.ui.settings['menu_font_size'], 14)
        self.assertEqual(bm.load_settings()['menu_font_size'], 14)
        self.ui.screen = 'read'
        self.ui.render_reading()
        canvas = self.check_page()
        word = next(i for i in canvas.find_all() if canvas.type(i) == 'text' and canvas.itemcget(i, 'text') == 'Word')
        self.assertEqual(app.tkfont.Font(font=canvas.itemcget(word, 'font')).cget('size'), original_size)
        self.ui.show_settings()
        self.ui.settings_index = indexes['reading_font_size']
        self.ui.select_setting()
        self.assertEqual(self.ui.settings['reading_font_size'], 30)
        saved = bm.load_settings()
        self.assertEqual((saved['menu_font_size'], saved['reading_font_size']), (14, 30))
        self.ui.screen = 'read'
        self.ui.render_reading()
        canvas = self.check_page()
        word = next(i for i in canvas.find_all() if canvas.type(i) == 'text' and canvas.itemcget(i, 'text') == 'Word')
        new_size = app.tkfont.Font(font=canvas.itemcget(word, 'font')).cget('size')
        self.assertGreater(abs(new_size), abs(original_size))
        self.assertEqual(self.ui.menu_font_scale(), 14 / 12)

    def test_font_size_extremes_fit_compact_and_enlarged_windows(self):
        for geometry in ('428x142', '856x284'):
            self.root.geometry(geometry)
            for size in (min(app.MENU_FONT_SIZES), max(app.MENU_FONT_SIZES)):
                self.ui.settings['menu_font_size'] = size
                self.ui.show_menu()
                self.root.update()
                canvas = self.ui.home_canvas
                for item in canvas.find_all():
                    box = canvas.bbox(item)
                    self.assertGreaterEqual(box[0], 0)
                    self.assertGreaterEqual(box[1], 0)
                    self.assertLessEqual(box[2], canvas.winfo_width())
                    self.assertLessEqual(box[3], canvas.winfo_height())
                hero = canvas.find_withtag('home-0')
                self.assertLess(canvas.bbox(hero[2])[3], canvas.bbox(hero[3])[1])
                self.ui.open_menu_folder(self.base/'books')
                self.check_page()
                self.ui.show_settings()
                for i in range(len(app.SETTING_SPECS) + 1):
                    self.ui.settings_index = i
                    self.ui.render_settings()
                    self.check_page()
                self.ui.show_help()
                for i in range(len(app.HELP_PAGES)):
                    self.ui.help_index = i
                    self.ui.render_help()
                    self.check_page()
                self.ui.show_stats()
                self.check_page()
                self.ui.start_cards(self.deck)
                self.check_page()
                self.ui.card_index = 1
                self.ui.render_card()
                self.check_page()
                self.ui.cards = []
                self.ui.render_card()
                self.check_page()
                self.ui.screen = 'finished'
                self.ui.render_book_finished()
                self.check_page()
                for reading_size in (min(app.READING_FONT_SIZES), max(app.READING_FONT_SIZES)):
                    self.ui.settings['reading_font_size'] = reading_size
                    self.ui.start_book(self.book)
                    self.check_page()
                    self.ui.scrolling_preview = True
                    self.ui.render_reading()
                    self.check_page()
                    self.ui.scrolling_preview = False

    def test_controls_and_save_behavior(self):
        self.ui.open_menu_folder(self.base/'books')
        self.ui.menu_index = 1
        previous = self.ui.book_sort_mode
        self.ui.select_menu()
        self.assertNotEqual(self.ui.book_sort_mode, previous)
        self.ui.show_settings()
        self.ui.settings_index = 2
        self.ui.select_setting()
        self.assertEqual(bm.load_settings()['default_wpm'], self.ui.settings['default_wpm'])
        self.ui.show_chapters(self.book)
        self.ui.chapter_index = 2
        self.ui.select_chapter()
        self.assertEqual(self.ui.reader.position, self.ui.chapter_items[2][0])
        self.ui.pause_reading()
        self.assertEqual(bm.load_progress(self.book.name)[0], self.ui.reader.position)
        self.ui.start_cards(self.deck)
        self.ui.tap('center')
        self.assertTrue(self.ui.card_flipped)
        self.ui.tap('right')
        self.assertEqual(len(self.ui.cards), 2)
        self.assertEqual(self.ui.card_index, 1)
        self.ui.tap('left')
        self.assertEqual(len(self.ui.cards), 1)
        self.ui.show_deck_actions(self.deck)
        self.ui.deck_action_index = 1
        self.ui.select_deck_action()
        self.assertEqual(self.ui.screen, 'deck_reset_confirm')
        self.ui.deck_action_index = 0
        self.ui.select_deck_reset_confirmation()
        self.assertEqual(len(bm.load_flashcard_session(self.deck, [])[0]), 1)

    def test_show_book_title_defaults_off_and_setting_persists(self):
        self.ui.start_book(self.book)
        canvas = self.check_page()
        self.assertFalse(canvas.find_withtag('book-title'))
        index = next(i + 1 for i, spec in enumerate(app.SETTING_SPECS)
                     if spec['key'] == 'show_book_title')
        self.ui.show_settings()
        self.ui.settings_index = index
        self.ui.select_setting()
        self.assertTrue(bm.load_settings()['show_book_title'])
        for geometry in ('428x142', '856x284'):
            self.root.geometry(geometry)
            for theme in (0, 5):
                self.ui.start_book(self.book)
                self.ui.theme_index = theme
                self.ui.render_reading()
                canvas = self.check_page()
                title = canvas.find_withtag('book-title')
                self.assertEqual(len(title), 1)
                self.assertEqual(canvas.itemcget(title[0], 'text'),
                                 canvas.ellipsis(self.ui.book_title, 10, 396))
                self.assertEqual(canvas.itemcget(title[0], 'fill'), canvas.colors['muted'])
        self.ui.show_settings()
        self.ui.settings_index = index
        self.ui.select_setting()
        self.assertFalse(bm.load_settings()['show_book_title'])
        self.ui.start_book(self.book)
        self.assertFalse(self.check_page().find_withtag('book-title'))

    def test_running_reader_only_accepts_center_pause(self):
        self.ui.start_book(self.book)
        self.ui.reader.running = True
        speed = self.ui.reader.wpm
        position = self.ui.reader.position
        theme = self.ui.theme_index
        for button in ('left', 'right'):
            self.ui.tap(button)
            self.ui.hold(button)
            self.ui.press(button)
            self.assertFalse(self.ui.held[button])
        self.ui.hold('center')
        self.assertEqual(self.ui.reader.wpm, speed)
        self.assertEqual(self.ui.reader.position, position)
        self.assertEqual(self.ui.theme_index, theme)
        self.assertTrue(self.ui.reader.running)
        self.assertEqual(self.ui.screen, 'read')
        self.assertFalse(self.ui.hold_jobs)
        # A side button pressed while running stays ignored after pausing.
        self.ui.tap('center')
        self.assertFalse(self.ui.reader.running)
        self.ui.release('left')
        self.ui.release('right')
        self.assertEqual(self.ui.reader.wpm, speed)
        self.ui.tap('right')
        self.assertEqual(self.ui.reader.wpm, speed + 25)
        self.ui.tap('left')
        self.assertEqual(self.ui.reader.wpm, speed)
        self.ui.hold('right')
        self.assertEqual(self.ui.reader.position, position + 10)
        self.ui.hold('left')
        self.assertEqual(self.ui.reader.position, position)

    def test_reading_theme_does_not_recolor_interface(self):
        self.ui.start_book(self.book)
        # Double-center still changes the reader from Classic to Night.
        self.ui.paused_center_tap()
        self.ui.paused_center_tap()
        self.check_page()
        self.assertEqual(self.ui.theme_index, 1)
        night = app.THEMES[1]['bg']
        self.assertEqual(self.root.cget('bg'), night)
        self.assertEqual(self.ui.page_surface.cget('bg'), night)
        self.assertEqual(self.ui.status.cget('bg'), night)
        self.ui.return_to_menu()
        self.check_page()
        cream = app.INTERFACE_THEME['bg']
        self.assertEqual(self.root.cget('bg'), cream)
        self.assertEqual(self.ui.home_canvas.cget('bg'), cream)
        self.assertEqual(bm.load_progress(self.book.name)[2], 'Night')
        pages = (
            lambda: self.ui.open_menu_folder(self.base/'books'),
            lambda: self.ui.open_menu_folder(self.base/'flashcards'),
            lambda: self.ui.show_chapters(self.book),
            self.ui.show_settings,
            self.ui.show_stats,
            lambda: self.ui.show_deck_actions(self.deck),
            lambda: self.ui.start_cards(self.deck),
        )
        for render in pages:
            render()
            canvas = self.check_page()
            self.assertEqual(self.root.cget('bg'), cream)
            self.assertEqual(canvas.cget('bg'), cream)
            self.assertEqual(canvas.colors['ink'], app.INTERFACE_THEME['fg'])
            self.assertEqual(canvas.colors['accent'], app.INTERFACE_THEME['accent'])
            self.assertEqual(self.ui.theme_index, 1)
        self.ui.show_deck_actions(self.deck)
        self.ui.deck_action_index = 1
        self.ui.select_deck_action()
        self.assertEqual(self.check_page().cget('bg'), cream)
        # Reopening the book restores its saved Night theme, including chrome.
        self.ui.start_book(self.book)
        self.check_page()
        self.assertEqual(self.ui.theme_index, 1)
        self.assertEqual(self.root.cget('bg'), night)
        self.assertEqual(self.ui.page_surface.cget('bg'), night)
        self.assertEqual(self.ui.status.cget('bg'), night)

    def test_long_reader_words_fit_and_orp_is_highlighted(self):
        self.ui.start_book(self.book)
        self.ui.reader.words = ['pneumonoultramicroscopicsilicovolcanoconiosis']
        self.ui.reader.position = 0
        self.ui.theme_index = 4
        self.ui.render_reading()
        canvas = self.check_page()
        accents = [i for i in canvas.find_all() if canvas.type(i) == 'text'
                   and canvas.itemcget(i,'fill') == app.THEMES[4]['accent']]
        self.assertEqual(len(accents), 1)
        word = self.ui.reader.words[0]
        self.assertEqual(canvas.itemcget(accents[0],'text'), word[self.ui.orp_index(word)])


if __name__ == '__main__':
    unittest.main()
