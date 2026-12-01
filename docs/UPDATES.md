# Updates

## 2026-12-01: recording checkpoints waits for the game

* **"Record while I play" can be started together with PCSX2.** It used to
  stop at the first answer PCSX2 refused, which is every answer while the
  BIOS starts. It now waits for the game, and stops only when PCSX2 goes
  away.

## 2026-11-30 (last): undub, seen in a battle, a first step for the Japanese set

* **Undub: `python cli.py tx-audio`.** The voices and movies of a build
  are a choice of their own. This command copies a disc and puts the OTHER
  release's voice and movie files into the copy: the USA disc (or a
  translation built from it) with the Japanese voices, or the other way
  round. Both releases name these files alike; on Disc 1, 337 voice files
  and all 21 movies differ (3.4 GB) and are replaced, each read back and
  compared with the other disc's; music and effects are the same files and
  stay. The text is not touched. It takes about half a minute.
  `--only voices` or `--only movies` swaps one kind. Files larger than the
  place of the ones they replace go to the end of the image, so the image
  can be larger than a single-layer DVD.
  **Seen in PCSX2:** USA Disc 1 with the Japanese files plays the opening
  movie, the opening scene and the first field with the English subtitles
  in place. Disc 2 was not built: the USA Disc 2 is not on this machine.

* **Large-alphabet mode was played into a battle.** A Korean build with
  2,350 syllables (second font block in use, 9,738 lines) was played from
  New Game through the first field into the first battle and its result
  screen, and the main menu was opened: tutorial and target windows, the
  attack banner, the SPECIAL list with its explanation, the result's item
  box, the menu's help lines and item list all show the right letters, and
  the untranslated English beside them is unchanged. No shop comes that
  early; none was seen.
* **A hidden line of the disc no longer stops a large-alphabet build.** With
  battle text in the project, the build recoded a developer placeholder the
  player never sees (6 bytes) into 9 and refused the whole build over it.
  Such lines, and program strings nobody changed, are now written back as
  they are.
* **`python cli.py tx-rebase`** makes a project for the JAPANESE disc's
  language set out of the USA disc's English, or out of a translation made
  on the USA disc. Which disc a translation is built on is a choice of its
  own: some languages fit the Japanese set better, whatever the translator
  read. It pairs the two discs and fills 8,657 of the Japanese disc's
  11,506 visible lines; the report says what it could not carry (battle
  names longer than their place, most movie subtitles, program text).
  **A first step.** Seen in PCSX2: the Japanese program draws Latin letters
  wide and fixed-width, so lines run off their windows; a line that starts
  with `$han1;$prop1;` is drawn proportionally and fits. Russian on the
  Japanese disc is complete and fits.

## 2026-11-30 (later): the items left open

Self-tests pass. Seen in PCSX2 where it says so.

* **Joining letters stay joined in fixed-width cells.** A project with
  more than about 180 letter shapes puts the rarest in fixed-width cells,
  which have no width of their own, so a narrow joining letter stood apart.
  The build now draws its joining stroke on to the edge of the cell, on the
  rows where the font joins it (the baseline stroke of Arabic, the headline
  of Devanagari; a stem at the edge is not smeared). Seen in PCSX2 with
  every Arabic letter forced into such cells: the words stay connected.
  The build log says how many joining letters got such a cell.
* **Original lines that large-alphabet mode would misread are repaired.**
  A line of the disc with a lone `°`, `¥` or `À`-`Ï` in front of another
  accented letter would draw one wrong sign once the kanji rows are open.
  The build finds such lines and writes them again with the right codes.
  USA Disc 1 has none; this makes Disc 2 safe without having measured it.
* **In large-alphabet mode a typed accented letter is two bytes only in
  menu strings.** Elsewhere it stays one byte, so a battle or program
  string that is exactly full no longer grows by one.
* **Marks the font raises or lowers** (Arabic vowel signs) are compared at
  the height they are drawn at when two letters are tested for touching.

## 2026-11-30: after the final review by four outside models

GPT Astra, Gemini Pro, Kimi Pro and DeepSeek Pro read this round's changes
(the brief and their answers are in the workspace's `docs/panel/`). Each
point below was reproduced here before it was changed. Self-tests pass;
nothing in this entry was booted except where it says so.

* **`txbuild.py unlock` never replaces an untouched original either.** The
  manual command shares the build's guard, patches its copy under another
  name, and leaves a file already at `--out` alone when the patch is
  refused. A file that cannot be read is not replaced.
* **The menu-line space is added in large-alphabet builds too,** for the
  few endings the encoder cannot write with two bytes (a lone `FE` or
  `FF`, a typed escape).
* **Every cell a plain build can hand out is checked against the original
  text.** The cells of the lone bytes `9F`, `FE` and `FF` were left out of
  that scan. On USA Disc 1 the original text uses none of them.
* **A half-applied large-alphabet patch is recognised.** One patched site
  among retail ones was read as "no patch".
* **A line the large-alphabet encoder cannot write safely is refused in
  every path,** also when the line has no letter of the new script.
* **Import TSV:** text changed while the check was running is checked
  again, and the project is compared once more after the checkpoint.
* **Check project** drops an answer about text you edited meanwhile and
  asks you to check again.
* **The first save retry comes after 5 s** (it was 10).
* **Two builds that find the same stale lock:** only one takes it over.
  A lock file with junk in it ages out after a minute.
* **The server reads a disc's id from the image** when it has no catalog
  in memory, so a project of another disc is refused then too.
* **The cache's size limit counts only what it can remove.**
* **A disc that cannot be read** no longer leaves the previous line open
  for editing.
* **Guide:** which Arabic letters keep a gap (those that do not join the
  letter after them), what a failed build leaves, how to clear the cache,
  where the TSV file goes, how to open the disc in PCSX2.
* **Left open then, done since** (the entry above): joining letters in
  fixed-width cells, and original lines that large-alphabet mode would
  read differently.

## 2026-11-28 (second batch): Check project, a font that comes with the kit, the cache, the editor as its own download

Checked by the self-tests on USA Disc 1 (with test builds on clones), in
Chrome against a local server, and by building the stand-alone editor on a
Mac and starting it. Nothing here was booted in PCSX2.

* **Check project.** A new button next to Build runs the build's own checks
  over the whole project and writes nothing: the disc, the language setup,
  locked lines, lines the game reads as data, the room of every text file,
  and the new letters drawn and placed in the font. The lines it refuses are
  listed as links and join the *Errors only* filter. The next check replaces
  them. Build runs the same check first and stops when something is refused.
  Terminal: `txbuild.preflight`, `POST /tx/preflight`.
* **A few missing letters need no choice.** French (`œ Œ Ÿ`), German
  (`„ “`), Polish and the other Latin-script languages that lack a few
  letters are listed as *ready · a few letters added*. The build draws those
  letters from DejaVu Sans, which now comes with the kit (`fonts/`, with its
  licence), so the disc is the same on every machine. A font you choose in
  the Language setup still wins. The build log says which font it took.
  `cli.py self-test` fails when the kit's font is missing.
* **On a Japan disc the labels say what is true.** New letters cannot be
  drawn into the Japan font. A language that needs any is now marked *needs
  a USA disc*, the setup offers no font for it, and the checker says the
  letter is not in the Japan font instead of asking for a font.
* **The build checks the UDF side.** After the read-back the build compares
  the image's UDF entries with its ISO9660 files and fails on a difference.
* **The cache has one place and a limit.** The editor's cache moved to the
  system's cache folder (`~/Library/Caches/xs2-txeditor` on macOS,
  `%LOCALAPPDATA%\xs2-txeditor\Cache` on Windows, `~/.cache/xs2-txeditor`
  elsewhere; `XS2_TX_CACHE` moves it). Entries are compressed (a disc's
  table is about 0.5 MB, 6.5 MB before) and trimmed to 8 discs, 6 pairings,
  300 MB and 60 days. A changed copy of a disc no longer reads the retail
  disc's table: the entry is named after the text files' bytes too. **Bulk ▾
  → Clear the editor's cache** shows the folder and deletes it;
  `python cli.py tx-cache [--clear]` does the same. The old entries in
  `~/.cache/xs2-txeditor` are removed on the first run; the font list and
  the image checks are carried over.
* **`python cli.py tx-selftest --iso DISC1.iso [--scratch DIR]`** runs every
  editor check on your own USA disc, test builds included, one line per
  step. It works from the app bundle's `xeno-cli` too.
* **The Translation Editor is its own download.** `python build.py --editor`
  builds `Xenosaga-II-Translation-Editor` with its own runtime (`--all`
  builds the Extractor too), and runs the bundle's self-tests. It opens on
  the editor and has no *Extractor cards* link. The release workflow zips it
  for Windows and macOS. The macOS launcher-only app that needed the
  Extractor app beside it is gone.
* **Small things.** After a disc that cannot be read, step 1 says *could not
  read X* instead of *reading X…*. A project of another disc no longer makes
  the page load the hidden lines. Edits not yet saved are saved before the
  open disc changes. Language setup's **Apply** refuses on a read-only
  project.

## 2026-11-28: room for large alphabets, fixes from the Episode III editor, easier first steps

Self-tests pass. Booted in PCSX2 on USA Disc 1: Korean builds with 519 and
with 2,351 syllables (the Episode I data prompt, the setup, the opening
scene, the first field window) with untranslated English beside them, and a
Spanish build for the menu-line finding below.

* **Room for large alphabets: 246 → 1,271 → 3,255 new letters.** Korean,
  Chinese or Japanese did not fit the font's 246 free cells. The build now
  makes room when a project needs it: first the font's kanji rows (the pair
  gate `FUN_00194dd0` of the copy's program also passes the kanji-row
  codes), then the font's second block, which the USA release never
  uploads. A language that fits builds byte for byte as before, with the
  program untouched. Untranslated English is not changed. Chinese, Japanese
  and Korean are drawn full-width at 17 px. New: `lang-scan --unlock` and
  `--mono`, `txbuild.py unlock`. Details:
  [TRANSLATION-EDITOR.md](TRANSLATION-EDITOR.md), *Room for new letters*.
  ![Korean in the game](images/ingame-xs2-korean-prompt.jpg)
* **Letters added to the game's font match the letters around them.** An
  added `œ` or `ł` was drawn at the size for a new alphabet and stood about
  2 px taller than its neighbours. The build now measures the disc's own `x`
  and draws added Latin letters with the same x-height on the same baseline.
* **A menu line no longer runs on into the next text.** Seen in the game:
  the help line "…de vídeo: sí" was followed at once by "Adjust screen
  position.", and so was the Russian "Субтитры: нет". The menu message line
  reads every high byte together with the byte after it, so a line that
  ends in a single such byte takes its own end. The build now writes one
  space after such a line, for typed letters (`í`, `é`) and new ones
  (Russian, Arabic) alike. Nothing to do in a project; both lines were
  seen ending correctly in PCSX2 afterwards.
* **From an independent review of this round** (every point reproduced
  before it was changed):
  * **Import TSV** never puts a tab or the word `done` into a translation.
    A notes column after the state, an empty state cell and a header row
    that a sort moved are all read correctly.
  * A project's pinned `"unlock": "none"`, `px` or `baseline` survives
    **Apply** in the Language setup.
  * Hindi, Bengali, Gurmukhi and Mongolian: a letter's joining sides no
    longer depend on what else the project holds. The editor shapes those
    scripts with no script tag, and the partner letter is now found from
    the letters themselves.
  * A build with **replace if it exists** refuses to replace a file that
    is an untouched original disc.
  * A failed save while the next disc is being read keeps the disc as it
    was. The "file gone" question waits until an open dialog is closed.
    The whole-project check can no longer leave Build disabled.
  * The font list of a language the kit's font serves starts with that
    font, so another choice can be undone.
* **Joined letters: the preview spaces them as the build does.** A glyph's
  joining sides now come from the font alone (each cluster is also shaped
  beside a partner letter), and two glyphs count as joined when they meet
  over half a pixel of height, not at a single point. Geeza Pro and Damascus
  no longer join reh to waw.
* **From the Episode III editor:**
  * A failed save tries again by itself (after 5 s, then up to once a
    minute). A project file moved or deleted while open offers **Save it
    again here**.
  * A build belongs to the project and the disc it was started for. A
    project opened while another one builds does not get that build's
    "disc is ready".
  * **Import TSV** checks first: it says how many lines are new and how
    many would replace a translation, then **Import N rows** applies that,
    after a checkpoint. A refused export is a message, not a downloaded
    error page. Rows pasted without the header line keep their state.
  * The hidden lines are read again when the disc changed on disk between
    the two reads. A language's needs are worked out again for each disc.
  * A request that names a disc that is gone is refused, not answered with
    the USA rules. Saving and backups still work without the disc.
  * The server refuses to save a project made for another disc (the page
    already did).
  * The packaged app shows the build log as it runs.
* **The disc picker names each disc** (USA Disc 1, Japan Disc 2…) next to
  its file name, USA first. A list the disc check could not make says "not
  checked" instead of "changed copies".
* **A click on a code chip types that code** into the translation at the
  cursor. Codes such as `⟦0C⟧` cannot be typed on a keyboard.
* **A Guide link** at the top of the page opens the beginner's guide. The
  guide's pictures show the page as it is now.
* **Check project is dimmed until there is a disc and a project**, like
  Build, and its tooltip says which step comes first. Its "nothing the
  build would refuse" message stays for eight seconds.
* **Language setup: the old picture is dimmed** while a new one is drawn,
  so a preview of another font or language is not mistaken for the new one.
* **Font list.** A serif face (Palatino) was offered first for every
  Latin-script language, because its name contains "latin". Names now match
  by whole words.

## 2026-11-27 (round 4): joining letters, lines the game reads as data, the start of the game

Booted in PCSX2 on USA Disc 1: an Arabic and a N'Ko build (a cutscene
line, two menu prompts, a centred pop-up and a field window line of
each), and a build that changed every line the editor offers (10,931 text
rows and 122 program strings), which ran from the title to the first
cutscene line. Self-tests pass.

* **Joining letters touch.** The game's print routine leaves one blank
  column on each side of every letter, so joined Arabic or N'Ko letters
  showed a 2 px gap at every join. The build now draws each letter up to
  the edge on the sides where the font joins it to its neighbour. Letters
  that do not join (alef, dal, reh, waw, the comma, the full stop) keep
  their gap. It is on by itself for Arabic, Syriac, N'Ko, Adlam, Mandaic,
  Hanifi Rohingya, Mongolian, and for the headline of Devanagari, Bengali
  and Gurmukhi. Advanced has a **letters touch (joining scripts)** box in
  Set up…. The preview draws the same thing as the build.
  ![Arabic and N'Ko in the game, joined](images/ingame-xs2-arabic-nko-joined.png)
* **Centred menu lines stay centred** in a right-to-left language: a
  `.txd` line that starts with `$rx` is moved by the difference in width.
  Other menu lines stay on the left.
* **Punctuation shared by scripts** (، ؟ in a N'Ko line) no longer stops a
  build with "characters of no scanned script".
* **Lines the game reads as data are locked.** About half of the program
  strings the editor used to offer were file names, module settings,
  library tags and script command names. Three of them stop the game at a
  black screen when changed: `cdrom0:\IOP\IOPRP271.IMG;1`, `spucore=1`
  and `.IRX;1`. The editor now tells these from player text by reading
  what the program does with each string. They are hidden and locked (122
  program strings are offered, 239 before), and the build refuses a
  project that changes one and names the line. When a project already
  holds such a line, the page says so and offers **Clear these**.
  Fifteen real lines that were hidden before are offered again: five
  memory card prompts, the disc read error, six help lines, `Eva`, `EXP`
  and `%dG`.
* **Japanese developer placeholders** left in the USA data (予備１,
  ＣＲＥ００６, test messages) are hidden; 75 battle-text rows were shown as
  `£Ã£Ò…` before. Advanced shows them with the Japanese they spell. The
  tutorial lines of two battle scripts (53 rows) were hidden by mistake
  and are offered again under Battle dialogue.
* **Start of the game.** The sidebar's first group lists the first
  screens in the order you meet them: the title, the Episode I data check,
  the setup, the opening movie, the first scene, the main menu and Load.
  **Not in this editor** lists the words that are part of pictures.
* **The small header font.** Window titles, the NO DATA tile and the name
  card of the main menu are drawn with a second font that has Latin
  letters and digits only. A line drawn with it warns when it holds a new
  letter.

## 2026-11-27 (last): warnings, wording, previews

Checked by the self-tests, and the Try it box in Chrome. Not built into
an image or booted.

* **Estimated widths do not warn.** A cutscene line with new letters gets
  an estimated width. It no longer turns red or warns about the screen
  edge: the game-font preview shows the real width. The warning names
  **Wrap to fit** only when the button is there.
* **Choices and translation memory.** When a choice has the wrong number
  of lines, the memory line says the copies wait until there is one line
  per option.
* **Movie subtitles.** The movie-room error no longer starts with the
  file's disc path. "1 byte" and "1 note" are singular.
* **Bulk menu.** Import TSV names the four columns.
* **Previews.** A preview of a new script starts at the target's own size
  unless the text has the letter that needed a smaller one. An older
  preview no longer replaces a newer one. The Try it box says that it is
  drawing while the first image comes.
* **Builds.** The log promises a whole-image read only when one will
  happen. `txbuild.py selftest` removes its work folder.

## 2026-11-27 (later): checks, TSV state, movie room, picker

Checked by the self-tests (`cli.py self-test`, `gui.py --self-test`,
`txserver.py selftest` without a disc and on USA Disc 1, the family,
target, project and build selftests on USA Disc 1, `txeditor_page.py
selftest`) and in Chrome (the disc picker, the tree, the Arabic setup, the
header and Output ISO, New then Cancel, the movie room in the status
line). Not built into an image or booted after these changes.

* **Choices.** A choice whose translation has another number of lines
  than the English is an error. Each line is one option, and the game
  acts on its number. Translation memory no longer copies such a text.
* **TSV state.** Export TSV writes a fourth column, `state`. On import a
  line with the same text keeps its state, a changed line becomes a
  draft, and a new line takes the state column. Disc 1 to Disc 2 keeps
  done lines done. Three-column files still import.
* **Movie subtitles share their room.** Each subtitle row shows how many
  bytes are left for its movie. The check sends the movie's other lines,
  so a shared overflow shows on the row, not only at the build.
* **Field lines.** A `[Name]` tag left out, moved or changed is a warning.
  For right-to-left languages a leading `:` (or `-`, `*`, `>`) of a menu
  line gets a warning with the fix.
* **New scripts get an estimated width** (each letter counts as `m`),
  shown as "about N px (estimate)". Left-to-right new scripts get Wrap to
  fit.
* **Cutscene lines.** Past the 466 px guide the number turns orange and
  the line stays OK. Past 500 px it is a warning: the screen is about
  512 px. The new-letter byte estimate is a grey note, not a warning.
* **Right-align is off by default** for right-to-left languages, as the
  guide says. Simple mode says which applies.
* **Hidden rows.** The `-reserve-` placeholders of `MainMenu.txd` and three
  debug strings of the program (`SE BGM ADX VOL`, `MASTER BGM SE ADX`,
  `.filelist`) are hidden. Categories with nothing to translate are left
  out of the tree in Simple mode.
* **Disc picker.** The list of found discs scrolls, so the Select button
  stays in the window with many discs. Only a disc the whole-image read
  found untouched gets the check mark. The disc you chose is read first.
* **Faster previews.** A program-string preview in a new script went from
  about 18 s to under 1 s once warm. A slow preview for older text shows
  dimmed until the new one comes.
* **Lines typed with no project** stay with their disc when you open
  another one, and come back when you open it again.
* **Builds.** When the output is held open by another program (PCSX2),
  the verified image is kept as `.partial` and the message says what to
  do. Whole-image checks run one at a time.
* **Launcher.** A quick relaunch gets port 20892 back. When no port is
  free, the kit says so instead of opening `localhost:0`.

## 2026-11-27 (later): the translation guides

* **TRANSLATING.md.** Step 1 says that a click on a found disc only
  selects it; **Select** or a double-click opens it. Esc says that the right
  side keeps showing the line. Section 6 has rows for the byte estimate of
  new letters and for a movie's subtitle room. Translation memory says
  that drafts also go to other kinds of text with the same English, such
  as battle data. **Use original** says that the line then counts as
  translated. The space note names Linux drives with copy-on-write too.
* **N'Ko and Adlam** take their joined shapes, but each letter sits in its
  own cell, so the joining line shows small gaps, in the preview and in the
  game. Both guides said the letters join.
* **What was checked** is now the same in both guides, with the
  2026-11-27 round and the Spanish and N'Ko builds seen in PCSX2.
* **This page** is in date order again (the UDF entry of 2026-11-26 sat
  among the 2026-11-21 ones).

## 2026-11-27: locks, modded copies, speakers, N'Ko

Self-tests pass (`cli.py self-test`, `gui.py --self-test`, `txserver.py
selftest` without a disc and on USA Disc 1, `txfam_txt`/`txfam_exe`
selftests on USA Disc 1, `txeditor_page.py selftest`). Nothing here was
built into an image or booted.

* **A cold catalog build no longer holds the server.** The first read of a
  disc (about 130 s for Japan Disc 1) used to hold the server's lock, so a
  save, a project read or another disc's check waited for it. Each disc is
  now built once, outside the shared locks, in the server and in the text
  and program-text families; other discs and saves go on meanwhile.
* **A texture-modded copy is no longer listed as untouched.** Detection now
  also compares the whole image with the archive CRC32 of the retail disc
  (read once and cached). Such a copy is listed under "Changed copies" as a
  texture/data-modded copy, and a build from it logs that its other changes
  carry into the output. `python3 txproject.py image-check --iso X.iso`.
* **Speakers.** Cutscene and battle lines have no speaker in the game's
  data (`cfe.setMes`, `bat.msgPut`); By speaker now lists them under
  "Speaker not recorded" instead of mixing them with narration. Message
  windows with a `[Name]` tag (928 lines on USA Disc 1) are now listed by
  name, and tags up to 64 characters count, which adds the
  `[Mass-Produced 100-Series Observational Unit]` lines.
* **N'Ko, Adlam and Hanifi Rohingya** are no longer refused: `lang-scan`
  knows their letters, and they are drawn right to left like Arabic.
* **`xtx.py`** no longer imports a `lex` module the kit does not have; the
  material reading it needs is in the file (Episode II discs have no
  `.lex`, so this path is not used on them). `python3 xtx.py --self-test`.

## 2026-11-26: the translation editor catches up with Episode I

A review against the Episode I editor (v1.3.0) found the gaps below. These
are fixed; what is left is at the end. Self-tests pass (`cli.py self-test`,
`gui.py --self-test`, `txserver.py selftest` without a disc and on USA
Disc 1, `txbuild`); the page was checked in Chrome. No image built after these fixes has been
booted.

* **A home port, 20892.** The editor opens at the same address each launch,
  so the browser keeps the disc, the project and the switches. If the port
  is taken it uses another one. `PORT=` still overrides it.
* **A beginner's guide,** [TRANSLATING.md](TRANSLATING.md), with screenshots
  of the page, and a "Translating the game" section in the README.
* **French starts right.** Accepting the default French used to save a
  project that refused `œ Œ Ÿ`. French now starts set up to draw those three
  letters from a font.
* **Field-window lines are measured as the game draws them.** The `[Name]`
  speaker tag is no longer counted in widths or drawn in the preview (the
  game never draws it). Field dialogue and messages get no Wrap to fit,
  since the window wraps by itself; instead a warning comes when a line
  fills many more window lines than its original. Cutscene and subtitle
  guides now say they are the widest original line, not a box.
* **Wrap to fit works for French, German and Polish.** A letter drawn from
  a font (`œ`, `„ “`, `ł`…) is measured as an `m`, so these lines get a
  width, the length warnings and the Wrap to fit button.
* **Saves are safer** (from the Episode III editor). Open, New, Restore,
  Export TSV and Build wait for the last save and stop if it failed. A
  failed backup is reported. Restore is refused when the project changed in
  another tab. Lines typed before a project exists warn before the page is
  left, and ask before they replace a line the project already has.
* **A project of the other disc is read only,** with a dialog to open or
  make one for the open disc. Before, Disc 2 edits could be saved into a
  Disc 1 project.
* **Right-to-left program strings** with a control code at the start or end
  of a line are refused on the row: the encoder would swap the code and the
  text.
* **The Japanese source is kept on disk** (`~/.cache/xs2-txeditor/`), so
  only the first pairing takes minutes.
* **Smaller fixes:** build-log ids are links again; text for a Japan disc no
  longer says "USA"; `pa-Arab` resolves to Arabic script, right to left; a
  script that fails to parse says "script not read"; a stale `OUT.lock` on
  Windows no longer blocks builds forever; the build and both families
  refuse to patch the retail image itself; the server's save, project and
  catalog routes follow the Episode III ones; Episode I leftovers are gone.
* **Still open:** the Episode III kit's bundled fallback font and its
  clearable catalog cache are not ported; how many lines one field-window
  box holds is not decoded.

## 2026-11-26: UDF kept in step when a disc grows

* **`udf.py`, `repack.sync_udf`, `repack.udf_problems`.** `patch_iso`,
  `patch_fs_file` and `relocate_fs_file` used to fix only the ISO9660 half of
  these ISO9660 + UDF discs. Now each one also rewrites the UDF half: end
  anchor in the last sector (a grown image gains one sector for it),
  partition and integrity sizes, and the UDF file entry of a moved or resized
  ISO9660 file. Copied from the Episode III kit. Its descriptor handling is
  ported from Anzinono's
  [xenosaga3-translation-kit](https://github.com/Anzinono/xenosaga3-translation-kit)
  (MIT). Checked: USA Disc 1 and Japan Disc 1/2 pass `udf.check` untouched;
  a USA Disc 1 copy with `cf\en\sc1410.sbl` grown and `OV01.OVL` relocated
  passes it after each step, and pycdlib's UDF reader returns all 21 files
  with the same bytes as ISO9660. Not booted in PCSX2 (the game reads
  ISO9660, unchanged apart from the extra sector). `cli.py self-test`
  passes.

## 2026-11-21: Chinese and Japanese in the editor, field-window padding

These two changes were made during the four-language test of 2026-11-21
and were missing from these notes.

* **`lang-scan --han`** (`langpack.py`, `txtarget.draws_han`). A project in
  Chinese or Japanese now draws Han characters and kana as new glyphs from
  its font. Before, they were left alone as "the disc's own Japanese" and
  the build refused them. The room is the same: about 240 different
  characters in the whole project, so a short text works and a full
  translation does not. In any other language a Chinese character is still
  refused.
* **Right-to-left padding only in the field window** (`txtarget.plan_glyphs`,
  `FIELD_WINDOW_CATS`). A right-aligned project pads only the rows the field
  window draws (field dialogue, messages and tutorials). A padded Arabic
  cutscene line was not drawn at all in PCSX2. A padded line in the field
  window was not reached in the game.
* Seen in PCSX2 2.9.175 the same day: Hindi, Chinese (Traditional), Cherokee
  and Arabic projects made in the page in Chrome and built with its Build
  button, the first cutscene line of each after New Game.

## 2026-11-21: Japan discs in the translation editor

* **Japan dialogue may get longer.** On the Japan discs the dialogue sits
  inside the scripts, and every string used to be replaced in place, same
  length or shorter: a 10-character Japanese line left room for about 20
  Latin letters. A longer line that only pushtext instructions name now
  moves to a grow area at the end of its script, with every reference
  pointed at it, within the loader's room (scene and map scripts). Row ids
  stay the same. Seen in PCSX2 on Japan Disc 1 (22 longer lines in the first
  cutscene). Details in [SCRIPTS.md](SCRIPTS.md). Reviewed with GPT Astra,
  whose five findings (a string emptied by an earlier build, the grow area's
  locator, edits to a moved string, a shortened string's room, the pool's
  first string) are fixed and in the self-tests.
* **What the font draws follows the open disc.** The language list, the
  checks and the build judge letters with the Japan font on a Japan disc
  (`txcodec.JP_NATIVE`, read from the disc and re-checked by the
  self-test): Russian and Japanese are ready there; Spanish, French and
  German need their accented letters drawn, which the Japan build cannot do
  yet. The page shows "Translating from Japanese (Japan disc)".
* **Known retail ids for all four discs.** USA Disc 2 and Japan Disc 1 and 2
  join USA Disc 1, each checked against the checksum its archive records.
* **File paths are no longer listed as cutscene lines.** 91 strings such as
  `cfevent/BE6302/BE6302` (passed to `cfe.setMes` like a line, never drawn)
  are locked and hidden on both builds.

## 2026-11-21: the translation editor

* **The Episode I kit's translation editor, ported.** A **Translation
  editor** button in the window's header (and `python gui.py --editor`)
  opens one page with every string of the disc a translator might change:
  18,202 rows on USA Disc 1, 11,368 of them shown, sorted by where the game
  shows them (cutscene, field and battle dialogue, movie subtitles, choices,
  messages, menus, battle text and banners, quests, the save title, the
  program's prompts) and by speaker. Each line is checked as it is typed and
  drawn in the game's font; **Build** writes a patched copy of the disc and
  reads every edited line back. `cli.py tx-build` is that button;
  `cli.py tx-catalog` writes the table as JSON.
  [TRANSLATION-EDITOR.md](TRANSLATION-EDITOR.md) is the reference.
* **It writes through the kit's own importers.** A row is one block of the
  text `text-export` or `exe-export` would write, and an edit is rebuilt and
  judged by the same `textpack` kind or by `exetext._plan`
  (`txfam_txt.py`, `txfam_exe.py`). Checked on USA Disc 1: the same edits
  made in a real exported tree give the same bytes through `text-import`
  and `exe-import`; a project of 17,350 rows equal to their originals
  builds an image byte-identical to retail; 53 translations in every
  category build in 10 seconds and read back, and the 19 objects that then
  differ from retail are the ones the project names.
* **Where a bank string is shown is read from the scripts.** Every scene
  and map script is walked, and a string goes under the native that
  receives it (`cfe.setMes`, `talk.msgDtl`, `talk.smsg`,
  `talk.menuAddItem`, `bat.msgPut`, `bat.namePut`); the 1,287 strings no
  text native receives (effect, motion and voice names) are hidden.
* **382 languages.** What each needs is worked out against the USA font:
  123 need nothing (the font has all of Latin-1 and the Greek alphabet),
  124 need a few letters (French only `œ Œ Ÿ`), 135 are new scripts. A
  project that needs letters is run through `lang-scan` and `lang-encode`
  by the build, and the two font files are patched. Builds in French,
  Polish, Russian, Cherokee, Arabic and Hindi wrote and read back on a copy
  of USA Disc 1. Chinese characters and Japanese kana do not go through
  (`lang-scan` leaves them alone and the USA font has none), and about 240
  new glyphs fit. (Changed later the same day: `--han`, above.)
* **The Japanese original beside each line** (`txsource.py`), from a
  Japanese disc, paired by code position in the scripts: 99.7% of field
  dialogue, 94.7% of cutscene lines, 17% of movie subtitles.
* **`exetext._plan`** takes an optional cache of scanned executables, so
  the editor can check one program string in 45 ms instead of 4 seconds.
  The command's behaviour is unchanged.
* **Not seen in a browser and not booted.** The page's script parses, every
  route was driven over a socket through the window's real handler, and the
  built images were read back with the kit's readers. Nobody has clicked
  through the page, and no image the editor built has run in PCSX2. USA
  Disc 2 was not at hand. `cli.py self-test` runs the chain on a disc built
  in code. (Later the same day it was used in Chrome and four languages were
  seen in PCSX2, above.)

## 2026-11-21: the texture demo's hair is pink all over

* **The demo painted a stripe, not the hair.** `tools/demo/textures/paint.py`
  put a diagonal magenta band on `kosmos00_hair_col`, so the front-page
  renders showed KOS-MOS with blue hair and pink stripes. It now turns the
  whole hair pink: the hair picture, its shine (`kosmos00_hair_spe`) and the
  blue hair drawn on her three face pictures (`kosmos00_face`,
  `kosmos01_face`, `kosmos03_face`), skin, lips and eyes untouched. The demo
  was run again on a copy of USA Disc 1: 18 changed entries (8 edited,
  3 ride-along, 7 swept) in 5 files, every check passes, and the front-page
  and tour pictures are new renders of the re-extracted model. Still not
  booted in PCSX2.
* **`recolor`'s `blue` mode left a blue-grey outline** where a face's painted
  hair fades into skin. It now also takes that cool soft edge (blue no more
  than 30 under red and not green) and gives it some saturation, so the
  `kosmos-hair` preset changes about 600 colours per file instead of 570.
  The preview picture in the tour is new.
* **[TOUR](TOUR.md#reproducing-the-demos)** lists the demo step by step, with
  the lines to expect and the Blender command for the pictures.

## 2026-11-21: the battle HUD sheet, and Unicode's full ordering for right-to-left text

* **`statsheet-export` / `statsheet-import`** (`statsheet.py`), and two cards
  in the window. The battle screen's sheet `yamamoto\stat\stat.xtx` (four sets
  of digits, the words `BOOST`, `STOCK`, `ETHER`, `Break Block`..., portraits,
  bars, icons) now comes out in its colours and can be repainted. Which
  palette colours which sprite was read from the battle overlay: OV01 sets
  TEX0 for this sheet in one function, from 32 records {TBP, CBP}, and each
  sprite is drawn with its u/v after one of them, so the 166 rectangles and
  their 25 palettes are a list of calls ([FORMATS](FORMATS.md), "The battle
  HUD sheet"). The Episode I and III kits have `statfont` for their battle
  letter grids; Episode II's sheet has no alphabet, its words are pictures,
  so this is the counterpart. Checked on the discs: the render shows the
  portraits, the coloured element words and the buttons as they should look;
  an unedited export imports to the disc's own bytes; one repainted word was
  imported, patched into a copy of USA Disc 1 and read back (725 bytes of the
  sheet differ, all inside that word). The sheet and the tables are the same
  on the Japan discs; the demo disc is refused. **Not tried in the game.**
  About 4,500 drawn-looking pixels (`R1 BOOST`, `R2`, `R3`, a second set of
  buttons, one `IA`) belong to no draw call read so far and cannot be edited.
* **Right-to-left order is now UAX #9**, the pass the Episode III kit has
  (`bidi_levels`, `reorder`: rules W1-W7, N0-N2, I1-I2, L1, L2, L4, checked
  there against ICU 78). Levels are resolved on the whole paragraph before
  the wrap, so a bracket pair or a number split over two lines is placed as a
  whole. The run rule it replaces gave the same result for words, Latin names,
  numbers, mirrored brackets and `£5`/`50%`; what changes is the rest:
  `10, 20` inside an Arabic or Hebrew line is two numbers (the later one on
  the left), a bracket pair takes one direction for both brackets, and
  Arabic-Indic digits typed next to letters are shaped as their own run.
  Every pinned case of the self-test is unchanged, the LANGTEST tree (Arabic,
  Hindi, Georgian, Amharic; the one seen in PCSX2) encodes to the same bytes
  as before, and 100,000 random Hebrew/Latin/number lines without brackets
  match the Rust `unicode-bidi` crate.
## 2026-11-21: `region`, from the three-kit parity pass

* **`python cli.py region --iso DISC.iso`** (repeat `--iso` for more), and a
  **Which disc is this?** card in the window. It prints each image's serial
  and build (USA, Japan, the *Xenosaga Freaks* demo, or unknown), the sha256
  of its game executable and whether that is the executable the kit's rules
  were read from, where that build keeps its text, fonts and battle database,
  and the number of objects in each chain. A mixed set gets the same warning
  the other commands print. The Episode I and III kits have the same command.
  Run on USA Disc 1, Japan Disc 2 and the demo disc: each is recognised and
  its executable matches (8,605 + 233, 8,233 + 192 and 3,612 objects).
* Compared with the Episode I and III kits, command by command and document
  by document, this kit is the reference: nothing else was missing here
  except the Episode I kit's translation editor (not ported; it is tied to
  Episode I's formats) and a battle-HUD tool (added the same day, above).
  (The editor was ported later that day; see above.)

## 2026-11-20 (v1.0.1): easier on Windows

* The Windows zip unpacks into one folder with a `START HERE.txt` (which
  program to open, the "Windows protected your PC" warning, extract first).
* `xeno-cli.exe` double-clicked from Explorer shows its help and waits for
  Enter instead of flashing shut, and points to the window program.
* Fixes found by the first release build: UTF-8 output on any Windows console
  code page, the disc image closed after `texture-import`, the bundle's
  self-tests.

## 2026-11-20 (v1.0.0): first public release

* **[FUN-FACTS.md](FUN-FACTS.md)**: sixty-odd things the discs give away,
  from the staff folders and a quest you cannot fail to the KORG driver's
  symbols, the unused hard-disk installer, the build order of the demo, the
  Japanese and the USA releases, and a table of the numbers.
* **The window** groups its cards by goal (Start here, look at one thing,
  change pictures, change text, fonts, new alphabets, developer tools); each
  card says what it needs and makes, and where its output went. New
  screenshot.

## 2026-11-20 (release): the front page for everything

The README is rebuilt as a front page for the whole kit: a feature table with
every command and its page, and sections with pictures for models, animation,
changing textures, translating, text coverage, audio, movies, fonts and menus,
and the window. "Still open" is brought up to date, and there is a docs index
and a credits section. The tour gets sections for animation, texture import,
executable strings, another alphabet and text coverage, a screenshot of the
window, and a list of the demo scripts in place of its "Also in the kit" list.

* **New pictures** in `docs/images/front/` (about 1 MB), all from the kit's
  own output: KOS-MOS and Shion playing clip 1 of their field motion files
  (a 12-frame GIF rendered in Blender from the `.glb` files); KOS-MOS and
  the title menu sheet from the retail disc and from the texture demo's
  modded copy, re-extracted; the 144 glyph cells `lang-scan` drew for the
  LANGTEST disc and four of its `lang-preview` lines; and the window
  (`gui.py`, with example disc paths in place of local ones). The
  in-game captures are the LANGTEST ones already in `docs/images/`.
* **Render scripts** for the new pictures: `docs/gallery/render_motion_preview.py`
  and `docs/gallery/render_bind_pose.py`, beside `render_gallery.py`.
* **Fixed:** the gallery caption said the figures stand in the bind pose
  because the motion files are not decoded; they are decoded, and the
  gallery simply shows the bind pose. The tour still said battle strings may
  not get longer; on the USA discs they grow within the file's sectors.
* **Checked again on the release branch** before writing the page: the
  LANGTEST build is byte-identical to the booted image and its verifier
  passes; the motion demo, the Khronos validator, Blender's import check and
  a full `browse --kinds models` (944 written, 142 with motion, the known
  `mobj241` facing flag) pass; the texture demo's checks pass and
  `--verify-roundtrip` is byte-exact on both USA discs; `text-coverage
  --verify` passes on both discs, and an edit of one string of every kind
  round-trips on a copy of Disc 1 (15 changed sectors, all in the edited
  files and the tables of contents). None of it was booted again.
* **Noticed, not changed:** in `text-coverage --verify`, if `exe-export`
  itself fails, the executable no-change check is skipped without a
  problem being recorded (it did not fail in these runs).
* **After review:** the coverage table's notes for the UI sheets and the
  title menu words said there is no PNG-to-XTX import; they now say that
  `texture-import` writes the title sheet and the sheets whose palette is
  solved (checked on disc copies, not seen in the game). The rows keep the
  status `export only`, now defined as "no text tool writes it back", and
  the README says so. The README's voice samples are real-time event lines,
  not movie lines; its dialogue count is 8,318 lines of five kinds, not
  8,318 spoken lines; it says which LANGTEST captures are of the first
  build. The tour's movie section gives the real sizes (only the `.sfd`
  cutscenes are 512×448) and counts (140 MP4 and 657 WAV), its folder table
  counts only what the kit writes (944 `.glb`, 67,271 PNG), and its font
  section shows what `font-extract` writes. The game-over jingle sample (a
  whole track) and an unreferenced crop of the Georgian menu capture are
  gone.

## 2026-11-20 (night): one release branch, build and demo scripts in the repository

The language suite, text coverage, motion and texture import are merged on
one branch, with the front page (gallery, tour, audio samples, Blender's
first look). `cli.py self-test` and `gui.py --self-test` pass.

* **Fixed in the merge:** `glyphs.py` imported `textpack._sjis_hint`, which
  text coverage replaced with a stricter reading hint; the glyphs and
  langpack self-tests stopped with an ImportError. The retail reserve keeps
  its own copy of the old rule, so the room for new glyphs is the same.
* `repack.patch_copy` takes both `fs_replacements` (executable strings) and
  `check` (texture import's verification of the finished copy), which runs
  after the plain files are written.
* **Scripts in `tools/`** (CODEBASE.md): `tools/langtest/langtest.sh` builds
  the LANGTEST disc and checks it; `tools/demo/motion.sh` and
  `tools/demo/texture-import.sh` run the two demos. Each takes the disc
  images and output folders as arguments. All three were run on the merged
  branch: the LANGTEST image is byte-identical to the booted rebuild
  (sha256 5a309d13...) and every check passes
  ([ALPHABETS.md](ALPHABETS.md#worked-example-the-langtest-disc)); the motion
  demo's read-back, the Khronos validator (no errors, warnings or infos) and
  Blender 5.4's import check pass; the texture demo's checks pass on a disc
  copy (10 changed entries, 8,833 unrelated objects byte-identical, an
  unedited full tree writes nothing). None of this was booted again.

## 2026-11-20 (round 4): the user's walk-through of text coverage

* **Reading hints stay on one line.** Seven `exe-export` hints for Japanese
  developer strings in SLUS_208.92 / SLUS_211.33 (the ladder label at
  0x006899D0, `メモカテスト` at 0x00688B58 and five more) carried the
  string's raw control bytes: a carriage return or a vertical tab. An editor,
  or a script that reads the file in text mode, ends the comment line there,
  and the rest of the hint becomes a line of its own, which `exe-import`
  reads as the string's new text and refuses. The hints of both exports now
  write every control character as a `⟦XX⟧` escape. Found by exporting both
  USA discs, editing one string of every kind, importing onto copies and
  exporting again; the walk-through itself is not part of the kit.

## 2026-11-20 (round 3): text coverage, the last gaps

* **Memory-card slot number (USA).** Twelve `MainMenu.txd` prompts carry the
  placeholder `£°` (A3 B0) that `FUN_00238038` overwrites with the slot's
  digit. The export notes it above each block; `text-import` refuses an edit
  that drops it or hides it from the game's walk (an accented letter right
  before it).
* **Skill Tutorial commands.** 199 of the 255 `Tutorial.txd` entries are
  commands `FUN_00215f10` runs (`%p`, `%tNN`, `*`, ...) or entries it skips.
  They are marked, and `text-import` refuses a change to them or a page of
  text turned into one.
* **USA quest characters.** The quest reader converts every pair from
  Shift-JIS to EUC-JP (`FUN_0022ec18` -> `FUN_0023ebb8`, ported). The three
  files the USA loaders read now show what the game draws (`―`, `Ω`; other
  pairs as escapes, so the retail `Caf⟦82⟧⟦A0⟧`), and typed USA symbols are
  accepted through the inverse conversion instead of every non-ASCII
  character being refused. A Latin-1 letter is still refused, with the
  reason. Not yet looked at in the running game.
* **Battle banners.** The 416 names (1,363 calls) scripts pass to
  `bat.namePut` are marked in the bank files and listed by `dialogue` as
  `(banner)`; `text-import` notes copies edited unalike and banners wider
  than any retail one, and refuses one whose width walk would run past its
  end. `text-coverage` counts them, and `samp.fontPut`'s digit strings.
* **Japanese leftovers** get a `#sjis:` or `#euc:` reading line in bank and
  menu exports (the 20 EUC test lines and `MainMenu` 0318/0399 had none),
  and Latin-1 lines no longer get a false Shift-JIS hint.
* **Executable**: the field-debug label `ハシゴ` (0x006899D0) is listed by
  `exe-export` (a control code and three kana now count as text in the print
  grammar; on the retail executables that adds this run only).
* **Docs and app**: commands named on this branch only (no `lang-scan`), the
  app self-test checks that every command a card names exists; twelve more
  texture entries with words in `TEX_WORDS`; the language folder and the
  Subtitles switch share one byte (MODDING.md, "Languages").

## 2026-11-20 (later still): text coverage, round 2

* **Battle strings grow (USA).** The string fields of the battle database
  were read from OV01's getters (`FUN_00a9b338`, `FUN_00a9b750` ...
  `FUN_00a9bba8`): sections 0, 1, 6-14 and 18. A longer string is written
  where it is, the rest of its section moves down, exactly those fields are
  moved, the later sections and the header follow, and the result is read
  back field by field (`smallfiles.batdat_rebuild`). The file keeps to its
  sectors (220 spare bytes on the USA disc). Section 17 and the Japanese
  file stay in place. An unedited tree still imports as no change.
* **Subtitles for a movie without any** (`s020310` and four others):
  `text-import` refuses such a file and says why (the movie player keeps
  the cues in the video decoder's block, which has no room when there were
  none). `s020310`'s re-dubbed USA voice track is noted in DIALOGUE.md.
* **`text-coverage`**: rows for the party-menu labels, the battle pop-ups
  and glyph effect inside effect files, the ANIMA logo, the quest-board
  pictures, and checked negatives (`no text`: door pictures, disc-change
  picture, boot images, `matumoto` textures, UMN banners); the map texture
  survey (OCR, at least 109 files with words, 12 `_us` entries) and the
  movies with drawn words. `--tex-words` lists the texture entries with
  words; `--verify` also checks that they are on the disc and tries the
  battle growth writer on the disc's own file.
* **App**: cards for `dialogue`, `font-extract`, `font-rebuild`, `natives`
  and `recolor`; the `text-import` card lists everything it writes. The app
  self-test checks that every command has its card text.
* **Executable strings**: why none grows, and the one debug string left out
  on purpose (MODDING.md).

## 2026-11-20 (evening): the language suite on one branch

The alphabets (`lang-scan`, `lang-encode`, `lang-preview`), the executable
strings (`exe-export`, `exe-import`) and the LANGTEST fixes merged on the
`langsuite` branch; `cli.py self-test` and `gui.py --self-test` pass, and
the five commands have GUI cards.

* **Fixed:** with both merged, `lang-scan` refused an executable tree: the
  typed-character check took untouched developer and data strings that
  `exe-export` lists (`£`, `§`, `Ä`, `Ø`, a no-break space, read from
  EUC-JP fullwidth letters and pointers) for typed text. An executable
  string without the new script is now compared with the disc's own and
  left out while it still holds its retail bytes (`lang-scan` always,
  `lang-encode` with `--iso`). Self-test.
* `lang-encode --iso` on an executable tree runs `exe-import`'s checks as
  its dry run (it ran `text-import`'s, which need the text manifest).
* The LANGTEST disc was built again from a fresh retail export with kit
  commands only. Its strings, fonts and untouched text were checked on the
  image, and it is byte-identical to the rebuild booted earlier the same day.
  This build was not booted again
  ([ALPHABETS.md](ALPHABETS.md#worked-example-the-langtest-disc)).

## 2026-11-20 (later): the LANGTEST disc, in PCSX2

A copy of Disc 1 with Arabic, Hindi, Georgian and Amharic in the first
minutes of a New Game, built with kit commands only and booted in PCSX2
2.9.175. The worked example, captures and the build commands are in
[ALPHABETS.md](ALPHABETS.md#worked-example-the-langtest-disc).

* **Seen in game:** Hindi movie subtitles (`s010100`) and cfe cutscene lines
  (`sc8001`), centred; Arabic in the field box (`sc1010` 0004-0006), joined,
  right to left, not re-wrapped (on the first build one ligature, AD85 in
  الشيء, was wider than its cell and cut off; the rebuild draws it whole);
  Amharic as the save screen's title
  (`MainMenu.txd` 0512) and in `Saving...` (an executable string). Lone bytes
  0x80-0xFF in the movie and cfe lines (font0) and the field window
  (font1), D9-E0 in the menu and executable strings, A4 pairs from A4A6 up
  and AD cells draw.
* **Failed:** the field menu's party names (`MainMenu.txd` 0000, 0003, 0012)
  draw blank. A scratch build put the same Georgian codes in a field-window
  line (drawn) and Hindi on codes the movie draws in a name (blank), so the
  name boxes are at fault, not the codes. Why is not known.
* **Not reached:** the battle HUD (`batdat.us`). Not tested: which face each
  surface uses, `--tight`.
* **Measured:** the field window wraps lines wider than 412 to 446 px and its
  space is 5 px (`$xx1,4`, also read from the code). Use
  `--width-kind bank=410 --space-px 5` for right-to-left field text.
* **Fixed:** `lang-encode` counts a `<○>` button tag as wide as its symbol
  (the window draws no brackets); `exe-import` accepts a tree that holds only
  the executables it changes. Self-tests for both.
* **Fixed after review:** `lang-scan` draws a glyph wider than its cell
  narrower instead of cutting it off, and refuses one that would lose ink
  above or below the cell (the Hindi scan now needs `--px 17.5`);
  `lang-encode` writes `&NN` and `<○>` verbatim inside right-to-left lines
  (`&12` came out as `21&`); `exe-import --retail` resets an executable the
  tree leaves out to retail, so a second round equals a fresh import. Each
  with a self-test. The disc was rebuilt with these and booted again.

## 2026-11-20 (later): text coverage

* **`text-coverage`** (`coverage.py`): every place the game shows text and
  what the kit does with it, counted from the disc; text drawn into pictures
  and movies is listed apart. `--verify` checks that every unedited tree
  imports as no change on each disc given (it does on both USA discs).
* **Executable strings, control codes**: strings are read with the print
  function's grammar (`FUN_00197bb8`; parameter counts agree with the table
  at 0x0063EA40), so the save prompts (`0B 0E 01 01 00 00 00 ...`), the skip
  line, `Start game?` and the memory-card prompt are listed whole. Codes and
  their parameters are escapes in the tree; an edit that ends inside a code,
  puts a zero byte where a character belongs, uses a code the loop never
  passes or leaves a `$code` open is refused. A `lui` on another path of the
  same function is followed to aligned string starts. The HDD installer's
  EUC-JP prompts are listed. Blocks drawn only by the debug print are marked
  `# debug (FUN_00195760 only)`, and blocks whose codes draw ASCII with the
  8x8 system font say so. The tree format is 2; export again.
* **Quest text**: each text must fit its field of the loader's record (read
  from `FUN_0022ee08`, `FUN_0022f000`, `FUN_00232160`); a file an editor saved
  with LF line ends gets its CR LF back, a mixed one is refused.
* **Memory-card title** (`icontitle`, `carddata.bin.title.txt`): edited in
  place; the characters the save writer `FUN_0019dc10` stamps (slot and
  time) stay where they are. USA only.
* Merged from `lang-exetext`: `exe-export` / `exe-import` themselves.

## 2026-11-20: new alphabets (`lang-scan`, `lang-encode`, `lang-preview`)

Translations into scripts the USA font never had, ported from the Episode I
kit (`glyphs.py`, `langpack.py`, each says so at the top) with the
addressing rewritten for Episode II. [ALPHABETS.md](ALPHABETS.md).

* **The room**, computed from the executable's reading of high bytes: 122
  single-byte codes, 59 A4 pairs (both proportional) and 65 AD pairs (fixed
  width), after reserving every cell the visible retail text uses (on the USA
  discs only the lone byte FC). No kanji overflow as in Episode I.
* **Both faces.** font1 is the face loaded at init (dialogue, menus,
  battle); font0 is swapped in for movies and cfe cutscenes. Read from the
  code; the old docstring "font0 is the dialogue face" was Episode I's.
  Every glyph goes into both files, which stay identical in sheet 0.
* **The encoder** works on the text-export tree, measures with the port of
  the game's width function on the rebuilt font, re-emits colour and size
  codes on right-to-left lines, handles several scripts in one project and
  checks every byte limit (battle strings, executable strings, subtitles);
  on any problem it writes nothing.
* **fontTools and uharfbuzz are required** (requirements.txt), installed by
  the launchers, checked by build.py and bundled by the app.
* Checked on disc copies (Arabic and Hindi on Disc 1, the fonts and chain 0
  on Disc 2), then in PCSX2 on the LANGTEST disc (next entry).

## 2026-11-20: strings in the executables (`exe-export` / `exe-import`)

* **`exetext.py`**, borrowed from the Episode I kit's `ovltext.py`: every
  string the code of the boot executable, `OV01.OVL` and `OV02.OVL` points
  at (pointer words, `lui` pairs, `$gp` addresses), as a block tree with each
  string's slot (`### @0x0068b678 max 15 bytes` for `Saving...`). Written
  back in place only, the rest of the slot zero-filled, nothing moved.
* `exe-import` must be the last step: afterwards the executable is not the
  retail one and `text-import`, `font-extract` and `lang-scan` refuse the
  image. `--retail` starts again from the retail executables for a second
  round.
* The boot executable carries the title overlay's bytes as a third segment
  (equal to `OV02.OVL`); strings there are listed in both trees and must be
  edited alike.
* `repack.patch_copy` takes `fs_replacements` (plain ISO files, same size).
  Not yet seen in the running game. [MODDING.md](MODDING.md).
* After review: an address formed from another path's `lui` now ends the slot
  of the string before it (`cdrom0:\` 41 to 15, `pfs1:/Your Saves` 35 to
  23); stores through a register holding a string's address are named, and an
  edit must keep those bytes (`Path No. 01 ...` gets its number in +9..+10);
  an inlined copy of known size caps `max` at the retail length; `%`
  conversions must stay as exported (an added `%s` or `%n` is refused).

## 2026-11-20 (later): motion clips that may belong to another model

A clip is paired with a model by name, and some same-named files hold clips
for more than one skeleton (`motion\gno010.xap` slots 3-4 have 30 run-A
blocks, the skeleton 55). The 189 stem-paired clips whose block counts differ
from the skeleton's are now flagged instead of passing as plain animations:
the counts follow the animation name (`motion/gno010#03 [counts A30/55]`) and
sit in its extras, `model` prints each one, `models.csv` lists them in the
`motion` column and counts them in a new `motion_counts_differ` column, and
`model --matched-only` leaves them out. The count alone does not decide the
question (`jr00`'s own clips all differ in the chain run), so none is dropped
by default. [MOTION.md](MOTION.md).

## 2026-11-20: motion plays

The motion files are decoded: all 4,340 clips in the 549 `.xap` files and
`motion\face_all.fap`, layout read from the executable (the pose builder
`FUN_0028f1e0`, the face path `FUN_00290518`, the key evaluator
`FUN_002935e8`). `xap.py` rebuilds the engine's pose, including its
parent-scale compensation and the face path's quirks, and writes each clip as
a glTF animation keyed straight from the file's translation, rotation and
scale, so nothing is decomposed. `model` adds every same-named `.xap`
(`--motion PATH[#slots]` for others, `--face` for the face clips); `browse`
does the same for every model and adds a `motion` column to `models.csv`.
Every transform is now a bone in Blender. Read back the glTF way, the
animated skeletons match the engine formula to 5e-7; the Khronos validator
reports nothing; Blender 5.4 imports each clip as an action of the right
length. Not reproduced: the simulated hair and cloth, the visibility lists
(which hide nothing on this disc) and the game's real-time rate.
[MOTION.md](MOTION.md), [BLENDER.md](BLENDER.md).

## 2026-11-20: edited textures back into the disc (`texture-import`)

Paint over PNGs in a copy of the `browse` folder, or over the images of a
model in Blender, and `texture-import` writes the ones that changed into a
copy of the disc. A PNG equal to the disc is ignored (colours under alpha 0
count as equal), so a sparse tree works. Every other copy of the same pixels
on the disc gets the edit (KOS-MOS's hair is the same picture in four files
under two names), shared palettes keep the other textures' colours, re-listed
entries ride along, smaller mip levels are rebuilt, and the title menu words
can be edited (`--grow` when the sheet no longer fits). Writes go through
`repack.patch_copy` and are decoded again from the new image.
`--verify-roundtrip` re-encodes all 3,104 texture pages and 73 UI sheets of
Disc 1 byte-identically. New modules `pngread.py`, `texenc.py`,
`teximport.py`; `.glb` images are now named after their PNG files; `dump`
handles objects relocated by `--grow`. Not yet seen in the running game.
[MODDING.md](MODDING.md#editing-textures-texture-import), FORMATS.md
(strip headers, mip chains, the alpha inverse).

## 2026-11-10 (later): fixes from the translation review

Four outside models reviewed the text work; every point and what was done is
in `docs/panel/2026-11-10-translation/RESOLUTION.md`. In short:

* **Writers** never patch their input (also not through a link) and publish a
  complete, verified image or nothing (`repack.patch_copy`). Unknown builds
  are read-only; text needs the exact known executable.
* **The tree** is unambiguous (`⟦23⟧` for a leading `#`), block keys are
  checked (order, duplicates, missing), embedded NULs and edits that would
  hide a string from the next export are refused, and a manifest ties the
  tree to its disc (`--rebase` overrides).
* **`textcodec.py`**: text is read per build. USA `é` is the Latin-1 byte
  0xE9; typed characters are checked against the disc's fonts.
* **Subtitles**: bounds measured on the disc's own retail files (line bytes,
  line width by a port of the game's width function, lines per cue), on top
  of the 64-byte rule. Bounds, not proven limits.
* **`font-rebuild`** refuses to apply nothing, and says what it applied.

## 2026-11-10: models open in Blender

`browse` now writes every `.pxy` model as a `.glb` (`--kinds models`, on by
default): mesh, UVs, textures inside the file, vertex colours, skin weights
and an armature from the `.xhr` skeleton. All 944 models of Disc 1 are
written in about a minute; 943 pass every numeric check (unit normals,
weights summing to one, indices in range, vertices inside their bounds, the
triangle count the file itself records). `model` exports one straight from
the disc. The layout was read from the game's VU1 microcode, not guessed from
the data. Motion is not decoded. [BLENDER.md](BLENDER.md),
[MODELS.md](MODELS.md).

## 2026-11-10: menus, subtitles, quest text and battle names in `text-export` / `text-import`

* Four more kinds of text, each exact both ways on every disc (an unedited
  export imports as no change; see MODDING.md for the table and the limits).
* **`moviesub.py`** packs subtitle cues the way the game does and enforces
  the 64-byte rule. Reading the packer also showed that the recorded
  explanation of that rule does not match the code; the true limit is open
  (MODDING.md, "Subtitle limit").
* **`smallfiles.batdat_replace`**: battle strings, in place.

## 2026-11-10: text banks may grow (`text-import --grow`)

* The two `.sbl` loaders were read: both load script and bank into one
  buffer of fixed size (scenes 0x20000 bytes at 0x3C6DC0, maps 0x12000). A
  bank may be relocated when it outgrows its slot, but never past its
  script's buffer; `text-import` enforces that. Not yet seen in the running
  game. See MODDING.md.
* `minidisc.py` builds a small disc image in code, so `textpack` now has an
  end-to-end self-test.

## 2026-11-10: fonts

* **Episode II addressing in `font.py`** (`Addressing`, `xs2_cell`), read
  from the executables: code to cell, the extra-kanji list, how USA single
  bytes (ASCII through a table, Latin-1 at cell = byte + 0x80) reach cells,
  and that the metric pair is indexed by cell in both regions (384 pairs USA,
  256 Japan with 192 used). The tables come from the disc's executable by
  virtual address. See FORMATS.md, Fonts.
* **Episode I's addressing is fenced** (`font.Episode1`); the old
  module-level names raise.
* **`font-extract` / `font-rebuild`**: sheets as PNG, metrics as CSV, and the
  byte-to-cell table. An unedited round trip is byte-identical on every disc.

## 2026-11-10: regions

* **`region.py`**: the build is read from the boot executable. USA Disc 1
  SLUS_208.92 and Disc 2 SLUS_211.33 (serials read from SYSTEM.CNF; one
  executable on both), Japan SLPS_253.68 / .69, the demo SLPS_253.53. Script
  text, movie subtitles, fonts and the battle database are found by the
  region's layout. Executable addresses go through the ELF program headers
  (`va_to_offset`).
* **Japanese text.** `text-export` on a Japanese disc writes the scripts'
  inline strings: 17,225 in 592 scripts, including 172 that only a pointer
  table reaches (`sb.Script.pointer_slots`). `text-import` writes them back
  in place (same length or shorter).
* **Codec.** The kit's text codec is `euc_jis_2004` (`sbl.CODEC`), chosen by
  measurement: the two codecs never disagree on a code both define; 73
  Japanese strings (JIS row 13: ①, Ⅰ) fail under `euc_jp` and none under
  `euc_jis_2004`; USA output is unchanged byte for byte.
* **Mixed discs.** `list`, `dump`, `natives` and `dialogue` warn when the
  images are different builds; the GUI's disc picker keeps one region.

## 2026-11-05 (night): the *Xenosaga Freaks* demo, native signatures

* **Chains in a directory.** `chains.chain_files` finds a chain's bigfiles
  at the root or in one directory, so the Episode II demo on *Xenosaga
  Freaks* (`EXP\XENOSAGA.00`-`.02`) lists, dumps and patches like a retail
  disc (3,612 entries; 2,655 files byte-identical to retail).
* **The older script form.** The demo's scripts keep their text inline:
  `pushtext` is an offset into the globals (EUC-JP), not an `.sbl` line.
  `sb.py` checks, lists and extracts both forms; all 135 demo scripts and all
  465 retail scripts pass. A zero source-name word is accepted.
* **`natives`**: every native the scripts call, with argument-type
  signatures from the pushed (value, type) pairs; `--out` adds per-script
  listings and the demo's inline strings. See SCRIPTS.md.

## 2026-11-05 (evening): music rendered the way the PS2 plays it

* **`spu2synth.py`**, a new renderer for the 31 KORG songs: the driver's
  rules read from `KORGIVAG.IRX` (hold keys, choke groups, the two SPU2
  cores, 24 voices per core and the steal order, the driver's pitch, volume
  and pan tables, bend and LFO, the 2 ms tick) on a model of the SPU2
  (ADPCM, Gaussian interpolation, exact ADSR, 16-bit clamps) with the
  SPU2's own reverb network and libsd's presets from the disc's
  `LIBSD.IRX`, ECHO/DELAY rewritten from each song's delay and feedback as
  libsd does. `browse --kinds music` renders with it. See MUSIC.md.
* **The crash that cut off**: drum and groove-slice keys *hold* (layer byte
  +12): the driver ignores their note-off, so a 0.5 s cymbal under a
  0.125 s note rings to its end. The SoundFont render released it at the
  note-off.
* **The missing reverb**: the old ECHO waited 403 ms per repeat; libsd's
  rule gives 537.7 ms for 001 Milchia, and a game rip agrees (538 ms). The
  reverb types now use the SPU2's network instead of fluidsynth's.
* Checked against five tracks of a game rip: closer on every measure taken
  (spectral error, tonal balance within 0.3 dB rms, stereo within 0.5 dB,
  held-hit envelopes, the effect type each song names fits best of the
  nine). Numbers in MUSIC.md.
* `prj.py`: byte +13 is the SPU2 core, not an on/off flag (any layer with a
  sample sounds); +11 is the choke group, +12 hold. SoundFont decay and
  release times are now scaled to the SF2 definition (time to −100 dB, about
  2.4× the old values), hold layers play out, choke groups become the
  exclusive class.
* `songfx.py` now only reads the songs' effect settings (libsd's ECHO/DELAY
  timing and feedback formula included); its fluidsynth render is gone.
* **numpy is required** (`requirements.txt`), since most people will use the
  app bundles, which carry it. The launchers install it into `.venv/` on
  first run when the Python they find lacks it; `build.py` refuses to build
  without it; `cli.py self-test` now fails, instead of skipping, a module that
  cannot be imported (so a bundle missing numpy fails its build). fluidsynth
  is no longer used; the GUI's status panel shows numpy in its place.
* `dump` always copies the two IOP modules the music render reads
  (`KORGIVAG.IRX`, `LIBSD.IRX`), so music no longer needs `--code`, and
  `browse` stops with a clear message if they are missing. Run on its own,
  `python spu2synth.py SONG.mid ...` finds them there and warns instead of
  rendering without the reverb.

## 2026-11-05 (later): embedded textures, recolour, AC3, first in-game checks

* **Embedded texture pages**: 2,167 txy blocks inside 697 effect files
  (`.esd`, `.esp`, the title backdrop `.bin`) decoded into
  `textures_png/_embedded/`, deduplicated by image sha1 against the standalone
  pass and each other: 3,547 entries, 1,333 new images, provenance in
  `embedded_textures.csv`. Standalone pages moved to `textures_png/` (the
  Episode I kit's name).
* **`recolor`**: hue-shift named texture entries in every copy, found by
  structure (entry names, palette tiles) rather than bytes. Preset
  `kosmos-hair`: 12 entries in 4 files. `--xtx` colourises a true-colour
  sheet (the title menu).
* **Movies**: `browse --movie-audio ac3|both` keeps the AC3 5.1 track (48
  movies; 2 are AC3 stereo) bit-exact, also as a raw `.ac3`.
* **`patch --grow` / `--relocate`** and a TOC report that lists relocated
  objects.
* **Checked in PCSX2**: pink title menu; a relocated subtitle file (same size,
  and grown past its slot) read from past the end of the original image. Found
  the subtitle limit described in MODDING.md: lengthening the displayed text
  of `s010100.txt` by 52 characters broke the first movie.

## 2026-11-05: first version

Started the same day the discs were first looked at, on the USA Disc 1 and
Disc 2 images.

* **Disc and TOC.** The table of contents is Episode I's with front-coded
  names; parsed and rebuilt byte-identically on all three TOCs (9,030
  entries). The same parser reads Episode III's catalogs (15,225 entries,
  all agreeing with Lybac's tables). `dump` + `verify`: 9,030 objects plus
  the code files, 0 problems, ARX objects recompressed byte-identically.
* **Textures.** `.txy` pages decode with Episode III's swizzles plus a new
  rule: each entry's word +0x30 names its bank. Skyboxes (23 faces in one
  file) and two-pass field maps come out right; overlaying all banks, as
  the Episode III kit does, garbled 71 of 78 bank-0 entries on one map.
  65,938 PNGs from 941 files in under a minute on 8 cores.
* **UI sheets.** Episode I's XTX decoder copied unchanged; true-colour
  sheets (title menu words, frame masks) drawn as such. Two multi-palette
  menu sheets remain.
* **Text.** `.sbl` banks rebuild byte-identically (465/465) and round-trip
  through editable UTF-8; `text-export` / `text-import` patch a copy of the
  disc (a same-size edit changed exactly 2 bytes of the image; a longer line
  updated the TOC size).
* **Scripts.** The `.sb` VM found in OV01 (46 opcodes, native registry) and
  disassembled: all 465 scripts structurally clean, 2.6 M instructions,
  dialogue lines shown inline.
* **Sound and music.** KORG `.vsf` banks to WAV (3,733 samples, decode
  health checked), `.prj` projects parsed (1,074/1,074) and turned into
  SoundFonts; all 31 songs rendered through fluidsynth.
* **Movies.** `.sfd`, `.ipu`, `.adx` through ffmpeg.

## 2026-11-05 (evening): UI sheet palettes, wiring

* **Portraits and item cards fixed.** 18 of the 69 quest-board portraits,
  item cards and button icons decoded grey or garbled: Episode I's palette
  ranking picked a wrong tile. These sheets park their palette in the
  canvas's top-right corner; `xtx.py` now recognises that layout and uses
  that tile alone (palette source `corner`), 69/69 correct. The three
  `*_alpha.xtx` frame masks are decoded as masks and applied to the pictures
  in their directory, as the game draws them: rounded corners, no dark strip
  (palette `corner+mask` in `xtx.csv`).
* **Wired in:** the new modules' self-tests (`sniff`, `songfx`, `smallfiles`,
  `toolfind`, `gui`) run under `cli.py self-test`; `browse` finds a bundled
  ffmpeg/fluidsynth first; `--kinds small`; music renders follow each song's
  effect settings.
* Still open: 11 multi-palette menu sheets (FORMATS.md, UI sheets).
