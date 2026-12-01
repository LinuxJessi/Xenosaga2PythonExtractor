"""playtest.py — see a translated line in the game: PCSX2 + the patched disc + a checkpoint (Episode II).

The editor's "Play in PCSX2" button ends here. It starts PCSX2 on the patched
copy that Build wrote, already at the place where the line is shown, so the
translator sees the result in a few seconds instead of playing up to it.
(Ported from the Episode III kit's playtest.py; only the "game adapter"
section below differs.)

How it gets there
-----------------
A PCSX2 save state (``.p2s``) is a zip of the whole machine; ``eeMemory.bin``
is the game's 32 MB of RAM. A state taken on the retail disc holds the retail
text that was in RAM at that moment, so a state alone never shows a new
translation. Two things fix that:

1. **Checkpoints from before the text loads.** The kit keeps a library of
   states (``PCSX2 checkpoints/<serial>/`` next to the retail image), each
   tagged with the disc and the place number (``gameWork.mapId``). For the
   line being tested the kit looks for its text object in each checkpoint's
   RAM, in the order they were taken: the newest checkpoint WITHOUT it that
   comes right before one WITH it is the place just before the scene loads.
   From there the game reads the scene from the patched disc itself.
2. **The state is brought up to date with the patched disc** (a copy; the
   checkpoint is never changed):
   * the archive directories XENOSAGA.00 and XENOSAGA.10 / .20 sit verbatim
     in RAM for the whole run: ``xglCdArcInit`` reads them to WorkEnd,
     0xB00000 (XENOSAGA.00, 53 sectors) and 0xB1A800 (the story group's,
     3 sectors reserved) (upstream decomp, documentation/architecture/
     files-and-resources.md; seen at those addresses in a USA Disc 1 state,
     2026-11-30). The game finds every file through them, so they are
     replaced by the patched disc's; without this a grown object is read at
     its old size or place;
   * changed bytes of the boot executable are written where RAM still holds
     the retail bytes;
   * a changed text object that is ALREADY in RAM is swapped in place when that
     is safe: the whole object when RAM holds it verbatim together with the
     rest of its last disc sector (the loader reads whole sectors), or when it
     sits in its known fixed buffer (``MainMenu.txd`` in the 16 KB
     ``menuMainTxdBuffer`` at 0x6A5BC0, ``Tutorial.txd`` in the 8 KB
     ``menuTutorialTxdBuffer`` at 0x6A9BC0: upstream decomp symbols), else
     each changed run of equal length whose surroundings are found exactly
     once (the place script and its ``.sbl`` library are linked in
     ``mapSceneScriptBuffer`` and so are never swapped whole).
   Whatever could not be swapped is listed, so the translator knows to leave
   the area and come back, or to record a checkpoint earlier.

Making checkpoints
------------------
* **Record while playing**: with PINE on (PCSX2 Settings > Advanced), the kit
  watches the place number ``gameWork.mapId`` (``0x002B5DA8``: ``gameWork``
  at 0x2B5D90 + 0x18, upstream decomp) and saves a checkpoint each time a new
  place has settled. The translator plays normally once; the library fills.
* **Checkpoint now**: one state, on demand.
* **Import**: states saved with PCSX2's own slots (F1) for this game are
  copied in.
States are never shipped with the kit or a patch: they hold the game's code.

    python3 playtest.py list    --iso DISC.iso
    python3 playtest.py import  --iso DISC.iso [--from SSTATES_DIR]
    python3 playtest.py play    --iso DISC.iso --built OUT.iso [--row ID] [--checkpoint FILE] [--dry-run]
    python3 playtest.py record  --iso DISC.iso
    python3 playtest.py points  --iso DISC.iso [--out docs/LOAD-POINTS.md]
    python3 playtest.py selftest
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import zipfile
import zlib
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# ===========================================================================
# game adapter: the only Episode II-specific part. The XS1/XS3 kits carry the
# same module with this section changed.
# ===========================================================================

GAME = "Xenosaga Episode II"
MAP_ID_ADDR = 0x002B5DA8          # gameWork.mapId (gameWork 0x2B5D90 + 0x18, upstream decomp): the place number
INDEX_NAMES = {0: "XENOSAGA.00", 1: "XENOSAGA.10", 2: "XENOSAGA.20"}
# known fixed buffers (upstream decomp symbols): object -> (RAM address, size)
KNOWN_BUFFERS = {"yosikawa\\mainmenu.txd": (0x006A5BC0, 0x4000),      # menuMainTxdBuffer
                 "yosikawa\\tutorial.txd": (0x006A9BC0, 0x2000)}      # menuTutorialTxdBuffer


# Starting the game straight in a place (upstream decomp: src/main/control_entry.c
# main(), src/ov02/title.c Title(), src/main/game_data.c Game()): main() calls
# Title() (OV02, 0xA815F0, resident from boot: the executable carries OV02 as its
# third segment) and runs what it returns, overlay number in the top byte
# (ONE_OVERLAY + Game = 0x011D6070). New Game calls TitleGameInit() (0xA81C38),
# sets gameWork.nextMap (0x2B5DA4) to 7001 and loadStage to 0; the developers'
# unreachable cursor-4 arm does the same with menuRequestLoad() and map 10. Game()
# then loads the place with mapSceneScriptLoad(gameWork.nextMap, 1) (call at
# 0x1D63A8; the argument is loaded by "lw a0,0x14(v0)" at 0x1D6394), which reads
# cf\scNNNN.sb + cf\<lang>\scNNNNl and makes NNNN the current place. 7001 makes
# GameSynopsis / GameSynopsisCrossfadeWait skip the story picture and its "press
# Start" wait. The kit writes, while the logos play: "addiu a0,zero,N" over that
# lw, and over Title()'s entry a stub that does what the cursor-4 arm and New Game
# do (font 1 reload as Title does, menuRequestLoad, TitleGameInit, nextMap 7001,
# loadStage 0) and returns ONE_OVERLAY + Game. The game skips the title and loads
# place N; once gameWork.mapId == N both are put back.
TITLE_FN, TITLE_FIRST = 0x00A815F0, 0x27BDFF80      # Title(); its first instruction (addiu sp,sp,-0x80)
GAME_MAP_ARG, GAME_MAP_ARG_WORD = 0x001D6394, 0x8C440014   # Game(): lw a0,0x14(v0) = gameWork.nextMap
NEXT_MAP_ADDR = 0x002B5DA4        # gameWork.nextMap (+0x14)
MAP_ID_NEW_GAME = 7001
_XGL_FONT_LOAD, _XGL_SLEEP, _XGL_CD_PENDING = 0x00198F80, 0x00194890, 0x0019C308
_MENU_REQUEST_LOAD, _TITLE_GAME_INIT, _GAME = 0x00228560, 0x00A81C38, 0x001D6070


def _jal(addr: int) -> int:
    return 0x0C000000 | (addr >> 2) & 0x03FFFFFF


TITLE_STUB = (
    0x27BDFFF0, 0xAFBF0000,                       # addiu sp,sp,-16; sw ra,0(sp)
    0x24040001, _jal(_XGL_FONT_LOAD), 0x24050001,  # xglFontLoad(1, CD_NOTIFY_DUMMY)
    _jal(_XGL_SLEEP), 0x00000000,                  # wait: xglSleep()
    _jal(_XGL_CD_PENDING), 0x00000000,             # while (xglCdServiceIfPending())
    0x1440FFFB, 0x00000000,
    _jal(_MENU_REQUEST_LOAD), 0x00000000,          # menuRequestLoad()
    _jal(_TITLE_GAME_INIT), 0x00000000,            # TitleGameInit()
    0x3C01002B, 0x24020000 | MAP_ID_NEW_GAME,      # gameWork.nextMap = 7001
    0xAC225DA4, 0xA4205D96,                        # ; gameWork.loadStage = 0
    0x8FBF0000, 0x27BD0010,                        # lw ra; addiu sp,sp,16
    0x3C020000 | (0x01000000 + _GAME) >> 16, 0x03E00008,   # return ONE_OVERLAY + Game
    0x34420000 | (_GAME & 0xFFFF),
)


def map_of_row(rid: str) -> Optional[int]:
    """The place a scene line belongs to: ``txt:0:cf/en/sc1010.sbl:0004`` -> 1010 (None for menus etc.)."""
    m = re.match(r"^txt:\d+:cf/[a-z]+/sc(\d{4})\.sbl:", rid or "")
    return int(m.group(1)) if m and int(m.group(1)) > 0 else None


def map_valid(mp: int) -> bool:
    """A place number is up to four decimal digits; 0 and -1 mean none (title, between places)."""
    return 0 < mp < 10000


def map_label(mp) -> str:
    return f"place {mp}" if mp else ""


def _norm(path: str) -> str:
    return path.replace("/", "\\").lstrip("\\").lower()


def object_of_row(rid: str) -> Optional[str]:
    """``txt:0:cf/en/sc1010.sbl:0004`` -> ``cf\\en\\sc1010.sbl`` (txfam_txt.row_id);
    ``exe:OV01.OVL:00a9b338`` -> ``ov01.ovl``; a boot-program row -> None (the
    executable is brought up to date as a whole)."""
    m = re.match(r"^txt:\d+:(.+):[^:]*$", rid or "")
    if m:
        return _norm(m.group(1))
    m = re.match(r"^exe:([^:]+):[0-9a-fA-F]+$", rid or "")
    if m and m.group(1) != "BOOT":
        return _norm(m.group(1))
    return None


class DiscView:
    """What playtest needs from one image: indexes, boot executable, text objects."""

    def __init__(self, iso: str):
        from chains import ChainReader, available_chains, disc_number
        from iso9660 import IsoImage
        from toc import parse_toc
        self.path = str(iso)
        self.iso = IsoImage(Path(iso))
        self.number = disc_number(self.iso)
        self.boot = self.iso.boot_elf_name() or ""
        self.readers = {c: ChainReader(self.iso, c) for c in available_chains(self.iso)}
        self.entries = {}
        for c, r in self.readers.items():
            for e in parse_toc(bytes(r.toc_bytes()), INDEX_NAMES.get(c, "")):
                self.entries.setdefault(_norm(e.path), (c, e))

    def close(self):
        self.iso.close()

    def serial(self) -> str:
        """``SLUS_208.92`` -> ``SLUS-20892`` (how PCSX2 names its state files)."""
        return self.boot.replace("_", "-").replace(".", "")

    def indexes(self) -> Dict[str, bytes]:
        return {INDEX_NAMES.get(c, f"index{c}"): bytes(r.toc_bytes()) for c, r in self.readers.items()}

    def story_index(self) -> bytes:
        """The disc's own story-group directory (XENOSAGA.10 or .20): what tells states apart."""
        return next((bytes(r.toc_bytes()) for c, r in self.readers.items() if c), b"")

    def elf(self) -> bytes:
        return bytes(self.iso.read_file(self.boot)) if self.boot else b""

    def _root(self, obj: str) -> Optional[str]:
        return next((n for n, f in self.iso.files.items() if not f.is_dir and n.lower() == obj), None)

    def has(self, obj: str) -> bool:
        obj = _norm(obj)
        return obj in self.entries or self._root(obj) is not None

    def read(self, obj: str) -> bytes:
        obj = _norm(obj)
        if obj in self.entries:
            import arx
            c, e = self.entries[obj]
            data = self.readers[c].read(e.byte_offset, e.size)
            return bytes(arx.decompress(data) if e.compressed else data)
        return bytes(self.iso.read_file(self._root(obj)))

    def sector_tail(self, obj: str) -> bytes:
        """The bytes after the object up to the end of its last sector, as on the disc."""
        obj = _norm(obj)
        if obj not in self.entries:
            return b""
        c, e = self.entries[obj]
        if e.compressed:
            return b""
        end = -(-e.size // 2048) * 2048
        return bytes(self.readers[c].read(e.byte_offset + e.size, end - e.size)) if end > e.size else b""

    def text_objects(self) -> Dict[str, bytes]:
        """Every text object textpack handles, and the overlays (their strings are edited in place)."""
        import textpack
        out = {}
        for _chain, e, _kind, _stored, data, _slot, _sizes in textpack._objects(self.iso):
            out.setdefault(_norm(e.path), bytes(data))
        for n, f in self.iso.files.items():
            if not f.is_dir and "\\" not in n and n.upper().endswith(".OVL"):
                out[_norm(n)] = bytes(self.iso.read_file(n))
        return out


def retail_pair(iso: str) -> List[str]:
    """The editor works on one disc at a time (one project, one patched image)."""
    return [str(Path(iso).expanduser().resolve())]


def store_dir(retail_iso: str) -> Path:
    """``PCSX2 checkpoints/<serial>/`` next to the retail image: the USA and Japan
    discs of Episode II often share one folder, so each serial keeps its own library."""
    v = DiscView(retail_iso)
    try:
        serial = v.serial() or "unknown"
    finally:
        v.close()
    return Path(retail_iso).resolve().parent / STORE_NAME / serial


# ===========================================================================
# .p2s: read and rewrite PCSX2 save states (zip, entries zstd = method 93)
# ===========================================================================

ZSTD = 93


def _zstd():
    try:
        import zstandard
    except ImportError as e:            # a required dependency (requirements.txt): no fallback
        raise RuntimeError("the zstandard package is missing (python -m pip install -r requirements.txt)") from e
    return zstandard


def _raw_entry(f, info: zipfile.ZipInfo) -> bytes:
    f.seek(info.header_offset)
    h = f.read(30)
    if h[:4] != b"PK\x03\x04":
        raise ValueError(f"{info.filename}: bad local header")
    n, m = struct.unpack("<HH", h[26:30])
    f.seek(info.header_offset + 30 + n + m)
    return f.read(info.compress_size)


def state_read(path, name: str = "eeMemory.bin") -> bytes:
    """One entry of a save state, decompressed."""
    with zipfile.ZipFile(path) as z, open(path, "rb") as f:
        info = z.getinfo(name)
        raw = _raw_entry(f, info)
    if info.compress_type == ZSTD:
        return _zstd().ZstdDecompressor().decompress(raw, max_output_size=info.file_size)
    if info.compress_type == zipfile.ZIP_STORED:
        return raw
    if info.compress_type == zipfile.ZIP_DEFLATED:
        return zlib.decompress(raw, -15)
    raise ValueError(f"{name}: compression method {info.compress_type} is not known")


def state_version(path) -> str:
    """The PCSX2 version that wrote a state (``v2.9.175``), from ``PCSX2 Savestate Version.id``."""
    try:
        with zipfile.ZipFile(path) as z:
            b = z.read("PCSX2 Savestate Version.id")
        return b[4:].split(b"\0")[0].decode("ascii", "replace")
    except (OSError, KeyError, zipfile.BadZipFile):
        return ""


def pcsx2_version(exe: Optional[str]) -> str:
    """``v2.9.175`` from the app bundle / folder name, or '' when it does not say."""
    m = re.search(r"v?(\d+\.\d+\.\d+)", str(exe or ""))
    return "v" + m.group(1) if m else ""


def state_write(src, dst, replace: Dict[str, bytes]) -> None:
    """Copy a save state, replacing some entries (recompressed with zstd); every
    other entry is copied byte for byte, still compressed."""
    zs = _zstd()
    tmp = Path(str(dst) + ".partial")
    central = []
    with zipfile.ZipFile(src) as z, open(src, "rb") as f, open(tmp, "wb") as out:
        for info in z.infolist():
            name = info.filename.encode("utf-8")
            if info.filename in replace:
                data = replace[info.filename]
                method, crc, usize = ZSTD, zlib.crc32(data) & 0xFFFFFFFF, len(data)
                raw = zs.ZstdCompressor(level=3).compress(data)
            else:
                raw = _raw_entry(f, info)
                method, crc, usize = info.compress_type, info.CRC, info.file_size
            flags = info.flag_bits & ~0x08            # sizes in the header, no data descriptor
            dt = info.date_time
            dtime = (dt[3] << 11) | (dt[4] << 5) | (dt[5] // 2)
            ddate = ((dt[0] - 1980) << 9) | (dt[1] << 5) | dt[2]
            off = out.tell()
            ver = 63 if method == ZSTD else 20
            out.write(struct.pack("<4s5H3I2H", b"PK\x03\x04", ver, flags, method, dtime, ddate,
                                  crc, len(raw), usize, len(name), 0) + name)
            out.write(raw)
            central.append(struct.pack("<4s6H3I5H2I", b"PK\x01\x02", ver, ver, flags, method, dtime, ddate,
                                       crc, len(raw), usize, len(name), 0, 0, 0, 0,
                                       info.external_attr, off) + name)
        cd = out.tell()
        for c in central:
            out.write(c)
        out.write(struct.pack("<4s4H2IH", b"PK\x05\x06", 0, 0, len(central), len(central),
                              out.tell() - cd, cd, 0))
    os.replace(tmp, dst)


# ===========================================================================
# RAM: where the disc's data sits, and bringing it up to date
# ===========================================================================

def find_all(mem: bytes, needle: bytes, limit: int = 3) -> List[int]:
    out, i = [], mem.find(needle)
    while i >= 0 and len(out) < limit:
        out.append(i)
        i = mem.find(needle, i + 1)
    return out


def find_whole(mem: bytes, data: bytes) -> List[int]:
    """Every place RAM holds ``data`` verbatim (found by its head, then compared)."""
    head = data[:64]
    return [p for p in find_all(mem, head, 8) if mem[p:p + len(data)] == data]


def _runs(old: bytes, new: bytes) -> List[Tuple[int, int]]:
    """Byte runs [i, j) where two equal-length buffers differ."""
    out, i, n = [], 0, len(old)
    while i < n:
        if old[i] == new[i]:
            i += 1
            continue
        j = i
        while j < n and old[j] != new[j]:
            j += 1
        out.append((i, j))
        i = j
    return out


def _common_prefix(mem: bytes, p: int, data: bytes) -> int:
    """How many leading bytes of ``data`` RAM holds at ``p``."""
    n, step = 0, 4096
    while n < len(data):
        a, b = mem[p + n:p + n + step], data[n:n + step]
        if a == b:
            n += len(b)
            continue
        for k in range(min(len(a), len(b))):
            if a[k] != b[k]:
                return n + k
        return n + min(len(a), len(b))
    return n


def hunks(old: bytes, new: bytes) -> List[Tuple[int, int, int, int]]:
    """The changed runs between two versions of an object: (i1, i2, j1, j2)."""
    sm = difflib.SequenceMatcher(None, old, new, autojunk=False)
    return [(i1, i2, j1, j2) for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != "equal"]


CONTEXT = 16


def _needle(old: bytes, i1: int, i2: int) -> Tuple[bytes, int]:
    a = max(0, i1 - CONTEXT)
    return old[a:min(len(old), i2 + CONTEXT)], i1 - a


def resident(mem: bytes, old: bytes, hs: List[Tuple[int, int, int, int]]) -> bool:
    """Is the retail version of this object (its changed parts) in RAM?"""
    if hs:
        for i1, i2, _j1, _j2 in hs[:12]:
            nd, _ = _needle(old, max(i1, 0), max(i2, i1 + 8))
            if len(nd) >= 24 and mem.find(nd) >= 0:
                return True
        return False
    return bool(find_whole(mem, old))


class Change:
    """Everything a patched disc changes against the retail disc, for one disc."""

    def __init__(self, number: int, serial: str, built_iso: str):
        self.number, self.serial, self.built_iso = number, serial, built_iso
        self.indexes: Dict[str, Tuple[bytes, bytes]] = {}
        self.elf: Optional[Tuple[bytes, bytes]] = None
        self.objects: Dict[str, dict] = {}          # path -> {old, new, old_tail, new_tail, hunks}


def disc_changes(retail_iso: str, built_iso: str, log: Callable[[str], None] = lambda m: None) -> Change:
    r, b = DiscView(retail_iso), DiscView(built_iso)
    try:
        ch = Change(r.number, r.serial(), built_iso)
        ri, bi = r.indexes(), b.indexes()
        for k in ri:
            if k in bi and bi[k] != ri[k]:
                ch.indexes[k] = (ri[k], bi[k])
        re_, be = r.elf(), b.elf()
        if re_ != be:
            ch.elf = (re_, be)
        ro, bo = r.text_objects(), b.text_objects()
        for k, old in ro.items():
            new = bo.get(k)
            if new is not None and new != old:
                ch.objects[k] = {"old": old, "new": new, "old_tail": r.sector_tail(k),
                                 "new_tail": b.sector_tail(k), "hunks": hunks(old, new)}
        log(f"disc {ch.number}: {len(ch.objects)} changed text object(s), "
            f"{len(ch.indexes)} changed index(es), executable {'changed' if ch.elf else 'unchanged'}")
        return ch
    finally:
        r.close()
        b.close()


def _elf_segments(elf: bytes) -> List[Tuple[int, int, int]]:
    """PT_LOAD segments of an ELF: (file offset, address, file size)."""
    if elf[:4] != b"\x7fELF":
        return []
    phoff, = struct.unpack_from("<I", elf, 0x1C)
    n, = struct.unpack_from("<H", elf, 0x2C)
    out = []
    for i in range(n):
        t, off, va, _pa, fs, _ms, _fl, _al = struct.unpack_from("<8I", elf, phoff + i * 32)
        if t == 1:
            out.append((off, va, fs))
    return out


def patch_ram(mem: bytearray, ch: Change, focus: Optional[str] = None) -> dict:
    """Bring a state's RAM up to date with the patched disc. -> report."""
    rep = {"indexes": [], "elf_runs": 0, "elf_skipped": 0, "swapped": [], "partly": [], "not_swapped": [],
           "focus_resident": None, "notes": []}
    # 1. disc indexes
    # (RAM keeps the records, not always the filler after them: every changed
    # byte must lie inside the part RAM holds verbatim)
    for name, (old, new) in ch.indexes.items():
        if len(new) != len(old):
            rep["notes"].append(f"{name} changed size; the copy in RAM was left alone")
            continue
        runs = _runs(old, new)
        done = 0
        for p in find_all(mem, old[:64], 8):
            n = _common_prefix(mem, p, old)
            if runs and runs[-1][1] <= n:
                for i, j in runs:
                    mem[p + i:p + j] = new[i:j]
                done += 1
        if done:
            rep["indexes"].append(name)
        else:
            rep["notes"].append(f"{name} is not in RAM in this state; the game reads it from the disc")
    # 2. boot executable, run by run, only where RAM still holds the retail bytes
    if ch.elf:
        old, new = ch.elf
        if len(old) == len(new):
            for off, va, fs in _elf_segments(old):
                so, sn = old[off:off + fs], new[off:off + fs]
                if so == sn:
                    continue
                for i, j in _runs(so, sn):
                    a = va + i
                    if a + (j - i) <= len(mem) and mem[a:a + (j - i)] == so[i:j]:
                        mem[a:a + (j - i)] = sn[i:j]
                        rep["elf_runs"] += 1
                    else:
                        rep["elf_skipped"] += 1
        else:
            rep["notes"].append("the executable changed size; RAM's copy was left alone")
    # 3. text objects already in RAM
    for path, o in ch.objects.items():
        old, new, hs = o["old"], o["new"], o["hunks"]
        is_res = resident(mem, old, hs)
        if path == focus:
            rep["focus_resident"] = is_res
        if not is_res:
            continue
        whole = find_whole(mem, old)
        cap = None
        if path in KNOWN_BUFFERS:
            addr, size = KNOWN_BUFFERS[path]
            if addr in whole:
                cap = size
        if whole and cap is None:
            p = whole[0]
            tail = o["old_tail"]
            if tail and mem[p + len(old):p + len(old) + len(tail)] == tail:
                cap = len(old) + len(tail)          # the loader read whole sectors into this buffer
            elif not tail:
                cap = len(old)
        if whole and cap is not None:
            blob = new + o["new_tail"]
            blob = blob[:cap] if len(new) <= cap else None
            if blob is not None:
                for p in whole:
                    mem[p:p + len(blob)] = blob
                rep["swapped"].append(path)
                continue
        done = left = 0
        for i1, i2, j1, j2 in hs:
            if i2 - i1 != j2 - j1:
                left += 1
                continue
            nd, k = _needle(old, i1, i2)
            at = find_all(mem, nd, 2)
            if len(at) == 1:
                mem[at[0] + k:at[0] + k + (i2 - i1)] = new[j1:j2]
                done += 1
            else:
                left += 1
        if done and not left:
            rep["swapped"].append(path)
        elif done:
            rep["partly"].append(path)
        else:
            rep["not_swapped"].append(path)
    return rep


# ===========================================================================
# checkpoint library
# ===========================================================================

STORE_NAME = "PCSX2 checkpoints"


class Store:
    """``PCSX2 checkpoints/<serial>/`` next to the retail image: the states and checkpoints.json."""

    def __init__(self, retail_iso: str):
        env = os.environ.get("PLAYTEST_STORE")           # tests: keep the library somewhere else
        self.dir = Path(env) if env else store_dir(retail_iso)
        self.index = self.dir / "checkpoints.json"
        self._lock = threading.Lock()
        self._res: Dict[tuple, bool] = {}

    def load(self) -> List[dict]:
        try:
            items = json.loads(self.index.read_text("utf-8")).get("checkpoints", [])
        except (OSError, ValueError):
            items = []
        items = [c for c in items if (self.dir / c.get("file", "")).is_file()]
        for c in items:
            if "pcsx2" not in c:
                c["pcsx2"] = state_version(self.dir / c["file"])
        return items

    def save(self, items: List[dict]) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.index.with_suffix(".tmp")
        tmp.write_text(json.dumps({"checkpoints": items}, indent=1, ensure_ascii=False), "utf-8")
        os.replace(tmp, self.index)

    def add(self, src: Path, how: str, label: str = "", move: bool = False,
            discs: Optional[Dict[int, bytes]] = None) -> Optional[dict]:
        """Copy (or move) one state in. -> the new entry, or None when it is already there."""
        with self._lock:
            items = self.load()
            sha = _sha1(src)
            if any(c.get("sha1") == sha for c in items):
                if move:
                    src.unlink(missing_ok=True)
                return None
            self.dir.mkdir(parents=True, exist_ok=True)
            mem = state_read(src)
            mp = struct.unpack_from("<i", mem, MAP_ID_ADDR)[0] if MAP_ID_ADDR else None
            mp = mp if mp is not None and map_valid(mp) else None
            disc = disc_of(mem, discs or {})
            taken = datetime.fromtimestamp(src.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            n = 1 + max([int(c["file"][:4]) for c in items if c.get("file", "")[:4].isdigit()] or [0])
            name = f"{n:04d}" + (f" {map_label(mp)}" if mp else "") + ".p2s"
            (shutil.move if move else shutil.copy2)(str(src), str(self.dir / name))
            ent = {"file": name, "taken": taken, "disc": disc, "map": mp, "label": label, "from": how, "sha1": sha,
                   "pcsx2": state_version(src)}
            items.append(ent)
            items.sort(key=lambda c: (c.get("taken", ""), c["file"]))
            self.save(items)
            return ent

    def remove(self, name: str) -> bool:
        with self._lock:
            items = self.load()
            keep = [c for c in items if c["file"] != name]
            if len(keep) == len(items):
                return False
            (self.dir / name).unlink(missing_ok=True)
            self.save(keep)
            return True

    def relabel(self, name: str, label: str) -> bool:
        with self._lock:
            items = self.load()
            for c in items:
                if c["file"] == name:
                    c["label"] = label[:120]
                    self.save(items)
                    return True
            return False

    def resident(self, ent: dict, path: str, old: bytes, hs) -> bool:
        key = (ent["sha1"], path, hashlib.sha1(old).hexdigest(), len(hs))
        if key not in self._res:
            self._res[key] = resident(state_read(self.dir / ent["file"]), old, hs)
        return self._res[key]


_SHA_CACHE: Dict[tuple, str] = {}


def _sha1(p: Path) -> str:
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def disc_signatures(retail_isos: List[str]) -> Dict[int, bytes]:
    """{disc number: the head of that disc's own story index} (what tells states apart)."""
    out = {}
    for iso in retail_isos:
        v = DiscView(iso)
        try:
            d = v.story_index()
            if d:
                out[v.number] = d[:256]
        finally:
            v.close()
    return out


def disc_of(mem: bytes, sigs: Dict[int, bytes]) -> int:
    for n, sig in sigs.items():
        if mem.find(sig) >= 0:
            return n
    return 0


# ===========================================================================
# PCSX2: where it is, where it keeps states, launching it
# ===========================================================================

def pcsx2_candidates() -> List[str]:
    out = []
    env = os.environ.get("PCSX2")
    if env:
        out.append(env)
    if sys.platform == "darwin":
        for base in ("/Applications", str(Path.home() / "Applications")):
            for app in sorted(Path(base).glob("PCSX2*.app"), reverse=True):
                exe = app / "Contents" / "MacOS"
                out += [str(p) for p in sorted(exe.glob("PCSX2*"))]
    elif sys.platform == "win32":
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", ""),
                     os.environ.get("LOCALAPPDATA", "")):
            if base:
                for p in Path(base).glob("PCSX2*/pcsx2-qt*.exe"):
                    out.append(str(p))
    else:
        for name in ("pcsx2-qt", "pcsx2", "PCSX2"):
            w = shutil.which(name)
            if w:
                out.append(w)
        for p in sorted(Path.home().glob("**/pcsx2*.AppImage"))[:4] if (Path.home() / "Applications").is_dir() else []:
            out.append(str(p))
    for name in ("pcsx2-qt", "pcsx2"):
        w = shutil.which(name)
        if w and w not in out:
            out.append(w)
    return [p for p in dict.fromkeys(out) if Path(p).exists()]


def pcsx2_datadir(exe: Optional[str] = None) -> Optional[Path]:
    """PCSX2's data folder (the one with inis/ and sstates/)."""
    if exe:
        d = Path(exe).resolve().parent
        if (d / "portable.ini").exists() or (d / "portable.txt").exists():
            return d
    if sys.platform == "darwin":
        c = [Path.home() / "Library" / "Application Support" / "PCSX2"]
    elif sys.platform == "win32":
        c = [Path.home() / "Documents" / "PCSX2", Path(os.environ.get("APPDATA", "")) / "PCSX2"]
    else:
        x = os.environ.get("XDG_CONFIG_HOME")
        c = ([Path(x) / "PCSX2"] if x else []) + [Path.home() / ".config" / "PCSX2",
                                                   Path.home() / ".var/app/net.pcsx2.PCSX2/config/PCSX2"]
    for d in c:
        if (d / "inis").is_dir() or (d / "sstates").is_dir():
            return d
    return None


def pcsx2_ini(data: Path) -> Dict[str, Dict[str, str]]:
    out: Dict[str, Dict[str, str]] = {}
    sec = ""
    try:
        for line in (data / "inis" / "PCSX2.ini").read_text("utf-8", "replace").splitlines():
            line = line.strip()
            if line.startswith("[") and line.endswith("]"):
                sec = line[1:-1]
            elif "=" in line and sec:
                k, v = line.split("=", 1)
                out.setdefault(sec, {})[k.strip()] = v.strip()
    except OSError:
        pass
    return out


def sstates_dir(exe: Optional[str] = None) -> Optional[Path]:
    data = pcsx2_datadir(exe)
    if not data:
        return None
    v = pcsx2_ini(data).get("Folders", {}).get("Savestates", "sstates")
    p = Path(v)
    return p if p.is_absolute() else data / p


def pine_enabled(exe: Optional[str] = None) -> Optional[bool]:
    data = pcsx2_datadir(exe)
    if not data:
        return None
    v = pcsx2_ini(data).get("EmuCore", {}).get("EnablePINE")
    return None if v is None else v.lower() == "true"


def launch(exe: str, iso: str, state: Optional[str]) -> subprocess.Popen:
    args = [exe]
    if state:
        args += ["-statefile", state]
    args += ["--", iso]
    kw = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL}
    if sys.platform == "win32":
        kw["creationflags"] = 0x00000008 | 0x00000200          # DETACHED_PROCESS | NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    return subprocess.Popen(args, **kw)


# ===========================================================================
# PINE (PCSX2 Settings > Advanced > PINE): stdlib client, enough for checkpoints
# ===========================================================================

class PineError(RuntimeError):
    pass


class PineRefused(PineError):
    """PCSX2 answered but would not do it: no game is running yet (BIOS, boot)."""


class Pine:
    def __init__(self, port: int = 28011, timeout: float = 3.0):
        self.sock = None
        errs = []
        paths = []
        if os.environ.get("PINE_SOCK"):
            paths.append(os.environ["PINE_SOCK"])
        elif sys.platform != "win32":
            name = "pcsx2.sock" if port == 28011 else f"pcsx2.sock.{port}"
            paths += [os.path.join(d, name) for d in (os.environ.get("XDG_RUNTIME_DIR"),
                                                       os.environ.get("TMPDIR"), "/tmp") if d]
        for p in paths:
            try:
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.settimeout(timeout)
                s.connect(p)
                self.sock = s
                return
            except OSError as e:
                errs.append(f"{p}: {e}")
        try:
            self.sock = socket.create_connection((os.environ.get("PINE_HOST", "127.0.0.1"), port), timeout=1.5)
            self.sock.settimeout(timeout)
        except OSError as e:
            errs.append(f"127.0.0.1:{port}: {e}")
            raise PineError("PCSX2 does not answer. Turn on PINE (Settings > Advanced > Enable PINE) and start "
                            "the game; PINE only listens while a game runs.") from None

    def close(self):
        if self.sock:
            self.sock.close()
            self.sock = None

    def _rt(self, payload: bytes) -> bytes:
        self.sock.sendall(struct.pack("<I", 4 + len(payload)) + payload)
        size, = struct.unpack("<I", self._recv(4))
        body = self._recv(size - 4)
        if not body or body[0] != 0:
            raise PineRefused("PCSX2 refused the request")
        return body[1:]

    def _recv(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            c = self.sock.recv(n - len(buf))
            if not c:
                raise PineError("PCSX2 closed the connection")
            buf += c
        return buf

    def read32(self, addr: int) -> int:
        return struct.unpack("<I", self._rt(struct.pack("<BI", 2, addr)))[0]

    def read16(self, addr: int) -> int:
        return struct.unpack("<H", self._rt(struct.pack("<BI", 1, addr)))[0]

    def write16(self, addr: int, v: int) -> None:
        self._rt(struct.pack("<BIH", 5, addr, v & 0xFFFF))

    def write32(self, addr: int, v: int) -> None:
        self._rt(struct.pack("<BII", 6, addr, v & 0xFFFFFFFF))

    def game_id(self) -> str:
        b = self._rt(b"\x0c")
        n, = struct.unpack("<I", b[:4])
        return b[4:4 + n].rstrip(b"\0").decode("utf-8", "replace")

    def status(self) -> int:              # 0 running, 1 paused, 2 shutdown
        return struct.unpack("<I", self._rt(b"\x0f")[:4])[0]

    def save_state(self, slot: int) -> None:
        self._rt(struct.pack("<BB", 9, slot))


RECORD_SLOT = 10          # PCSX2's F1/F3 slots are 1-10 in the menus; the kit's saves go here


def _wait_new_state(folder: Path, serials: List[str], since: float, timeout: float = 30.0) -> Optional[Path]:
    """The state file PCSX2 just wrote (newest for this game, written after ``since``, size settled)."""
    end = time.time() + timeout
    seen = None
    while time.time() < end:
        cands = [p for p in folder.glob("*.p2s") if any(p.name.startswith(s) for s in serials)
                 and p.stat().st_mtime >= since - 1]
        if cands:
            p = max(cands, key=lambda q: q.stat().st_mtime)
            sz = p.stat().st_size
            if seen == (p, sz):
                return p
            seen = (p, sz)
        time.sleep(0.7)
    return None


def checkpoint_now(store: Store, serials: List[str], sigs: Dict[int, bytes], how: str = "button",
                   label: str = "", exe: Optional[str] = None, pine: Optional["Pine"] = None) -> dict:
    """``pine``: a connection the caller already holds. PCSX2's PINE server serves one
    client at a time (seen 2026-11-30, v2.9.175: a second connection waits until the
    first closes), so the recorder passes its own instead of opening another."""
    folder = sstates_dir(exe)
    if not folder:
        raise RuntimeError("PCSX2's save-state folder was not found")
    own = pine is None
    pine = pine or Pine()
    try:
        gid = pine.game_id()
        if gid and serials and gid not in serials:
            raise RuntimeError(f"PCSX2 is running {gid}, not {GAME}")
        t = time.time()
        pine.save_state(RECORD_SLOT)
    finally:
        if own:
            pine.close()
    p = _wait_new_state(folder, serials, t)
    if not p:
        raise RuntimeError("PCSX2 did not write the state (is the game running, not paused at the BIOS?)")
    ent = store.add(p, how, label, discs=sigs)
    return ent or {"duplicate": True}


class Recorder:
    """Saves a checkpoint each time the place number (gameWork.mapId) settles on a new value."""

    def __init__(self, store: Store, serials: List[str], sigs: Dict[int, bytes], exe: Optional[str] = None,
                 settle: float = 2.5):
        self.store, self.serials, self.sigs, self.exe, self.settle = store, serials, sigs, exe, settle
        self.stop = threading.Event()
        self.thread: Optional[threading.Thread] = None
        self.saved: List[dict] = []
        self.error = ""
        self.last_map: Optional[int] = None

    def start(self):
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def running(self) -> bool:
        return bool(self.thread and self.thread.is_alive())

    def _run(self):
        pine, end = None, time.time() + 90           # PCSX2 may still be starting: its socket comes up late
        while pine is None:
            try:
                pine = Pine()
            except PineError as e:
                if self.stop.is_set() or time.time() > end:
                    self.error = str(e)
                    return
                self.stop.wait(1.0)
        try:
            cur, since = None, 0.0
            while not self.stop.is_set():
                try:
                    st = pine.status()
                    mp = struct.unpack("<i", struct.pack("<I", pine.read32(MAP_ID_ADDR)))[0]
                except PineRefused:                 # up, but no game running yet: wait for it
                    self.stop.wait(1.0)
                    continue
                except (PineError, OSError) as e:
                    self.error = f"PCSX2 stopped answering: {e}"
                    return
                now = time.time()
                if mp != cur:
                    cur, since = mp, now
                elif st == 0 and map_valid(mp) and mp != self.last_map and now - since >= self.settle:
                    try:
                        ent = checkpoint_now(self.store, self.serials, self.sigs, "recorder",
                                             map_label(mp), self.exe, pine)
                        self.saved.append(ent)
                    except Exception as e:                      # noqa: BLE001 - shown in the page, recording goes on
                        self.error = str(e)
                    self.last_map = mp
                self.stop.wait(0.5)
        finally:
            pine.close()


def import_states(store: Store, serials: List[str], sigs: Dict[int, bytes], folder: Optional[Path] = None,
                  exe: Optional[str] = None) -> List[dict]:
    folder = folder or sstates_dir(exe)
    if not folder or not folder.is_dir():
        raise RuntimeError("PCSX2's save-state folder was not found; give it with --from")
    out = []
    for p in sorted(folder.glob("*.p2s"), key=lambda q: q.stat().st_mtime):
        if any(p.name.startswith(s) for s in serials):
            m = re.search(r"\.(\d+|resume)\.p2s$", p.name)
            ent = store.add(p, f"PCSX2 slot {m.group(1)}" if m else "PCSX2", discs=sigs)
            if ent:
                out.append(ent)
    return out


# ===========================================================================
# choosing the checkpoint, making the state, starting PCSX2
# ===========================================================================

def built_images(retail: List[str], built) -> Dict[str, str]:
    """{retail image: its patched copy}: Build writes OUT/<each retail image's name>."""
    b = Path(built)
    out = {}
    for r in retail:
        cand = b / Path(r).name if b.is_dir() else b
        if cand.is_file():
            out[r] = str(cand)
    if not out:
        raise RuntimeError(f"no patched copy of {', '.join(Path(r).name for r in retail)} in {b}: press Build first")
    return out


def choose(store: Store, items: List[dict], disc_ok, path: Optional[str], old: Optional[bytes], hs) -> Tuple[Optional[dict], str]:
    """-> (checkpoint, why). See the module docstring for the rule."""
    cands = [c for c in items if disc_ok(c.get("disc", 0))]
    if not cands:
        return None, "none"
    if path is None or old is None:
        return cands[-1], "newest"
    flags = [store.resident(c, path, old, hs) for c in cands]
    for i in range(len(cands) - 2, -1, -1):
        if not flags[i] and flags[i + 1]:
            return cands[i], "before"
    for i in range(len(cands) - 1, -1, -1):
        if flags[i]:
            return cands[i], "inside"
    return cands[-1], "unseen"


WHY = {
    "before": "the newest checkpoint taken just before the scene was in memory: play on from there and the game "
              "reads the scene from the patched disc",
    "inside": "this text is already in memory in this checkpoint; the new text was swapped in where it fits",
    "unseen": "no checkpoint has seen this text yet (record while playing up to it); this is the newest one",
    "newest": "the newest checkpoint",
    "chosen": "the checkpoint you picked",
    "none": "no checkpoint for this disc yet: the patched disc boots from the start",
    "jump": "PCSX2 skips the title and starts the game straight in the line's place (the New Game start, "
            "aimed at that place); its scene plays from the beginning",
}


class Session:
    """Caches what playtest learns about one retail set + one build (the GUI keeps one)."""

    def __init__(self, retail_iso: str):
        self.retail = retail_pair(retail_iso)
        self.store = Store(self.retail[0])
        self._views = {r: DiscView(r) for r in self.retail}
        self.serials = [v.serial() for v in self._views.values()]
        self.numbers = {r: v.number for r, v in self._views.items()}
        for v in self._views.values():
            v.close()
        self._sigs: Optional[Dict[int, bytes]] = None
        self._changes: Dict[tuple, Change] = {}
        self.recorder: Optional[Recorder] = None
        self.jump: Optional[dict] = None

    def sigs(self) -> Dict[int, bytes]:
        if self._sigs is None:
            self._sigs = disc_signatures(self.retail)
        return self._sigs

    def changes(self, retail: str, built: str, log) -> Change:
        st = Path(built).stat()
        key = (retail, built, st.st_size, st.st_mtime)
        if key not in self._changes:
            self._changes = {k: v for k, v in self._changes.items() if k[1] != built}
            self._changes[key] = disc_changes(retail, built, log)
        return self._changes[key]

    def play(self, built, row: Optional[str] = None, checkpoint: Optional[str] = None,
             exe: Optional[str] = None, dry_run: bool = False, log: Callable[[str], None] = print) -> dict:
        exe = exe or next(iter(pcsx2_candidates()), None)
        if not exe and not dry_run:
            raise RuntimeError("PCSX2 was not found: give its path in the Play panel")
        pairs = built_images(self.retail, built)
        items = self.store.load()
        ver, notes = pcsx2_version(exe), []
        if ver and not checkpoint:
            same = [c for c in items if not c.get("pcsx2") or c["pcsx2"] == ver]
            if len(same) < len(items):
                notes.append(f"{len(items) - len(same)} checkpoint(s) made with another PCSX2 version were "
                             f"skipped: PCSX2 refuses a state whose format changed between versions "
                             f"(pick one with ▶ here to try it anyway)")
            items = same
        path = object_of_row(row) if row else None
        ent, why, retail = None, "none", None
        if checkpoint:
            ent = next((c for c in items if c["file"] == checkpoint), None)
            if not ent:
                raise RuntimeError(f"no checkpoint {checkpoint}")
            why = "chosen"
            retail = next((r for r in pairs if self.numbers[r] == ent.get("disc")), next(iter(pairs)))
        else:
            # the disc that holds the line (chain 0 objects are on both: prefer the disc the newest checkpoint is on)
            holders = []
            for r in pairs:
                v = DiscView(r)
                try:
                    if path is None or v.has(path):
                        holders.append(r)
                finally:
                    v.close()
            holders = holders or list(pairs)
            best = None
            for r in holders:
                ch = self.changes(r, pairs[r], log)
                o = ch.objects.get(path) if path else None
                old = o["old"] if o else (self._read(r, path) if path else None)
                c, w = choose(self.store, items, lambda d, n=self.numbers[r]: d == n, path, old, o["hunks"] if o else [])
                rank = {"before": 4, "inside": 3, "unseen": 2, "newest": 2, "none": 0}[w]
                if best is None or rank > best[0] or (rank == best[0] and c and best[1] and c["taken"] > best[1]["taken"]):
                    best = (rank, c, w, r)
            _rank, ent, why, retail = best
        target = map_of_row(row) if row else None
        if target and not checkpoint and why in ("unseen", "none", "newest", "inside"):
            ent, why = None, "jump"           # straight into the line's place from boot, no checkpoint needed
        ch = self.changes(retail, pairs[retail], log)
        rep = {"iso": pairs[retail], "disc": self.numbers[retail], "checkpoint": ent, "why": why,
               "explain": WHY[why], "pcsx2": exe, "version_notes": notes}
        if ent and ver and ent.get("pcsx2") and ent["pcsx2"] != ver:
            notes.append(f"this checkpoint was made with PCSX2 {ent['pcsx2']}, and {ver} may refuse it")
        state = None
        if ent:
            mem = bytearray(state_read(self.store.dir / ent["file"]))
            rep.update(patch_ram(mem, ch, path))
            state = self.store.dir / ".play" / "play.p2s"
            if not dry_run:
                state.parent.mkdir(parents=True, exist_ok=True)
                state_write(self.store.dir / ent["file"], state, {"eeMemory.bin": bytes(mem)})
            rep["state"] = str(state)
            if why == "inside" and path in rep["not_swapped"] + rep["partly"]:
                rep["explain"] += (". This line's object could not be swapped completely (its new text is longer): "
                                   "leave the area and come back, or record a checkpoint before this scene")
        if not dry_run:
            launch(exe, pairs[retail], str(state) if state else None)
            rep["launched"] = True
            if why == "jump":
                rep["map"] = target
                self.jump_start(target)
        elif why == "jump":
            rep["map"] = target
        return rep

    def jump_start(self, target: int) -> None:
        """Skip the title into the New Game start aimed at place ``target`` (see TITLE_FN), over PINE."""
        if self.recorder and self.recorder.running():
            self.recorder.stop.set()
        self.jump = st = {"target": target, "state": "waiting for PCSX2", "error": ""}

        def run():
            pine = None
            patched = False
            orig: List[int] = []
            try:
                end = time.time() + 90
                while True:
                    try:
                        pine = Pine()
                        pine.read32(0x00100000)
                        break
                    except (PineError, OSError):
                        if pine:
                            pine.close()
                            pine = None
                        if time.time() > end:
                            raise RuntimeError("PCSX2 did not answer on PINE (Settings > Advanced > Enable PINE)")
                        time.sleep(0.5)
                st["state"] = "waiting for the game to load"
                end = time.time() + 120
                # the boot program and its OV02 copy are in RAM before the logos start
                while not (pine.read32(TITLE_FN) == TITLE_FIRST and pine.read32(GAME_MAP_ARG) == GAME_MAP_ARG_WORD):
                    if time.time() > end:
                        raise RuntimeError("the game never loaded (is this Xenosaga Episode II, USA?)")
                    time.sleep(0.03)
                orig = [pine.read32(TITLE_FN + 4 * i) for i in range(len(TITLE_STUB))]
                pine.write32(GAME_MAP_ARG, 0x24040000 | target)          # addiu a0,zero,target
                for i, w in enumerate(TITLE_STUB):
                    pine.write32(TITLE_FN + 4 * i, w)
                patched = True
                st["state"] = f"starting the game in place {target}"
                end = time.time() + 240
                while pine.read32(MAP_ID_ADDR) != target:
                    if time.time() > end:
                        raise RuntimeError(f"the game did not reach place {target}")
                    time.sleep(0.1)
                # arrived: Game() and the title back as they were (later place changes and a
                # return to the title behave normally)
                pine.write32(GAME_MAP_ARG, GAME_MAP_ARG_WORD)
                for i, w in enumerate(orig):
                    pine.write32(TITLE_FN + 4 * i, w)
                patched = False
                st["state"] = f"done: place {target}"
            except Exception as e:                      # noqa: BLE001 - shown in the page
                st["error"] = str(e)
                st["state"] = "stopped"
                if patched and pine:
                    try:
                        pine.write32(GAME_MAP_ARG, GAME_MAP_ARG_WORD)
                        for i, w in enumerate(orig):
                            pine.write32(TITLE_FN + 4 * i, w)
                    except (PineError, OSError):
                        pass
            finally:
                if pine:
                    pine.close()
        threading.Thread(target=run, daemon=True).start()

    def play_fresh(self, built, row: Optional[str], exe: Optional[str]) -> dict:
        """Boot the patched disc from the start (no checkpoint): every file comes from the new disc."""
        exe = exe or next(iter(pcsx2_candidates()), None)
        if not exe:
            raise RuntimeError("PCSX2 was not found: give its path in the Play panel")
        pairs = built_images(self.retail, built)
        path = object_of_row(row) if row else None
        iso = next(iter(pairs.values()))
        for r, b in pairs.items():
            v = DiscView(b)
            try:
                if path and v.has(path):
                    iso = b
                    break
            finally:
                v.close()
        launch(exe, iso, None)
        return {"iso": iso, "why": "fresh", "explain": "the patched disc boots from the start", "launched": True,
                "pcsx2": exe}

    def _read(self, iso: str, path: str) -> Optional[bytes]:
        v = DiscView(iso)
        try:
            return v.read(path) if v.has(path) else None
        finally:
            v.close()

    def listing(self) -> dict:
        exe = next(iter(pcsx2_candidates()), None)
        ss = sstates_dir(exe)
        rec = self.recorder
        return {"store": str(self.store.dir), "checkpoints": self.store.load(), "pcsx2": exe,
                "pcsx2_found": pcsx2_candidates(), "sstates": str(ss) if ss else None,
                "pine": pine_enabled(exe), "serials": self.serials,
                "recording": bool(rec and rec.running()), "record_error": rec.error if rec else "",
                "record_saved": len(rec.saved) if rec else 0,
                "jump": self.jump,
                "importable": self._importable(ss)}

    def _importable(self, ss: Optional[Path]) -> int:
        """How many of PCSX2's own states for this game are not in the library yet."""
        if not ss or not ss.is_dir():
            return 0
        have = {c.get("sha1") for c in self.store.load()}
        n = 0
        for p in ss.glob("*.p2s"):
            if any(p.name.startswith(s) for s in self.serials):
                st = p.stat()
                key = (str(p), st.st_size, st.st_mtime)
                if key not in _SHA_CACHE:
                    _SHA_CACHE[key] = _sha1(p)
                n += _SHA_CACHE[key] not in have
        return n

    def record_start(self, exe: Optional[str] = None) -> None:
        if self.recorder and self.recorder.running():
            return
        self.recorder = Recorder(self.store, self.serials, self.sigs(), exe)
        self.recorder.start()

    def record_stop(self) -> None:
        if self.recorder:
            self.recorder.stop.set()


# ===========================================================================
# editor routes (txserver hands every /tx/play/* POST here)
# ===========================================================================

_SESSIONS: Dict[str, Session] = {}
_SLOCK = threading.Lock()


def session(iso: str) -> Session:
    key = str(Path(iso).resolve())
    with _SLOCK:
        s = _SESSIONS.get(key)
        if s is None:
            s = _SESSIONS[key] = Session(key)
        return s


def _exe(body: dict) -> Optional[str]:
    """The PCSX2 the page names: an existing file whose name says PCSX2 (the page is loopback + token only)."""
    p = (body.get("pcsx2") or "").strip()
    if not p:
        return None
    q = Path(p).expanduser()
    if q.suffix == ".app" and q.is_dir():
        q = next(iter(sorted((q / "Contents" / "MacOS").glob("PCSX2*"))), q)
    if not q.is_file() or "pcsx2" not in q.name.lower():
        raise ValueError(f"{p}: not a PCSX2 program")
    return str(q)


def handle(handler, path: str, body: dict) -> bool:
    iso = body.get("iso")
    if not iso:
        handler._send_json(409, {"error": "choose the disc first (step 1)"})
        return True
    try:
        s = session(str(iso))
        exe = _exe(body)
        op = path[len("/tx/play/"):]
        if op == "status":
            info = s.listing()
            if exe:
                info["pcsx2"] = exe
                info["sstates"] = str(sstates_dir(exe) or "") or None
                info["pine"] = pine_enabled(exe)
            info["version"] = pcsx2_version(info["pcsx2"])
            handler._send_json(200, info)
        elif op == "import":
            got = import_states(s.store, s.serials, s.sigs(), exe=exe)
            handler._send_json(200, {"imported": len(got)})
        elif op == "checkpoint":
            handler._send_json(200, checkpoint_now(s.store, s.serials, s.sigs(), "button",
                                                   str(body.get("label") or "")[:120], exe))
        elif op == "record":
            if body.get("on"):
                s.record_start(exe)
            else:
                s.record_stop()
            handler._send_json(200, {"recording": bool(body.get("on"))})
        elif op == "remove":
            handler._send_json(200, {"removed": s.store.remove(str(body.get("file") or ""))})
        elif op == "label":
            handler._send_json(200, {"ok": s.store.relabel(str(body.get("file") or ""), str(body.get("label") or ""))})
        elif op == "go":
            built = (body.get("built") or "").strip()
            if not built:
                handler._send_json(400, {"error": "no output image: Build writes the patched disc there first"})
                return True
            logs: List[str] = []
            rep = s.play(built, body.get("row") or None, None if body.get("fresh") else (body.get("checkpoint") or None),
                         exe, log=logs.append) if not body.get("fresh") else s.play_fresh(built, body.get("row"), exe)
            rep["log"] = logs
            handler._send_json(200, rep)
        else:
            handler._send_json(404, {"error": f"no route {path}"})
    except (RuntimeError, ValueError, PineError, OSError) as e:
        handler._send_json(400, {"error": str(e)})
    return True


# ===========================================================================
# self-test (no PCSX2, no disc: a synthetic state and synthetic changes)
# ===========================================================================

def selftest() -> int:
    import tempfile
    fails = 0

    def check(cond, msg):
        nonlocal fails
        print(("ok   " if cond else "FAIL ") + msg)
        fails += 0 if cond else 1

    check(map_of_row("txt:0:cf/en/sc1010.sbl:0004") == 1010 and map_of_row("txt:0:yosikawa/MainMenu.txd:0200") is None
          and map_of_row("txt:0:model/map/en/EN_EVE01.sbl:0001") is None, "map_of_row: place lines only")
    check(TITLE_STUB[-3:] == (0x3C02011D, 0x03E00008, 0x34426070) and TITLE_STUB[9] == 0x1440FFFB
          and TITLE_STUB[13] == 0x0C2A070E, "jump stub: returns ONE_OVERLAY + Game, calls TitleGameInit")
    zs = _zstd()
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        src = td / "a.p2s"
        mem = bytearray(os.urandom(1 << 20))
        index_old = b"IDX0" + bytes(range(256)) * 4
        index_new = b"IDX0" + bytes(range(255, -1, -1)) * 4
        obj_old = b"HEAD" + b"Hello there, Shion. " * 20 + b"END."
        obj_new = b"HEAD" + b"Bonjour toi, Shion. " * 20 + b"END."
        tail_old = b"MONOLITHSOFT" * 10
        grown_old = b"SCRIPT" + b"Line one.\x00Line two!\x00" * 8 + b"TAIL-OF-SCRIPT--" * 3
        grown_new = b"SCRIPT" + b"Ligne un.\x00Ligne deux, plus longue!\x00" * 8 + b"TAIL-OF-SCRIPT--" * 3
        mem[0x1000:0x1000 + len(index_old)] = index_old
        mem[0x8000:0x8000 + len(obj_old) + len(tail_old)] = obj_old + tail_old
        mem[0x20000:0x20000 + len(grown_old)] = grown_old
        mem[0x30000:0x30010] = b"\x00" * 16
        with zipfile.ZipFile(src, "w") as z:
            z.writestr("PCSX2 Savestate Version.id", b"v")
        # add a zstd entry by hand through state_write (replace adds nothing new): build one directly
        state_write(src, td / "b.p2s", {})
        check(zipfile.ZipFile(td / "b.p2s").namelist() == ["PCSX2 Savestate Version.id"], "copy keeps entries")
        # a state with eeMemory.bin stored, then rewritten as zstd
        with zipfile.ZipFile(src, "w") as z:
            z.writestr("PCSX2 Savestate Version.id", b"v")
            z.writestr("eeMemory.bin", bytes(mem))
            z.writestr("Screenshot.png", b"png")
        ch = Change(1, "SLUS-00000", "x.iso")
        ch.indexes["XENOSAGA.10"] = (index_old, index_new)
        ch.objects["a\\obj.txd"] = {"old": obj_old, "new": obj_new, "old_tail": tail_old,
                                    "new_tail": tail_old, "hunks": hunks(obj_old, obj_new)}
        ch.objects["a\\grown.sb"] = {"old": grown_old, "new": grown_new, "old_tail": b"", "new_tail": b"",
                                     "hunks": hunks(grown_old, grown_new)}
        m2 = bytearray(state_read(src))
        rep = patch_ram(m2, ch, "a\\grown.sb")
        check(rep["indexes"] == ["XENOSAGA.10"] and m2[0x1000:0x1000 + len(index_new)] == index_new, "index replaced in RAM")
        check("a\\obj.txd" in rep["swapped"] and m2[0x8000:0x8000 + len(obj_new)] == obj_new, "same-size object swapped")
        check(rep["focus_resident"] is True and "a\\grown.sb" in rep["not_swapped"] + rep["partly"],
              "grown object found but not swapped")
        check(m2[0x20000:0x20000 + len(grown_old)] == grown_old or rep["partly"], "grown object left intact where unsafe")
        state_write(src, td / "c.p2s", {"eeMemory.bin": bytes(m2)})
        z = zipfile.ZipFile(td / "c.p2s")
        info = z.getinfo("eeMemory.bin")
        check(info.compress_type == ZSTD, "rewritten entry is zstd")
        check(state_read(td / "c.p2s") == bytes(m2), "rewritten state reads back")
        check(z.read("Screenshot.png") == b"png", "other entries copied byte for byte")
        z.close()                         # Windows: an open file cannot be replaced later
        check(zs is not None, "zstandard importable")
        check(object_of_row("txt:0:cf/en/sc1010.sbl:0004") == "cf\\en\\sc1010.sbl", "row id -> object")
        check(object_of_row("txt:0:iwase/QuestMes.txt:r1.Subject") == "iwase\\questmes.txt", "quest row id -> object")
        check(object_of_row("exe:OV01.OVL:00a9b338") == "ov01.ovl" and object_of_row("exe:BOOT:0068b678") is None,
              "program-text row ids -> overlay / the executable")
        check(map_valid(1010) and not map_valid(0) and not map_valid(-1) and map_label(7001) == "place 7001",
              "place numbers")
        # choose(): before / inside
        # a grown menu table in its fixed buffer (menuMainTxdBuffer) is swapped whole
        big = bytearray(0x6B0000)
        menu_old = b"\x08\x00\x00\x00Items\x00Equip\x00" + b"\x00" * 20
        menu_new = b"\x08\x00\x00\x00Objets\x00Equipement\x00" + b"\x00" * 20
        a0 = KNOWN_BUFFERS["yosikawa\\mainmenu.txd"][0]
        big[a0:a0 + len(menu_old)] = menu_old
        ch2 = Change(1, "SLUS-20892", "x.iso")
        ch2.objects["yosikawa\\mainmenu.txd"] = {"old": menu_old, "new": menu_new, "old_tail": b"\xff" * 8,
                                                 "new_tail": b"", "hunks": hunks(menu_old, menu_new)}
        rep2 = patch_ram(big, ch2, "yosikawa\\mainmenu.txd")
        check(rep2["swapped"] == ["yosikawa\\mainmenu.txd"] and big[a0:a0 + len(menu_new)] == menu_new,
              "grown menu table swapped in its fixed buffer")
        saved_env = os.environ.get("PLAYTEST_STORE")
        os.environ["PLAYTEST_STORE"] = str(td / "store")
        st = Store(str(td / "disc.iso"))

        class FakeStore:
            def __init__(self, flags):
                self.flags = flags

            def resident(self, c, *a):
                return self.flags[c["file"]]
        items = [{"file": f"{i}", "disc": 1, "taken": f"t{i}"} for i in range(4)]
        c, w = choose(FakeStore({"0": False, "1": False, "2": True, "3": False}), items, lambda d: d == 1, "p", b"x", [])
        check(w == "before" and c["file"] == "1", "choose: the checkpoint right before the scene")
        c, w = choose(FakeStore({"0": True, "1": True, "2": True, "3": True}), items, lambda d: d == 1, "p", b"x", [])
        check(w == "inside" and c["file"] == "3", "choose: inside when every checkpoint has it")
        c, w = choose(FakeStore({}), items, lambda d: d == 2, "p", b"x", [])
        check(c is None and w == "none", "choose: no checkpoint for the disc")
        check(st.load() == [], "empty store")
        if saved_env is None:
            os.environ.pop("PLAYTEST_STORE", None)
        else:
            os.environ["PLAYTEST_STORE"] = saved_env
    print("playtest selftest:", "OK" if not fails else f"{fails} FAILED")
    return 1 if fails else 0


self_test = selftest          # cli.py `self-test`


def load_points(iso: str) -> List[dict]:
    """Every place ▶ In game can start in: {map, file, discs, lines, first, speakers}."""
    import txcatalog
    cat = txcatalog.build_catalog(iso)
    rows = cat["rows"] if isinstance(cat, dict) else cat
    retail = retail_pair(iso)
    views = [DiscView(x) for x in retail]
    try:
        out: Dict[str, dict] = {}
        for row in rows:
            m = map_of_row(row.get("id", ""))
            if m is None or row.get("hide") or row.get("lock"):
                continue
            path = object_of_row(row["id"])
            p = out.get(path)
            if p is None:
                discs = [v.number for v in views if v.has(path)]
                p = out[path] = {"map": m, "file": path.replace("\\", "/"), "discs": discs, "rows": [], "speakers": []}
            p["rows"].append(row)
            spk = row.get("ctx") or ""
            if spk and spk not in p["speakers"]:
                p["speakers"].append(spk)
        files_of: Dict[str, set] = {}
        for p in out.values():
            for x in p["rows"]:
                files_of.setdefault(x.get("src", ""), set()).add(p["file"])
        stock = {src for src, f in files_of.items() if len(f) >= 20}     # prompts every place file carries
        res = []
        for p in out.values():
            rs = sorted([x for x in p.pop("rows") if x.get("src", "") not in stock] or [{"src": ""}],
                        key=lambda x: x.get("ord", 0))
            p["speakers"] = [k for k in p["speakers"] if any(x.get("ctx") == k for x in rs)]
            first = re.sub(r"<[^>]*>|\[[^\]]*\]|\$[a-z0-9]+;", "", rs[0].get("src", "")).replace("\n", " ").strip()
            p.update(lines=len(rs), first=first[:70] + ("…" if len(first) > 70 else ""))
            res.append(p)
        return sorted([p for p in res if p["first"]], key=lambda p: p["map"])
    finally:
        for v in views:
            v.close()


def load_points_md(points: List[dict]) -> str:
    out = [f"# Load points: where ▶ In game starts ({GAME})", "",
           "Generated by `python3 playtest.py points --iso DISC1.iso --out docs/LOAD-POINTS.md`.", "",
           "**▶ In game** on a place's line starts the game straight in that place, with its "
           "scene from the first line (the New Game start aimed at the place, see "
           "[TRANSLATION-EDITOR](TRANSLATION-EDITOR.md#play-in-pcsx2)). One place = one load point: "
           "a line deep in a long scene is that many presses of ✕ in. Menus, battle text, "
           "map-model text and movie subtitles have no load point; for them Play uses a checkpoint.", "",
           "The game starts the place with a fresh New Game's story state, so a scene that waits for "
           "a story point, a talk or a spot to walk to may not play by itself.", "",
           f"{len(points)} load points.", ""]
    discs = sorted({d for p in points for d in p["discs"]})
    out += ["A place's text is `cf/en/scNNNN.sbl` (NNNN = the place number). Listed from the disc(s) "
            f"given: {', '.join(f'Disc {d}' for d in discs) or '?'}. Prompts that 20 or more "
            "place files carry are left out of the counts.", "",
            "| place | text file | lines | who speaks | first line |", "|---:|---|---:|---|---|"]
    for p in points:
        spk = ", ".join(p["speakers"][:4]) + (" …" if len(p["speakers"]) > 4 else "")
        first = p["first"].replace("|", "\\|")
        out.append(f"| {p['map']} | `{p['file']}` | {p['lines']} | {spk} | {first} |")
    out.append("")
    return "\n".join(out)


def add_commands(subparsers) -> None:
    """cli.py ``tx-play ...``: the same commands as ``python3 playtest.py ...``."""
    p = subparsers.add_parser("tx-play", help="translation editor: see a line in PCSX2 (checkpoints: list / import / "
                                              "checkpoint / record; play --built OUT [--row ID])")
    p.add_argument("rest", nargs=argparse.REMAINDER, help="list|import|checkpoint|record|play ... (see playtest.py)")
    p.set_defaults(func=lambda a: main(_rest(a.rest)))


def _rest(rest: List[str]) -> List[str]:
    """The window's card passes the whole command as one text field: split it like a shell (quote paths with spaces)."""
    import shlex
    return shlex.split(rest[0]) if len(rest) == 1 and " " in rest[0] else rest


# ===========================================================================
# CLI
# ===========================================================================

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("list", "import", "play", "record", "checkpoint", "points"):
        p = sub.add_parser(name)
        p.add_argument("--iso", required=True, help="the retail disc (Disc 1 or Disc 2)")
        if name == "points":
            p.add_argument("--out", help="write the Markdown list here (default: print it)")
        if name == "import":
            p.add_argument("--from", dest="src", help="PCSX2's sstates folder (found by default)")
        if name == "play":
            p.add_argument("--built", required=True, help="the patched image Build wrote (or its folder)")
            p.add_argument("--row", help="the line to test (row id from the editor)")
            p.add_argument("--checkpoint", help="a checkpoint file name instead of the automatic choice")
            p.add_argument("--pcsx2", help="PCSX2 executable")
            p.add_argument("--dry-run", action="store_true", help="choose and patch, start nothing, write nothing")
    sub.add_parser("selftest")
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        return selftest()
    if a.cmd == "points":
        md = load_points_md(load_points(a.iso))
        if a.out:
            Path(a.out).write_text(md + "\n", "utf-8")
            print(f"wrote {a.out}")
        else:
            print(md)
        return 0
    s = Session(a.iso)
    if a.cmd == "list":
        info = s.listing()
        print(f"store: {info['store']}\nPCSX2: {info['pcsx2'] or 'not found'}   states: {info['sstates']}   PINE: {info['pine']}")
        for c in info["checkpoints"]:
            print(f"  {c['file']:24} disc {c.get('disc') or '?'}  {c['taken']}  {c.get('from', '')}  {c.get('label', '')}")
        return 0
    if a.cmd == "import":
        got = import_states(s.store, s.serials, s.sigs(), Path(a.src) if a.src else None)
        print(f"imported {len(got)} state(s) into {s.store.dir}")
        return 0
    if a.cmd == "checkpoint":
        print(checkpoint_now(s.store, s.serials, s.sigs()))
        return 0
    if a.cmd == "record":
        s.record_start()
        print("recording a checkpoint at each new place; Ctrl+C stops")
        try:
            while s.recorder.running():
                time.sleep(1)
        except KeyboardInterrupt:
            s.record_stop()
        print(f"saved {len(s.recorder.saved)} checkpoint(s){'; ' + s.recorder.error if s.recorder.error else ''}")
        return 0
    rep = s.play(a.built, a.row, a.checkpoint, a.pcsx2 if a.cmd == "play" else None, a.dry_run)
    print(json.dumps({k: v for k, v in rep.items()}, indent=1, default=str))
    if rep.get("why") == "jump" and rep.get("launched"):
        last = ""
        while s.jump and not (s.jump["state"].startswith("done") or s.jump["error"]):
            if s.jump["state"] != last:
                last = s.jump["state"]
                print(last)
            time.sleep(0.5)
        print(s.jump["error"] or s.jump["state"])
        return 1 if s.jump["error"] else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
