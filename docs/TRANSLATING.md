# Translate Xenosaga Episode II into your language

A beginner's guide to the translation editor. No programming needed. If
you can use a web browser and a spreadsheet, you can do this.

You type your translation next to the English text, the editor checks
each line as you go, and one button makes a new copy of the game disc
with your text in it. Your original disc image is never changed.

![The editor with a line of field dialogue open: the places in the game on the left, the English lines in the middle, a French translation with its warning and preview on the right](images/editor-translating.png)

**In this guide**

1. [What you need](#1-what-you-need)
2. [Start the editor](#2-start-the-editor)
3. [The three files](#3-the-three-files)
4. [The four steps](#4-the-four-steps)
5. [Translating a line](#5-translating-a-line)
6. [How long can a line be?](#6-how-long-can-a-line-be)
7. [Codes you must keep](#7-codes-you-must-keep)
8. [Saving and backups](#8-saving-and-backups)
9. [Build and test your disc](#9-build-and-test-your-disc)
10. [Disc 1 and Disc 2](#10-disc-1-and-disc-2)
11. [Working faster](#11-working-faster)
12. [Languages with other alphabets](#12-languages-with-other-alphabets)
13. [A Japanese disc as the base](#13-a-japanese-disc-as-the-base)
14. [Good habits](#14-good-habits)
15. [When something goes wrong](#15-when-something-goes-wrong)
16. [Words used in this guide](#16-words-used-in-this-guide)

The full reference, with every detail, is
[TRANSLATION-EDITOR.md](TRANSLATION-EDITOR.md). Read this guide first.

> **What has been tried in the game.** Each of these builds was made with
> the editor and played in PCSX2, the PS2 emulator:
>
> * 2026-11-21: Hindi, Chinese (Traditional), Cherokee and Arabic. The first
>   cutscene line of each showed. A padded Arabic line in the field window
>   was not reached in the game.
> * 2026-11-27: Spanish and N'Ko. The first cutscene line and a few menu
>   buttons of each showed.
> * Later on 2026-11-27: Arabic and N'Ko with their letters joined (a
>   cutscene line, menu prompts and a field window line of each). A build
>   that changed every offered line ran from the title to the first
>   cutscene.
> * 2026-11-28: Korean, with 519 and with 2,351 syllables (menus, the
>   opening scene, the first field window). Untranslated English beside it
>   looked as on the original disc.
>
> Some fixes were checked without booting the game: those of 2026-11-26 in
> Chrome and by the self-tests; those of 2026-11-27 (before the Spanish and
> N'Ko builds) by the self-tests; the doc and editor fixes made later that
> day by the self-tests and in Chrome. See [UPDATES.md](UPDATES.md).

---

## 1. What you need

| | |
|---|---|
| **The game** | Your own disc images of *Xenosaga Episode II: Jenseits von Gut und Böse*, **USA version**: Disc 1 (SLUS-20892, boot file `SLUS_208.92`) and, for its movies, Disc 2 (`SLUS_211.33`). Each is one `.iso` file of about 4.7 GB. They must be untouched copies. The kit contains no game data. |
| **A computer** | Windows, macOS or Linux. |
| **Python** | Only if you run the kit from its source instead of the app: version 3.9 or newer, from [python.org](https://www.python.org/downloads/). On Windows, tick **Add Python to PATH** in the installer. |
| **Free disk space** | About 6 GB for each disc you build. (On a Mac (APFS), or on a Linux drive that supports copy-on-write such as Btrfs or XFS, building next to the original image takes almost no space.) |
| **An emulator** | [PCSX2](https://pcsx2.net/), to look at your translation in the game. |
| **Internet, once** | Only from the source: the first start downloads three small helper packages. |

A Japanese disc also works as the base, with limits; see
[section 13](#13-a-japanese-disc-as-the-base).

## 2. Start the editor

**From the source (any system).** This needs Python (see the table
above).

1. On the kit's GitHub page press the green **Code** button, then
   **Download ZIP**, and unpack it.
2. Open the kit's folder and double-click the translation launcher for
   your system:

   | System | Double-click |
   |---|---|
   | Windows | `translate.bat` |
   | macOS | `translate.command` (first time: right-click, then **Open**) |
   | Linux | `translate.sh` |

3. A black text window opens, and then the translation editor opens in
   your web browser. **Leave the text window open** while you work. It
   is the program; the browser page is only its screen. The first start
   takes a minute because it installs its helper packages.

**The app (Windows and macOS).** The Translation Editor is also a download
of its own, **Xenosaga-II-Translation-Editor**: unzip it and double-click
it. It needs nothing else. (On a Mac, the first time: right-click it and
choose **Open**.) The editor is new: the releases up to v1.0.1 do not have
it yet, so use the source until a newer release is out.

You do not need the rest of the kit (unpacking the disc, textures,
models, music) to translate. If you want it, the `launch` files next to
the `translate` ones open the whole extractor, and its **Translation
editor** button leads to this same page.

To come back another day, double-click the same icon again. The editor
opens at the same address each time (`http://localhost:20892/editor`),
so it remembers your disc and your project. If another program already
uses that port (the number in the address), the editor takes another
one and opens empty. Then pick
the disc again and use **Open…** in step 2 to load your project file;
nothing is lost.

![The editor the first time it opens: four numbered steps across the top and a "Pick an untouched disc image: Disc 1 or Disc 2" box](images/editor-first-run.png)

## 3. The three files

It helps to know which file is which before you start.

| File | Example name | What it is |
|---|---|---|
| **The original disc** | `Xenosaga Episode II (USA) (Disc 1).iso` | Your untouched game. The editor only reads it. |
| **The project** | `Xenosaga Episode II (USA) (Disc 1) (FR).json` | Your translation. A small text file holding what you typed and your language setup. **This is the file to protect and back up.** |
| **The built disc** | `Xenosaga Episode II (USA) (Disc 1) (FR).iso` | The game with your translation. You can delete it and build it again at any time from the two files above. |

One project holds one language and belongs to one disc. For a second
language, make a second project. For Disc 2, see
[section 10](#10-disc-1-and-disc-2).

## 4. The four steps

The top of the page always shows four numbered steps. The one to do next
is lit.

### Step 1: Disc

Click **Choose disc…** and pick your untouched USA Disc 1 `.iso`. The
editor lists the Episode II images it finds on your computer and marks
the untouched ones. Next to each file name it says which disc it is
(`USA Disc 1`, `Japan Disc 2`…), whatever the file is called. You can
also browse to the file or paste its path.
A click on a disc in the list only selects it. Press **Select**, or
double-click the disc, to open it.
The first time, reading the disc takes under a minute (a Japanese disc:
about two). After that it comes from a cache (a saved copy of what it
read) and takes a few seconds. If
a disc ever shows old text, open **Bulk ▾** and click **Clear the
editor's cache** (it asks you to click again within a few seconds), then
quit the editor itself, not only the browser tab, and start it again. Your
projects are not in the cache.

Always pick the original, never a disc you built earlier. Every build
starts again from the original.

### Step 2: Language setup

Click **New**. Pick your language from the list (you can search by its
English name or its own name). Each language shows one of these labels:

| Label | Meaning |
|---|---|
| **ready** | The game's own font already has every letter you need. Nothing else to do. Spanish, Italian, Portuguese, Dutch, the Nordic languages and many more. |
| **ready · a few letters added** | The game lacks a few letters: French lacks only `œ Œ Ÿ`, German only its `„ “` quotes, Polish more (ą ę ł…). You choose nothing. When you build, the editor adds them from DejaVu Sans, a font that comes with the kit, at the size of the game's own letters. You can still pick another font in Set up…, and go back: the kit's font is the first in the list. |
| **a few letters from a font** | The same, for the rare language whose letters the kit's font does not have: you pick a font on your computer. |
| **needs a USA disc** | Only on a Japanese disc: the editor cannot add letters there. Open a USA disc for this language. |
| **new script · font** | The game has none of the letters (Russian, Arabic, Hindi, Chinese…). The editor draws all of them from a font on your computer. |

For a new script, the editor lists the fonts on your computer that
have every letter and picks one for you. The **Try it** box shows a
sentence drawn the way the game will draw it.

![Language setup with Polish chosen: ready, 16 letters added from the font that comes with the kit, and a sample sentence drawn in the game's font](images/editor-language-setup.png)

If your language is not in the list, choose **My language isn't listed**
and paste a sentence written in it.

Then press **Next: create the project** and choose where to keep the
project file. The suggested place, next to the disc, is fine.

**The language is locked once you have translated a line.** If you open
Set up… later you can still change the font, but not the language. To
translate into another language, press **New** and make a separate
project. (If you picked the wrong variant by mistake, such as Portuguese
instead of Brazilian Portuguese, switch **Advanced** on at the top right:
the setup then offers to change it anyway and makes a backup first.)

### Step 3: Translate

This is where you spend your time. See the next section.

### Step 4: Build ISO

Makes the playable disc. See [section 9](#9-build-and-test-your-disc).

## 5. Translating a line

The page has three columns.

* **Left: where in the game.** At the top, **Start of the game** lists
  the first screens in the order you meet them: the title, the Episode I
  data check, the setup, the opening movie and the first scene. Start
  there. They are the screens you will see when you test your disc.
  Below it: story (cutscene, field and battle dialogue, movie subtitles,
  choices, messages), menus, battle text and
  the Global Samaritan quests. Click a group to open it. The numbers
  show how many lines are done, for example `3/3,244`. You can also list
  the lines **By speaker**, to do everything one character says in the
  field. Cutscene and battle lines have no speaker anywhere in the game,
  so By speaker puts them under **Speaker not recorded**; you can also find
  them **By type**.
* **Middle: the English lines.** Click one. Your translation, once you
  have typed it, appears under the English with an arrow.
* **Right: the line you are working on.** The English at the top, then
  the box where you type, then a picture of both drawn with the game's
  real font.

Type your translation in the box. Use your normal keyboard: accents,
ñ, ç, « », ¿ and ¡ all work, and the editor stores them the way the game
needs.

| Key | What it does |
|---|---|
| **Enter** | On a one-line English text: finished, go to the next line. On a text of several lines: a new line. |
| **Shift+Enter** | A new line inside a one-line text |
| **Ctrl+Enter** (Mac: **Cmd+Enter**) | Finished, go to the next line |
| **Alt+↑ / Alt+↓** | Previous / next line |
| **Esc** | Back to the list. The right side keeps showing the line it showed (after Enter, the next one), so it can look as if nothing happened. Press ↑ / ↓ to move in the list. |
| **↑ / ↓**, then **Enter** | In the list: move, then start typing |

The line under the box always says which keys do what for the open line.

Every line in the list has a coloured dot:

| Dot | Meaning |
|---|---|
| ○ empty | Not translated yet |
| ● green | Translated, no problems |
| ◐ half | A draft filled in for you (see [Working faster](#11-working-faster)) |
| ● orange | Translated, with a **warning**. The disc can still be built. Read the warning. |
| ● red | Translated, with an **error**. The disc cannot be built until you fix it. |
| ▢ locked | Not for translating. Changing it would break the game. |

A cutscene line wider than its guide (the widest original line, 466 px,
that is 466 dots across the screen)
stays green, and its px number turns orange. Past 500 px the editor
warns: the screen is about 512 px, so the end may be cut off. Use **Wrap
to fit** or shorten it. On a line with letters drawn from a font, the
note "N new letter(s): the byte count is an estimate" is grey. It is not
a warning.

Use the search box above the list to find any line by a word in it, and
the drop-down next to it to show only untranslated lines, or only lines
with problems.

**Simple and Advanced.** The page starts in Simple mode, which shows only
what you need to translate. The **Advanced** switch at the top right adds
ids, fonts, the spreadsheet (TSV) export and import, the
hidden lines, and the Japanese original beside each line.

## 6. How long can a line be?

Translations are usually longer than the English. Under the box the
editor shows numbers that tell you how you are doing:

| You see | Meaning | What to do |
|---|---|---|
| `38 bytes` | How much room the text takes on the disc. Most dialogue has no limit here. | Nothing. |
| `38 / 61 bytes` | This text has a **hard limit** (61 here). Going over is an **error**. | Shorten it until the number fits. |
| `520 px wide · the game wraps at 410` | A field window line (field dialogue, messages). The game breaks a long line by itself. | Nothing, unless a warning appears. |
| `480 / 466 px wide` | A cutscene line or a movie subtitle, against the widest line the original game shows there (466 here). The game never breaks these lines. | Press **Wrap to fit**, or shorten it. |
| `… new letter(s): the byte count is an estimate until the build places them` | A text with a hard limit (battle text, program text) uses letters drawn from a font. The build gives each new letter its code, and only then is the real byte count known. | Keep a few bytes under the limit. The build names any line that does not fit. |
| `the subtitles of this movie can be only N bytes longer in total than the original…` | A movie subtitle. All the lines of one movie share a small room in the movie's subtitle file, a little more than the English takes. | Shorten this line or another line of the same movie. |
| `12 bytes left for this movie` | A movie subtitle: how much of the movie's shared room is left. Point at it to see the whole room. | Nothing. When it says `bytes over`, shorten one of the movie's lines. |
| `168% of the original's length` | How long your text is when drawn, next to the English. 100% is the same length. | Up to about 150% is normal. Much more: check that screen in the game. |

**The field window wraps by itself.** Field dialogue, messages and
tutorials are drawn in a window that breaks a long line at about 410 px
and goes on in the next box. These lines have no **Wrap to fit**
button. If your text takes many more window lines than the English, the
editor warns you: *"the game wraps this to about 3 lines in the window;
the original takes about 1"*. It still shows, over more boxes. Shorten
it if you can.

**Cutscenes and subtitles do not wrap.** Each line is drawn as you typed
it, centred. The editor's guide is the widest line the original game
shows of that kind, because the real box width is not known. When a line
is wider, a **Wrap to fit** button appears. It breaks the line at a space
so each part fits. (Undo with Ctrl+Z / Cmd+Z in the box.) You can also
break lines yourself, wherever it reads best.

**Letters drawn from a font.** In French, German, Polish and other
languages that add a few letters (such as `œ` or `„`), each added letter
is measured as if it were an `m`, so the line still gets a width and
**Wrap to fit**. The real width is known only after the build. A line in
a new script (every letter drawn from a font) gets an estimated width,
shown as `about 480 px wide (estimate)`: each letter counts as an `m`.
Widths of new letters are estimates until the build. An estimate is
often too wide, so it never gives the screen-edge warning: the game-font
preview under the box shows the real width. Right-to-left lines in a new
script have no **Wrap to fit**. Look at these lines in the emulator.

**The subtitles of one movie share their room.** The subtitle lines of
a movie are packed together, and the packed size can grow only to the
next 64-byte step. That is often only a few bytes. Each subtitle row
says how much is left for its movie. When one line takes the room,
shorten another line of the same movie. This is a cautious limit: the
kit keeps to the size the game is known to load, not a proven maximum.

The honest rule: the editor checks what can be measured, but **only the
game shows what really fits**. Look at long lines in the emulator.

## 7. Codes you must keep

Some lines contain codes that the game reads, not the player. The editor
shows them as small coloured chips in the English text. Your translation
must contain the same codes.

| Looks like | What it is |
|---|---|
| `$zoom13;`, `$colc0c0c0;`, other `$…;` | Size, colour and other settings |
| `%d`, `%s` | A number or a word the game fills in |
| `&12` (`&` and two digits) | A controller button icon |
| `⟦0C⟧` and similar | A control code |

The easy way: **click a chip** in the English text. The code is typed
into your box at the cursor. This also works for codes you cannot type
on a keyboard, such as `⟦0C⟧`.

Or press **Use original**. It copies the English into your
box, codes included. Then replace the English words around the codes
with your own. You may move a code to where it belongs in your sentence;
do not delete or change it. If one is missing, the editor tells you
which. **Use original** marks the line as translated (green dot) even
though it is still in English. Replace the English before you build, or
press **Clear** if you want to leave the line for later.

Two more things in dialogue:

* **The speaker tag**, such as `[Canaan]` at the start of a field line.
  The game does not draw it, and the editor does not count it in widths.
  Leave it as it is: **By speaker** sorts the lines by it.
* **Button tags** such as `<○>`, `<△>`, `<□>` and `<×>`. The field window
  draws a picture of the button in their place. Keep them.
* In a right-to-left language, type the `[Name]` tag first. In the box
  it shows on the right. A tag left out, moved, or changed gets a
  warning.

**Choices.** Each line of a choice is one option. Keep the same number
of lines: the game acts on the number of the option picked. A choice
with another number of lines is an error, and translation memory does
not copy it.

## 8. Saving and backups

* **It saves by itself**, a moment after every change. The top of the
  page says `saved` with the time. You can also press **Save** or Ctrl+S
  (Mac: Cmd+S).
* If it ever says **save failed**, read the message (see
  [section 15](#15-when-something-goes-wrong)). The editor tries again
  by itself, first after a few seconds, then about once a minute. Your
  work stays on the page meanwhile.
  The editor will not open another project while your last change is
  not saved.
* If the project file was moved or deleted while it was open, the editor
  says **file gone** and asks. **Save it again here** writes it back
  where it was.
* **Backups** (top right) keeps older copies of your project in a folder
  next to it, named `<project> backups`:
  * an **automatic** copy about every ten minutes while you work;
  * a **checkpoint** whenever you ask, with a name you choose, such as
    "End of the Old Miltia chapter". Checkpoints are never deleted.
  * **Restore…** brings an old copy back. It first keeps a copy of how
    things are now, so you can undo a restore. If the project was
    changed in another tab since you opened it, Restore says so: reopen
    the project, then restore.
* These backups live on the same drive as the project. For real safety
  use **Save a copy elsewhere…** now and then, to a USB stick or a
  cloud folder.

## 9. Build and test your disc

1. Click **Build…** (step 4). A panel opens at the bottom.
2. Check the name of the new disc. The suggestion is fine.
3. Press **Check project** if you like. It runs the build's checks on the
   whole project and writes nothing. If it refuses lines it lists them:
   click one to open it, or press **Show them**. Fix them and check again.
4. Click **Build** and watch the log. Build runs the same check first and
   stops if a line is refused. It takes about fifteen seconds for a small
   project, and up to half a minute when letters are drawn from a font.

If any line has an error, nothing is built and the log lists the lines.
Click a line in the log to jump to it. Warnings do not stop a build.

When the build ends, the editor reads every translated line back out of
the new disc and compares it with what you typed, so you know the text
went in correctly. A build that is refused or fails leaves no half-made
file behind. (One case keeps a file: a finished disc that could not take
its name because another program had the old one open. See
[section 15](#15-when-something-goes-wrong).)

**Then look at it in the game.** Open the new `.iso` in PCSX2 and visit
a few screens you translated. (PCSX2 needs its own setup once; its site explains it. Then choose **System ▸ Start File** (or drag the file onto the PCSX2 window) and pick the
**new** file, the one with your language in its name.) The editor proves the text is on the
disc; only the game shows how it looks. Build early and look often.
Don't wait until everything is translated.

To change something, fix it in the editor and build again. Tick
**replace if it exists** to reuse the same file name.

## 10. Disc 1 and Disc 2

A project belongs to one disc. Almost all of the text (dialogue, menus,
battle and quest text) is the same on both discs and has the same line
ids. Only the movie subtitles differ: each disc has its own movies.

So translate on Disc 1 first. Then:

1. Switch **Advanced** on. In the **Bulk** menu, choose **Export TSV**.
   Your browser saves a `.tsv` file (usually in Downloads).
2. Choose **Change** in step 1 and pick Disc 2.
3. The editor sees that your project was made for Disc 1. It asks you to
   open a project for Disc 2, make a new one, or browse read only. Choose
   **New project for this disc**. The Language setup opens: pick the same
   language (and the same font, if you chose one) as for Disc 1.
4. In the **Bulk** menu, choose **Import TSV…** and pick the file from
   step 1. Every shared line comes over, and only Disc 2's movie
   subtitles are left to do. Lines you marked done stay done; drafts
   stay drafts.

While the open project belongs to the other disc, it is read only: you
can look and export, but nothing is changed or saved. This keeps the
lines of one disc out of the other disc's project.

## 11. Working faster

**Translation memory.** Many lines repeat ("Yes", "No", item names).
When you finish a line, the editor copies your text to every untranslated
line with the same English, as a **draft** (half dot). This includes
lines in other groups and other kinds of text: "Ice Storm" from the main
menu also goes to the battle data, which has its own byte limits. Drafts
are built into the disc like any translation. Open one and press **Accept
draft** when you have checked it fits there too. You can turn this off in the
**Bulk** menu.

**Translate a whole group outside the editor.** In the **Bulk** menu:

1. Pick a scene, map or mail inside a category. A top category such as
   Choices is not a group.
2. **Copy group for translation** puts the untranslated lines of the
   open group on your clipboard, numbered: `[1] text`, `[2] text`… A `⏎`
   marks a line break.
3. Paste them into any other tool, translate, and keep the numbers.
4. **Paste translations into group** reads them back and shows each line
   before it is applied.

Paste back into the same group, **before** you translate other lines of
that group by hand. The numbers count the untranslated lines, so they
shift when you do.

**Spreadsheets.** With **Advanced** on, the Bulk menu can export the
whole project as a TSV file (open it in Excel, LibreOffice or Google
Sheets) and import it again. Each line carries its own id, so this is
the safest way for long work outside the editor. These two items are
only in the menu while Advanced is on.

**Import TSV…** works in two steps. **Check** reads the file and says
how many lines are new and how many would replace a translation you
already have. Nothing is changed yet. The button then says **Import N
rows**. Before it replaces any of your lines, the editor makes a
checkpoint named "before TSV import", so you can go back.

The file has four columns: id, source, translation and state (done or
draft). A file with three columns works too, and anything after the
fourth column (your own notes) is left out. On import, a line with the
same text as in the project takes the state written in its row, so you
can mark checked drafts `done` in the spreadsheet; with no state column
it keeps its state. A line you changed in the spreadsheet becomes a
draft: check it in the editor and press **Accept draft**. A line new to
the project takes its state column, or becomes a draft when there is
none.

## 12. Languages with other alphabets

The editor handles Cyrillic, Greek, Arabic, Hebrew, Hindi, Thai, Korean,
Cherokee, Georgian and many more: 382 languages are listed. N'Ko and Adlam
work like Arabic: right to left, drawn from a font such as Noto Sans NKo.

**Joining letters touch.** In Arabic, N'Ko, Syriac and the other
scripts whose letters join, each letter is drawn up to the edge of its
neighbour, so a word reads as one stroke. Letters that do not join the
letter after them (alef, dal, reh, waw) keep a small gap there, as in
print. The same goes for the headline of Hindi and Bengali. The preview
shows what the game shows. (In a very large project, more than about
180 different letter shapes, the rarest shapes get fixed-width places in
the game's font. They stay joined: the build draws their joining stroke
a little longer.) This is on by itself for these scripts; with **Advanced** on, Set
up… has a **letters touch (joining scripts)** box to switch it off.

![Arabic and N'Ko lines in the game: a cutscene line, a menu prompt and a field window line of each, the letters joined](images/ingame-xs2-arabic-nko-joined.png)

![The same line of field dialogue translated into Chinese, Arabic, Cherokee and Georgian in the editor, each with its preview in the game's font](images/editor-other-scripts.png)

* **You need a font file** on your computer that has your letters. The
  setup finds suitable ones. Free [Noto fonts](https://fonts.google.com/noto)
  cover almost every script. (A language that only adds a few letters
  needs no font file: the kit brings one.)
* **Keep that font.** The project remembers where the font file is. If
  you move to another computer, install the same font there and pick it
  again in Set up….
* **Large alphabets have room.** The game's font has 246 free places for
  new letters as it is: an alphabet or a syllabary fits. When a project
  needs more (Korean, Chinese, Japanese, a whole game in an Indic
  script), the build switches to a large-alphabet mode by itself and
  opens the part of the font the Japanese release keeps its kanji in:
  up to 3,255 letters. You don't need to do anything, and the build log
  says when it happened. English lines you have not translated yet stay
  as they are. (If a disc has an original line that this mode would
  change, the build writes that line again so it looks as before.)
* **Chinese, Japanese and Korean** are drawn full-width from your font,
  as in the Japanese release.

  ![A Korean build in the game: the Episode I data prompt with its Yes and No](images/ingame-xs2-korean-prompt.jpg)
* **Right-to-left languages** (Arabic, Hebrew, Persian…) are put in the
  right order when you build. To right-align the lines in the field
  window, switch **Advanced** on and tick **right-align dialogue** in Set
  up…. It is off by default, and has not been looked at in the game yet. In Simple mode the setup says which
  applies; the checkbox is under Advanced. Cutscene lines, subtitles, battle and menu
  text are always left as the game places them (centred or on the left).
* **A menu line that starts with `:`** (or `-`, `*`, `>`) followed by
  spaces: in a right-to-left language, type that mark at the end of
  your text. It then shows next to the button icon. The editor warns
  when it is at the start.
* **Program text** (the save and load prompts) with a control code at
  the start or end of a line cannot be translated into a right-to-left
  language: the code would swap places with the text. The editor marks
  those lines as errors.
* **Battle text and program text** with new letters must stay within
  the bytes of the original. The build names any line that does not.
* **The small header font** draws Latin letters and digits only. The
  game uses it for window titles, the NO DATA tile and the name card in
  the main menu. A new letter there shows blank, so the editor warns on
  those lines: keep Latin there, or leave the line as it is.
* **A menu line that the game centres** (it starts with a `$rx` code)
  stays centred in a right-to-left language: the build moves it by the
  difference in width. Other menu lines stay on the left.
* The battle screen has not been checked in the game in a new script.

## 13. A Japanese disc as the base

You can pick a Japanese disc (`SLPS_253.68` / `SLPS_253.69`) in step 1
instead of a USA one. The editor then translates from the Japanese text,
and it says so at the top. Know these limits first:

* **The program's own strings are not listed** (save and load prompts).
  Only the USA build's program text is read.
* **The Japanese font has no accented Latin letters**, and the editor
  cannot draw new letters into it yet. A Japan-disc project builds only
  in letters that font has: plain ASCII Latin, Russian and Japanese.
  Spanish, French and German need their accents drawn, so they cannot be
  built there yet.
* Dialogue can get longer than the Japanese where the script allows it.
  This was seen in PCSX2: 22 longer English lines in the first cutscene.

For most languages, the USA disc is the better base.

**The Japanese text as a help.** With a USA disc as the base, Advanced
can show the Japanese original above each English line. In Set up…,
under **Translate from**, choose a Japanese disc of the same number.
The first time, pairing the two discs takes a few minutes. It is then
saved, so the next start is quick.

## 14. Good habits

* **Make the project before you type.** Lines typed before a project
  exists live only in the browser tab. The editor warns you if you try
  to leave the page with such lines. When you then make or open a
  project, they go into it, and if the project already has a different
  translation of a line, the editor asks which one to keep.
* **Use one browser tab** for a project. Two tabs on the same project
  can overwrite each other's work on the same line.
* **Wait for `saved`** before you close the tab or switch projects.
* **Name a checkpoint** before any big step: a paste, an import, a
  restore.
* **Build small and look in the emulator** early.
* **Never use a built disc as the "original"** in step 1.
* After you switch to a different project, check the output name and
  the **replace if it exists** box before you build, so you don't
  replace another language's disc.

## 15. When something goes wrong

| What you see | What to do |
|---|---|
| The launcher window closes at once, or says Python is missing | Install Python 3.9 or newer, then run the launcher again. On Windows, tick **Add Python to PATH**. |
| "Could not install the requirements automatically" | The first start needs internet. On Ubuntu/Debian also run `sudo apt install python3-venv`. |
| The browser page says it cannot connect | The text window was closed. Run the launcher again. |
| The editor opens empty | It got a different address this time (another program used port 20892). Pick the disc again and **Open…** your project. |
| My disc is not in the list | Click **Choose disc…** and browse to the file, or paste its full path into the path box. |
| "this project was made for a different disc image" | You picked a disc you built, the other disc number, or another version of the game. Pick the untouched original the project was made for. |
| The banner says the project is for another disc, and nothing saves | The project is read only on this disc. See [section 10](#10-disc-1-and-disc-2). |
| "the game's font has no letter for …" under a line | The game cannot draw that letter in your language setup. Use another letter, or open Set up… and choose a font that has it. |
| "the game's codes differ from the original" | A code is missing or changed. Press **Use original** and translate around the codes ([section 7](#7-codes-you-must-keep)). |
| "… bytes, but this string has room for …" | Shorten the text. This kind of text has a hard limit. |
| "the subtitles of this movie can be only N bytes longer in total than the original…" | The lines of one movie share a small room. Shorten this line or another line of the same movie ([section 6](#6-how-long-can-a-line-be)). |
| "this choice has N options, one per line" | Keep one line per option, as in the English ([section 7](#7-codes-you-must-keep)). |
| "the game wraps this to about N lines in the window" | A warning only. Shorten the line if you can, then look at it in the game. |
| "save failed" | Your work is still on the page. Do not close or reload it. Check that the drive is connected and not full, then press **Save**. If that fails, use **Backups ▸ Save a copy elsewhere…**. |
| "the build is finished and verified, but … could not be replaced" | Another program has the old built disc open, often PCSX2. Close it and build again. Or use the finished disc as it is: it is kept beside it with `.partial` at the end; rename it to end in `.iso`. |
| "another build (pid …) is writing …" | Wait for the first build to end. A lock left by a build that crashed is taken over by itself. |
| "not enough free space" | A build needs about 6 GB unless the output is on the same drive as the original and that drive can clone files (APFS on a Mac; Btrfs or XFS on Linux). Free some space, or build onto another drive. |
| A line has no box, and says **Locked — reference only** | The game reads that text as data: a file name, a setting, a command name. Changing it can stop the game from starting, so it cannot be edited. Nothing to do. |
| "N translated lines are locked, so the build refuses this project" | An older project or an imported file holds a translation of a locked line. Press **Clear these** in the banner. The original text stays. |
| "drawn with the game's small header font; new letters show blank" | Keep Latin letters on that line, or leave it untranslated ([section 12](#12-languages-with-other-alphabets)). |
| "file gone" next to Save | The project file was moved or deleted. Press **Save it again here** in the box that opens, or use **Backups ▸ Save a copy elsewhere…**. |
| The Build says 1 error but the list is empty | The line is a hidden one. Switch **Advanced** on, tick **Show hidden lines** in the Bulk menu, then filter by **Errors only**. |
| The text looks wrong in the game | Text runs out of its box: shorten it. A letter is missing or odd: tell us which line, in a GitHub issue. |

If you are stuck, open an issue on the kit's GitHub page. Say what you
clicked, and copy the exact message.

## 16. Words used in this guide

| Word | Meaning |
|---|---|
| **ISO, disc image** | One big file that is a copy of a game disc. |
| **Retail, original** | Your untouched copy of the disc. |
| **Project** | The small `.json` file with your translation. |
| **Build** | Make a new disc image with your translation in it. |
| **Line, row** | One piece of game text: a sentence of dialogue, an item name, a menu word. |
| **Group** | Lines that belong together: one scene, one map, one list of names. |
| **Bytes** | How much room text takes on the disc. A plain letter is one byte. |
| **px (pixels)** | Dots on the screen. Used to measure how wide a line is drawn. |
| **Field window** | The message box on the maps: talking to people, "You obtained …". It wraps long lines by itself. |
| **Draft** | A line filled in for you from the same English elsewhere. Check it, then accept it. |
| **Code, token, tag** | Instructions for the game inside a line. Keep them. |
| **Font** | The shapes of the letters. The game has its own; other alphabets borrow one from your computer. |
| **Cache** | What the editor remembers about a disc so the next start is quick. Bulk ▾ shows where it is and can delete it. |
| **TSV** | A spreadsheet saved as plain text, one line per row. |
| **Emulator** | A program (PCSX2) that plays PlayStation 2 games on a computer. |
