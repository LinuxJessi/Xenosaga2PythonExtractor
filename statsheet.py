"""statsheet.py — the battle HUD sheet ``yamamoto\\stat\\stat.xtx``: export, repaint, write back.

New for this kit (2026-11-21). Episode I draws its battle labels from a letter grid
in ``stat.xtx`` and Episode III from letter cells in its window sheets (their
``statfont.py``). Episode II has no such letter font. Its ``stat.xtx`` holds
finished pictures: four sets of digits, the words of the battle screen (``Break
Block``, ``STOCK``, ``ETHER``, ``BOOST``, ``FRONT``...), the portraits, bars and
icons, and no alphabet. Names and descriptions in battle are strings of
``batdat.us`` (``text-export``; ``langpack.py`` kind ``battle``); which routine
draws them on the battle screen has not been traced, and translated battle
text has not been seen in the game (docs/ALPHABETS.md). So what a translation
changes here is pixels: this module is the counterpart of the other kits'
statfont for the part of the HUD that is drawn from this sheet.

The sheet is one 512x128 PSMCT32 upload that the battle overlay reads as a
1024x256 PSMT8 texture with many 256-colour palettes parked in its bottom
rows. Which palette colours which sprite is decided by the code that draws it,
read from the USA battle overlay OV01.OVL (decompile: xenosaga2-decompiled/
decompiled/ov01; the overlay is loaded at 0xa7f000):

    FUN_00aa8290   uploads the sheet (FUN_001b2120): GS page 0x3800, buffer width 8
    FUN_00aa82d8   sets TEX0 from a 16-byte record {u16 TBP, u16 CBP, 4 zero bytes,
                   u64 ALPHA}: TEX0 = TBP | CBP << 37 | 0x2000000629340000
                   (PSMT8, TBW 16, 1024x256, CT32 CSM1 palette)
    0xab68b8       32 such records: 10 big portraits (FUN_00aa8390, by character),
                   10 more for their second set (FUN_00aa83d0), then 12 fixed ones,
                   each with its own setter (FUN_00aa8410 ... FUN_00aa8570)
    FUN_00aa7f30   one sprite: screen x, y, w, h, texture u, v  (FUN_00aa7fe0,
                   FUN_00aa8090, FUN_00aa8148: the same with a second corner or a tint)

A record's TBP is 0x3800, 0x3880 or 0x38c0: the same picture seen from GS page
0, 4 or 6, so u/v count from x = 0, 512 or 768 of the sheet (and run on into the
next row of pages). A CBP minus 0x3800 is a block of the sheet's own upload, read
as a 16x16 CT32 tile of a 512-wide buffer: the palette. Every draw of the sheet
goes through those setters (OV01 builds TEX0 for it in one place only), so the
table ``SPRITES`` below is the list of calls: palette setter, then the rectangles
drawn under it, with the function each was read in. Rendered that way the
portraits, digits and labels come out in their colours (the checks are in
docs/FORMATS.md, "The battle HUD sheet").

Builds: ``stat.xtx`` is byte-identical on the USA and Japan discs, the 32 TEX0
records and the rectangle tables are byte-identical in both OV01.OVL files, and
the drawing code (0xaa3330-0xaa85a0 in the USA overlay) differs between them
only in data addresses and one screen width, so the table holds for both. The
demo disc (Xenosaga Freaks) has another ``stat.xtx`` and other code; it is
refused.

What can be changed: the pixels of every listed sprite, within the colours its
palette already has (a palette is shared by several sprites and by both sets of
a portrait, so colours are not added; each changed pixel takes the nearest
existing colour, and the report says how far off the worst one is). Sizes and
positions are immediates in code and stay. Pixels no listed sprite covers are
exported transparent and cannot be changed: nothing read so far draws them.

    python cli.py statsheet-export --iso DISC1.iso --out tr/statsheet
    (edit tr/statsheet/stat.png)
    python cli.py statsheet-import --iso DISC1.iso --png tr/statsheet/stat.png --out tr/statsheet-out
    python cli.py patch --iso DISC1.iso --out NEW.iso --set "chain0:yamamoto\\stat\\stat.xtx=tr/statsheet-out/stat.xtx"

``statsheet-export`` writes ``stat.png`` (every sprite in its palette),
``stat-unassigned.png`` (what no sprite covers, as grey levels) and
``statsheet.json`` (the rectangles and palettes). An unchanged ``stat.png``
imports to the disc's own bytes. The sheet is a chain-0 object and both discs
carry it, so patch each disc.

Not seen in the game: the rectangles are read from code and the renders judged
by eye; no edited sheet has been booted.
"""
from __future__ import annotations

import hashlib
import json
import struct
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

SHEET = "yamamoto\\stat\\stat.xtx"
BASE_PAGE = 0x3800               # GS block the sheet is uploaded to (FUN_00aa8290)
W, H = 1024, 256                 # the PSMT8 texture
CW, CH = 512, 128                # the CT32 upload
RETAIL_SHA1 = "b5f7faf3d84c"     # stat.xtx on the USA and Japan discs (first 12 hex digits)


class StatSheetError(ValueError):
    pass


# --- the 32 TEX0 records at 0xab68b8 (USA OV01.OVL): (TBP, CBP) ------------------------

TEX0_RECORDS: Tuple[Tuple[int, int], ...] = (
    # FUN_00aa8390: big portraits, first set, by portrait number 0-9
    (0x3880, 0x3b80), (0x3880, 0x3b84), (0x3880, 0x3b90), (0x3880, 0x3b94), (0x3880, 0x3ba0),
    (0x3880, 0x3b88), (0x3880, 0x3b8c), (0x3880, 0x3b98), (0x3880, 0x3b9c), (0x3880, 0x3ba8),
    # FUN_00aa83d0: big portraits, second set
    (0x3880, 0x3b80), (0x38c0, 0x3bc4), (0x38c0, 0x3bd0), (0x3880, 0x3b94), (0x3880, 0x3ba0),
    (0x38c0, 0x3bc8), (0x3880, 0x3b8c), (0x3880, 0x3b98), (0x3880, 0x3b9c), (0x3880, 0x3ba8),
    # FUN_00aa8410, 8430, 8450, 8470, 8490, 84b0, 84d0, 84f0, 8510, 8530, 8550, 8570
    (0x3800, 0x3b18), (0x3800, 0x3b08), (0x3800, 0x3b0c), (0x3800, 0x3b28), (0x3800, 0x3b1c),
    (0x3800, 0x3b2c), (0x3800, 0x3b3c), (0x3800, 0x3b38), (0x3800, 0x3b48), (0x3800, 0x3b4c),
    (0x3800, 0x3b58), (0x3800, 0x3bac),
)
_ALPHA = (0x44,) * 20 + (0, 0x44, 0x44, 0, 0x44, 0x44, 0x44, 0x44, 0x44, 0, 0x44, 0x44)


def tex0_table() -> bytes:
    """The 32 records as they stand in OV01.OVL (512 bytes): the build check."""
    return b"".join(struct.pack("<HHIQ", tbp, cbp, 0, a) for (tbp, cbp), a in zip(TEX0_RECORDS, _ALPHA))


# --- rectangle tables of OV01.OVL (int32, USA addresses) ----------------------------------

# 0xab6718 + 0x50 * kind: ten widths, then ten u (FUN_00aa7a60 / FUN_00aa7c50)
DIGIT_TABLES = (
    ((12, 8, 11, 11, 11, 10, 11, 10, 12, 11), (0, 12, 20, 31, 42, 53, 63, 74, 84, 96)),
    ((15, 9, 15, 15, 15, 15, 15, 15, 15, 15), (0, 15, 24, 39, 54, 69, 84, 99, 114, 128)),
    ((9, 7, 9, 9, 9, 8, 8, 8, 8, 9), (0, 9, 16, 25, 34, 43, 51, 59, 67, 75)),
    ((13, 10, 13, 13, 13, 13, 13, 13, 13, 13), (384, 397, 407, 420, 433, 446, 459, 472, 485, 498)),
)
# kind -> (v, height, CBP): FUN_00aa7a60 (kind 1 also FUN_00aa5050, under FUN_00aa8450)
DIGIT_KINDS = ((0, 0x17, 0x3b08), (0x17, 0x1b, 0x3b0c), (0x32, 0x0e, 0x3b08), (0x12, 0x12, 0x3b48))
# 0xab6608: {u, v, w, h}; records 0-4 FUN_00aa6d20, records 5-15 FUN_00aa7568 (its 0-10)
WORD_RECTS = ((370, 86, 57, 18), (414, 107, 52, 18), (256, 107, 70, 18), (329, 107, 44, 18), (375, 107, 37, 18),
              (146, 39, 64, 17), (146, 56, 74, 17), (146, 73, 64, 17), (290, 54, 93, 18), (256, 54, 127, 18),
              (256, 86, 112, 18), (429, 86, 80, 18), (383, 0, 93, 18), (256, 0, 128, 18), (256, 18, 128, 18),
              (256, 36, 128, 18))
# 0xab6548: {u, v} of eight 24x42 cells (FUN_00aa52d8)
MARK_CELLS = ((440, 130), (464, 130), (488, 130), (488, 172), (440, 172), (464, 172), (488, 172), (440, 214))
# 0xab6588: {id, u, v} of the command words, 82x17 each (FUN_00aa5390, drawn at 0xaa568c)
COMMAND_WORDS = ((11, 256, 130), (12, 256, 147), (13, 256, 164), (14, 256, 181), (15, 338, 181),
                 (16, 338, 130), (17, 338, 147), (18, 338, 164), (19, 338, 147))
# 0xab6858: {u, v} of ten 36x17 cells (FUN_00aa7d00)
STATE_CELLS = ((668, 138), (632, 138), (704, 121), (632, 121), (668, 121), (704, 104), (668, 104), (632, 104),
               (632, 155), (704, 138))


def data_tables() -> Dict[str, bytes]:
    """The tables above as OV01.OVL holds them (searched for, not addressed)."""
    return {
        "digits (0xab6718)": b"".join(struct.pack("<20i", *(w + u)) for w, u in DIGIT_TABLES),
        "words (0xab6608)": b"".join(struct.pack("<4i", *r) for r in WORD_RECTS),
        "marks (0xab6548)": b"".join(struct.pack("<2i", *r) for r in MARK_CELLS),
        "commands (0xab6588)": b"".join(struct.pack("<3i", *r) for r in COMMAND_WORDS),
        "states (0xab6858)": b"".join(struct.pack("<2i", *r) for r in STATE_CELLS),
    }


# --- the sprites: (TBP, u, v, w, h, CBP, where it is drawn, what it shows) ----------------

def _sprites() -> List[Tuple[int, int, int, int, int, int, str, str]]:
    s: List[Tuple[int, int, int, int, int, int, str, str]] = []

    def add(u, v, w, h, cbp, fn, shows, tbp=0x3800):
        s.append((tbp, u, v, w, h, cbp, fn, shows))

    # FUN_00aa7770: portraits. Big: 60x52, four a row, record = portrait number; the
    # second set (FUN_00aa83d0, when FUN_00aa7900 says so) differs for 1, 2 and 5.
    # Numbers 10-12 (FUN_00aa8200: the three generic kinds) index past the ten records
    # and land outside the portraits; they are not listed.
    for i in range(10):
        tbp, cbp = TEX0_RECORDS[i]
        add((i % 4) * 60, (i // 4) * 52, 60, 52, cbp, "FUN_00aa7770", f"portrait {i}", tbp)
    for i in (1, 2, 5):
        tbp, cbp = TEX0_RECORDS[10 + i]
        add((i % 4) * 60, (i // 4) * 52, 60, 52, cbp, "FUN_00aa7770", f"portrait {i}, second set", tbp)
    # small: 24x28, three a row from v = 84, numbers 0-12 (10-12: the generic G, B, M)
    for i in range(13):
        add((i % 3) * 24, (i // 3) * 28 + 0x54, 24, 28, 0x3b18, "FUN_00aa7770", f"small portrait {i}")
    # FUN_00aa7a60: digits, four sets
    for kind, ((widths, us), (v, h, cbp)) in enumerate(zip(DIGIT_TABLES, DIGIT_KINDS)):
        for d in range(10):
            add(us[d], v, widths[d], h, cbp, "FUN_00aa7a60", f"digit {d}, set {kind}")
    # FUN_00a89cb0 (FUN_00aa84b0)
    for u, name in ((0x48, "FRONT"), (0x76, "SELECT"), (0xa4, "BACK")):
        add(u, 0xba, 0x2e, 0x26, 0x3b2c, "FUN_00a89cb0", name)
    # FUN_00aa3330: the status panel
    add(0, 0x41, 0x91, 10, 0x3b38, "FUN_00aa3330", "CURRENT marker")
    add(200, 0x78, 56, 67, 0x3b38, "FUN_00aa3330, FUN_00aa5b60", "panel background")
    add(0x48, 0x8a, 0x58, 8, 0x3b1c, "FUN_00aa3330", "gauge frame")
    add(0x48, 0x78, 89, 9, 0x3b1c, "FUN_00aa3330", "gauge fill")
    add(0x48, 0x81, 89, 9, 0x3b1c, "FUN_00aa3330", "gauge fill")
    add(0xae, 0x81, 0x1a, 9, 0x3b1c, "FUN_00aa3330", "boost pip, lit")
    add(0xae, 0x78, 0x1a, 9, 0x3b1c, "FUN_00aa3330", "boost pip")
    add(0x48, 0x98, 0x4a, 5, 0x3b1c, "FUN_00aa3330", "bar frame")
    add(0x48, 0x93, 0x4a, 5, 0x3b1c, "FUN_00aa3330", "bar fill")
    add(0x6b, 0, 0x12, 0x10, 0x3b08, "FUN_00aa3330, FUN_00aa5840", "HP")
    add(0x7d, 0, 0x12, 0x10, 0x3b08, "FUN_00aa3330, FUN_00aa5840", "EP")
    add(100, 0x32, 0x10, 0xe, 0x3b08, "FUN_00aa3330", "label at 100,50")
    add(0x54, 0x32, 0x10, 0xe, 0x3b08, "FUN_00aa3330", "label at 84,50")
    # FUN_00aa3f90, FUN_00aa4148 (FUN_00aa84d0)
    add(0x92, 0, 0x6e, 0xe, 0x3b3c, "FUN_00aa3f90", "-SELECT-")
    add(0xe3, 0x4d, 0x1c, 0x2a, 0x3b3c, "FUN_00aa3f90", "portrait frame")
    add(0x92, 0xe, 0x6e, 0x18, 0x3b3c, "FUN_00aa4148", "BOOST")
    # FUN_00aa48b8 (FUN_00aa8490)
    add(0x48, 0xb0, 0x74, 10, 0x3b1c, "FUN_00aa48b8", "turn bar")
    add(0x48, 0x9d, 0x2e, 8, 0x3b1c, "FUN_00aa48b8", "PLAYER")
    add(0x78, 0x9d, 0x2e, 8, 0x3b1c, "FUN_00aa48b8", "ENEMY")
    add(0x48, 0xa7, 0x74, 10, 0x3b1c, "FUN_00aa48b8", "turn bar fill")
    # FUN_00aa4ca0, FUN_00aa52d8 and the function at 0xaa54f8 (FUN_00aa8530)
    add(0x1d0, 0xd6, 25, 0x14, 0x3b4c, "FUN_00aa4ca0", "cursor")
    for i, (u, v) in enumerate(MARK_CELLS):
        if (u, v) not in MARK_CELLS[:i]:
            add(u, v, 0x18, 0x2a, 0x3b4c, "FUN_00aa52d8", f"mark {i}")
    add(0x1e8, 0xd6, 0x10, 0xa, 0x3b4c, "0xaa54f8", "menu arrow")
    # the function at 0xaa54f8 and FUN_00aa5840 (FUN_00aa8550): the command menu
    add(0x100, 0xd6, 0x64, 8, 0x3b58, "0xaa54f8", "menu rule")
    for i, (ident, u, v) in enumerate(COMMAND_WORDS):
        if (u, v) not in [(a, b) for _, a, b in COMMAND_WORDS[:i]]:
            add(u, v, 0x52, 0x11, 0x3b58, "0xaa54f8", f"command word {ident}")
    add(0x100, 0xc6, 0x7b, 0xf, 0x3b58, "0xaa54f8, FUN_00aa5840", "menu highlight")
    # FUN_00aa5b60, FUN_00aa5f88, FUN_00aa60b8 (FUN_00aa84d0)
    add(0x92, 0x5c, 0x18, 0xc, 0x3b3c, "FUN_00aa5b60", "HP label")
    add(0x82, 0x32, 10, 0xe, 0x3b3c, "FUN_00aa5b60", "? mark")
    add(0x240, 0x9c, 0x18, 0xc, 0x3b3c, "FUN_00aa5b60", "SC")
    for u, name in ((0x240, "L"), (0x24f, "H"), (0x25e, "S")):
        add(u, 0xa9, 0xd, 0xc, 0x3b3c, "FUN_00aa5b60", name)
    add(0x92, 0x6a, 0x2e, 0xc, 0x3b3c, "FUN_00aa5b60", "ZONE")
    for u, name in ((0xae, "A"), (0xbe, "B"), (0xce, "C")):
        add(u, 0x5c, 0x10, 0xc, 0x3b3c, "FUN_00aa5f88", f"zone {name}")
    add(0xc2, 0x6a, 0x12, 0xc, 0x3b3c, "FUN_00aa5b60, FUN_00aa60b8", "IA")
    # FUN_00aa6258, 6680, 6b08, 6d20, 72a0, 7568 (FUN_00aa8510): the pop-up words
    add(256, 0x4a, 186, 10, 0x3b48, "FUN_00aa6258, 6680, 6d20, 72a0, 7568", "underline (drawn from its right end)")
    add(0x180, 0x24, 0x38, 0x12, 0x3b48, "FUN_00aa6680", "Zone")
    for u, name in ((0x1ba, "A"), (0x1d2, "B"), (0x1ea, "C")):
        add(u, 0x24, 22, 19, 0x3b48, "FUN_00aa6b08", f"Zone {name}")
    add(0x1d4, 0x6b, 0x25, 0x12, 0x3b48, "FUN_00aa6d20", "word at 468,107")
    add(0x1df, 0, 0x10, 0x11, 0x3b48, "FUN_00aa6d20, FUN_00aa7568", "x")
    add(0x180, 0x36, 0x80, 0x14, 0x3b48, "FUN_00aa72a0", "Intercept")
    for i, (u, v, w, h) in enumerate(WORD_RECTS):
        if i < 5:
            add(u, v, w, h, 0x3b48, "FUN_00aa6d20", f"word {i}")
        else:                                         # FUN_00aa7568: its first three under FUN_00aa84d0
            add(u, v, w, h, 0x3b3c if i - 5 < 3 else 0x3b48, "FUN_00aa7568", f"word {i - 5}")
    # FUN_00aa7c70 (FUN_00aa8470): 18x18 button cells at 72 + 18 a, 84 + 18 b
    for b in range(2):
        for a in range(4):
            add(0x48 + a * 0x12, 0x54 + b * 0x12, 0x12, 0x12, 0x3b28, "FUN_00aa7c70", f"button {a},{b}")
    # FUN_00aa7d00, FUN_00aa7ec8 (FUN_00aa8570): 36x17 cells
    for u, v in ((0x278, 0xac), (0x29c, 0xac), (0x29c, 0x9b), (0x2c0, 0x9b), (0x2c0, 0xac)):
        add(u, v, 0x24, 0x11, 0x3bac, "FUN_00aa7d00, FUN_00aa7ec8", f"state cell at {u},{v}")
    for u, v in STATE_CELLS:
        add(u, v, 0x24, 0x11, 0x3bac, "FUN_00aa7d00", f"state cell at {u},{v}")
    return s


SPRITES = tuple(_sprites())


# --- the sheet --------------------------------------------------------------------------

_PSMCT32_BLOCKS = ((0, 1, 4, 5, 16, 17, 20, 21), (2, 3, 6, 7, 18, 19, 22, 23),
                   (8, 9, 12, 13, 24, 25, 28, 29), (10, 11, 14, 15, 26, 27, 30, 31))
_BLOCK_XY = {blk: (c * 8, r * 8) for r, row in enumerate(_PSMCT32_BLOCKS) for c, blk in enumerate(row)}


def _swizzle_map() -> np.ndarray:
    """Byte offset in the 512x128 CT32 upload of every pixel of the 1024x256 PSMT8
    picture (the rule of xtx.decode_xtx, as an index array)."""
    y = np.arange(H, dtype=np.int64)[:, None]
    x = np.arange(W, dtype=np.int64)[None, :]
    tw = CW * 2
    block_row = (y & ~0xF) * tw
    swap = (((y + 2) >> 2) & 1) * 4
    col_row = ((((y & ~3) >> 1) + (y & 1)) & 7) * tw * 2
    return block_row + (x & ~0xF) * 2 + col_row + ((x + swap) & 7) * 4 + ((y >> 1) & 1) + ((x >> 2) & 2)


_MAP = _swizzle_map()


def cbp_xy(cbp: int) -> Tuple[int, int]:
    """A palette's tile in the upload: CT32 pixel coordinates."""
    rel = cbp - BASE_PAGE
    if not 0 <= rel < (CW // 64) * (CH // 32) * 32:
        raise StatSheetError(f"CBP {cbp:#x} is outside the sheet")
    page, blk = divmod(rel, 32)
    bx, by = _BLOCK_XY[blk]
    return (page % (CW // 64)) * 64 + bx, (page // (CW // 64)) * 32 + by


def sprite_xy(tbp: int, u: int, v: int, w: int, h: int) -> Tuple[np.ndarray, np.ndarray]:
    """Sheet coordinates (x, y arrays of shape h x w) of a rectangle given in the
    u/v of a TEX0 whose TBP is ``tbp``: GS pages of a 1024-wide PSMT8 buffer are
    128x64, eight a row, and TBP moves the origin by whole pages."""
    p0, rem = divmod(tbp - BASE_PAGE, 32)
    if rem:
        raise StatSheetError(f"TBP {tbp:#x} is not on a page")
    uu = np.arange(u, u + w)[None, :].repeat(h, 0)
    vv = np.arange(v, v + h)[:, None].repeat(w, 1)
    page = p0 + (vv // 64) * 8 + uu // 128
    x = (page % 8) * 128 + uu % 128
    y = (page // 8) * 64 + vv % 64
    if int(y.max()) >= H:
        raise StatSheetError(f"a rectangle at {u},{v} from TBP {tbp:#x} runs off the sheet")
    return x, y


class Sheet:
    """One ``stat.xtx``: its bytes, the index picture and the palettes."""

    def __init__(self, data: bytes):
        if data[:4] != b"XTX\x00" or len(data) < 0x24:
            raise StatSheetError("not an XTX file")
        _total, count, hdr = struct.unpack_from("<III", data, 4)
        if count != 1:
            raise StatSheetError(f"stat.xtx has one image; this file has {count}")
        w, bufw, h = struct.unpack_from("<HHH", data, hdr)
        gs_off, _size, addr = struct.unpack_from("<III", data, hdr + 8)
        if (w, bufw, h, gs_off) != (CW, 8, CH, 0) or addr + 32 + CW * CH * 4 > len(data):
            raise StatSheetError(f"not the battle HUD sheet: image {w}x{h}, buffer width {bufw} "
                                 f"(expected {CW}x{CH}, 8)")
        self.data = bytes(data)
        self.pix_off = addr + 32
        self.px = np.frombuffer(self.data, np.uint8, CW * CH * 4, self.pix_off)
        self.idx = self.px[_MAP]                                   # H x W palette indices
        self._pal: Dict[int, np.ndarray] = {}

    @property
    def retail(self) -> bool:
        return hashlib.sha1(self.data).hexdigest().startswith(RETAIL_SHA1)

    def palette(self, cbp: int) -> np.ndarray:
        """256 x RGBA (alpha as in a PNG: the GS value doubled, 0x80 = 255)."""
        if cbp not in self._pal:
            x, y = cbp_xy(cbp)
            tile = self.px.reshape(CH, CW, 4)[y:y + 16, x:x + 16].reshape(256, 4).astype(np.int32)
            tile[:, 3] = np.minimum(tile[:, 3] * 2, 255)
            pal = tile.copy()
            for g in range(8):                                     # CSM1 storage order -> index order
                a, b = g * 32 + 8, g * 32 + 16
                pal[a:a + 8], pal[b:b + 8] = tile[b:b + 8], tile[a:a + 8]
            self._pal[cbp] = pal.astype(np.uint8)
        return self._pal[cbp]

    def palette_pixels(self) -> np.ndarray:
        """H x W mask of the picture's pixels that are palette storage."""
        mask = np.zeros(CW * CH * 4, bool)
        m = mask.reshape(CH, CW, 4)
        for cbp in sorted({c for _, c in TEX0_RECORDS}):
            x, y = cbp_xy(cbp)
            m[y:y + 16, x:x + 16] = True
        return mask[_MAP]


def layout(sheet: Optional[Sheet] = None) -> Tuple[np.ndarray, List[str]]:
    """(owner, notes): ``owner`` is H x W, the index into SPRITES of the sprite that
    colours a pixel (the first that covers it), -1 for none. Notes list sprites
    that share pixels under different palettes, and any that touch a palette."""
    owner = np.full((H, W), -1, np.int32)
    notes: List[str] = []
    pal_mask = sheet.palette_pixels() if sheet is not None else None
    for n, (tbp, u, v, w, h, cbp, fn, shows) in enumerate(SPRITES):
        x, y = sprite_xy(tbp, u, v, w, h)
        if pal_mask is not None and pal_mask[y, x].any():
            notes.append(f"{shows} ({fn}) covers palette storage")
        prev = owner[y, x]
        clash = sorted({int(p) for p in np.unique(prev) if p >= 0 and SPRITES[int(p)][5] != cbp})
        for p in clash:
            k = int(((prev == p)).sum())
            notes.append(f"{shows} ({fn}, palette {cbp:#x}) shares {k} pixel(s) with {SPRITES[p][7]} "
                         f"({SPRITES[p][6]}, palette {SPRITES[p][5]:#x}); they keep the first one's palette")
        free = prev < 0
        owner[y[free], x[free]] = n
    return owner, notes


def render(sheet: Sheet, owner: Optional[np.ndarray] = None) -> np.ndarray:
    """H x W x 4 RGBA: every sprite through its palette; the rest transparent."""
    if owner is None:
        owner, _ = layout(sheet)
    out = np.zeros((H, W, 4), np.uint8)
    for cbp in sorted({s[5] for s in SPRITES}):
        ids = [n for n, s in enumerate(SPRITES) if s[5] == cbp]
        m = np.isin(owner, ids)
        out[m] = sheet.palette(cbp)[sheet.idx[m]]
    return out


def _nearest(pal: np.ndarray, want: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Palette index for each wanted RGBA (n x 4), and its distance (0 = exact).
    A fully transparent pixel matches any fully transparent entry."""
    p = pal.astype(np.int32)
    w = want.astype(np.int32)
    out = np.zeros(len(w), np.uint8)
    dist = np.zeros(len(w), np.int32)
    for i in range(0, len(w), 4096):
        c = w[i:i + 4096, None, :]
        vis = np.maximum(c[..., 3], p[None, :, 3]) / 255.0
        d = ((c[..., :3] - p[None, :, :3]) ** 2).sum(-1) * vis + 3 * (c[..., 3] - p[None, :, 3]) ** 2
        k = d.argmin(1)
        out[i:i + 4096] = k
        dist[i:i + 4096] = np.sqrt(d[np.arange(len(k)), k]).astype(np.int32)
    return out, dist


def repaint(sheet: Sheet, rgba: np.ndarray) -> Tuple[bytes, dict]:
    """The sheet with the pixels of ``rgba`` (H x W x 4, an edited export) that
    differ from the export written back, each as the nearest colour of its
    sprite's palette. -> (new file bytes, report). Refuses a picture that
    changes a pixel no sprite covers."""
    if rgba.shape != (H, W, 4):
        raise StatSheetError(f"the picture must be {W}x{H} RGBA, as exported (got {rgba.shape[1]}x{rgba.shape[0]})")
    owner, _ = layout(sheet)
    base = render(sheet, owner)
    changed = (rgba != base).any(-1)
    # a pixel made or left fully transparent counts as unchanged when it was transparent
    changed &= ~((rgba[..., 3] == 0) & (base[..., 3] == 0))
    stray = changed & (owner < 0)
    if stray.any():
        ys, xs = np.nonzero(stray)
        raise StatSheetError(f"{int(stray.sum())} changed pixel(s) lie outside every sprite (first at "
                             f"{int(xs[0])},{int(ys[0])}); those pixels are not drawn by anything read so far "
                             f"and are not written (see stat-unassigned.png)")
    idx = sheet.idx.copy()
    report = {"changed_pixels": int(changed.sum()), "sprites": []}
    for n in sorted({int(v) for v in np.unique(owner[changed])}):
        tbp, u, v, w, h, cbp, fn, shows = SPRITES[n]
        m = changed & (owner == n)
        new, dist = _nearest(sheet.palette(cbp), rgba[m])
        idx[m] = new
        report["sprites"].append({"shows": shows, "drawn_by": fn, "palette": f"{cbp:#x}",
                                  "pixels": int(m.sum()), "inexact": int((dist > 0).sum()),
                                  "worst_distance": int(dist.max()) if len(dist) else 0})
    px = np.array(sheet.px)
    px[_MAP] = idx
    out = bytearray(sheet.data)
    out[sheet.pix_off:sheet.pix_off + len(px)] = px.tobytes()
    return bytes(out), report


# --- builds -----------------------------------------------------------------------------

def check_overlay(ovl: bytes) -> List[str]:
    """Problems that make this OV01.OVL not the one the table was read from
    (empty = the TEX0 records and every rectangle table are in it)."""
    bad = []
    if tex0_table() not in ovl:
        bad.append("the 32 TEX0 records")
    for name, blob in data_tables().items():
        if blob not in ovl:
            bad.append(f"the table of {name}")
    return bad


def read_disc(iso_path) -> Sheet:
    """The sheet of a disc, after checking the build draws it as the table says."""
    import region
    from iso9660 import IsoImage
    from repack import read_entry

    iso = IsoImage(iso_path)
    try:
        prof = region.require_known(iso, "statsheet")
        if prof.name == "demo":
            raise StatSheetError("the demo disc has its own stat.xtx and its own drawing code; "
                                 "its rectangles have not been read")
        if "OV01.OVL" not in iso.files:
            raise StatSheetError("no OV01.OVL on this image")
        bad = check_overlay(bytes(iso.read_file("OV01.OVL")))
    finally:
        iso.close()
    if bad:
        raise StatSheetError("this disc's OV01.OVL does not hold " + ", ".join(bad) +
                             "; the sprite table was read from the retail overlay and may not fit")
    return Sheet(read_entry(iso_path, 0, SHEET))


# --- commands ---------------------------------------------------------------------------

def _write_png(path: Path, rgba: np.ndarray) -> None:
    from xtx import write_png
    write_png(path, rgba.shape[1], rgba.shape[0], rgba.tobytes())


def describe(sheet: Sheet) -> dict:
    owner, notes = layout(sheet)
    return {
        "sheet": SHEET, "size": [W, H], "retail": sheet.retail,
        "covered_pixels": int((owner >= 0).sum()),
        "palettes": {f"{cbp:#x}": list(cbp_xy(cbp)) for cbp in sorted({s[5] for s in SPRITES})},
        "sprites": [{"shows": shows, "drawn_by": fn, "tbp": f"{tbp:#x}", "u": u, "v": v, "w": w, "h": h,
                     "x": int(sprite_xy(tbp, u, v, 1, 1)[0][0, 0]), "y": int(sprite_xy(tbp, u, v, 1, 1)[1][0, 0]),
                     "palette": f"{cbp:#x}"}
                    for tbp, u, v, w, h, cbp, fn, shows in SPRITES],
        "notes": notes,
    }


def export(sheet: Sheet, out_dir) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    owner, _ = layout(sheet)
    _write_png(out / "stat.png", render(sheet, owner))
    grey = np.zeros((H, W, 4), np.uint8)
    free = (owner < 0) & ~sheet.palette_pixels()
    grey[free] = np.stack([sheet.idx[free]] * 3 + [np.full(int(free.sum()), 255, np.uint8)], -1)
    _write_png(out / "stat-unassigned.png", grey)
    info = describe(sheet)
    info["unassigned_nonzero_pixels"] = int((free & (sheet.idx != 0)).sum())
    (out / "statsheet.json").write_text(json.dumps(info, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return info


def cmd_export(iso: Optional[str], xtx_file: Optional[str], out_dir: str) -> int:
    try:
        sheet = read_disc(iso) if iso else Sheet(Path(xtx_file).read_bytes())
        info = export(sheet, out_dir)
    except (StatSheetError, ValueError, OSError) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    if not iso:
        print("note: read from a file, so the disc's OV01.OVL was not checked against the sprite table")
    if not sheet.retail:
        print("note: this sheet is not the retail one (already edited); exported as it is")
    print(f"{len(SPRITES)} sprites, {info['covered_pixels']} of {W * H} pixels, "
          f"{len(info['palettes'])} palettes -> {Path(out_dir) / 'stat.png'}")
    print(f"{info['unassigned_nonzero_pixels']} drawn-looking pixel(s) belong to no sprite read so far "
          f"(stat-unassigned.png); they cannot be edited")
    for n in info["notes"]:
        print("note:", n)
    return 0


def cmd_import(iso: Optional[str], xtx_file: Optional[str], png: str, out_dir: str) -> int:
    from pngread import PngError, read_png
    try:
        sheet = read_disc(iso) if iso else Sheet(Path(xtx_file).read_bytes())
        w, h, raw = read_png(Path(png).read_bytes())
        if (w, h) != (W, H):
            raise StatSheetError(f"{png} is {w}x{h}; the export is {W}x{H}")
        new, report = repaint(sheet, np.frombuffer(raw, np.uint8).reshape(H, W, 4))
    except (StatSheetError, PngError, ValueError, OSError) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "stat.xtx").write_bytes(new)
    report["sha1"] = hashlib.sha1(new).hexdigest()
    report["identical_to_input"] = new == sheet.data
    (out / "statsheet-out.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if report["identical_to_input"]:
        print(f"no pixel differs from the export: {out / 'stat.xtx'} is the sheet as it was")
    for s in report["sprites"]:
        tail = (f", {s['inexact']} took the nearest palette colour (worst distance {s['worst_distance']})"
                if s["inexact"] else "")
        print(f"  {s['shows']} ({s['drawn_by']}, palette {s['palette']}): {s['pixels']} pixel(s){tail}")
    print(f"{report['changed_pixels']} pixel(s) written -> {out / 'stat.xtx'}")
    print(f'put it on each disc:  python cli.py patch --iso DISC.iso --out NEW.iso '
          f'--set "chain0:{SHEET}={out / "stat.xtx"}"')
    return 0


# --- self-test --------------------------------------------------------------------------

def synthetic_sheet(seed: int = 7) -> bytes:
    """A stat.xtx-shaped file: random indices, and a distinct palette in every tile
    the table names (entry i of palette k: a colour that encodes k and i)."""
    rng = np.random.RandomState(seed)
    idx = rng.randint(0, 256, (H, W)).astype(np.uint8)
    px = np.zeros(CW * CH * 4, np.uint8)
    px[_MAP] = idx
    canvas = px.reshape(CH, CW, 4)
    for k, cbp in enumerate(sorted({c for _, c in TEX0_RECORDS})):
        x, y = cbp_xy(cbp)
        logical = np.zeros((256, 4), np.uint8)
        logical[:, 0] = np.arange(256)
        logical[:, 1] = (np.arange(256) * 7 + k * 9) % 256
        logical[:, 2] = k * 10
        logical[:, 3] = 0x80
        logical[0, 3] = 0                                         # entry 0 transparent
        stored = logical.copy()
        for g in range(8):
            a, b = g * 32 + 8, g * 32 + 16
            stored[a:a + 8], stored[b:b + 8] = logical[b:b + 8], logical[a:a + 8]
        canvas[y:y + 16, x:x + 16] = stored.reshape(16, 16, 4)
    head = bytearray(0x50)
    head[0:4] = b"XTX\x00"
    struct.pack_into("<III", head, 4, 0x50 + len(px), 1, 0x10)
    struct.pack_into("<HHHH", head, 0x10, CW, 8, CH, 0)
    struct.pack_into("<III", head, 0x18, 0, len(px), 0x10 + 20 - 32 + 0x2c)   # addr: pixels at 0x50
    return bytes(head) + px.tobytes()


def self_test() -> int:
    ok = True

    def check(cond, msg):
        nonlocal ok
        print(("ok    " if cond else "FAIL  ") + msg)
        ok &= bool(cond)

    flat = _MAP.reshape(-1)
    check(len(np.unique(flat)) == W * H and flat.min() == 0 and flat.max() == CW * CH * 4 - 1,
          "the swizzle map is one-to-one between the 1024x256 picture and the 512x128 upload")
    import xtx
    data = synthetic_sheet()
    sheet = Sheet(data)
    ref = xtx.decode_xtx(data)
    canvas, clen, _ = xtx._compose_ct32(data)
    same = ref is not None and ref[0] == W and ref[1] == H
    probe = [(0, 0), (5, 3), (17, 9), (130, 70), (1023, 255), (700, 190)]
    tw = clen * 2
    for x, y in probe:                                 # the loop of xtx.decode_xtx, pixel by pixel
        o = ((y & ~0xF) * tw + (x & ~0xF) * 2 + ((((y & ~3) >> 1) + (y & 1)) & 7) * tw * 2
             + ((x + (((y + 2) >> 2) & 1) * 4) & 7) * 4 + ((y >> 1) & 1) + ((x >> 2) & 2))
        same &= canvas[o] == sheet.idx[y, x]
    check(same, "the index picture equals xtx.py's reading of the same file")
    check(cbp_xy(0x3b80) == (256, 96) and cbp_xy(0x3b08) == (0, 112) and cbp_xy(0x3bd0) == (416, 96),
          "CBP -> palette tile: 0x3b80 at 256,96; 0x3b08 at 0,112; 0x3bd0 at 416,96")
    k = sorted({c for _, c in TEX0_RECORDS}).index(0x3b18)
    pal = sheet.palette(0x3b18)
    check(pal[0].tolist() == [0, (k * 9) % 256, k * 10, 0] and pal[9].tolist() == [9, (63 + k * 9) % 256, k * 10, 255]
          and pal[17].tolist() == [17, (119 + k * 9) % 256, k * 10, 255],
          "a palette is read in CSM1 order, alpha 0x80 as 255")
    x, y = sprite_xy(0x3880, 60, 0, 2, 1)
    x2, y2 = sprite_xy(0x38c0, 60, 52, 1, 1)
    x3, y3 = sprite_xy(0x3880, 500, 10, 30, 1)
    check((x[0, 0], y[0, 0]) == (572, 0) and (x2[0, 0], y2[0, 0]) == (828, 52)
          and (x3[0, 11], y3[0, 11]) == (1023, 10) and (x3[0, 12], y3[0, 12]) == (0, 74),
          "u/v from TBP 0x3880 and 0x38c0 start at x 512 and 768 and run on into the next page row")
    owner, notes = layout(sheet)
    check(len(tex0_table()) == 512 and len(SPRITES) > 150 and not [n for n in notes if "palette storage" in n],
          f"{len(SPRITES)} sprites from 32 TEX0 records; none covers palette storage")
    check((owner >= 0).sum() > 100000, f"{int((owner >= 0).sum())} pixels belong to a sprite")
    base = render(sheet, owner)
    new, rep = repaint(sheet, base)
    check(new == data and rep["changed_pixels"] == 0, "an unchanged export imports to the same bytes")
    n = next(i for i, s in enumerate(SPRITES) if s[7] == "BOOST")
    tbp, u, v, w, h, cbp, _fn, _ = SPRITES[n]
    xs, ys = sprite_xy(tbp, u, v, w, h)
    edit = base.copy()
    p = sheet.palette(cbp)
    edit[ys[2, 3], xs[2, 3]] = p[200]                       # an exact palette colour
    edit[ys[4, 5], xs[4, 5]] = [p[77][0], p[77][1], min(255, int(p[77][2]) + 2), 255]   # nearly one
    edit[ys[6, 7], xs[6, 7]] = [1, 2, 3, 0]                 # transparent
    new2, rep2 = repaint(sheet, edit)
    s2 = Sheet(new2)
    diff = np.nonzero(np.frombuffer(new2, np.uint8) != np.frombuffer(data, np.uint8))[0]
    check(s2.idx[ys[2, 3], xs[2, 3]] == 200 and s2.idx[ys[4, 5], xs[4, 5]] == 77 and s2.idx[ys[6, 7], xs[6, 7]] == 0
          and len(diff) <= 3 and rep2["sprites"][0]["shows"] == "BOOST" and rep2["sprites"][0]["inexact"] >= 1,
          "edited pixels take the nearest colour of their sprite's palette; no other byte of the file changes")
    back = render(s2)
    check((back[ys[2, 3], xs[2, 3]] == p[200]).all() and repaint(s2, back)[0] == new2,
          "the edited sheet exports what was painted and round-trips")
    stray = base.copy()
    fy, fx = np.nonzero((owner < 0) & ~sheet.palette_pixels())
    stray[fy[0], fx[0]] = [255, 0, 0, 255]
    try:
        repaint(sheet, stray)
        refused = False
    except StatSheetError:
        refused = True
    check(refused, "a change outside every sprite is refused")
    ovl = b"\x00" * 64 + tex0_table() + b"".join(data_tables().values())
    check(not check_overlay(ovl) and "the 32 TEX0 records" in check_overlay(ovl.replace(tex0_table(), b"")),
          "the build check finds the TEX0 records and the rectangle tables in an overlay, and misses them when absent")
    try:
        Sheet(data[:0x10] + struct.pack("<HHHH", 256, 4, 256, 0) + data[0x18:])
        refused = False
    except StatSheetError:
        refused = True
    check(refused, "a file that is not the 512x128 HUD sheet is refused")
    print("self-test", "passed" if ok else "FAILED")
    return 0 if ok else 1


def main(argv: Optional[Sequence[str]] = None) -> int:
    import argparse
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ["--self-test"]:
        return self_test()
    ap = argparse.ArgumentParser(description="the battle HUD sheet stat.xtx: export, repaint, write back")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("export")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--iso")
    g.add_argument("--xtx")
    p.add_argument("--out", required=True)
    p = sub.add_parser("import")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--iso")
    g.add_argument("--xtx")
    p.add_argument("--png", required=True)
    p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "export":
        return cmd_export(a.iso, a.xtx, a.out)
    return cmd_import(a.iso, a.xtx, a.png, a.out)


if __name__ == "__main__":
    sys.exit(main())
