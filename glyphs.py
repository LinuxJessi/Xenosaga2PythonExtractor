"""glyphs.py — put a new script's glyphs into Episode II's USA fonts (font0.us, font1.us).

Borrowed from Xenosaga1PythonExtractor/glyphs.py (2026-10-14). The glyph
bitmaps, ``Glyph``, the ``GlyphSet`` idea and its JSON file, the PNG sheet
input (``from_png``) and ``TTFRenderer`` (fontTools outlines, uharfbuzz
shaping, the kit's own scanline rasteriser, four grey levels) are that
module's, ported unchanged in method. The ADDRESSING is rewritten: Episode I
put glyphs into a 256-slot proportional block and 2,992 kanji cells, and
neither exists in the Episode II USA build. Never use Episode I cell numbers
here.

What the USA build can draw (``font.py`` has the code addresses; read from
SLUS_208.92, sha256 1f978e64..., and measured on the USA discs):

* ``font.us_two_byte`` (``FUN_00194dd0``) is the only reading of high bytes.
  A pair is lead A4, A6 or AD with any non-zero trail, A1 with BD DA DB DF F9
  FA FB, or A2 with A2 A3 A4 F6. Every other byte from 0x80 up is ONE
  character, cell = byte + 0x80 (``font.xs2_cell`` with lead A9).
* With ``$prop1;`` a cell below 384 is drawn from its proportional image at
  cell + 576 (``font.PROP_CELL_SHIFT``) and advances right - left + 3 by its
  metric pair (``font + 0x78040 + 2 * cell``); a pair whose left is 0 has no
  width of its own. A cell from 384 up is drawn as it is and advances 19.
  The UI format strings the code builds all set ``$han1;$prop1;``.
* The engine has one font buffer: ``font1.us`` is loaded at init
  (``FUN_00198ff0``) and draws field dialogue, menus and battle; ``font0.us``
  is swapped in while a movie plays (``FUN_001e7d08``) and between cfe.init
  and cfe.destroy (real-time cutscenes). Cells 0-1023 and all 384 pairs are
  byte-identical in the two retail files, so every glyph goes into both.

So the room is three TIERS of codes, all computed here from an
``font.Addressing`` (``Tiers``), never from a table typed in:

    tier    code                    cell                 drawn
    single  one byte 80-FF except   byte + 0x80          proportional
            the pair leads A1 A2      (256-383)
            A4 A6 AD
    pair    A4 tt, tt A6..E0        tt + 0x1F (197-255)  proportional
    fixed   AD tt, tt 80..C0        tt + 0x17F (511-575) 20 px cell, advance 19

A4 trails E1-FF reach the same cells as the single bytes 80-9E: cells are
allocated, and a cell is written with its cheapest code. AD trails above C0
would land on cells 576 and up, which are the proportional images of cells
0-383, and trails below 0x80 would put ASCII-range bytes such as ``[`` ``$``
``\\`` ``%`` into strings that bytewise parsers scan: both are left out by
design (not tried in the game).

Reserved (never allocated): the cells of the executable's ASCII table, the
font's JIS rows 1-3 (retail symbols, digits and letters, A1xx-A3xx), the
retail symbols A4A1-A4A5, the A6 Greek pairs, the fallback cell 0x7F, and
(``retail_reserve``) every cell that the visible retail text of the disc
reaches. On the USA discs that last scan reserves only the lone byte 0xFC
(the ``A1 FC`` marker that ends 190 tutorial lines), which leaves 122 single,
59 pair and 65 fixed codes (measured 2026-11-20; ``Tiers`` recomputes them).

Allocation (``GlyphSet.allocate``): keys most constrained first, then by
frequency. A glyph used in size-limited text (battle names, executable
strings, subtitle lines) takes a single-byte code first; a glyph that would
be the first byte of a battle section's first string may only take a single
byte A1-FE or a pair (``smallfiles.batdat_raw_strings`` finds a text section
by that byte); every other glyph follows ``prefer``. Ink wider than 18 px can
only go to the fixed tier (19 px with one tight side, 20 with two).

Room for large alphabets (``UNLOCKS``, 2026-11-28). The 246 cells above hold an
alphabet or a syllabary, not Korean, Chinese or Japanese. The USA font files
still carry the Japanese kanji cells (1024-3988), and two patches of the
executable (font.py ``UNLOCK_SITES``; ``apply_patches`` checks every retail word
first) make them reachable: ``Tiers`` of an ``Addressing.unlocked(mode)`` then
has a fourth tier,

    kanji   B0A1..BAF4 (unlock "kanji")    cells 1024-2047   20 px cell, advance 19
            B0A1..CFFE (unlock "kanji2")   cells 1024-4031

and no single tier: under an unlock every glyph has a two-byte code (the cells
of the lone bytes are reached through A4 E1-FF and A5 A1-FE), because the
menu's message line reads every byte from 0x80 up together with the byte after
it. Capacity on USA Disc 1 (``capacity``): 246 as the executable is, 1,271 with
"kanji", 3,255 with "kanji2". ``allocate(mono=True)`` is for full-width scripts
(Chinese characters, kana, Hangul): every glyph is centred in a 19 px cell and
advances 19 whatever tier it lands in, as the Japanese build draws its kana and
kanji, so a line looks the same however many letters a project has.

Tight sides (``--tight``): the print function draws a proportional image from
column left - 1 to right + 1, so a glyph whose ink sits at left..right has a
blank column each side and two joined letters show a 2 px gap. A slot with
``"tight": "l"``, ``"r"`` or ``"lr"`` has its ink on the drawn edge on those
sides; ``langpack`` gives a side only where the font itself joins the two
glyphs, so letters that never join keep their gap.

Applying (``GlyphSet.apply``): a proportional glyph's ink goes into the image
at cell + 576 at columns left..right, its metric pair is set, and a centred
copy goes into the cell itself (what ``$prop0;`` text draws); a fixed glyph
is centred in its cell. No other cell or pair is touched. ``verify`` reads
every code back through ``Addressing.glyph`` and ``Measurer``.

``glyphset.json``::

    {"format": 1, "build": "us", "exe_sha256": "...", "source": "...",
     "addressing": {"ascii": [96 codes], "sys_widths": [96 widths]},
     "reserved": [cells],
     "slots": {key: {"tier": "pair", "cell": 228, "bytes": "A4C5", "left": 3, "right": 12,
                     "tight": "l"}},          (tight: optional, "l" / "r" / "lr")
     "bitmaps": {key: [24 strings of 20 digits 0-3]},
     "advances": {key: px}}

Keys are Episode I's: ``u:<text>`` for text drawn as one unit, ``g:<font>:<gid>``
for one glyph id, ``c:<font>:<gid>@dx,dy;...`` for a cluster drawn as one cell.

    python glyphs.py --self-test
"""
from __future__ import annotations

import json
import math
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, List, NamedTuple, Optional, Sequence, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import font as fontmod                                          # noqa: E402
from font import CELL_H, CELL_W, FIXED_ADVANCE, Font, PROP_CELL_SHIFT   # noqa: E402

SINGLE, PAIR, FIXED = "single", "pair", "fixed"
KANJI = "kanji"                 # the kanji rows B0A1-CFFE: only under an executable unlock (font.UNLOCK_SITES)
TIERS = (SINGLE, PAIR, FIXED)   # the retail executable's tiers
ALL_TIERS = TIERS + (KANJI,)
WIDE_TIERS = (FIXED, KANJI)     # drawn as the cell itself, advance 19
PAIR_LEAD, FIXED_LEAD = 0xA4, 0xAD
MONO_LEFT, MONO_RIGHT = 1, 17   # a full-width glyph in a proportional cell: drawn columns 0-18, advance 19
MAX_RIGHT = 18                  # the image is drawn from left - 1 to right + 1; keep right + 1 inside the cell
MAX_PROP_INK = MAX_RIGHT        # ink columns 1..18
PREFER = {SINGLE: (SINGLE, PAIR, FIXED), PAIR: (PAIR, SINGLE, FIXED), FIXED: (FIXED, PAIR, SINGLE)}
FORMAT = 1


class GlyphError(ValueError):
    pass


def tight_sides(spec) -> Tuple[int, int]:
    """(left, right) of a tight setting, each 0 or 1. A slot stores ``"l"``, ``"r"``
    or ``"lr"``: the sides where the glyph joins its neighbour, so its ink runs to
    the drawn edge there. ``True`` (glyphsets made before 2026-11-27) is both sides.
    A (left, right) pair passes through."""
    if spec is True:
        return 1, 1
    if not spec:
        return 0, 0
    if isinstance(spec, tuple):
        return int(bool(spec[0])), int(bool(spec[1]))
    return int("l" in spec), int("r" in spec)


def sides_text(lt: int, rt: int) -> str:
    return ("l" if lt else "") + ("r" if rt else "")


def prop_ink_limit(sides: Tuple[int, int] = (0, 0)) -> int:
    """The widest ink a proportional cell holds: 18 columns, one more for each tight side."""
    return MAX_PROP_INK + sides[0] + sides[1]


def battle_first_ok(code: bytes) -> bool:
    """May ``code`` be the first bytes of a battle section's first string?
    ``smallfiles.batdat_raw_strings`` takes a section as text only when that byte
    is 0x20-0x7E or 0xA1-0xFE."""
    return 0x20 <= code[0] < 0x7F or 0xA1 <= code[0] <= 0xFE


# --- executable unlocks: room for large alphabets ---------------------------------
#
# The patches themselves (what they change and why) are in font.py (UNLOCK_SITES).
# "kanji" opens the pair gate: 1,024 more cells (B0A1-BAF4 = cells 1024-2047).
# "kanji2" also uploads and draws the font's second texture block: 3,008 more
# (B0A1-CFFE = cells 1024-4031). ``txtarget.scan_fitting`` asks for them only when
# a project's letters do not fit the retail executable's cells.

UNLOCK_MODES = fontmod.UNLOCK_MODES


class Patch(NamedTuple):
    va: int
    old: bytes
    new: bytes
    what: str


UNLOCKS: Dict[str, Tuple[Patch, ...]] = {}
for _part, _va, _old, _new, _what in fontmod.UNLOCK_SITES:
    UNLOCKS[_part] = UNLOCKS.get(_part, ()) + (Patch(_va, _old, _new, _what),)


def unlock_patches(mode: str) -> List[Patch]:
    if mode not in UNLOCK_MODES:
        raise GlyphError(f"unknown unlock {mode!r}; one of {', '.join(UNLOCK_MODES)}")
    return [p for part in UNLOCK_MODES[mode] for p in UNLOCKS[part]]


def apply_patches(exe: bytes, patches: Sequence[Patch]) -> Tuple[bytes, List[str]]:
    """``exe`` with every patch applied. Each site must hold its retail bytes (or
    already its new bytes: reported, not rewritten); anything else refuses the
    whole set before a byte is changed."""
    import region
    out = bytearray(exe)
    report, todo = [], []
    for p in patches:
        try:
            cur = region.read_va(exe, p.va, len(p.old))
        except region.ElfError as e:
            raise GlyphError(f"{p.va:#x} ({p.what}): {e}: not the executable this patch was made for")
        if cur == p.new:
            report.append(f"{p.va:#x} already patched ({p.what})")
        elif cur == p.old:
            todo.append(p)
        else:
            bad = next(i for i in range(0, len(cur), 4) if cur[i:i + 4] != p.old[i:i + 4])
            raise GlyphError(f"{p.va + bad:#x}: expected {p.old[bad:bad + 4].hex()} ({p.what}), found "
                             f"{cur[bad:bad + 4].hex()}: not the executable this patch was made for")
    for p in todo:
        o = region.va_to_offset(exe, p.va, len(p.new))
        out[o:o + len(p.new)] = p.new
        report.append(f"{p.va:#x} {len(p.new) // 4} words ({p.what})")
    return bytes(out), report


def unlocked_addressing(adr: "fontmod.Addressing", mode: str) -> "fontmod.Addressing":
    """The addressing the USA executable has after ``mode`` (no executable needed)."""
    try:
        return adr.unlocked(mode)
    except fontmod.FontError as e:
        raise GlyphError(str(e))


def applied_unlock(exe: bytes) -> str:
    """Which unlock an executable carries: "none", "kanji" or "kanji2"."""
    try:
        return fontmod.unlock_of(exe)
    except fontmod.FontError as e:
        raise GlyphError(str(e))


def unlock_exe(iso_path, mode: str) -> Tuple[str, bytes, List[str]]:
    """(name, patched bytes, report) of the boot executable of a USA image after
    ``mode``. Reads only; ``repack.patch_fs_file`` writes the bytes into a COPY."""
    import region
    from iso9660 import IsoImage
    iso = IsoImage(str(iso_path))
    try:
        prof = region.require_known(iso, "the large-alphabet patch")
        if prof.name != "us":
            raise GlyphError(f"{iso_path}: the {prof.name} executable needs no unlock (its gate reads every pair)")
        name, exe = region.executable(iso)
    except (region.UnknownBuild, region.ElfError) as e:
        raise GlyphError(str(e))
    finally:
        iso.close()
    new, report = apply_patches(exe, unlock_patches(mode))
    return name, new, report


def capacity(adr: "fontmod.Addressing", reserved: Optional[Dict[int, str]] = None) -> Dict[str, int]:
    """{unlock mode: cells a new glyph can take} for a retail USA addressing and reserve."""
    base = adr.unlocked("none")
    return {mode: sum(len(Tiers(base.unlocked(mode), reserved).cells(t)) for t in ALL_TIERS)
            for mode in UNLOCK_MODES}


_CONFLICTS: Dict[tuple, Tuple[int, List[str]]] = {}


def unlock_conflicts(iso_path: str, adr: "fontmod.Addressing", limit: int = 8) -> Tuple[int, List[str]]:
    """(count, examples) of the visible retail strings of a disc that the unlocked
    gate reads differently from the retail one: a lone byte A5 or B0-CF standing
    in front of a byte A1-FE (the same strings ``retail_reserve`` reads). Such a
    line would draw a kanji-row cell where it drew two Latin-1 letters. USA Disc 1
    has none (measured 2026-11-28)."""
    import sbl
    import smallfiles
    from iso9660 import IsoImage
    from textpack import _objects, txd_parse

    retail = adr.unlocked("none")
    try:
        stt = os.stat(iso_path)
        key = (os.path.abspath(str(iso_path)), stt.st_size, stt.st_mtime_ns, limit)
    except OSError:
        key = None
    if key in _CONFLICTS:
        return _CONFLICTS[key][0], list(_CONFLICTS[key][1])
    n, examples = 0, []
    iso = IsoImage(iso_path)
    try:
        for chain, e, kind, stored, data, alloc, sizes in _objects(iso):
            try:
                if kind.name == "bank":
                    strs = sbl.parse(data)
                elif kind.name == "menu":
                    strs = txd_parse(data)[0]
                elif kind.name == "battle":
                    strs = [r[2] for r in smallfiles.batdat_raw_strings(data)]
                elif kind.name == "subtitle":
                    strs = [ln for ln in data.split(b"\n") if not ln.startswith(b";")]
                else:
                    continue
            except Exception:                          # an object the kit cannot read is not text
                continue
            for s in strs:
                s = bytes(s)
                if not visible_retail(s) or not gate_changes(retail, s):
                    continue
                n += 1
                if len(examples) < limit:
                    examples.append(f"{kind.name} {e.path}: {s[:40]!r}")
    finally:
        iso.close()
    if key:
        _CONFLICTS[key] = (n, list(examples))
    return n, examples


def gate_changes(retail: "fontmod.Addressing", s: bytes) -> bool:
    """Does the unlocked gate read ``s`` differently from the retail gate?"""
    i, n = 0, len(s)
    while i < n:
        b = s[i]
        if b < 0x80:
            i += 1
            continue
        nxt = s[i + 1] if i + 1 < n else 0
        if retail.two_byte(b, nxt):
            i += 2
            continue
        if fontmod.us_two_byte(b, nxt, True):
            return True
        i += 1
    return False


# --- tiers --------------------------------------------------------------------

def base_reserved(adr: "fontmod.Addressing") -> Dict[int, str]:
    """Cells never given out whatever the disc's text: cell -> reason."""
    out: Dict[int, str] = {}

    def put(cell, why):
        out.setdefault(cell, why)

    for b, code in enumerate(adr.ascii, 0x20):
        put(adr.cell(code >> 8, code & 0xFF), f"ASCII {chr(b)!r} through the executable's $han table")
    for lead, row in ((0xA1, 1), (0xA2, 2), (0xA3, 3)):
        for t in range(0xA1, 0xFF):
            c = adr.cell(lead, t)
            if c != fontmod.FALLBACK_CELL:
                put(c, f"the font's JIS row {row} (retail symbols, digits and letters)")
    for t in range(0xA1, 0xA6):
        put(adr.cell(0xA4, t), f"retail symbol A4{t:02X}")
    import textcodec
    for piece in textcodec.UsCodec.PAIRS:
        if piece[0] == 0xA6:
            put(adr.cell(0xA6, piece[1]), f"Greek {piece.decode('euc_jis_2004')} (A6{piece[1]:02X})")
    put(fontmod.FALLBACK_CELL, "the fallback cell")
    return out


class Tiers:
    """The codes the USA print function can reach for new glyphs, per cell."""

    def __init__(self, adr: "fontmod.Addressing", reserved: Optional[Dict[int, str]] = None):
        if not adr.latin1:
            raise GlyphError(f"the {adr.region} build reads every byte from 0xA0 up as a lead byte; glyph "
                             f"allocation is written for the USA build only")
        self.adr = adr
        self.leads = sorted(b for b in range(0x80, 0x100) if any(adr.two_byte(b, t) for t in range(1, 0x100)))
        self.base = base_reserved(adr)
        self.reserved: Dict[int, str] = dict(self.base)
        if reserved:
            for c, why in reserved.items():
                self.reserved.setdefault(c, why)
        self.unlock = getattr(adr, "unlock", "none")
        self.tiers = ALL_TIERS if self.unlock != "none" else TIERS
        codes: Dict[int, List[bytes]] = {}
        images = range(PROP_CELL_SHIFT, PROP_CELL_SHIFT + adr.prop_cells)
        # Unlocked: no lone bytes. The menu's message line (FUN_00227f38 copies it, FUN_00227aa8
        # draws it a character at a time) takes EVERY byte from 0x80 up together with the byte
        # after it, as the Japanese build does; the USA developers gave it no gate. A lone-byte
        # glyph in front of a two-byte code splits that code there (seen in PCSX2, 2026-11-28:
        # 8F C6C3 drew as 8F, C6, C3). With two bytes for every glyph the pairs stay in step:
        # the lone bytes' cells are reached through A4 E1-FF (cells 256-286) and A5 (288-381).
        for b in range(0x80, 0x100) if self.unlock == "none" else ():      # single bytes
            if b in self.leads:
                continue
            g = adr.glyph(bytes((b, 0x20)), 0, han=True)
            if g.length == 1 and g.cell is not None and adr.metric_slot(g.cell) is not None:
                codes.setdefault(g.cell, []).append(bytes((b,)))
        # unlocked: A5 pairs give the Latin-1 cells whose own byte became a lead a two-byte code
        prop_leads = (PAIR_LEAD,) if self.unlock == "none" else (PAIR_LEAD, fontmod.LATIN1_ALT_LEAD)
        for t in range(0x80, 0x100):                      # A4 pairs (proportional) and AD pairs (fixed)
            for lead in prop_leads + (FIXED_LEAD,):
                code = bytes((lead, t))
                g = adr.glyph(code + b"\x00", 0, han=True)
                if g.length != 2 or g.cell is None or not adr.reachable(g.cell):
                    continue
                prop = adr.metric_slot(g.cell) is not None
                if lead in prop_leads and prop or lead == FIXED_LEAD and not prop and g.cell not in images:
                    codes.setdefault(g.cell, []).append(code)
        if self.unlock != "none":                         # the kanji rows: one EUC code a cell
            for lead in range(0xB0, 0xD0):
                for t in range(0xA1, 0xFF):
                    code = bytes((lead, t))
                    g = adr.glyph(code + b"\x00", 0, han=True)
                    if g.length == 2 and g.cell is not None and adr.reachable(g.cell) \
                            and fontmod.KANJI_FIRST <= g.cell < fontmod.KANJI_END:
                        codes.setdefault(g.cell, []).append(code)
        self.all_codes = {c: sorted(v, key=len) for c, v in codes.items()}

    def code(self, cell: int) -> bytes:
        return self.all_codes[cell][0]

    def tier_of(self, cell: int) -> str:
        code = self.code(cell)
        if len(code) == 1:
            return SINGLE
        if cell >= fontmod.KANJI_FIRST:
            return KANJI
        return PAIR if self.adr.metric_slot(cell) is not None else FIXED

    def cells(self, tier: str, include_reserved: bool = False) -> List[int]:
        return sorted(c for c in self.all_codes if self.tier_of(c) == tier
                      and (include_reserved or c not in self.reserved))

    def counts(self, used: Iterable[int] = ()) -> Dict[str, Tuple[int, int]]:
        """tier -> (used, free) among the cells not reserved."""
        used = set(used)
        out = {}
        for t in self.tiers:
            cs = self.cells(t)
            out[t] = (sum(1 for c in cs if c in used), sum(1 for c in cs if c not in used))
        return out


def _sjis_reading(s: bytes) -> str:
    """The Shift-JIS reading of ``s`` when it decodes and has a non-ASCII character, else ''.
    This was textpack's ``_sjis_hint`` when the reserve was computed; textpack's hint is now
    stricter (``_jp_hint``), and the reserve keeps this rule so the room stays the same."""
    try:
        t = s.decode("shift_jis")
    except UnicodeDecodeError:
        return ""
    return t if any(ord(c) > 0x7F for c in t) else ""


def visible_retail(s: bytes) -> bool:
    """False for the strings the retail reserve leaves out as developer lines the
    player never sees: those that read as Shift-JIS (``_sjis_reading``) and those that
    decode as EUC-JP with kana or kanji other than the five retail symbols A4A1-A4A5."""
    if _sjis_reading(s):
        return False
    cleaned = s
    for t in range(0xA1, 0xA6):
        cleaned = cleaned.replace(bytes((0xA4, t)), b"")
    try:
        text = cleaned.decode("euc_jis_2004")
    except UnicodeDecodeError:
        return True
    return not any(0x3040 <= ord(c) <= 0x30FF or 0x3400 <= ord(c) <= 0x9FFF for c in text)


def retail_reserve(iso_path: str, adr: "fontmod.Addressing", candidates: Set[int]
                   ) -> Dict[int, Tuple[int, str]]:
    """cell -> (uses, an example) for every candidate cell that the visible retail
    text of the disc reaches: every string of the kinds bank, menu and battle and every
    subtitle cue line, skipping strings that read as Shift-JIS (``_sjis_reading``,
    developer lines) and strings that decode as EUC-JP with kana or kanji other than
    the five retail symbols A4A1-A4A5."""
    import sbl
    import smallfiles
    from iso9660 import IsoImage
    from textpack import _objects, txd_parse

    out: Dict[int, Tuple[int, str]] = {}
    iso = IsoImage(iso_path)
    try:
        for chain, e, kind, stored, data, alloc, sizes in _objects(iso):
            try:
                if kind.name == "bank":
                    strs = sbl.parse(data)
                elif kind.name == "menu":
                    strs = txd_parse(data)[0]
                elif kind.name == "battle":
                    strs = [r[2] for r in smallfiles.batdat_raw_strings(data)]
                elif kind.name == "subtitle":
                    strs = [ln for ln in data.split(b"\n") if not ln.startswith(b";")]
                else:
                    continue
            except Exception:                          # an object the kit cannot read is not text
                continue
            for s in strs:
                if not visible_retail(s):
                    continue
                i = 0
                while i < len(s):
                    if s[i] < 0x80:
                        i += 1
                        continue
                    g = adr.glyph(s + b"\x00", i, han=True)
                    if g.cell in candidates:
                        n, ex = out.get(g.cell, (0, ""))
                        out[g.cell] = (n + 1, ex or f"{kind.name} {e.path}: {s[max(0, i - 30):i + 10]!r}")
                    i += g.length
    finally:
        iso.close()
    return out


# --- bitmaps ---------------------------------------------------------------------

Bitmap = List[List[int]]        # CELL_H rows of CELL_W values 0..3


def blank() -> Bitmap:
    return [[0] * CELL_W for _ in range(CELL_H)]


def ink_bounds(bm: Bitmap) -> Optional[Tuple[int, int]]:
    cols = [x for x in range(CELL_W) if any(row[x] for row in bm)]
    return (cols[0], cols[-1]) if cols else None


def shift_x(bm: Bitmap, dx: int) -> Bitmap:
    out = blank()
    for y in range(CELL_H):
        for x in range(CELL_W):
            if 0 <= x - dx < CELL_W:
                out[y][x] = bm[y][x - dx]
    return out


def centred(bm: Bitmap) -> Bitmap:
    b = ink_bounds(bm)
    if b is None:
        return bm
    return shift_x(bm, (CELL_W - (b[1] - b[0] + 1)) // 2 - b[0])


WIDE_DRAWN = 19                 # a fixed-width cell is drawn as columns 0-18 and advances 19


def wide_image(bm: Bitmap, tight=None, rows=None) -> Bitmap:
    """The image of a glyph in a fixed-width cell (``WIDE_TIERS``): centred. Such a
    cell has no width of its own (the printer draws columns 0-18 and advances 19
    whatever the cell holds), so a narrow joining letter would stand apart from its
    neighbours. On a side where the glyph joins (``tight``: "l", "r", "lr"), its
    joining stroke is therefore drawn on to the edge of the drawn area, as a
    kashida lengthens an Arabic join, and the headline of Devanagari runs through.
    ``rows`` = [left rows, right rows]: the bitmap rows of the join as the shaper
    measured them (``langpack.HBShaper.join_rows``); only ink the glyph has in its
    outermost column on those rows is drawn on, so a stem at the edge is not smeared.
    When none of those rows has ink there, the rows next to them are taken, and
    without ``rows`` every row of the outermost column."""
    img = centred(bm)
    lt, rt = tight_sides(tight)
    b = ink_bounds(img)
    if b is None or not (lt or rt):
        return img
    out = [list(row) for row in img]
    for side, on, col, span in ((0, lt, b[0], range(0, b[0])), (1, rt, b[1], range(b[1] + 1, WIDE_DRAWN))):
        if not on or not span:
            continue
        edge = [y for y in range(CELL_H) if img[y][col]]
        want = set(rows[side]) if rows and rows[side] else None
        if want is not None:
            edge = ([y for y in edge if y in want]
                    or [y for y in edge if y - 1 in want or y + 1 in want] or edge)
        for y in edge:
            inner = col + 1 if side == 0 else col - 1
            v = max(img[y][col], img[y][inner] if 0 <= inner < CELL_W else 0)
            for x in span:
                out[y][x] = v
    return out


class Glyph:
    def __init__(self, key: str, bitmap: Bitmap, advance_hint: Optional[int] = None):
        self.key = key
        self.bitmap = bitmap
        self.bounds = ink_bounds(bitmap)
        self.advance_hint = advance_hint    # for blank glyphs (spaces), from the shaper
        self.narrowed = 1.0                 # < 1: drawn narrower than the font so it fits the cell
        self.cut = 0                        # ink pixels (of the unclipped drawing) outside the cell

    @property
    def ink_width(self) -> int:
        return self.bounds[1] - self.bounds[0] + 1 if self.bounds else 0

    @property
    def clipped(self) -> bool:
        """Ink on the cell's outer edge: part of the glyph may have been cut off."""
        bm = self.bitmap
        return bool(any(bm[0]) or any(bm[-1]) or self.bounds and (self.bounds[0] == 0 and self.bounds[1] == CELL_W - 1))


# --- allocation ------------------------------------------------------------------

class GlyphSet:
    def __init__(self, source: str = ""):
        self.source = source
        self.glyphs: Dict[str, Glyph] = {}
        self.slots: Dict[str, dict] = {}     # key -> {tier, cell, bytes, left, right[, tight "l"/"r"/"lr"]}
        self.reserved: List[int] = []
        self.exe_sha256 = ""
        self.unlock = "none"                 # the executable unlock the slots were made for
        self.ascii: Tuple[int, ...] = ()
        self.sys_widths: Tuple[int, ...] = ()

    def add(self, g: Glyph) -> None:
        self.glyphs[g.key] = g

    def bind(self, adr: "fontmod.Addressing", exe_sha256: str = "") -> None:
        """Record the build's ASCII and width tables so encode and preview need no disc."""
        self.ascii, self.sys_widths = tuple(adr.ascii), tuple(adr.sys_widths)
        self.exe_sha256 = exe_sha256 or self.exe_sha256
        unlock = getattr(adr, "unlock", "none")
        if self.slots and unlock != self.unlock:
            raise GlyphError(f"this glyphset was made for unlock {self.unlock!r}, not {unlock!r}")
        self.unlock = unlock

    def addressing(self) -> "fontmod.Addressing":
        if len(self.ascii) != 96:
            raise GlyphError("this glyphset holds no ASCII table (made without a disc?)")
        return fontmod.Addressing("us", tuple(self.ascii), (), sys_widths=tuple(self.sys_widths),
                                  **fontmod._BUILDS["us"]).unlocked(self.unlock)

    def allocate(self, tiers: Tiers, order: Sequence[str], limited: Iterable[str] = (),
                 battle_first: Iterable[str] = (), prefer: str = SINGLE, prop_only: bool = False,
                 tight=False, mono: bool = False, join_rows: Optional[dict] = None) -> None:
        """Give every key in ``order`` (most frequent first) a cell. ``limited`` keys
        appear in size-limited text and take a single-byte code first; ``battle_first``
        keys may only take a code whose first byte a battle section may start with.
        ``tight`` is False, True (every glyph, both sides) or {key: sides} with sides
        "l", "r" or "lr" (``tight_sides``): the sides where a glyph joins its
        neighbour (``langpack.HBShaper.joins``). ``mono``: a full-width script (Chinese
        characters, kana, Hangul): every glyph is drawn centred in a 19 px cell
        whatever tier it lands in (a proportional cell gets the pair (1, 17), which
        draws columns 0-18 and advances 19, exactly as a fixed cell does), so a line
        looks the same however many letters the project has. Under an executable
        unlock the kanji tier comes last. Keys already placed keep their place.
        All refusals are collected and raised together."""
        limited, battle_first = set(limited), set(battle_first)

        def sides(k):
            if isinstance(tight, dict):
                return tight_sides(tight.get(k))
            return tight_sides(bool(tight))
        if prefer not in PREFER:
            raise GlyphError(f"prefer must be one of {', '.join(PREFER)}")
        used = {s["cell"] for s in self.slots.values()}
        clash = sorted(c for c in used if c in tiers.reserved)
        if clash:
            raise GlyphError(f"cells {clash[:8]} of the existing glyphset are now reserved "
                             f"({tiers.reserved[clash[0]]}); use --reclaim or start a new glyphset")
        font_rank = getattr(tiers, "rank", None) or (lambda c: 0)
        free = {t: sorted((c for c in tiers.cells(t) if c not in used), key=lambda c: (font_rank(c), c))
                for t in ALL_TIERS}
        kanji = [KANJI] if KANJI in tiers.tiers else []
        new = [k for k in order if k not in self.slots]
        for k in new:
            if k not in self.glyphs:
                raise GlyphError(f"no bitmap for key {k!r}")

        def too_wide(k):
            return not mono and self.glyphs[k].ink_width > prop_ink_limit(sides(k))

        def rank(k):
            return (0 if k in battle_first else 1 if too_wide(k) else 2 if k in limited else 3)
        refused = []
        full = 0
        for k in [k for r in range(4) for k in new if rank(k) == r]:
            g = self.glyphs[k]
            if too_wide(k):
                if prop_only:
                    refused.append(f"{k}: ink {g.ink_width} px wide, the proportional tiers hold "
                                   f"{prop_ink_limit(sides(k))} (--prop-only)")
                    continue
                want = [FIXED] + kanji
            else:
                want = list(PREFER[prefer])
                if k in limited:
                    want = [SINGLE] + [t for t in want if t != SINGLE]
                if prop_only:
                    want = [t for t in want if t != FIXED]
                else:
                    want += kanji
            cell = None
            for t in want:
                pool = free[t]
                for c in pool:
                    if k in battle_first and not battle_first_ok(tiers.code(c)):
                        continue
                    cell = c
                    break
                if cell is not None:
                    pool.remove(cell)
                    break
            if cell is None:
                refused.append(f"{k}: no free cell in tier(s) {', '.join(want)}")
                full += 1
                continue
            tier = tiers.tier_of(cell)
            slot = {"tier": tier, "cell": cell, "bytes": tiers.code(cell).hex().upper()}
            if tier in WIDE_TIERS:
                slot.update(left=0, right=FIXED_ADVANCE)
                t = sides_text(*sides(k)) if not mono else ""
                if t:                   # a joining glyph in a fixed-width cell: wide_image
                    slot["tight"] = t
                    if join_rows and k in join_rows:
                        slot["rows"] = [list(join_rows[k][0]), list(join_rows[k][1])]
            elif mono:
                slot.update(left=MONO_LEFT, right=MONO_RIGHT, mono=True)
            else:
                left, right, t = self._prop_metrics(g, sides(k))
                slot.update(left=left, right=right)
                if t:
                    slot["tight"] = t
            self.slots[k] = slot
        if refused:
            # "out of font cells" is what txtarget.scan_fitting looks for before it opens the kanji rows
            raise GlyphError(("out of font cells: " if full else "") + f"{len(refused)} glyph(s) got no cell: "
                             + "; ".join(refused[:12]) + (" ..." if len(refused) > 12 else ""))

    @staticmethod
    def _prop_metrics(g: Glyph, tight=False) -> Tuple[int, int, str]:
        """(left, right, tight sides) of a proportional glyph. The engine reads a left
        of 0 as "no width", so left is at least 1; the print function
        (``FUN_00197bb8``) draws the image from column left - 1 to right + 1 and
        advances right - left + 3, so right is at most 18. Normally the ink sits at
        left..right, as in every retail pair: a blank column each side, 2 px between
        two letters. A tight side (``tight_sides``: True = both) moves that edge of
        the ink onto the drawn edge column, so a joining stroke meets its neighbour's
        (the advance shrinks by one per tight side). The other side keeps its blank
        column, so a letter that does not join (alef, dal, reh, waw, the comma) still
        stands apart. Seen in PCSX2 on 2026-11-27: Arabic and N'Ko drawn joined."""
        if g.bounds is None:
            adv = g.advance_hint if g.advance_hint else 6
            right = max(1, min(MAX_RIGHT, adv - 2))
            return 1, right, ""
        w = g.ink_width
        lt, rt = tight_sides(tight)
        if lt and rt and w < 3:
            rt = 0                      # right >= left needs ink of 1 + tight sides columns
        if (lt or rt) and w < 2:
            lt = rt = 0
        # ink at columns s..s+w-1; left = s + lt, right = s + w - 1 - rt; 1 <= left, right <= 18
        s = max(1 - lt, min(g.bounds[0], MAX_RIGHT + 1 - w + rt))
        return s + lt, s + w - 1 - rt, sides_text(lt, rt)

    def advance(self, key: str, prop_pad: int = 3) -> int:
        s = self.slots[key]
        return FIXED_ADVANCE if s["tier"] in WIDE_TIERS else s["right"] - s["left"] + prop_pad

    def code_bytes(self, key: str) -> bytes:
        return bytes.fromhex(self.slots[key]["bytes"])

    # applying
    def apply(self, font: Font, keys: Optional[Iterable[str]] = None) -> None:
        """Draw placed glyphs into ``font``: proportional ones into cell + 576 at their
        metric columns (pair set) and centred into the cell; fixed ones centred."""
        for key in (self.slots if keys is None else keys):
            s = self.slots[key]
            g = self.glyphs[key]
            bm = g.bitmap
            cell = s["cell"]
            if s["tier"] in WIDE_TIERS:
                font.set_cell(cell, wide_image(bm, s.get("tight"), s.get("rows")))
                continue
            if s.get("mono"):               # a full-width glyph: the same centred image, drawn 0-18
                font.set_cell(cell + PROP_CELL_SHIFT, centred(bm))
                font.set_metrics(cell, s["left"], s["right"])
                font.set_cell(cell, centred(bm))
                continue
            x = s["left"] - tight_sides(s.get("tight"))[0]
            image = shift_x(bm, x - g.bounds[0]) if g.bounds else blank()
            font.set_cell(cell + PROP_CELL_SHIFT, image)
            font.set_metrics(cell, s["left"], s["right"])
            font.set_cell(cell, centred(bm))

    def verify(self, font: Font, adr: "fontmod.Addressing") -> List[str]:
        """Problems (empty = good): every code reads back to its cell through the print
        function's reading, the drawn cells hold the glyph, and the width function gives
        the advance the encoder assumed."""
        bad = []
        for key, s in self.slots.items():
            code = self.code_bytes(key)
            g = adr.glyph(code + b"\x00", 0, han=True)
            if g.length != len(code) or g.cell != s["cell"]:
                bad.append(f"{key}: {s['bytes']} reads as {g.length} byte(s), cell {g.cell}, not cell {s['cell']}")
                continue
            prop = s["tier"] not in WIDE_TIERS
            if not adr.reachable(s["cell"]):
                bad.append(f"{key}: cell {s['cell']} is out of the draw call's reach (unlock {adr.unlock})")
            if (adr.metric_slot(s["cell"]) is not None) != prop:
                bad.append(f"{key}: cell {s['cell']} is not drawn the way its tier {s['tier']} says")
            glyph = self.glyphs.get(key)
            if glyph is not None and glyph.bounds is not None:
                for p in (True, False):
                    c = adr.drawn_cell(s["cell"], p)
                    if font.ink_bounds(c) is None:
                        bad.append(f"{key}: cell {c} ({'$prop1' if p else '$prop0'}) is blank")
                if prop:
                    ib = font.ink_bounds(s["cell"] + PROP_CELL_SHIFT)
                    lt, rt = (1, 1) if s.get("mono") else tight_sides(s.get("tight"))
                    lo, hi = s["left"] - lt, s["right"] + rt
                    if ib is None or ib[0] < lo or ib[1] > hi:
                        bad.append(f"{key}: the image's ink {ib} is outside columns {lo}..{hi}")
            if prop and font.metrics[s["cell"]] != (s["left"], s["right"]):
                bad.append(f"{key}: pair {font.metrics[s['cell']]} in the font, ({s['left']}, {s['right']}) in the glyphset")
            w = adr.measurer(font.metrics, han=True, prop=True, xx1=8).width(code)
            if w != self.advance(key, adr.prop_pad):
                bad.append(f"{key}: the width function gives {w}, the glyphset {self.advance(key, adr.prop_pad)}")
        return bad

    # persistence
    def to_json(self) -> str:
        d = {
            "format": FORMAT, "build": "us", "exe_sha256": self.exe_sha256, "source": self.source,
            "addressing": {"ascii": list(self.ascii), "sys_widths": list(self.sys_widths)},
            "reserved": sorted(self.reserved),
            "slots": self.slots,
            "bitmaps": {k: ["".join(str(v) for v in row) for row in g.bitmap] for k, g in self.glyphs.items()},
            "advances": {k: g.advance_hint for k, g in self.glyphs.items() if g.advance_hint is not None},
        }
        if self.unlock != "none":            # absent = the retail executable (every glyphset before 2026-11-28)
            d["unlock"] = self.unlock
        return json.dumps(d, ensure_ascii=False, indent=0, sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> "GlyphSet":
        d = json.loads(text)
        if d.get("format") != FORMAT or d.get("build") != "us":
            raise GlyphError(f"not a glyphset of format {FORMAT} for the USA build "
                             f"(format {d.get('format')}, build {d.get('build')})")
        gs = cls(d.get("source", ""))
        gs.exe_sha256 = d.get("exe_sha256", "")
        gs.unlock = d.get("unlock", "none")
        if gs.unlock not in UNLOCK_MODES:
            raise GlyphError(f"glyphset made for an unlock this kit does not know ({gs.unlock!r})")
        ad = d.get("addressing", {})
        gs.ascii, gs.sys_widths = tuple(ad.get("ascii", ())), tuple(ad.get("sys_widths", ()))
        gs.reserved = list(d.get("reserved", []))
        adv = d.get("advances", {})
        for k, rows in d.get("bitmaps", {}).items():
            gs.add(Glyph(k, [[int(ch) for ch in row] for row in rows], adv.get(k)))
        for k, v in d.get("slots", {}).items():
            if v.get("tier") not in ALL_TIERS or k not in gs.glyphs:
                raise GlyphError(f"glyphset slot {k!r} is damaged (tier {v.get('tier')}, bitmap "
                                 f"{'present' if k in gs.glyphs else 'missing'})")
            gs.slots[k] = dict(v)
        return gs

    def save(self, path) -> None:
        Path(path).write_text(self.to_json(), encoding="utf-8")

    @classmethod
    def load(cls, path) -> "GlyphSet":
        try:
            return cls.from_json(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            if isinstance(e, GlyphError):
                raise
            raise GlyphError(f"{path}: {e}")


# --- PNG cells -------------------------------------------------------------------

def from_png(png_path, keys: Iterable[str], source: str = "") -> GlyphSet:
    """Cells read left-to-right, top-to-bottom from a 20x24-grid PNG."""
    w, h, gray = fontmod.png_to_gray(Path(png_path).read_bytes())
    if w % CELL_W or h % CELL_H:
        raise GlyphError(f"sheet {w}x{h} is not a multiple of {CELL_W}x{CELL_H}")
    q = fontmod.quantize(gray)
    per_row = w // CELL_W
    gs = GlyphSet(source or str(png_path))
    for i, key in enumerate(keys):
        cx, cy = (i % per_row) * CELL_W, (i // per_row) * CELL_H
        if cy + CELL_H > h:
            raise GlyphError("more keys than cells in the sheet")
        bm = [list(q[(cy + r) * w + cx:(cy + r) * w + cx + CELL_W]) for r in range(CELL_H)]
        gs.add(Glyph(key, bm))
    return gs


# --- TrueType rendering --------------------------------------------------------------

def require_shaping():
    """fontTools and uharfbuzz: required by the kit (requirements.txt)."""
    try:
        import fontTools                     # noqa: F401
        import uharfbuzz                     # noqa: F401
    except ImportError as ex:
        raise GlyphError(f"{ex.name} is missing; the kit requires fontTools and uharfbuzz: "
                         f"python -m pip install -r requirements.txt") from ex


class TTFRenderer:
    """Shape text with HarfBuzz and rasterise glyph outlines into cells.

    ``px`` is the em size in pixels, ``baseline`` the cell row the baseline sits
    on. The defaults (18, 19) put a Latin capital on rows 6-18, where the retail
    capitals are (measured on font1.us: 'A' inks rows 6-18, 'x' rows 11-18)."""

    def __init__(self, path, px: float = 18.0, baseline: int = 19,
                 face_index: int = 0, features: Optional[dict] = None,
                 supersample: int = 4):
        require_shaping()
        from fontTools.ttLib import TTCollection, TTFont
        import uharfbuzz as hb
        self.hb = hb
        p = Path(path)
        data = p.read_bytes()
        if data[:4] == b"ttcf":
            self.tt = TTCollection(str(p)).fonts[face_index]
        else:
            self.tt = TTFont(str(p))
        self.upem = self.tt["head"].unitsPerEm
        self.glyph_set = self.tt.getGlyphSet()
        self.glyph_order = self.tt.getGlyphOrder()
        face = hb.Face(data, face_index)
        self.hbfont = hb.Font(face)
        self.hbfont.scale = (self.upem, self.upem)
        self.px = px
        self.baseline = baseline
        # one cell per glyph: keep required ligatures (lam-alef, conjuncts)
        # but not the optional wide ones a 20 px cell cannot hold
        self.features = {"liga": False, "dlig": False, "calt": False} if features is None else features
        self.ss = supersample
        self.name = p.stem.replace(":", "_") + (f"-{face_index}" if face_index else "")
        self.scale = px / self.upem
        self._contours: Dict[int, list] = {}

    # shaping
    def shape(self, text: str, direction: str = "ltr", script: Optional[str] = None,
              language: Optional[str] = None):
        """-> list of (gid, cluster, x_advance, x_offset, y_offset) in font units."""
        hb = self.hb
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        buf.direction = direction
        if script:
            buf.script = script
        if language:
            buf.language = language
        hb.shape(self.hbfont, buf, self.features)
        return [(i.codepoint, i.cluster, p.x_advance, p.x_offset, p.y_offset)
                for i, p in zip(buf.glyph_infos, buf.glyph_positions)]

    def gid_name(self, gid: int) -> str:
        return self.glyph_order[gid]

    def advance_px(self, gid: int) -> float:
        return self.hbfont.get_glyph_h_advance(gid) * self.scale

    # outlines
    def contours(self, gid: int) -> List[List[Tuple[float, float]]]:
        """Flattened closed contours in font units."""
        if gid in self._contours:
            return self._contours[gid]
        from fontTools.pens.recordingPen import DecomposingRecordingPen
        pen = DecomposingRecordingPen(self.glyph_set)   # flattens TrueType components
        self.glyph_set[self.gid_name(gid)].draw(pen)
        out: List[List[Tuple[float, float]]] = []
        cur: List[Tuple[float, float]] = []
        last = (0.0, 0.0)
        for op, args in pen.value:
            if op == "moveTo":
                if cur:
                    out.append(cur)
                cur = [args[0]]
                last = args[0]
            elif op == "lineTo":
                cur.append(args[0])
                last = args[0]
            elif op == "qCurveTo":
                pts = list(args)
                if pts[-1] is None:          # TrueType implied on-curve start
                    pts = pts[:-1]
                ctrls = pts[:-1]
                end = pts[-1]
                p0 = last
                for i, c in enumerate(ctrls):
                    nxt = ctrls[i + 1] if i + 1 < len(ctrls) else end
                    p2 = nxt if i + 1 == len(ctrls) else ((c[0] + nxt[0]) / 2, (c[1] + nxt[1]) / 2)
                    for t in range(1, 9):
                        u = t / 8
                        x = (1 - u) ** 2 * p0[0] + 2 * (1 - u) * u * c[0] + u * u * p2[0]
                        y = (1 - u) ** 2 * p0[1] + 2 * (1 - u) * u * c[1] + u * u * p2[1]
                        cur.append((x, y))
                    p0 = p2
                last = end
            elif op == "curveTo":
                c1, c2, end = args[-3], args[-2], args[-1]
                p0 = last
                for t in range(1, 9):
                    u = t / 8
                    x = ((1 - u) ** 3 * p0[0] + 3 * (1 - u) ** 2 * u * c1[0]
                         + 3 * (1 - u) * u * u * c2[0] + u ** 3 * end[0])
                    y = ((1 - u) ** 3 * p0[1] + 3 * (1 - u) ** 2 * u * c1[1]
                         + 3 * (1 - u) * u * u * c2[1] + u ** 3 * end[1])
                    cur.append((x, y))
                last = end
            elif op in ("closePath", "endPath"):
                if cur:
                    out.append(cur)
                cur = []
        if cur:
            out.append(cur)
        self._contours[gid] = out
        return out

    # rasterising
    def raster(self, placements: Sequence[Tuple[int, float, float]],
               x_origin: Optional[float] = None) -> Bitmap:
        """Draw glyphs (gid, x_px, y_px offsets from the pen) into one cell.
        Even-odd scanline fill at ``supersample`` x resolution, then averaged
        to the four levels the font supports. With no ``x_origin`` the leftmost
        ink is put at column 1 (the ink is moved to its metric columns later),
        and ink wider than the 19 columns from there to the cell's edge (a wide
        ligature such as SF Arabic's sheen+yeh final, 25 px at 18 px/em) is
        drawn narrower, so nothing is cut off; ``last_fit`` is that factor.
        ``last_cut`` counts the ink pixels that still fall outside the cell
        (above or below it, or sideways with an ``x_origin``)."""
        sx = 1.0
        xmin = 0.0
        if x_origin is None:
            xs = [dx + x * self.scale for gid, dx, dy in placements for c in self.contours(gid) for x, _ in c]
            xmin = min(xs) if xs else 0.0
            extent = (max(xs) - xmin) if xs else 0.0
            room = CELL_W - 1.0 - 0.05          # columns 1..19, the edge itself left free
            if extent > room:
                sx = room / extent
            x_origin = 1.0
        self.last_fit = sx
        ss = self.ss
        W, H = CELL_W * ss, CELL_H * ss
        # a canvas with room around the cell, to count what falls outside it
        mx, my = W, H // 2
        BW, BH = W + 2 * mx, H + 2 * my
        cov = [[0] * BW for _ in range(BH)]
        edges = []
        for gid, dx, dy in placements:
            for contour in self.contours(gid):
                pts = [((x_origin + sx * (dx + x * self.scale - xmin)) * ss + mx,
                        (self.baseline - dy - y * self.scale) * ss + my) for x, y in contour]
                for i in range(len(pts)):
                    x0, y0 = pts[i]
                    x1, y1 = pts[(i + 1) % len(pts)]
                    if y0 != y1:
                        edges.append((x0, y0, x1, y1))
        for sy in range(BH):
            yc = sy + 0.5
            xs = []
            for x0, y0, x1, y1 in edges:
                if (y0 <= yc < y1) or (y1 <= yc < y0):
                    xs.append(x0 + (yc - y0) * (x1 - x0) / (y1 - y0))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                a, b = int(math.floor(xs[i] + 0.5)), int(math.floor(xs[i + 1] + 0.5))
                for px in range(max(a, 0), min(b, BW)):
                    cov[sy][px] = 1
        bm = blank()
        n = ss * ss
        cut = 0
        for y in range(BH // ss):
            rows = cov[y * ss:(y + 1) * ss]
            if not any(any(r) for r in rows):
                continue
            col = [sum(r[i] for r in rows) for i in range(BW)]
            for x in range(BW // ss):
                s = sum(col[x * ss:(x + 1) * ss])
                level = min(3, (s * 4 + n // 2) // n) if s else 0
                cx, cy = x - mx // ss, y - my // ss
                if 0 <= cx < CELL_W and 0 <= cy < CELL_H:
                    bm[cy][cx] = level
                elif level:
                    cut += 1
        self.last_cut = cut
        return bm

    def _glyph(self, key: str, bm: Bitmap, advance: Optional[int]) -> Glyph:
        g = Glyph(key, bm, advance)
        g.narrowed, g.cut = self.last_fit, self.last_cut
        return g

    def render_gid(self, gid: int) -> Glyph:
        bm = self.raster([(gid, 0.0, 0.0)])
        return self._glyph(f"g:{self.name}:{gid}", bm, round(self.advance_px(gid)))

    def render_cluster(self, parts: Sequence[Tuple[int, float, float]], key: str,
                       advance: Optional[int] = None) -> Glyph:
        return self._glyph(key, self.raster(parts), advance)

    def render_text(self, text: str, key: str, direction: str = "ltr",
                    script: Optional[str] = None) -> Glyph:
        """Shape ``text`` as one unit and draw it into one cell."""
        pen = 0.0
        parts = []
        for gid, _, adv, xo, yo in self.shape(text, direction, script):
            parts.append((gid, (pen + xo) * self.scale, yo * self.scale))
            pen += adv
        return self._glyph(key, self.raster(parts), round(pen * self.scale))


# --- sheet preview ------------------------------------------------------------------

def sheet_preview(font: Font, cells: Iterable[int], sheet: int = 0) -> bytes:
    """RGB PNG of one sheet with the given cells (and, for proportional cells, their
    images) outlined in red."""
    import struct
    import zlib
    cells = set(cells)
    W, H = fontmod.SHEET_W, fontmod.SHEET_H
    levels = (0, 85, 170, 255)
    px = bytearray()
    sh = font.sheets[sheet]
    for v in sh:
        g = levels[v & 3]
        px += bytes((g, g, g))
    for c in cells:
        if c // fontmod.CELLS_PER_SHEET != sheet:
            continue
        i = c % fontmod.CELLS_PER_SHEET
        x0, y0 = (i % fontmod.CELLS_PER_ROW) * CELL_W, (i // fontmod.CELLS_PER_ROW) * CELL_H
        for x in range(x0, x0 + CELL_W):
            for y in (y0, y0 + CELL_H - 1):
                px[(y * W + x) * 3:(y * W + x) * 3 + 3] = b"\xe0\x30\x30"
        for y in range(y0, y0 + CELL_H):
            for x in (x0, x0 + CELL_W - 1):
                px[(y * W + x) * 3:(y * W + x) * 3 + 3] = b"\xe0\x30\x30"
    raw = bytearray()
    for y in range(H):
        raw.append(0)
        raw += px[y * W * 3:(y + 1) * W * 3]
    return (b"\x89PNG\r\n\x1a\n"
            + fontmod._png_chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
            + fontmod._png_chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + fontmod._png_chunk(b"IEND", b""))


# --- self-test -----------------------------------------------------------------------

def synthetic_addressing() -> "fontmod.Addressing":
    """A USA Addressing from a synthetic executable (as textcodec's self-test builds it)."""
    import region
    return fontmod.Addressing.from_executable(
        fontmod._synthetic_elf(0x2B1100, 0x2B1200, ()),
        region.Region("us", "en", "sbl", (), "", "", ascii_table_va=0x2B1100, kanji_list_va=0x2B1200))


def blank_font(pairs: int = 384) -> Font:
    return Font([bytes(fontmod.HEADER)] * 2, [bytearray(fontmod.SHEET_W * fontmod.SHEET_H) for _ in range(4)],
                [(0, 19)] * pairs)


def box(x0: int, x1: int, y0: int = 6, y1: int = 18) -> Bitmap:
    bm = blank()
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            bm[y][x] = 3
    return bm


def changed_cells(a: Font, b: Font) -> Set[int]:
    out = set()
    for s in range(4):
        if a.sheets[s] == b.sheets[s]:
            continue
        sa, sb = a.sheets[s], b.sheets[s]
        for p in range(len(sa)):
            if sa[p] != sb[p]:
                y, x = divmod(p, fontmod.SHEET_W)
                out.add(s * fontmod.CELLS_PER_SHEET + (y // CELL_H) * fontmod.CELLS_PER_ROW + x // CELL_W)
    return out


def build_test_ttf(path) -> Dict[str, str]:
    """A TrueType font built in code: a square, a triangle, a wide bar (21.6 px at
    18 px/em, wider than a cell) and a tall bar (36 px, taller than a cell) mapped
    to four Hebrew letters, plus a space. -> {letter: glyph name}."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    def poly(points):
        pen = TTGlyphPen(None)
        if points:
            pen.moveTo(points[0])
            for p in points[1:]:
                pen.lineTo(p)
            pen.closePath()
        return pen.glyph()
    upem = 1000
    shapes = {".notdef": [(50, 0), (50, 700), (450, 700), (450, 0)], "space": [],
              "sq": [(100, 0), (100, 600), (600, 600), (600, 0)],
              "tri": [(100, 0), (350, 700), (600, 0)],
              "wide": [(50, 0), (50, 300), (1250, 300), (1250, 0)],
              "tall": [(100, -600), (100, 1400), (300, 1400), (300, -600)]}
    adv = {".notdef": 500, "space": 400, "sq": 700, "tri": 700, "wide": 1300, "tall": 400}
    fb = FontBuilder(upem, isTTF=True)
    fb.setupGlyphOrder(list(shapes))
    fb.setupCharacterMap({0x20: "space", 0x05D0: "sq", 0x05D1: "tri", 0x05D2: "wide", 0x05D3: "tall"})
    fb.setupGlyf({n: poly(p) for n, p in shapes.items()})
    fb.setupHorizontalMetrics({n: (adv[n], 50) for n in shapes})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "KitTest", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.save(str(path))
    return {"א": "sq", "ב": "tri", "ג": "wide", "ד": "tall"}


def self_test() -> int:
    import tempfile
    ok = True

    def check(cond, msg):
        nonlocal ok
        print(("ok    " if cond else "FAIL  ") + msg)
        ok &= bool(cond)

    adr = synthetic_addressing()
    t = Tiers(adr)
    n = {k: len(t.cells(k)) for k in TIERS}
    check(t.leads == [0xA1, 0xA2, 0xA4, 0xA6, 0xAD], f"pair leads read from us_two_byte: {[f'{b:02X}' for b in t.leads]}")
    check(n == {SINGLE: 123, PAIR: 59, FIXED: 65}, f"tiers before the retail reserve: {n} (123/59/65)")
    t2 = Tiers(adr, {0xFC + 0x80: "retail A1 FC marker"})
    n2 = {k: len(t2.cells(k)) for k in TIERS}
    check(n2 == {SINGLE: 122, PAIR: 59, FIXED: 65}, f"with the lone byte FC reserved: {n2} (122/59/65)")
    every = all(adr.glyph(t.code(c) + b"\x00", 0).cell == c and adr.glyph(t.code(c) + b"\x00", 0).length == len(t.code(c))
                for c in t.all_codes)
    check(every, f"every one of {len(t.all_codes)} codes reads back to its cell through Addressing.glyph")
    c80 = adr.glyph(b"\x80\x00", 0).cell
    check(adr.glyph(b"\xa4\xe1", 0).cell == c80 == 256 and t.code(c80) == b"\x80",
          "A4 E1 and byte 0x80 reach the same cell (256); the cheapest code, the single byte, is the one used")
    check(all(not (len(c) == 1 and c[0] in (0xA1, 0xA2, 0xA4, 0xA6, 0xAD)) for v in t.all_codes.values() for c in v),
          "no code uses A1 A2 A4 A6 AD as a lone byte")
    check(min(t.cells(PAIR)) == 197 and max(t.cells(PAIR)) == 255 and t.code(197) == b"\xa4\xa6"
          and t.cells(FIXED)[0] == 511 and t.cells(FIXED)[-1] == 575 and t.code(575) == b"\xad\xc0",
          "pair tier = A4A6..A4E0 (cells 197-255), fixed tier = AD80..ADC0 (cells 511-575)")
    check(all(c < PROP_CELL_SHIFT for c in t.cells(FIXED)), "no fixed cell is a proportional image (576+)")

    # room for large alphabets: the tiers of the unlocked executable
    ak, ak2 = adr.unlocked("kanji"), adr.unlocked("kanji2")
    tk, tk2 = Tiers(ak), Tiers(ak2)
    nk = {k: len(tk.cells(k)) for k in ALL_TIERS}
    nk2 = {k: len(tk2.cells(k)) for k in ALL_TIERS}
    check(tk.tiers == ALL_TIERS and t.tiers == TIERS and KANJI not in {t.tier_of(c) for c in t.all_codes},
          "the retail executable has three tiers; an unlocked one a fourth, kanji")
    # no lone bytes under an unlock (the menu's message line pairs every high byte): the pair tier is
    # A4 A6-E0 (59 cells), A4 E1-FF (the cells of the lone bytes 80-9E, 31) and A5 A1-FE (those of the
    # bytes A0-FD, 94); the cells of the bytes 9F, FE and FF have no two-byte code
    check(nk == {SINGLE: 0, PAIR: 184, FIXED: 65, KANJI: 1024} and nk2 == dict(nk, kanji=3008),
          f"unlock kanji: {nk}; kanji2: kanji {nk2[KANJI]} (cells 1024-4031)")
    check(capacity(adr) == {"none": 247, "kanji": 1273, "kanji2": 3257},
          f"capacity before the retail reserve: {capacity(adr)}")
    check(all(len(tk2.code(c)) == 2 for c in tk2.all_codes) and tk.code(256) == b"\xa4\xe1"
          and tk.code(0xE9 + 0x80) == b"\xa5\xea" and 287 not in tk.all_codes and 382 not in tk.all_codes,
          "unlocked: every code is two bytes (byte 80's cell = A4E1, é's = A5EA)")
    check(tk.cells(KANJI)[0] == 1024 and tk.cells(KANJI)[-1] == 2047 and tk.code(1024) == b"\xb0\xa1"
          and tk.code(2047) == b"\xba\xf4" and tk2.cells(KANJI)[-1] == 4031 and tk2.code(4031) == b"\xcf\xfe"
          and tk2.code(2048) == b"\xba\xf5",
          "kanji tier = B0A1..BAF4 (cells 1024-2047), with the second block ..CFFE (4031)")
    check(0xA5 in tk.leads and 0xB0 in tk.leads and 0xCF in tk.leads and tk.tier_of(0xC9 + 0x80) == PAIR
          and tk.code(0xC9 + 0x80) == b"\xa5\xca" and t.code(0xE9 + 0x80) == b"\xe9" and t.code(0xC9 + 0x80) == b"\xc9",
          "unlocked: the cell of É (a lead now) is reached by A5CA and counts as a pair cell")
    check(all(a2.glyph(tt.code(c) + b"\xff", 0).cell == c and a2.glyph(tt.code(c) + b"\xff", 0).length == len(tt.code(c))
              for tt, a2 in ((tk, ak), (tk2, ak2)) for c in tt.all_codes if tt.tier_of(c) != SINGLE),
          "every two-byte code of the unlocked tiers reads back to its cell, whatever byte follows")
    check(all(battle_first_ok(tk2.code(c)) for c in tk2.cells(KANJI)), "a kanji-row code may start a battle section")
    # mono: a full-width script draws the same in every tier
    gm = GlyphSet("mono")
    gm.bind(ak, "0" * 64)
    names = [f"u:{i}" for i in range(260)]
    for i, k in enumerate(names):
        gm.add(Glyph(k, box(2 + i % 3, 14 + i % 5, 3, 19)))
    gm.allocate(tk, names, mono=True)
    by_tier = Counter(s["tier"] for s in gm.slots.values())
    check(by_tier == {PAIR: 184, FIXED: 65, KANJI: 11} and gm.slots[names[-1]]["cell"] == 1034,
          f"allocation fills the pair and fixed cells first, the kanji rows last: {dict(by_tier)}")
    fm = blank_font()
    gm.apply(fm)
    mk = adr.unlocked("kanji").measurer(fm.metrics, han=True, prop=True, xx1=8)
    check(gm.verify(fm, ak) == [] and all(gm.advance(k) == FIXED_ADVANCE for k in names)
          and all(mk.width(gm.code_bytes(k)) == FIXED_ADVANCE for k in names),
          "mono: every glyph advances 19 in every tier (pair (1, 17) in a proportional cell); verify passes")
    # a joining glyph in a fixed-width cell: its joining stroke is drawn on to the drawn edge
    stroke = blank()
    for yy in (16, 17):
        for xx in range(4, 10):
            stroke[yy][xx] = 3                       # a 6 px stroke
    for yy in range(6, 18):
        stroke[yy][9] = 3                            # with a stem at its right end
    c0 = centred(stroke)
    lo0, hi0 = ink_bounds(c0)
    both = wide_image(stroke, "lr", [[16, 17], [16, 17]])
    left_only = wide_image(stroke, "l", [[16, 17], []])
    no_rows = wide_image(stroke, "r")
    check(wide_image(stroke) == c0 and wide_image(stroke, "") == c0
          and all(both[yy][xx] == 3 for yy in (16, 17) for xx in range(0, WIDE_DRAWN))
          and all(both[yy][xx] == c0[yy][xx] for yy in range(CELL_H) if yy not in (16, 17) for xx in range(CELL_W))
          and all(both[yy][WIDE_DRAWN] == 0 for yy in range(CELL_H))
          and ink_bounds(left_only) == (0, hi0) and left_only[16][0] == 3 and left_only[10][0] == 0
          and all(no_rows[yy][WIDE_DRAWN - 1] == 3 for yy in range(6, 18)),
          "wide_image: a joining glyph in a fixed-width cell has its joining stroke drawn on to columns 0 and 18 "
          "on the rows of the join only (a stem at the edge is not smeared); a glyph that does not join is centred")
    gw = GlyphSet()
    gw.add(Glyph("k:join", stroke))
    gw.add(Glyph("k:lone", stroke))
    tw = Tiers(adr)
    gw.allocate(tw, ["k:join", "k:lone"], prefer=FIXED, tight={"k:join": "lr", "k:lone": ""},
                join_rows={"k:join": [[16, 17], [16, 17]]})
    fw = blank_font()
    gw.apply(fw)
    sj, sl = gw.slots["k:join"], gw.slots["k:lone"]
    check(sj["tier"] == FIXED and sj.get("tight") == "lr" and sj.get("rows") == [[16, 17], [16, 17]]
          and "tight" not in sl and fw.cell(sj["cell"]) == both and fw.cell(sl["cell"]) == c0
          and GlyphSet.from_json(gw.to_json()).slots["k:join"].get("rows") == [[16, 17], [16, 17]],
          "a joining glyph placed in a fixed cell keeps its sides and join rows in the glyphset, and its cell "
          "holds the extended image; the one beside it that does not join is centred")
    same_img = all(fm.cell(s["cell"] + PROP_CELL_SHIFT) == fm.cell(s["cell"]) == centred(gm.glyphs[k].bitmap)
                   for k, s in gm.slots.items() if s["tier"] not in WIDE_TIERS)
    check(same_img and all(fm.cell(s["cell"]) == centred(gm.glyphs[k].bitmap) for k, s in gm.slots.items()),
          "mono: a proportional cell's image is the centred glyph, the same picture a fixed cell holds")
    back_m = GlyphSet.from_json(gm.to_json())
    check(back_m.unlock == "kanji" and back_m.addressing() == ak and back_m.slots == gm.slots
          and "unlock" not in json.loads(GlyphSet("x").to_json()),
          "glyphset.json keeps the unlock (and holds no such key for the retail executable)")
    try:
        g3 = GlyphSet()
        for i in range(248):
            g3.add(Glyph(f"u:{i}", box(3, 9)))
        g3.allocate(Tiers(adr), list(g3.glyphs))
        check(False, "more glyphs than cells is refused as 'out of font cells'")
    except GlyphError as e:
        check(str(e).startswith("out of font cells: 1 glyph(s) got no cell"),
              "one glyph more than the retail executable's cells: 'out of font cells: 1 glyph(s) got no cell'")
    try:
        gm.bind(adr)
        check(False, "a glyphset made for an unlock is not bound to another")
    except GlyphError:
        check(True, "a glyphset made for an unlock is not bound to the retail addressing")
    # the patches: every old word checked first
    exe0 = fontmod._sites_elf()
    exe1, rep1 = apply_patches(exe0, unlock_patches("kanji"))
    exe2, rep2 = apply_patches(exe0, unlock_patches("kanji2"))
    check(applied_unlock(exe0) == "none" and applied_unlock(exe1) == "kanji" and applied_unlock(exe2) == "kanji2"
          and len(rep1) == 2 and len(rep2) == 4 and fontmod.unpatched(exe2) == exe0,
          "apply_patches: kanji = 2 sites, kanji2 = 4; applied_unlock reads the state back; unpatched undoes it")
    exe12, rep12 = apply_patches(exe1, unlock_patches("kanji2"))
    check(exe12 == exe2 and sum("already" in r for r in rep12) == 2, "kanji2 on a kanji executable patches the other two sites")
    dmg = bytearray(exe0)
    dmg[0x1000 + 0x194DD0 - (0x194DD0 & ~0xFFF) + 8] ^= 1
    try:
        apply_patches(bytes(dmg), unlock_patches("kanji2"))
        check(False, "a site that holds other bytes refuses the whole set")
    except GlyphError as e:
        check("0x194dd8" in str(e) and "expected" in str(e), "a site that holds other bytes refuses the whole set, "
                                                              "naming the word")
    try:
        apply_patches(b"\x7fELF" + bytes(64), unlock_patches("kanji"))
        check(False, "another file is refused")
    except GlyphError:
        check(True, "a file that is not the executable is refused")
    lat = adr
    check(gate_changes(lat, b"caf\xc9\xe9") and gate_changes(lat, b"\xa5\xb0x") and not gate_changes(lat, b"caf\xe9 \xc9t\xa4\xa5")
          and not gate_changes(lat, b"slot \xa3\xb0.") and gate_changes(lat, b"\xa3\xb0\xa3\xb1"),
          "gate_changes: a lone A5 or B0-CF byte before a byte A1-FE is what the unlock reads differently")

    # allocation and apply on a blank font
    gs = GlyphSet("test")
    gs.bind(adr, "0" * 64)
    gs.add(Glyph("u:a", box(3, 9)))                       # 7 px
    gs.add(Glyph("u:b", box(0, 4)))                       # starts at column 0: moved to 1
    gs.add(Glyph("u:w", box(0, 19)))                      # 20 px: fixed only
    gs.add(Glyph("u:s", blank(), advance_hint=9))         # a blank glyph
    gs.add(Glyph("u:f", box(5, 8)))                       # a battle section's first glyph
    gs.add(Glyph("u:l", box(2, 6)))                       # size-limited
    t3 = Tiers(adr)
    gs.allocate(t3, ["u:a", "u:b", "u:w", "u:s", "u:l", "u:f"], limited={"u:l", "u:f"}, battle_first={"u:f"},
                prefer=PAIR)
    sl = gs.slots
    check(sl["u:w"]["tier"] == FIXED and sl["u:a"]["tier"] == PAIR and sl["u:l"]["tier"] == SINGLE,
          "a 20 px glyph goes to fixed, prefer=pair is followed, a size-limited glyph gets a single byte")
    check(sl["u:f"]["tier"] == SINGLE and battle_first_ok(gs.code_bytes("u:f")) and gs.code_bytes("u:f")[0] >= 0xA1,
          f"a battle section-first glyph never gets 80-A0 (got {sl['u:f']['bytes']})")
    check(sl["u:b"]["left"] == 1 and sl["u:b"]["right"] == 5 and sl["u:s"]["left"] == 1 and sl["u:s"]["right"] == 7,
          "ink at column 0 moves to left 1; a blank glyph gets left 1 and the shaper's advance (9 = 7 - 1 + 3)")
    try:
        g2 = GlyphSet()
        g2.add(Glyph("u:w", box(0, 19)))
        g2.allocate(Tiers(adr), ["u:w"], prop_only=True)
        check(False, "--prop-only refuses a glyph wider than 18 px")
    except GlyphError as e:
        check("prop-only" in str(e), "--prop-only refuses a glyph wider than 18 px")
    # tight sides: a joining side has its ink on the drawn edge (left - 1 or right + 1),
    # a side that does not join keeps its blank column
    j8 = Glyph("u:j", box(1, 8))                          # 8 px
    pm = {sd: GlyphSet._prop_metrics(j8, sd) for sd in ("", "l", "r", "lr")}
    check(pm[""] == (1, 8, "") and pm["l"] == (2, 8, "l") and pm["r"] == (1, 7, "r") and pm["lr"] == (2, 7, "lr")
          and GlyphSet._prop_metrics(j8, True) == pm["lr"],
          f"per-side metrics of an 8 px glyph: none {pm['']}, left {pm['l']}, right {pm['r']}, both {pm['lr']}")
    check([r - l + 3 for l, r, _ in pm.values()] == [10, 9, 9, 8],
          "advance 10 / 9 / 9 / 8: one column less for each joining side")
    tg8 = GlyphSet("tight")
    tg8.bind(adr, "0" * 64)
    for k, (a0, a1) in {"u:init": (1, 8), "u:alef": (1, 3), "u:medi": (2, 9), "u:fina": (1, 6),
                        "u:lig": (0, 19), "u:lig1": (0, 18)}.items():
        tg8.add(Glyph(k, box(a0, a1)))
    want_sides = {"u:init": "l", "u:medi": "lr", "u:fina": "r", "u:lig": "lr", "u:lig1": "r"}
    tg8.allocate(Tiers(adr), list(tg8.glyphs), tight=dict(want_sides))
    f8 = blank_font()
    tg8.apply(f8)
    drawn = {}
    for k, sl8 in tg8.slots.items():
        img = f8.ink_bounds(sl8["cell"] + PROP_CELL_SHIFT) if sl8["tier"] != FIXED else None
        drawn[k] = (img, (sl8["left"] - 1, sl8["right"] + 1))
    check(all(drawn[k][0][0] == drawn[k][1][0] for k in ("u:init", "u:medi", "u:lig"))
          and all(drawn[k][0][1] == drawn[k][1][1] for k in ("u:fina", "u:medi", "u:lig", "u:lig1"))
          and drawn["u:alef"][0][0] == drawn["u:alef"][1][0] + 1 and drawn["u:alef"][0][1] == drawn["u:alef"][1][1] - 1
          and drawn["u:init"][0][1] == drawn["u:init"][1][1] - 1 and drawn["u:fina"][0][0] == drawn["u:fina"][1][0] + 1
          and "tight" not in tg8.slots["u:alef"],
          "a joining side's ink reaches the drawn edge column; a non-joining side (alef, init's right, "
          "fina's left) keeps one blank column")
    check(tg8.slots["u:lig"]["tier"] != FIXED and tg8.slots["u:lig1"]["tier"] != FIXED
          and tg8.verify(f8, adr) == [],
          "a 20 px ligature tight on both sides and a 19 px one tight on one side stay proportional; verify passes")
    base = blank_font()
    f = blank_font()
    gs.apply(f)
    want = set()
    for s in sl.values():
        want.add(s["cell"])
        if s["tier"] != FIXED:
            want.add(s["cell"] + PROP_CELL_SHIFT)
    got = changed_cells(base, f)
    pairs = {i for i in range(384) if base.metrics[i] != f.metrics[i]}
    check(got <= want and pairs == {s["cell"] for s in sl.values() if s["tier"] != FIXED},
          f"apply changes only the allocated cells, their +576 images and their pairs ({len(got)} cells, {len(pairs)} pairs)")
    check(gs.verify(f, adr) == [], "verify passes: codes, drawn cells and advances")
    m = adr.measurer(f.metrics, han=True, prop=True, xx1=8)
    check(m.width(gs.code_bytes("u:a")) == 7 + 2 and m.width(gs.code_bytes("u:w")) == 19,
          "Measurer: proportional advance = right - left + 3 (ink 7 -> 9), fixed advance 19")
    f2 = blank_font()
    f2.set_metrics(sl["u:a"]["cell"], 1, 1)
    check(any("width function" in p or "pair" in p for p in gs.verify(f2, adr)), "verify notices a font without the glyphs")
    # persistence and extend
    back = GlyphSet.from_json(gs.to_json())
    check(back.slots == gs.slots and back.glyphs["u:a"].bitmap == gs.glyphs["u:a"].bitmap
          and back.addressing() == adr and back.glyphs["u:s"].advance_hint == 9, "glyphset.json round trip")
    back.add(Glyph("u:z", box(4, 10)))
    back.allocate(Tiers(adr), ["u:z", "u:a"])
    check(all(back.slots[k] == gs.slots[k] for k in gs.slots) and "u:z" in back.slots
          and back.slots["u:z"]["cell"] not in {s["cell"] for s in gs.slots.values()},
          "extending keeps every existing slot and takes a free cell")
    # TrueType path: a font built in code
    try:
        require_shaping()
    except GlyphError as e:
        check(False, str(e))
        print("self-test FAILED")
        return 1
    with tempfile.TemporaryDirectory() as td:
        ttf = Path(td) / "kittest.ttf"
        build_test_ttf(ttf)
        r = TTFRenderer(ttf)
        shaped = r.shape("אבג", "rtl")
        gids = [g[0] for g in shaped]
        names = [r.gid_name(g) for g in gids]
        check(names == ["wide", "tri", "sq"], f"HarfBuzz shapes right-to-left into visual order: {names}")
        gl = {r.gid_name(g): r.render_gid(g) for g in gids}
        check(gl["sq"].ink_width in (9, 10) and gl["sq"].bounds[0] == 1 and gl["wide"].ink_width > 18,
              f"rasterised: square {gl['sq'].ink_width} px from column 1, bar {gl['wide'].ink_width} px")
        wb = gl["wide"]
        check(wb.narrowed < 1.0 and wb.cut == 0 and wb.bounds[0] == 1 and wb.bounds[1] <= CELL_W - 1
              and gl["sq"].narrowed == 1.0 and gl["sq"].cut == 0,
              f"a glyph wider than the cell (21.6 px) is drawn at {wb.narrowed:.0%} of its width into columns "
              f"{wb.bounds[0]}..{wb.bounds[1]}, nothing cut; the square is drawn as it is")
        cut_wide = r.raster([(gids[0], 0.0, 0.0)], x_origin=1.0)
        check(r.last_cut > 0 and ink_bounds(cut_wide)[1] == CELL_W - 1,
              f"with a fixed origin the same bar would lose {r.last_cut} px past the cell's edge (counted)")
        tall = r.render_gid(r.shape("ד")[0][0])
        check(tall.cut > 0 and tall.clipped, f"a glyph taller than the cell is counted as cut ({tall.cut} px outside)")
        rows = [y for y in range(CELL_H) if any(gl["sq"].bitmap[y])]
        check(rows[-1] == 18, f"baseline 19: ink ends on row 18 like retail capitals (rows {rows[0]}-{rows[-1]})")
        tg = GlyphSet(r.name)
        tg.bind(adr)
        for g in gl.values():
            tg.add(g)
        tg.allocate(Tiers(adr), [g.key for g in gl.values()])
        tf = blank_font()
        tg.apply(tf)
        check(tg.slots[gl["wide"].key]["tier"] == FIXED and tg.slots[gl["sq"].key]["tier"] == SINGLE
              and tg.verify(tf, adr) == [], "TrueType glyphs allocated (bar -> fixed), applied and verified")
    print("self-test", "passed" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        sys.exit(self_test())
    print(__doc__)
