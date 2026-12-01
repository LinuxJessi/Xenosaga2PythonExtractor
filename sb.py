"""sb.py — Episode II's compiled scripts (``.sb``): parse and disassemble.

Every scene (``cf\\scNNNN.sb``) and map (``model\\map\\*.bin``) runs a small
stack-machine program; its dialogue lives in the ``.sbl`` beside it
(``sbl.py``). Episode I ran Java here; Episode II replaced it with this VM,
found in ``OV01.OVL`` (2026-11-05, from the Ghidra output of the boot ELF and
the overlay):

* the opcode handlers are a 46-entry table at OV01 0xab5fc0 (one function
  per opcode, ``FUN_00a9dbb0`` .. ``FUN_00a9f058``), instruction lengths a
  46-byte table at 0xab5f90, the ``switch`` op (0x25) sized ``4n + 5``;
* natives are registered by class with ``FUN_00a9cdb0(name, table)``, the
  tables being ``{char *name, handler}`` pairs in the boot ELF's data
  (e.g. "runtime" at 0x3e6e40: setPlayer, Item, TimeAttack, message, jumpCF,
  mapChange, Fade, setFlag, getFlag, ...); ``FUN_00a9d148(class, name)``
  resolves an import to ``class << 16 | index`` when a script loads.

Code is a stream of 16-bit words; an operand is the 32-bit value in the two
words after the opcode. Jump targets and entry points count 16-bit words
from the start of the code.

The VM context (from the handlers): +0x00 pc (words), +0x04 stack depth,
+0x08 frame pointer, +0x14 the loaded script image, +0x1C stack base, +0x20
stack size. Globals live IN the script image: ``ldg n`` reads the 32-bit
slot n of the file's globals section (header +0x18), so the file's bytes are
the variables' initial values and their storage. Locals are stack slots
relative to the frame pointer.

Four opcodes push their 32-bit operand and have byte-identical handlers
(03, 04, 06, 07); the compiler picked one by the kind of literal, which the
scripts show without exception (2026-11-05, all 465 scripts):

    03 pushaddr  a variable's slot number, consumed by stg/ldg.ind/incg/decg
                 (60,189 of 60,189 are inside the globals) or stl/ldl.ind
    04 push      an integer (0xFFFFFFFF = -1 is common)
    06 pushtext  0x20 << 16 | line number in the scene's .sbl -- or, in the older
                 build (see below), the byte offset of a string in the globals
    07 pushcode  a code address (8,053 of 8,053 land on an instruction, 7,587
                 on an entry point): threads for waitfor/recv/send, callbacks

A native's arguments are pushed as (value, type) pairs and then the count;
``native`` pops ``2n + 1`` words and pushes the result. The type is a small
constant read by the native through ``FUN_00a9f140``; ``FUN_00a9f1c0`` treats
type 0 as "argument omitted, use the default":

    0 none (omitted)   1 int   3 text (resolved through the .sbl)
    4 code address     5 table (a slot number inside the globals)

``FUN_00a9f238`` reads script +0x1C as a pointer to the loaded .sbl (count
+0x08, offsets +0x14, strings +0x18); in the file that word just equals the
entry-table offset. 0x26 and 0x27 both push 0; the compiler uses 0x27 only
right after 0x26, as the type of an omitted argument (48,363 times).
Opcodes 02 and 05 (and the constants 2 and 6) never occur on the disc.

The older build (the Episode II demo on Xenosaga Freaks, SLPS_253.53, EXP\,
Jan 2004; 2026-11-05): the same file version (+0x04 = 1) and opcodes, but no
.sbl yet. A ``pushtext`` operand is then the byte offset of a NUL-terminated
EUC-JP string inside the script's own globals section (5,053 of 5,053 land
on a string start; 5,049 decode as EUC-JP), so dialogue, debug prints and
effect names all live in the .sb. The Japanese retail discs (SLPS_253.68/.69)
are built the same way. Not every string is named by a pushtext: the globals
before the pool are 32-bit variable slots, and some hold the pool offset of a
string as their initial value (tutorial pages in think002/think003 and
E2_KML03/E2_KML04, lists in cf\\sc1610). ``Script.pointer_slots`` finds
them: on Japan Disc 1, 203 slots in 19 scripts name 186 strings, 172 of which
no pushtext names; with them every one of the pool's strings is accounted for
(17,225 = 17,053 by pushtext + 172; no string in any pool is left over). A few demo headers leave the source-name
offset at 0 (no name). ``Script.text_kind`` says which form a script uses.

File layout::

    +0x00 "SB  "  +0x04 u32 1  +0x08 u32 ?  +0x0C u32 entries  +0x10 u32 imports
    +0x14 code  +0x18 globals  +0x1C text pool (see below)  +0x20 entry table
    +0x24 import table  +0x28 source name (e.g. "nakahara\\sc1010", the author's folder;
                        0 = none, seen only in the demo)
    +0x1C       : retail USA: equals the entry-table offset in the file and is
                  overwritten with the loaded .sbl's address at run time
                  (``FUN_00a9f238``). Japan and the demo: the file offset of
                  the first string of the text pool, i.e. globals offset +
                  ``Script.pool_offset`` (592 of 592 Japanese scripts)
    entry table : entries x {u32 name offset, u32 code word}, then the names
    import table: imports x {u16 function name offset, u16 class name offset},
                  offsets into the string pool that follows the table

    python sb.py --self-test
    python sb.py FILE.sb [FILE.sbl]       # disassemble (with the strings)
"""
from __future__ import annotations

import os
import struct
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

MAGIC = b"SB  "

# lengths in 16-bit words, from the OV01 table at 0xab5f90 (op 0x25 is 4n+5)
LENGTHS = [1, 3, 3, 3, 3, 3, 3, 3, 3, 3, 1, 1, 1, 1, 3, 3, 3, 1, 3, 1, 1, 3, 1, 1,
           1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 1, 1, 1, 1, 1, 1, 1, 1]

# names from what each OV01 handler does (see docs/SCRIPTS.md)
NAMES = {
    0x00: "nop", 0x01: "op", 0x02: "line", 0x03: "pushaddr", 0x04: "push", 0x05: "mark",
    0x06: "pushtext", 0x07: "pushcode", 0x08: "ldg", 0x09: "ldl", 0x0A: "stg", 0x0B: "stl",
    0x0C: "stg.keep", 0x0D: "stl.keep", 0x0E: "jmp", 0x0F: "jz", 0x10: "jnz",
    0x11: "enter", 0x12: "call", 0x13: "ret", 0x14: "retv", 0x15: "native",
    0x16: "waitfor", 0x17: "waitfor2", 0x18: "dup", 0x19: "drop", 0x1A: "ldg.ind",
    0x1B: "ldl.ind", 0x1C: "yield", 0x1D: "end", 0x1E: "sleep", 0x1F: "send",
    0x20: "recv", 0x21: "incg", 0x22: "incl", 0x23: "decg", 0x24: "decl",
    0x25: "switch", 0x26: "push0", 0x27: "push0", 0x28: "push1", 0x29: "push2",
    0x2A: "push3", 0x2B: "push4", 0x2C: "push5", 0x2D: "push6",
}
OPERATORS = {1: "add", 2: "sub", 3: "mul", 4: "div", 5: "mod", 6: "or", 7: "and",
             8: "shr", 9: "shl", 10: "neg", 11: "eq", 12: "gt", 13: "lt", 14: "ge",
             15: "le", 16: "ne", 17: "land", 18: "lor"}
JUMPS = {0x0E, 0x0F, 0x10, 0x12}
CODE_REFS = JUMPS | {0x07}                     # operands that are code addresses

# argument types of a native call (the constant pushed after each value)
ARG_TYPES = {0: "none", 1: "int", 3: "text", 4: "code", 5: "table"}
CONST_OPS = {0x26: 0, 0x27: 0, 0x28: 1, 0x29: 2, 0x2A: 3, 0x2B: 4, 0x2C: 5, 0x2D: 6}
# instructions that leave one value on the stack (an argument's value)
VALUE_OPS = {0x01, 0x04, 0x06, 0x07, 0x08, 0x09, 0x15, 0x1A, 0x1B, 0x26}
# what may follow the type half of an argument pair: the next argument's value or the count
AFTER_TYPE = {0x03, 0x04, 0x06, 0x07, 0x08, 0x09, 0x1A, 0x1B} | set(CONST_OPS)
# consumers of a pushaddr that address the globals (stg, stg.keep, ldg.ind, incg, decg)
GLOBAL_ADDR_OPS = {0x0A, 0x0C, 0x1A, 0x21, 0x23}
TEXT_TAG = 0x20
# The kit's grow area at the end of a Japan/demo script's globals (``rewrite_inline``): the
# moved strings (each NUL-terminated after a NUL), then count x {u32 original offset, u32
# offset now}, then the trailer: u32 area start, u32 count, GROW_MAGIC (16 bytes). It is
# found from the end of the globals and checked for shape (``grow_start``), so text that
# happens to contain the magic cannot pass for it. Nothing in the game points at it.
GROW_MAGIC = b"\x00XS2KIT.GROW2\x00\x00\x00"
assert len(GROW_MAGIC) == 16


class SbError(ValueError):
    pass


@dataclass
class Script:
    code: bytes
    entries: List[Tuple[str, int]]
    imports: List[Tuple[str, str]]          # (class, function)
    globals_: bytes
    source: str
    header: Tuple[int, ...] = field(default=())

    def inline_text(self, operand: int) -> Optional[bytes]:
        """The globals string a demo-style pushtext operand points at (None if it is not
        the start of a NUL-terminated string inside the globals)."""
        g = self.globals_
        start_ok = operand == 0 or g[operand - 1] == 0 or operand == self.pool_offset   # the pool's first
        if not (0 <= operand < len(g)) or not start_ok or b"\x00" not in g[operand:]:      # string may follow a slot
            return None
        return g[operand:g.index(b"\x00", operand)]

    @property
    def pool_offset(self) -> int:
        """Where the inline text pool starts inside the globals (header +0x1C minus the
        globals offset). The slots before it are variables; from here on, strings.
        Equal to ``len(globals_)`` in a retail USA script (no pool)."""
        return max(0, min(len(self.globals_), self.header[7] - self.header[6])) if len(self.header) > 7 else 0

    def _grow(self) -> Optional[Tuple[int, Dict[int, int]]]:
        """(area start, {offset now: original offset}) when the globals end with a well-formed
        grow area trailer, else None."""
        g = self.globals_
        if len(g) < 24 or len(g) % 4 or g[-16:] != GROW_MAGIC:
            return None
        start, n = struct.unpack_from("<II", g, len(g) - 24)
        table = len(g) - 24 - 8 * n
        if not (self.pool_offset <= start <= table) or start % 4 or n == 0:
            return None
        pairs = struct.unpack_from(f"<{2 * n}I", g, table)
        out = {}
        for k in range(n):
            orig, now = pairs[2 * k], pairs[2 * k + 1]
            if not (start < now < table and g[now - 1] == 0 and b"\x00" in g[now:table]
                    and self.pool_offset <= orig < start):
                return None
            out[now] = orig
        return start, out

    def grow_start(self) -> Optional[int]:
        """Where the kit's grow area starts inside the globals, or None (``_grow``)."""
        gr = self._grow()
        return gr[0] if gr else None

    def moved(self) -> Dict[int, int]:
        """{offset now: original offset} of the strings in the grow area."""
        gr = self._grow()
        return gr[1] if gr else {}

    def slot_values(self) -> set:
        """Every initial value of the variable slots before the pool (raw, whether or not
        a string starts there now): an offset a table could name."""
        n = self.pool_offset // 4
        return set(struct.unpack_from(f"<{n}I", self.globals_, 0)) if n else set()

    def place_room(self, key: int) -> int:
        """Bytes a string may take in its own place in the pool (without the NUL): up to the
        next string start a pushtext, a slot or the pool itself knows, or the pool's end. A
        string shortened by an earlier build keeps its original room."""
        g = self.globals_
        end = self.grow_start()
        end = len(g) if end is None else end
        known = {o for o in self.pool_strings()} | self.slot_values() | \
            {i.operand for i in disassemble(self.code) if i.op == 0x06 and (i.operand >> 16) != TEXT_TAG}
        nxt = min((o for o in known if key < o <= end), default=end)
        return max(0, nxt - key - 1)

    def text_keys(self) -> List[Tuple[int, int, str]]:
        """(key, offset now, how) of every inline string, in key order. The key is the
        string's offset in the retail script: the same as the offset now, except for a
        string an edit moved to the grow area. Exports and row ids use the key, so a
        patched script lists its strings under the names the retail one had."""
        mv = self.moved()
        return sorted((mv.get(o, o), o, how) for o, how in self.text_offsets())

    def pool_strings(self) -> List[int]:
        """Offsets of every non-empty NUL-terminated string in the text pool (the
        kit's grow area, when there is one, is not part of it)."""
        g, out, q = self.globals_, [], self.pool_offset
        end = self.grow_start()
        if end is not None:
            g = g[:end]
        while q < len(g):
            if g[q] == 0:
                q += 1
                continue
            end = g.find(b"\x00", q)
            if end < 0:
                break
            out.append(q)
            q = end + 1
        return out

    def pointer_slots(self) -> List[Tuple[int, int]]:
        """(slot number, string offset) for every variable slot before the pool whose
        initial value is the offset of a pool string: strings reached through a table,
        not through a pushtext."""
        starts = set(self.pool_strings())
        if not starts:
            return []
        n = self.pool_offset // 4
        return [(k, v) for k, v in enumerate(struct.unpack_from(f"<{n}I", self.globals_, 0)) if v in starts]

    def text_offsets(self) -> List[Tuple[int, str]]:
        """(offset, how) of every inline string: 'push' when a pushtext names it,
        'table' when only a pointer slot does. In offset order."""
        push = {i.operand for i in disassemble(self.code)
                if i.op == 0x06 and (i.operand >> 16) != TEXT_TAG and self.inline_text(i.operand) is not None}
        table = {v for _, v in self.pointer_slots()} - push
        return sorted([(o, "push") for o in push] + [(o, "table") for o in table])

    @property
    def text_kind(self) -> str:
        """'sbl' (pushtext = .sbl line, retail), 'inline' (pushtext = globals string,
        the demo), 'none' (no pushtext) or 'mixed'."""
        kinds = {"sbl" if (i.operand >> 16) == TEXT_TAG else "inline"
                 for i in disassemble(self.code) if i.op == 0x06}
        return "none" if not kinds else kinds.pop() if len(kinds) == 1 else "mixed"

    def inline_strings(self) -> List[Tuple[int, str]]:
        """(offset, text) of every globals string a pushtext names, in offset order."""
        offs = sorted({i.operand for i in disassemble(self.code)
                       if i.op == 0x06 and (i.operand >> 16) != TEXT_TAG})
        return [(o, decode_inline(t)) for o in offs if (t := self.inline_text(o)) is not None]

    @property
    def global_slots(self) -> List[int]:
        """The globals section as 32-bit slots (initial values)."""
        n = len(self.globals_) // 4
        return list(struct.unpack(f"<{n}I", self.globals_[:4 * n]))


def decode_inline(raw: bytes) -> str:
    """A demo inline string: EUC-JP (the kit codec, sbl.CODEC), falling back to
    Shift-JIS, then latin-1."""
    import sbl
    for enc in (sbl.CODEC, "shift_jis"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("latin1")


def _cstr(data: bytes, off: int) -> str:
    return data[off:data.index(b"\x00", off)].decode("latin1")


def parse(data: bytes) -> Script:
    if data[:4] != MAGIC:
        raise SbError("not an SB (magic)")
    h = struct.unpack_from("<11I", data, 0)
    n_ent, n_imp, code_off, glob_off, _unk, ent_off, imp_off, src_off = h[3], h[4], h[5], h[6], h[7], h[8], h[9], h[10]
    if not (0x40 <= code_off <= glob_off <= ent_off <= imp_off <= (src_off or imp_off) <= len(data)):
        raise SbError(f"section offsets out of order: {[hex(x) for x in h[5:]]}")
    entries = []
    for i in range(n_ent):
        name_off, word = struct.unpack_from("<II", data, ent_off + 8 * i)
        entries.append((_cstr(data, ent_off + name_off), word))
    pool = imp_off + 4 * n_imp
    imports = []
    for i in range(n_imp):
        fn, cls = struct.unpack_from("<HH", data, imp_off + 4 * i)
        imports.append((_cstr(data, pool + cls), _cstr(data, pool + fn)))
    return Script(data[code_off:glob_off], entries, imports, data[glob_off:ent_off],
                  _cstr(data, src_off) if 0 < src_off < len(data) else "", h)


@dataclass
class Insn:
    word: int
    op: int
    operand: Optional[int]
    table: Optional[List[Tuple[int, int]]] = None   # switch: (key, target)
    default: Optional[int] = None


def disassemble(code: bytes) -> List[Insn]:
    if len(code) % 2:
        raise SbError("odd code length")
    words = struct.unpack(f"<{len(code) // 2}H", code)
    out, pc = [], 0

    def u32(p):
        return words[p] | (words[p + 1] << 16)

    while pc < len(words):
        op = words[pc]
        if op >= len(LENGTHS):
            raise SbError(f"bad opcode {op:#x} at word {pc:#x}")
        if op == 0x25:
            n = u32(pc + 1)
            default = u32(pc + 3)
            table = [(u32(pc + 5 + 4 * i), u32(pc + 7 + 4 * i)) for i in range(n)]
            out.append(Insn(pc, op, n, table, default))
            pc += 4 * n + 5
            continue
        ln = LENGTHS[op]
        operand = u32(pc + 1) if ln == 3 else None
        out.append(Insn(pc, op, operand))
        pc += ln
    if pc != len(words):
        raise SbError(f"code ends mid-instruction ({pc} of {len(words)} words)")
    return out


def check(script: Script) -> List[str]:
    """Problems found by structural checks (empty list = clean)."""
    insns = disassemble(script.code)
    starts = {i.word for i in insns}
    n_glob = len(script.globals_) // 4
    probs = []
    for k, i in enumerate(insns):
        targets = []
        if i.op in CODE_REFS:
            targets = [i.operand]
        elif i.op == 0x25:
            targets = [i.default] + [t for _, t in i.table]
        for t in targets:
            if t not in starts:
                probs.append(f"word {i.word:#x}: {NAMES[i.op]} target {t:#x} is not an instruction")
        if i.op == 0x15 and not (0 <= (i.operand & 0xFFFF) < len(script.imports)):
            probs.append(f"word {i.word:#x}: native index {i.operand} outside the import table")
        if i.op == 0x06 and (i.operand >> 16) != TEXT_TAG and script.inline_text(i.operand) is None:
            probs.append(f"word {i.word:#x}: pushtext operand {i.operand:#x} is neither a .sbl line "
                         f"nor a string in the globals")
        if i.op == 0x03 and k + 1 < len(insns) and insns[k + 1].op in GLOBAL_ADDR_OPS \
                and not (0 <= i.operand < n_glob):
            probs.append(f"word {i.word:#x}: pushaddr g{i.operand} outside the {n_glob} globals")
        if i.op == 0x08 and not (0 <= i.operand < n_glob):
            probs.append(f"word {i.word:#x}: ldg g{i.operand} outside the {n_glob} globals")
    for name, w in script.entries:
        if w not in starts:
            probs.append(f"entry {name} at word {w:#x} is not an instruction")
    return probs


def native_calls(script: Script) -> List[Tuple[str, Tuple[str, ...]]]:
    """Every native call as (class.function, argument types), types read from the
    (value, type) pairs the compiler pushes before the count. The types sit on a
    stack so an argument that is itself a native call keeps its own; a call whose
    count does not match the types seen gets '?' for the missing ones."""
    insns = disassemble(script.code)
    out, stack = [], []
    for k, i in enumerate(insns):
        prev = insns[k - 1] if k else None
        nxt = insns[k + 1] if k + 1 < len(insns) else None
        if i.op == 0x27 or (i.op in CONST_OPS and prev is not None and prev.op in VALUE_OPS
                            and not (prev.op == 0x26 and i.op == 0x26)
                            and nxt is not None and nxt.op in AFTER_TYPE):
            t = CONST_OPS[i.op]
            stack.append(ARG_TYPES.get(t, str(t)))
        elif i.op == 0x15 and prev is not None:
            n = prev.operand if prev.op == 0x04 else CONST_OPS.get(prev.op, -1)
            n = n if 0 <= n < 64 else 0
            types = stack[len(stack) - n:] if n <= len(stack) else ["?"] * (n - len(stack)) + stack
            del stack[max(0, len(stack) - n):]
            cls, fn = script.imports[i.operand & 0xFFFF]
            out.append((f"{cls}.{fn}", tuple(types)))
    return out


def _signed(v: int) -> int:
    return v - (1 << 32) if v & 0x80000000 else v


def listing(script: Script, strings: Optional[List[bytes]] = None) -> str:
    insns = disassemble(script.code)
    labels: Dict[int, str] = {w: n for n, w in script.entries}
    for i in insns:
        tgts = [i.operand] if i.op in CODE_REFS else ([i.default] + [t for _, t in i.table] if i.op == 0x25 else [])
        for t in tgts:
            labels.setdefault(t, f"L_{t:04x}")
    lines = [f"; source {script.source}", f"; {len(script.entries)} entries, {len(script.imports)} imports, "
             f"{len(insns)} instructions, {len(script.globals_) // 4} global slots"]
    for k, (cls, fn) in enumerate(script.imports):
        lines.append(f";   import {k:3d} = {cls}.{fn}")
    prev: Optional[Insn] = None
    following = {a.word: b for a, b in zip(insns, insns[1:])}
    for i in insns:
        if i.word in labels:
            lines.append(f"{labels[i.word]}:")
        name = NAMES[i.op]
        arg = ""
        if i.op == 0x01:
            arg = OPERATORS.get(i.operand, f"op{i.operand}")
        elif i.op == 0x15:
            cls, fn = script.imports[i.operand & 0xFFFF]
            arg = f"{cls}.{fn}"
        elif i.op in CODE_REFS:
            arg = labels.get(i.operand, f"{i.operand:#x}")
        elif i.op == 0x25:
            arg = f"default {labels.get(i.default)}; " + ", ".join(f"{k}:{labels.get(t)}" for k, t in i.table)
        elif i.op in (0x03, 0x08):
            arg = f"g{i.operand}"
        elif i.op == 0x09:
            arg = f"l{_signed(i.operand)}"
        elif i.op == 0x06 and (i.operand >> 16) != TEXT_TAG and script.inline_text(i.operand) is not None:
            t = decode_inline(script.inline_text(i.operand)).replace("\n", "\\n")
            arg = f"str@{i.operand:#x}    ; \"{t[:70]}\""
        elif i.op == 0x06:
            k = i.operand & 0xFFFF
            arg = f"text#{k}"
            if strings is not None and k < len(strings):
                import sbl
                arg += f"    ; {sbl.to_text(strings[k])[:70]}"
        elif i.op == 0x04:
            arg = f"{_signed(i.operand)}"
        elif i.operand is not None:
            arg = f"{i.operand}"
        nxt = following.get(i.word)
        if i.op == 0x27 or (i.op in CONST_OPS and prev is not None and prev.op in VALUE_OPS
                            and not (prev.op == 0x26 and i.op == 0x26)
                            and nxt is not None and nxt.op in AFTER_TYPE):
            t = CONST_OPS[i.op]
            arg = f"; type {ARG_TYPES.get(t, t)}"
        lines.append(f"  {i.word:04x}  {name:9s} {arg}".rstrip())
        prev = i
    return "\n".join(lines)


def build_script(code: bytes, imports: List[Tuple[str, str]], entries: Optional[List[Tuple[str, int]]] = None,
                 glob: bytes = b"", source: str = "test\\x") -> bytes:
    """A script file from its parts, in the layout ``parse`` reads (for tests)."""
    entries = entries or [("main", 0)]
    names = b"".join(n.encode() + b"\x00" for n, _ in entries)
    ent_tab = b"".join(struct.pack("<II", 8 * len(entries) + sum(len(m.encode()) + 1 for m, _ in entries[:k]), w)
                       for k, (_, w) in enumerate(entries))
    ent = ent_tab + names
    ent += b"\x00" * (-len(ent) % 4)
    pool, tab = b"", b""
    for cls, fn in imports:
        c = len(pool)
        pool += cls.encode() + b"\x00"
        f = len(pool)
        pool += fn.encode() + b"\x00"
        tab += struct.pack("<HH", f, c)
    imp = tab + pool
    glob_off = 0x40 + len(code)
    ent_off = glob_off + len(glob)
    imp_off = ent_off + len(ent)
    src_off = imp_off + len(imp)
    head = MAGIC + struct.pack("<10I", 1, 0, len(entries), len(imports), 0x40, glob_off, ent_off, ent_off, imp_off,
                               src_off)
    return head.ljust(0x40, b"\x00") + code + glob + ent + imp + source.encode() + b"\x00"


def rewrite_inline(data: bytes, new: Dict[int, bytes], may_grow: bool = True) -> bytes:
    """``data`` (a Japan/demo script) with the inline strings ``new`` replaced:
    {key (``Script.text_keys``): raw bytes without the NUL}.

    A string that fits its place in the pool (``Script.place_room``: its original room,
    even after an earlier build shortened it) is written there, NUL-padded. A longer one
    is appended to the grow area at the end of the globals and every pushtext that named
    it is pointed at the new copy; its old bytes stay where they were, unreferenced. A
    string already in the grow area may be replaced by one no longer than it even when
    ``may_grow`` is off. Only a string that pushtext instructions alone name may move: an
    offset any variable slot before the pool holds as its initial value (``slot_values``,
    raw, so a string emptied by an earlier build still counts) keeps its place, since a
    slot cannot be told from an integer. Not handled, and not seen on the retail discs: a
    script that reaches one string by arithmetic on another's offset.

    The globals grow, so the entry table, the import table and the source name move by the
    same amount and their header offsets with them (their contents are relative). The pool
    start (+0x1C) and everything before the grow area are unchanged.
    """
    s = parse(data)
    if not new:
        return data
    keyed = {k: (o, how) for k, o, how in s.text_keys()}
    slots = s.slot_values()
    g = bytearray(s.globals_)
    gstart = s.grow_start()
    moved_now = s.moved()                                   # offset now -> key
    carry: Dict[int, bytes] = {k: s.inline_text(o) for o, k in moved_now.items()}
    for key, raw in new.items():
        if key not in keyed:
            raise SbError(f"@{key:#x}: not an inline string of this script")
        if b"\x00" in raw:
            raise SbError(f"@{key:#x}: an inline string may not hold a NUL byte")
        at, how = keyed[key]
        room = s.place_room(key)
        if len(raw) <= room:
            g[key:key + room] = raw + bytes(room - len(raw))
            carry.pop(key, None)
            continue
        if key in carry and len(raw) <= len(carry[key]):    # moved earlier: stays, no bigger
            carry[key] = raw
            continue
        if how != "push" or key in slots:
            raise SbError(f"@{key:#x}: grows to {len(raw)} bytes, its place holds {room}; a string a table "
                          f"points at is replaced in place and may not get longer")
        if not may_grow:
            raise SbError(f"@{key:#x}: grows to {len(raw)} bytes, its place holds {room}; inline strings are "
                          f"replaced in place and may not get longer here")
        carry[key] = raw
    base = bytes(g[:gstart]) if gstart is not None else bytes(g)
    base += b"\x00" * (-len(base) % 4)
    final: Dict[int, int] = {k: k for k in keyed}           # key -> offset it ends at
    area = b""
    if carry:
        keys = sorted(carry)
        blob, where = b"", {}
        for k in keys:
            blob += b"\x00"
            where[k] = len(base) + len(blob)
            blob += carry[k] + b"\x00"
        blob += b"\x00" * (-len(blob) % 4)
        area = blob + b"".join(struct.pack("<II", k, where[k]) for k in keys) + \
            struct.pack("<II", len(base), len(keys)) + GROW_MAGIC
        final.update(where)
    glob = base + area
    code = bytearray(s.code)
    for i in disassemble(s.code):
        if i.op == 0x06 and (i.operand >> 16) != TEXT_TAG:
            key = moved_now.get(i.operand, i.operand)
            to = final.get(key, i.operand)
            if to != i.operand:
                struct.pack_into("<I", code, 2 * (i.word + 1), to)
    h = list(struct.unpack_from("<11I", data, 0))
    code_off, ent_off = h[5], h[8]
    delta = len(glob) - len(s.globals_)
    h[8] += delta
    h[9] += delta
    if h[10]:
        h[10] += delta
    out = bytearray(data[:code_off])
    struct.pack_into("<11I", out, 0, *h)
    out += bytes(code) + glob + data[ent_off:]
    again = parse(bytes(out))
    if carry and again.moved() != {where[k]: k for k in carry}:
        raise SbError("the grow area does not read back as written")
    return bytes(out)


def self_test() -> int:
    ok = True

    def check_(cond, msg):
        nonlocal ok
        print(("ok    " if cond else "FAIL  ") + msg)
        ok &= bool(cond)

    # push 2 ; push 3 ; op add ; native 0 ; jz end ; end:  end
    code = struct.pack("<HHH", 0x04, 2, 0) + struct.pack("<HHH", 0x04, 3, 0) + struct.pack("<HHH", 0x01, 1, 0)
    code += struct.pack("<HHH", 0x15, 0, 0) + struct.pack("<HHH", 0x0F, 15, 0) + struct.pack("<H", 0x1D)
    insns = disassemble(code)
    check_([NAMES[i.op] for i in insns] == ["push", "push", "op", "native", "jz", "end"], "instruction stream")
    pool = b"runtime\x00setFlag\x00"
    imp = struct.pack("<HH", 8, 0) + pool
    ent = struct.pack("<II", 8, 0) + b"main\x00\x00\x00\x00"

    def build(body, glob=b""):
        glob_off = 0x40 + len(body)
        ent_off = glob_off + len(glob)
        imp_off = ent_off + len(ent)
        src_off = imp_off + len(imp)
        head = MAGIC + struct.pack("<10I", 1, 0, 1, 1, 0x40, glob_off, ent_off, ent_off, imp_off, src_off)
        return head.ljust(0x40, b"\x00") + body + glob + ent + imp + b"test\\x\x00"

    s = parse(build(code))
    check_(s.entries == [("main", 0)] and s.imports == [("runtime", "setFlag")], "header, entries, imports")
    check_(check(s) == [], "structural check passes")
    check_("runtime.setFlag" in listing(s), "listing names the native")
    # a call with typed arguments: push -1 (int), pushtext #2 (text), push0+push0 (omitted), count 3
    call = (struct.pack("<HHH", 0x04, 0xFFFF, 0xFFFF) + struct.pack("<H", 0x28)
            + struct.pack("<HHH", 0x06, 2, TEXT_TAG) + struct.pack("<H", 0x2A)
            + struct.pack("<HH", 0x26, 0x27)
            + struct.pack("<HHH", 0x04, 3, 0) + struct.pack("<HHH", 0x15, 0, 0)
            + struct.pack("<HHH", 0x07, 0, 0) + struct.pack("<H", 0x2B)
            + struct.pack("<HHH", 0x03, 1, 0) + struct.pack("<H", 0x0A) + struct.pack("<H", 0x1D))
    s = parse(build(call, struct.pack("<II", 0, 7)))
    text = listing(s, [b"zero", b"one", b"[KOS-MOS]Hello."])
    check_("push      -1" in text and "; type int" in text, "an int argument and its type")
    check_("pushtext  text#2" in text and "Hello." in text and "; type text" in text, "a text argument shows its line")
    check_("; type none" in text, "an omitted argument (0x26 0x27)")
    check_("pushcode  main" in text and "; type code" in text, "a code address is a label")
    check_("pushaddr  g1" in text and s.global_slots == [0, 7], "pushaddr names a global slot")
    check_(check(s) == [], "typed call passes the structural checks")
    check_(s.text_kind == "sbl", "a retail script's text is .sbl lines")
    # the demo form: pushtext names a globals string; no source name (offset 0)
    glob = b"ce000_062\x00" + "勝利者".encode("euc_jp") + b"\x00\x00\x00\x00"
    demo = build(struct.pack("<HHH", 0x06, 10, 0) + struct.pack("<H", 0x2A) + struct.pack("<H", 0x1D), glob)
    demo = demo[:0x28] + struct.pack("<I", 0) + demo[0x2C:]
    d = parse(demo)
    check_(d.source == "" and d.text_kind == "inline", "a demo script: no source name, inline text")
    check_(check(d) == [] and d.inline_strings() == [(10, "勝利者")], "an inline string passes and decodes")
    check_('str@0xa' in listing(d) and "勝利者" in listing(d), "the listing shows the inline string")
    # a pointer table: two variable slots whose initial values are pool offsets; the
    # pushtext names only the first string, the table reaches the second
    pool = b"first\x00\x00\x00" + b"second\x00\x00"
    g2 = struct.pack("<4I", 7, 16, 24, 0) + pool
    pt = bytearray(build(struct.pack("<HHH", 0x06, 16, 0) + struct.pack("<H", 0x2A) + struct.pack("<H", 0x1D), g2))
    struct.pack_into("<I", pt, 0x1C, struct.unpack_from("<I", pt, 0x18)[0] + 16)
    t = parse(bytes(pt))
    check_(t.pool_offset == 16 and t.pool_strings() == [16, 24], "the text pool starts at header +0x1C")
    check_(t.pointer_slots() == [(1, 16), (2, 24)], "variable slots that point into the pool")
    check_(t.text_offsets() == [(16, "push"), (24, "table")], "a string only a table reaches is listed")
    check_(parse(build(call, struct.pack("<II", 0, 7))).text_offsets() == [], "a retail script has no inline text")
    mid = parse(build(struct.pack("<HHH", 0x06, 3, 0) + struct.pack("<H", 0x1D), glob))
    check_(any("pushtext" in p for p in check(mid)), "a pushtext into the middle of a string is caught")
    s2 = parse(build(call, struct.pack("<II", 0, 7)))
    check_(native_calls(s2) == [("runtime.setFlag", ("int", "text", "none"))], "native_calls reads the argument types")
    bad = parse(build(struct.pack("<HHH", 0x07, 1, 0) + struct.pack("<H", 0x1D)))
    check_(any("pushcode" in p for p in check(bad)), "a pushcode into the middle of an instruction is caught")
    # ---- inline strings that grow (rewrite_inline), Japan layout: slots, then the pool
    def mk(slots, pool, pushes):
        g = struct.pack(f"<{len(slots)}I", *slots) + pool
        g += b"\x00" * (-len(g) % 4)
        c = b"".join(struct.pack("<HI", 0x06, o) + struct.pack("<H", 0x2A) for o in pushes) + struct.pack("<H", 0x1D)
        ent = struct.pack("<II", 8, 0) + b"main\x00\x00\x00\x00"
        imp = struct.pack("<HH", 8, 0) + b"runtime\x00setFlag\x00"
        go = 0x40 + len(c)
        eo = go + len(g)
        io = eo + len(ent)
        head = MAGIC + struct.pack("<10I", 1, 0, 1, 1, 0x40, go, go + 4 * len(slots), eo, io, io + len(imp))
        return head.ljust(0x40, b"\x00") + c + g + ent + imp + b"t\\x\x00"

    P0 = 8                                   # two slots, then the pool
    # "abc" (push only) at 8, "#23 hash" (push and slot 1) at 12, "kana" (slot 0 only) at 21
    base = mk([21, 12], b"abc\x00#23 hash\x00kana\x00", [8, 12])
    s0 = parse(base)
    check_([(k, h) for k, _, h in s0.text_keys()] == [(8, "push"), (12, "push"), (21, "table")],
           "Japan layout: two pushed strings and a table one")
    g1 = rewrite_inline(base, {8: b"a much longer line"})
    s1 = parse(g1)
    at = next(o for k, o, _ in s1.text_keys() if k == 8)
    check_(at != 8 and s1.inline_text(at) == b"a much longer line" and s1.inline_text(12) == b"#23 hash"
           and s1.entries == s0.entries and s1.imports == s0.imports and s1.source == s0.source and check(s1) == [],
           "a longer push-only string moves; the rest of the script is intact")
    g2 = rewrite_inline(g1, {8: b"same length here!!"}, may_grow=False)
    check_(parse(g2).inline_text(next(o for k, o, _ in parse(g2).text_keys() if k == 8)) == b"same length here!!",
           "a moved string takes an edit no longer than it with growth off")
    g3 = rewrite_inline(g1, {8: b"ab"})
    check_(parse(g3).grow_start() is None and parse(g3).inline_text(8) == b"ab" and len(g3) == len(base),
           "shortened again, it goes back to its place and the grow area is dropped")
    e1 = rewrite_inline(base, {12: b""})                       # empty the shared push/slot string
    try:
        rewrite_inline(e1, {12: b"#23 hash, longer"})
        refill = "moved"
    except SbError:
        refill = "refused"
    check_(refill == "refused", "a string a slot names stays put after an earlier build emptied it")
    sh = rewrite_inline(base, {12: b"#2"})
    check_(parse(rewrite_inline(sh, {12: b"#23 hush"})).inline_text(12) == b"#23 hush",
           "a string shortened by an earlier build keeps its original room")
    trap = mk([0, 0], b"abcd" + GROW_MAGIC + b"next\x00", [8])
    check_(parse(trap).moved() == {} and parse(trap).grow_start() is None,
           "text that contains the grow magic is not taken for a grow area")
    first = mk([8, 0xFFFFFFFF], b"cat\x00", [8])
    check_(parse(first).inline_text(8) == b"cat" and parse(rewrite_inline(first, {8: b"dog"})).inline_text(8) == b"dog",
           "the pool's first string after a nonzero slot is read and replaced")
    print("self-test", "passed" if ok else "FAILED")
    return 0 if ok else 1


def main() -> int:
    a = sys.argv[1:]
    if a[:1] == ["--self-test"]:
        return self_test()
    if not a:
        print(__doc__)
        return 2
    s = parse(open(a[0], "rb").read())
    strings = None
    if len(a) > 1:
        import sbl
        strings = sbl.parse(open(a[1], "rb").read())
    print(listing(s, strings))
    return 0


if __name__ == "__main__":
    sys.exit(main())
