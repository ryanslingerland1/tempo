# Tempo

Tempo is a Mac prototype for a three-button RSVP (Rapid Serial Visual Presentation) reader that will later run on a Raspberry Pi Pico.

Run it with `python3 main.py`.

## Home screen

The home menu uses a **Resume first** layout at 428×142, and scales when the
window is resized. The large left panel shows the most recently read book,
its saved progress and WPM. Select **Continue** to reopen it paused at the saved
position. If there is no saved book, the panel opens the book library instead.
Books, Flashcards, Stats, Settings and Help are always visible on the right.

Use Left/A and Right/D to move between the six choices, and Center
(Space/Enter/S) to select. Home panels also support clicking. Double-tapping
Center on Continue opens that book's chapter list, like a book in the library.

This is the Mac prototype in `pico/`. Changes here are only ported to
`pico_hardware/` and uploaded to the device when explicitly requested.

## Library names

Book rows show `Book title - Author` when an author is present in the converted
book metadata. Entries without author metadata show only the title. Long names
remain clipped to their label area, then scroll after one second of hovering or
remaining selected. Scrolling pauses at each end and resets when the row loses
hover/selection. Sorting still uses the original title or author metadata.

## Font sizes

Settings has independent **Menu font size** (10, 12, 14 or 16 px) and
**Reading font size** (18–42 px). Their defaults are 12 and 26, preserving the
existing appearance. **Reading font face** sits beside Reading font size in
Settings and offers Helvetica, Courier, Georgia and Menlo. Menu size scales interface typography, including Home,
libraries, settings, Help, stats and flashcards. Reading size controls the focal
word and its nearby context; it does not resize the menu or status footer.

These are base sizes at the native 428×142 layout; resizing the window scales
them as before. Long labels still truncate or scroll, and titles/words shrink
when necessary to fit. Both preferences are saved automatically.

## Reading status and sorting

Each library book shows **Unread**, **In progress**, or **Finished** beside its
progress bar. Previewing an unread book does not start it. Starting playback
(or saving a position beyond the start) marks it in progress. Reading the last
word records Finished and fills its progress bar completely.

The library's **Sort by** row cycles through Author, Title, Recently Read,
**In progress first**, and **Finished first**. These sorts prioritize matching
books while keeping the other books visible, and the sort choice is saved.
Home's Continue reading panel only picks books in progress.

Opening a finished book prepares it at the beginning for a reread. Its Finished
status stays until playback actually starts, then becomes In progress again.
Older position-only saves remain supported; finishing a book after this update
records an explicit finished flag.

## Help

Open **Help** from the home menu for the Pico's three-button controls for menus,
running/paused reading and flashcards. Left and Right cycle through the four
pages. Center or holding Center returns to Home. Help has no keyboard mapping
page or bottom navigation labels; the Mac's keyboard shortcuts still mirror the
physical buttons for testing.

## Interface style

Libraries, chapters, settings and deck actions share compact headers, scrolling
rows with filled selections, without keyboard-hint footers. Stats and flashcards use the same
colors, Helvetica typography and rounded panels as Home. Long row labels are
shortened to fit, and selected rows stay visible while navigating.

Pages scale with the window from the native 428×142 layout. Home, libraries,
chapters, settings, stats, deck actions and flashcards use a fixed cream interface
theme, independent of the reader. **Reading font face** changes only the reader text;
navigation and flashcards keep the common interface font. The reader retains its
ORP highlighting, context preview and status footer. **Show book title while reading** in
Settings optionally adds a small title above the reading word; it is off by
default and is saved with the app settings.

## Run

Keyboard controls mirror the three physical buttons: Left/A, Center/Space/Enter/S,
and Right/D. Tap and hold actions are listed below.

### Menu

| Button | Action |
| --- | --- |
| Left tap | Move up the menu |
| Center tap | Open the selected folder, book, or flashcard deck |
| Center hold | Quit the app |
| Right tap | Move down the menu |

### Reader — running

| Button | Action |
| --- | --- |
| Left tap | No action |
| Center tap | Pause |
| Right tap | No action |
| Any hold | No action |

Pause with Center before changing speed, seeking, changing theme or returning
to the menu. Side-button gestures that start while running are ignored.

### Reader — paused

| Button | Action |
| --- | --- |
| Left tap | Lower WPM |
| Center tap | Start reading |
| Center double-tap | Change reading theme |
| Center hold | Return to the menu |
| Right tap | Raise WPM |
| Left/Right hold | Seek one word at a time; release to resume from the highlighted word |

While seeking, Tempo temporarily displays a line of nearby words so it is easy to choose the resume position.

### Flashcards

| Button | Action |
| --- | --- |
| Left tap | Mark the card as known and remove it from the current session |
| Center tap | Flip the card |
| Center hold | Return to the menu |
| Right tap | Keep the current card in the pile |

To reset a deck, highlight it in the Flashcards list and double-tap Center. Select **Reset deck**, then select **Reset deck** again on the confirmation screen. A normal Center tap resumes the deck.

## Content and saved data

- Put books in `books/` as UTF-8 `.txt` files.
- Put flashcard decks in `flashcards/` as JSON files.
- Tempo saves each book's position, WPM, and selected theme to `data/progress.json`.
- Tempo saves each flashcard deck's remaining pile and next-card position to `data/flashcard_sessions.json`.
- The Stats page tracks reading time/words plus total flashcards reviewed. Double-tap Center on a deck to see its current mastered/remaining cards and mastery rate.

### Flashcard deck format

```json
{
  "title": "Example Deck",
  "cards": [
    {
      "front": "What does RSVP mean?",
      "back": "Rapid Serial Visual Presentation."
    }
  ]
}
```

## Finishing a book

After the final word's full display time, reading stops and a cream **Book
finished** screen appears. The final position, reading theme, words read and
reading time are saved once; the sleep timer is cancelled. Select **Back to
library** with Center (or click it) to return to that book's folder with the
book highlighted. Holding Center also returns to the library.

## Reading themes

Reading themes affect only the reading screen, including its status footer,
context words and ORP highlight. Double-tapping Center while paused changes the
reading theme as before, and the choice is saved with the book. Returning to a
menu or flashcards restores the cream interface without changing that reading
preference. **Default reading theme** in Settings controls the initial theme for
books without a saved theme. Interface appearance settings can be added later.

The default themes can display the focused word with nearby context when it fits. The **Focus** theme always shows one word. The **ORP** and **ORP Night** themes show one word and color its estimated Optimal Recognition Point character.

## UI checks

Run in a graphical Mac session:

```sh
python3 -m unittest discover -s tests -v
```

These checks use temporary books and saved data; they cover all pages and
themes at native/doubled sizes, reader-footer visibility, long labels and words,
and navigation, saving, chapter jumps and flashcard reset behavior.
