"""Mac prototype for the three-button Pico RSVP reader.

Keyboard controls mirror the physical buttons: Left/A, Space/Enter/S, and
Right/D. Hold a key or the matching on-screen button for the hold actions.
"""

import tkinter as tk
from tkinter import font as tkfont
from pathlib import Path

from bookmanager import (
    book_word_count,
    load_book,
    load_cards,
    load_flashcard_session,
    load_flashcard_metrics,
    load_last_read,
    load_book_status,
    load_progress,
    load_settings,
    load_stats,
    peek_book_meta,
    record_flashcard_result,
    reset_flashcard_session,
    save_progress,
    save_flashcard_session,
    save_settings,
    save_stats,
)
from reader import RSVPReader
from ui import Surface, UI_FONT, blend, rounded_rectangle


ROOT = Path(__file__).parent
TOP_LEVEL_MENU_ITEMS = (
    ("Books", ROOT / "books"),
    ("Flashcards", ROOT / "flashcards"),
    ("Stats", None),
    ("Settings", None),
    ("Help", None),
)
# Sentinel used as the "path" of the sort-order row in a book listing — not
# a real Path, so every place that unpacks (name, path) from menu_items must
# check for it before calling Path-only methods like is_dir().
SORT_TOGGLE_PATH = "__sort__"
BOOK_SORT_LABELS = {
    "author": "Sort: Author A-Z",
    "title": "Sort: Title A-Z",
    "recent": "Sort: Recently Read",
    "in_progress": "Sort: In progress first",
    "finished": "Sort: Finished first",
}
BOOK_STATUS_LABELS = {"unread": "Unread", "in_progress": "In progress", "finished": "Finished"}
HOLD_MS = 500
REPEAT_MS = 200
SEEK_INITIAL_REPEAT_MS = 350
SEEK_MIN_REPEAT_MS = 80
SEEK_ACCELERATION_MS = 15

THEMES = (
    {"name": "Classic", "bg": "#f7f4ed", "fg": "#202020", "accent": "#c02a2a"},
    {"name": "Night", "bg": "#1d2025", "fg": "#e8edf2", "accent": "#75c7ff"},
    {"name": "Sepia", "bg": "#eee0c0", "fg": "#4a3520", "accent": "#8b3f22"},
    {"name": "Focus", "bg": "#101010", "fg": "#f5f5f5", "accent": "#f2c94c", "single_word": True},
    {"name": "ORP", "bg": "#f7f7f7", "fg": "#202020", "accent": "#d62f2f", "single_word": True, "orp": True},
    {"name": "ORP Night", "bg": "#000000", "fg": "#ffffff", "accent": "#ff4b4b", "single_word": True, "orp": True},
)

# The interface has its own fixed palette. Reader theme changes must never
# recolor Home, libraries, settings, stats, chapter lists or flashcards.
INTERFACE_THEME = {"name": "Cream", "bg": "#f7f4ed", "fg": "#202020", "accent": "#c02a2a"}

MENU_FONT_SIZES = (10, 12, 14, 16)
READING_FONT_SIZES = (18, 22, 26, 30, 34, 38, 42)

SETTING_SPECS = (
    {
        "key": "chapter_auto_pause",
        "label": "Pause at chapters",
        "options": (True, False),
        "format": lambda value: "On" if value else "Off",
    },
    {
        "key": "default_wpm",
        "label": "Default speed",
        "options": (150, 200, 250, 300, 350, 400, 450, 500),
        "format": lambda value: f"{value} WPM",
    },
    {
        "key": "default_theme",
        "label": "Default reading theme",
        "options": tuple(theme["name"] for theme in THEMES),
        "format": lambda value: value,
    },
    {
        "key": "sleep_timer",
        "label": "Sleep timer",
        "options": (0, 15, 30, 45, 60, 90),
        "format": lambda value: "Off" if value == 0 else f"{value} min",
    },
    {
        "key": "progress_display",
        "label": "Progress shown as",
        "options": ("words", "percent"),
        "format": lambda value: "Words" if value == "words" else "Percent",
    },
    {
        "key": "show_book_title",
        "label": "Show book title while reading",
        "options": (False, True),
        "format": lambda value: "On" if value else "Off",
    },
    {
        "key": "menu_font_size",
        "label": "Menu font size",
        "options": MENU_FONT_SIZES,
        "default": 12,
        "format": lambda value: f"{value} px",
    },
    {
        "key": "font_family",
        "label": "Reading font face",
        "options": ("Helvetica", "Courier", "Georgia", "Menlo"),
        "format": lambda value: value,
    },
    {
        "key": "reading_font_size",
        "label": "Reading font size",
        "options": READING_FONT_SIZES,
        "default": 26,
        "format": lambda value: f"{value} px",
    },
)


HELP_PAGES = (
    ("Menu", (
        ("Left / Right", "Move Selection"),
        ("Center", "Open or Select"),
        ("Double Center", "Book chapters / deck actions"),
        ("Hold Center", "Quit from a menu"),
    )),
    ("Reading", (
        ("Center", "Pause / Continue"),
    )),
    ("Paused", (
        ("Left / Right", "Increase / decrease wpm"),
        ("Center", "Continue"),
        ("Double Center", "Change reading theme"),
        ("Hold Center", "Back to menu"),
    )),
    ("Flashcards", (
        ("Left", "Mark card as known"),
        ("Right", "Keep card in pile"),
        ("Center", "Flip card / show answer"),
        ("Hold Center", "back to menu"),
    )),
)


class TempoApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Tempo RSVP Reader")
        self.root.geometry("428x142")
        self.root.minsize(428, 142)

        self.did_hold = {
            "left": False,
            "center": False,
            "right": False,
        }
        self.theme_index = 0
        self.settings = load_settings()
        self.settings_index = 0
        self.book_sort_mode = self.settings.get("book_sort_mode", "recent")
        if self.book_sort_mode not in BOOK_SORT_LABELS:
            self.book_sort_mode = "recent"
        self.screen = "menu"
        self.menu_items = []
        self.menu_index = 0
        self.menu_path = None
        self.reader = None
        self.book_path = None
        self.book_title = None
        self.book_author = None
        self.book_started = False
        self.book_finished = False
        self.chapters = []
        self.chapter_titles_by_position = {}
        self.chapter_book_path = None
        self.chapter_items = []
        self.chapter_index = 0
        self.pending_words_read = 0
        self.pending_seconds_read = 0.0
        self.last_scheduled_delay = 0.0
        self.sleep_timer_job = None
        self.cards = []
        self.card_index = 0
        self.card_flipped = False
        self.card_deck_path = None
        self.card_total_cards = 0
        self.deck_action_path = None
        self.deck_action_index = 0
        self.held = {"left": False, "center": False, "right": False}
        self.hold_jobs = {}
        self.repeat_jobs = {}
        self.pending_release_jobs = {}
        self.seek_repeat_count = {"left": 0, "right": 0}
        self.read_job = None
        self.pending_center_tap = None
        self.scrolling_preview = False

        self.title_label = tk.Label(root, font=(UI_FONT, -15, "bold"))
        self.content = tk.Frame(root)
        self.status = tk.Label(root, font=(UI_FONT, -9), anchor="w", padx=16, pady=0)
        self.controls = tk.Frame(root)
        self.set_chrome_visible(title=True, status=True)

        controls = self.controls
        self.buttons = {}
        # for name, text in (("left", "LEFT"), ("center", "CENTER"), ("right", "RIGHT")):
        #     button = tk.Button(controls, text=text, width=16, height=2)
        #     button.pack(side="left", padx=8)
        #     button.bind("<ButtonPress-1>", lambda event, key=name: self.press(key))
        #     button.bind("<ButtonRelease-1>", lambda event, key=name: self.release(key))
        #     self.buttons[name] = button

        self.bind_keys()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.show_menu()

    def set_chrome_visible(self, title, status):
        # pack_forget() followed by a later pack() re-adds a widget at the
        # END of the packing order rather than its old spot, which silently
        # breaks the top-to-bottom layout. Always unpack everything and
        # rebuild the order from scratch so it's never order-dependent.
        for widget in (self.title_label, self.content, self.status, self.controls):
            widget.pack_forget()
        if title:
            self.title_label.pack(pady=(20, 4))
        self.content.pack(expand=True, fill="both", padx=0)
        if status:
            self.status.pack(fill="x", pady=(0, 6))
        # The desktop prototype is keyboard-driven until physical buttons are
        # connected. Do not reserve screen space for an empty button frame.
        if getattr(self, "buttons", {}):
            self.controls.pack(pady=(0, 20))

    def bind_keys(self):
        bindings = {"left": ("<Left>", "<a>", "<A>"), "center": ("<space>", "<Return>", "<s>", "<S>"), "right": ("<Right>", "<d>", "<D>")}
        for name, keys in bindings.items():
            for key in keys:
                self.root.bind(key, lambda event, name=name: self.key_press(name))
                self.root.bind(key.replace("<", "<KeyRelease-"), lambda event, name=name: self.key_release(name))

    def key_press(self, button):
        # The OS auto-repeats a held key as rapid fake release/press pairs.
        # If a release is still pending when the next press arrives, it's
        # just repeat noise for the same hold, not a real release.
        pending = self.pending_release_jobs.pop(button, None)
        if pending:
            self.root.after_cancel(pending)
            return "break"
        if not self.held[button]:
            self.press(button)
        return "break"

    def key_release(self, button):
        self.pending_release_jobs[button] = self.root.after(20, lambda: self.finish_release(button))
        return "break"

    def finish_release(self, button):
        self.pending_release_jobs.pop(button, None)
        self.release(button)

    def press(self, button):
        # Ignore gestures that begin on a side button while words are running.
        # They must not become speed/seek actions if Center pauses mid-gesture.
        if self.screen == "read" and self.reader.running and button != "center":
            return
        if self.held[button]:
            return

        self.held[button] = True
        if button in self.seek_repeat_count:
            self.seek_repeat_count[button] = 0
        self.hold_jobs[button] = self.root.after(HOLD_MS, lambda: self.start_hold(button))

    def release(self, button):
        if not self.held[button]:
            return
        self.held[button] = False
        job = self.hold_jobs.pop(button, None)

        if job:
            self.root.after_cancel(job)

        # Only perform a tap if a hold never happened
        if not self.did_hold[button]:
            self.tap(button)

        self.did_hold[button] = False
        if job := self.repeat_jobs.pop(button, None):
            self.root.after_cancel(job)
        if button in self.seek_repeat_count:
            self.seek_repeat_count[button] = 0
        if button in ("left", "right") and self.scrolling_preview:
            self.scrolling_preview = False
            self.render_reading()

    def start_hold(self, button):
        self.hold_jobs.pop(button, None)

        if self.held[button]:
            self.did_hold[button] = True
            self.hold(button)

    def repeat(self, button):
        if self.held[button]:
            self.hold(button)

    def tap(self, button):
        if self.screen == "menu":
            if button == "left":
                self.move_menu(-1)
            elif button == "right":
                self.move_menu(1)
            elif self.selected_menu_book_path() or self.selected_menu_flashcard_path():
                self.menu_center_tap()
            else:
                self.select_menu()
        elif self.screen == "help":
            if button in ("left", "right"):
                self.help_index = (self.help_index + (-1 if button == "left" else 1)) % len(HELP_PAGES)
                self.render_help()
            else:
                self.leave_help()
        elif self.screen == "finished":
            if button == "center":
                self.back_to_library()
        elif self.screen == "chapters":
            if button == "left":
                self.move_chapters(-1)
            elif button == "right":
                self.move_chapters(1)
            else:
                self.select_chapter()
        elif self.screen == "deck_actions":
            if button == "left":
                self.move_deck_actions(-1)
            elif button == "right":
                self.move_deck_actions(1)
            else:
                self.select_deck_action()
        elif self.screen == "deck_reset_confirm":
            if button == "left":
                self.move_deck_actions(-1)
            elif button == "right":
                self.move_deck_actions(1)
            else:
                self.select_deck_reset_confirmation()
        elif self.screen == "settings":
            if button == "left":
                self.move_settings(-1)
            elif button == "right":
                self.move_settings(1)
            else:
                self.select_setting()
        elif self.screen == "stats":
            self.screen = "menu"
            self.render_menu()
        elif self.screen == "read":
            if self.reader.running:
                if button == "center":
                    self.pause_reading()
            else:
                if button == "left":
                    self.reader.decrease_speed()
                elif button == "right":
                    self.reader.increase_speed()
                else:
                    self.paused_center_tap()
                self.render_reading()
        elif self.screen == "cards":
            if button == "left":
                self.next_card(known=True)
            elif button == "right":
                self.next_card(known=False)
            else:
                self.card_flipped = not self.card_flipped
                self.render_card()

    def hold(self, button):
        if button == "center" and self.pending_center_tap:
            self.root.after_cancel(self.pending_center_tap)
            self.pending_center_tap = None
        if self.screen == "finished":
            if button == "center":
                self.back_to_library()
            return
        if self.screen == "menu" and button == "center":
            self.root.destroy()
            return
        if self.screen == "help" and button == "center":
            self.leave_help()
            return
        if self.screen == "chapters" and button == "center":
            self.screen = "menu"
            self.render_menu()
            return
        if self.screen in ("deck_actions", "deck_reset_confirm") and button == "center":
            self.screen = "menu"
            self.render_menu()
            return
        if self.screen == "settings" and button == "center":
            self.screen = "menu"
            self.render_menu()
            return
        if self.screen == "stats" and button == "center":
            self.screen = "menu"
            self.render_menu()
            return
        if self.screen == "read":
            if self.reader.running:
                return
            if button == "center" and not self.reader.running:
                self.return_to_menu()
                return
            if button == "left":
                self.reader.move(-10)
            elif button == "right":
                self.reader.move(10)
            if button in ("left", "right") and not self.reader.running:
                self.scrolling_preview = True
            self.render_reading()
        elif self.screen == "cards" and button == "center":
            self.return_to_menu()
            return
        if self.held[button]:
            interval = REPEAT_MS
            if self.screen == "read" and not self.reader.running and button in self.seek_repeat_count:
                interval = max(
                    SEEK_MIN_REPEAT_MS,
                    SEEK_INITIAL_REPEAT_MS - self.seek_repeat_count[button] * SEEK_ACCELERATION_MS,
                )
                self.seek_repeat_count[button] += 1
            self.repeat_jobs[button] = self.root.after(interval, lambda: self.repeat(button))

    def clear_content(self):
        for widget in self.content.winfo_children():
            widget.destroy()

    def show_menu(self):
        self.stop_reading()
        self.screen = "menu"
        self.menu_path = None
        self.prepare_home_menu()
        self.menu_index = 0
        self.render_menu()

    def prepare_home_menu(self):
        """Find the latest saved book once per home visit, not every redraw."""
        self.resume_book = None
        candidates = []
        for path in sorted((ROOT / "books").rglob("*.txt")):
            try:
                if load_book_status(path.name) != "in_progress":
                    continue
                last_read = load_last_read(path.name)
                if isinstance(last_read, (int, float)) and last_read > 0:
                    candidates.append((last_read, path))
            except (OSError, ValueError, TypeError):
                continue
        for _last_read, path in sorted(candidates, key=lambda entry: entry[0], reverse=True):
            try:
                title, _author = peek_book_meta(path)
                total = book_word_count(path)
                if not total:
                    continue
                position, wpm, _theme = load_progress(path.name)
                position = max(0, min(int(position), total - 1))
                self.resume_book = {
                    "path": path, "title": title,
                    "fraction": position / total, "wpm": int(wpm),
                }
                break
            except (OSError, ValueError, TypeError):
                continue
        hero = ("Continue reading", self.resume_book["path"]) if self.resume_book else ("Browse books", ROOT / "books")
        self.menu_items = (hero,) + TOP_LEVEL_MENU_ITEMS

    @staticmethod
    def blend_color(foreground, background, amount):
        return blend(foreground, background, amount)

    def menu_font_scale(self):
        size = self.settings.get('menu_font_size', 12)
        return (size if size in MENU_FONT_SIZES else 12) / 12

    def render_home_menu(self):
        self.apply_theme()
        canvas = tk.Canvas(self.content, highlightthickness=0, bd=0,
                           bg=self.active_theme()["bg"])
        canvas.pack(fill="both", expand=True)
        self.home_canvas = canvas
        canvas.bind("<Configure>", lambda _event: self.draw_home_menu(canvas))
        self.draw_home_menu(canvas)

    def draw_home_menu(self, canvas):
        """Draw the Resume first layout at its native 428 by 142 proportions."""
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width <= 1 or height <= 1:
            return  # Configure will redraw once the canvas has its real size.
        scale = min(width / 428, height / 142)
        ox = (width - 428 * scale) / 2
        # Fill the window with a centered 122px menu group and 10px margins.
        oy = (height - 122 * scale) / 2 - 10 * scale
        text_scale = self.menu_font_scale()
        theme = self.active_theme()
        paper, ink = theme["bg"], theme["fg"]
        soft = self.blend_color(ink, paper, 0.07)
        canvas.configure(bg=paper)

        def text(x, y, value, size, color=ink, anchor="w", weight="normal", tag=()):
            return canvas.create_text(ox + x * scale, oy + y * scale,
                text=value, anchor=anchor, fill=color,
                font=(UI_FONT, -max(1, round(size * scale * text_scale)), weight), tags=tag)

        def panel(x, y, w, h, color, radius=5, tag=()):
            rounded_rectangle(canvas, ox + x * scale, oy + y * scale,
                              w * scale, h * scale, color, radius * scale, tag)

        active = self.menu_index == 0
        hero_bg, hero_fg = (ink, paper) if active else (soft, ink)
        hero_muted = self.blend_color(hero_fg, hero_bg, 0.76)
        panel(8, 10, 258, 122, hero_bg, radius=6, tag="home-0")
        text(22, 28, "CONTINUE READING" if self.resume_book else "YOUR NEXT GOOD READ",
             9, hero_muted, tag="home-0")
        title = self.resume_book["title"] if self.resume_book else "Ready when you are."
        title_size = 20
        while title_size > 1:
            title_font = tkfont.Font(family=UI_FONT, size=-max(1, round(title_size * scale * text_scale)))
            title_lines = self.wrap_flashcard_text(title, title_font, 232 * scale)
            if min(2, len(title_lines)) * title_font.metrics('linespace') <= 52 * scale:
                break
            title_size -= 1
        if len(title_lines) > 2:
            last = title_lines[1]
            while last and title_font.measure(last + "…") > 232 * scale:
                last = last[:-1]
            title_lines = [title_lines[0], last + "…"]
        text(22, 40, "\n".join(title_lines), title_size, hero_fg, anchor="nw", tag="home-0")
        if self.resume_book:
            meta = f'{self.resume_book["fraction"]:.0%} complete · {self.resume_book["wpm"]} WPM'
            action = "Continue →"
        else:
            meta, action = "Choose a book from your library", "Browse books →"
        text(22, 102, meta, 11, hero_muted, tag="home-0")
        text(251, 121, action, 11, hero_fg, anchor="e", tag="home-0")
        if self.resume_book:
            panel(22, 120, 104, 2, self.blend_color(hero_fg, hero_bg, 0.22), radius=1, tag="home-0")
            fraction = self.resume_book["fraction"]
            if fraction > 0:
                panel(22, 120, max(2, 104 * fraction), 2, hero_fg, radius=1, tag="home-0")
        row_gap = 3
        row_height = (122 - row_gap * (len(TOP_LEVEL_MENU_ITEMS) - 1)) / len(TOP_LEVEL_MENU_ITEMS)
        nav_size = 15
        while nav_size > 1:
            nav_font = tkfont.Font(family=UI_FONT, size=-max(1, round(nav_size * scale * text_scale)))
            if nav_font.metrics('linespace') <= (row_height - 2) * scale:
                break
            nav_size -= 1
        for index, (label, _path) in enumerate(TOP_LEVEL_MENU_ITEMS, start=1):
            y = 10 + (index - 1) * (row_height + row_gap)
            selected = self.menu_index == index
            tag = f"home-{index}"
            panel(276, y, 144, row_height, ink if selected else paper, radius=4, tag=tag)
            text(288, y + row_height / 2, label, nav_size, paper if selected else ink, tag=tag)
            if selected:
                text(408, y + row_height / 2, "›", nav_size, paper, anchor="e", tag=tag)
        for index in range(len(self.menu_items)):
            canvas.tag_bind(f"home-{index}", "<Button-1>",
                            lambda _event, selected=index: self.activate_home_item(selected))

    def activate_home_item(self, index):
        if self.pending_center_tap:
            self.root.after_cancel(self.pending_center_tap)
            self.pending_center_tap = None
        self.menu_index = index
        self.select_menu()

    def render_list_page(self, title, rows, selected, index_attr, on_select, summary=None):
        """One shared list layout for libraries, chapters, settings and actions."""
        self.clear_content()
        self.set_chrome_visible(title=False, status=False)
        self.apply_theme()
        count = len(rows)
        visible = 3 if summary else 4
        start = min(max(0, selected - visible // 2), max(0, count - visible))
        def draw(surface):
            surface.header(title, f"{selected + 1} / {count}" if count else "")
            if summary:
                surface.text(16, 39, summary, 10, 'muted', width=396)
            top = 53 if summary else 34
            for offset, index in enumerate(range(start, min(count, start + visible))):
                row = rows[index]
                y = top + offset * 23
                active = index == selected
                tag = f'row-{index}'
                surface.panel(12, y, 404, 22, 'ink' if active else 'paper', radius=4, tag=tag)
                color = 'paper' if active else 'ink'
                detail_color = 'paper' if active else 'muted'
                label_width = 228 if 'status' in row else 298 if 'progress' in row else 245 if row.get('detail') else 365
                if row.get('scroll_name'):
                    surface.scrolling_text(24, y + 11, row['label'], label_width, active, tag,
                        lambda i=index: self.activate_list_row(i, index_attr, on_select))
                else:
                    surface.text(24, y + 11, row['label'], 12, color, width=label_width, tag=tag)
                if 'progress' in row:
                    if 'status' in row:
                        surface.text(322, y + 11, row['status'], 9, detail_color,
                                     anchor='e', width=62, tag=(tag, 'book-status'))
                    surface.progress(339, y + 10, 52, row['progress'], color,
                                     blend(surface.color(color), surface.color('ink' if active else 'paper'), .2), tag=tag)
                elif row.get('detail'):
                    surface.text(391, y + 11, row['detail'], 11, detail_color,
                                 anchor='e', width=112, tag=tag)
                if active:
                    surface.text(405, y + 11, '›', 13, color, anchor='e', tag=tag)
                surface.bind_action(tag, lambda i=index: self.activate_list_row(i, index_attr, on_select))
            if not count:
                surface.text(24, 75, 'Nothing here yet.', 14, 'muted')
        self.page_surface = Surface(self.content, self.active_theme(), draw, text_scale=self.menu_font_scale())

    def activate_list_row(self, index, index_attr, on_select):
        if self.pending_center_tap:
            self.root.after_cancel(self.pending_center_tap)
            self.pending_center_tap = None
        setattr(self, index_attr, index)
        on_select()

    def render_menu(self):
        if self.menu_path is None:
            self.clear_content()
            self.set_chrome_visible(title=False, status=False)
            self.render_home_menu()
        else:
            self.render_book_list()

    def render_book_list(self):
        is_books = self.menu_path.is_relative_to(ROOT / 'books')
        base = ROOT / ('books' if is_books else 'flashcards')
        title = ('Books' if is_books else 'Flashcards') if self.menu_path == base else self.menu_path.name.replace('_', ' ')
        rows = []
        for name, path in self.menu_items:
            row = {'label': name.removeprefix('📁 ')}
            if name == '← Back':
                row['label'] = 'Back'
                row['detail'] = '←'
            elif path == SORT_TOGGLE_PATH:
                row['label'] = 'Sort by'
                row['detail'] = BOOK_SORT_LABELS[self.book_sort_mode].removeprefix('Sort: ')
            elif isinstance(path, Path) and path.is_dir():
                row['detail'] = 'Folder'
            elif is_books and isinstance(path, Path):
                row['progress'] = self.book_progress_fraction(path)
                row['status'] = BOOK_STATUS_LABELS[load_book_status(path.name)]
                row['scroll_name'] = True
            rows.append(row)
        self.render_list_page(title, rows, self.menu_index, 'menu_index', self.select_menu)

    def move_menu(self, amount):
        if self.pending_center_tap:
            self.root.after_cancel(self.pending_center_tap)
            self.pending_center_tap = None
        self.menu_index = (self.menu_index + amount) % len(self.menu_items)
        self.render_menu()

    def select_menu(self):
        name, path = self.menu_items[self.menu_index]
        if name == "← Back":
            if self.menu_path in (ROOT / "books", ROOT / "flashcards"):
                self.show_menu()
                return
            else:
                self.open_menu_folder(path)
            self.menu_index = 0
            self.render_menu()
        elif path == SORT_TOGGLE_PATH:
            self.cycle_book_sort()
        elif name == "Help":
            self.show_help()
        elif name == "Settings":
            self.show_settings()
        elif name == "Stats":
            self.show_stats()
        elif path.is_dir():
            self.open_menu_folder(path)
        elif (ROOT / "books") in path.parents:
            self.start_book(path)
        else:
            self.start_cards(path)

    def selected_menu_book_path(self):
        """The path of the currently highlighted menu row, if (and only if)
        it's an actual book file — not a folder, "Back", the sort toggle,
        or a flashcard deck.
        """
        if not self.menu_items:
            return None
        name, path = self.menu_items[self.menu_index]
        if name == "← Back" or not isinstance(path, Path) or path.is_dir():
            return None
        if (ROOT / "books") in path.parents:
            return path
        return None

    def selected_menu_flashcard_path(self):
        """Return the selected deck path only when a JSON flashcard deck is selected."""
        if not self.menu_items:
            return None
        name, path = self.menu_items[self.menu_index]
        if name == "← Back" or not isinstance(path, Path) or path.is_dir():
            return None
        if (ROOT / "flashcards") in path.parents:
            return path
        return None

    def menu_center_tap(self):
        """A second Center tap opens actions for the selected book or deck."""
        if self.pending_center_tap:
            self.root.after_cancel(self.pending_center_tap)
            self.pending_center_tap = None
            book_path = self.selected_menu_book_path()
            deck_path = self.selected_menu_flashcard_path()
            if book_path:
                self.show_chapters(book_path)
            elif deck_path:
                self.show_deck_actions(deck_path)
            return
        self.pending_center_tap = self.root.after(300, self.menu_single_tap)

    def menu_single_tap(self):
        self.pending_center_tap = None
        if self.screen == "menu":
            self.select_menu()

    def show_chapters(self, path):
        _words, _title, _author, _paragraph_ends, chapters = load_book(path)
        if not chapters:
            return
        self.chapter_book_path = path
        self.chapter_items = [(None, "← Back")] + chapters
        self.chapter_index = 0
        self.screen = "chapters"
        self.render_chapters()

    def render_chapters(self):
        rows = [{'label': title if position is not None else 'Back',
                 'detail': f'Word {position + 1:,}' if position is not None else '←'}
                for position, title in self.chapter_items]
        self.render_list_page('Chapters', rows, self.chapter_index,
                              'chapter_index', self.select_chapter)

    def move_chapters(self, amount):
        self.chapter_index = (self.chapter_index + amount) % len(self.chapter_items)
        self.render_chapters()

    def select_chapter(self):
        word_index, _title = self.chapter_items[self.chapter_index]
        if word_index is None:
            self.screen = "menu"
            self.render_menu()
            return
        self.start_book(self.chapter_book_path, start_position=word_index)

    def deck_action_rows(self):
        if self.screen == "deck_reset_confirm":
            return ("Cancel", "Reset deck")
        return ("Resume deck", "Reset deck", "← Back")

    def show_deck_actions(self, path):
        self.deck_action_path = path
        self.deck_action_index = 0
        self.screen = "deck_actions"
        self.render_deck_actions("Deck actions")

    def render_deck_actions(self, heading):
        if self.screen == 'deck_actions':
            deck_cards, _title = load_cards(self.deck_action_path)
            metrics = load_flashcard_metrics(self.deck_action_path, default_total=len(deck_cards))
            rate = metrics['mastered'] * 100 // metrics['total'] if metrics['total'] else 0
            summary = f"{metrics['mastered']} mastered · {metrics['remaining']} remaining · {rate}% complete"
            on_select = self.select_deck_action
        else:
            summary = "Reset this deck's saved progress and start again?"
            on_select = self.select_deck_reset_confirmation
        rows = [{'label': label.removeprefix('← ')} for label in self.deck_action_rows()]
        self.render_list_page(heading, rows, self.deck_action_index, 'deck_action_index',
                              on_select, summary=summary)

    def move_deck_actions(self, amount):
        self.deck_action_index = (self.deck_action_index + amount) % len(self.deck_action_rows())
        heading = "Reset this deck?" if self.screen == "deck_reset_confirm" else "Deck actions"
        self.render_deck_actions(heading)

    def select_deck_action(self):
        action = self.deck_action_rows()[self.deck_action_index]
        if action == "Resume deck":
            self.start_cards(self.deck_action_path)
        elif action == "Reset deck":
            self.deck_action_index = 0
            self.screen = "deck_reset_confirm"
            self.render_deck_actions("Reset this deck?")
        else:
            self.screen = "menu"
            self.render_menu()

    def select_deck_reset_confirmation(self):
        if self.deck_action_rows()[self.deck_action_index] == "Reset deck":
            reset_flashcard_session(self.deck_action_path)
            self.start_cards(self.deck_action_path)
        else:
            self.deck_action_index = 0
            self.screen = "deck_actions"
            self.render_deck_actions("Deck actions")

    def show_help(self):
        self.screen = 'help'
        self.help_index = 0
        self.render_help()

    def leave_help(self):
        self.screen = 'menu'
        self.render_menu()

    def render_help(self):
        self.clear_content()
        self.set_chrome_visible(title=False, status=False)
        self.apply_theme()
        rows = HELP_PAGES[self.help_index][1]
        def draw(surface):
            gap = 6
            tab_width = (404 - gap * (len(HELP_PAGES) - 1)) / len(HELP_PAGES)
            for index, (label, _rows) in enumerate(HELP_PAGES):
                x = 12 + index * (tab_width + gap)
                selected = index == self.help_index
                tag = f'help-tab-{index}'
                surface.panel(x, 8, tab_width, 22, 'ink' if selected else 'paper',
                              radius=4, tag=tag)
                surface.text(x + tab_width / 2, 19, label, 12,
                             'paper' if selected else 'muted', anchor='center',
                             width=tab_width - 12, tag=tag)
                surface.bind_action(tag, lambda i=index: self.activate_list_row(i, 'help_index', self.render_help))
            for index, (key, action) in enumerate(rows):
                y = 34 + index * 23
                surface.panel(12, y, 404, 22, radius=4)
                surface.text(24, y + 11, key, 12, width=145)
                surface.text(404, y + 11, action, 11, 'muted', anchor='e', width=228)
        self.page_surface = Surface(self.content, self.active_theme(), draw, text_scale=self.menu_font_scale())

    def show_settings(self):
        self.settings_index = 0
        self.screen = "settings"
        self.render_settings()

    def render_settings(self):
        rows = [{'label': 'Back', 'detail': '←'}]
        for spec in SETTING_SPECS:
            value = self.settings.get(spec['key'], spec.get('default', spec['options'][0]))
            rows.append({'label': spec['label'], 'detail': spec['format'](value)})
        self.render_list_page('Settings', rows, self.settings_index,
                              'settings_index', self.select_setting)

    def move_settings(self, amount):
        self.settings_index = (self.settings_index + amount) % (len(SETTING_SPECS) + 1)
        self.render_settings()

    def select_setting(self):
        if self.settings_index == 0:
            self.screen = "menu"
            self.render_menu()
            return
        spec = SETTING_SPECS[self.settings_index - 1]
        options = spec["options"]
        current = self.settings.get(spec["key"], spec.get("default", options[0]))
        current_option_index = options.index(current) if current in options else 0
        self.settings[spec["key"]] = options[(current_option_index + 1) % len(options)]
        save_settings(self.settings)
        self.render_settings()

    def show_stats(self):
        self.screen = "stats"
        self.render_stats()

    def render_stats(self):
        self.clear_content()
        self.set_chrome_visible(title=False, status=False)
        self.apply_theme()
        stats = load_stats()
        words = stats.get('total_words_read', 0) + self.pending_words_read
        hours = (stats.get('total_seconds_read', 0) + self.pending_seconds_read) / 3600
        reviewed = stats.get('flashcards_reviewed', 0)
        def draw(surface):
            surface.header('Stats', 'LIFETIME')
            metrics = ((f'{hours:.1f}', 'READING HOURS'), (f'{words:,}', 'WORDS READ'),
                       (f'{reviewed:,}', 'CARDS REVIEWED'))
            for index, (value, label) in enumerate(metrics):
                x = 12 + index * 138
                surface.panel(x, 35, 128, 82, radius=6)
                size = 24
                while size > 10 and surface.font(size).measure(value) > 104 * surface.scale:
                    size -= 1
                surface.text(x + 12, 69, value, size)
                surface.text(x + 12, 99, label, 8, 'muted')
        self.page_surface = Surface(self.content, self.active_theme(), draw, text_scale=self.menu_font_scale())

    def open_menu_folder(self, path, keep_index=False):
        self.menu_path = path
        entries = [("← Back", path.parent)]
        is_books = path.is_relative_to(ROOT / "books")
        if is_books:
            entries.append((BOOK_SORT_LABELS[self.book_sort_mode], SORT_TOGGLE_PATH))
        entries.extend((f"📁 {entry.name}", entry) for entry in sorted(path.iterdir()) if entry.is_dir())
        pattern = "*.txt" if is_books else "*.json"
        book_files = list(path.glob(pattern))
        if is_books:
            entries.extend(self.sorted_book_entries(book_files))
        else:
            entries.extend((entry.stem.replace("_", " ").title(), entry) for entry in sorted(book_files))
        self.menu_items = entries
        if not keep_index:
            self.menu_index = 0
        self.render_menu()

    def sorted_book_entries(self, book_files):
        books = []
        for entry_path in book_files:
            title, author = peek_book_meta(entry_path)
            last_read = load_last_read(entry_path.name)
            status = load_book_status(entry_path.name)
            books.append((entry_path, title, author, last_read, status))

        if self.book_sort_mode == "recent":
            books.sort(key=lambda book: -book[3])
        elif self.book_sort_mode == "author":
            books.sort(key=lambda book: (book[2] is None, (book[2] or "").lower(), book[1].lower()))
        elif self.book_sort_mode in ("in_progress", "finished"):
            statuses = (("in_progress", "unread", "finished") if self.book_sort_mode == "in_progress"
                        else ("finished", "in_progress", "unread"))
            books.sort(key=lambda book: (statuses.index(book[4]), -book[3], book[1].lower()))
        else:  # "title"
            books.sort(key=lambda book: book[1].lower())

        return [(f"{title} - {author}" if author else title, entry_path)
                for entry_path, title, author, _last_read, _status in books]

    def cycle_book_sort(self):
        modes = list(BOOK_SORT_LABELS)
        next_index = (modes.index(self.book_sort_mode) + 1) % len(modes)
        self.book_sort_mode = modes[next_index]
        self.settings["book_sort_mode"] = self.book_sort_mode
        save_settings(self.settings)
        self.open_menu_folder(self.menu_path, keep_index=True)

    def book_progress_fraction(self, path):
        status = load_book_status(path.name)
        if status == "finished":
            return 1
        if status == "unread":
            return 0
        position, _wpm, _theme = load_progress(path.name)
        total = book_word_count(path)
        return max(0, min(1, position / total)) if total else 0

    def start_book(self, path, start_position=None):
        words, title, author, paragraph_ends, chapters = load_book(path)
        default_wpm = self.settings.get("default_wpm", 300)
        position, wpm, saved_theme = load_progress(path.name, default_wpm=default_wpm)
        state = load_book_status(path.name)
        self.book_started = state != "unread"
        self.book_finished = state == "finished"
        # Opening a finished book prepares a reread. Keep its Finished badge
        # until playback actually starts, rather than clearing it on preview.
        if self.book_finished and start_position is None:
            position = 0
        if start_position is not None:
            position = start_position
        theme_name = saved_theme or self.settings.get("default_theme", THEMES[0]["name"])
        self.theme_index = next(
            (index for index, theme in enumerate(THEMES) if theme["name"] == theme_name), 0
        )
        self.reader = RSVPReader(words, wpm=wpm, position=position, paragraph_ends=paragraph_ends)
        self.chapters = chapters
        self.chapter_titles_by_position = dict(chapters)
        self.book_path = path
        self.book_title = title
        self.book_author = author
        self.screen = "read"
        self.set_chrome_visible(title=False, status=True)
        self.render_reading()
        self.status.config(
            text=f"Paused  •  {self.reader.wpm} WPM ({self.remaining_time_text()})"
            f"  •  {self.progress_text()}"
        )
        self.schedule_sleep_timer()

    def schedule_sleep_timer(self):
        self.cancel_sleep_timer()
        minutes = self.settings.get("sleep_timer", 0)
        if minutes:
            self.sleep_timer_job = self.root.after(minutes * 60 * 1000, self.sleep_timer_fired)

    def cancel_sleep_timer(self):
        if self.sleep_timer_job:
            self.root.after_cancel(self.sleep_timer_job)
            self.sleep_timer_job = None

    def sleep_timer_fired(self):
        self.sleep_timer_job = None
        self.close()

    def render_reading(self):
        self.clear_content()
        self.set_chrome_visible(title=False, status=True)
        self.apply_theme()
        if self.scrolling_preview:
            self.status.config(text=f'Seeking · {self.progress_text()}')
        else:
            state = 'Reading' if self.reader.running else 'Paused'
            self.status.config(text=f'{state} · {self.reader.wpm} WPM · {self.remaining_time_text()} · {self.progress_text()}')
        self.page_surface = Surface(self.content, self.active_theme(), self.draw_reading_surface, height=126)
        self.root.update_idletasks()

    def draw_reading_surface(self, surface):
        if self.settings.get('show_book_title', False) and self.book_title:
            surface.text(214, 14, self.book_title, 10, 'muted', anchor='center',
                         width=396, tag='book-title')
        word_y = surface.design_height / 2
        theme = self.active_theme()
        family = self.settings.get('font_family', UI_FONT)
        center = self.reader.position
        word = self.reader.words[center]
        pivot = self.orp_index(word)
        requested_size = self.settings.get('reading_font_size', 26)
        size = requested_size if requested_size in READING_FONT_SIZES else 26
        while size > 1:
            measure = surface.font(size, family)
            if theme.get('orp') and not self.scrolling_preview:
                half = measure.measure(word[pivot]) / 2
                fits = max(measure.measure(word[:pivot]) + half,
                           measure.measure(word[pivot + 1:]) + half) <= 196 * surface.scale
            else:
                fits = measure.measure(word) <= 396 * surface.scale
            if fits:
                break
            size -= 1
        measure = surface.font(size, family)
        width = measure.measure(word) / surface.scale
        context_size = min(round(size * 14 / 26), size)
        context_font = surface.font(context_size, family)
        if self.scrolling_preview:
            preview = [word]
            first = center
            for radius in range(4, 0, -1):
                start = max(0, center - radius)
                end = min(len(self.reader.words), center + radius + 1)
                candidate = self.reader.words[start:end]
                total = sum((measure if start + i == center else context_font).measure(w)
                            for i, w in enumerate(candidate)) + context_font.measure(' ') * (len(candidate) - 1)
                if total <= 396 * surface.scale:
                    preview, first = candidate, start
                    break
            total = sum((measure if first + i == center else context_font).measure(w)
                        for i, w in enumerate(preview)) + context_font.measure(' ') * (len(preview) - 1)
            x = (428 - total / surface.scale) / 2
            for index, item in enumerate(preview):
                focused = first + index == center
                surface.text(x, word_y, item, size if focused else context_size,
                             'accent' if focused else 'muted', family=family)
                x += ((measure if focused else context_font).measure(item) + context_font.measure(' ')) / surface.scale
            return
        if not theme.get('single_word') and 0 < center < len(self.reader.words) - 1:
            left, right = self.reader.words[center - 1:center + 2:2]
            left_width = context_font.measure(left) / surface.scale
            right_width = context_font.measure(right) / surface.scale
            left_x, right_x = 214 - width / 2 - 18, 214 + width / 2 + 18
            if left_x - left_width >= 16 and right_x + right_width <= 412:
                surface.text(left_x, word_y, left, context_size, 'muted', anchor='e', family=family)
                surface.text(right_x, word_y, right, context_size, 'muted', family=family)
        if theme.get('orp'):
            half = measure.measure(word[pivot]) / surface.scale / 2
            surface.text(214 - half, word_y, word[:pivot], size, anchor='e', family=family)
            surface.text(214, word_y, word[pivot], size, 'accent', anchor='center', family=family)
            surface.text(214 + half, word_y, word[pivot + 1:], size, family=family)
        else:
            surface.text(214, word_y, word, size, anchor='center', family=family)

    def progress_text(self):
        total = len(self.reader.words)
        position = self.reader.position + 1
        if self.settings.get("progress_display", "words") == "percent":
            progress = f"{position * 100 // total}%"
        else:
            progress = f"{position}/{total}"
        chapter = self.chapter_position_text()
        if chapter:
            return f"Ch {chapter}  •  {progress}"
        return progress

    def chapter_position_text(self):
        if not self.chapters:
            return None
        current = 0
        for index, (word_index, _title) in enumerate(self.chapters):
            if word_index > self.reader.position:
                break
            current = index + 1
        return f"{current}/{len(self.chapters)}"

    def remaining_time_text(self):
        words_remaining = len(self.reader.words) - self.reader.position
        seconds = (words_remaining * 60 + self.reader.wpm - 1) // self.reader.wpm
        if seconds < 60:
            return "<1 min left"
        minutes, seconds = divmod(seconds, 60)
        if minutes < 60:
            return f"{minutes}m left"
        hours, minutes = divmod(minutes, 60)
        return f"{hours}h {minutes:02d}m left"

    @staticmethod
    def orp_index(word):
        """Return the character index used as the word's recognition point."""
        letters = [index for index, character in enumerate(word) if character.isalpha()]
        if not letters:
            return 0
        letter_count = len(letters)
        if letter_count == 1:
            position = 0
        elif letter_count <= 5:
            position = 1
        elif letter_count <= 9:
            position = 2
        elif letter_count <= 13:
            position = 3
        else:
            position = 4
        return letters[min(position, letter_count - 1)]

    def paused_center_tap(self):
        """A second center tap while paused changes the reading theme."""
        if self.pending_center_tap:
            self.root.after_cancel(self.pending_center_tap)
            self.pending_center_tap = None
            self.theme_index = (self.theme_index + 1) % len(THEMES)
            self.render_reading()
            self.status.config(text=f"Paused  •  Theme: {THEMES[self.theme_index]['name']}")
        else:
            self.pending_center_tap = self.root.after(300, self.resume_from_paused)

    def resume_from_paused(self):
        self.pending_center_tap = None
        if self.screen == "read" and not self.reader.running:
            self.resume_reading()

    def resume_reading(self):
        self.book_started = True
        self.book_finished = False
        self.reader.running = True
        self.read_tick()

    def pause_reading(self):
        self.reader.running = False
        self.stop_reading()
        self.render_reading()
        self.status.config(
            text=f"Paused  •  {self.reader.wpm} WPM ({self.remaining_time_text()})"
            f"  •  {self.progress_text()}"
        )

    def read_tick(self):
        if not self.reader.running:
            return
        self.render_reading()
        self.last_scheduled_delay = self.reader.delay()
        self.read_job = self.root.after(int(self.last_scheduled_delay * 1000), self.advance_reading)

    def advance_reading(self):
        self.read_job = None
        if not self.reader.running:
            return
        # The word we're leaving behind was on screen for last_scheduled_delay
        # seconds — that's the real, pacing-aware time to credit as "read".
        self.pending_words_read += 1
        self.pending_seconds_read += self.last_scheduled_delay
        self.book_started = True
        self.book_finished = False
        if self.reader.position == len(self.reader.words) - 1:
            self.finish_book()
            return
        self.reader.move(1)
        if self.settings.get("chapter_auto_pause", True) and self.reader.position in self.chapter_titles_by_position:
            self.pause_for_chapter()
            return
        self.read_tick()

    def finish_book(self):
        if self.screen == "finished":
            return
        self.reader.running = False
        self.book_started = True
        self.book_finished = True
        self.scrolling_preview = False
        if self.pending_center_tap:
            self.root.after_cancel(self.pending_center_tap)
            self.pending_center_tap = None
        self.cancel_sleep_timer()
        self.stop_reading()
        self.screen = "finished"
        self.render_book_finished()

    def render_book_finished(self):
        self.clear_content()
        self.set_chrome_visible(title=False, status=False)
        self.apply_theme()
        def draw(surface):
            surface.text(214, 43, 'Book finished', 24, anchor='center')
            surface.text(214, 72, self.book_title or '', 12, 'muted',
                         anchor='center', width=396)
            surface.panel(104, 96, 220, 30, 'ink', radius=5, tag='back-to-library')
            surface.text(214, 111, 'Back to library', 13, 'paper',
                         anchor='center', tag='back-to-library')
            surface.bind_action('back-to-library', self.back_to_library)
        self.page_surface = Surface(self.content, self.active_theme(), draw, text_scale=self.menu_font_scale())

    def back_to_library(self):
        self.screen = "menu"
        folder = self.book_path.parent if self.book_path else ROOT / "books"
        if not folder.is_dir():
            folder = ROOT / "books"
        self.open_menu_folder(folder)
        self.menu_index = next((index for index, (_name, path) in enumerate(self.menu_items)
                                if path == self.book_path), 0)
        self.render_menu()

    def pause_for_chapter(self):
        self.reader.running = False
        self.flush_stats()
        title = self.chapter_titles_by_position[self.reader.position]
        self.render_reading()
        self.status.config(
            text=f"Chapter: {title}  •  {self.reader.wpm} WPM ({self.remaining_time_text()})"
        )

    def flush_stats(self):
        if self.pending_words_read == 0 and self.pending_seconds_read == 0:
            return
        stats = load_stats()
        stats["total_words_read"] = stats.get("total_words_read", 0) + self.pending_words_read
        stats["total_seconds_read"] = stats.get("total_seconds_read", 0) + self.pending_seconds_read
        save_stats(stats)
        self.pending_words_read = 0
        self.pending_seconds_read = 0.0

    def stop_reading(self):
        if self.read_job:
            self.root.after_cancel(self.read_job)
            self.read_job = None
        self.flush_stats()
        if self.reader and self.book_path:
            save_progress(
                self.book_path.name,
                self.reader.position,
                self.reader.wpm,
                THEMES[self.theme_index]["name"],
                started=self.book_started or self.reader.position > 0,
                finished=self.book_finished,
            )
        if self.reader:
            self.reader.running = False

    def return_to_menu(self):
        self.cancel_sleep_timer()
        self.save_current_flashcard_session()
        self.show_menu()

    def close(self):
        self.cancel_sleep_timer()
        self.stop_reading()
        self.save_current_flashcard_session()
        self.root.destroy()

    def start_cards(self, path):
        deck_cards, title = load_cards(path)
        self.cards, self.card_index = load_flashcard_session(path, deck_cards)
        self.card_deck_path = path
        self.card_total_cards = len(deck_cards)
        self.card_flipped = False
        self.screen = "cards"
        self.set_chrome_visible(title=False, status=True)
        self.title_label.config(text=title)
        self.render_card()

    def render_card(self):
        self.clear_content()
        self.set_chrome_visible(title=False, status=False)
        self.apply_theme()
        def draw(surface):
            surface.header('Flashcards', f'{len(self.cards)} LEFT')
            surface.panel(12, 34, 404, 85, radius=6)
            if not self.cards:
                surface.text(214, 69, 'Deck complete!', 22, anchor='center')
                return
            card = self.cards[self.card_index]
            text = card['back'] if self.card_flipped else card['front']
            surface.text(25, 47, 'ANSWER' if self.card_flipped else 'QUESTION', 8, 'muted')
            family = UI_FONT
            size = 22
            while size > 1:
                font = surface.font(size, family)
                lines = self.wrap_flashcard_text(text, font, 370 * surface.scale)
                if len(lines) * font.metrics('linespace') <= 54 * surface.scale:
                    break
                size -= 1
            font = surface.font(size, family)
            lines = self.wrap_flashcard_text(text, font, 370 * surface.scale)
            surface.text(214, 84, '\n'.join(lines), size, anchor='center', family=family)
        self.page_surface = Surface(self.content, self.active_theme(), draw, text_scale=self.menu_font_scale())

    @staticmethod
    def wrap_flashcard_text(text, font, max_width):
        """Word-wrap text, splitting a lone overlong word only when needed."""
        lines = []
        current = ""
        for word in text.split():
            candidate = word if not current else f"{current} {word}"
            if font.measure(candidate) <= max_width:
                current = candidate
                continue
            if current:
                lines.append(current)
                current = ""
            while font.measure(word) > max_width:
                split_at = 1
                while split_at < len(word) and font.measure(word[:split_at + 1]) <= max_width:
                    split_at += 1
                lines.append(word[:split_at])
                word = word[split_at:]
            current = word
        if current or not lines:
            lines.append(current)
        return lines

    def next_card(self, known):
        if not self.cards:
            return
        record_flashcard_result()
        if known:
            self.cards.pop(self.card_index)
            if self.cards:
                self.card_index %= len(self.cards)
        else:
            self.card_index = (self.card_index + 1) % len(self.cards)
        self.card_flipped = False
        self.save_current_flashcard_session()
        self.render_card()

    def save_current_flashcard_session(self):
        if self.card_deck_path is not None:
            save_flashcard_session(
                self.card_deck_path,
                self.cards,
                self.card_index,
                total_cards=self.card_total_cards,
            )

    def active_theme(self):
        """Resolve appearance without changing the saved reading preference."""
        return THEMES[self.theme_index] if self.screen == "read" else INTERFACE_THEME

    def apply_theme(self):
        theme = self.active_theme()
        self.root.configure(bg=theme["bg"])
        self.content.configure(bg=theme["bg"])
        for widget in (self.title_label, self.status):
            widget.configure(bg=theme["bg"], fg=theme["fg"])
        self.status.configure(fg=blend(theme["fg"], theme["bg"], .65))
        for child in self.content.winfo_children():
            self._theme_children(child, theme)
        for button in self.buttons.values():
            button.configure(bg=theme["bg"], fg=theme["fg"], activebackground=theme["accent"])

    def _theme_children(self, widget, theme):
        try:
            widget.configure(bg=theme["bg"])
        except tk.TclError:
            pass
        try:
            widget.configure(fg=theme["fg"])
        except tk.TclError:
            pass
        for child in widget.winfo_children():
            self._theme_children(child, theme)


if __name__ == "__main__":
    root = tk.Tk()
    TempoApp(root)
    root.mainloop()
