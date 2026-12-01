"""txbuild.py — build a translated ISO from a translation-editor project.

The editor (``/editor``) saves a project JSON (txproject): the retail id
of the disc it was made against and ``{row id: {"text", "state"}}``. This
module turns that into a patched copy of the retail image in one pass:

  1. check the project was made for this disc (``txproject.retail_id``);
  2. split the translations by family (row id prefix ``txt: exe:``) and
     validate EVERY family against the retail image; any error stops the
     build with a per-id list before a single byte is written;
  2a. refuse, by name, every translation that changes a string the game
     reads as data (a file name, a module argument, a data tag:
     ``txfam_exe.critical``). One changed letter there leaves the disc at a
     black screen. The editor does not offer these rows, but a project made
     by an older editor, an imported TSV or a hand-edited file may hold one;
  2b. when the project's target needs letters the USA font lacks (a new
     script, a Latin language with extra letters; see ``txtarget``), the
     translations go through the kit's lang-scan / lang-encode first: ONE
     glyph allocation over all families, the new letters come back as
     ``⟦XX⟧`` codes and the two font files are rebuilt; a language the font
     already draws skips this and builds as before;
  3. clone the retail image to ``OUT.partial`` (an APFS clone on macOS,
     a reflink on Linux, a full copy elsewhere after a free-space check);
  4. apply txt, then exe, each family reading its originals from the RETAIL
     image and writing the clone in place (the text files first: text-import
     refuses an image whose executable is no longer the retail one);
  5. patch font0.us / font1.us same-size when step 2b rebuilt them;
  6. re-read every edited row from the clone with the family readers,
     compare it to the text that was asked for, and check that no two
     objects of any chain (or ISO9660 file) overlap;
  6a. when step 2b needed more font cells than the USA program can reach
     (a large alphabet: Korean, Chinese, Japanese, ...), write the kit's
     large-alphabet patch into the clone's executable (``apply_unlock``:
     every site's retail bytes are checked first) and read it back: the
     executable must carry exactly that patch and be the pre-patch file
     everywhere else. A language that fits never reaches this step, and its
     executable is not touched;
  7. rename ``OUT.partial`` to ``OUT``.

Only an untouched image can be the base: an image whose TOC already points
past a chain's end (objects relocated by an earlier build or import) is
refused, whatever the project's retail id says. ``OUT.lock`` keeps two builds
from writing the same output at once.

Why a ``.partial`` name: a build that fails half-way (disc full, a reader
that disagrees) must never leave a file under the final name that looks
like a finished translation. On any failure the partial file is deleted.

Why the clone is careful on macOS: ``cp -c`` silently falls back to a
full 4.4 GB copy when the target cannot clone (another volume, exFAT), so
``cp -c`` is only used when the output folder is on the retail image's
own APFS volume; otherwise the full copy goes through the free-space
check like any other platform.

A project belongs to one disc (Disc 1 and Disc 2 have different retail
ids). Rows of the shared chain 0 carry from one to the other through the
editor's TSV export and import.

The GUI never imports this module: its Build button runs
``cli.py tx-build`` as a Job like every other card.

    python3 txbuild.py build --project P.json --retail RETAIL.iso --out OUT.iso [--overwrite]
    python3 txbuild.py unlock --iso COPY.iso --out OUT.iso --mode kanji|kanji2   (by hand: see lang-scan --unlock)
    python3 txbuild.py selftest --iso RETAIL [--scratch DIR]
    python3 txbuild.py selftest-targets --iso RETAIL [--scratch DIR] [--render DIR] [--cases fr,ru,ar]

A project may carry ``"target"`` (txtarget.normalise_target): the language
the translation goes into and, for one that needs new glyphs, the font they
are drawn from, e.g. ``{"code": "ru", "font": "/path/NotoSans-Regular.ttf"}``.
Without it the project's ``language`` picks the profile; unknown codes build
the builtin way.
"""
from __future__ import annotations

import argparse
import importlib
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import txcodec as tc  # noqa: E402
import txproject  # noqa: E402
import txtarget  # noqa: E402

FAMILIES = (("txt", "txfam_txt"), ("exe", "txfam_exe"))
SPARE = 1 << 30                       # free space kept on top of a full copy


class BuildError(tc.TxBuildError):
    """Build refused or failed; the message says why (per id for bad edits)."""


# ---------------------------------------------------------------------------
# cloning
# ---------------------------------------------------------------------------

def _mount_fstype(path: Path) -> Optional[str]:
    """macOS: filesystem type of the mount holding ``path`` (from mount(8))."""
    try:
        out = subprocess.run(["/sbin/mount"], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    best, kind = "", None
    target = str(path.resolve())
    for line in out.splitlines():
        m = re.match(r"^.+? on (.+) \(([^,)]+)", line)
        if not m:
            continue
        mp = m.group(1)
        if (target == mp or target.startswith(mp.rstrip("/") + "/")) and len(mp) >= len(best):
            best, kind = mp, m.group(2)
    return kind


def _full_copy(src: Path, dst: Path, log) -> None:
    need = src.stat().st_size + SPARE
    free = shutil.disk_usage(dst.parent).free
    if free < need:
        raise BuildError(
            f"not enough free space for a full copy in {dst.parent}: "
            f"{free / 2**30:.1f} GiB free, {need / 2**30:.1f} GiB needed "
            f"(the image plus 1 GiB). Free some space, or put the output on the "
            f"same APFS volume as the retail image, where it is a clone that costs "
            f"almost nothing.")
    log(f"copying the retail image ({src.stat().st_size / 2**30:.1f} GiB, full copy)...")
    shutil.copyfile(str(src), str(dst))


def clone(src: Path, dst: Path, log: Callable[[str], None] = print) -> str:
    """Copy ``src`` to ``dst`` as cheaply as the platform allows.
    -> "clone" | "reflink" | "copy"."""
    if dst.exists():
        dst.unlink()
    if sys.platform == "darwin":
        same_dev = src.stat().st_dev == dst.parent.stat().st_dev
        if same_dev and _mount_fstype(dst.parent) == "apfs":
            subprocess.run(["cp", "-c", str(src), str(dst)], check=True)
            return "clone"
    elif sys.platform.startswith("linux"):
        r = subprocess.run(["cp", "--reflink=always", str(src), str(dst)],
                           capture_output=True, text=True)
        if r.returncode == 0:
            return "reflink"
        if dst.exists():
            dst.unlink()
        log("this filesystem cannot reflink; falling back to a full copy")
    _full_copy(src, dst, log)
    return "copy"


# ---------------------------------------------------------------------------
# build
# ---------------------------------------------------------------------------

def _face(row: dict) -> str:
    f = row.get("face") or row.get("measure")
    return f if f in (tc.FONT0, tc.FONT1) else tc.FONT1


def _canonical(row: dict, text: str) -> Optional[str]:
    """What the readers show for ``text`` after a write (folds, raw codes)."""
    try:
        data, _ = tc.from_display(text, row.get("font", tc.FIELD), row.get("ctl", "c0"), _face(row))
    except tc.TxEncodeError:
        return None
    return tc.to_display(data, row.get("ctl", "c0"), row.get("font", tc.FIELD), _face(row))


def load_edits(project: dict) -> Tuple[Dict[str, str], int]:
    """Non-empty translations of the project -> ({id: text}, drafts)."""
    edits, drafts = {}, 0
    for rid, t in (project.get("translations") or {}).items():
        text = t.get("text", "") if isinstance(t, dict) else str(t)
        if not text.strip():
            continue
        edits[rid] = text
        if isinstance(t, dict) and t.get("state") != "done":
            drafts += 1
    return edits, drafts


def split_edits(edits: Dict[str, str]) -> Tuple[Dict[str, Dict[str, str]], List[str]]:
    per = {fam: {} for fam, _ in FAMILIES}
    unknown = []
    for rid, text in edits.items():
        fam = rid.split(":", 1)[0]
        if fam in per:
            per[fam][rid] = text
        else:
            unknown.append(rid)
    return per, unknown


# ---------------------------------------------------------------------------
# menu lines that would take their own end
# ---------------------------------------------------------------------------

def menu_line_dangles(data: bytes) -> bool:
    """The menu message line of the USA program (FUN_00227f38 copies it, FUN_00227aa8
    draws it) takes every byte from 0x80 up together with the byte after it, whatever
    that byte is. True when the last such byte of ``data`` would take what follows the
    line: its end, or the line break. Seen in PCSX2 (2026-11-28, USA Disc 1): "…de
    vídeo: sí" and "Субтитры: нет" (three one-byte letters) were followed at once by the
    next string, "Adjust screen position."; "Звук: да" (two) and "…: нет." were not.
    No retail menu string ends that way: every high byte there is half of a pair."""
    i, n = 0, len(data)
    while i < n:
        if data[i] >= 0x80:
            if i + 1 >= n:
                return True
            i += 2
        else:
            i += 1
    return False


def pad_menu_ends(edits: Dict[str, str]) -> Tuple[Dict[str, str], List[str]]:
    """``edits`` (id -> the text a family writes, new letters already as codes) with a
    space added after every line of a menu string (``.txd``) that ``menu_line_dangles``.
    The space is drawn as nothing and gives the last letter its second byte, so the
    line stops where it should (seen in PCSX2: "…: activé " ends cleanly). Each line of
    a string is looked at by itself: a break is two plain bytes, so the line after it
    starts fresh. -> (edits, the ids changed)"""
    out, changed = dict(edits), []
    for rid, text in edits.items():
        if ".txd:" not in rid or not text:
            continue
        parts = text.split("\n")
        hit = False
        for k, seg in enumerate(parts):
            try:
                data, _ = tc.from_display(seg, ctl="us")
            except tc.TxEncodeError:
                hit = False                 # the family's own check names the character
                break
            if menu_line_dangles(data):
                parts[k] = seg + " "
                hit = True
        if hit:
            out[rid] = "\n".join(parts)
            changed.append(rid)
    return out, changed


def _modules(per: Dict[str, Dict[str, str]]) -> Dict[str, object]:
    return {fam: importlib.import_module(mod) for fam, mod in FAMILIES if per[fam]}


def validate_all(retail: str, per: Dict[str, Dict[str, str]], mods: Dict[str, object],
                 log: Callable[[str], None] = print) -> Tuple[Dict[str, List[str]], Dict[str, dict]]:
    """Errors of every family at once (nothing is written) and the retail
    rows of the edited ids."""
    errors: Dict[str, List[str]] = {}
    rows: Dict[str, dict] = {}
    for fam, mod in mods.items():
        t = time.time()
        fam_rows = {r["id"]: r for r in mod.rows(retail)}
        for rid in per[fam]:
            if rid in fam_rows:
                rows[rid] = fam_rows[rid]
        errs = mod.validate(per[fam], retail)
        for rid, es in errs.items():
            if es:
                errors.setdefault(rid, []).extend(es)
        log(f"validate {fam}: {len(per[fam])} edit(s), {len(errs)} with errors "
            f"({time.time() - t:.1f} s)")
    return errors, rows


def gate_conflict_rows(retail: str, skip: Iterable[str] = ()) -> Dict[str, str]:
    """{id: the original text} of the untouched text rows of a USA disc that the large-
    alphabet gate would read differently from the retail gate: a lone byte A5 or B0-CF in
    front of a byte A1-FE (``glyphs.gate_changes``; two Latin-1 letters such as "°É" would
    draw as one kanji-row cell). A build that opens the kanji rows writes these rows again
    with their original text, and the encoder gives the first letter its two-byte code, so
    the player sees what the retail disc shows. Rows a player never sees (developer lines,
    ``glyphs.visible_retail``), locked rows and rows in ``skip`` (the project's own) are left
    out. USA Disc 1 has no such row (measured 2026-11-28); Disc 2 was never measured, which
    is why this is done and not only warned about."""
    import glyphs
    if tc.build_of(retail) != "us":
        return {}
    skip = set(skip)
    txt = importlib.import_module("txfam_txt")
    adr = tc.load_fonts(retail)["font0"].adr.unlocked("none")
    out: Dict[str, str] = {}
    for r in txt.rows(retail):
        if r["id"] in skip or r.get("lock") or r.get("ctl") not in (None, "us") or not r.get("src"):
            continue
        if not any(ord(c) >= 0x80 for c in r["src"]):
            continue
        try:
            data, _ = tc.from_display(r["src"], ctl="us")
        except tc.TxEncodeError:
            continue
        if glyphs.visible_retail(data) and glyphs.gate_changes(adr, data):
            out[r["id"]] = r["src"]
    return out


def critical_edits(retail: str, per: Dict[str, Dict[str, str]], mods: Dict[str, object]) -> Dict[str, str]:
    """{id: the original text} of every edit that changes a string the game reads as data (the
    families' ``critical``): a file name, a module argument, a data tag."""
    out: Dict[str, str] = {}
    for fam, mod in mods.items():
        if hasattr(mod, "critical"):
            out.update(mod.critical(retail, per[fam]))
    return out


def refuse_critical(retail: str, per: Dict[str, Dict[str, str]], mods: Dict[str, object]) -> None:
    """Stop the build, naming each row, when the project changes a string the game reads as data."""
    crit = critical_edits(retail, per, mods)
    if not crit:
        return
    new = {rid: text for edits in per.values() for rid, text in edits.items()}
    lines = [f"  {rid}: {crit[rid]!r} -> {new.get(rid, '?')!r}" for rid in sorted(crit)]
    raise BuildError(
        f"{len(crit)} translation(s) change a string the game reads as data (a file name, a data tag), "
        f"not text a player sees. A disc built with them may stop at a black screen, so nothing was "
        f"written. Clear these rows in the editor (Advanced, show hidden) or take them out of the "
        f"project, then build again:\n" + "\n".join(lines[:200])
        + (f"\n  ... and {len(lines) - 200} more" if len(lines) > 200 else ""))


def layout_problems(iso_path: str) -> Tuple[int, List[str]]:
    """(objects relocated past their chain's end, overlapping extents) of an
    image: every TOC object of every chain plus every ISO9660 file that is not
    a chain part, as absolute byte ranges. Retail has 0 and none."""
    from chains import CHAINS, available_chains
    from iso9660 import IsoImage
    import repack
    iso = IsoImage(iso_path)
    ivs: List[Tuple[int, int, str]] = []
    relocated = 0
    try:
        parts = {n for names in CHAINS.values() for n in names}
        for chain in available_chains(iso):          # Disc 1 has chains 0 and 1, Disc 2 chains 0 and 2
            writer, entries, _ = repack._load_chain(iso.mm, iso, chain)
            for e in entries:
                if e.byte_offset >= writer.total:
                    relocated += 1
                if e.size:
                    for a, _src, n in writer._spans(e.byte_offset, e.size):
                        ivs.append((a, a + n, f"chain{chain} {e.path}"))
        for name, f in iso.files.items():
            if name not in parts and f.size and not f.is_dir:
                ivs.append((f.lba * repack.SECTOR, f.lba * repack.SECTOR + f.size, name))
    finally:
        iso.close()
    ivs.sort()
    problems: List[str] = []
    end, owner = -1, ""
    for a, b, label in ivs:
        if a < end:
            problems.append(f"{label} (from byte {a}) overlaps {owner} (to byte {end})")
        if b > end:
            end, owner = b, label
    return relocated, problems


_LOCK_MAX_AGE = 6 * 3600        # no build runs this long; an older lock is stale


def _pid_alive(pid: int) -> Optional[bool]:
    """True/False when the OS can say whether ``pid`` is running, None when
    it cannot. POSIX asks with signal 0. On Windows ``os.kill(pid, 0)`` would
    send a console event, so the process is opened and its exit code read."""
    if pid <= 0:
        return None
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return None
        return True
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        h = k32.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            err = ctypes.get_last_error()
            if err == 87:                                # ERROR_INVALID_PARAMETER: no such process
                return False
            return True if err == 5 else None            # ERROR_ACCESS_DENIED: it exists
        try:
            code = wintypes.DWORD()
            if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
                return None
            return code.value == 259                     # STILL_ACTIVE
        finally:
            k32.CloseHandle(h)
    except Exception:
        return None


def _take_lock(out: Path) -> Path:
    """Create ``OUT.lock`` holding our pid; refuse while another live build
    holds it. A lock is taken over when its process is gone, or when the OS
    cannot say and the lock is older than any build takes."""
    lock = out.with_name(out.name + ".lock")
    for _ in range(2):
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            try:
                said = lock.read_text().strip()
            except OSError:
                said = ""
            try:
                pid = int(said or "0")
            except ValueError:
                pid = 0                                  # junk: judged by its age alone
            try:
                age = time.time() - lock.stat().st_mtime
            except OSError:
                age = 0.0
            if pid <= 0:
                alive = age < 60                         # still being written, or junk
            else:
                state = _pid_alive(pid)
                alive = (age < _LOCK_MAX_AGE) if state is None else state
            if alive:
                raise BuildError(f"another build{f' (pid {pid})' if pid > 0 else ''} is writing "
                                 f"{out.name}; wait for it to finish (or delete {lock.name} "
                                 f"if no build is running)")
            # Taken over by renaming it away, so that only one of two builders that both
            # found it stale gets it; and if what was renamed is not the lock that was read
            # (the other builder's fresh one, made in between), it is put back.
            mine = lock.with_name(lock.name + f".stale-{os.getpid()}")
            try:
                os.rename(str(lock), str(mine))
            except FileNotFoundError:
                continue
            try:
                same = mine.read_text().strip() == said
            except OSError:
                same = True
            if not same:
                try:
                    os.rename(str(mine), str(lock))
                except OSError:
                    pass
                raise BuildError(f"another build is writing {out.name}; wait for it to finish")
            try:
                mine.unlink()
            except OSError:
                pass
            continue
        with os.fdopen(fd, "w") as fh:
            fh.write(str(os.getpid()))
        return lock
    raise BuildError(f"could not take {lock.name}")


def _verify(out: str, retail: str, per: Dict[str, Dict[str, str]], mods: Dict[str, object],
            rows: Dict[str, dict]) -> Tuple[int, List[str]]:
    """Re-read every edited row from ``out``. -> (rows checked, problems)."""
    got: Dict[str, str] = {}
    problems: List[str] = []
    for fam, mod in mods.items():
        got.update(mod.read_back(out, retail, list(per[fam])))
    n = 0
    for fam, edits in per.items():
        for rid, text in edits.items():
            n += 1
            row = rows[rid]
            back = got.get(rid)
            if back is None:
                problems.append(f"{rid}: not found when re-reading the output")
                continue
            if back in (text, _canonical(row, text)):
                continue
            problems.append(f"{rid}: reads back {back[:60]!r}, expected {text[:60]!r}")
    return n, problems


def apply_unlock(image: str, mode: str, log: Callable[[str], None] = print) -> List[str]:
    """Write the large-alphabet patch ``mode`` ("kanji" / "kanji2", ``font.UNLOCK_SITES``)
    into the boot executable of ``image`` (a copy, never the retail image) in place,
    and read it back: the executable on the image must then carry exactly ``mode``
    and, with the patch taken out again, be byte for byte what it was before.
    -> problems (empty = good). Runs after the families: their readers and writers
    compare the executable with the retail one."""
    import font as fontmod
    import glyphs
    import region
    import repack
    from iso9660 import IsoImage

    def exe_of() -> bytes:
        iso = IsoImage(image)
        try:
            return region.executable(iso)[1]
        finally:
            iso.close()
    try:
        before = exe_of()
        name, new, report = glyphs.unlock_exe(image, mode)
        repack.patch_fs_file(image, name, new, verbose=False)
        after = exe_of()
        got = glyphs.applied_unlock(after)
    except (glyphs.GlyphError, repack.RepackError, region.ElfError) as e:
        return [f"the large-alphabet patch could not be written: {e}"]
    problems = []
    if got != mode:
        problems.append(f"{name}: the executable carries unlock {got!r}, not {mode!r}")
    if len(after) != len(before) or fontmod.unpatched(after) != fontmod.unpatched(before):
        problems.append(f"{name}: bytes outside the patch sites changed")
    if after != new:
        problems.append(f"{name}: does not read back as patched")
    if not problems:
        sites = [r for r in report if "already" not in r]
        log(f"large alphabet: {name} patched in place for unlock {mode} ({len(sites)} site(s), "
            f"{sum(len(p.new) for p in glyphs.unlock_patches(mode)) // 4} words; read back, the rest of the "
            f"file is unchanged)")
    return problems


def unlock_copy(iso: str, out_iso: str, mode: str, overwrite: bool = False) -> int:
    """``txbuild.py unlock``: a copy of ``iso`` whose executable carries the
    large-alphabet patch ``mode``. For the kit's command-line route (lang-scan
    --unlock, patch, text-import, exe-import, then this, last)."""
    src, out = Path(iso).expanduser(), Path(out_iso).expanduser()
    if not src.is_file():
        print(f"refused: no image at {src}", file=sys.stderr)
        return 1
    if _same_file(out, src):
        print("refused: --out is the source image; the patch is written into a copy", file=sys.stderr)
        return 1
    if out.exists() and not overwrite:
        print(f"refused: {out} already exists; pass --overwrite to replace it", file=sys.stderr)
        return 1
    why = original_at(out) if out.exists() else None
    if why:
        print(f"refused: {why}", file=sys.stderr)
        return 1
    # the copy is patched under another name: a file already at --out is replaced only by a
    # finished, checked image, and is still there when the patch is refused
    partial = out.with_name(out.name + ".partial")
    if _same_file(partial, src):
        print("refused: --out.partial is the source image", file=sys.stderr)
        return 1
    how = clone(src, partial)
    bad = apply_unlock(str(partial), mode)
    if bad:
        partial.unlink()
        for b in bad:
            print(f"refused: {b}", file=sys.stderr)
        return 1
    os.replace(str(partial), str(out))
    print(f"wrote {out} ({how} of {src.name}, unlock {mode})")
    return 0


def original_at(out: Path) -> Optional[str]:
    """Why the file at ``out`` is never replaced: it is an untouched original (the other
    disc's, a second copy of this one), or it cannot be read to rule that out. None when
    "replace" may go ahead: an earlier build, or a file that is no disc image the kit
    reads. The whole image is read only when its executables, table of contents and size
    are a retail disc's (``txproject.image_check``)."""
    try:
        ic = txproject.image_check(str(out))
    except OSError as e:
        return (f"{out} could not be read to make sure it is not an untouched original ({e}); "
                f"give the output another name")
    except Exception:                   # not a disc image the kit reads: replaced as asked
        return None
    if ic and ic.get("state") == "retail":
        return (f"{out} is an untouched original ({ic.get('name') or 'a retail disc'}); "
                f"a build never replaces one. Give the output another name.")
    return None


def _same_file(a: Path, b: Path) -> bool:
    if a.resolve() == b.resolve():
        return True
    try:
        return a.exists() and b.exists() and os.path.samefile(a, b)
    except OSError:
        return False


def build(project_path: str, retail_iso: str, out_iso: str,
          log: Callable[[str], None] = print, overwrite: bool = False) -> dict:
    """Build ``out_iso`` from the project. Raises BuildError (nothing left
    under ``out_iso`` or ``out_iso.partial``) when anything is wrong. What the
    retail fonts draw is judged with the retail image's own build (a Japan disc
    has kanji and Cyrillic but no accented Latin: ``txcodec.JP_NATIVE``)."""
    import txcodec as tc
    with tc.use_build(tc.build_of(retail_iso)):
        return _build(project_path, retail_iso, out_iso, log, overwrite)


def _build(project_path: str, retail_iso: str, out_iso: str,
           log: Callable[[str], None] = print, overwrite: bool = False) -> dict:
    t0 = time.time()
    retail = Path(retail_iso).expanduser()
    out = Path(out_iso).expanduser()
    partial = out.with_name(out.name + ".partial")
    if not retail.is_file():
        raise BuildError(f"no retail image at {retail}")
    if _same_file(out, retail) or _same_file(partial, retail):
        raise BuildError("the output path is the retail image; pick another name "
                         "(the retail image is never written)")
    if out.suffix.lower() != ".iso":
        raise BuildError(f"the output should end in .iso: {out}")
    if out.exists() and not overwrite:
        raise BuildError(f"{out} already exists; pass --overwrite to replace it")
    if out.exists():
        # "replace" is for an earlier build, never for an untouched original (original_at)
        why = original_at(out)
        if why:
            raise BuildError(why)
    if not out.parent.is_dir():
        raise BuildError(f"no such folder: {out.parent}")

    project = txproject.load(str(Path(project_path).expanduser()))
    c = _checks(project, retail, log, Path(project_path).name)
    return _build_validated(retail, out, partial, overwrite, project_path, c["per"], c["mods"], c["edits"],
                            c["drafts"], c["plan"], c["target"], log, t0)


def _checks(project: dict, retail: Path, log: Callable[[str], None], name: str = "the project",
            found: Optional[dict] = None, glyphs: bool = True) -> dict:
    """Everything a build decides about a project before it validates the rows and
    takes its lock: the disc, the base image, the target, strings the game reads as
    data, and (a language with new letters) the glyph plan. Nothing is written to
    any image. Raises BuildError for a refusal. ``found`` (``preflight``): per-row
    refusals go into ``found["errors"]`` and the checks go on, and the whole image
    is not read; ``glyphs`` off leaves the glyph plan to the build.
    -> {"per", "mods", "edits", "drafts", "plan", "target", "script", "planned"}"""
    rid = txproject.retail_id(str(retail))
    want_rid = project.get("retail_id") or ""
    if want_rid and want_rid != rid:
        raise BuildError(
            f"this project was made for a different disc image (retail id {want_rid[:12]}..., "
            f"this image {rid[:12]}...). Pick the untouched image the project was "
            f"started from: a patched copy cannot be the base of a build, and Disc 1 and "
            f"Disc 2 are different images (carry the shared rows over with the editor's "
            f"TSV export and import).")
    if not want_rid:
        log("note: the project has no retail id; building against this image anyway")
    try:          # the retail id does not see an in-place mod (textures): the whole image does (F54)
        ic = txproject.cached_image_check(str(retail))
        if ic is None and found is not None:
            ic = {"state": "unknown"}       # a check reads no whole image; the build does, once
        if ic is None:
            size = retail.stat().st_size
            rec = txproject.RETAIL_IMAGES.get(rid)
            if rec and rec[0] == size:      # otherwise image_check answers at once, reading nothing
                log(f"checking that {retail.name} is the untouched retail disc: reading the whole image once "
                    f"({size / (1 << 30):.1f} GB; the answer is kept for later builds)")
            step = [0]

            def progress(done, total):
                if done >> 30 > step[0]:
                    step[0] = done >> 30
                    log(f"  read {done / (1 << 30):.0f} of {total / (1 << 30):.1f} GB")
            ic = txproject.image_check(str(retail), rid, progress=progress)
    except Exception:            # an informational check: it never stops a build
        ic = {"state": "unknown"}
    if ic["state"] == "modified":
        log(f"note: {retail.name} is {ic['message']}. The text is built as on the retail disc, "
            f"and the output keeps those other changes too")
    relocated, overlaps = layout_problems(str(retail))
    if relocated or overlaps:
        raise BuildError(
            f"{retail.name} is not an untouched image: {relocated} object(s) already sit "
            f"past their chain's end" + (f" and {len(overlaps)} overlap" if overlaps else "")
            + " (an earlier build or import grew them). A patched copy cannot be the base "
              "of a build; pick the untouched image.")
    edits, drafts = load_edits(project)
    if not edits:
        raise BuildError("the project has no translations yet; nothing to build")
    per, unknown = split_edits(edits)
    if unknown:
        raise BuildError(f"{len(unknown)} id(s) belong to no family: " + ", ".join(unknown[:10]))
    try:
        target = txtarget.resolve_target(project)
    except txtarget.TargetError as e:
        raise BuildError(f"the project's target is not valid: {e}") from None
    log(f"project {name}: language {project.get('language') or '?'} "
        f"(target {target['code'] or '?'}, {target['kind']}), "
        f"{len(edits)} translation(s) ({drafts} still draft): "
        + ", ".join(f"{fam} {len(per[fam])}" for fam, _ in FAMILIES if per[fam]))

    mods = _modules(per)
    if found is None:
        refuse_critical(str(retail), per, mods)      # before any glyph is planned or any byte written
    else:
        found["edits"], found["drafts"] = len(edits), drafts
        for bad in critical_edits(str(retail), per, mods):
            found["errors"].setdefault(bad, []).append(
                "changes a string the game reads as data (a file name, a data tag), not text a player sees; "
                "a disc built with it may stop at a black screen. Clear this row")
    plan = None
    res = {"mods": mods, "edits": edits, "drafts": drafts, "target": target, "script": False, "planned": False}
    if target["kind"] != "builtin":
        erows = edited_rows(str(retail), per, mods)
        if txtarget.needs_glyphs(target, erows, edits):
            res["script"] = True
            if found is not None:
                found["script"] = True
            if not glyphs:
                return dict(res, per=per, plan=None, rows=erows)
            ok, msg = txtarget.shaping_available()
            if not ok:
                raise BuildError(f"{target['name']} needs new glyphs: {msg}")
            t = time.time()
            try:
                plan = txtarget.plan_glyphs(str(retail), target, erows, edits, log)
            except txtarget.TargetError as e:
                raise BuildError(str(e)) from None
            log(f"new glyphs planned ({time.time() - t:.1f} s)")
            if (plan.unlock or "none") != "none":
                # the kanji rows are open: original lines the new gate would read differently
                # are written again as they are, so the encoder recodes them (gate_conflict_rows)
                again = gate_conflict_rows(str(retail), skip=edits)
                if again:
                    t = time.time()
                    rows2 = dict(erows)
                    txt_mod = importlib.import_module("txfam_txt")
                    rows2.update({r["id"]: r for r in txt_mod.rows(str(retail)) if r["id"] in again})
                    try:
                        plan2 = txtarget.plan_glyphs(str(retail), target, rows2, dict(edits, **again), log)
                    except txtarget.TargetError as e:
                        raise BuildError(str(e)) from None
                    # a rewritten line that no longer fits its place keeps its retail bytes
                    mods2 = dict(mods, txt=txt_mod)
                    bad, _rows = validate_all(str(retail), {fam: ({k: v for k, v in plan2.edits.items() if k in again}
                                                                 if fam == "txt" else {}) for fam, _ in FAMILIES},
                                              {"txt": txt_mod}, lambda m: None)
                    for k in bad:
                        plan2.edits.pop(k, None)
                    done = sorted(k for k in again if k in plan2.edits)
                    plan = plan2
                    mods = mods2
                    res["mods"] = mods
                    res["recoded"] = done
                    log(f"note: {len(done)} original line(s) would read differently with the kanji rows opened; "
                        f"they are written again so the game shows them as before"
                        + (f" (first: {done[0]})" if done else "")
                        + (f". {len(bad)} could not be (no room in their place) and will show a wrong letter: "
                           + ", ".join(sorted(bad)[:5]) if bad else "") + f" ({time.time() - t:.1f} s)")
            per, _ = split_edits(plan.edits)
            res["planned"] = True
    # A menu line that ends in a lone high byte takes its own end with it (menu_line_dangles).
    # A space after the line gives that byte its pair, for typed letters (í, é) and for new
    # ones (Russian, Arabic) alike. With the kanji rows opened the encoder already writes a
    # typed letter at a line's end with two bytes; what it cannot recode (a lone FE or FF, a
    # typed escape) is caught here too. The project's own text is not changed.
    if per.get("txt") and tc.build_of(str(retail)) == "us":
        per["txt"], padded = pad_menu_ends(per["txt"])
        if padded:
            log(f"note: {len(padded)} menu line(s) end in a letter the game's menu line reads together with "
                f"the byte after it; the build adds a space after each, so the line stops where it should "
                f"(first: {padded[0]})")
            res["padded"] = padded
    return dict(res, per=per, plan=plan)


_ROW_LINE = re.compile(r"^\s+((?:" + "|".join(fam for fam, _ in FAMILIES) + r"):\S+?):\s+(.*)$")
_SAID = ("note: ", "no font is chosen", "the new letters do not fit", "still too many")


def preflight(project: dict, retail_iso: str, glyphs: bool = True) -> dict:
    """The checks a build makes before it writes anything, over the WHOLE project
    (the editor's per-line checker sees one line at a time): the disc and the base
    image, the target, ids of no family, strings the game reads as data, the new
    letters drawn and placed in the font (in a temporary folder; ``glyphs`` off
    leaves that step to the build and only counts the letters), then every
    family's own rules with the touched objects rebuilt in memory. The same code
    as the build (``_checks``, ``validate_all``, the families' ``warnings``).
    Nothing is written to any image and the whole image is not read.
    -> {"ok", "errors": {id: [..]}, "warnings": {id: [..]}, "notes": [..],
        "edits": n, "drafts": n, "script": bool, "planned": bool}
    ``script``: a translation needs a letter the disc's font lacks; ``planned``:
    those letters were drawn and placed here, as the build will."""
    out: dict = {"ok": False, "errors": {}, "warnings": {}, "notes": [], "edits": 0, "drafts": 0,
                 "script": False, "planned": False}
    retail = Path(retail_iso).expanduser()
    if not retail.is_file():
        out["notes"].append(f"no retail image at {retail}")
        return out
    said: List[str] = []
    refused = False

    def refuse(msg: str) -> None:
        nonlocal refused
        refused = True
        rows = [m for m in map(_ROW_LINE.match, msg.splitlines()[1:]) if m]
        for m in rows:
            out["errors"].setdefault(m.group(1), []).append(m.group(2).strip())
        out["notes"].append(msg.splitlines()[0].rstrip(":") if rows else msg)

    with tc.use_build(tc.build_of(str(retail))):
        try:
            c = _checks(project, retail, said.append, found=out, glyphs=glyphs)
        except BuildError as e:
            refuse(str(e))
            c = None
        if c is not None:
            out["planned"] = c["planned"]
            edits, target = c["edits"], c["target"]
            per, mods = c["per"], c["mods"]
            if c["script"] and not c["planned"]:
                # the letters are drawn by the build: say what can be said without drawing them.
                # Rows with no new letter are checked as the build checks them (below); a row
                # with one is checked for its lock and for letters no build can draw
                letters, plain = set(), {}
                for k in sorted(edits):
                    row = c["rows"].get(k)
                    cov = txtarget.coverage(edits[k], target) if row is not None else None
                    if cov is None or not cov["glyph"]:
                        plain[k] = edits[k]
                        continue
                    letters.update(cov["glyph"])
                    if row.get("lock"):
                        out["errors"].setdefault(k, []).append(f"locked: {row['lock']}")
                    if cov["impossible"]:
                        out["errors"].setdefault(k, []).append(
                            f"cannot draw {cov['impossible'][:20]!r} "
                            f"({', '.join(tc.char_name(x) for x in cov['impossible'][:3])})")
                per, _unknown = split_edits(plain)
                mods = {fam: mod for fam, mod in mods.items() if per[fam]}
                if not txtarget.new_letters_possible():
                    refuse(f"{target['name']} needs letters this disc's font does not have "
                           f"({' '.join(sorted(letters)[:12])}), and new letters cannot be drawn into the Japan "
                           f"font: use a USA disc as the base for this language")
                else:
                    try:
                        t2 = txtarget.with_font(target, "".join(sorted(letters)))
                        txtarget._check_font(t2.get("font", ""), int(t2.get("face") or 0), "".join(sorted(letters)), t2)
                    except txtarget.TargetError as e:
                        refuse(str(e))
                    try:
                        big = txtarget.large_alphabet_note(str(retail), target, edits)
                    except Exception:                       # noqa: BLE001 - a hint only
                        big = None
                    if big:
                        if big.get("pinned") == "none" or not big.get("unlock"):
                            refuse(big["message"])
                        else:
                            out["notes"].append(big["message"])
                    out["notes"].append(f"{len(letters)} new letter(s) are drawn and fitted into the font when "
                                        f"you build; that step is checked by the build itself")
            errors, _rows = validate_all(str(retail), per, mods, said.append)
            for k, v in errors.items():
                out["errors"].setdefault(k, []).extend(x for x in v if x not in out["errors"].get(k, []))
            for fam, mod in mods.items():
                if hasattr(mod, "warnings"):
                    for k, ws in mod.warnings(per[fam], str(retail)).items():
                        if ws:
                            out["warnings"].setdefault(k, []).extend(ws)
    for ln in said:
        s = ln.strip()
        if s.startswith(_SAID):
            out["notes"].append(s[6:] if s.startswith("note: ") else s)
    out["ok"] = not out["errors"] and not refused
    return out


def udf_problems(retail: str, out: str) -> List[str]:
    """Where the UDF half of ``out`` disagrees with its ISO9660 half
    (``repack.udf_problems``: the anchors, the partition's size, one file entry
    per ISO9660 file at its place and size). A file grown or moved without
    ``repack.sync_udf`` shows up here; the PS2 reads ISO9660, a PC that mounts
    the image reads UDF. Nothing is said when the base image has no consistent
    UDF half itself (a disc built in code): there is nothing to keep in step."""
    import repack
    if repack.udf_problems(retail):
        return []
    return list(repack.udf_problems(out))


def edited_rows(retail: str, per: Dict[str, Dict[str, str]],
                mods: Dict[str, object]) -> Dict[str, dict]:
    """{id: catalog row} for every edited id (the families' rows(), cached)."""
    out: Dict[str, dict] = {}
    for fam, mod in mods.items():
        want = per[fam]
        for r in mod.rows(retail):
            if r["id"] in want:
                out[r["id"]] = r
    return out


def _build_validated(retail: Path, out: Path, partial: Path, overwrite: bool, project_path: str,
                     per, mods, edits, drafts, plan, target, log, t0) -> dict:
    errors, rows = validate_all(str(retail), per, mods, log)
    if errors:
        lines = [f"  {k}: {m}" for k, ms in sorted(errors.items()) for m in ms]
        raise BuildError(f"{len(errors)} translation(s) cannot be built; nothing was written:\n"
                         + "\n".join(lines[:200])
                         + (f"\n  ... and {len(lines) - 200} more" if len(lines) > 200 else ""))

    for fam, mod in mods.items():
        if hasattr(mod, "warnings"):
            for rid, ws in sorted(mod.warnings(per[fam], str(retail)).items()):
                for w in ws:
                    log(f"warning: {rid}: {w}")

    lock = _take_lock(out)
    try:
        summary = _build_locked(retail, out, partial, overwrite, per, mods, rows, edits, drafts,
                                log, t0, plan)
        summary["target"] = {k: target.get(k) for k in ("code", "kind", "script", "rtl", "font")}
        if plan is not None:
            summary["glyphs"] = {k: v for k, v in plan.report.items() if k != "chars"}
        return summary
    finally:
        try:
            lock.unlink()
        except FileNotFoundError:
            pass


def _replace_output(partial: Path, out: Path) -> None:
    """os.replace, tried once more after a moment when Windows refuses it (a virus
    scanner that has just opened the new file lets go quickly; an emulator does not)."""
    try:
        os.replace(str(partial), str(out))
    except PermissionError:
        if os.name != "nt":
            raise
        time.sleep(1.0)
        os.replace(str(partial), str(out))


def _build_locked(retail: Path, out: Path, partial: Path, overwrite: bool, per, mods, rows,
                  edits, drafts, log, t0: float, plan=None) -> dict:
    if out.exists() and not overwrite:
        raise BuildError(f"{out} already exists; pass --overwrite to replace it")
    if partial.exists():
        log(f"removing a stale {partial.name} from an earlier build")
        partial.unlink()
    summary = {"out": str(out), "edits": len(edits), "drafts": drafts}
    keep = False
    try:
        t = time.time()
        how = clone(retail, partial, log)
        log(f"{how} of the retail image -> {partial.name} ({time.time() - t:.1f} s)")
        # everything below patches in place: never let it write to the retail image
        # (a hard link or a clone that came back as the same file)
        if _same_file(partial, retail):
            raise BuildError(f"{partial.name} is the retail image itself; refusing to patch it")
        patches = {}
        fonts_done: List[str] = []
        if plan is not None and plan.fonts:
            # the fonts first, as the kit's own order has it (docs/ALPHABETS.md): same size, in place
            from repack import patch_iso, read_entry
            for name, data in plan.fonts.items():
                if len(data) != len(read_entry(str(retail), 0, name)):
                    raise BuildError(f"{name} changed size when the new letters were drawn")
                patches[(0, name)] = data
            patch_iso(str(partial), patches, verbose=False, grow=False)
            fonts_done = [f"{name} ({plan.report.get('glyphs')} new glyphs)" for name in plan.fonts]
            log(f"fonts: redrew {', '.join(fonts_done)}")
        for fam, _ in FAMILIES:
            if fam in mods:
                t = time.time()
                mods[fam].apply(str(partial), str(retail), per[fam], log=log)
                log(f"applied {fam}: {len(per[fam])} edit(s) ({time.time() - t:.1f} s)")
        summary["fonts"] = fonts_done
        t = time.time()
        n, problems = _verify(str(partial), str(retail), per, mods, rows)
        if patches:
            from repack import read_entry
            for (chain, name), data in patches.items():
                if read_entry(str(partial), chain, name) != data:
                    problems.append(f"{name}: does not read back as patched")
        _reloc, overlaps = layout_problems(str(partial))
        problems += [f"layout: {x}" for x in overlaps]
        problems += udf_problems(str(retail), str(partial))
        if problems:
            raise BuildError(f"{len(problems)} row(s) did not read back as written:\n  "
                             + "\n  ".join(problems[:50]))
        log(f"verified: {n} edited row(s) read back from the output ({time.time() - t:.1f} s)")
        unlock = getattr(plan, "unlock", "none") if plan is not None else "none"
        if unlock != "none":
            # last: the families' readers above compare the executable with the retail one
            bad = apply_unlock(str(partial), unlock, log)
            if bad:
                raise BuildError("the large-alphabet patch did not read back:\n  " + "\n  ".join(bad))
        summary["unlock"] = unlock
        try:
            _replace_output(partial, out)       # replaces an existing output in one step
        except PermissionError as e:
            keep = True                         # a verified image: never thrown away here
            raise BuildError(
                f"the build is finished and verified, but {out.name} could not be replaced: another "
                f"program has it open (an emulator such as PCSX2?). Close that program and build again, "
                f"or use the finished image as it is: it is kept as {partial} (rename it to end in .iso; "
                f"{e.strerror or e})") from None
    except BaseException:
        if partial.exists() and not keep:
            partial.unlink()
            log(f"removed {partial.name}")
        raise
    summary["seconds"] = round(time.time() - t0, 1)
    log(f"done: {out} ({len(edits)} translation(s), {summary['seconds']} s)")
    return summary


# ---------------------------------------------------------------------------
# selftest
# ---------------------------------------------------------------------------

def _sample_project(iso: str, language: str = "es") -> Tuple[dict, Dict[str, str]]:
    """A project with a few valid translations in every category of every family."""
    edits: Dict[str, str] = {}
    for fam, name in FAMILIES:
        mod = importlib.import_module(name)
        picked = mod.sample_edits(iso)
        print(f"picked {len(picked)} {fam} edit(s)")
        edits.update(picked)
    project = txproject.new_project(language, txproject.retail_id(iso))
    project["translations"] = {k: {"text": v, "state": "done"} for k, v in edits.items()}
    return project, edits


def _files_differ(a: str, b: str) -> List[str]:
    """Names of the ISO9660 files and TOC objects of two images that differ
    (b may have relocated objects: compared by content through the TOC)."""
    import hashlib
    from chains import CHAINS, ChainReader, available_chains
    from iso9660 import IsoImage
    from toc import parse_toc
    out: List[str] = []
    ia, ib = IsoImage(a), IsoImage(b)
    try:
        parts = {n for names in CHAINS.values() for n in names}
        for name, f in ia.files.items():
            if f.is_dir or name in parts:
                continue
            if name not in ib.files or bytes(ia.read_file(name)) != bytes(ib.read_file(name)):
                out.append(name)
        for chain in available_chains(ia):
            ra, rb = ChainReader(ia, chain), ChainReader(ib, chain)
            ea = parse_toc(bytes(ra.toc_bytes()), CHAINS[chain][0])
            eb = {e.path: e for e in parse_toc(bytes(rb.toc_bytes()), CHAINS[chain][0])}
            for e in ea:
                o = eb.get(e.path)
                if o is None or o.size != e.size:
                    out.append(f"chain{chain} {e.path}")
                    continue
                ha, hb = hashlib.sha1(), hashlib.sha1()
                for part in ra.read_iter(e.byte_offset, e.size):
                    ha.update(part)
                for part in rb.read_iter(o.byte_offset, o.size):
                    hb.update(part)
                if ha.digest() != hb.digest():
                    out.append(f"chain{chain} {e.path}")
    finally:
        ia.close()
        ib.close()
    return out


def selftest(iso: str, scratch: Optional[str] = None) -> int:
    import json
    import tempfile
    t0 = time.time()
    ok = True

    def fail(msg):
        nonlocal ok
        ok = False
        print("FAIL:", msg)

    work = Path(scratch or tempfile.gettempdir()) / f"txbuild-selftest-{os.getpid()}"
    work.mkdir(parents=True, exist_ok=True)
    out = work / "selftest (ES).iso"
    proj = work / "selftest (ES).json"
    try:
        project, edits = _sample_project(iso)
        # three long lines in one scene's bank: it outgrows its slot and is relocated,
        # so the output is a patched image (refused as a base below)
        txt = importlib.import_module("txfam_txt")
        long_line = " ".join([txt.SAMPLE] * 40)[:1500]
        by_scene: Dict[str, List[dict]] = {}
        for r in txt.rows(iso):
            if r["cat"] == txt.NATIVE_CAT["talk.msgDtl"] and not r.get("lock") and not r.get("hide") \
                    and r["id"] not in edits:
                by_scene.setdefault(r["grp"], []).append(r)
        grow = next(rs for rs in by_scene.values() if len(rs) >= 3)[:3]
        for r in grow:
            edits[r["id"]] = txt.translate(r["src"], long_line)
            project["translations"][r["id"]] = {"text": edits[r["id"]], "state": "done"}
        txproject.save(str(proj), project)
        quiet = lambda m: None  # noqa: E731

        # refusals: retail as output, foreign retail id, a bad edit -> nothing written
        for label, kw, expect in (
                ("out = retail", dict(out_iso=iso), "retail image"),
                ("not .iso", dict(out_iso=str(work / "x.bin")), "end in .iso")):
            try:
                build(str(proj), iso, log=quiet, **kw)
                fail(f"{label}: accepted")
            except BuildError as e:
                if expect not in str(e):
                    fail(f"{label}: {e}")
        # "replace if it exists" never replaces an untouched original (here a stand-in file
        # that the image check is told is USA Disc 2)
        other = work / "other original.iso"
        other.write_bytes(b"an original")
        real_check = txproject.image_check
        txproject.image_check = lambda p, *a, **k: (
            {"state": "retail", "name": "USA Disc 2", "crc": "", "message": ""} if Path(p) == other else real_check(p, *a, **k))
        try:
            build(str(proj), iso, str(other), log=quiet, overwrite=True)
            fail("an untouched original given as the output was replaced")
        except BuildError as e:
            if "untouched original (USA Disc 2)" not in str(e) or other.read_bytes() != b"an original":
                fail(f"an original as the output: {e}")
        try:
            # the manual unlock command shares the guard
            import contextlib
            import io
            with contextlib.redirect_stderr(io.StringIO()) as said:
                rc = unlock_copy(iso, str(other), "kanji", overwrite=True)
            if rc != 1 or other.read_bytes() != b"an original" or "untouched original" not in said.getvalue():
                fail(f"txbuild.py unlock replaced an untouched original ({said.getvalue()[:80]})")
        finally:
            txproject.image_check = real_check
            other.unlink()
        # F54: a base whose bytes differ from the archive record (a texture mod keeps the
        # retail id) is named in the log; checked on an empty project (nothing is built)
        empty = work / "empty.json"
        txproject.save(str(empty), txproject.new_project("fr", project.get("retail_id") or ""))
        real_check, real_cached = txproject.image_check, txproject.cached_image_check
        for state, want in (("retail", False), ("modified", True)):
            logs: List[str] = []
            if state == "modified":
                txproject.image_check = lambda p, r=None, progress=None: {
                    "state": "modified", "message": "a changed copy of USA Disc 1 (test)"}
                txproject.cached_image_check = lambda p: None
            try:
                build(str(empty), iso, str(out), log=logs.append)
            except BuildError:
                pass
            finally:
                txproject.image_check, txproject.cached_image_check = real_check, real_cached
            if any("changed copy" in m for m in logs) != want:
                fail(f"image check note on a {state} base: {logs}")
        bad = dict(project, translations=dict(project["translations"]))
        locked = next(r for r in txt.rows(iso) if r.get("lock"))
        bad["translations"][locked["id"]] = {"text": "Bonjour", "state": "done"}
        bad_path = work / "bad.json"
        txproject.save(str(bad_path), bad)
        try:
            build(str(bad_path), iso, str(out), log=quiet)
            fail("locked edit accepted")
        except BuildError as e:
            if locked["id"] not in str(e):
                fail(f"locked edit: message lacks the id: {e}")
        if out.exists() or Path(str(out) + ".partial").exists():
            fail("a refused build left a file behind")
        exe = importlib.import_module("txfam_exe")
        crit_row = next((r for r in exe.rows(iso) if r.get("lock") == exe.LOCK_DATA and r["src"].isascii()
                         and r["src"][:1].isalpha() and "\\" in r["src"] and len(r["src"]) > 8), None)
        if crit_row is not None:         # a string the game reads as data: refused by name, before anything else
            bad = dict(project, translations=dict(project["translations"]))
            bad["translations"][crit_row["id"]] = {"text": "*" + crit_row["src"][1:], "state": "done"}
            txproject.save(str(bad_path), bad)
            try:
                build(str(bad_path), iso, str(out), log=quiet)
                fail("an edit of a string the game reads as data was accepted")
            except BuildError as e:
                if crit_row["id"] not in str(e) or "reads as data" not in str(e):
                    fail(f"data-string edit: the message does not name the row: {e}")
            if out.exists() or Path(str(out) + ".partial").exists():
                fail("a refused build left a file behind")
            same = dict(project, translations=dict(project["translations"]))
            same["translations"][crit_row["id"]] = {"text": crit_row["src"], "state": "done"}
            if critical_edits(iso, split_edits(load_edits(same)[0])[0], {"exe": exe}):
                fail("a data string left as it is was called a change")
            print(f"refusal: a change to {crit_row['id']} {crit_row['src']!r} stops the build by name; "
                  f"the same row left unchanged does not")
        wrong = dict(project, retail_id="0" * 40)
        txproject.save(str(bad_path), wrong)
        try:
            build(str(bad_path), iso, str(out), log=quiet)
            fail("foreign retail id accepted")
        except BuildError:
            pass
        lock = out.with_name(out.name + ".lock")
        lock.write_text(str(os.getpid()))
        try:
            build(str(proj), iso, str(out), log=quiet)
            fail("build accepted while another build holds the lock")
        except BuildError as e:
            if "another build" not in str(e):
                fail(f"lock: {e}")
        finally:
            lock.unlink()
        print("refusals: out=retail, not .iso, locked id, foreign retail id, output locked: "
              "all refused, nothing left")
        _preflight_selftest(iso, work, project, locked, crit_row, fail)

        lines: List[str] = []
        summary = build(str(proj), iso, str(out), log=lines.append)
        for x in lines:
            if x.startswith(("verified", "fonts", "clone", "copy", "reflink", "done", "applied", "note")):
                print("  " + x[:200])
        if not out.exists() or Path(str(out) + ".partial").exists():
            fail("output not under its final name")
        from repack import read_entry
        for name in txtarget.FONT_NAMES.values():
            if read_entry(str(out), 0, name) != read_entry(iso, 0, name):
                fail(f"{name} changed although the language needs no new letter")
        relocated, overlaps = layout_problems(str(out))
        if overlaps:
            fail(f"output layout overlaps: {overlaps[:3]}")
        if not relocated:
            fail("the long lines did not relocate their bank (the test wants one relocated object)")
        else:
            # a project with no retail id passes the id check: the layout check stops it
            txproject.save(str(bad_path), dict(project, retail_id=""))
            try:
                build(str(bad_path), str(out), str(work / "again.iso"), log=quiet)
                fail("a patched image was accepted as the base")
            except BuildError as e:
                if "not an untouched image" not in str(e):
                    fail(f"patched base: {e}")
        print(f"layout: {relocated} relocated object(s), no overlaps; patched base refused: "
              f"{bool(relocated)}")
        # what changed on the image is what the project names, and nothing else
        per, _ = split_edits(edits)
        want = set()
        for rid in per["txt"]:
            chain, path, _key = txt.parse_id(rid)
            want.add(f"chain{chain} {path}".lower())
        differ = _files_differ(iso, str(out))
        extra = [d for d in differ if d.lower() not in want and not d.upper().endswith(".OVL")
                 and not d.upper().startswith("SLUS") and not d.upper().startswith("XENOSAGA")]
        missing = [w for w in want if w not in {d.lower() for d in differ}]
        if extra or missing:
            fail(f"objects changed beyond the project's rows: {extra[:5]}; not changed: {missing[:5]}")
        print(f"differences from retail: {len(differ)} object(s)/file(s), all named by the project's rows: "
              f"{not extra and not missing}")
        try:
            build(str(proj), iso, str(out), log=quiet)
            fail("existing output overwritten without overwrite=True")
        except BuildError:
            pass
        # a project whose every translation equals its original writes nothing new
        cat_rows = [r for name in (m for _, m in FAMILIES) for r in importlib.import_module(name).rows(iso)]
        same = txproject.new_project("es", txproject.retail_id(iso))
        same["translations"] = {r["id"]: {"text": r["src"], "state": "done"} for r in cat_rows
                                if not r.get("lock") and r["src"].strip()}
        txproject.save(str(bad_path), same)
        ident = work / "identity.iso"
        summary2 = build(str(bad_path), iso, str(ident), log=quiet)
        differ = _files_differ(iso, str(ident))
        same_bytes = _same_bytes(iso, str(ident))
        if differ or not same_bytes:
            fail(f"a project of {len(same['translations'])} unchanged rows changed the image: {differ[:5]}")
        print(f"identity: {summary2['edits']} rows equal to their originals -> image byte-identical to retail: "
              f"{same_bytes}")
        ident.unlink()
        _udf_selftest(iso, work, proj, out, fail)
        _auto_font_selftest(iso, work, fail)
        if not _unlock_selftest(iso, work, out, summary, fail):
            print("large alphabet: not run (no Hangul font found on this machine)")
        print(f"build: {summary['edits']} edits, fonts {summary['fonts']}, {summary['seconds']} s")
        print(json.dumps({k: v for k, v in summary.items() if k != "out"}))
    finally:
        # our own pid-named folder: everything in it was written by this self-test
        shutil.rmtree(work, ignore_errors=True)
    print(f"clone deleted: {not out.exists()}; total {time.time() - t0:.1f} s")
    print("selftest OK" if ok else "selftest FAILED")
    return 0 if ok else 1


def _unlock_selftest(iso: str, work: Path, plain_out: Path, plain_summary: dict, fail) -> bool:
    """Room for large alphabets on the real disc: a language that fits leaves the
    executable alone; 300 Hangul syllables open the kanji rows by themselves; the
    output is still read as the USA build, is not taken for a retail image, and the
    second-block patch (every retail word of its four sites) applies and reads back.
    -> False when no Hangul font is installed (nothing run)."""
    import font as fontmod
    import glyphs
    import region
    from iso9660 import IsoImage
    from repack import read_entry

    def exe_of(path) -> bytes:
        im = IsoImage(str(path))
        try:
            return region.executable(im)[1]
        finally:
            im.close()
    retail_exe = exe_of(iso)
    plain_exe = exe_of(plain_out)               # the Spanish build: program strings edited, no new letters
    if plain_summary.get("unlock") != "none" or fontmod.unlock_of(plain_exe) != "none" or any(
            region.read_va(plain_exe, va, len(old)) != old for _part, va, old, _new, _what in fontmod.UNLOCK_SITES):
        fail("a language that fits changed the font code of the executable (or reported an unlock)")
    ttf = txtarget._find_font("AppleSDGothicNeo.ttc", "malgun.ttf", "NotoSansCJK-Regular.ttc")
    if not ttf:
        return False
    txt = importlib.import_module("txfam_txt")
    rows = [r for r in txt.rows(iso) if r["cat"] == txt.NATIVE_CAT["talk.msgDtl"] and not r.get("lock")
            and not r.get("hide") and "\n" not in r["src"]]
    menu = next(r for r in txt.rows(iso) if r["cat"] == "Menus" and not r.get("lock") and not r.get("hide")
                and len(r["src"]) > 12 and "$" not in r["src"] and "\n" not in r["src"])
    many = "".join(chr(c) for c in range(0xAC00, 0xAC00 + 28 * 300, 28))
    edits = {rows[0]["id"]: txt.translate(rows[0]["src"], many[:150]),
             rows[1]["id"]: txt.translate(rows[1]["src"], many[150:]),
             menu["id"]: "\ud55c\uad6d\uc5b4 \u00c9\ub9c8 caf\u00e9"}
    project = txproject.new_project("ko", txproject.retail_id(iso))
    project["target"] = {"code": "ko", "font": ttf}
    project["translations"] = {k: {"text": v, "state": "done"} for k, v in edits.items()}
    pj, ko = work / "ko.json", work / "selftest (KO).iso"
    txproject.save(str(pj), project)
    pinned = dict(project, target=dict(project["target"], unlock="none"))
    txproject.save(str(work / "ko-pinned.json"), pinned)
    try:
        build(str(work / "ko-pinned.json"), iso, str(ko), log=lambda m: None)
        fail("300 syllables with unlock pinned to none were built")
    except BuildError as e:
        if "out of font cells" not in str(e) or "room for" not in str(e) or ko.exists():
            fail(f"unlock none: the refusal does not say how many letters fit: {str(e)[:300]}")
    lines: List[str] = []
    # an original line the new gate would misread ("°É": B0 C9 would draw one kanji-row cell)
    # is written again by the build. USA Disc 1 has none, so the finder is told of one here
    menu2 = next(r for r in txt.rows(iso) if r["cat"] == "Menus" and not r.get("lock") and not r.get("hide")
                 and r["id"] != menu["id"] and len(r["src"]) > 12 and "$" not in r["src"] and "\n" not in r["src"])
    real_finder = globals()["gate_conflict_rows"]
    # (with an é in it: a line that is nothing but such pairs reads as a developer's Japanese
    # line, which the encoder and the finder both leave alone)
    globals()["gate_conflict_rows"] = lambda retail, skip=(): {menu2["id"]: "caf\u00e9 25\u00b0\u00c9l \u00b15\u00b0C"}
    try:
        summary = build(str(pj), iso, str(ko), log=lines.append)
    except BuildError as e:
        fail(f"the Korean build failed: {str(e)[:400]}")
        return True
    finally:
        globals()["gate_conflict_rows"] = real_finder
    said = next((m for m in lines if "would read differently with the kanji rows opened" in m), "")
    back = {r["id"]: r["src"] for r in txt.rows(str(ko)) if r["id"] == menu2["id"]}.get(menu2["id"], "")
    try:
        raw2 = tc.from_display(back, ctl="us")[0]
    except tc.TxEncodeError:
        raw2 = b""
    # ° in front of É became its two-byte code (A5 B1); ° in front of C is left as it is
    if not said.startswith("note: 1 original line") or raw2 != b"caf\xe9 25\xa5\xb1\xc9l \xb15\xb0C":
        fail(f"an original line the new gate would misread was not written again with its two-byte code "
             f"({said[:120]!r}, {back!r})")
    if real_finder(iso) != {}:
        fail("USA Disc 1 has an original line the new gate reads differently (it had none)")
    new_exe = exe_of(ko)
    if summary.get("unlock") != "kanji" or summary.get("glyphs", {}).get("unlock") != "kanji" \
            or not any(m.startswith("large alphabet:") for m in lines):
        fail(f"the build did not report the kanji unlock: {summary}")
    if fontmod.unlock_of(new_exe) != "kanji" or fontmod.unpatched(new_exe) != retail_exe or new_exe == retail_exe:
        fail("the output's executable is not the retail one plus exactly the kanji patch")
    changed = sum(1 for i in range(0, len(new_exe), 4) if new_exe[i:i + 4] != retail_exe[i:i + 4])
    im = IsoImage(str(ko))
    try:
        prof = region.require_executable(im, "the self-test")
        adr = fontmod.Addressing.from_iso(im)
        unlocked = region.unlock_of(im)
    except (region.UnknownBuild, fontmod.FontError) as e:
        fail(f"the unlocked output is not read as the USA build: {e}")
        prof = adr = unlocked = None
    finally:
        im.close()
    if prof is not None and (prof.name != "us" or adr.unlock != "kanji" or unlocked != "kanji"
                             or adr.glyph(b"\xb0\xa1").length != 2):
        fail("the unlocked output's addressing is not the USA one with the patched gate")
    rid, rid_out = txproject.retail_id(iso), txproject.retail_id(str(ko))
    check = txproject.image_check(str(ko), rid_out)
    if rid_out == rid or rid_out in txproject.RETAIL_IMAGES or check["state"] != "unknown":
        fail(f"the unlocked output is taken for a retail image ({check})")
    try:
        build(str(pj), str(ko), str(work / "again (KO).iso"), log=lambda m: None)
        fail("an unlocked output was accepted as the base of a build")
    except BuildError as e:
        if "different disc image" not in str(e):
            fail(f"unlocked base: {e}")
    differ = _files_differ(iso, str(ko))
    want = {f"chain0 {n}" for n in txtarget.FONT_NAMES.values()} | {"SLUS_208.92", "SLUS_211.33"}
    for rid_ in edits:
        chain, path, _key = txt.parse_id(rid_)
        want.add(f"chain{chain} {path}".lower())
    extra = [d for d in differ if d not in want and d.lower() not in want and not d.upper().startswith("XENOSAGA")]
    if extra or not any(d.upper().startswith("SLUS") for d in differ):
        fail(f"the unlocked build changed more than its rows, the two fonts and the executable: {extra[:5]}")
    back = txt.read_back(str(ko), iso, list(edits))
    if any("\u27e6B0\u27e7" not in back.get(k, "") and "\u27e6" not in back.get(k, "") for k in edits):
        fail("the Korean rows do not read back as glyph codes from the unlocked output")
    print(f"large alphabet: 300 syllables -> unlock kanji by itself ({summary['seconds']} s); the executable differs "
          f"from retail in {changed} words at the patch sites only; still the USA build to the kit's readers; "
          f"not a retail image (state {check['state']}), refused as a base")
    # the second block: all four sites against the real executable, on the plain build's clone
    bad = apply_unlock(str(plain_out), "kanji2", log=lambda m: None)
    e2 = exe_of(plain_out)
    again = apply_unlock(str(plain_out), "kanji2", log=lambda m: None)
    if bad or again or fontmod.unlock_of(e2) != "kanji2" or fontmod.unpatched(e2) != plain_exe or exe_of(plain_out) != e2:
        fail(f"apply_unlock kanji2 on a clone: {bad or again or 'state not kanji2'}")
    pk = region.read_va(e2, 0x194E30, 112)
    pa = region.read_va(retail_exe, 0x63EBD0, 112)
    if [i for i in range(112) if pk[i] != pa[i]] != [53] or pk[52:56] != bytes.fromhex("20380500"):
        fail("the second upload packet is not the retail packet at 0x63EBD0 with DBP 0x3820")
    relocated, overlaps = layout_problems(str(plain_out))
    if overlaps:
        fail(f"apply_unlock left overlapping extents: {overlaps[:2]}")
    print("large alphabet: kanji2 applies to the real executable (4 sites, every retail word matched), reads back, "
          "is idempotent; its upload packet = the game's packet at 0x63EBD0 with destination 0x3820")
    ko.unlink()
    return True


def _preflight_selftest(iso: str, work: Path, project: dict, locked: dict, crit_row: Optional[dict], fail) -> None:
    """``preflight`` on the real disc: the sample project passes; a locked row, a
    string the game reads as data, another disc's project and an empty one are
    refused as the build refuses them, per row where there is one; nothing is
    written anywhere."""
    before = sorted(p.name for p in work.iterdir())
    t = time.time()
    good = preflight(project, iso)
    if not good["ok"] or good["errors"] or good["edits"] != len(project["translations"]) or good["script"]:
        fail(f"preflight refuses the sample project: {str(good)[:400]}")
    bad = dict(project, translations=dict(project["translations"]))
    bad["translations"][locked["id"]] = {"text": "Bonjour", "state": "done"}
    if crit_row is not None:
        bad["translations"][crit_row["id"]] = {"text": "*" + crit_row["src"][1:], "state": "done"}
    pf = preflight(bad, iso)
    want = [locked["id"]] + ([crit_row["id"]] if crit_row is not None else [])
    if pf["ok"] or sorted(pf["errors"]) != sorted(want) or (
            crit_row is not None and not any("reads as data" in e for e in pf["errors"][crit_row["id"]])):
        fail(f"preflight does not name exactly the locked row and the data string: {str(pf)[:400]}")
    other = preflight(dict(project, retail_id="0" * 40), iso)
    none = preflight(dict(project, translations={}), iso)
    if other["ok"] or not any("different disc image" in n for n in other["notes"]) \
            or none["ok"] or not any("no translations" in n for n in none["notes"]):
        fail(f"preflight: another disc's project / an empty one: {other['notes']} / {none['notes']}")
    if sorted(p.name for p in work.iterdir()) != before:
        fail("preflight wrote something into the output folder")
    print(f"preflight: the sample project passes ({good['edits']} rows); a locked row and a data string are "
          f"named row by row; another disc's project and an empty one are refused; nothing written "
          f"({time.time() - t:.1f} s)")


def _udf_selftest(iso: str, work: Path, proj: Path, out: Path, fail) -> None:
    """The read-back's UDF check: the finished build agrees with its ISO9660 side,
    and the same build with ``repack.sync_udf`` switched off is refused."""
    import repack
    if repack.udf_problems(iso):
        print("udf: not checked (this base image has no consistent UDF side)")
        return
    if repack.udf_problems(str(out)):
        fail(f"the finished build's UDF side: {repack.udf_problems(str(out))[:2]}")
    broken = work / "no-udf-sync.iso"
    real = repack.sync_udf
    repack.sync_udf = lambda *a, **k: []
    try:
        build(str(proj), iso, str(broken), log=lambda m: None)
        fail("a build whose UDF side was not kept in step was accepted")
    except BuildError as e:
        if "UDF" not in str(e) or broken.exists() or Path(str(broken) + ".partial").exists():
            fail(f"UDF read-back: {str(e)[:300]}")
    finally:
        repack.sync_udf = real
    print("udf: the build's UDF side agrees with ISO9660; the same build without the UDF update is refused, "
          "nothing left")


def _auto_font_selftest(iso: str, work: Path, fail) -> None:
    """A French project that names no font builds on the real disc: its œ is
    drawn from the kit's own DejaVu Sans, the log says so, the row reads back
    with a glyph code where the œ was, and the fonts are the ones a project
    naming that font file gets."""
    from repack import read_entry
    txt = importlib.import_module("txfam_txt")
    row = next(r for r in txt.rows(iso) if r["cat"] == txt.NATIVE_CAT["talk.msgDtl"] and not r.get("lock")
               and not r.get("hide") and "\n" not in r["src"] and "\u27e6" not in r["src"])
    text = txt.translate(row["src"], "C\u0153ur na\u00eff, \u0152uvre")
    project = txproject.new_project("fr", txproject.retail_id(iso))
    project["translations"] = {row["id"]: {"text": text, "state": "done"}}
    pj, fr = work / "fr.json", work / "selftest (FR).iso"
    txproject.save(str(pj), project)
    pf = preflight(project, iso)
    quick = preflight(project, iso, glyphs=False)
    if not pf["ok"] or not pf["planned"] or not any("DejaVu Sans" in n for n in pf["notes"]) \
            or not quick["ok"] or not quick["script"] or quick["planned"]:
        fail(f"preflight of a French project with no font: {str(pf)[:300]} / {str(quick)[:200]}")
    lines: List[str] = []
    try:
        summary = build(str(pj), iso, str(fr), log=lines.append)
    except BuildError as e:
        fail(f"a French project with no font did not build: {str(e)[:400]}")
        return
    said = next((m for m in lines if m.startswith("no font is chosen")), "")
    back = txt.read_back(str(fr), iso, [row["id"]]).get(row["id"], "")
    fonts = {n: read_entry(str(fr), 0, n) for n in txtarget.FONT_NAMES.values()}
    if txtarget.BUNDLED_LABEL not in said or (summary.get("glyphs") or {}).get("font_auto") != txtarget.BUNDLED_LABEL \
            or summary["target"].get("font"):
        fail(f"the build does not say it took the kit's font: {said!r} {summary.get('glyphs')}")
    if "\u0153" in back or "\u27e6" not in back or "na\u00eff" not in back \
            or any(fonts[n] == read_entry(iso, 0, n) for n in fonts):
        fail(f"the French row does not read back with new letters (or the fonts are unchanged): {back!r}")
    # the same fonts as a project that names the kit's font file: the choice is the font, nothing else
    rows = {row["id"]: row}
    named = txtarget.resolve_target(dict(project, target={"code": "fr", "font": str(txtarget.BUNDLED_FONT)}))
    plan = txtarget.plan_glyphs(iso, named, rows, {row["id"]: text}, lambda m: None)
    if plan.fonts != fonts or plan.report.get("font_auto"):
        fail("a project naming fonts/DejaVuSans.ttf does not get the fonts of the automatic choice")
    print(f"auto font: a French project with no font built in {summary['seconds']} s; \u0153 and \u0152 drawn from "
          f"{txtarget.BUNDLED_LABEL} ({(summary.get('glyphs') or {}).get('glyphs')} new glyphs), read back as codes; "
          f"the fonts equal those of a project naming the file")
    fr.unlink()


def _preflight_mini(check, iso: str, project: dict, prog: dict, hello: dict, crit: Optional[dict]) -> None:
    """``preflight`` on the disc built in code (``self_test``)."""
    good = preflight(project, iso)
    check(good["ok"] and good["edits"] == 3 and not good["errors"],
          f"the whole-project check passes a project the build accepts ({good['notes'] or 'no notes'})")
    bad = dict(project, translations={**project["translations"],
                                      prog["id"]: {"text": "x" * (prog["lim"] + 3), "state": "done"}})
    if crit is not None:
        bad["translations"][crit["id"]] = {"text": "x" + crit["src"][1:], "state": "done"}
    pf = preflight(bad, iso)
    check(not pf["ok"] and prog["id"] in pf["errors"] and hello["id"] not in pf["errors"]
          and (crit is None or any("reads as data" in e for e in pf["errors"].get(crit["id"], []))),
          f"it names a string over its slot and a changed data string, row by row, and no other "
          f"({sorted(pf['errors'])})")
    other = preflight(dict(project, retail_id="0" * 40), iso)
    gone = preflight(project, iso + ".nope")
    check(not other["ok"] and any("different disc image" in n for n in other["notes"]) and not other["errors"]
          and not gone["ok"] and gone["notes"],
          "a project made for another disc, or a disc that is gone, is refused with the reason")


def self_test() -> int:
    """The whole editor chain on a disc built in code (``minidisc``; no game
    data): rows of both families, a project, a build, the read-back, a project
    of unchanged rows, a refused edit. ``cli.py self-test`` runs this."""
    import contextlib
    import io
    import struct
    import tempfile

    import exetext
    import minidisc
    import sb
    import sbl
    import textpack
    ok = True

    def check(cond, msg):
        nonlocal ok
        print(("ok    " if cond else "FAIL  ") + msg)
        ok &= bool(cond)

    def op(o, v=None):
        return struct.pack("<H", o) if v is None else struct.pack("<HHH", o, v & 0xFFFF, (v >> 16) & 0xFFFF)

    def call(native: int, line: int) -> bytes:          # native(text line), one argument
        return op(0x06, 0x200000 | line) + op(0x2A) + op(0x04, 1) + op(0x15, native) + op(0x19)

    boot = exetext.synthetic_boot()
    minidisc.register_test_executable(boot)
    font = minidisc.synthetic_font(384)
    code = call(1, 1) + call(0, 2) + call(1, 3) + op(0x13)
    files = {"font0.us": font, "font1.us": font,
             "cf\\sc0001.sb": sb.build_script(code, [("talk", "smsg"), ("talk", "msgDtl")]),
             "cf\\en\\sc0001.sbl": sbl.build([b"ce000_062", b"[A]Hello there.", b"You got %d items.", b"[B]Bye."]),
             "yosikawa\\MainMenu.txd": textpack.txd_build([b"Yes", b"No", b"$zoom13;Level %d"])}
    quiet = lambda m: None  # noqa: E731
    with tempfile.TemporaryDirectory() as td:
        iso = str(minidisc.build(os.path.join(td, "mini.iso"), files, elf=boot, slack={"cf\\en\\sc0001.sbl": 1}))
        txt = importlib.import_module("txfam_txt")
        exe = importlib.import_module("txfam_exe")
        with contextlib.redirect_stderr(io.StringIO()):
            trows, erows = txt.rows(iso), exe.rows(iso)
        cats = {r["cat"] for r in trows}
        check({txt.NATIVE_CAT["talk.msgDtl"], txt.NATIVE_CAT["talk.smsg"], "Menus", txt.CAT_RESOURCE} <= cats,
              f"the text family reads the mini disc: {len(trows)} rows in {sorted(cats)}")
        res = next(r for r in trows if r["src"] == "ce000_062")
        hello = next(r for r in trows if r["src"] == "[A]Hello there.")
        check(res["hide"] and not hello["hide"] and hello["ctx"] == "A",
              "a string no text native receives is hidden; a dialogue line carries its speaker")
        check(len(erows) == len(exe._state(iso).es.strings["SLUS_208.92"]) > 0,
              f"the program family lists the synthetic executable's strings ({len(erows)})")
        level = next(r for r in trows if r["src"].endswith("Level %d"))
        prog = next(r for r in erows if not r["lock"] and not r["ctx"] and (r["lim"] or 0) >= 4
                    and r["src"].isascii() and r["src"].isalnum())
        edits = {hello["id"]: "[A]Hola, mundo.\nQue tal", level["id"]: "$zoom13;Nivel %d", prog["id"]: "Hola"[:prog["lim"]]}
        project = txproject.new_project("es", txproject.retail_id(iso))
        project["translations"] = {k: {"text": v, "state": "done"} for k, v in edits.items()}
        pp = os.path.join(td, "p.json")
        txproject.save(pp, project)
        out = os.path.join(td, "out.iso")
        try:
            summary = build(pp, iso, out, log=quiet)
        except BuildError as e:
            summary = None
            check(False, f"the build went through ({str(e)[:300]})")
        if summary:
            back = {**txt.read_back(out, iso, list(edits)), **exe.read_back(out, iso, list(edits))}
            check(summary["edits"] == 3 and all(back.get(k) == v for k, v in edits.items()),
                  f"three rows of both families built and read back ({ {k: back.get(k) for k in edits} })")
            other = [r["id"] for r in trows if r["id"] not in edits
                     and txt.read_back(out, iso, [r["id"]]).get(r["id"]) != r["src"]]
            check(not other, "no other row changed")
        # a string the game reads as data (the mini executable's 'cdrom0:'): hidden, locked, and a
        # project that changes it is refused by name before anything is written
        crit = next((r for r in erows if r["lock"] == exe.LOCK_DATA), None)
        check(crit is not None and crit["hide"], f"a device name is hidden and locked ({crit and crit['src']!r})")
        if crit is not None:
            risky = txproject.new_project("es", txproject.retail_id(iso))
            risky["translations"] = {**project["translations"],
                                     crit["id"]: {"text": "x" + crit["src"][1:], "state": "done"}}
            txproject.save(pp, risky)
            refused = os.path.join(td, "refused.iso")
            try:
                build(pp, iso, refused, log=quiet)
                check(False, "a project that changes a string the game reads as data is refused")
            except BuildError as e:
                check(crit["id"] in str(e) and "reads as data" in str(e)
                      and not os.path.exists(refused) and not os.path.exists(refused + ".partial"),
                      f"a project that changes a string the game reads as data is refused by name, nothing "
                      f"written ({str(e).splitlines()[-1].strip()[:70]})")
            risky["translations"][crit["id"]] = {"text": crit["src"], "state": "done"}
            txproject.save(pp, risky)
            try:
                build(pp, iso, refused, log=quiet)
                check(True, "the same row left as it is does not stop a build")
            except BuildError as e:
                check(False, f"the same row left as it is does not stop a build ({str(e)[:200]})")
        same = txproject.new_project("es", txproject.retail_id(iso))
        same["translations"] = {r["id"]: {"text": r["src"], "state": "done"} for r in trows + erows
                                if not r["lock"] and r["src"].strip()}
        txproject.save(pp, same)
        ident = os.path.join(td, "ident.iso")
        build(pp, iso, ident, log=quiet)
        check(_same_bytes(iso, ident), "a project of rows equal to their originals builds a byte-identical image")
        bad = txproject.new_project("es", txproject.retail_id(iso))
        bad["translations"] = {prog["id"]: {"text": "x" * (prog["lim"] + 3), "state": "done"},
                               hello["id"]: {"text": "[A]Hola", "state": "done"}}
        txproject.save(pp, bad)
        try:
            build(pp, iso, os.path.join(td, "bad.iso"), log=quiet)
            check(False, "a string over its slot stops the build")
        except BuildError as e:
            check(prog["id"] in str(e) and hello["id"] not in str(e) and not os.path.exists(os.path.join(td, "bad.iso"))
                  and not os.path.exists(os.path.join(td, "bad.iso.partial")),
                  "a string over its slot stops the build with its row id, and nothing is left behind")
        # R16: an output another program holds open (Windows: PermissionError on the rename):
        # the verified image is kept as OUT.partial and the message says what to do
        txproject.save(pp, project)
        held = os.path.join(td, "held.iso")
        real_replace = globals()["_replace_output"]

        def refuse(a, b):
            raise PermissionError(13, "The process cannot access the file because it is being used by another process")
        globals()["_replace_output"] = refuse
        try:
            build(pp, iso, held, log=quiet)
            check(False, "a build onto an output that is open elsewhere stops")
        except BuildError as e:
            kept = held + ".partial"
            check(os.path.exists(kept) and not os.path.exists(held) and "another program has it open" in str(e)
                  and kept in str(e), "an output open in another program: the finished image is kept as .partial")
        finally:
            globals()["_replace_output"] = real_replace
            for f in (held, held + ".partial"):
                if os.path.exists(f):
                    os.unlink(f)
        wrong = dict(project, retail_id="0" * 40)
        txproject.save(pp, wrong)
        try:
            build(pp, iso, os.path.join(td, "w.iso"), log=quiet)
            check(False, "a project made for another disc is refused")
        except BuildError:
            check(True, "a project made for another disc is refused")
        _preflight_mini(check, iso, project, prog, hello, crit)
        txt.forget(iso)
        # OUT.lock: a live owner refuses the build, a dead one is taken over
        lk = Path(td) / "locked.iso.lock"
        lk.write_text(str(os.getpid()))
        try:
            _take_lock(Path(td) / "locked.iso")
            check(False, "a lock held by a running build refuses another")
        except BuildError:
            check(True, "a lock held by a running build refuses another")
        # frozen, sys.executable is xeno-cli: its usage error must not reach the self-test output
        dead = subprocess.Popen([sys.executable, "--help"] if getattr(sys, "frozen", False)
                                else [sys.executable, "-c", "pass"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        dead.wait()
        lk.write_text(str(dead.pid))
        try:
            got = _take_lock(Path(td) / "locked.iso")
            check(got.read_text() == str(os.getpid()), "a lock left by a process that has ended is taken over")
        except BuildError as e:
            check(False, f"a lock left by a process that has ended is taken over ({e})")
        check(_pid_alive(os.getpid()) is True and _pid_alive(dead.pid) in (False, None),
              "the lock check can tell a running process from an ended one")
    # the other editor modules' own checks that need no disc (their selftest(None))
    import txserver
    fake = txserver.FAKE
    for name, args in (("txbackup", ()), ("txcache", ()), ("txproject", (None,)), ("txcatalog", (None,)),
                       ("txcodec", (None,)), ("txtarget", (None,)), ("txserver", (None,))):
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
                rc = importlib.import_module(name).selftest(*args)
        except Exception as e:                  # a crash is a failure
            rc = 1
            buf.write(f"{type(e).__name__}: {e}")
        lines = buf.getvalue().splitlines()
        n = sum(1 for ln in lines if ln.startswith("ok"))
        check(rc == 0, f"{name}: its own {n} checks without a disc"
              + ("" if rc == 0 else ": " + "; ".join(ln for ln in lines if ln.startswith("FAIL"))[:300]))
    txserver.FAKE = fake
    print("self-test passed" if ok else "self-test FAILED")
    return 0 if ok else 1


def _same_bytes(a: str, b: str, chunk: int = 1 << 24) -> bool:
    if os.path.getsize(a) != os.path.getsize(b):
        return False
    with open(a, "rb") as fa, open(b, "rb") as fb:
        while True:
            x, y = fa.read(chunk), fb.read(chunk)
            if x != y:
                return False
            if not x:
                return True


# -- new-letter targets (txtarget) ---------------------------------------------------

TARGET_CASES = {
    # code: (phrase, font file names to look for)
    "fr": ("Cœur naïf, œuvre d'été", ("Arial.ttf", "DejaVuSans.ttf", "arial.ttf")),
    "pl": ("Zażółć gęślą jaźń", ("Arial.ttf", "DejaVuSans.ttf", "arial.ttf")),
    "ru": ("Съешь же ещё булок",
           ("Arial.ttf", "DejaVuSans.ttf", "arial.ttf")),
    "chr": ("ᏣᎳᎩ ᎦᏬᏂᎯᏍᏗ", ("PlantagenetCherokee.ttf", "Galvji.ttc", "gadugi.ttf")),
    "ar": ("مرحبا بالعالم",
           ("GeezaPro.ttc", "Arial.ttf", "DejaVuSans.ttf", "arial.ttf")),
    "hi": ("नमस्ते दुनिया",
           ("Kohinoor.ttc", "DevanagariMT.ttc", "Nirmala.ttf")),
}


def selftest_targets(iso: str, scratch: Optional[str] = None, render: Optional[str] = None,
                     cases: Optional[List[str]] = None) -> int:
    """Build a clone per language that needs new letters: the translations of a
    few rows of every kind, encoded by lang-scan / lang-encode, written and read
    back; the two font files patched; every other row of the image unchanged.
    With ``render`` a PNG of each edited row drawn from the BUILT image's font."""
    import tempfile
    ok = True

    def fail(msg):
        nonlocal ok
        ok = False
        print("FAIL:", msg)

    work = Path(scratch or tempfile.gettempdir()) / f"txbuild-targets-{os.getpid()}"
    work.mkdir(parents=True, exist_ok=True)
    txt = importlib.import_module("txfam_txt")
    exe = importlib.import_module("txfam_exe")
    all_rows = {r["id"]: r for r in txt.rows(iso) + exe.rows(iso)}
    pick: List[dict] = []
    for want in (txt.NATIVE_CAT["talk.msgDtl"], txt.NATIVE_CAT["cfe.setMes"], "Menus", "Choices",
                 txt.CAT_BATTLE, txt.CAT_SUB, exe.CAT):
        got = [r for r in all_rows.values() if r["cat"] == want and not r["hide"] and not r["lock"]
               and not r["ctx"].startswith("the game writes") and len(tc.strip_tokens(r["src"])) >= 8
               and "\u27e600\u27e7" not in r["src"]][:2]      # lang-encode refuses a 00 parameter in a changed string
        pick += got
    print(f"{len(pick)} rows to translate: " + ", ".join(sorted({r['cat'] for r in pick})))
    for code in (cases or list(TARGET_CASES)):
        phrase, names = TARGET_CASES[code]
        ttf = txtarget._find_font(*names)
        if not ttf:
            print(f"{code}: none of {names} is installed here; skipped")
            continue
        out = work / f"targets ({code}).iso"
        proj = work / f"targets ({code}).json"
        try:
            project = txproject.new_project(code, txproject.retail_id(iso))
            project["target"] = {"code": code, "font": ttf}
            edits = {}
            for r in pick:
                room = r["lim"] if r["lim"] is not None else (len(r["src"]) if r["cat"] == txt.CAT_BATTLE else None)
                body = phrase if room is None else phrase[:max(2, room // 3)]
                edits[r["id"]] = txt.translate(r["src"], body)
            project["translations"] = {k: {"text": v, "state": "done"} for k, v in edits.items()}
            txproject.save(str(proj), project)
            lines: List[str] = []
            try:
                summary = build(str(proj), iso, str(out), log=lines.append, overwrite=True)
            except BuildError as e:
                fail(f"{code}: build refused: {str(e)[:400]}")
                continue
            from repack import read_entry
            fonts_changed = all(read_entry(str(out), 0, n) != read_entry(iso, 0, n)
                                for n in txtarget.FONT_NAMES.values())
            if not fonts_changed:
                fail(f"{code}: the font files were not patched")
            # every row the project does not name reads as on the retail image
            back_t = txt.read_back(str(out), iso, [r["id"] for r in txt.rows(iso)])
            back_e = exe.read_back(str(out), iso, [r["id"] for r in exe.rows(iso)])
            twins = {t for k in edits for t in exe._state(iso).twin.get(k, [])}
            other = [k for k, v in {**back_t, **back_e}.items()
                     if k not in edits and k not in twins and v != all_rows[k]["src"]]
            if other:
                fail(f"{code}: {len(other)} rows outside the project changed: {other[:4]}")
            enc_rows = sum(1 for k in edits if "⟦" in {**back_t, **back_e}.get(k, ""))
            print(f"{code}: built in {summary['seconds']} s: {summary['edits']} rows, "
                  f"{summary.get('glyphs', {}).get('glyphs')} new glyphs, {enc_rows} rows hold glyph codes, "
                  f"fonts patched: {fonts_changed}, other rows changed: {len(other)}")
            if render:
                rdir = Path(render)
                rdir.mkdir(parents=True, exist_ok=True)
                # the built image's font files with the retail executable's addressing (the kit
                # reads the font tables from the retail executable only)
                import font as fontmod
                retail_fonts = tc.load_fonts(iso)
                built = {face: retail_fonts[face].with_font(fontmod.Font.from_bytes(read_entry(str(out), 0, name)))
                         for face, name in txtarget.FONT_NAMES.items()}
                back = {**back_t, **back_e}
                for n, r in enumerate(pick):
                    data = tc.from_display(back[r["id"]], tc.FIELD, r["ctl"])[0]
                    first = data.split(b"\n" if r["ctl"] == "exe" else b"\\n")[0]
                    (rdir / f"{code}-{n:02d}.png").write_bytes(built[_face(r)].render(first, 3))
        finally:
            for p in (out, Path(str(out) + ".partial"), proj):
                if p.exists():
                    p.unlink()
    shutil.rmtree(work, ignore_errors=True)      # our own pid-named folder
    print("selftest-targets OK" if ok else "selftest-targets FAILED")
    return 0 if ok else 1


def selftest_all(iso: str, scratch: Optional[str] = None) -> int:
    """Every editor check against a real USA disc (``cli.py tx-selftest``, so it
    runs from the app bundle too): each module's own disc self-test, then the
    builds on copies in ``scratch`` (read back, then deleted). One line per step;
    a failed step prints what it said."""
    import contextlib
    import io
    import traceback

    import txbackup
    import txcache
    import txcatalog
    import txeditor_page
    import txscreens
    import txserver
    if not Path(iso).expanduser().is_file():
        print(f"error: no disc image at {iso}", file=sys.stderr)
        return 1
    iso = str(Path(iso).expanduser())
    if tc.build_of(iso) != "us":
        print("error: tx-selftest runs on a USA disc of Episode II (Disc 1 or Disc 2): the builds it tests "
              "write program strings and new letters, which only the USA discs take", file=sys.stderr)
        return 1
    txt, exe = importlib.import_module("txfam_txt"), importlib.import_module("txfam_exe")
    steps = [
        ("backups (txbackup)", txbackup.selftest),
        ("the cache: where it is, how much it keeps, what it deletes (txcache)", txcache.selftest),
        ("project files and the whole-image check (txproject)", lambda: txproject.selftest(iso)),
        ("the codec against the disc's fonts (txcodec)", lambda: tc.selftest(iso)),
        ("the text files: read, rebuilt, written on a copy (txfam_txt)", lambda: txt.selftest(iso, scratch)),
        ("the program strings: read, written on a copy (txfam_exe)", lambda: exe.selftest(iso, scratch)),
        ("the catalog (txcatalog)", lambda: txcatalog.selftest(iso)),
        ("the start-of-game screens (txscreens)", lambda: txscreens.selftest(iso)),
        ("languages, letters, new-letter previews (txtarget)", lambda: txtarget.selftest(iso)),
        ("every server route on a socket (txserver)", lambda: txserver.selftest(iso)),
        ("the page's script and rules (txeditor_page)", txeditor_page.selftest),
        ("builds on copies: refusals, the whole-project check, a build read back, unchanged rows, the UDF side, "
         "French with the kit's font, a large alphabet (txbuild)", lambda: selftest(iso, scratch)),
    ]
    fake, bad = txserver.FAKE, 0
    for name, fn in steps:
        t = time.time()
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                rc = fn() or 0
        except Exception as exc:                                       # noqa: BLE001 - a crash is a failed step
            buf.write(traceback.format_exc() + f"raised {type(exc).__name__}: {exc}\n")
            rc = 1
        lines = buf.getvalue().splitlines()
        n_ok = sum(1 for ln in lines if ln.startswith("ok"))
        print(f"{'ok   ' if not rc else 'FAIL '}{name} ({f'{n_ok} checks, ' if n_ok else ''}"
              f"{time.time() - t:.1f} s)", flush=True)
        if rc:
            bad += 1
            for ln in lines:
                if not ln.startswith("ok"):
                    print("     | " + ln)
    txserver.FAKE = fake
    print("tx-selftest", "passed" if not bad else f"FAILED ({bad} step(s))")
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="build a translated ISO from a project")
    b.add_argument("--project", required=True)
    b.add_argument("--retail", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--overwrite", action="store_true")
    s = sub.add_parser("selftest")
    s.add_argument("--iso", required=True)
    s.add_argument("--scratch")
    st = sub.add_parser("selftest-targets", help="build clones for languages that need new letters; "
                        "render every edited row from the built image's font")
    st.add_argument("--iso", required=True)
    st.add_argument("--scratch")
    st.add_argument("--render")
    st.add_argument("--cases", help="comma list of " + ",".join(TARGET_CASES) + " (default all)")
    u = sub.add_parser("unlock", help="room for large alphabets by hand: copy an image and write the executable "
                       "patch that lang-scan --unlock allocated for (a project build does this by itself)")
    u.add_argument("--iso", required=True, help="the image to copy (fonts and text already imported)")
    u.add_argument("--out", required=True, help="the copy to write")
    u.add_argument("--mode", required=True, choices=("kanji", "kanji2"))
    u.add_argument("--overwrite", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "unlock":
        return unlock_copy(a.iso, a.out, a.mode, a.overwrite)
    if a.cmd == "selftest":
        return selftest(a.iso, a.scratch)
    if a.cmd == "selftest-targets":
        return selftest_targets(a.iso, a.scratch, a.render,
                                a.cases.split(",") if a.cases else None)
    try:
        build(a.project, a.retail, a.out, overwrite=a.overwrite)
    except (BuildError, tc.TxBuildError, txproject.ProjectError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
