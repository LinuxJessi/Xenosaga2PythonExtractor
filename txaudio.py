"""txaudio.py — the voices and movies of the other release, in a copy of a disc.

The game's speech lives in files of its own: the cutscene and battle voice
streams (``sound\\adx\\...\\*.adx``) and the movies (``movie\\*.sfd``, video with
its sound track). The USA and the Japanese release name them alike; only their
contents differ. So the audio of a build is a choice of its own: this module
copies a disc and puts the other release's voice and movie files into the copy.

* **Undub:** the USA disc (or a translation built from it) as the base, the
  Japanese disc as the donor: English text or your translation, Japanese voices.
* **The other way round** works the same: a build made on the Japanese disc with
  the USA disc's English voices.

The text of the base is not touched: subtitles, menus and dialogue stay what the
base (or your translation) says. Music and sound effects are the same files on
both releases and are left alone; only files whose bytes differ are replaced.

    python3 cli.py tx-audio --base BASE.iso --from OTHER-RELEASE.iso --out OUT.iso
    python3 txaudio.py plan --base BASE.iso --from OTHER.iso        # what would change, nothing written

``BASE`` may be an untouched disc or a disc the translation editor built. Both
must be the same disc number (Disc 1 with Disc 1). Neither is written: the work
is done on a copy, every replaced file is read back and compared with the
donor's, and only then does the copy take the name ``OUT``.

A file that is larger than the place of the one it replaces is moved to the end
of the image, as the text build does with a script that grew. The image is then
larger than the original; an emulator does not mind.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import repack                      # noqa: E402
from iso9660 import IsoImage       # noqa: E402

KINDS = {"voices": (".adx",), "movies": (".sfd",)}
DISC_NUMBER = {"SLUS_208.92": 1, "SLUS_211.33": 2, "SLPS_253.68": 1, "SLPS_253.69": 2}
RELEASE = {"SLUS_208.92": "USA", "SLUS_211.33": "USA", "SLPS_253.68": "Japan", "SLPS_253.69": "Japan"}
BATCH = 192 << 20                  # bytes of new files held in memory at a time


class AudioError(ValueError):
    pass


def _serial(iso: IsoImage) -> str:
    return (iso.boot_elf_name() or "").upper()


def _table(iso: IsoImage, exts: Tuple[str, ...]) -> Dict[Tuple[int, str], tuple]:
    """{(chain, lower-case path): (writer, entry)} of the audio and movie files of an image."""
    out = {}
    for chain in (0, 1, 2):
        try:
            writer, entries, _ = repack._load_chain(iso.mm, iso, chain)
        except Exception:                   # this disc has no such chain
            continue
        for e in entries:
            if e.path.lower().endswith(exts) and not e.compressed:
                out[(chain, e.path.lower())] = (writer, e)
    return out


def _sha1(writer, entry) -> str:
    h = hashlib.sha1()
    off, left = entry.byte_offset, entry.size
    while left > 0:
        n = min(left, 8 << 20)
        h.update(writer.read(off, n))
        off += n
        left -= n
    return h.hexdigest()


def _exts(kinds) -> Tuple[str, ...]:
    out: Tuple[str, ...] = ()
    for k in kinds:
        if k not in KINDS:
            raise AudioError(f"unknown kind {k!r}: one of {', '.join(KINDS)}")
        out += KINDS[k]
    return out


def plan(base_iso: str, donor_iso: str, kinds=("voices", "movies"),
         log: Callable[[str], None] = lambda m: None) -> dict:
    """What a swap would do; nothing is written.
    -> {"base": "USA Disc 1", "donor": "Japan Disc 1", "swap": [(chain, path, base size, donor size, donor sha1)],
        "same": n, "base_only": [paths], "donor_only": [paths], "bytes": donor bytes to bring over}"""
    exts = _exts(kinds)
    b, d = IsoImage(base_iso), IsoImage(donor_iso)
    try:
        sb, sd = _serial(b), _serial(d)
        for s, p in ((sb, base_iso), (sd, donor_iso)):
            if s not in DISC_NUMBER:
                raise AudioError(f"{Path(p).name} is not a disc of Xenosaga Episode II the kit knows "
                                 f"(boot file {s or 'none'})")
        if DISC_NUMBER[sb] != DISC_NUMBER[sd]:
            raise AudioError(f"{Path(base_iso).name} is Disc {DISC_NUMBER[sb]} and {Path(donor_iso).name} is "
                             f"Disc {DISC_NUMBER[sd]}: the voices of a disc come from the same disc number "
                             f"of the other release")
        if RELEASE[sb] == RELEASE[sd]:
            raise AudioError(f"both images are the {RELEASE[sb]} release: the other release's disc is needed "
                             f"for its voices and movies")
        tb, td = _table(b, exts), _table(d, exts)
        swap, same = [], 0
        log(f"comparing {len(tb)} voice and movie files of the two discs")
        for key in sorted(tb):
            if key not in td:
                continue
            (wb, eb), (wd, ed) = tb[key], td[key]
            hd = _sha1(wd, ed)
            if eb.size == ed.size and _sha1(wb, eb) == hd:
                same += 1
            else:
                swap.append((key[0], eb.path, eb.size, ed.size, hd))
        return {"base": f"{RELEASE[sb]} Disc {DISC_NUMBER[sb]}", "donor": f"{RELEASE[sd]} Disc {DISC_NUMBER[sd]}",
                "swap": swap, "same": same,
                "base_only": sorted(p for (c, p) in tb if (c, p) not in td),
                "donor_only": sorted(p for (c, p) in td if (c, p) not in tb),
                "bytes": sum(s[3] for s in swap)}
    finally:
        b.close()
        d.close()


def summary(pl: dict) -> List[str]:
    n_v = sum(1 for s in pl["swap"] if s[1].lower().endswith(".adx"))
    n_m = sum(1 for s in pl["swap"] if s[1].lower().endswith(".sfd"))
    out = [f"{pl['base']} gets the voices and movies of {pl['donor']}: {n_v} voice file(s) and {n_m} movie(s), "
           f"{pl['bytes'] / 1e6:,.0f} MB; {pl['same']} file(s) are the same on both discs (music, effects) "
           f"and stay"]
    if pl["base_only"]:
        out.append(f"{len(pl['base_only'])} file(s) exist on {pl['base']} only and keep its voice: "
                   + ", ".join(Path(p.replace(chr(92), '/')).name for p in pl["base_only"][:6]))
    return out


def swap(base_iso: str, donor_iso: str, out_iso: str, kinds=("voices", "movies"), overwrite: bool = False,
         log: Callable[[str], None] = print) -> dict:
    """A copy of ``base_iso`` at ``out_iso`` with the donor's voice and movie files.
    -> the plan plus {"out", "moved": files that went to the end of the image, "seconds"}"""
    import txbuild
    t0 = time.time()
    base, donor, out = Path(base_iso).expanduser(), Path(donor_iso).expanduser(), Path(out_iso).expanduser()
    for p, what in ((base, "base"), (donor, "donor")):
        if not p.is_file():
            raise AudioError(f"no {what} image at {p}")
    partial = out.with_name(out.name + ".partial")
    for p in (base, donor):
        if txbuild._same_file(out, p) or txbuild._same_file(partial, p):
            raise AudioError("the output is one of the two source images; give it another name "
                             "(neither source is ever written)")
    if out.suffix.lower() != ".iso":
        raise AudioError(f"the output should end in .iso: {out}")
    if out.exists() and not overwrite:
        raise AudioError(f"{out} already exists; pass --overwrite to replace it")
    if out.exists():
        why = txbuild.original_at(out)
        if why:
            raise AudioError(why)
    if not out.parent.is_dir():
        raise AudioError(f"no such folder: {out.parent}")
    pl = plan(str(base), str(donor), kinds, log)
    for line in summary(pl):
        log(line)
    if not pl["swap"]:
        raise AudioError("the two discs' voice and movie files are already the same; nothing to do")
    lock = txbuild._take_lock(out)
    moved: List[str] = []
    try:
        how = txbuild.clone(base, partial, log)
        log(f"{how} of {base.name} -> {partial.name}")
        if txbuild._same_file(partial, base) or txbuild._same_file(partial, donor):
            raise AudioError("the working copy is one of the source images; refusing to patch it")
        d = IsoImage(str(donor))
        try:
            td = _table(d, _exts(kinds))
            batch: Dict[Tuple[int, str], bytes] = {}
            held = 0
            done = 0

            def flush():
                nonlocal batch, held, done
                if not batch:
                    return
                for rep in repack.patch_iso(str(partial), batch, verbose=False, grow=True):
                    if rep.relocated_lba is not None:
                        moved.append(rep.path)
                done += len(batch)
                log(f"  {done} of {len(pl['swap'])} files written")
                batch, held = {}, 0
            for chain, path, _bs, ds, _h in pl["swap"]:
                wd, ed = td[(chain, path.lower())]
                if held and held + ds > BATCH:
                    flush()
                batch[(chain, path)] = wd.read(ed.byte_offset, ed.size)
                held += ds
            flush()
        finally:
            d.close()
        # every replaced file reads back as the donor's; the image's two file systems agree
        o = IsoImage(str(partial))
        try:
            to = _table(o, _exts(kinds))
            bad = [p for c, p, _bs, _ds, h in pl["swap"]
                   if (c, p.lower()) not in to or _sha1(*to[(c, p.lower())]) != h]
        finally:
            o.close()
        if bad:
            raise AudioError(f"{len(bad)} file(s) did not read back as the donor's (first: {bad[0]}); "
                             f"nothing was published")
        problems = repack.udf_problems(str(partial))
        if problems:
            raise AudioError("the copy's UDF side does not agree with its ISO9660 files: " + "; ".join(problems[:3]))
        txbuild._replace_output(partial, out)
    except BaseException:
        try:
            if partial.exists():
                partial.unlink()
        except OSError:
            pass
        raise
    finally:
        try:
            lock.unlink()
        except OSError:
            pass
    if moved:
        log(f"{len(moved)} file(s) are larger than the place of the ones they replace and were moved to the end "
            f"of the image (first: {moved[0]})")
    log(f"done: {out} ({len(pl['swap'])} files from {pl['donor']}, {time.time() - t0:.0f} s). "
        f"Not checked in the game: boot it before sharing a patch")
    return dict(pl, out=str(out), moved=moved, seconds=time.time() - t0)


def selftest(base: Optional[str] = None, donor: Optional[str] = None, scratch: Optional[str] = None) -> int:
    import tempfile
    ok = True

    def check(cond, msg):
        nonlocal ok
        print(("ok   " if cond else "FAIL ") + msg, flush=True)
        ok = ok and bool(cond)

    check(_exts(("voices", "movies")) == (".adx", ".sfd") and DISC_NUMBER["SLUS_211.33"] == 2
          and RELEASE["SLPS_253.68"] == "Japan", "voices are .adx, movies are .sfd; the four discs are known")
    try:
        _exts(("music",))
        check(False, "an unknown kind is refused")
    except AudioError:
        check(True, "an unknown kind is refused")
    if base and donor:
        pl = plan(base, donor)
        check(pl["base"] != pl["donor"] and len(pl["swap"]) > 300 and pl["same"] > 200
              and all(s[1].lower().endswith((".adx", ".sfd")) for s in pl["swap"]),
              f"{pl['base']} <- {pl['donor']}: {len(pl['swap'])} files differ, {pl['same']} are the same "
              f"({pl['bytes'] / 1e6:,.0f} MB to bring over)")
        try:
            plan(base, base)
            check(False, "the same release twice is refused")
        except AudioError as e:
            check("other release" in str(e), "the same release twice is refused")
        work = Path(scratch or tempfile.gettempdir()) / f"txaudio-selftest-{os.getpid()}"
        work.mkdir(parents=True, exist_ok=True)
        out = work / "voices-only.iso"
        try:
            try:
                swap(base, donor, base, log=lambda m: None)
                check(False, "the base as the output is refused")
            except AudioError:
                check(True, "the base as the output is refused")
            res = swap(base, donor, str(out), kinds=("voices",), log=lambda m: None)
            b2 = plan(str(out), donor, kinds=("voices",))
            b3 = plan(str(out), donor, kinds=("movies",))
            check(out.exists() and not b2["swap"] and len(b3["swap"]) == len(plan(base, donor, kinds=("movies",))["swap"]),
                  f"voices only: every voice file of the copy is now the donor's ({len(res['swap'])} replaced, "
                  f"{len(res['moved'])} moved to the end), the movies are still the base's")
            import txproject
            check(txproject.retail_id(str(out)) != "" and not repack.udf_problems(str(out)),
                  "the copy still reads as a disc and its two file systems agree")
        finally:
            for p in (out, out.with_name(out.name + ".partial")):
                if p.exists():
                    p.unlink()
            try:
                work.rmdir()
            except OSError:
                pass
    print("selftest", "passed" if ok else "FAILED")
    return 0 if ok else 1


def run(base: str, donor: str, out: str, only: Optional[str] = None, overwrite: bool = False) -> int:
    try:
        swap(base, donor, out, kinds=((only,) if only else ("voices", "movies")), overwrite=overwrite)
    except (AudioError, repack.RepackError, OSError) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    except Exception as e:                      # BuildError (a lock held, no room for a copy)
        print(f"refused: {e}", file=sys.stderr)
        return 1
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "swap"):
        p = sub.add_parser(name)
        p.add_argument("--base", required=True)
        p.add_argument("--from", dest="donor", required=True)
        p.add_argument("--only", choices=sorted(KINDS))
        if name == "swap":
            p.add_argument("--out", required=True)
            p.add_argument("--overwrite", action="store_true")
    t = sub.add_parser("selftest")
    t.add_argument("--base")
    t.add_argument("--from", dest="donor")
    t.add_argument("--scratch")
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        return selftest(a.base, a.donor, a.scratch)
    if a.cmd == "plan":
        try:
            for line in summary(plan(a.base, a.donor, (a.only,) if a.only else ("voices", "movies"), print)):
                print(line)
        except AudioError as e:
            print(f"refused: {e}", file=sys.stderr)
            return 1
        return 0
    return run(a.base, a.donor, a.out, a.only, a.overwrite)


if __name__ == "__main__":
    raise SystemExit(main())
