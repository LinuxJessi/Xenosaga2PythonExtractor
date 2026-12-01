"""txfam_txt.py — the translation editor's rows for Episode II's text files.

One family for everything ``text-export`` / ``text-import`` handle (``textpack.py``):

    kind       on the disc                         rows
    bank       cf\\en\\*.sbl, model\\map\\en\\*.sbl    one per string (USA)
    inline     cf\\*.sb, model\\map\\*.bin            one per string (Japan, the demo)
    menu       yosikawa\\*.txd                      one per string
    battle     yamamoto\\batdat.us | .bin           one per string
    quest      iwase\\*.txt                         one per quoted text
    subtitle   movie\\en\\*.txt | movie\\*.txt        one per cue
    icontitle  carddata.bin | .new                 the save's title

Nothing about the formats is decided here. A row is one block (or one quoted
text, or one cue) of the very text ``text-export`` would write for the object,
taken in memory; an edit puts the translator's text back into that text, and
the object's own ``textpack`` kind rebuilds it and applies its rules
(``Kind.rebuild``, ``Kind.limit``, ``textpack.banner_report``). So the editor
refuses exactly what ``text-import`` refuses, with the same words, and a
project builds the bytes a hand-edited tree would (the selftest plans the
same edits both ways and compares).

Row ids are ``txt:<chain>:<path with />:<key>``: ``txt:0:cf/en/sc1010.sbl:0004``,
``txt:0:yamamoto/batdat.us:S00.000``, ``txt:0:iwase/QuestMes.txt:r1.Subject``,
``txt:1:movie/en/s010100.txt:c3``, ``txt:0:carddata.bin:title``. Chain 0 is the
same on both discs, so its rows carry from a Disc 1 project to Disc 2.

Where a string is shown is read from the scripts (``dialogue.native_calls``):
a bank string a script passes to ``talk.msgDtl`` is field dialogue, to
``cfe.setMes`` a cutscene line, ``talk.smsg`` a message, ``talk.menuAddItem``
a choice, ``bat.msgPut`` a battle line, ``bat.namePut`` a battle banner. The
call's place in the script orders the rows (play order within a scene). A
string no text native receives (effect, motion and voice names) is hidden.
A line a script keeps in a global table (the
first battle tutorials) goes to the native the script passes a computed text
argument to. The speaker of a line is its own ``[Name]`` tag, which is part of the text
(field and message-window lines). Cutscene and battle lines have none, and
the game keeps no speaker for them anywhere else either (``txspeakers``).

Japanese developer text left in the USA data (予備１, ＣＲＥ００６, test
messages) shows through the USA codec as Latin-1 junk. ``txplaceholder``
finds it: the row gets ``src_ja`` (the text read as Japanese) and is hidden as
"developer placeholder, not shown in the game".

Family API (the same as the Episode I kit's families)::

    rows(iso) -> [row]                      id, fam, cat, grp, ord, src, ctx, font, ctl,
                                            measure, px, lim, lock, hide (+ src_ja)
    validate(edits, iso) -> {id: [error]}   nothing is written
    warnings(edits, iso) -> {id: [note]}    battle banners edited unalike or very wide
    plan(iso, edits) -> ({(chain, path): bytes}, {id: [error]}, [note])
    apply(out_iso, retail_iso, edits, log)  patch a copy in place (repack.patch_iso)
    read_back(out_iso, retail_iso, ids) -> {id: display text}

    python3 txfam_txt.py selftest --iso RETAIL.iso [--scratch DIR]
    python3 txfam_txt.py dump --iso RETAIL.iso [--cat "Menus"]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import textpack  # noqa: E402
import txcodec as tc  # noqa: E402
import txplaceholder  # noqa: E402
from textcodec import TextError  # noqa: E402
from txcodec import FIELD, FONT0, FONT1, TxBuildError  # noqa: E402

FAM = "txt"

NATIVE_CAT = {
    "cfe.setMes": "Dialogue — cutscenes",
    "talk.msgDtl": "Dialogue — field",
    "bat.msgPut": "Dialogue — battle",
    "talk.smsg": "Messages & tutorials",
    "talk.menuAddItem": "Choices",
    "bat.namePut": "Battle banners",
}
_NATIVE_RANK = {n: i for i, n in enumerate(NATIVE_CAT)}
CAT_RESOURCE = "Script resources"
MENU_CAT = {"mainmenu.txd": "Menus", "location.txd": "Place names", "tutorial.txd": "Skill tutorial"}
QUEST_CAT = {"questmes.txt": "Quests (Global Samaritan)", "citizen.txt": "Citizens", "treasure.txt": "Treasure"}
BATTLE_GROUPS = {0: "Party names", 1: "Enemy names", 18: "Battle messages"}
CAT_BATTLE, CAT_SUB, CAT_TITLE = "Battle text", "Movie subtitles", "Save title (memory card)"
# a row the export marks #sjis:/#euc: that txplaceholder does not read as a placeholder
JP_DEV = "Japanese developer text left on the disc"
# The field window wraps a line wider than somewhere from 412 to 446 px by itself; 410 px is left
# alone (docs/ALPHABETS.md, "The field window's width, measured on the retail disc"). A guide,
# not a limit: a longer line is wrapped by the game, it only takes more lines of the box.
FIELD_WINDOW_PX = 410
# What a row's ``px`` means (the row field ``px_kind``): PX_WINDOW = the field window above (the
# game wraps the line itself; the speaker tag is not drawn), PX_WIDEST = the widest original line
# of the kind (movie subtitles and cutscene lines are never wrapped; no box width is decoded).
PX_WINDOW, PX_WIDEST = "window", "widest"

# The [Name] tag that starts a field or message-window line. The longest on Disc 1 is 43
# characters ("[Mass-Produced 100-Series Observational Unit]", 152 lines in sc3810), so the old
# 32-character cap left 179 field lines without a speaker; 64 leaves room and still refuses a
# bracket run across a whole line.
SPEAKER_MAX = 64
_SPEAKER = re.compile(r"^\[([^\[\]\n]{1,%d})\]" % SPEAKER_MAX)
# Lines the game shows with no speaker anywhere in its data (txspeakers.NO_SPEAKER says why)
NO_SPEAKER_CATS = (NATIVE_CAT["cfe.setMes"], NATIVE_CAT["bat.msgPut"])
_CFE_PATH = re.compile(r"cfevent/[A-Za-z0-9_\-]+(?:/[A-Za-z0-9_\-]+)*")
_KEY_ERR = re.compile(r"^### (\S+(?: @\S+)?): (.*)$", re.S)
_LINE_ERR = re.compile(r"^line (\d+): (.*)$", re.S)
# _LOCK guards only the _STATES table (F44: a cold read of one disc, about
# 130 s for Japan Disc 1, must not hold up another disc). Each _State is read
# with its own lock (st.lock) and built once per image (_BUILDING).
_LOCK = threading.RLock()
_BUILDING: Dict[str, threading.Lock] = {}


class FamilyError(TxBuildError):
    """An edit set the family cannot write; the message says why."""


def _options(n: int) -> str:
    return f"{n} option" + ("" if n == 1 else "s")


def choice_lines_error(row: dict, text: str) -> Optional[str]:
    """A choice (``talk.menuAddItem``) is one string with one option per line, and
    the script branches on the number of the option picked: a translation with
    another number of lines changes the menu. The error, or None."""
    if row.get("cat") != NATIVE_CAT["talk.menuAddItem"]:
        return None
    want, got = row["src"].count("\n") + 1, text.count("\n") + 1
    if want == got:
        return None
    return (f"this choice has {_options(want)}, one per line; your text has {got} line"
            f"{'' if got == 1 else 's'}. Each line is one option the player picks, and the game "
            f"acts on the option's number: keep {want} lines")


def row_id(chain: int, path: str, key: str) -> str:
    return f"{FAM}:{chain}:{path.replace(chr(92), '/')}:{key}"


def parse_id(rid: str) -> Tuple[int, str, str]:
    fam, chain, path, key = rid.split(":", 3)
    if fam != FAM:
        raise ValueError(f"not a {FAM} row id: {rid}")
    return int(chain), path.replace("/", "\\"), key


# ---------------------------------------------------------------------------
# views: one object's exported text as rows, and back
# ---------------------------------------------------------------------------

class _Piece:
    """One editable string of an object: ``key`` (row id tail), ``tkey`` (the
    key textpack names in its errors), ``tree`` (the text as the export wrote
    it), ``notes`` (the export's comment lines) and where it sits."""
    __slots__ = ("key", "tkey", "tree", "notes", "at", "extra")

    def __init__(self, key, tkey, tree, notes, at, extra=None):
        self.key, self.tkey, self.tree, self.notes, self.at, self.extra = key, tkey, tree, notes, at, extra or {}


class _Blocks:
    """A ``### KEY`` block file (bank, inline, menu, battle, icontitle)."""
    ctl = "us"

    def __init__(self, text: str, key_tokens: int = 1):
        self.lines = text.split("\n")
        self.pieces: List[_Piece] = []
        heads = [i for i, ln in enumerate(self.lines) if ln.startswith("### ")]
        for n, i in enumerate(heads):
            end = heads[n + 1] if n + 1 < len(heads) else len(self.lines)
            body = [j for j in range(i + 1, end) if not self.lines[j].startswith("#")]
            while len(body) > 1 and self.lines[body[-1]] == "":
                body.pop()
            if len(body) != 1:
                raise TextError(f"block {self.lines[i]!r} has {len(body)} text lines, not one")
            toks = self.lines[i][4:].split()
            tkey = " ".join(toks[:key_tokens])
            notes = [self.lines[j] for j in range(i + 1, end) if self.lines[j].startswith("#")]
            self.pieces.append(_Piece(tkey.replace(" ", ""), tkey, self.lines[body[0]], notes, body[0],
                                      {"head": self.lines[i][4:]}))

    def render(self, new: Dict[str, str]) -> str:
        lines = list(self.lines)
        for p in self.pieces:
            if p.key in new:
                lines[p.at] = new[p.key]
        return "\n".join(lines)

    def line_piece(self, n: int) -> Optional[_Piece]:
        return None


_QUOTE_FIELD = re.compile(r"([A-Za-z0-9_]+)[ \t]*:[ \t]*$")


class _Quest:
    """A quest file (``iwase\\*.txt``): one piece per quoted text. Inside the
    quotes the file writes a line break as ``\\n`` and then goes to a new line
    of its own (CR LF, which the game skips); the display text has one line
    break there, and ``\\"`` reads ``"``."""
    ctl = "quest"

    def __init__(self, text: str):
        self.text = text
        self.pieces: List[_Piece] = []
        i, n, rec = 0, len(text), 0
        counts: Counter = Counter()
        while i < n:
            c = text[i]
            if c == '"':
                j = i + 1
                while j < n and text[j] != '"':
                    j += 2 if text[j] == "\\" else 1
                if j >= n:
                    raise TextError("a quote that is never closed")
                line_start = text.rfind("\n", 0, i) + 1
                m = _QUOTE_FIELD.search(text[line_start:i])
                name = m.group(1) if m else "text"
                rec = text.count("\n{", 0, i) or 1
                counts[(rec, name)] += 1
                k = f"r{rec}.{name}" + (f".{counts[(rec, name)]}" if counts[(rec, name)] > 1 else "")
                raw = text[i + 1:j]
                self.pieces.append(_Piece(k, k, self._show(raw), [], (i + 1, j),
                                          {"lead": raw.startswith("\r\n") or raw.startswith("\n"),
                                           "crlf": "\r\n" in text, "line": text.count("\n", 0, i) + 1,
                                           "lines": raw.count("\n") + 1, "field": name, "rec": rec}))
                i = j + 1
            else:
                i += 1

    @staticmethod
    def _show(raw: str) -> str:
        return raw.replace("\r\n", "").replace("\r", "").replace("\n", "").replace('\\"', '"')

    def render(self, new: Dict[str, str]) -> str:
        out, pos = [], 0
        for p in self.pieces:
            a, b = p.at
            if p.key in new:
                eol = "\r\n" if p.extra["crlf"] else "\n"
                body = new[p.key].replace('"', '\\"')
                body = body.replace("\\n", "\\n" + eol)
                out += [self.text[pos:a], (eol if p.extra["lead"] else "") + body]
                pos = b
        out.append(self.text[pos:])
        return "".join(out)

    def line_piece(self, n: int) -> Optional[_Piece]:
        best = None             # an error line can point a little past a piece: the last piece begun before n
        for p in self.pieces:
            if p.extra["line"] <= n < p.extra["line"] + max(p.extra["lines"], 40):
                best = p
                if n < p.extra["line"] + p.extra["lines"]:
                    return p
        return best


_CUE = re.compile(r"^(\+?[0-9][0-9:]*)([ \t]+)(.*)$")


class _Subtitle:
    """A movie's subtitle file: one piece per cue line that carries text. The
    file is kept as it is but for the text after a cue's time."""
    ctl = "us"

    def __init__(self, text: str, ctl: str = "us"):
        self.ctl = ctl
        self.lines = text.split("\n")
        self.pieces: List[_Piece] = []
        n = 0
        for i, ln in enumerate(self.lines):
            core = ln.rstrip("\r")
            if not core.strip() or core.startswith(";"):
                continue
            m = _CUE.match(core)
            if m is None:
                if core[0].isdigit() or core[0] == "+":
                    n += 1                              # a cue that clears the screen: time, no text
                    continue
                break                                   # the first line that is not a cue closes the list
            self.pieces.append(_Piece(f"c{n}", f"c{n}", m.group(3), [], i,
                                      {"time": m.group(1), "pre": m.group(1) + m.group(2),
                                       "cr": ln.endswith("\r"), "line": i + 1}))
            n += 1

    def render(self, new: Dict[str, str]) -> str:
        lines = list(self.lines)
        for p in self.pieces:
            if p.key in new:
                lines[p.at] = p.extra["pre"] + new[p.key] + ("\r" if p.extra["cr"] else "")
        return "\n".join(lines)

    def line_piece(self, n: int) -> Optional[_Piece]:
        return next((p for p in self.pieces if p.extra["line"] == n), None)


class _Obj:
    __slots__ = ("chain", "entry", "kind", "data", "alloc", "sizes", "text", "view", "pieces", "ctl", "stored")

    def __init__(self, chain, entry, kind, data, alloc, sizes, text, view, ctl, stored=(0, "")):
        self.chain, self.entry, self.kind, self.data, self.alloc, self.sizes = chain, entry, kind, data, alloc, sizes
        self.text, self.view, self.ctl, self.stored = text, view, ctl, stored
        self.pieces = {p.key: p for p in view.pieces}


def _view(ctx, kind, path: str, text: str):
    name = kind.name
    if name == "quest":
        v = _Quest(text)
        v.ctl = "quest" if ctx.build == "us" and kind._layout(path) is not None else "sjis"
        return v
    if name == "subtitle":
        return _Subtitle(text, "us" if ctx.build == "us" else "euc")
    v = _Blocks(text, key_tokens=2 if name == "battle" else 1)
    if name == "battle":
        # a string that grows moves the ones after it in its section, so a row is named by its
        # place in the section, not by its offset (textpack's own key, kept in ``tkey``)
        seen: Counter = Counter()
        for p in v.pieces:
            sec = p.tkey.split()[0]
            p.key = f"{sec}.{seen[sec]:03d}"
            seen[sec] += 1
    v.ctl = "sjis" if name == "icontitle" else ("us" if ctx.build == "us" else "euc")
    return v


# ---------------------------------------------------------------------------
# state: one image read once
# ---------------------------------------------------------------------------

class _State:
    def __init__(self, iso_path: str):
        from iso9660 import IsoImage
        self.iso_path = iso_path
        self.iso = IsoImage(iso_path)
        self.ctx = textpack.Context(self.iso)
        self.build = self.ctx.build
        if self.build == "unknown":
            raise FamilyError(f"{Path(iso_path).name} is not a build of Xenosaga Episode II this kit knows "
                              f"({self.iso.boot_elf_name()})")
        self.objs: Dict[Tuple[int, str], _Obj] = {}
        self.skipped: List[str] = []
        for chain, e, kind, stored, data, alloc, sizes in textpack._objects(self.iso):
            info = {"chain": chain, "alloc": alloc, "sizes": sizes, "banners": {}}
            try:
                text = kind.export(self.ctx, e.path, data, info)
                if not text:
                    continue
                if kind.rebuild(self.ctx, e.path, data, text) != data:
                    raise TextError("does not rebuild to the same bytes")
                view = _view(self.ctx, kind, e.path, text)
                if view.render({}) != text:
                    raise TextError("the editor's reading of the file does not give it back")
            except (TextError, ValueError) as ex:
                self.skipped.append(f"{e.path}: left out ({ex})")
                continue
            self.objs[(chain, e.path.lower())] = _Obj(chain, e, kind, data, alloc, sizes, text, view, view.ctl,
                                                      (len(stored), hashlib.sha1(stored).hexdigest()))
        self.uses, self.banners = self._script_uses()
        self.rows: List[dict] = []
        self.by_id: Dict[str, dict] = {}
        self.where: Dict[str, Tuple[_Obj, _Piece]] = {}
        self._make_rows()

    # -- where each script string is shown --------------------------------

    def _script_uses(self):
        """{(chain, bank or script path, index or offset): (native, order)} and the
        battle banners as textpack.banner_report wants them."""
        import dialogue
        import sb
        uses: Dict[tuple, Tuple[str, int]] = {}
        banners: List[Tuple[int, str, int, bytes]] = []
        # per script (lower-case path): where its text lives, and every text argument in code
        # order as (native, bank index or byte offset); txsource pairs two builds with it
        self.calls: Dict[str, Tuple[Tuple[int, str], List[Tuple[str, int]]]] = {}
        self.unread = set()          # (chain, path) of text whose script could not be read
        try:
            disc = dialogue.Disc([self.iso_path])
        except Exception as ex:                       # the rows still come out, uncategorised
            self.skipped.append(f"scripts not walked ({ex}): every script string is listed as dialogue")
            return uses, banners
        for stem, path, battle, chain, entry, bank in dialogue._scene_scripts(disc):
            where = (bank[0], bank[1].path.lower()) if bank else (chain, path.lower())
            try:
                data = disc.read(chain, entry)
                if data[:4] != sb.MAGIC:
                    continue
                script = sb.parse(data)
                calls = list(dialogue.native_calls(script))
            except Exception as ex:
                self.skipped.append(f"{path}: script not walked ({type(ex).__name__}: {ex})")
                self.unread.add(where)
                continue
            strings = None
            self.calls[path.lower()] = (where, [(name, v) for _w, name, args in calls for kind, v in args
                                                if kind == "text" and isinstance(v, int)])
            for n, (_w, name, args) in enumerate(calls):
                for kind, v in args:
                    if kind != "text" or not isinstance(v, int):
                        continue
                    key = where + (v,)
                    old = uses.get(key)
                    if old is None or _NATIVE_RANK.get(name, 99) < _NATIVE_RANK.get(old[0], 99):
                        uses[key] = (name, old[1] if old else n)
                    if name == textpack.BANNER and bank:
                        if strings is None:
                            o = self.objs.get(where)
                            strings = __import__("sbl").parse(o.data) if o else []
                        if v < len(strings):
                            banners.append((bank[0], bank[1].path, v, strings[v]))
            if bank:
                self._global_uses(script, calls, where, uses)
        return uses, banners

    @staticmethod
    def _global_uses(script, calls, where, uses) -> None:
        """Bank lines a script keeps in its globals, not in its code. The first
        battle tutorials (E2_KML03, E2_KML04) hold their lines as text handles
        (0x20 << 16 | .sbl line) in a global table and pass ``table[i]`` to
        ``bat.msgPut``; no ``pushtext`` names them, so ``native_calls`` sees no
        text argument. Such a line goes to the text native the script passes a
        table entry (``ldg.ind``) to (the best ranked, if several)."""
        import struct
        import sb
        found = [(n, name) for n, (_w, name, args) in enumerate(calls)
                 if name in NATIVE_CAT and ("expr", "ldg.ind") in args]
        if not found:
            return
        n0, native = min(found, key=lambda t: (_NATIVE_RANK[t[1]], t[0]))
        g = script.globals_
        for word in struct.unpack(f"<{len(g) // 4}I", g[:len(g) // 4 * 4]):
            if word >> 16 == sb.TEXT_TAG:
                uses.setdefault(where + (word & 0xFFFF,), (native, n0))

    # -- rows ---------------------------------------------------------------

    def _make_rows(self) -> None:
        import smallfiles
        widest: Counter = Counter()
        fonts = None
        for (chain, low), o in self.objs.items():
            name, path = o.kind.name, o.entry.path
            base = low.rsplit("\\", 1)[-1]
            stem = path.rsplit("\\", 1)[-1].rsplit(".", 1)[0]
            growable = set(smallfiles.BATDAT_STRING_FIELDS) if self.build == "us" else set()
            for n, p in enumerate(o.view.pieces):
                src = tc.display_text(p.tree, o.ctl)
                row = {"id": row_id(chain, path, p.key), "fam": FAM, "cat": "", "grp": stem, "ord": n,
                       "src": src, "ctx": "", "font": FIELD, "ctl": o.ctl, "measure": FONT1, "px": None,
                       "lim": None, "lock": None, "hide": None}
                notes = " ".join(p.notes)
                if name in ("bank", "inline"):
                    key = (chain, low if name == "bank" else low, self._use_key(name, p))
                    native, order = self.uses.get(key, ("", None))
                    if not self.uses and not self.skipped:
                        native = ""
                    row["cat"] = NATIVE_CAT.get(native) or (CAT_RESOURCE if self.uses else NATIVE_CAT["talk.msgDtl"])
                    if order is not None:
                        row["ord"] = order
                    else:
                        row["ord"] = 100000 + n
                    if row["cat"] == CAT_RESOURCE:
                        if not native and (chain, low) in self.unread:
                            # its script failed to parse: where (or whether) it is shown is not known
                            row["hide"] = "script not read: where this text is shown is not known"
                        else:
                            row["hide"] = (f"not shown: a script passes it to {native}" if native
                                           else "not shown: no script passes it to a text native")
                    if native == "cfe.setMes":
                        row["measure"] = FONT0
                        if _CFE_PATH.fullmatch(src):
                            # the cutscene's event folder (cfevent/<scene>/<scene>), passed to the same
                            # native as its lines but never drawn (seen in the Japan opening, 2026-11-21)
                            row["lock"] = "a file path the cutscene passes to cfe.setMes, not text"
                            row["hide"] = "file path (cfe.setMes)"
                    elif native in ("talk.msgDtl", "talk.smsg"):
                        # the field window: it wraps and pages a long line itself, and never draws
                        # the [Name] speaker tag at the start (docs/ALPHABETS.md, "Wrapping")
                        row["px"], row["px_kind"] = FIELD_WINDOW_PX, PX_WINDOW
                    m = _SPEAKER.match(src)
                    if m and (row["cat"].startswith("Dialogue") or native == "talk.smsg"):
                        # a message window (talk.smsg) carries the same tag: "[Butch]...", the
                        # Transportation Bureau's announcements, the sc1610 tutorial pages
                        row["ctx"] = m.group(1).strip()
                    if name == "inline":
                        mm = re.search(r"max (\d+) bytes", p.extra["head"])
                        row["lim"] = int(mm.group(1)) if mm else None
                elif name == "menu":
                    row["cat"] = MENU_CAT.get(base, "Menus")
                    row["grp"] = path.rsplit("\\", 1)[-1]
                    if "tutorial command" in notes or "the tutorial skips it" in notes:
                        row["lock"] = "a tutorial command, not text (the game runs it)"
                        row["hide"] = "tutorial command"
                elif name == "battle":
                    m = re.match(r"S(\d+)\.", p.key)
                    sec = int(m.group(1)) if m else -1
                    row["cat"] = CAT_BATTLE
                    row["grp"] = BATTLE_GROUPS.get(sec, f"Section {sec:02d}")
                    mm = re.search(r"max (\d+) bytes", p.extra["head"])
                    if mm and sec not in growable:
                        row["lim"] = int(mm.group(1))
                    row["ctx"] = "in place only" if row["lim"] is not None else ""
                elif name == "quest":
                    row["cat"] = QUEST_CAT.get(base, "Quest files")
                    row["grp"] = f"{path.rsplit(chr(92), 1)[-1]} #{p.extra['rec']:02d}"
                    row["ctx"] = p.extra["field"]
                    lay = o.kind._layout(path)
                    if lay is not None:
                        fields = dict(lay[2])
                        names = [f for f, _ in lay[2]]
                        f = p.extra["field"]
                        if f in fields:
                            k = names.index(f)
                            size = (lay[2][k + 1][1] if k + 1 < len(names) else lay[1]) - fields[f]
                            row["lim"] = size - 1
                    elif self.build == "us":
                        row["hide"] = "not loaded: no code of the USA build reads this file"
                elif name == "subtitle":
                    row["cat"], row["measure"] = CAT_SUB, FONT0
                    row["ctx"] = p.extra["time"]
                elif name == "icontitle":
                    row["cat"], row["grp"] = CAT_TITLE, path
                    row["measure"] = None
                is_ph, src_ja = txplaceholder.classify(src, o.ctl)
                if is_ph:
                    # Japanese developer text left in the USA data, shown through the USA codec
                    # as Latin-1 junk (Í½È÷£± = 予備１): show the Japanese, hide the row
                    row["src_ja"] = src_ja
                    if row["hide"] is None:
                        row["hide"] = txplaceholder.HIDE
                if row["hide"] is None:
                    if "#sjis:" in notes or "#euc:" in notes:
                        row["hide"] = JP_DEV
                    elif not src.strip():
                        row["hide"] = "empty"
                    elif src.strip() == "-reserve-":
                        row["hide"] = "placeholder (-reserve-)"
                    elif not tc.strip_tokens(src).strip():
                        row["hide"] = "codes only, no words"
                if o.entry.compressed:
                    row["lock"] = "stored compressed; the kit does not rewrite compressed text"
                self.rows.append(row)
                self.by_id[row["id"]] = row
                self.where[row["id"]] = (o, p)
        # a width guide for the lines the engine never wraps: the widest retail line of the kind
        try:
            fonts = tc.load_fonts(self.iso_path)
        except Exception:
            fonts = None
        if fonts:
            guide = [r for r in self.rows if r["cat"] in (CAT_SUB, NATIVE_CAT["cfe.setMes"]) and not r["hide"]]
            for r in guide:
                try:
                    data = tc.from_display(r["src"], FIELD, r["ctl"])[0]
                    w = max(fonts[r["measure"]].width_of_bytes(x) for x in data.split(b"\\n"))
                except Exception:
                    continue
                widest[r["cat"]] = max(widest[r["cat"]], w)
            for r in guide:
                if widest[r["cat"]]:
                    r["px"], r["px_kind"] = widest[r["cat"]], PX_WIDEST

    @staticmethod
    def _use_key(name: str, p: _Piece):
        if name == "bank":
            return int(p.key)
        return int(p.key.lstrip("@"), 16)

    # -- edits -> bytes -------------------------------------------------------

    def split(self, edits: Dict[str, str]):
        """{object key: {piece key: tree text}} for the edits that differ from
        the original, and {id: error} for ids this image does not have."""
        per: Dict[Tuple[int, str], Dict[str, str]] = {}
        errors: Dict[str, List[str]] = {}
        for rid, text in edits.items():
            hit = self.where.get(rid)
            if hit is None:
                errors[rid] = ["not a text row of this disc"]
                continue
            o, p = hit
            row = self.by_id[rid]
            if text == row["src"]:
                continue
            if row.get("lock"):
                errors[rid] = [f"locked: {row['lock']}"]
                continue
            why = choice_lines_error(row, text)
            if why:
                errors[rid] = [why]
                continue
            tree = tc.tree_text(text, o.ctl)
            if o.kind.name == "quest":
                tree = tree            # _Quest.render lays the lines out
            elif o.kind.name == "subtitle" and "\t" in text:
                errors[rid] = ["a tab inside a subtitle line (the tab ends the cue's time)"]
                continue
            per.setdefault((o.chain, o.entry.path.lower()), {})[p.key] = tree
        return per, errors

    def rebuild(self, okey, new: Dict[str, str], grow: bool = True):
        """(new bytes or None when unchanged, {piece key: [error]}, [object error])."""
        o = self.objs[okey]
        new = dict(new)
        perr: Dict[str, List[str]] = {}
        oerr: List[str] = []
        blob = None
        by_t = {p.tkey: p.key for p in o.view.pieces}
        while True:
            try:
                blob = o.kind.rebuild(self.ctx, o.entry.path, o.data, o.view.render(new))
                break
            except (TextError, ValueError) as ex:
                msg = str(ex)
                m = _KEY_ERR.match(msg)
                key = by_t.get(m.group(1)) if m else None
                if key is None:
                    lm = _LINE_ERR.match(msg)
                    piece = o.view.line_piece(int(lm.group(1))) if lm else None
                    if piece is not None and piece.key in new:
                        key, msg = piece.key, lm.group(2)
                    elif len(new) == 1:
                        key = next(iter(new))
                elif m:
                    msg = m.group(2)
                if key is None or key not in new:
                    oerr.append(msg)
                    return None, perr, oerr
                perr.setdefault(key, []).append(msg)
                del new[key]                      # report the other rows of the object too
                if not new:
                    return None, perr, oerr
        if blob == o.data:
            return None, perr, oerr
        if o.entry.compressed:
            oerr.append("stored compressed; the kit does not rewrite compressed text")
            return None, perr, oerr
        why = o.kind.limit(self.ctx, o.entry, o.data, blob, o.alloc, o.sizes, grow)
        if why:
            oerr.append(why)
            return None, perr, oerr
        return blob, perr, oerr


_STATES: Dict[tuple, _State] = {}


def _close(st: "_State") -> None:
    with st.lock:                       # not while another thread still reads it
        try:
            st.iso.close()
        except Exception:
            pass


def _state(iso_path: str) -> _State:
    """The cached reading of an image, built outside _LOCK: one build per image
    at a time, other images never wait for it (F44)."""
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
        st.lock = threading.RLock()
        with _LOCK:
            old = [_STATES.pop(k) for k in [k for k in _STATES if k[0] == key[0]]]
            _STATES[key] = st
    for o in old:
        _close(o)
    return st


def forget(iso_path: str) -> None:
    """Drop the cached reading of an image (after it was written to)."""
    p = str(Path(iso_path).expanduser().resolve())
    with _LOCK:
        old = [_STATES.pop(k) for k in [k for k in _STATES if k[0] == p]]
    for o in old:
        _close(o)


# ---------------------------------------------------------------------------
# family API
# ---------------------------------------------------------------------------

def rows(iso_path: str) -> List[dict]:
    return [dict(r) for r in _state(iso_path).rows]


def notes(iso_path: str) -> List[str]:
    return list(_state(iso_path).skipped)


def plan(iso_path: str, edits: Dict[str, str], grow: bool = True):
    """({(chain, path): new bytes}, {id: [error]}, [note]): what text-import
    would plan for a tree with these edits. With any error nothing should be
    written."""
    import sbl
    st = _state(iso_path)
    with st.lock:
        per, errors = st.split(edits)
        changed: Dict[Tuple[int, str], bytes] = {}
        banks: Dict[Tuple[int, str], Tuple[List[bytes], List[bytes]]] = {}
        ids = {okey: {st.where[rid][1].key: rid for rid in edits if rid in st.where
                      and (st.where[rid][0].chain, st.where[rid][0].entry.path.lower()) == okey}
               for okey in per}
        for okey, new in per.items():
            o = st.objs[okey]
            blob, perr, oerr = st.rebuild(okey, new, grow)
            for key, msgs in perr.items():
                errors.setdefault(ids[okey][key], []).extend(msgs)
            # a subtitle's message already names its movie: no ISO path (with backslashes) in front
            pre = "" if o.kind.name == "subtitle" else f"{o.entry.path}: "
            for msg in oerr:
                for key in new:
                    if key not in perr:
                        errors.setdefault(ids[okey][key], []).append(pre + msg)
            if blob is None:
                continue
            if o.kind.name == "bank":
                banks[okey] = (sbl.parse(o.data), sbl.parse(blob))
            changed[(o.chain, o.entry.path)] = blob
        out_notes: List[str] = []
        if banks:
            problems: List[str] = []
            # every bank of the disc takes part: copies of one banner in untouched banks count
            full = {k: (sbl.parse(o.data),) * 2 for k, o in st.objs.items() if o.kind.name == "bank"}
            full.update(banks)
            for key in textpack.banner_report(st.ctx, st.banners, full, problems, out_notes):
                changed.pop((key[0], st.objs[(key[0], key[1].lower())].entry.path), None)
            for msg in problems:
                m = re.match(r"^(.*?): ### (\d{4}) (.*)$", msg, re.S)
                hit = None
                if m:
                    hit = next((rid for okey, km in ids.items() for k, rid in km.items()
                                if k == m.group(2) and st.objs[okey].entry.path == m.group(1)), None)
                if hit:
                    errors.setdefault(hit, []).append(m.group(3))
                else:
                    for okey in banks:
                        for rid in ids[okey].values():
                            errors.setdefault(rid, []).append(msg)
        return changed, errors, out_notes


def subtitle_room(iso_path: str, rid: str, edits: Dict[str, str]) -> Optional[dict]:
    """The shared byte room of the movie ``rid`` is a subtitle of, with the edits of
    that movie in ``edits`` (other ids are ignored):
    {"movie", "spare", "used", "left", "note"}. ``spare`` is how much longer the
    movie's packed cues may get than the original (``moviesub.room``), ``used``
    how much longer these edits make them (negative: shorter). None for a row
    that is not a subtitle, or text that does not pack (the check says why)."""
    import moviesub
    st = _state(iso_path)
    hit = st.where.get(rid)
    if hit is None or hit[0].kind.name != "subtitle":
        return None
    o = hit[0]
    with st.lock:
        new: Dict[str, str] = {}
        for k, text in edits.items():
            h = st.where.get(k)
            if h is None or h[0] is not o or text == st.by_id[k]["src"]:
                continue
            new[h[1].key] = tc.tree_text(text, o.ctl)
        try:
            a = moviesub.packed_size(o.data)
            blob = st.ctx.subcodec.from_text(o.view.render(new)) if new else o.data
            b = moviesub.packed_size(blob)
        except Exception:
            return None
    spare, used = moviesub.room(o.data), b - a
    movie = o.entry.path.replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0]
    left = spare - used
    if left >= 0:
        note = (f"this movie ({movie}): its subtitles may be {spare} byte{'' if spare == 1 else 's'} longer "
                f"in total than the original; {max(used, 0)} used, {left} left. All its lines share this room")
    else:
        note = (f"this movie ({movie}): its subtitles may be {spare} byte{'' if spare == 1 else 's'} longer "
                f"in total than the original; these lines use {used}, {-left} too many")
    return {"movie": movie, "spare": spare, "used": used, "left": left, "note": note}


def validate(edits: Dict[str, str], iso_path: Optional[str] = None) -> Dict[str, List[str]]:
    if not iso_path:
        return {}
    if not edits:
        _state(iso_path)
        return {}
    return {k: v for k, v in plan(iso_path, edits)[1].items() if v}


def warnings(edits: Dict[str, str], iso_path: Optional[str] = None) -> Dict[str, List[str]]:
    """Notes that do not stop a build, per row where one can be named."""
    if not iso_path or not edits:
        return {}
    out: Dict[str, List[str]] = {}
    st = _state(iso_path)
    _changed, _errors, notes_ = plan(iso_path, edits)
    for n in notes_:
        m = re.match(r"^(.*?): ### (\d{4}),", n)
        rid = None
        if m:
            rid = next((r for r in edits if r in st.where and st.where[r][1].key == m.group(2)
                        and st.where[r][0].entry.path == m.group(1)), None)
        for r in ([rid] if rid else [r for r in edits if st.by_id.get(r, {}).get("cat") == NATIVE_CAT["bat.namePut"]]):
            out.setdefault(r, []).append(n)
    return out


def apply(out_iso: str, retail_iso: str, edits: Dict[str, str], log=print) -> List[str]:
    """Write the edits into ``out_iso`` (a copy of the retail image) in place.
    Originals are read from ``retail_iso``. Returns the object paths written."""
    if Path(out_iso).resolve() == Path(retail_iso).resolve() or (
            os.path.exists(out_iso) and os.path.exists(retail_iso) and os.path.samefile(out_iso, retail_iso)):
        raise FamilyError("the output is the retail image; refusing to patch it")
    import repack
    changed, errors, notes_ = plan(retail_iso, edits)
    if errors:
        lines = [f"  {k}: {m}" for k, ms in sorted(errors.items()) for m in ms]
        raise FamilyError(f"{len(errors)} text row(s) cannot be written:\n" + "\n".join(lines[:60]))
    for n in notes_:
        log("note: " + n)
    if not changed:
        return []
    try:
        reports = repack.patch_iso(out_iso, changed, verbose=False, grow=True)
    except repack.RepackError as e:
        raise FamilyError(str(e)) from None
    forget(out_iso)
    for r in reports:
        if r.relocated_lba is not None:
            log(f"note: chain{r.chain} {r.path} grew past its slot and was moved to the end of the image "
                f"(sector {r.relocated_lba}); its loader's room was read from the code. A moved file has been "
                f"seen working once in the running game (a Japan scene script, cf\\sc8001.sb, PCSX2, "
                f"2026-11-21); a moved USA text bank has not: check this one in the game")
    return [p for _c, p in changed]


def write_tree(iso_path: str, edits: Dict[str, str], folder: str) -> Dict[str, Tuple[str, str]]:
    """Write a text-export tree holding the files ``edits`` touch (every other
    string of those files as on the disc) and its manifest, as ``text-import``
    and ``lang-scan`` read one. -> {id: (file relative to the folder, piece key)}."""
    root = Path(folder)
    st = _state(iso_path)
    with st.lock:
        per, errors = st.split(edits)
        if errors:
            lines = [f"  {k}: {m}" for k, ms in sorted(errors.items()) for m in ms]
            raise FamilyError(f"{len(errors)} text row(s) cannot be written:\n" + "\n".join(lines[:60]))
        manifest = {"format": textpack.FORMAT, "build": st.build, "serials": [st.iso.boot_elf_name() or "?"],
                    "objects": {}}
        where: Dict[str, Tuple[str, str]] = {}
        for okey, new in per.items():
            o = st.objs[okey]
            dest = o.kind.tree_path(root, o.chain, o.entry.path)
            rel = dest.relative_to(root).as_posix()
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(dest, "w", encoding="utf-8", newline="") as fh:
                fh.write(o.view.render(new))
            manifest["objects"][rel] = {"chain": o.chain, "path": o.entry.path, "kind": o.kind.name,
                                        "size": o.stored[0], "sha1": o.stored[1]}
            for rid in edits:
                hit = st.where.get(rid)
                if hit is not None and hit[0] is o and hit[1].key in new:
                    where[rid] = (rel, hit[1].key)
        root.mkdir(parents=True, exist_ok=True)
        (root / textpack.MANIFEST).write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        return where


def row_of(iso_path: str, rel: str, head: str) -> Optional[str]:
    """The row id of a tree block a kit tool names in a message: ``rel`` is the
    file relative to the tree, ``head`` what follows ``### `` (its key first)."""
    st = _state(iso_path)
    with st.lock:
        for o in st.objs.values():
            if o.kind.tree_path(Path("."), o.chain, o.entry.path).as_posix() != rel:
                continue
            toks = head.split()
            for p in o.view.pieces:
                if p.tkey in (" ".join(toks[:2]), toks[0] if toks else ""):
                    return row_id(o.chain, o.entry.path, p.key)
    return None


def read_tree(iso_path: str, folder: str, where: Dict[str, Tuple[str, str]]) -> Dict[str, str]:
    """The display text of the rows ``write_tree`` named, as a tree (one a tool
    rewrote, such as lang-encode's output) now holds them."""
    root = Path(folder)
    out: Dict[str, str] = {}
    st = _state(iso_path)
    with st.lock:
        views: Dict[str, object] = {}
        for rid, (rel, key) in where.items():
            o = st.where[rid][0]
            if rel not in views:
                with open(root / rel, encoding="utf-8-sig", newline="") as fh:
                    views[rel] = _view(st.ctx, o.kind, o.entry.path, fh.read())
            piece = next((p for p in views[rel].pieces if p.key == key), None)
            if piece is None:
                raise FamilyError(f"{rel}: the string of {rid} is no longer in the tree")
            out[rid] = tc.display_text(piece.tree, o.ctl)
    return out


def read_back(out_iso: str, retail_iso: Optional[str], ids: Iterable[str]) -> Dict[str, str]:
    """The display text of ``ids`` as a fresh read of ``out_iso`` gives it."""
    forget(out_iso)
    st = _State(str(Path(out_iso).expanduser().resolve()))
    try:
        return {rid: st.by_id[rid]["src"] for rid in ids if rid in st.by_id}
    finally:
        st.iso.close()


# ---------------------------------------------------------------------------
# selftest
# ---------------------------------------------------------------------------

SAMPLE = "Élève à la fenêtre, ça goûte où Noël a bu"
_SPLIT = re.compile("(" + tc._TOKEN_RE.pattern + r"|\n|^\[[^\]\n]*\])")


def translate(src: str, phrase: str = SAMPLE, cap: Optional[int] = None) -> str:
    """``src`` with its words replaced by ``phrase``: codes, the speaker tag and
    line breaks stay where they are (selftests)."""
    parts = _SPLIT.split(src)
    done = False
    for i in range(0, len(parts), 2):
        if parts[i].strip():
            parts[i] = "" if done else (phrase if cap is None else phrase[:max(1, cap)])
            done = True
    return "".join(parts) if done else src


def sample_edits(iso_path: str, per_cat: int = 3) -> Dict[str, str]:
    """A few valid edits in every category of the image."""
    edits: Dict[str, str] = {}
    seen: Counter = Counter()
    for r in rows(iso_path):
        if r["lock"] or r["hide"] or seen[r["cat"]] >= per_cat:
            continue
        for phrase in (SAMPLE, "Sí, señor", "Été", "Oui"):
            cap = None
            if r["lim"] is not None:
                cap = max(1, r["lim"] - len(tc.from_display(r["src"], FIELD, r["ctl"])[0])
                          + len(tc.strip_tokens(r["src"]).encode("latin-1", "replace")))
            text = translate(r["src"], phrase, cap)
            if r["ctl"] == "sjis":
                continue
            if text == r["src"] or validate({r["id"]: text}, iso_path):
                continue
            edits[r["id"]] = text
            seen[r["cat"]] += 1
            break
    return edits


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
    import json
    import shutil
    import tempfile
    ok = True

    def chk(cond, what):
        nonlocal ok
        print(("ok   " if cond else "FAIL ") + what)
        ok = ok and bool(cond)

    _lock_tests(chk)
    t0 = time.time()
    st = _state(iso_path)
    rs = st.rows
    cats = Counter(r["cat"] for r in rs)
    vis = Counter(r["cat"] for r in rs if not r["hide"])
    print(f"{Path(iso_path).name}: build {st.build}, {len(st.objs)} text objects, {len(rs)} rows "
          f"({time.time() - t0:.1f} s)")
    for c, n in cats.items():
        print(f"     {c:<28} {n:>6} rows, {vis[c]:>6} shown")
    for s in st.skipped[:8]:
        print("     note:", s)
    chk(len({r["id"] for r in rs}) == len(rs), "row ids are unique")
    chk(all(parse_id(r["id"])[0] == st.where[r["id"]][0].chain for r in rs[:2000]), "ids parse back to their chain")
    # speakers: every shown field / message line that starts with a [Name] tag has it as its ctx
    # (the long "[Mass-Produced 100-Series Observational Unit]" included); cutscene and battle
    # lines never get one (the game has none for them, txspeakers.NO_SPEAKER)
    tagged = [r for r in rs if not r["hide"] and r["cat"] in (NATIVE_CAT["talk.msgDtl"], NATIVE_CAT["talk.smsg"])
              and re.match(r"^\[[^\[\]\n]+\]", r["src"])]
    untold = [r["id"] for r in tagged if not r["ctx"]]
    chk(not untold, f"{len(tagged)} field and message lines with a [Name] tag all have it as speaker "
                    f"({len(untold)} without: {untold[:3]})")
    nospk = [r for r in rs if r["cat"] in NO_SPEAKER_CATS]
    chk(not any(r["ctx"] for r in nospk), f"{len(nospk)} cutscene and battle lines carry no speaker")
    m = _SPEAKER.match("[Mass-Produced 100-Series Observational Unit]There is no need for concern.")
    chk(m and m.group(1) == "Mass-Produced 100-Series Observational Unit" and not _SPEAKER.match("[" + "x" * 80 + "]"),
        "a 43-character [Name] tag is a speaker, an 80-character bracket run is not")
    # the rows are the export's strings: counts agree with textpack's own counts
    n_kit = sum(o.kind.count(st.ctx, o.data) for o in st.objs.values() if o.kind.name in ("bank", "inline", "menu", "battle"))
    n_rows = sum(1 for r in rs if st.where[r["id"]][0].kind.name in ("bank", "inline", "menu", "battle"))
    chk(n_kit == n_rows, f"one row per string of the banks, menus and battle file ({n_rows} = textpack's {n_kit})")
    # subtitles: the cue rows are the cues the movie player packs
    import moviesub
    bad = []
    for o in st.objs.values():
        if o.kind.name != "subtitle":
            continue
        try:
            first, cues = moviesub.cues(o.data)
        except Exception as ex:
            bad.append(f"{o.entry.path}: {ex}")
            continue
        packed = (1 if first else 0) + sum(1 for _f, ls in cues if any(ls))
        mine = sum(1 for p in o.view.pieces if p.tree.strip())
        if packed != mine:
            bad.append(f"{o.entry.path}: {mine} rows, the player packs {packed} cues with text")
    chk(not bad, f"subtitle rows are the cues the movie player packs ({'; '.join(bad[:3]) or 'every file'})")
    # nothing edited -> nothing planned
    changed, errors, _ = plan(iso_path, {})
    chk(not changed and not errors, "no edits: nothing planned")
    same = {r["id"]: r["src"] for r in rs[:4000]}
    changed, errors, _ = plan(iso_path, same)
    chk(not changed and not errors, "a translation equal to its original changes nothing")
    # every row's display text encodes back to the export's bytes (the object rebuilds to itself)
    rt = 0
    for okey, o in st.objs.items():
        new = {p.key: tc.tree_text(tc.display_text(p.tree, o.ctl), o.ctl) for p in o.view.pieces}
        if o.kind.name == "quest":
            continue                                    # quest texts are re-laid out when edited
        if o.kind.rebuild(st.ctx, o.entry.path, o.data, o.view.render(new)) != o.data:
            rt += 1
    chk(rt == 0, f"display text -> tree text gives every object's own bytes back ({rt} differ)")
    edits = sample_edits(iso_path)
    got = Counter(st.by_id[k]["cat"] for k in edits)
    chk(len(edits) >= 6, f"sample edits in {len(got)} categories: " + ", ".join(f"{c} {n}" for c, n in got.items()))
    changed, errors, notes_ = plan(iso_path, edits)
    chk(not errors and changed, f"the sample edits plan {len(changed)} object(s), no error")
    # refusals carry the row id
    us = st.build == "us"
    probes = []
    r = next((r for r in rs if r["lim"] is not None and not r["lock"] and not r["hide"]), None)
    if r:
        probes.append((r["id"], r["src"] + "x" * (r["lim"] + 4), "a text over its byte limit"))
    r = next((r for r in rs if r["cat"] == "Skill tutorial" and r["lock"]), None)
    if r:
        probes.append((r["id"], "Bonjour", "a tutorial command"))
    r = next((r for r in rs if not r["lock"] and not r["hide"] and r["ctl"] in ("us", "euc")), None)
    if r:
        probes.append((r["id"], "العربية", "letters the font does not have"))
        probes.append((r["id"], "a⟦00⟧b", "a NUL byte"))
    r = next((r for r in rs if r["cat"] == NATIVE_CAT["talk.menuAddItem"] and not r["lock"] and not r["hide"]
              and r["ctl"] in ("us", "euc") and r["src"].count("\n") == 1), None)
    if r:
        probes.append((r["id"], "CAMBIO PARA RESTAURAR", "a choice joined onto one line"))
        probes.append((r["id"], "Sí\nNo\nQuizás", "a choice with one option more"))
        ok2 = validate({r["id"]: "Sí\nNo"}, iso_path)
        chk(not ok2, f"a choice with its two options on two lines passes ({ok2})")
    # a movie's subtitles share one byte room
    subs = [r for r in rs if r["cat"] == CAT_SUB and not r["lock"] and not r["hide"] and r["ctl"] in ("us", "euc")
            and r["src"].strip() and "\n" not in r["src"]]
    if subs:
        r = subs[0]
        room0 = subtitle_room(iso_path, r["id"], {})
        room1 = subtitle_room(iso_path, r["id"], {r["id"]: r["src"] + "a"})
        chk(room0 and room0["used"] == 0 and room0["left"] == room0["spare"] and room1 and room1["used"] == 1
            and "1 used" in room1["note"], f"subtitle_room: one more letter uses one byte of the movie's room ({room1})")
        # the two shortest lines of the movie (a longer one may meet the width bound first)
        same = sorted((x for x in subs if x["id"].rsplit(":", 1)[0] == r["id"].rsplit(":", 1)[0]),
                      key=lambda x: len(x["src"]))
        r, mate = (same + [None, None])[:2]
        room0 = subtitle_room(iso_path, r["id"], {})
        if mate and room0["spare"] < 8:
            both = {r["id"]: r["src"] + "." * room0["spare"], mate["id"]: mate["src"] + "."}
            got = subtitle_room(iso_path, r["id"], both)
            e = validate(both, iso_path)
            chk(got and got["left"] == -1 and any("another line of the same movie" in m for m in e.get(r["id"], [])),
                f"two lines of one movie that each fit alone but not together are refused ({got and got['note']})")
    for rid, text, what in probes:
        e = validate({**{k: v for k, v in list(edits.items())[:3]}, rid: text}, iso_path)
        chk(list(e) == [rid], f"{what} is refused on its own row ({(e.get(rid) or ['?'])[0][:70]})")
    # the same edits through the kit's own tree: text-export, edit the files, plan_import
    work = Path(scratch or tempfile.mkdtemp(prefix="xs2-txfam-"))
    work.mkdir(parents=True, exist_ok=True)
    # a folder of our own: --scratch may already hold a "tree" of the user's
    tree = Path(tempfile.mkdtemp(prefix="txfam-tree-", dir=str(work)))
    import contextlib
    import io
    with contextlib.redirect_stderr(io.StringIO()):
        textpack.export_text(iso_path, str(tree))
    per, _ = st.split(edits)
    for okey, new in per.items():
        o = st.objs[okey]
        f = o.kind.tree_path(tree, o.chain, o.entry.path)
        with open(f, encoding="utf-8", newline="") as fh:
            on_disk = fh.read()
        v = _view(st.ctx, o.kind, o.entry.path, on_disk)
        with open(f, "w", encoding="utf-8", newline="") as fh:
            fh.write(v.render(new))
    with contextlib.redirect_stderr(io.StringIO()):
        kit_changed, problems = textpack.plan_import(iso_path, str(tree), grow=True)
    chk(not problems and kit_changed == changed,
        f"text-import plans the same bytes from a tree with the same edits ({len(kit_changed)} objects"
        f"{'; ' + problems[0][:80] if problems else ''})")
    # write a copy, read it back
    if scratch:
        import txbuild
        out = work / "txfam_txt-selftest.iso"
        if out.exists():
            out.unlink()
        how = txbuild.clone(Path(iso_path), out, print)
        t = time.time()
        wrote = apply(str(out), iso_path, edits, log=print)
        back = read_back(str(out), iso_path, list(edits))
        wrong = [k for k, v in edits.items() if back.get(k) != v]
        chk(not wrong, f"{how}: applied {len(wrote)} object(s), {len(edits)} rows read back from the copy "
                       f"({time.time() - t:.1f} s; wrong: {wrong[:3]})")
        fresh = _State(str(out))
        other = [r["id"] for r in fresh.rows if r["id"] not in edits and st.by_id.get(r["id"], {}).get("src") != r["src"]]
        fresh.iso.close()
        chk(not other and len(fresh.rows) == len(rs), f"no other row of the copy changed ({len(other)} differ)")
        out.unlink()
        (work / "sample-edits.json").write_text(json.dumps(edits, ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.rmtree(tree, ignore_errors=True)
    print("selftest", "passed" if ok else "FAILED")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("selftest")
    s.add_argument("--iso", required=True)
    s.add_argument("--scratch", help="folder for a patched copy (same volume as the image: an APFS clone)")
    d = sub.add_parser("dump")
    d.add_argument("--iso", required=True)
    d.add_argument("--cat")
    d.add_argument("--hidden", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        return selftest(a.iso, a.scratch)
    for r in rows(a.iso):
        if (a.cat and a.cat.lower() not in r["cat"].lower()) or (r["hide"] and not a.hidden):
            continue
        print(f"{r['id']}\t{r['cat']}\t{r['grp']}\t{r['ctx']}\t{r['src']!r}"
              + (f"\tlim {r['lim']}" if r["lim"] is not None else "") + (f"\tLOCK {r['lock']}" if r["lock"] else "")
              + (f"\tHIDE {r['hide']}" if r["hide"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
