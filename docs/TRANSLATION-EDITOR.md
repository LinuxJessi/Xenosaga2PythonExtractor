# The translation editor

*New here? Start with the step-by-step guide,
[TRANSLATING.md](TRANSLATING.md). This page is the full reference.*

**What this page is.** The translation editor is a page that opens in your
web browser. You translate the game there line by line, next to the
English, and one button gives you a playable copy of the disc with your
translation in it. This page describes every part of it in detail: how to
start it, the four steps, what each category of text holds, the checks and
what their messages mean, the languages and alphabets it handles, the files
it keeps, and what has and has not been tested. You do not need to read it
all to translate; come here when you want to know exactly how something
works.

One page in the app that lists every string of Xenosaga Episode II (USA) a
translator might want to change, sorted by what it is: cutscene, field and
battle dialogue, movie subtitles, choices, messages and tutorials, the main
menu, place names, battle names and descriptions, battle banners, the Global
Samaritan quests, citizens and treasure, the save title, and the prompts
inside the program. You type or paste translations, the page checks each one
as you go, and **Build** writes a patched copy of the disc. The original
image is only ever read.

It is the Episode I kit's editor (`Xenosaga1PythonExtractor`, 2026-11-20)
ported to this game on 2026-11-21. The page, the project file, the backups
and the language list are the same; what reads and writes the disc is this
kit's own text pipeline (`text-export` / `text-import`, `exe-export` /
`exe-import`, `lang-scan` / `lang-encode`), so the editor refuses exactly
what those commands refuse and writes the bytes they would write. The
command-line tools still work as before; the editor is another way in.

**What has been seen in the game.** Each of these was built with the
editor's Build button and played in PCSX2 2.9.175, the PS2 emulator:

* 2026-11-21: Hindi, Cherokee, Arabic and Chinese (Traditional) projects,
  made in the page in Chrome. The first cutscene line of each showed after
  New Game. Two faults found that way were fixed the same day (Chinese was
  refused; a padded Arabic cutscene line was not drawn). A padded Arabic
  line in the field window was not reached in the game.
* 2026-11-27: a Spanish and a N'Ko project. The first cutscene line
  (sc8001) and a few menu buttons of each showed.
* The round-4 work of 2026-11-27 (joining letters, program strings the game
  reads as data, Japanese placeholders, the start of the game) was booted
  piece by piece; the tree that joins them was checked by the self-tests.

Checked without booting the game: the fixes of 2026-11-26 (home port, save
safety, measuring) in Chrome and by the self-tests; those of 2026-11-27
(locks, modded copies, speakers, N'Ko) by the self-tests (see
[UPDATES.md](UPDATES.md)); fixes made later on 2026-11-27 by the self-tests
and in Chrome. Everything else below comes from the kit's own tests
([What was verified](#what-was-verified)).

## Starting it

* **On its own:** double-click `translate.bat` (Windows), `translate.command`
  (macOS) or `translate.sh` (Linux), or run `python gui.py --editor`. In the
  Extractor's app bundle it is a second launcher,
  `Xenosaga-II-Translation-Editor` (the releases up to v1.0.1 do not have it
  yet).
* **As its own download** (since 2026-11-28): the Translation Editor is also
  built as a bundle of its own, `Xenosaga-II-Translation-Editor` (a folder
  with the program and `xeno-cli` on Windows, an app on macOS). It needs
  nothing from the Extractor's download. Started this way, the address `/`
  opens the editor and the page has no *Extractor cards* link. Build it
  yourself with `python build.py --editor` (`--all` builds the Extractor
  too); the release workflow zips it for Windows and macOS.
* **From the extractor window:** click **Translation editor** in the header.
  The page opens in a new tab at `/editor`.
* **Headless** (no browser window opened for you): `PORT=8931 python gui.py --no-browser`, then open
  `http://localhost:8931/editor`.
* **Terminal only:**
  `python cli.py tx-catalog --iso DISC.iso --out catalog.json` writes the
  editor's table as JSON;
  `python cli.py tx-build --project P.json --retail DISC.iso --out ES.iso`
  is what the Build button runs;
  `python cli.py tx-selftest --iso DISC1.iso [--scratch DIR]` runs every
  editor check on your own USA disc (the app bundle's `xeno-cli` has it
  too); `python cli.py tx-cache [--clear]` shows or deletes the cache.

**The home port is 20892** (after SLUS-20892). The window tries that port
first, so the page has the same address on every launch and the browser
gives back what it keeps for it: the disc, the project, Advanced and the
other switches. If 20892 is taken, it uses any free port, and the page
opens empty (pick the disc and **Open…** the project again; nothing is
lost). `PORT=` overrides it. The sibling kits use 20469 (Episode I) and
21389 (Episode III), so all three can run at once.

The first time a disc is opened the editor reads every text file and the
three executables (about half a minute); the table is then kept in the
editor's cache, keyed to the disc and to the kit's own code, so a kit update
reads the disc again.

**The cache** (`txcache.py`, since 2026-11-28). One folder holds what the
editor keeps between runs: the table of each disc, the pairing with a
Japanese disc, the list of installed fonts and which images were found
untouched. Where:

| System | Folder |
|---|---|
| macOS | `~/Library/Caches/xs2-txeditor` |
| Windows | `%LOCALAPPDATA%\xs2-txeditor\Cache` |
| Linux and others | `$XDG_CACHE_HOME/xs2-txeditor` (default `~/.cache/xs2-txeditor`) |
| `XS2_TX_CACHE=DIR` set | `DIR/xs2-txeditor` |

It is never inside the kit's folder and never in the folder that holds the
disc image (such a location is refused, or the entry is not written).
Entries are gzip files (a disc's table is about half a megabyte). An entry
is named after the disc's content and the kit's code: the retail id plus the
bytes of every text file, script and font, so a copy whose text was changed
in place never reads the retail disc's table. After each write the folder is
trimmed: tables made by another version of the code go first, then anything
unused for 60 days, then the least recently used until at most 8 discs, 6
pairings and 300 MB are left. **Bulk ▾ → Clear the editor's cache** shows
the folder and its size; a second click deletes it (your projects are never
in it; a disc already open stays in memory until the editor is closed).
Earlier versions kept everything in `~/.cache/xs2-txeditor` on every system,
uncompressed and never trimmed. The first run removes those tables and
pairings and carries the font list and the image checks over. With
`XS2_TX_CACHE` set, the old folder is left alone.

## The four steps

1. **Disc.** Pick an untouched USA image, Disc 1 or Disc 2. The editor lists
   the Episode II images it finds nearby and marks the ones it knows to be
   untouched (USA Disc 1 and 2, Japan Disc 1 and 2). The mark needs two
   things: the executables and index files are the retail ones, and the
   whole image matches the archive CRC32 of that retail disc. The image is
   read once for this (about a second per disc on an SSD); the answer is
   kept in the cache (`image-check-v1.json`) by path, size, time and
   inode. A copy changed in place without moving anything (a same-size
   texture swap) is listed under "Changed copies" as a texture/data-modded
   copy; a disc still being read shows "checking…" and the page asks again
   until about 5 minutes have passed (each ask waits up to 20 s for the
   check, then the page pauses 5 s; reopen the page if a very slow disk
   takes longer). A build from a modded copy still runs and
   logs that the copy's other changes carry into the output. The same check
   from the command line: `python3 txproject.py image-check --iso X.iso`.
2. **Language setup, then the project.** Choose the language (382 are listed;
   one that is not is set up from a sample sentence). A language that lacks
   only a few letters (French `œ Œ Ÿ`, German `„ “`, Polish `ą ę ł`…) needs
   no choice: the list marks it *ready · a few letters added*, and the build
   draws those letters from DejaVu Sans, which comes with the kit. A
   language of another script needs a font file for its letters (the
   installed fonts that have every letter are listed and the best one is
   picked for you). A "Try it" box draws your text with the game's font. With **Advanced** on,
   the setup also picks the source (the USA English, or the Japanese of a
   Japanese disc) and right-aligned dialogue for a right-to-left language.
   The project is a small JSON file (by default `<disc name> (FR).json` next
   to the disc) that holds only what you typed. **Open…** loads one you
   already have.
   **One project, one language.** Once a project holds a translated line its
   language is locked: Set up… still changes the font and the options, but
   choosing another language is refused with a pointer to **New**. With
   **Advanced** on, the setup shows *Change this project's language anyway*
   for a project set up as the wrong variant; it makes a checkpoint backup
   first and does not convert the lines already translated.
   **Lines typed before a project exists** are kept in the tab (not on disk;
   leaving the page asks first). When a project is made or opened they go
   into it; where the project already has a different translation of a
   line, a dialog asks which to keep (*Use what I typed* or *Keep the
   project's*).
3. **Translate.** Pick a place on the left (by type, by speaker, or by file),
   click a line, type. Each line is checked as you type; a picture shows it
   in the game's font. On a line whose original is one line, Enter saves and
   goes on (Shift+Enter breaks the line); on a longer one Enter breaks the
   line and Ctrl/Cmd+Enter goes on. Alt+↑/↓ moves, Esc goes back to the
   list (the right pane keeps showing the line it showed). **Simple** (the default) shows only what a translator needs;
   **Advanced** (top right) adds ids, fonts, byte limits, TSV export and
   import, the hidden lines and the Japanese source.
4. **Build.** **Check project** runs the build's own checks over the whole
   project and writes nothing: the disc, the language setup, locked lines,
   lines the game reads as data, the room of every text file, and the new
   letters drawn and placed in the font. Lines it refuses are listed in a
   dialog as links, and they join the *Errors only* filter; the next check
   replaces them. **Build** saves, runs the same check (without drawing the
   new letters a second time: the build draws them next), stops if anything
   is refused, and then: every translation is checked against the original
   disc, the original is copied (on a Mac's APFS volume, or a Linux drive
   with copy-on-write such as Btrfs or XFS, the copy costs almost no space), the text is written, and every edited line is read back from
   the new image. If one line is refused nothing is written, and the report
   names each line.

**Saving and backups.** The project saves by itself 1.5 s after each
change; **Save** (top right, or Ctrl/Cmd+S, or a click on the save status)
saves at once. Only one save runs at a time, and Open, New, Restore,
Export TSV and Build wait for it; when a save fails, the editor stays on
the project and says so instead of moving on. **Backups** opens the
backup window. Copies live in a `<project name> backups/` folder next to
the project file (`txbackup.py`, the Episode I kit's module):

* *automatic*: just before a save replaces the file, the server copies the
  file as it was, at most once every 10 minutes and never twice the same.
  The newest 20 are kept, plus the last one of each of the past 30 days. A
  backup that fails is reported with the save.
* *checkpoint*: a copy you name yourself (the box suggests the place open
  on the left and the line count). Never deleted by the editor.
* *before restore*: **Restore…** on any backup first keeps the project as
  it is now, so a restore can be undone. A restore is refused when the
  project changed on disk since this tab opened it (another tab): reopen
  it, then restore.

*Save a copy elsewhere…* writes the project to another folder (a USB
stick, a cloud-synced folder) as `<name> copy <date>.json`. Terminal:
`python txbackup.py list|checkpoint|restore PROJECT.json …`.

**One project per disc.** Disc 1 and Disc 2 have different text for their
own movies. The shared text (all dialogue, menus, battle and quest text
sits in the data both discs carry) has the same row ids on both, so after
Disc 1 do **Export TSV**, start a Disc 2 project and **Import TSV**: every
shared line comes over, and only Disc 2's movie subtitles are left. Both
TSV items are in the Bulk menu only while **Advanced** is on.

When the open project was made for the other disc (after **Change** in
step 1, which saves the project first, or after opening it), a dialog
offers *Open a project for this disc…*, *New project for this disc* or
*Read only*. While the two differ the project is read only: nothing
changes it and nothing is saved, and the banner names both discs. Export
TSV still works, so the lines can be carried over.

## What each category covers

Counts are the rows of USA Disc 1 (SLUS_208.92): 18,202 in all, 11,123 shown
and 7,079 hidden (2026-11-27).

| Category | Rows (shown) | What it is | Where it lives |
|---|---|---|---|
| Dialogue: cutscenes | 1,828 (1,642) | lines of the real-time story scenes | `cf\en\*.sbl`, strings a script passes to `cfe.setMes` |
| Movie subtitles | 1,107 (723) | the pre-rendered movies, one row per cue | `movie\en\*.txt` (Disc 1's 20 movies) |
| Dialogue: field | 3,244 | talking to people, events on the maps | strings passed to `talk.msgDtl` |
| Dialogue: battle | 620 | lines spoken in battle | `model\map\en\*.sbl`, `bat.msgPut` |
| Choices | 271 | Yes / No and other answers | `talk.menuAddItem` |
| Messages & tutorials | 1,294 (1,147) | system windows, "You obtained ..." | `talk.smsg` |
| Menus | 569 (408) | names, commands, items, skills, help lines | `yosikawa\MainMenu.txd` |
| Skill tutorial | 255 (56) | the tutorial's pages (its commands are locked) | `yosikawa\Tutorial.txd` |
| Place names | 79 | | `yosikawa\Location.txd` |
| Battle text | 1,085 (1,010) | characters, enemies, skills, descriptions, messages | `yamamoto\batdat.us` |
| Battle banners | 1,208 | the name shown when a skill is used | bank strings passed to `bat.namePut` |
| Quests (Global Samaritan) | 288 | subject, client, the five message fields | `iwase\QuestMes.txt` |
| Citizens | 250 | name, sex, age, hobby, profile | `iwase\Citizen.txt` |
| Treasure | 54 | | `iwase\Treasure.txt` |
| Save title (memory card) | 1 | the save's name in the PS2 browser | `carddata.bin` |
| Program text | 4,223 (122) | save and load prompts, shop and status labels | the boot program, OV01, OV02 |
| Script resources | 1,234 (0) | effect, motion and voice names in the banks | not shown by the game |
| Quest files | 592 (0) | quest files no code of the USA build reads | `iwase\*2.txt` |

Where a bank string is shown is read from the scripts, not guessed: every
scene and map script is walked (`dialogue.native_calls`) and each string
goes under the native that receives it. The call's place in the script also
orders the rows, so a scene reads roughly in play order.

Among the hidden cutscene rows are 91 file paths a cutscene passes to
`cfe.setMes` like a line (locked and hidden since 2026-11-21, see
[UPDATES.md](UPDATES.md)).

**By speaker.** A field dialogue line carries its speaker as a `[Name]` tag
at its start, in English on the USA discs. The field window never draws the
tag (it is cut off before the line is drawn, [ALPHABETS.md](ALPHABETS.md)),
so the editor leaves it out of widths and previews. Keep it as it is; the
sidebar's "By speaker" view groups the lines by it, as it does message-window
lines ("Messages & tutorials") that carry a tag; a few of those tags are a
window title rather than a person ("CAUTION", "Question 1"). Tags up to 64
characters count (`[Mass-Produced 100-Series Observational Unit]` is 43).
Cutscene lines (about 1,650) and battle lines (about 620) have no speaker
anywhere in the game's data: `cfe.setMes` and `bat.msgPut` take only the
text, its timing and its place (`txspeakers.NO_SPEAKER` has the evidence).
By speaker lists them under "Speaker not recorded"; field signs and
narration without a tag are under "No name shown".

## Hidden and locked rows

*Hidden* rows are out of the way, not gone ("show hidden" in Advanced):
script resource names no text native receives, tutorial commands, empty
strings, strings that are only codes, Japanese developer placeholders,
quest files the USA build does not load, and most of the program's
strings. For the text files the reason comes from the disc (the scripts'
calls, the export's own notes).

**Program strings** (`txfam_exe._judge`, since 2026-11-27). The kit reads
what the code does with each string (`exetext.ExeSet.use_of`, on the
retail USA executables only). A string handed to a loader, a library, the
console printf, the debug print, or kept in a table of script command
names is not a player's. Then the text itself: a device path, `key=value`,
a `;1` file name, a `<TAG>`, a CamelCase name. Labels and prompts match
neither and stay shown: `  Select`, `Next Lv`, `NO DATA`, the memory-card
screens. On USA Disc 1, 122 program strings are shown (239 before).

Program strings the game reads as data (file names, module arguments,
library tags, script command names) are hidden *and* locked. The build
refuses a project that changes one and names the row. The page says so
too: a banner names the first such line and offers **Clear these**. Three
of them stop the game at a black screen when changed (booted one by one in
PCSX2, 2026-11-27): `cdrom0:\IOP\IOPRP271.IMG;1`, `spucore=1` and
`.IRX;1`.

**Japanese developer placeholders** (`txplaceholder.py`). Some USA rows are
Japanese notes the developers left behind: 予備１ ("spare 1"), ＣＲＥ００６,
敵０1 ("enemy 01"), test messages. The USA codec shows their bytes one by one,
as junk like `£Ã£Ò£Å£°£°£¶`. `classify` reads the bytes back as Japanese
(EUC-JP, then Shift-JIS, then run by run). A row is a placeholder when the
reading has Japanese and no letter of another script. It is hidden as
*developer placeholder, not shown in the game*, and with show hidden on the
row shows its Japanese reading under the original. Text files and program
strings use the same rule. English lines with one Japanese sign stay shown:
the battle window's end mark `¡ü` (●), the full-width slot digit `£°`.

*Locked* rows cannot be changed: the Skill Tutorial's command entries (the
game runs them), text stored compressed, the program strings the game
reads as data (above), and the title overlay's copy of a string the boot
program also holds (the boot program's row is the one you edit; the build
writes both alike).

**Start of the game** (`txscreens.py`). The sidebar's By type view starts
with the first screens a player sees, in play order: the title, the
Episode I clear data check, setup, End setup, the opening movie and its
pause prompt, the opening scene, the main menu, Load. Each row on them
shows a *Screen* line. Rows of those screens that the walk did not show
(other answers, errors, the memory-card screens) are listed under the same
screen. The last node, *Not in this editor*, lists the words on these
screens that are pictures. A few rows are drawn with the game's small
header font (window titles, the NO DATA tile, the main menu's name card).
That font has Latin letters and digits only, so a new letter there shows
blank. Those rows show a *Font* line, and the checker warns.

## What the checks say

Each line is checked twice as you type.

* **The codec** (`txcodec.check`): a character the build cannot write, more
  bytes than a fixed slot holds, and a warning when the game's own codes
  differ from the original. The protected codes are `⟦XX⟧` raw bytes,
  `$name...;` codes (`$zoom13;`, `$colc0c0c0;`), `%` conversions and `&NN`
  controller icons.
* **The kit's own rules** (the family's `validate`, which runs the same
  code as `text-import` / `exe-import` on that one object): a bank past its
  loader's room, a battle string in a section that cannot grow, a quest text
  over its field, the memory-card slot placeholder, a subtitle file past the
  movie player's bound, a program string over its slot, a changed `%`
  conversion, bytes the code stamps at run time.
* **Notes of the editor's own** (`txserver.check_one`): a new letter on a
  row drawn with the small header font (*drawn with the game's small header
  font; new letters show blank*), and a battle line that drops the `¡ü`
  end mark its original has.

A line break is a real line break in the editor; on the disc it is the
game's `\n` code (the byte 0x0A in program strings).

**Length.** Most lines have no hard limit, so the editor compares a
translation with the original game's own text of the same kind, measured
with the disc's font and the game's width function. Every checked line
gets *N% of the original's length* (the drawn width of all its lines, 100 =
the same). Rows with a width guide carry a `px_kind` that says what the
guide is:

* **window** (field dialogue and messages & tutorials, the strings passed
  to `talk.msgDtl` and `talk.smsg`): the field window, which wraps a line
  by itself above about 410 px (measured on the retail disc,
  [ALPHABETS.md](ALPHABETS.md)) and goes on in the next box. The status
  reads *N px wide · the game wraps at 410*, never in red, and there is no
  **Wrap to fit**. The `[Name]` tag is not measured. A warning comes when
  the text fills at least 2 more window lines than its original and 1.5
  times as many, or more than any original of the kind: *the game wraps
  this to about N lines in the window; the original takes about M*. How
  many lines one box holds is not decoded, so the count is of window
  lines, not boxes.
* **widest** (movie subtitles and cutscene lines): the game never wraps
  these, and no box width is decoded, so the guide is the widest original
  line of the kind (466 px for cutscenes on Disc 1). A wider line shows its
  width in red and gets **Wrap to fit**, which breaks it at spaces; a line
  past the guide with no other warning also gets the note *wider than any
  original line of this kind: it may not fit on screen*.
* **none** (menus, battle text, quests and the rest): a warning when the
  text is longer than any original text of its category.

A line with a few letters drawn from a font at build time (`œ` in French,
`„ “` in German, the Polish letters) is measured with each such letter as
an `m`, as **Wrap to fit** does, so it gets a px figure, the length
warnings and Wrap to fit; the real width is known after the build. A line
in a new script (every letter drawn) has no width: the checker shows no px
figure and no length warning for it. These are guides. Only the
running game shows whether a box fits.

## Languages

What a language needs is worked out from its alphabet against the USA font
(`txtarget.py`), never by hand:

* **Ready** (123 of the 382 listed): every letter is in the font, which has
  ASCII, all of Latin-1 except `¤ ¦` and the soft hyphen, and the Greek
  capitals and small letters. Spanish, Italian, Portuguese, Dutch, the
  Nordic languages. Nothing is drawn.
* **A few extra letters** (124): a Latin alphabet with letters Latin-1
  lacks. French lacks only `œ Œ Ÿ`; German only its `„ “` quotes; Polish,
  Czech, Turkish and Vietnamese more. The letters the font has stay as they
  are; the others are drawn from a font file when you build. **Nothing has
  to be chosen for them** (`txtarget.auto_font`, since 2026-11-28): the kit
  ships DejaVu Sans 2.37 in `fonts/` with its licence, and the list shows
  such a language as *ready · a few letters added* (123 of the 124; DejaVu
  Sans lacks Sukuma's `Ɪ`, so that one asks for a font). The build takes, in
  this order: the font the project names; else DejaVu Sans when it has
  every needed letter (the same letters on every machine); else the best
  installed font that has them all. Its log says which. A font named in the
  project that is missing is an error, never replaced; so is the kit's own
  font file when it is missing (the kit is then incomplete). The line previews
  and the Try-it box use the same font as the build.
* **New script** (135): Cyrillic, Arabic, Hebrew, Devanagari, Hangul, Thai,
  Georgian, Cherokee and the rest. Every letter is shaped with HarfBuzz and
  drawn from a font file that you choose; right-to-left lines are reordered
  and pre-wrapped at 410 px.

On a Japan disc no new letter can be drawn (see Limitations), so a language
that needs any is marked *needs a USA disc* in the list, the setup offers no
font for it, and a line that uses such a letter says so.

![The field line "[Canaan]What is this thing?" translated into Traditional Chinese, Arabic (right to left), Cherokee and Georgian in the editor, each checked OK with a preview that leaves out the speaker tag](images/editor-other-scripts.png)

![Sample lines in Chinese, Cherokee, Arabic, Inuktitut syllabics, Tifinagh, Amharic, Georgian, Khmer, Vai, Armenian and Thai, drawn in the game's font by the Try-it code](images/editor-scripts.png)

The second picture is made by the code behind the Try-it box
(`txserver.target_preview`) on USA Disc 1, with macOS fonts. These are
previews, not captures from the game. N'Ko, Adlam and Hanifi Rohingya are
read by `lang-scan` too (since 2026-11-27) and are drawn right to left,
like Arabic, from a font such as Noto Sans NKo.

**Joining letters touch** (`tight`, since 2026-11-27). The game's print
routine leaves a 1 px gap on each side of every glyph. For a joining script
the build now runs `lang-scan --tight`: where the font joins two letters,
their ink runs to the cell edge on that side. Letters that do not join on a
side (Arabic alef, dal, reh, waw, the comma) keep the gap there. It is on by
default for Arabic, Syriac, N'Ko, Adlam, Mandaic, Hanifi Rohingya,
Mongolian, Devanagari, Bengali and Gurmukhi. With **Advanced** on, the
setup's *letters touch (joining scripts)* box turns it off or on; the
project keeps `"tight"` in its target. The Try-it box and the line
previews use the same setting as the build. Arabic and N'Ko were seen
joined in PCSX2 on 2026-11-27 (a cutscene, two menu rows and the field
window). Devanagari, Bengali and Gurmukhi were not booted.

A build that draws letters runs the kit's `lang-scan` and `lang-encode` on
the project's text and patches the two font files (`txtarget.plan_glyphs`);
[ALPHABETS.md](ALPHABETS.md) describes what those do. What follows from
that:

* **246 new glyphs fit the game as it is, 3,255 with the kanji rows
  opened.** An alphabet or a syllabary fits as it is. When a translation
  needs more, the build makes room by itself: see
  [Room for new letters](#room-for-new-letters-the-kanji-rows) below.
* **Chinese, Japanese and Korean are drawn full-width from the project's
  font.** The USA font has no kana or Chinese characters, and `lang-scan`
  by default leaves them alone as "the disc's own Japanese". A project
  whose language is Chinese or Japanese is built with `lang-scan --han`
  (added 2026-11-21), which draws them from the project's font, 17 px on
  baseline 18, each character advancing 19 px. In any other language a
  Chinese character is still refused on the row. (The Episode I kit's "Japanese" kind does not exist
  here; a project that names it is built as a new script.)
* **Right-to-left padding is for the field window only.** A right-aligned
  project pads the lines the field window draws (field dialogue, messages
  and tutorials). Cutscene lines, subtitles, battle and menu text are never
  padded: the game centres or places them itself, and a padded cutscene
  line was not drawn at all in the running game (PCSX2, 2026-11-21).
* **Right-to-left menu rows that start with `$rxN;`** keep the English
  line's centre (`txtarget._recentre_rows`, 2026-11-27): the build sets N
  from the width of the new text. MainMenu 0209 (*No clear data found*) was
  seen centred in PCSX2. Other menu rows stay left-aligned: the box widths
  are not decoded.
* **Battle text and program strings stay within their original bytes** when
  they hold new letters (`lang-encode`'s rule, stricter than `text-import`'s
  for the battle sections that can otherwise grow). The build names the row.
* **A program string whose control codes carry a 00 parameter cannot take
  new letters** (`lang-encode` refuses the NUL). In a right-to-left
  language the control codes at the two ends of a program string change
  places with the text, so the editor refuses such a row: when the target
  is right to left and a line of the original program string starts or
  ends with a `⟦XX⟧` code, a changed translation gets the error *this
  program string has a control code at the start or end of a line …*.
  A code in the middle of a right-to-left line is left to `langpack`,
  which warns at build time.
* **Glyph size.** Letters are drawn at 18 px on baseline row 19, where the
  retail capitals are. When a glyph would be cut off by the 20x24 cell (tall
  Arabic or Devanagari forms) the build draws a row higher, then half a
  pixel smaller, and its log says what it used.

### Room for new letters: the kanji rows

Every new letter takes a cell in the game's font. The USA program can reach
246 free cells (USA Disc 1): enough for an alphabet or a syllabary, not for
Korean, Chinese, Japanese, or a whole game in an Ethiopic or Indic script.
The USA font files still hold the Japanese kanji cells, so when a project's
letters do not fit, the build makes room by itself, in two steps:

* **Kanji rows** (1,271 letters): the program's pair gate (`FUN_00194dd0`)
  also accepts the kanji-row codes. The patched gate keeps every retail rule
  and adds the leads B0-CF and A5.
* **Second font block** (3,255 letters): the program also uploads and draws
  the half of the font file the USA release never uses (`FUN_00197380`,
  `FUN_00198C30`). Without it cells from 2048 up draw the wrong letter;
  that was seen in PCSX2.

The build log says which step was used, and *Check project* says so
beforehand. Untranslated English is not changed on USA Disc 1: no line
the game shows there reads differently under the patched gate (measured;
USA Disc 2 was not at hand). The build looks for such lines on the disc
it builds and writes them again with their original text, so the encoder
gives the letter its two-byte code and the player sees the line as before
(`txbuild.gate_conflict_rows`; a line that has no room for the extra byte
is named in the log). In this mode a typed accented letter costs two
bytes only where the game needs it: in a menu string, at a line's end or
in front of a new letter. Dialogue, battle and program text keep it at
one byte. A language that fits is built
exactly as before and its program is not touched. To refuse the patch, pin
`"unlock": "none"` in the project's target; the build then stops with "out
of font cells" and the room each step has. Past 3,255 letters the build
refuses.

In this mode every new letter is written with two bytes, because the menu
message line (`FUN_00227f38`, `FUN_00227aa8`) takes every byte from 0x80 up
together with the next one. Chinese, Japanese and Korean are drawn
full-width, in the preview and in the game alike. Letters of other scripts
beyond the first 184 land in fixed 19 px cells, so rare letters stand
wider apart than the one-line preview shows. A joining letter there
(Arabic, N'Ko, the Devanagari headline) has its joining stroke drawn on to
the edge of the cell (`glyphs.wide_image`), on the rows where the font
joins it and nowhere else, so the word stays joined with a longer join.
Seen in PCSX2 on 2026-11-30 with every Arabic letter forced into such
cells: words stay connected in the prompt, the setup and its help line. A built disc is not a retail image and
cannot be the base of another build.

Tested in PCSX2 on 2026-11-28 (USA Disc 1): Korean projects with 519 and
2,351 syllables (the Episode I data prompt, the setup, the opening scene,
the first field window), with untranslated English beside them drawn as on
the retail disc. Battles, shops and Disc 2 were not played in this mode.

### Letters added to the game's Latin font

A language that lacks a few letters (French `œ Œ Ÿ`, German `„ “`, Polish
`ą ę ł`…) gets them from the font that comes with the kit, DejaVu Sans.
They are drawn to sit like the disc's own letters (`txtarget.latin_fit`):
the build reads the rows the game font's `x` takes (rows 11-18) and the
x-height of the font file, and draws the added letters with that x-height
on that baseline (DejaVu Sans: 15.5 px on row 19). At the default size for
a new alphabet (18 px) they stood about 2 px taller than their neighbours.
A project that names `px` or `baseline` in its target keeps its own.

### Menu lines that would take their own end

The menu message line (the help line at the bottom of the setup and menu
screens; `FUN_00227f38` copies it, `FUN_00227aa8` draws it) reads every
byte from 0x80 up together with the byte after it. A line whose last letter
is a single such byte therefore takes its own end and runs on into the next
text. Seen in PCSX2 on 2026-11-28: "…de vídeo: sí" and the Russian
"Субтитры: нет" (three new letters, one byte each) were followed at once by
"Adjust screen position."; "Звук: да" (two letters) and a line ending in a
full stop were not.

The build takes care of it (`txbuild.pad_menu_ends`): after such a line of
a menu string (`.txd`) it writes one space. The space is drawn as nothing
and gives the last letter its second byte. This covers typed letters
(Spanish `í`, French `é`) and new ones (Russian, Greek, Arabic) alike, each
line of a string by itself, and the build log says how many lines it did.
The project's own text is not changed. Seen in PCSX2 after the change:
"Субтитры: нет" and "Оптика: café" stop where they should. No retail menu
string ends that way, so untranslated text is never touched. A build in
large-alphabet mode writes such a letter with two bytes and needs no space.

## Japanese as the source (`txsource.py`)

In Advanced, the Language setup can show the Japanese original above each
English line. Choose a Japanese disc of Episode II (SLPS_253.68 for a Disc 1
project, SLPS_253.69 for Disc 2). The rows stay keyed to the USA disc; the
Japanese is only shown.

The two builds are paired by code position: the same script is walked on
both discs, and when its text arguments go to the same natives in the same
order the n-th USA string is the n-th Japanese one (where they do not, only
the runs that agree are paired). Menus, the battle file, quest files and
subtitles are paired by entry when both discs have the same number. On USA
Disc 1 against Japan Disc 1:

| Category | Shown rows with Japanese |
|---|---|
| Dialogue: field | 3,234 of 3,244 (99.7%) |
| Dialogue: cutscenes | 1,551 of 1,642 (94.5%) |
| Dialogue: battle | 457 of 567 (80.6%) |
| Choices | 271 of 271 |
| Messages & tutorials | 1,131 of 1,147 (98.6%) |
| Battle text, quests, citizens, treasure, place names | all |
| Menus | 400 of 418 (95.7%) |
| Battle banners | 1,146 of 1,208 (94.9%) |
| Movie subtitles | 124 of 723 (17.2%): most movies have a different number of cues |
| Skill tutorial, save title, program text | none |

In all, 5,242 of the 5,453 shown dialogue rows get their Japanese. The
check that can be made without reading Japanese: of 2,929 paired dialogue
lines with a `[speaker]` tag, 2,921 face a Japanese line with one.

The pairing takes about three minutes the first time (176 s on a Mac). The
result is saved in the editor's cache (`source-<hash>.json.gz`), keyed to
the content of both discs and to the kit's code, so the next launch reads it
in well under a second.

## What Build does

`txbuild.py`, step by step. Steps 1 to 3 write nothing, and
`txbuild.preflight` (the page's **Check project**, `POST /tx/preflight`) runs
exactly them:

1. checks the project was made for this image (`txproject.retail_id`: the
   boot program, the overlays and the disc's tables of contents) and that
   the image is untouched (no object already moved past its chain's end);
2. checks every translation with both families; any refusal stops the
   build with a list by row, before a byte is written;
3. for a language that needs letters, runs `lang-scan` / `lang-encode` on
   the project's text (one glyph allocation for everything) and takes the
   rebuilt `font0.us` / `font1.us`;
4. clones the image to `OUT.partial` (an APFS clone on macOS, a reflink on
   Linux, a full copy elsewhere after a free-space check);
5. patches the fonts, writes the text files (`repack.patch_iso`; a bank
   that outgrows its slot is moved to the end of the image, within its
   loader's room), then the program strings in place;
6. reads every edited row back from the image and compares, checks that no
   two objects overlap, and checks that the image's UDF side still agrees
   with its ISO9660 side (`repack.udf_problems`: one UDF entry for each
   file, at its place and size). A problem fails the build;
7. renames `OUT.partial` to `OUT`. On any failure the partial file is
   deleted.

A row whose translation equals its original is not an edit: a project that
only repeats the original builds an image byte-identical to the retail one.

## Play in PCSX2

**▶ In game** (on a line) and **▶ Play in PCSX2…** (in the Build drawer)
start PCSX2 on the patched disc at a *checkpoint* near the line, so you see
the translation in the game in a few seconds instead of playing up to it.
When the project changed since the last build, Build runs first and PCSX2
starts when it is done (`playtest.py`; `cli.py tx-play`). The same feature as
the Episode III kit's.

**A place line needs no checkpoint at all.** A place's text is
`cf\en\scNNNN.sbl` and NNNN is the place number: `Game()` loads a place with
`mapSceneScriptLoad(gameWork.nextMap, 1)`, which reads `cf\scNNNN.sb` and
its language file (upstream decomp, `src/main/game_data.c`,
`src/main/ytachi_test.c`). New Game reaches it from `Title()` (OV02,
`0xA815F0`, in memory from boot): `TitleGameInit()`, `gameWork.nextMap` =
7001, return `ONE_OVERLAY + Game` (`0x011D6070`), which `main()` runs. Play
boots the patched disc and, over PINE while the logos play, writes two
things: `addiu a0,zero,NNNN` over the instruction in `Game()` that loads
`gameWork.nextMap` for that call (`0x1D6394`), and over `Title()`'s entry a
24-instruction stub that does what New Game and the developers' unreachable
start (title cursor 4) do — font reload, `menuRequestLoad()`,
`TitleGameInit()`, `nextMap` 7001 (so the story picture and its "press Start"
wait are skipped) — and returns `ONE_OVERLAY + Game`. The game skips the
title and starts in the line's place, its scene playing from the beginning;
the panel says how many lines of the scene come before yours. Once
`gameWork.mapId` is the place, both are put back, so later place changes and a
return to the title behave normally. Every line's facts say where Play lands
for it ("In game"), place groups in the tree carry a ▶, and
[LOAD-POINTS](LOAD-POINTS.md) lists all 216 load points (place, text file,
lines, speakers, first line) for planning. Not yet seen running in PCSX2: the mechanism comes from the decomp and the disc bytes (both patched words were checked against the USA executable), and the first live try is still to be done.

**Checkpoints** are PCSX2 save states taken on your own retail disc. They stay
on your computer, in `PCSX2 checkpoints/<serial>/` next to the retail image
(one library per disc serial, since the USA and Japan discs often share a
folder), and are never part of a patch (a state holds the game's code). Three
ways to make them, all in the **Play** panel:

* **Record while playing.** Turn on PINE in PCSX2 (*Settings → Advanced →
  Enable PINE*), start the game, press *Record*, and play. The kit saves a
  checkpoint each time a new place has settled: it watches the place number
  `gameWork.mapId` at `0x002B5DA8` (the upstream decomp's `gameWork` at
  0x2B5D90, field +0x18), the number in the place's script names (7001 for the
  new-game place, 8001 for `cf\sc8001.sb`). It saves through PCSX2's slot 10
  and copies the file into the library.
* **Checkpoint now**: one checkpoint, wherever you are.
* **Import from PCSX2**: the states you saved with PCSX2's own slots (F1) for
  this game.

**Which checkpoint.** A state holds the game's memory as it was, with the
retail text that was loaded at that moment, so a state alone never shows a new
translation. For the line you test, the kit looks for its text file in each
checkpoint's memory, in the order they were taken, and picks the newest
checkpoint *without* it that comes right before one *with* it: the place just
before the scene loads. From there you play on, and the game reads the scene
from the patched disc. When every checkpoint already has it, the newest is used
and the new text is swapped in where that is safe (below). When none has seen
it yet, the newest is used. You can also pick a checkpoint yourself
(*▶ here*) or boot the patched disc from the start.

**What is brought up to date** in a copy of the checkpoint (the checkpoint
itself is never changed):

| what | how |
|---|---|
| the archive directories `XENOSAGA.00` and `XENOSAGA.10` / `.20` | `xglCdArcInit` reads them at start-up to 0xB00000 and 0xB1A800 and the game finds every file through them for the whole run (upstream decomp, `documentation/architecture/files-and-resources.md`; found there, whole, in every state read); the patched disc's sizes and places are written over them, so a grown file is read whole and from its new place |
| the boot program | each changed run, where memory still holds the retail bytes |
| a text file already in memory | the whole file, when memory holds it verbatim with the rest of its last disc sector after it (the loader reads whole sectors) or it is `MainMenu.txd` / `Tutorial.txd` in its fixed buffer (`menuMainTxdBuffer`, 16 KB at 0x6A5BC0; `menuTutorialTxdBuffer`, 8 KB at 0x6A9BC0); else each changed run of the same length whose surroundings are found exactly once. The overlays' strings (OV01/OV02) take the second way |

A place's script `cf\scNNNN.sb` is linked in memory (`mapSceneScriptBuffer`,
0x3C6DC0), so it is never swapped whole; its language library
`cf\en\scNNNN.sbl` sits verbatim right behind it, at the next 2,048-byte
boundary (0x3C75C0 for place 7001, 0x3D35C0 for 8001), so a library that
still fits its sectors is swapped whole. Whether the running script then reads
the swapped library correctly was not checked: leaving the place and coming
back is the sure way.

A file already in memory whose new text is longer and is not one of those is
left as it was, and the panel says which: leave the area and come back (the
game then reads it from the patched disc), or record a checkpoint before that
scene.

**PCSX2 versions.** PCSX2 refuses a state whose format changed between
versions. The library keeps the version that made each checkpoint and skips the
others in the automatic choice (they are marked ⚠ in the panel).

**PINE serves one program at a time.** While the kit records, another tool
that talks to PCSX2 over PINE waits (seen with v2.9.175).

Measured, 2026-11-30, PCSX2 v2.9.175 on macOS, USA Disc 1: three checkpoints
taken over PINE (the title, the clear-data prompt, place 7001), then Play for
`txt:0:cf/en/sc8001.sbl:0006` with a French test project: PCSX2 loaded the
rewritten place-7001 state on the patched copy; memory held the patched
`XENOSAGA.00` and `MainMenu.txd` (read back over PINE); after skipping the
movie the game entered place 8001, read the patched `sc8001.sbl` from the disc
(read back at 0x3D35C0), and the French line was on screen. The recorder then
saved place 8001 by itself.

## Files

| File | Role |
|---|---|
| `txeditor_page.py` | the page (HTML, CSS, JS in one string) |
| `txserver.py` | its routes (`/editor`, `/tx/*`), called by `gui.py` |
| `txcatalog.py` | the table: calls each family, caches, packs for the page |
| `txfam_txt.py` | rows of everything `text-export` handles |
| `txfam_exe.py` | rows of the strings in the executables |
| `txcodec.py` | display text to bytes and back, per-row check, the disc's fonts |
| `txtarget.py` | languages, what each needs, the glyph plan and previews |
| `txlangs.py` | the language registry |
| `txsource.py` | the Japanese original from a Japanese disc |
| `txproject.py` | the project file, TSV and paste formats |
| `txbackup.py` | automatic and named backups of a project |
| `txcache.py` | the cache folder: where, how much, what is deleted |
| `txbuild.py` | the build |
| `txspeakers.py` | speaker-name table (empty here: the lines carry English tags) |

`txbackup.py` and `txlangs.py` are the Episode I kit's files, byte for
byte. `txproject.py`, `txcatalog.py`, `txserver.py`, `txeditor_page.py`,
`txbuild.py` and the first half of `txtarget.py` are its files with the
Episode I specifics replaced. `txcodec.py`, the two families, `txsource.py`
and the build half of `txtarget.py` are written for this game.

Self-tests: `python cli.py self-test` runs `txbuild.self_test`, the whole
chain on a disc built in code (no game data); it fails when the kit's font
(`fonts/DejaVuSans.ttf`) is missing. Against a real USA disc,
`python cli.py tx-selftest --iso DISC.iso --scratch DIR` runs every check
below except the six-language builds and the Japanese pairing, one line per
step (from the app bundle: `xeno-cli tx-selftest …`). Each module also has
its own `selftest --iso DISC.iso`:

```sh
python txfam_txt.py selftest --iso DISC.iso --scratch DIR     # rows, refusals, the same plan as text-import, a patched copy
python txfam_exe.py selftest --iso DISC.iso --scratch DIR     # the same for exe-import
python txbuild.py   selftest --iso DISC.iso --scratch DIR     # refusals, a build, what changed, an identity build
python txbuild.py   selftest-targets --iso DISC.iso --scratch DIR   # builds in six languages that need letters
python txtarget.py  selftest --iso DISC.iso                   # language kinds, glyph plans, previews
python txsource.py  selftest --usa DISC.iso --source JAPAN.iso
python txserver.py  selftest --iso DISC.iso                   # every route, over a socket
```

`--scratch` should be a folder on the image's own volume, so the test
copies are clones.

## What was verified

On 2026-11-21, with USA Disc 1 (SLUS_208.92), Japan Disc 1 (SLPS_253.68)
and macOS system fonts, headlessly. The browser and PCSX2 run of the same
day is at the top of this page; the 2026-11-26 round is at the end of this
list.

* **Rows.** 18,202 rows, ids unique. The text family's rows are the
  strings `text-export` writes, one for one (11,687 bank, menu and battle
  strings = textpack's own count); subtitle rows are the cues the movie
  player packs, for all 20 files; the program family's text is
  `exe-export`'s tree, file for file.
* **Same plan as the kit.** The same edits made in a real `text-export`
  tree and planned by `text-import` give the same bytes as the family (17
  objects); likewise `exe-import` (2 executables).
* **Build and read-back.** 53 translations in every category (Spanish:
  nothing drawn), one bank moved past its slot: built in 10 s, all 53 read
  back, 19 objects differ from retail and each is one the project names. A
  project of 17,350 rows equal to their originals: the image is
  byte-identical to retail.
* **New letters.** Builds in French, Polish, Russian, Cherokee, Arabic and
  Hindi (14 rows each, across field and cutscene dialogue, menus, choices,
  battle text, subtitles and program text): 1 to 13 new glyphs, both font
  files patched, every edited row read back as glyph codes, no other row of
  the image changed. 16 to 26 s each. A line of each, drawn from the built
  image's font files, was looked at for Russian and Arabic (joined, right to
  left, the `[Canaan]` tag first).
* **Refusals.** A string over its slot, a dropped `%` conversion, a
  tutorial command, letters the font lacks, a NUL, a project for another
  disc, a patched image as the base, an output that is the retail image, a
  second build of the same output: each refused, by row where there is one,
  with nothing left on disk.
* **The window.** The real `gui.Handler` on a socket: the page is served
  with its token, the catalog, checks, previews, wrap, project save, TSV
  export, and the Build button's route, which ran `cli.py tx-build` as a
  job and produced an image whose 32 edited rows read back. A POST without
  the token and a request from another origin are refused. The page's
  script passes `node --check`.
* **Japan as the disc.** The text family reads Japan Disc 1 (19,212
  strings), plans the same bytes as `text-import` and a patched copy reads
  back. See the limitations.
* **2026-11-26.** `txserver.py selftest` without a disc and on USA Disc 1
  (among them: the speaker tag is not measured, field-window
  rows get no Wrap to fit and the window-lines warning, Wrap to fit breaks
  a cutscene line to its guide and works for French with `œ`, a French
  line with `œ` gets a width and Wrap to fit from the checker, a save with
  no project or no version is refused, a deleted project is not recreated,
  a stale restore is refused, two open discs with no `iso` give 404);
  `txbuild` with a lock left by an ended process; `txfam_txt` and
  `txfam_exe` refusing to patch the retail image; `cli.py self-test` and
  `gui.py --self-test`. In Chrome: French starts with `œ` set up, a line
  typed before the project asks before it replaces one, a project of the
  other disc is read only, build-log ids are links. The screenshots in
  [TRANSLATING.md](TRANSLATING.md) were taken from the page that day.
* **2026-11-27.** Self-tests only: `cli.py self-test`, `gui.py
  --self-test`, `txserver.py selftest` without a disc and on USA Disc 1,
  the `txfam_txt` and `txfam_exe` selftests on USA Disc 1, and
  `txeditor_page.py selftest`. They cover: a texture-modded copy is listed
  as changed (whole-image CRC32 against the retail disc), a slow read is
  shown as "checking", an image that cannot be read says so, the shared
  lock is not held while a disc's catalog is built for the first time,
  cutscene and battle lines are listed under "Speaker not recorded", and
  `[Name]` tags up to 64 characters count. After them a Spanish and a N'Ko
  project were built and booted in PCSX2: the first cutscene line of sc8001
  and a few menu buttons (such as the Configuration screen's) showed the
  translation. The N'Ko line shows the joining gaps described under
  [Languages](#languages).
* **2026-11-27 (later).** The self-tests above, plus the `txproject`,
  `txtarget` and `txbuild` selftests on USA Disc 1. In Chrome, against a
  local server: the disc picker with 17 and with 18 discs, the tree, the
  Arabic setup, the header and Output ISO, New then Cancel, the movie's
  bytes left in a subtitle row's status line, and a disc whose
  whole-image check failed in its own picker row. Not built into an
  image or booted.
* **2026-11-27 (round 4).** Joining letters, boot safety, placeholders and
  the start of the game. Booted in PCSX2 by the fixers, each on its own
  build: Arabic and N'Ko joined in the sc8001 cutscene (lines 0006 and
  0008), MainMenu 0207, 0209 (re-centred) and 0214, and the sc1010 field
  window. Each of the 131 program strings the game reads as data was
  changed alone or in groups: three stop the boot at a black screen, the
  rest reach the title. A build that changes every shown row (11,053) boots
  to the first cutscene. A probe build told the start-up screens' twin rows
  apart (Yes/No 0520/0521, ON 0366, the name card's 0009/0000/0012). The
  placeholder rules were checked against the scripts, not in the game.
  Then all of it was put together in one tree and checked by every
  self-test and `node --check`; that integrated tree has not been booted.
* **2026-11-28 (second batch).** Check project, the kit's own font, the
  UDF check, the cache, `tx-selftest`, the stand-alone editor. Nothing was
  booted in PCSX2.
  *By the self-tests on USA Disc 1:* `txbuild.preflight` passes the sample
  project, names a locked line and a line the game reads as data row by
  row, and refuses another disc's project and an empty one, writing
  nothing; a French project with no font builds, its `œ Œ` drawn from
  DejaVu Sans, reads back as glyph codes, and its two font files equal
  those of a project that names `fonts/DejaVuSans.ttf`; the finished
  build's UDF side agrees with ISO9660, and the same build with the UDF
  update switched off is refused with nothing left; the server answers
  `/tx/preflight`, `/tx/cache` and marks French and German *ready · a few
  letters added*. On Japan Disc 1 (`txserver.py selftest`): a language
  that needs new letters is marked as needing a USA disc and the
  whole-project check refuses it with that reason. On discs built in code:
  a copy whose text was changed in place keeps the retail id and gets its
  own cache entry; the cache's limits, its refusal of the kit's folder and
  of a disc's folder, and the hand-over from `~/.cache/xs2-txeditor`.
  `cli.py self-test` fails when `fonts/` is taken away.
  `cli.py tx-selftest` on USA Disc 1 passes all twelve steps (about five
  minutes). `txsource.py selftest` with Japan Disc 1: after a relaunch the
  pairing is read back from the cache in 0.4 s.
  *In Chrome, against a local server with a cache folder of its own:* after
  a file that is not a disc, step 1 says *could not read*; the Language
  setup lists French as *ready · a few letters added*, says *Nothing to
  choose*, draws `Cœur naïf, Œuvre` in the Try-it box and lets **Next**
  through with no font; **Check project** passes a French line with `œ`,
  then lists an injected locked line as a link (*Show them* opens it),
  and the next check takes the error back once the line is cleared;
  **Build** stops at that check, then builds the French project in 20 s
  (the image's line was read back and drawn from its font files
  afterwards, UDF side clean); **Bulk ▾** shows the cache folder with its
  size and clears it on the second click; a project of the other disc
  loads no hidden lines and its Language setup refuses **Apply**; an edit
  made while another disc was being read is saved first; on Japan Disc 1
  the list says *needs a USA disc*.
  *The stand-alone editor* (`python build.py --editor` on macOS, Apple's
  Python 3.9 with PyInstaller 6.21): a 63 MB
  `Xenosaga-II-Translation-Editor.app`; its `xeno-cli self-test` and
  `--self-test` exit 0, `xeno-cli`'s output arrives line by line, and
  `xeno-cli tx-selftest` on USA Disc 1 passes all twelve steps.
  Started through LaunchServices (`open`) on a free port it sends `/` to
  `/editor`, serves the page without the *Extractor cards* link, and
  lists French with the font from inside the app. The Windows bundle and
  the release workflow were not run.
* **2026-11-28 (the merged tree).** Everything of that day in one tree:
  large alphabets, the joining change, the fixes from the Episode III
  editor, the second batch above, the sizing of added letters and the
  menu-line warning. Every self-test passes on it, `cli.py tx-selftest`
  included. *In Chrome:* Polish is listed *ready · a few letters added* and
  its sample sentence is drawn with the added letters at the height of the
  game's own; **Check project** passes a nine-line Spanish project.
  *In PCSX2 (USA Disc 1, two discs built by `cli.py tx-build`):* a French
  project with no font named (the `œ` of "sœur", "cœur", "œil", "bœuf"
  drawn from DejaVu Sans at 15.5 px, level with the letters around it, in
  the Episode I data prompt and a setup help line; the help line that
  ends in "activé " with a space after it stops where it should); a
  Russian project before and after the menu-line change (before:
  "Субтитры: нет" runs on into "Adjust screen position."; after: it and
  "Оптика: café" stop where they should, the build having added the
  space itself); and the
  2,351-syllable Korean project, for which the build opened the second
  font block by itself (the prompt, the setup rows and help line, the
  *End setup?* window, then the opening movie with its English subtitle
  drawn as on the retail disc).

## Limitations

* **Seen in the game for a few languages only** (see the top of this
  page and What was verified). The field window with right-to-left padding
  was not reached. The round-4 fixes were booted one by one; the tree that
  holds all of them together was checked by the self-tests only.
* **The field window's lines per box are not decoded**, so its warning
  counts window lines, not boxes.
* **A Japan disc as the base** (2026-11-21). It opens with its text files
  (11,669 lines shown on Disc 1); the program's strings are read on the USA
  build only, so there are none. Dialogue a script names by pushtext alone
  may get longer than the Japanese (it moves to the end of its script, see
  SCRIPTS.md); strings a table points at, and those in scripts with no known
  loader room, stay within their place. The language list and every check
  use the Japan font (`txcodec.JP_NATIVE`, 3,822 characters past ASCII:
  kanji, kana, Greek, the Russian alphabet; no accented Latin), so on a
  Japan disc Russian and Japanese are ready and Spanish, French or German
  need their accented letters drawn. **Drawing new letters into the Japan
  font is not written yet** (`lang-scan` refuses that build): 190 of its 192
  proportional cells hold kana and symbols some Japanese text can use, so a
  glyph needs a cell the translation has freed. Until then a Japan-disc
  project builds only in letters the font has (plain ASCII Latin, Russian,
  Japanese). The editor says so where it used to ask for a font: the
  language list marks such a language *needs a USA disc*, the checker says
  the letter is not in the Japan font, and Check project refuses the
  project with that reason. Seen in PCSX2: 22 longer English lines in the first cutscene.
* **USA Disc 2** (2026-11-21): every editor self-test (server, text and
  program-string families, build, languages) passes on it, including edits
  to its own 1,317 movie subtitle lines; nothing from it has been booted.
* **One project per disc**, carried over by TSV (above). A project of the
  other disc opens read only.
* **No width for a new script** until the build; a few drawn letters in a
  Latin language are measured as `m` (see Length, above).
* **Hidden program strings.** On the retail USA executables the code
  analysis decides; on any other executable only the text rules apply. The
  lock list was checked by boots up to the first cutscene, not through
  shops, saves or battles.
* **The small header font** (window titles, the NO DATA tile, the name
  card) draws Latin letters and digits only. Drawing new letters into it
  needs that font read first.
* **Right-to-left menus** stay left-aligned, except rows that start with
  `$rx` (above).
* **The pseudo-translation helper of the Episode I kit (`pseudoloc.py`) is
  not ported**: it reads that kit's tree format.
* **Large-alphabet mode is not played through.** Korean builds were booted
  from the title to the first field window; battles, shops and Disc 2 were
  not played in that mode.
* What the kit cannot write, the editor cannot either: words drawn into
  pictures and movies (`text-coverage` lists them), and a subtitle file for
  a movie that has none.
