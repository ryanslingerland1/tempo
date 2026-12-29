"""Generated from the approved pico/main.py snapshot."""
BOOK_SORT_LABELS = {'author': 'Sort: Author A-Z', 'title': 'Sort: Title A-Z', 'recent': 'Sort: Recently Read', 'in_progress': 'Sort: In progress first', 'finished': 'Sort: Finished first'}

BOOK_STATUS_LABELS = {'unread': 'Unread', 'in_progress': 'In progress', 'finished': 'Finished'}

THEMES = ({'name': 'Classic', 'bg': '#f7f4ed', 'fg': '#202020', 'accent': '#c02a2a'}, {'name': 'Night', 'bg': '#1d2025', 'fg': '#e8edf2', 'accent': '#75c7ff'}, {'name': 'Sepia', 'bg': '#eee0c0', 'fg': '#4a3520', 'accent': '#8b3f22'}, {'name': 'Focus', 'bg': '#101010', 'fg': '#f5f5f5', 'accent': '#f2c94c', 'single_word': True}, {'name': 'ORP', 'bg': '#f7f7f7', 'fg': '#202020', 'accent': '#d62f2f', 'single_word': True, 'orp': True}, {'name': 'ORP Night', 'bg': '#000000', 'fg': '#ffffff', 'accent': '#ff4b4b', 'single_word': True, 'orp': True})

INTERFACE_THEME = {'name': 'Cream', 'bg': '#f7f4ed', 'fg': '#202020', 'accent': '#c02a2a'}

MENU_FONT_SIZES = (10, 12, 14, 16)

READING_FONT_SIZES = (18, 22, 26, 30, 34, 38, 42)

SETTING_SPECS = ({'key': 'chapter_auto_pause', 'label': 'Pause at chapters', 'options': (True, False), 'format': lambda value: 'On' if value else 'Off'}, {'key': 'default_wpm', 'label': 'Default speed', 'options': (150, 200, 250, 300, 350, 400, 450, 500), 'format': lambda value: f'{value} WPM'}, {'key': 'default_theme', 'label': 'Default reading theme', 'options': tuple((theme['name'] for theme in THEMES)), 'format': lambda value: value}, {'key': 'sleep_timer', 'label': 'Sleep timer', 'options': (0, 15, 30, 45, 60, 90), 'format': lambda value: 'Off' if value == 0 else f'{value} min'}, {'key': 'progress_display', 'label': 'Progress shown as', 'options': ('words', 'percent'), 'format': lambda value: 'Words' if value == 'words' else 'Percent'}, {'key': 'show_book_title', 'label': 'Show book title while reading', 'options': (False, True), 'format': lambda value: 'On' if value else 'Off'}, {'key': 'menu_font_size', 'label': 'Menu font size', 'options': MENU_FONT_SIZES, 'default': 12, 'format': lambda value: f'{value} px'}, {'key': 'font_family', 'label': 'Reading font face', 'options': ('Helvetica', 'Courier', 'Georgia', 'Menlo'), 'format': lambda value: value}, {'key': 'reading_font_size', 'label': 'Reading font size', 'options': READING_FONT_SIZES, 'default': 26, 'format': lambda value: f'{value} px'})

HELP_PAGES = (('Menu', (('Left / Right', 'Move Selection'), ('Center', 'Open or Select'), ('Double Center', 'Book chapters / deck actions'), ('Hold Center', 'Quit from a menu'))), ('Reading', (('Center', 'Pause / Continue'),)), ('Paused', (('Left / Right', 'Increase / decrease wpm'), ('Center', 'Continue'), ('Double Center', 'Change reading theme'), ('Hold Center', 'Back to menu'))), ('Flashcards', (('Left', 'Mark card as known'), ('Right', 'Keep card in pile'), ('Center', 'Flip card / show answer'), ('Hold Center', 'back to menu'))))
