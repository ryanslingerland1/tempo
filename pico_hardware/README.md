# Tempo Pico — approved Mac-to-hardware port

This folder contains a snapshot of the current `pico/` Mac reader and its
MicroPython implementation. Continue development in `pico/` and `companion/`.
Nothing automatically updates or uploads to the board; port again only when
ready. `port_manifest.json` records the source snapshot.

## Run

1. Connect the Pico normally by USB, without BOOTSEL. Keep Thonny closed.
2. Double-click **Start Tempo Pico.command**, or run `python3 mac_helper.py`.
3. Keep the helper window focused for keyboard control and watch the LCD.

The helper uses macOS Python 3 with Tkinter. It needs no pip packages at runtime.
For multiple boards, specify `--port /dev/cu.usbmodem11101` with your actual port.
The keyboard maps Left/A, Center/Space/Enter/S and Right/D to the three buttons.
GPIO button wiring has not been assigned; this version retains USB controls.

Books are read from this copy's `books/` directory, with state saved in `data/`.
The port copies updated Mac books/decks into the hardware copy, backs up previous
hardware state under `migration_backups/`, and merges newer saved book positions.
The original `pico/` and `companion/` files and state are not modified.

## Current behavior

- Resume-first home, cream menus, rounded selections, and all five sections:
  Books, Flashcards, Stats, Settings and Help. No logo/header on Home.
- Reading themes affect only the reader. All six Mac reading themes are present.
- Help shows the four requested button-reference tabs with no keyboard page or
  bottom hints. Left/Right changes tabs and Center returns home.
- Library names include authors. Long selected names scroll after one second,
  clipped away from status labels and progress bars.
- Unread/In progress/Finished labels and Author/Title/Recently Read/In progress
  first/Finished first sorting. The chosen sort persists.
- Reading playback accepts only Center to pause. Speed, theme, seeking and menu
  controls work while paused. Center starts; double Center changes theme;
  left/right change speed; hold left/right seeks; hold Center returns home.
- Single Center opens a library book/deck. Double Center opens chapters/deck
  actions. A deck reset requires the confirmation screen. Holding Center in a
  menu leaves the board idle; restarting the helper brings it back.
- Flashcards: Left marks known, Right keeps, Center flips, hold Center returns.
- After the final word's full pacing interval, reading stops, saves completion
  and stats once, then shows Book finished with Back to library selected.
- Finished books are omitted from Continue reading. Opening a finished book
  prepares it for rereading without clearing Finished until playback starts.
- Settings include default speed, chapter pauses, default reading theme, sleep
  timer, words/percent progress, optional book title (default Off), menu size,
  reading font face and reading size. Font face is adjacent to reading size.

## Display and fonts

The NV3007 pinout and initialization are preserved: SPI0, SCK GP18, MOSI GP19,
CS GP17, DC GP20, RST GP21; 428×142 with the known 12-row controller offset.
The screen remains rotated 180 degrees (`ROTATE_180` in `device/lcd.py`).

Menu and reading font sizes are independent. Reading faces Helvetica, Courier,
Georgia and Menlo use compact local glyph atlases generated from the Mac's
installed fonts. Menus and the reading footer use exact-size 8–32 px atlases
with four-level antialiasing. Large reading words use compact monochrome masks;
unsupported Unicode is simplified. Long text still wraps, clips, scrolls or
shrinks as appropriate to fit the screen.

A reusable 64-row drawing buffer supports the largest reading sizes. Each word
is composed off-screen and its dirty rectangle is sent in one transfer. The
reader footer is throttled, and menus use bands to avoid a full-screen RGB
allocation. Rotation packs pixels in place, and a reserved 30 KB workspace loads
reading fonts without fragmented-heap allocation failures. USB button timestamps
preserve holds even if events queue during a menu redraw.
Menu fonts share a preallocated 48 KB arena, so changing sizes does not require
large new allocations. Moving the Home selection updates only its old and new
items; the resume panel is only redrawn when focus enters or leaves it. Library
selection changes on the same page update the two rows and the page counter.

On the connected RP2040, the renderer benchmark averaged 25–32 ms per word at
26 px and 44–55 ms at 42 px across the four faces. Individual frames reached
63 ms and 87 ms respectively. These are renderer-only measurements, including
occasional footer updates, rather than a guarantee of constant 1000 WPM timing
with every font and display option.

## Rebuild / install

For a future explicitly approved port:

```sh
python3 prepare_port.py
python3 build_fonts.py
python3 -m unittest discover -s tests -v
python3 install_device.py
```

Only the font build step needs Pillow (`python3 -m pip install Pillow`). Font
atlases are local generated assets under `device/fonts/`; the helper and board
have no Pillow dependency. `prepare_port.py` snapshots the Mac sources and
exports their settings, theme and Help declarations to `device/config.py`.

Close the helper and Thonny before installing. The installer backs up existing
board files under `device_backups/`, stages changed files, verifies them in
small chunks, compiles Python on the board, and commits `main.py` last. Unchanged
assets are skipped. It then restarts the Pico. It uses the official
[MicroPython raw REPL protocol](https://docs.micropython.org/en/latest/reference/repl.html#raw-mode-and-raw-paste-mode).

To restore, copy files from the chosen device backup to the same board paths
with Thonny. `.status` files identify resources that were absent beforehand.
Do not copy the desktop `main.py` to the Pico: the entry point is `device/main.py`.
The LCD renderer uses MicroPython's [framebuf drawing API](https://docs.micropython.org/en/latest/library/framebuf.html).

## Checks

```sh
python3 -m unittest discover -s tests -v
python3 -m compileall -q .
python3 tests/usb_smoke.py /dev/cu.usbmodem11101
python3 tests/bench_display.py /dev/cu.usbmodem11101
python3 tests/bench_menus.py /dev/cu.usbmodem11101
```

The live USB test uses temporary books/settings and leaves real progress alone.
It covers the controller and USB exchange; it cannot verify the physical screen's
appearance without looking at the LCD. The benchmark measures render time and
free heap, not the panel's own refresh rate.

The board remains tethered to the helper for books and controls. It receives
40-word chunks and never loads a full book into Pico RAM. Saves occur on pause,
returning home, completion, settings changes and every five seconds while
reading. Abrupt disconnection can lose the last five seconds; playback pauses
and the helper can reconnect. There is no SD-card mode in this version.
