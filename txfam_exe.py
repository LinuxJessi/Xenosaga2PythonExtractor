"""txfam_exe.py — the translation editor's rows for the strings in the executables.

Episode II keeps most of its words in text files (``txfam_txt``). A few
hundred are C strings in the boot program and its two overlays: the save
and load screens, the memory-card and disc-change prompts, shop and status
labels. ``exe-export`` / ``exe-import`` (``exetext.py``) list every string the
code points at and write edits back in place; this family shows the same
strings as rows.

As in ``txfam_txt`` nothing is decided here: a row is one ``### @ADDRESS``
block of the text ``exetext.ExeSet.tree_text`` writes, and an edit is checked
and turned into bytes by ``exetext._plan`` itself, from a tree written to a
temporary folder. So a row is refused for the reasons ``exe-import`` gives
(over its slot, a changed ``%`` conversion, bytes the code stamps at run
time, a control code cut short), and a build writes the bytes ``exe-import``
would.

Rows: ``exe:BOOT:0068b678`` (the boot program, whatever its serial),
``exe:OV01.OVL:00a9b338``. USA build only (the kit reads the executables of
SLUS_208.92 / SLUS_211.33); on another build the family has no rows.

* ``lim`` is the string's slot in bytes: executable strings never move.
* The boot program holds a resident copy of the title overlay; a string that
  is in both is one row (the boot program's). The overlay's own row is
  locked, and the build writes both alike.
* Most executable strings are not words a player sees: file names, script
  command names, library tags and errors, debug prints. They are hidden
  (shown with "show hidden" in Advanced). Those the game reads as data are
  also locked: a file name, a module argument, a data tag, a table. One
  changed letter in ``cdrom0:\\IOP\\IOPRP271.IMG;1``, ``spucore=1`` or
  ``.IRX;1`` leaves the disc at a black screen (booted 2026-11-27). A locked
  row is refused by ``validate``, and ``txbuild`` refuses a project that
  changes one, by name (``critical``).
* What a string is comes from two places (``_judge``). First the code:
  ``exetext.ExeSet.use_of`` follows each reference. A string only a system
  library points at, a name beside a function in a table, a string passed to
  the console printf, to a loader or to the debug print is not a player's.
  Then the text itself: a device path, ``key=value``, a ``;1`` file name, a
  ``<TAG>``, a CamelCase name. Labels and prompts match neither and stay
  shown: ``  Select``, ``Next Lv``, ``NO DATA``, the memory-card screens.
* Japanese text the developers left in (EUC-JP shown as Latin-1 signs) is
  hidden as a developer placeholder and carries its reading in ``src_ja``.

    rows(iso) / validate(edits, iso) / apply(out, retail, edits, log) / read_back(out, retail, ids)
    python3 txfam_exe.py selftest --iso RETAIL.iso [--scratch DIR]
    python3 txfam_exe.py dump --iso RETAIL.iso [--hidden]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import sys
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import exetext  # noqa: E402
import txcodec as tc  # noqa: E402
import txplaceholder  # noqa: E402
from txcodec import FIELD, FONT1, TxBuildError  # noqa: E402
from txfam_txt import _Blocks  # noqa: E402

FAM = "exe"
CAT = "Program text"
GROUPS = {"boot": "Boot program (saves, shops, status)", "OV01.OVL": "Battle program (OV01)",
          "OV02.OVL": "Title screen and memory card (OV02)"}
# _LOCK guards the _STATES table and the planning (exetext's ExeSet scans in
# _SETS can be shared by two images, so planning stays one at a time); a cold
# _State is built outside it, once per image (_BUILDING), so a first read of
# one disc does not hold up another (F44).
_LOCK = threading.RLock()
_BUILDING: Dict[str, threading.Lock] = {}
_SETS: dict = {}                       # exetext._plan's scan cache
_PROBLEM = re.compile(r"^(\S+\.exe\.txt) @0x([0-9a-fA-F]{8}): (.*)$", re.S)
_TWIN = re.compile(r"^@0x([0-9a-fA-F]{8}): (.*)$", re.S)


class FamilyError(TxBuildError):
    """An edit set the family cannot write; the message says why."""


def row_id(name: str, role: str, va: int) -> str:
    return f"{FAM}:{'BOOT' if role == 'boot' else name}:{va:08x}"


# ---------------------------------------------------------------------------
# what is hidden, and what is locked
# ---------------------------------------------------------------------------
#
# Booted 2026-11-27 (PCSX2, USA Disc 1, one row changed per image, first letter -> '*'):
#   exe:BOOT:00685100  cdrom0:\IOP\IOPRP271.IMG;1   black screen for ever. FUN_00194638 calls
#                      FUN_001288c8 (reboot the IOP with this image) in a loop until it answers.
#   exe:BOOT:00685130  spucore=1                    black screen. FUN_00194638 hands it to FUN_0019d498
#                      as the argument of the module cri_adxi. What the module does with a wrong one
#                      is IOP code and was not read; the boot test shows the game never gets past it.
#   exe:BOOT:0069df60  .IRX;1                       black screen. FUN_0019d498 builds every module's
#                      path as "cdrom0:\IOP\" + NAME + ".IRX;1"; no module loads.
# Changed alone or in groups and still reaching the title: vag=256, .OVL;1, the file-server words
# (CLOSE, SIZE, GET ...), the library tags, the script command names, the debug labels. They break
# later or never, and none of them is drawn for a player. All of these are hidden AND locked.

LOCK_DATA = ("used by the game as a file name or a data tag, not shown to players; changing it can stop "
             "the game from starting")
LOCK_DEV = "developer text, not shown to players"
PLACEHOLDER = txplaceholder.HIDE                # "developer placeholder, not shown in the game"

# exetext.ExeSet.use_of -> (why hidden, why locked)
_USE = {
    "addresses": ("not text: the bytes are addresses of code", LOCK_DATA),
    "name": ("a name the game looks up (a script command, a handler)", LOCK_DATA),
    "data": ("a file name, a device or an argument a loader reads", LOCK_DATA),
    "library": ("a system library's own string (sound, movie, controller, C library)", LOCK_DATA),
    "debug": ("debug print (behind a debug switch)", LOCK_DEV),
    "console": ("printed on the developer console only", LOCK_DEV),
    "unused": ("passed to a function that does nothing on this build", LOCK_DEV),
}
_FILE = "a file name or an identifier"

# Strings of the USA executables no rule above or below reaches, read one by one in the decomp.
# (tree file, address) -> where it goes.
_DEV_ONLY = {
    ("BOOT.exe.txt", 0x006882E8): "a memory block's name (FUN_001e4000 writes it into the heap's own table)",
    ("BOOT.exe.txt", 0x006882F8): "a memory block's name (FUN_001e4000)",
    ("BOOT.exe.txt", 0x00688318): "a memory block's name (FUN_001e4220)",
    ("BOOT.exe.txt", 0x0068BF70): "a developer message (FUN_0023e2f8 passes it to 0x00ab847c, where no file has code)",
    ("BOOT.exe.txt", 0x0068C460): "a developer message (FUN_00263e88 passes it to FUN_00251f30, an empty function)",
    ("BOOT.exe.txt", 0x0068C480): "a developer message (FUN_00265898: the name written for an effect number below zero)",
    ("BOOT.exe.txt", 0x0068F3E0): "a developer message (the assert of FUN_0028dd50)",
    ("BOOT.exe.txt", 0x0069D0E8): "debug print (FUN_001ec600 and FUN_001ec8e8 give it to FUN_00195760)",
    ("BOOT.exe.txt", 0x0069D418): "a developer word among the script command names (no code draws it)",
}

_IDENT = re.compile(r"^[\w.\\/:#*+@~;=%,-]+$")
_FILEISH = re.compile(r"[\\/_]|\.[A-Za-z0-9]{1,4}$|[A-Za-z]\d|\d[A-Za-z]|^[a-z0-9]+$|^[a-z]+[A-Z]|:$")
# one word that can only be a name in code: a device path (cdrom0:\..., pfs1:/Your Saves), key=value
# (spucore=1), an ISO version suffix (.IRX;1), a <TAG>, CamelCase with a second capital (CFEventTool,
# VPadSet, ETGet)
_DEVICE = re.compile(r"^[a-z]{2,8}\d*:[\\/]")
_NAMEISH = re.compile(r"^\w+=\w+$|;\d$|^<[^<>\s]+>$|^[A-Za-z0-9]*[a-z][A-Z][A-Za-z0-9]*$|^[A-Z]{2,}[a-z]+$")
_DEVMSG = re.compile(r"\b[A-Za-z]+_[A-Za-z0-9_]+|\b[a-z]+[A-Z][a-z]+[A-Za-z]*\b|\b[A-Z][a-z]+[A-Z][A-Za-z]*\b|"
                     r"\b[EW]\d{4,}|0x|\(\)|&&|==|->|%[-0-9.]*[pxXfc]|%\d|⟦1B⟧|^[A-Z][A-Za-z0-9]{2,}: |"
                     r"\bBuild:|\bVer\.")
_DEVWORD = re.compile(r"\b(?:error|Error|ERROR|err|illegal|failed|not implemented|parameter|overflow|malloc|"
                      r"buffer|handle|semaphore|thread|invalid|null|NULL|NIL|assert|cmd|heap|macroblocks?)\b")


def _placeholder(src: str) -> Optional[str]:
    """The row's Japanese reading when it is text the developers left behind (kana, kanji,
    full-width letters and digits, shown through the USA codec as Latin-1 signs); None otherwise.
    The shared rule of every family: ``txplaceholder.classify`` with this family's codes."""
    is_ph, ja = txplaceholder.classify(src, "exe")
    return ja if is_ph else None


def _judge(notes: str, src: str, raw: bytes = b"", use: Optional[str] = None,
           where: Optional[Tuple[str, int]] = None) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """(why the row is hidden, why it is locked, its Japanese reading): None, None, None for a
    string a player may see. ``use`` is what the code does with the string
    (``exetext.ExeSet.use_of``), ``where`` its (tree file, address)."""
    ja = _placeholder(src) if src else None
    hide, lock = _USE.get(use, (None, None))
    if hide is None and "debug (" in notes:
        hide, lock = _USE["debug"]
    # three bytes that are also an address of this file: surely one when a byte is no printable
    # character; three letters can be an address by chance, so those go on to the rules below
    # (and never when the address would be odd: Eva and EXP are labels, 0x00617645 points at nothing)
    pointer = "probably not text" in notes and (
        len(raw) != 3 or struct.unpack("<I", raw + b"\0")[0] % 4 == 0 or not all(0x20 <= b < 0x7F for b in raw))
    if hide is None and pointer and not all(0x20 <= b < 0x7F for b in raw):
        hide, lock = "not text: the bytes are an address", LOCK_DATA
    if hide is None and raw:
        try:
            exetext.print_tokens(raw + b"\0", 0, len(raw) + 1)
        except exetext.PrintError:
            hide, lock = "not text: bytes the game's print routine cannot read", LOCK_DATA
        else:
            if exetext._address_codes(raw):       # 0x16/0x17 carry an address: never in a prompt
                hide, lock = "not text: a table of bytes", LOCK_DATA
    if hide is None and where in _DEV_ONLY:
        hide, lock = _DEV_ONLY[where], LOCK_DEV
    if ja is not None:
        return PLACEHOLDER, lock, ja
    if hide is not None:
        return hide, lock, None
    if "developer string" in notes:
        return "Japanese developer text", None, None
    words = tc.strip_tokens(src)
    w = words.strip()
    if not w:
        return "codes only, no words", None, None
    if not any(c.isalpha() for c in words):
        return ("not text: the bytes are an address" if pointer else "no letters"), None, None
    high = sum(1 for c in words if ord(c) >= 0xA0)
    if high * 5 >= 2 * len(words.replace(" ", "")):
        return "not text: mostly bytes that are no letter", LOCK_DATA, None
    if _DEVICE.match(w):
        return _FILE, LOCK_DATA, None
    if " " not in w and "\n" not in w:
        if (_IDENT.match(w) and _FILEISH.search(w)) or w.startswith(".") or _NAMEISH.search(w):
            return _FILE, LOCK_DATA, None
    if not re.search(r"[A-Za-z]{2}", words) and (high or exetext.has_controls(raw)):
        return "not text: no word in it", LOCK_DATA, None       # a float, a table: '=\nSÁ'
    if pointer:
        return "not text: the bytes are an address", None, None
    if re.fullmatch(r"(?:[A-Z]{2,6}\n)+", src):
        return "a debug menu label list", None, None
    # "\n" written out is a line break of the text files' kind, not part of a word; PlayStation is one
    probe = src.replace("\\n", " ").replace("PlayStation", "")
    if _DEVMSG.search(probe) or (_DEVWORD.search(probe) and not exetext.has_controls(raw)):
        return "a developer or library message", None, None
    if src.endswith("\n") and src[:1] != "⟦" and src.count("\n") == 1:
        return "a console print (ends with a line break)", None, None
    return None, None, None


def _hide(notes: str, src: str) -> Optional[str]:
    """Why a string is hidden, from its text and the export's notes alone."""
    return _judge(notes, src)[0]


# ---------------------------------------------------------------------------
# state
# ---------------------------------------------------------------------------

class _State:
    def __init__(self, iso_path: str):
        import region
        from iso9660 import IsoImage
        self.iso_path = iso_path
        self.rows: List[dict] = []
        self.by_id: Dict[str, dict] = {}
        self.where: Dict[str, Tuple[str, str, int]] = {}       # id -> (tree file, piece key, va)
        self.twin: Dict[str, List[str]] = {}                   # id -> ids written with it
        self.views: Dict[str, _Blocks] = {}
        self.manifest = {"format": exetext.FORMAT, "build": "us", "files": {}}
        self.note = ""
        self.es = None
        iso = IsoImage(iso_path)
        try:
            prof = region.region_of(iso)
            if prof.name != "us":
                self.note = (f"the strings in the executables are read on the USA build only; this disc is "
                             f"{iso.boot_elf_name()} ({prof.name})")
                return
            files = [(n, bytes(iso.read_file(n)), role) for n, role in exetext.disc_executables(iso)]
        finally:
            iso.close()
        skey = tuple((n, hashlib.sha256(d).hexdigest(), r) for n, d, r in files)
        es = _SETS.get(skey)
        if es is None:
            es = _SETS[skey] = exetext.ExeSet(files, prof)
        self.es = es
        self.names: Dict[str, Tuple[str, str]] = {}            # tree file -> (name, role)
        for name, exe in es.exes.items():
            tname = exetext.tree_name(name, exe.role)
            self.names[tname] = (name, exe.role)
            self.manifest["files"][tname] = {"name": name, "role": exe.role, "sha256": exe.sha256}
            view = self.views[tname] = _Blocks(es.tree_text(name))
            strs = es.strings[name]
            grp = GROUPS.get("boot" if exe.role == "boot" else name, name)
            for n, p in enumerate(view.pieces):
                va = int(p.tkey[1:], 16)
                s = strs[va]
                src = tc.display_text(p.tree, "exe")
                notes = " ".join(p.notes)
                rid = row_id(name, exe.role, va)
                hide, lock, ja = _judge(notes, src, s.raw, es.use_of(name, s), (tname, va))
                row = {"id": rid, "fam": FAM, "cat": CAT, "grp": grp, "ord": n, "src": src, "ctx": "",
                       "font": FIELD, "ctl": "exe", "measure": FONT1, "px": None, "lim": s.max,
                       "lock": lock, "hide": hide}
                if ja is not None:
                    row["src_ja"] = ja
                bits = []
                if s.stamps:
                    bits.append("the game writes some of its bytes while it runs: keep them where they are")
                if "8x8 system font" in notes:
                    bits.append("ASCII here is drawn with the 8x8 system font")
                if "conversions:" in notes:
                    bits.append("keep every % code, in order")
                row["ctx"] = "; ".join(bits)
                if s.twins:
                    others = [row_id(f, es.exes[f].role, a) for f, a in s.twins]
                    self.twin[rid] = others
                    if exe.role != "boot":
                        boot = next((o for o in others if o.startswith(f"{FAM}:BOOT:")), None)
                        if boot:
                            row["lock"] = row["lock"] or (f"the same string as {boot} (the boot program's copy); "
                                                          f"edit that row, the build writes both")
                            row["hide"] = row["hide"] or "a copy of a boot program string"
                    else:
                        ov = next((f for f, _ in s.twins if f in GROUPS), None)
                        if ov:
                            row["grp"] = GROUPS[ov]
                self.rows.append(row)
                self.by_id[rid] = row
                self.where[rid] = (tname, p.key, va)

    def tree(self, edits: Dict[str, str], folder: Path) -> Dict[str, List[str]]:
        """Write the tree of ``edits`` into ``folder`` (the manifest and the
        files that change). -> errors for ids that cannot be edited."""
        errors: Dict[str, List[str]] = {}
        per: Dict[str, Dict[str, str]] = {}
        for rid, text in edits.items():
            row = self.by_id.get(rid)
            if row is None:
                errors[rid] = ["not a program string of this disc"]
                continue
            if text == row["src"]:
                continue
            if row.get("lock"):
                errors[rid] = [f"locked: {row['lock']}"]
                continue
            body = tc.tree_text(text, "exe")
            for r in [rid] + self.twin.get(rid, []):
                tname, key, _va = self.where[r]
                per.setdefault(tname, {})[key] = body
        folder.mkdir(parents=True, exist_ok=True)
        (folder / exetext.MANIFEST).write_text(json.dumps(self.manifest, indent=1, sort_keys=True) + "\n",
                                               encoding="utf-8")
        for tname, new in per.items():
            with open(folder / tname, "w", encoding="utf-8", newline="") as fh:
                fh.write(self.views[tname].render(new))
        return errors


_STATES: Dict[tuple, _State] = {}


def _state(iso_path: str) -> _State:
    p = Path(iso_path).expanduser()
    key = (str(p.resolve()), p.stat().st_mtime_ns)
    with _LOCK:
        st = _STATES.get(key)
        if st is not None:
            return st
        building = _BUILDING.setdefault(key[0], threading.Lock())
    with building:
        with _LOCK:
            st = _STATES.get(key)
        if st is not None:
            return st
        st = _State(key[0])
        with _LOCK:
            for k in [k for k in _STATES if k[0] == key[0]]:
                del _STATES[k]
            _STATES[key] = st
    return st


# ---------------------------------------------------------------------------
# family API
# ---------------------------------------------------------------------------

def rows(iso_path: str) -> List[dict]:
    return [dict(r) for r in _state(iso_path).rows]


def notes(iso_path: str) -> List[str]:
    st = _state(iso_path)
    return [st.note] if st.note else []


def plan(target_iso: str, edits: Dict[str, str], retail_iso: Optional[str] = None):
    """({disc file: new bytes}, {id: [error]}, log). ``target_iso`` is the image
    to be written (the retail image itself when only checking); with
    ``retail_iso`` the originals are read from there."""
    base = retail_iso or target_iso
    st = _state(base)                   # a cold read outside _LOCK
    with _LOCK:
        if st.es is None:
            return {}, {rid: [st.note] for rid in edits}, []
        tmp = Path(tempfile.mkdtemp(prefix="xs2-txexe-"))
        try:
            errors = st.tree(edits, tmp)
            same = retail_iso is None or Path(retail_iso).resolve() == Path(target_iso).resolve()
            try:
                changes, problems, log = exetext._plan(target_iso, str(tmp), None if same else retail_iso,
                                                       _sets=_SETS)
            except exetext.ExeError as e:
                changes, problems, log = {}, [str(e)], []
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        edited = [rid for rid in edits if rid in st.by_id and edits[rid] != st.by_id[rid]["src"]]
        for msg in problems:
            m = _PROBLEM.match(msg)
            hit: List[str] = []
            if m:
                name, role = st.names.get(m.group(1), (m.group(1), ""))
                rid = row_id(name, role, int(m.group(2), 16))
                # an overlay copy's refusal belongs to the boot program's row that carries the edit
                hit = [r for r in [rid] + st.twin.get(rid, []) if r in edits][:1]
                msg = m.group(3)
            else:
                t = _TWIN.match(msg)
                if t:
                    va = int(t.group(1), 16)
                    hit = [r for r in edits if st.where.get(r, ("", "", -1))[2] == va][:1]
                    msg = t.group(2)
            for rid in (hit or edited):
                errors.setdefault(rid, []).append(msg)
        return changes, errors, log


def validate(edits: Dict[str, str], iso_path: Optional[str] = None) -> Dict[str, List[str]]:
    if not iso_path:
        return {}
    if not edits:
        _state(iso_path)
        return {}
    return {k: v for k, v in plan(iso_path, edits)[1].items() if v}


def critical(iso_path: str, edits: Dict[str, str]) -> Dict[str, str]:
    """{id: the original text} for every edit that changes a string the game reads as data (a row
    locked with ``LOCK_DATA``): a file name, a module argument, a data tag, a table. One changed
    letter there can leave the disc at a black screen, so a build refuses them by name
    (``txbuild``), whatever wrote them into the project: an older editor that still showed the
    row, an imported TSV, a hand-edited file."""
    st = _state(iso_path)
    return {rid: st.by_id[rid]["src"] for rid, text in edits.items()
            if rid in st.by_id and st.by_id[rid].get("lock") == LOCK_DATA and text != st.by_id[rid]["src"]}


def apply(out_iso: str, retail_iso: str, edits: Dict[str, str], log=print) -> List[str]:
    """Write the edited strings into ``out_iso`` in place (same file sizes).
    Run after the text family: text-import refuses an image whose executable
    is no longer the retail one."""
    if Path(out_iso).resolve() == Path(retail_iso).resolve() or (
            os.path.exists(out_iso) and os.path.exists(retail_iso) and os.path.samefile(out_iso, retail_iso)):
        raise FamilyError("the output is the retail image; refusing to patch it")
    import repack
    changes, errors, plog = plan(out_iso, edits, retail_iso)
    if errors:
        lines = [f"  {k}: {m}" for k, ms in sorted(errors.items()) for m in ms]
        raise FamilyError(f"{len(errors)} program string(s) cannot be written:\n" + "\n".join(lines[:60]))
    for name, data in changes.items():
        try:
            repack.patch_fs_file(out_iso, name, data, verbose=False)
        except repack.RepackError as e:
            raise FamilyError(str(e)) from None
    n = sum(1 for line in plog if " -> " in line)
    if changes:
        log(f"program strings: {n} written in place in {', '.join(sorted(changes))}")
    return sorted(changes)


def write_tree(iso_path: str, edits: Dict[str, str], folder: str) -> Dict[str, Tuple[str, str]]:
    """Write an exe-export tree holding the files ``edits`` touch and its
    manifest. -> {id: (tree file, piece key)}."""
    st = _state(iso_path)
    with _LOCK:
        if st.es is None:
            raise FamilyError(st.note)
        errors = st.tree(edits, Path(folder))
        if errors:
            lines = [f"  {k}: {m}" for k, ms in sorted(errors.items()) for m in ms]
            raise FamilyError(f"{len(errors)} program string(s) cannot be written:\n" + "\n".join(lines[:60]))
        return {rid: st.where[rid][:2] for rid in edits
                if rid in st.by_id and edits[rid] != st.by_id[rid]["src"]}


def row_of(iso_path: str, rel: str, head: str) -> Optional[str]:
    """The row id of a tree block a kit tool names (``rel`` the tree file, ``head``
    what follows ``### ``: ``@0xADDRESS ...``)."""
    st = _state(iso_path)
    hit = st.names.get(rel) if st.es is not None else None
    m = re.match(r"@0x([0-9a-fA-F]{8})", head)
    if not hit or not m:
        return None
    rid = row_id(hit[0], hit[1], int(m.group(1), 16))
    if rid in st.by_id and st.by_id[rid].get("lock"):
        return next((t for t in st.twin.get(rid, []) if not st.by_id[t].get("lock")), rid)
    return rid if rid in st.by_id else None


def read_tree(iso_path: str, folder: str, where: Dict[str, Tuple[str, str]]) -> Dict[str, str]:
    """The display text of those rows as a tree a tool rewrote now holds them."""
    out: Dict[str, str] = {}
    views: Dict[str, _Blocks] = {}
    for rid, (tname, key) in where.items():
        if tname not in views:
            with open(Path(folder) / tname, encoding="utf-8-sig", newline="") as fh:
                views[tname] = _Blocks(fh.read())
        piece = next((p for p in views[tname].pieces if p.key == key), None)
        if piece is None:
            raise FamilyError(f"{tname}: the string of {rid} is no longer in the tree")
        out[rid] = tc.display_text(piece.tree, "exe")
    return out


def read_back(out_iso: str, retail_iso: str, ids: Iterable[str]) -> Dict[str, str]:
    """The text at each id's address in ``out_iso``'s executables (the
    addresses and slots are the retail scan's: strings never move)."""
    from iso9660 import IsoImage
    st = _state(retail_iso)
    if st.es is None:
        return {}
    iso = IsoImage(out_iso)
    try:
        on_disc = dict((role, n) if role == "boot" else (n, n) for n, role in exetext.disc_executables(iso))
        data = {name: bytes(iso.read_file(on_disc["boot" if exe.role == "boot" else name]))
                for name, exe in st.es.exes.items() if ("boot" if exe.role == "boot" else name) in on_disc}
    finally:
        iso.close()
    out = {}
    for rid in ids:
        hit = st.where.get(rid)
        if hit is None:
            continue
        tname, _key, va = hit
        name = st.names[tname][0]
        s = st.es.strings[name][va]
        if name not in data:
            continue
        out[rid] = tc.display_text(exetext.show(tc.codec("exe"), _read_string(data[name], s)), "exe")
    return out


def _read_string(data: bytes, s) -> bytes:
    """The string in a slot, read the way the export reads one: with control codes, to
    the first 0x00 in a character position (``exetext.print_tokens``; a code's parameter
    may be 0x00), else to the first 0x00; never past the slot."""
    end = s.off + max(s.max, len(s.raw)) + 1        # the code may point inside a string: its slot ends there
    slot = data[s.off:end] + b"\0"
    j = slot.find(b"\0")
    if exetext.has_controls(slot[:j]) or (slot[:1] and 0 < slot[0] < 0x20 and slot[0] not in (9, 10)):
        try:
            _toks, term = exetext.print_tokens(slot, 0, len(slot))
            return slot[:term]
        except exetext.PrintError:
            pass
    return slot[:j]


# ---------------------------------------------------------------------------
# selftest
# ---------------------------------------------------------------------------

def sample_edits(iso_path: str, n: int = 8) -> Dict[str, str]:
    from txfam_txt import translate
    edits: Dict[str, str] = {}
    groups: Counter = Counter()
    for r in rows(iso_path):
        if r["lock"] or r["hide"] or r["ctx"] or groups[r["grp"]] >= n // 2 + 1 or len(edits) >= n:
            continue
        room = r["lim"] - len(tc.from_display(r["src"], FIELD, "exe")[0])
        words = tc.strip_tokens(r["src"]).replace("\n", "")
        for phrase in ("Élève à la fenêtre"[:max(2, len(words) + room)], "Été", "Si"):
            text = translate(r["src"], phrase)
            if text == r["src"] or validate({r["id"]: text}, iso_path):
                continue
            edits[r["id"]] = text
            groups[r["grp"]] += 1
            break
    return edits


# The 131 program strings an editor of 2026-11-26 still showed and no player sees (USA Disc 1; the
# list of /xs2-arabic/cover/exe-unsafe.txt). A project that changed all of them hung at boot.
_NOT_TEXT_BOOT = """
    0063e540 0063f700 00645178 00685100 00685130 00685150 00688690 00689480 006894a8 0068ba78 0068bb10
    0068bc40 0068bc80 0068bca8 0068bf70 0068c450 0068c460 0068c480 0068c740 0068d280 0068d2a0 0068dec8
    0068e2a8 0068e308 0068eac0 0068f3e0 0068f400 0068f990 0068fae8 0068fc38 0068fc70 0068fc88 0068fca0
    00690248 00690300 00690308 00690328 00690338 00690340 00690348 00690f88 00691c60 00691c68 00691ca8
    00691cb0 006923b8 00692c00 00693208 00693210 00693218 00693220 00693228 00693230 00693240 006932d0
    00693490 00693498 006937c0 00693f88 00693fb0 00694020 006956d8 00695aa8 00695ad0 00696090 006973f8
    00697450 00697468 00697470 00697478 00698c00 00698c08 00699050 00699078 006990e0 006990f8 00699128
    00699140 00699168 006991b8 006991d0 00699208 00699240 00699338 00699498 006994b8 0069a4f8 0069ac20
    0069cef8 0069d0e8 0069d128 0069d150 0069d158 0069d160 0069d168 0069d178 0069d190 0069d280 0069d2a8
    0069d2c0 0069d2e0 0069d2e8 0069d300 0069d338 0069d340 0069d418 0069dab0 0069dc90 0069dc98 0069dd70
    0069df60 0069df68 0069e000 0069e008 0069e010 0069e018 0069e020 0069e028 00a83598 00a835a8 00a835c0
    00a835f0 00a83608 00a83618 006897a0 006898a8
"""
_NOT_TEXT_OV01 = "00aba9f0 00abab28 00abab30 00abab40 00abaf00"
# the three of them that hang the boot when changed alone (see the notes above _judge)
_HANGS = ("00685100", "00685130", "0069df60")
# labels and prompts a player does see: window headers, status words, the memory-card screen
_SHOWN_BOOT = """
    0068aa20 0068aa30 0068aa40 0068aa50 0068aa70 0068aa88 0068aa98 0068aaa8 0068aab8 0068ab18 0068ab28 0068ab38
    0068ab48 0068b688 0068b800 0069d530 0069d548 0069d620 0069d628 0069d630 0069d690 0069d698 0069d6a0 0069d730
    0069d740 0069d8c8 0069da70 0068b0d0 0068b3a0 0069d688 0068aa10 0068aaf8 0068b678 0068d430 0069d660 0069d9c8
    0069d938 0069d940 0069d968 0069d9b0 00a83180 00a831c8 00a83228 00a83280 00a832d8 00a83348 00a83390 00688430
    003ec9a8 0068af80 0068b128 0068b178 0068b258 0068b448 002b78c0 002bd030 002bd0f0
"""


def _rule_tests(chk) -> None:
    """The rules that need no disc: what one word, one path, one sentence is taken for."""
    def j(src, raw=None, notes="", use=None):
        return _judge(notes, src, src.encode("latin-1") if raw is None else raw, use)

    data = ["cdrom0:\\IOP\\IOPRP271.IMG;1", "pfs1:/Your Saves", "spucore=1", "vag=256", ".IRX;1", ".OVL;1",
            "%s,256M,PFS", "<R3>", "CFEventTool", "VPadSet", "ETGet", "host0:/home/xeno/work/snap/game0000.jpg",
            "yosikawa\\font.xtx", "kon"]
    bad = [t for t in data if j(t)[1] != LOCK_DATA or not j(t)[0]]
    chk(not bad, f"rules: paths, key=value, ;1 names, tags and CamelCase names are hidden and locked ({bad})")
    text = ["  Select", "  Configuration", "  Instruction", "  Controller", "  Extra", "  Time", "Next Lv",
            "NO  DATA", "NO DATA", "Eva", "EXP", "HP", "W.ATK.", "C.Pt :", ":Sell", "/ Lv ", "RESULT", "%dG",
            "No items to sell.", "You found Segment Address No. %d!", "Canaan", "Eatk",
            "Use the L1 and R1 buttons to switch pages.\\nPress &04 to go back.",
            "\u27e619\u27e7\u27e603\u27e7No memory card (8MB) (for PlayStation\u27e6A4\u27e7\u27e6A5\u27e72)\nin MEMORY CARD slot 1."]
    bad = [t for t in text if j(t, tc.from_display(t, FIELD, "exe")[0]) != (None, None, None)]
    chk(not bad, f"rules: labels, status words and prompts stay shown and open ({bad})")
    chk(j("A seek error has occured.", b"\x0b\x15\x02\x01A seek error has occured.")[0] is None
        and j("heap error")[0] == "a developer or library message" and j("heap error")[1] is None,
        "rules: 'error' in a prompt with print codes is text; in a bare message it is a developer's")
    chk(j("Eva", notes="# probably not text: these 4 bytes are also an address")[0] is None
        and j(" / ", notes="# probably not text: these 4 bytes are also an address")[:2]
        == ("not text: the bytes are an address", None)
        and j("\xd8\xcei", b"\xd8\xce\x69", "# probably not text")[1] == LOCK_DATA,
        "rules: three letters that read as an odd address are a label; a byte that is no character locks")
    chk(j("x", b"\x02Pd\x092F\n\x1e2\x0c\x1e2")[1] == LOCK_DATA and j("=\nS\xc1", b"=\nS\xc1")[1] == LOCK_DATA,
        "rules: bytes the print routine cannot read, and bytes with no word, are locked as data")
    for use, (why, lock) in _USE.items():
        if j("Fade", use=use) != (why, lock, None):
            chk(False, f"rules: use {use!r} gives its reason and lock")
            break
    else:
        chk(True, f"rules: each of the {len(_USE)} uses the code analysis reports hides and locks its row")
    ja = "\u4e88\u5099\uff11".encode("euc_jp")                       # 予備１
    got = _judge("", ja.decode("latin-1"), ja)
    chk(got == (PLACEHOLDER, None, "\u4e88\u5099\uff11"), f"rules: a Japanese developer placeholder is hidden with its reading ({got})")
    chk(_placeholder("PlayStation\xa4\xa52 MEMORY CARD") is None and _placeholder("Caf\xe9") is None,
        "rules: one Japanese pair inside English, or an accented letter, is no placeholder")


def _safety_tests(chk, st: "_State") -> None:
    """USA discs: none of the strings the game reads as data is offered or can be written, the
    labels a player sees still are, and an edit of a boot-critical row is refused by name."""
    boot_name = next((n for n, e in st.es.exes.items() if e.role == "boot"), None)
    if not st.es.known or boot_name is None or "OV01.OVL" not in st.es.exes:
        print("note: not the retail USA executables: the list of known rows is not checked")
        return
    ids = [f"{FAM}:BOOT:{a}" for a in _NOT_TEXT_BOOT.split()] + [f"{FAM}:OV01.OVL:{a}" for a in _NOT_TEXT_OV01.split()]
    missing = [i for i in ids if i not in st.by_id]
    open_ = [i for i in ids if i in st.by_id and not (st.by_id[i]["hide"] and st.by_id[i]["lock"])]
    chk(len(ids) == 131 and not missing and not open_,
        f"safety: the {len(ids)} strings the game reads as data are hidden and locked "
        f"(missing {missing[:3]}, still open {open_[:5]})")
    # the code analysis itself, one known string per kind (exetext.ExeSet.use_of on the retail files)
    want = {"00685100": "data", "0069e000": "data", "00697468": "library", "00690300": "library",
            "0069d280": "name", "0068d2a0": "name", "006990e0": "addresses", "0069d150": "debug",
            "00a83598": "debug", "006894a8": "console", "0068bb10": "console", "0068c450": "unused",
            "0068b688": None, "0069d688": None, "00a83348": None, "0068d430": None}
    got = {a: st.es.use_of(boot_name, st.es.strings[boot_name][int(a, 16)]) for a in want}
    chk(got == want, "safety: the code analysis names each kind of use, and none for a label or a prompt "
                     f"({ {a: (got[a], w) for a, w in want.items() if got[a] != w} })")
    chk(set(_USE) == {u for u in want.values() if u}, "safety: every kind of use has a string in that check")
    hang = [f"{FAM}:BOOT:{a}" for a in _HANGS]
    chk(all(st.by_id[i]["lock"] == LOCK_DATA for i in hang),
        "safety: the three rows that hang the boot when changed are locked as data: "
        + "; ".join(repr(st.by_id[i]["src"]) for i in hang))
    shown = [f"{FAM}:BOOT:{a}" for a in _SHOWN_BOOT.split()]
    closed = [i for i in shown if i not in st.by_id or st.by_id[i]["hide"] or st.by_id[i]["lock"]]
    chk(not closed, f"safety: {len(shown)} labels and prompts a player sees are still shown and open "
                    f"(closed: {[(i, st.by_id.get(i, {}).get('hide')) for i in closed[:4]]})")
    n_shown = sum(1 for r in st.rows if not r["hide"])
    chk(100 <= n_shown <= 140, f"safety: {n_shown} program strings are shown (122 on 2026-11-27)")
    star = {i: ("*" + st.by_id[i]["src"][1:]) for i in hang}
    e = validate(star, st.iso_path)
    chk(sorted(e) == sorted(hang) and all("locked" in e[i][0] and "file name" in e[i][0] for i in hang),
        f"safety: an edit of each is refused on its own row ({(e.get(hang[0]) or ['?'])[0][:60]})")
    crit = critical(st.iso_path, {**star, hang[0]: st.by_id[hang[0]]["src"],
                                  shown[0]: "x", f"{FAM}:BOOT:0069d150": "XDGE"})
    chk(sorted(crit) == sorted(hang[1:]) and crit[hang[1]] == "spucore=1",
        f"safety: critical() names the changed data rows only, not an unchanged one, a label or a debug word "
        f"({sorted(crit)})")
    locked = [r for r in st.rows if r["lock"]]
    chk(all(r["hide"] for r in locked), f"safety: every locked row is also hidden ({len(locked)} locked)")
    ja = [r for r in st.rows if r.get("src_ja")]
    chk(ja and all(r["hide"] == PLACEHOLDER for r in ja) and not any(r.get("src_ja") for r in st.rows if not r["hide"]),
        f"safety: {len(ja)} Japanese developer strings are hidden as placeholders, none is shown")


def _lock_tests(chk) -> None:
    """F44: a cold read of one image does not hold up another image's; two
    callers for one image share one read; a failed read is tried again."""
    import tempfile
    real = _State
    gate, built, fail = threading.Event(), [], [True]

    class Fake:
        def __init__(self, path):
            built.append(path)
            if path.endswith("a.iso"):
                gate.wait(10)
            if path.endswith("c.iso") and fail[0]:
                fail[0] = False
                raise OSError("test read error")
            self.iso = self
            self.path = path

        def close(self):
            pass

    g = globals()
    with tempfile.TemporaryDirectory() as tmp:
        a, b, c = (str(Path(tmp, n).resolve()) for n in ("a.iso", "b.iso", "c.iso"))
        for p in (a, b, c):
            Path(p).write_bytes(b"x")
        g["_State"] = Fake
        try:
            got = {}
            ts = [threading.Thread(target=lambda i=i: got.__setitem__(i, _state(a))) for i in range(2)]
            for t in ts:
                t.start()
            time.sleep(0.2)
            t0 = time.time()
            sb = _state(b)
            chk(sb.path == b and time.time() - t0 < 2 and not gate.is_set(),
                "locks: another image is read while a cold read of one image is still running")
            gate.set()
            for t in ts:
                t.join(10)
            chk(got.get(0) is got.get(1) and got.get(0) is not None and built.count(a) == 1,
                "locks: two callers for one image share one read")
            try:
                _state(c)
                first = "no error"
            except OSError as e:
                first = str(e)
            chk(first == "test read error" and _state(c).path == c,
                "locks: after a failed read the next caller reads again")
        finally:
            gate.set()
            g["_State"] = real
            with _LOCK:
                for k in [k for k in _STATES if k[0] in (a, b, c)]:
                    del _STATES[k]


def selftest(iso_path: str, scratch: Optional[str] = None) -> int:
    ok = True

    def chk(cond, what):
        nonlocal ok
        print(("ok   " if cond else "FAIL ") + what)
        ok = ok and bool(cond)

    _lock_tests(chk)
    _rule_tests(chk)
    t0 = time.time()
    st = _state(iso_path)
    if st.es is None:
        print("note:", st.note)
        chk(not st.rows, "no rows on a build whose executables the kit does not read")
        print("selftest", "passed" if ok else "FAILED")
        return 0 if ok else 1
    rs = st.rows
    print(f"{Path(iso_path).name}: {len(rs)} program strings ({time.time() - t0:.1f} s)")
    for g in GROUPS.values():
        sub = [r for r in rs if r["grp"] == g]
        print(f"     {g:<40} {len(sub):>5} rows, {sum(1 for r in sub if not r['hide']):>4} shown")
    why = Counter(r["hide"] for r in rs if r["hide"])
    for w, n in why.most_common():
        print(f"     hidden: {n:>5}  {w}")
    chk(len({r["id"] for r in rs}) == len(rs), "row ids are unique")
    chk(len(rs) == sum(len(v) for v in st.es.strings.values()), "one row per string exe-export lists")
    _safety_tests(chk, st)
    # what coverage.py reads with the print function's grammar is shown
    t = time.time()
    changes, errors, _ = plan(iso_path, {})
    chk(not changes and not errors, f"no edits: nothing planned ({time.time() - t:.2f} s)")
    t = time.time()
    r0 = next(r for r in rs if not r["lock"] and not r["hide"])
    changes, errors, _ = plan(iso_path, {r0["id"]: r0["src"]})
    chk(not changes and not errors, "a translation equal to its original changes nothing")
    # every row's display text goes back to the export's own body
    wrong = sum(1 for tname, v in st.views.items() for p in v.pieces
                if tc.tree_text(tc.display_text(p.tree, "exe"), "exe") != p.tree)
    chk(wrong == 0, f"display text -> tree text gives every block's own text back ({wrong} differ)")
    edits = sample_edits(iso_path)
    chk(len(edits) >= 4, f"{len(edits)} sample edits: " + "; ".join(repr(v[:24]) for v in list(edits.values())[:4]))
    t = time.time()
    changes, errors, log = plan(iso_path, edits)
    chk(changes and not errors, f"the sample edits plan {len(changes)} executable(s) ({time.time() - t:.2f} s)")
    # refusals name their row
    conv = next((r for r in rs if "%" in r["src"] and not r["lock"] and "keep every % code" in r["ctx"]), None)
    probes = [(r0["id"], r0["src"] + "x" * (r0["lim"] + 1), "a string over its slot")]
    if conv:
        probes.append((conv["id"], conv["src"].replace("%", "", 1)[:max(1, conv["lim"])], "a dropped % conversion"))
    twin = next((r for r in rs if r["lock"] and "same string" in r["lock"]), None)
    if twin:
        probes.append((twin["id"], "x", "an overlay copy of a boot string"))
    for rid, text, what in probes:
        e = validate({**dict(list(edits.items())[:2]), rid: text}, iso_path)
        chk(list(e) == [rid], f"{what} is refused on its own row ({(e.get(rid) or ['?'])[0][:70]})")
    tw = next((r for r in rs if not r["lock"] and not r["hide"] and st.twin.get(r["id"])), None)
    if tw:
        text = tw["src"].replace("memory", "MEMORY").replace("Start", "START")
        if text == tw["src"]:
            text = tw["src"][:-1] + ("!" if not tw["src"].endswith("!") else ".")
        ch, er, _ = plan(iso_path, {tw["id"]: text})
        chk(not er and len(ch) == 2, f"a string that is in the boot program and an overlay is written in both "
                                     f"({sorted(ch)}{'; ' + str(er)[:80] if er else ''})")
        edits[tw["id"]] = text
    # the same edits through exe-export + exe-import's plan
    import contextlib
    import io
    work = Path(scratch or tempfile.mkdtemp(prefix="xs2-txexe-st-"))
    work.mkdir(parents=True, exist_ok=True)
    # a folder of our own: --scratch may already hold an "exe-tree" of the user's
    tree = Path(tempfile.mkdtemp(prefix="txfam-exe-tree-", dir=str(work)))
    with contextlib.redirect_stderr(io.StringIO()):
        exetext.export(iso_path, str(tree))
    same = all((tree / t).read_text(encoding="utf-8") == v.render({}) for t, v in st.views.items())
    chk(same, "the family's text is exe-export's tree, file for file")
    with _LOCK:
        st.tree(edits, tree)
    with contextlib.redirect_stderr(io.StringIO()):
        kit, problems = exetext.plan(iso_path, str(tree))
    mine, errors, _ = plan(iso_path, edits)
    chk(not problems and not errors and kit == mine, f"exe-import plans the same bytes ({sorted(kit)})")
    if scratch:
        import txbuild
        out = work / "txfam_exe-selftest.iso"
        if out.exists():
            out.unlink()
        how = txbuild.clone(Path(iso_path), out, print)
        wrote = apply(str(out), iso_path, edits, log=print)
        back = read_back(str(out), iso_path, [r["id"] for r in rs])
        bad = [k for k, v in edits.items() if back.get(k) != v]
        chk(not bad, f"{how}: {len(edits)} strings read back from {wrote} (wrong: {bad[:3]})")
        twins = [t for k in edits for t in st.twin.get(k, [])]
        chk(all(back.get(t) == edits[next(k for k in edits if t in st.twin.get(k, []))] for t in twins),
            f"their overlay copies read back alike ({len(twins)})")
        other = [r["id"] for r in rs if r["id"] not in edits and r["id"] not in twins and back.get(r["id"]) != r["src"]]
        chk(not other, f"no other string of the copy changed ({len(other)} differ: {other[:3]})")
        out.unlink()
    shutil.rmtree(tree, ignore_errors=True)
    print("selftest", "passed" if ok else "FAILED")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("selftest")
    s.add_argument("--iso", required=True)
    s.add_argument("--scratch")
    d = sub.add_parser("dump")
    d.add_argument("--iso", required=True)
    d.add_argument("--hidden", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        return selftest(a.iso, a.scratch)
    for r in rows(a.iso):
        if r["hide"] and not a.hidden:
            continue
        print(f"{r['id']}\t{r['grp']}\tlim {r['lim']}\t{r['src']!r}" + (f"\tLOCK" if r["lock"] else "")
              + (f"\tHIDE {r['hide']}" if r["hide"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
