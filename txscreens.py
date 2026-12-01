"""txscreens.py — the start of the game, screen by screen, for the translation editor.

A translator who boots a build sees the first few screens long before any
dialogue. Every word on them is in the catalog, spread over a menu file, the
program and a cutscene. This table lists them in play order, so the editor can
show a "Start of the game" group. It also names the rows the game draws with a
second, small font (window headers, the NO DATA tile, the main menu's name
card), and the words on these screens that are pictures, not text.

How it was checked (USA Disc 1, PCSX2 2.9, 2026-11-27):

* A "star" build put ``*`` in place of the first letter of every shown row.
  Each screen below was walked on it and on the retail disc. A row is listed
  under a screen only if its star (or its marked text) was seen there.
* A probe build marked rows that have twins (Yes/No twice, ON/OFF twice, two
  "  Configuration", two "Extra") with their row number, and put Arabic into
  the name-card rows. That build answered:
  the Episode I clear data check and "End setup?" both use MainMenu.txd
  0520/0521, not 0069/0070; the setup's ON is 0366 (so OFF is 0365, its pair);
  the setup's header is BOOT 0068b800; the name card's "Extra" header is BOOT
  0069d548; the name card shows 0009 (the E.S.), 0000 (copilot) and 0012
  (Extra box), not 0026/0017/0029.
* The small font has no ``*`` and no new letters: a star row there showed its
  first letter blank, and Arabic in "  Select", "NO DATA", 0009, 0000 and 0012
  drew nothing (Latin letters and digits in the same rows did draw).

Not seen, so not listed: a memory card check at power-on (the game goes from
the logos to the title without one when the card is fine).
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

M = "txt:0:yosikawa/MainMenu.txd:"


def _mm(*nums: int) -> List[str]:
    return [f"{M}{n:04d}" for n in nums]


# (key, screen name as the editor shows it, how to get there, rows seen on it,
#  rows of the same screen that the walk did not show: other answers, errors)
SCREENS: List[Tuple[str, str, str, List[str], List[str]]] = [
    ("title", "Title screen",
     "after the logos. NEW GAME and CONTINUE are a picture (see Not in this editor)",
     # the disc read error can show on any screen; it is listed here, the first one
     [], ["exe:BOOT:00688430"]),
    ("clear", "New Game → Episode I clear data check",
     "NEW GAME on the title screen",
     _mm(206, 207, 520, 521, 209),
     _mm(200, 201, 202, 203, 208, 210, 211, 212, 213, 215, 216, 218, 219, 220, 221, 222, 223, 224, 225)
     # the program's memory-card screens (no card, no room, "Start game?"); the walk had a card with room
     + [f"exe:BOOT:{a}" for a in ("00a83180", "00a831c8", "00a83228", "00a83280", "00a832d8", "00a83348",
                                  "00a83390")]),
    ("setup", "Setup (Configuration)",
     "after the clear data check",
     ["exe:BOOT:0068b800"] + _mm(346, 366, 344, 358, 349, 363, 382, 380, 385, 226, 227),
     _mm(365, 357, 359, 364)),
    ("endsetup", "End setup",
     "○ on the setup screen",
     ["exe:BOOT:0068b688"] + _mm(214, 520, 521),
     []),
    ("movie", "Opening movie (and its pause prompt)",
     "after End setup; START pauses it",
     ["exe:BOOT:002b78c0", "exe:BOOT:002b7950", "exe:BOOT:002b7980", "@movie/en/s010100.txt"],
     []),
    ("opening", "Opening scene",
     "after the movie; START shows the same pause prompt",
     ["@cf/en/sc8001.sbl"],
     []),
    ("menu", "Main menu (first time opened)",
     "△ in the first field (E.S. Asher)",
     _mm(9, 0, 12) + ["exe:BOOT:0069d748", "exe:BOOT:0069d548", "exe:BOOT:0069d740"]
     + _mm(410, 411, 412, 413, 433, 415, 419, 431, 186, 187),
     []),
    ("load", "Continue → Load",
     "CONTINUE on the title screen",
     _mm(513, 532, 514, 515, 516) + ["exe:BOOT:0068b688"] + _mm(534, 529)
     + ["exe:BOOT:0069d8c8", "exe:BOOT:0069da70"],
     _mm(527, 536, 543, 544, 545, 553, 556, 557, 558, 559)),
]

# Rows drawn with the game's small header font (window titles, the NO DATA
# tile, the name card). It has Latin letters and digits only: '*' and every
# new letter show blank. -> evidence.
HEADER_FACE: Dict[str, str] = {
    "exe:BOOT:0068b800": "setup window title 'Configuration' (probe build)",
    "exe:BOOT:0068ab28": "the other '  Configuration' window title: the star build showed the Options title blank-starred, but did not tell which of the two rows it is",
    "exe:BOOT:0068ab38": "Options window title 'Instruction' (star build)",
    "exe:BOOT:0068ab48": "Options window title 'Controller' (star build)",
    "exe:BOOT:0068b688": "window title 'Select' (star build, Arabic build: blank)",
    "exe:BOOT:0069d548": "name card title 'Extra' (probe build)",
    "exe:BOOT:0069d740": "name card title 'Time' (star build)",
    "exe:BOOT:0069d748": "name card: main pilot (star build; the only Canaan row left after the probe)",
    "exe:BOOT:0069d8c8": "save tile 'NO DATA' (Arabic build: blank)",
    "exe:BOOT:0069da70": "save tile 'NO DATA' (Arabic build: blank)",
    M + "0009": "name card: the E.S. name (probe build: Arabic blank)",
    M + "0000": "name card: copilot (probe build: Arabic blank)",
    M + "0012": "name card: Extra box (probe build: Arabic blank)",
}

HEADER_NOTE = ("drawn with the game's small header font; new letters show blank — "
               "keep Latin here or leave it")

# Words on these screens that are pictures. Each names a coverage.MEDIA_ROWS
# entry by one of its TOC globs (that entry says what the kit can do with it),
# and the file the words are in when that was looked at (None: one of that
# entry's files, not pinned down).
# (screen key, glob in MEDIA_ROWS, file or None, what is seen on this screen)
UI_SHEETS = "yosikawa\\obj01.xtx"        # the MEDIA_ROWS entry of the UI sheets
PICTURES: List[Tuple[str, str, Optional[str], str]] = [
    ("title", "yajima\\title.bin", "yajima\\title.bin, yajima\\title2.bin",
     "the logos, DISC 1 and the copyright line"),
    ("title", "yajima\\titleobj.xtx", "yajima\\titleobj.xtx", "NEW GAME, CONTINUE"),
    ("movie", UI_SHEETS, None, "Loading..."),
    ("movie", "movie\\*.sfd", "movie\\s010100.sfd",
     "Namco Presents, A MONOLITH SOFTWARE INC. Production (drawn into the movie)"),
    ("menu", "yosikawa\\bg01.xtx", "yosikawa\\bg01.xtx", "the menu tabs: Items, Ether, Skills, Tech, Status, Party"),
    ("menu", UI_SHEETS, None, "Options"),
    ("menu", "yosikawa\\model\\atk.txy", "yosikawa\\model\\atk.txy", "<< COMBATANT >>"),
    ("menu", "yosikawa\\model\\rsv.txy", "yosikawa\\model\\rsv.txy", "<< RESERVE >>"),
    ("menu", UI_SHEETS, "yosikawa\\obj01.xtx", "Main Pilot, Copilot, Standby Room"),
    ("load", UI_SHEETS, None, "L O A D, No. 01"),
]

# what texture-import can replace on these screens (coverage.MEDIA_ROWS says
# "checked on disc copies, not yet seen in the game" for each)
TEXTURE_IMPORT = ("yajima\\titleobj.xtx", "yosikawa\\model\\atk.txy", "yosikawa\\model\\rsv.txy")


def _media_row(glob: str):
    import coverage
    for row in coverage.MEDIA_ROWS:
        if glob in row[2]:
            return row
    return None


def pictures() -> List[dict]:
    """The picture text of the start-up screens, with coverage.MEDIA_ROWS' status."""
    names = {k: n for k, n, *_ in SCREENS}
    out = []
    for key, glob, file, seen in PICTURES:
        row = _media_row(glob)
        out.append({"screen": names[key], "file": file or "", "seen": seen,
                    "what": row[1] if row else "", "status": row[3] if row else "",
                    "texture_import": (file or "") in TEXTURE_IMPORT})
    return out


def _expand(ids: List[str], index: Dict[str, dict]) -> List[str]:
    """Row ids, with "@file" standing for every row of that file id prefix
    (txt:<n>:<file>:) that is shown (no hide reason), in catalog order."""
    out: List[str] = []
    for i in ids:
        if i.startswith("@"):
            pre = ":" + i[1:] + ":"
            out += [rid for rid, r in index.items()
                    if rid.startswith("txt:") and pre in rid and not r.get("hide") and not r.get("lock")]
        elif i in index:
            out.append(i)
    return out


def screens_for(rows: List[dict]) -> List[dict]:
    """[{key, name, how, ids, more}] for this catalog: ids that the catalog has,
    files expanded. Used by the server (decorate) and sent to the page."""
    index = {r["id"]: r for r in rows}
    out = []
    for key, name, how, seen, more in SCREENS:
        out.append({"key": key, "name": name, "how": how,
                    "ids": _expand(seen, index), "more": _expand(more, index)})
    return out


def decorate(rows: List[dict]) -> List[dict]:
    """Set ``screen`` (first start-up screen a row is on) and ``small_font``
    (the header-font note) on the catalog's rows, in place. Returns the
    screens table for the page."""
    table = screens_for(rows)
    index = {r["id"]: r for r in rows}
    for s in table:
        for rid in s["ids"] + s["more"]:
            index[rid].setdefault("screen", s["name"])
    for rid in HEADER_FACE:
        if rid in index:
            index[rid]["small_font"] = HEADER_NOTE
    return table


def wire(rows: List[dict]) -> dict:
    """What the page gets with the catalog: the screens, the header-font ids
    and the picture list."""
    return {"screens": screens_for(rows), "header": sorted(HEADER_FACE), "pictures": pictures()}


def selftest(iso: Optional[str] = None) -> int:
    fails = 0

    def chk(cond, what):
        nonlocal fails
        print(("ok   " if cond else "FAIL ") + what)
        fails += 0 if cond else 1

    keys = [s[0] for s in SCREENS]
    chk(len(keys) == len(set(keys)), "screen keys are unique")
    for key, glob, _, _ in PICTURES:
        chk(key in keys, f"picture {glob} names a screen ({key})")
        chk(_media_row(glob) is not None, f"picture {glob} is a coverage.MEDIA_ROWS entry")
    for g in TEXTURE_IMPORT:
        chk(any(g == p[2] for p in PICTURES), f"texture-import file {g} is in the picture list")
    clear = next(s for s in SCREENS if s[0] == "clear")
    chk(M + "0520" in clear[3] and M + "0069" not in clear[3], "clear data check uses Yes/No 0520/0521")
    fake = [{"id": i} for s in SCREENS for i in s[3] + s[4] if not i.startswith("@")]
    fake += [{"id": "txt:0:cf/en/sc8001.sbl:0006"}, {"id": "txt:0:cf/en/sc8001.sbl:0001", "hide": "x"},
             {"id": "txt:1:movie/en/s010100.txt:c1"}]
    for i in HEADER_FACE:
        if not any(r["id"] == i for r in fake):
            fake.append({"id": i})
    table = decorate(fake)
    by = {r["id"]: r for r in fake}
    op = next(s for s in table if s["key"] == "opening")
    chk(op["ids"] == ["txt:0:cf/en/sc8001.sbl:0006"], f"@file expands to shown rows only ({op['ids']})")
    chk(by[M + "0520"]["screen"] == "New Game → Episode I clear data check",
        "a row on two screens is labelled with the first one in play order")
    chk(by[M + "0009"].get("small_font") == HEADER_NOTE and "small_font" not in by[M + "0206"],
        "header-font rows get the note, others do not")
    w = wire(fake)
    chk(len(w["pictures"]) == len(PICTURES) and w["header"], "wire() carries pictures and header ids")
    if iso:
        import txcatalog
        cat = txcatalog.build_catalog(iso)
        index = {r["id"]: r for r in cat["rows"]}
        missing = [i for s in SCREENS for i in s[3] + s[4] + list(HEADER_FACE) if not i.startswith("@") and i not in index]
        chk(not missing, f"every listed row is in the disc's catalog ({missing[:5]})")
        hidden = [i for s in SCREENS for i in s[3] if not i.startswith("@") and index.get(i, {}).get("hide")]
        chk(not hidden, f"no listed row is hidden ({hidden[:5]})")
        rows = [dict(r) for r in cat["rows"]]
        decorate(rows)
        undecorated = [i for i in HEADER_FACE if not next((r for r in rows if r["id"] == i), {}).get("small_font")]
        chk(not undecorated, f"decorate() marks every header-font row of the disc's catalog ({undecorated[:5]})")
        t = screens_for(cat["rows"])
        chk(all(s["ids"] for s in t if s["key"] != "title"), "every screen but the title has rows on this disc")
    print(f"{'FAIL' if fails else 'ok'}: txscreens selftest ({fails} failed)")
    return 1 if fails else 0



self_test = selftest     # the name cli.py self-test calls


if __name__ == "__main__":
    import sys
    args = sys.argv[1:]
    if args[:1] == ["selftest"]:
        iso = args[args.index("--iso") + 1] if "--iso" in args else None
        sys.exit(selftest(iso))
    print(__doc__)
