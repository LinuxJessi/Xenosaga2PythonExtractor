# A tour of the output

This page shows what the kit gives you after it has unpacked your discs, and
where to look first.

## In short

The kit makes one output folder with three things in it:

* **`browse/`** is the folder for you. It holds the game's pictures as PNG,
  its 3D models as `.glb` files (a 3D model file that Blender and most 3D apps
  open), its sounds as WAV, its music, its text and its movies.
* **`dump/`** is the folder for tools. It holds the game's own files, unpacked
  but not converted, laid out the way the game finds them.
* **`manifest.csv`** is a list of every file the kit unpacked, one line each.
  You can open it in a spreadsheet.

Rule of thumb: **`dump/` is for tools, `browse/` is for people.**

```
OUT/
  manifest.csv   one row per object: area, in-game path, sector, size, sha1, kind
  dump/          the discs, unpacked, as the game addresses them (9,030 objects)
  browse/        the same assets converted to formats your desktop opens
```

The counts on this page are from the USA discs, with Disc 1 and Disc 2 given
together.

## Step by step

1. **In the app:** open the card **Unpack the discs** (step 1 under
   "Start here"), pick your disc images and an Output folder, and run it. This
   fills `dump/` and writes `manifest.csv`.
2. Optionally run **Check the unpacked files** (step 2) with the same folder.
   It re-checks every file and tells you if anything was lost or damaged.
3. Run **Convert to files you can open** (step 3) with the same folder. This
   fills `browse/`.

**From a terminal** the same three steps are:

```sh
python cli.py dump    --iso "Disc 1.iso" --iso "Disc 2.iso" --out out/ --code   # unpack both discs
python cli.py verify  --out out/                                                 # optional check
python cli.py browse  --out out/                                                 # convert for people
```

`dump` copies every file off the discs; `--code` also copies the game's
program files. `verify` checks what was unpacked. `browse` converts it.

## Where to look first

* `textures_png/chain0/model/char/pc/`: the party's textures (the painted
  pictures wrapped around each model).
* `music/001_milchia.wav`: a song, played the way the PS2 plays it.
* `scripts/chain0/cf/sc1010.sb.asm` next to
  `text/chain0/cf/en/sc1010.sbl.txt`: one scene's script and its dialogue.
* `movies/`: the cutscenes.

## What is in `browse/`

| Folder | Made by | What you get |
|---|---|---|
| `models/` | `--kinds models` | every `.pxy` as a `.glb` for Blender (944 on Disc 1, about a minute), with `models.csv` saying for each file whether it had textures and a skeleton, its triangle count and whether every numeric check passed |
| `textures_png/` | `--kinds textures` | every `.txy` page as named PNGs (`shion00_hair`, `kosmos00_face`): 65,938 from 941 files; texture pages found inside effect files under `_embedded/` |
| `xtx/` | `xtx` | the 85 UI sheets |
| `fonts/` | `fonts` | the four glyph sheets of each font + metrics |
| `text/` | `text` | dialogue banks, menus, subtitles and quest text as UTF-8 |
| `scripts/` | `scripts` | the 465 scripts disassembled, dialogue inline ([SCRIPTS.md](SCRIPTS.md)) |
| `audio/` | `audio` | the 3,733 named samples as WAV |
| `music/` | `music` | the 31 songs: MIDI, SoundFont, WAV ([MUSIC.md](MUSIC.md)) |
| `images/` | `images` | the `.jpg` files, and the two `.txy` files that are really JPEGs |
| `movies/` | `movies` | cutscenes, monitor clips and voices through ffmpeg |
| `code/` | `dump --code` | the executables and IOP modules, for disassemblers |
| `small/` | `small` | the one-off files below: boot screens, title logos, the save icon, the battle strings, and `small.csv` |

A few words in that table: a "UI sheet" is one of the pictures the menus and
screens are cut from. A "glyph sheet" is a picture of a font's letters. UTF-8
is the ordinary text encoding your computer's text editor uses. ffmpeg is a
free video tool the kit uses for the movies (the app bundles it).

## What is in `dump/`

The game keeps its files inside a few big container files on the disc. The
kit calls each of these a "chain". Every chain becomes one folder.

* **`chain0/`** is the game itself. It is the same on both discs.
* **`chain1/`** is Disc 1's movies, cutscene voices and motion.
* **`chain2/`** is the same for Disc 2.

The `kind` column of the manifest says what each object is (`sniff.py`
decides this). The formats behind the kinds are described in
[FORMATS.md](FORMATS.md) and [research/small-files.md](research/small-files.md).

## The small files (`smallfiles.py`)

A handful of one-off files hold things like the boot screens, the title logo
and the memory card icon. `smallfiles.py` turns them into pictures and tables.
`browse` runs it as the `small` kind (into `browse/small/`, with `small.csv`
saying what every side file is). You can also run it directly on the files
you name:

```sh
python smallfiles.py OUT/dump/chain0/credit.bin OUT/dump/chain0/carddata.bin \
    OUT/dump/chain0/yajima/title.bin OUT/dump/chain0/yamamoto/batdat.us --out small/
```

This decodes the four files you name and writes the results to `small/`.

| File | Becomes |
|---|---|
| `credit.bin` | the six boot screens as JPEG: Namco, Monolith Software, CRI Sofdec/ADX, KORG, Dolby Pro Logic II, "Produced by NAMCO" |
| `yajima/im.bin` | four character key-art screens (JPEG) |
| `yajima/title.bin`, `title2.bin` | the title logo, "DISC 1" and "DISC 2", as PNG |
| `carddata.bin` | the save's `icon.sys` (its title) and 3D icon, with the icon texture as PNG |
| `yajima/synopsis.bin` | its two XTX sheets |
| `yajima/titlebg2.bin` | the 190 members of the title scene (models, motion, cameras) |
| `yamamoto/batdat.us` | 1,085 strings (names and descriptions of skills, items, equipment, enemies; battle messages) as CSV |

## Technical details

### `dump/`: three chains and the code

| Area | Comes from | What it holds |
|---|---|---|
| `chain0/` | `XENOSAGA.00-.02`, the same on both discs | the game: 8,605 objects |
| `chain1/` | `XENOSAGA.10-.14`, Disc 1 | Disc 1's movies, cutscene voices and motion: 233 |
| `chain2/` | `XENOSAGA.20-.24`, Disc 2 | Disc 2's: 192 |
| `browse/code/` | the ISO file system (`--code`) | `SLUS_208.92`, `SLUS_211.33` (identical), `OV01.OVL`, `OV02.OVL`, the IOP modules |

ARX-compressed objects (three, all under `yajima\`) are written
decompressed; `verify` recompresses them and checks the sha1.

### `chain0/` by folder

| Folder | Objects | What it is |
|---|---|---|
| `model/` | 2,918 | every model: `char/` (pc, npc, cf_npc, citizen), `enemy/`, `robo/` (E.S.), `mobj/` (map objects), `map/`; each as `.pxy` mesh + `.txy` textures + `.xhr` skeleton, maps with `.id` data and their enemy scripts (`map/E2_*.bin` + `map/en/*.sbl`) |
| `sound/` | 2,708 | `vsf/` and `vsf/battle/` sample banks with their `.prj` projects, `smf/` the 31 songs (`.mid` + `.prj` + `.vsf`), `adx/` streamed music and voices |
| `simajiri/` | 1,147 | effects: 1,022 `.esd`, 125 `.esp` |
| `cf/` | 1,022 | scenes: 352 scripts `.sb` with their text in `cf/en/*.sbl`, 314 `#scn` asset lists (`.txt`), 4 `.ene` tables |
| `yamamoto/` | 320 | battle: `map/` battle maps, `mot/` motions, `stat/stat.xtx` (the battle HUD), `batdat.us` (the battle database) |
| `motion/` | 237 | character motion `.xap` and the face clips `face_all.fap` |
| `iwase/` | 80 | quest and citizen text (`.txt`, Shift-JIS), citizen portraits, door/item images |
| `matumoto/` | 58 | field objects: items, treasure boxes, save points, breakables, and their `.dat` tables |
| `yosikawa/` | 56 | menus: `MainMenu.txd`, `Tutorial.txd`, `Location.txd`, the menu background model, UMN images |
| `yajima/` | 33 | title, ending and game-over art, the synopsis pictures, and the packs below |
| `movie/` | 20 | `cfevent/*.ipu` monitor clips |
| `omiya/` | 2 | two UI sheets |
| (root) | 4 | `font0.us`, `font1.us`, `credit.bin`, `carddata.bin` |

`chain1/` and `chain2/` each hold `movie/` (the `.sfd` cutscenes, `.ipu`
clips, `en/*.txt` subtitles), `sound/adx/cfevent/` (cutscene voice and
music streams), `motion/cfevent/` (cutscene motion) and a 16 MiB file of
zeros, `16m.bin`.
