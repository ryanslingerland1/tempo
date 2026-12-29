"""Snapshot the approved Mac version into the hardware copy; never edit pico/."""
import ast
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent / 'pico'


def prepare():
    backup = ROOT / 'migration_backups' / datetime.now().strftime('%Y%m%d-%H%M%S')
    if (ROOT / 'data').exists():
        shutil.copytree(ROOT / 'data', backup / 'data')
    for name in ('main.py', 'ui.py', 'bookmanager.py', 'reader.py'):
        shutil.copy2(SOURCE / name, ROOT / name)
    # Export shared declarations, not desktop GUI imports, to MicroPython.
    declarations = {'THEMES', 'MENU_FONT_SIZES', 'READING_FONT_SIZES', 'SETTING_SPECS',
                    'HELP_PAGES', 'BOOK_SORT_LABELS', 'INTERFACE_THEME', 'BOOK_STATUS_LABELS'}
    tree = ast.parse((SOURCE / 'main.py').read_text())
    selected = [node for node in tree.body if isinstance(node, ast.Assign)
                and any(isinstance(target, ast.Name) and target.id in declarations for target in node.targets)]
    (ROOT / 'device' / 'config.py').write_text('"""Generated from the approved pico/main.py snapshot."""\n' +
        '\n\n'.join(ast.unparse(node) for node in selected) + '\n')
    for path in (SOURCE / 'books').rglob('*.txt'):
        destination = ROOT / 'books' / path.relative_to(SOURCE / 'books')
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
    for path in (SOURCE / 'flashcards').rglob('*.json'):
        destination = ROOT / 'flashcards' / path.relative_to(SOURCE / 'flashcards')
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
    (ROOT / 'data').mkdir(exist_ok=True)
    settings = SOURCE / 'data' / 'settings.json'
    if settings.exists():
        shutil.copy2(settings, ROOT / 'data' / 'settings.json')
    # Merge by timestamp; retain hardware-only progress and keep a full backup.
    def read(path):
        return json.loads(path.read_text()) if path.exists() else {}
    progress_path = ROOT / 'data' / 'progress.json'
    progress = read(progress_path)
    mac_progress = read(SOURCE / 'data' / 'progress.json')
    for path in (ROOT / 'books').rglob('*.txt'):
        key = str(path.relative_to(ROOT / 'books'))
        current = progress.get(key, progress.get(path.name, {}))
        incoming = mac_progress.get(key, mac_progress.get(path.name, {}))
        if incoming.get('last_read', 0) > current.get('last_read', 0):
            progress[key] = incoming
    progress_path.write_text(json.dumps(progress, indent=2))
    hashes = {name: hashlib.sha256((SOURCE / name).read_bytes()).hexdigest()
              for name in ('main.py', 'ui.py', 'bookmanager.py', 'reader.py')}
    (ROOT / 'port_manifest.json').write_text(json.dumps({'source': 'pico/', 'source_sha256': hashes,
        'protocol': 2, 'data_backup': str(backup)}, indent=2))
    print('Prepared isolated hardware snapshot. Existing data backed up to', backup)


if __name__ == '__main__':
    prepare()
