#!/usr/bin/env python3
"""cli.py — Xenosaga Episode II (USA) disc extractor.

Pure Python: the standard library plus numpy (music), fontTools and uharfbuzz
(new alphabets), all in requirements.txt; ffmpeg optional, for movies. Same shape
as the Episode I kit: a reading stack (iso9660 -> chains -> toc -> arx), a
``browse`` step that converts, and a write path (``repack.py``).

Usage:
    python cli.py list    --iso DISC.iso [--chain 0|1|2]
    python cli.py dump    --iso DISC1.iso [--iso DISC2.iso] --out OUT
                          [--chain N] [--glob 'model\\char\\pc\\*'] [--raw] [--code]
    python cli.py verify  --out OUT
    python cli.py browse  --out OUT [--kinds textures,models,xtx,fonts,text,scripts,audio,music,images,movies,small]
    python cli.py sb      --iso DISC.iso --path 'cf\\sc1010.sb'      (disassemble one script)
    python cli.py text-export --iso DISC.iso --out TEXTDIR
    python cli.py dialogue --iso DISC1.iso [--iso DISC2.iso] --out DIR [--voice]
    python cli.py text-import --iso DISC.iso --text TEXTDIR --out MODDED.iso [--grow] [--rebase]
    python cli.py exe-export --iso DISC.iso --out EXEDIR
    python cli.py exe-import --iso DISC.iso --text EXEDIR --out MODDED.iso [--retail RETAIL.iso]   (run last)
    python cli.py text-coverage --iso DISC1.iso [--iso DISC2.iso] [--verify] [--tsv OUT.tsv] [--tex-words]
    python cli.py font-extract --iso DISC.iso --out FONTDIR
    python cli.py font-rebuild --ref FONTDIR/font0.us --sheets FONTDIR --out new.us [--metrics CSV]
    python cli.py statsheet-export --iso DISC.iso --out HUDDIR          (the battle HUD sheet, stat.xtx)
    python cli.py statsheet-import --iso DISC.iso --png HUDDIR/stat.png --out HUDOUT
    python cli.py patch   --iso DISC.iso --out MODDED.iso --set 'chain0:cf\\en\\sc1010.sbl=new.sbl'
    python cli.py lang-scan   --iso DISC.iso --text TR --font F.ttf --script Arab --rtl --out FONTS
    python cli.py lang-encode --text TR --glyphset FONTS/glyphset.json --out TR-ENC [--width-kind bank=360]
    python cli.py lang-preview --glyphset FONTS/glyphset.json --text "..." --out line.png
    python cli.py recolor --iso DISC.iso --out PINK.iso [--preset kosmos-hair] [--hue 0.92]
    python cli.py model   --iso DISC.iso --path 'model\\char\\pc\\shion00.pxy' --out shion00.glb
                          [--motion 'motion\\shion00.xap#0,1'] [--slots 0,1] [--face] [--no-motion]
    python cli.py texture-import --iso DISC.iso --tree EDITED_BROWSE --out MODDED.iso [--dry-run]
                          [--palette auto|keep|joint] [--sweep pixels|name|none] [--grow]
    python cli.py texture-import --iso DISC.iso --verify-roundtrip
    python cli.py tx-catalog --iso DISC.iso --out CATALOG.json           (the translation editor's rows)
    python cli.py tx-build --project P.json --retail DISC.iso --out TRANSLATED.iso [--overwrite]
    python cli.py tx-selftest --iso DISC1.iso [--scratch DIR]            (the editor against your own disc)
    python cli.py tx-cache [--clear]                                     (where the editor's cache is; delete it)
    python cli.py tx-play play --iso DISC.iso --built OUT.iso [--row ID]  (see a translated line in PCSX2 at a checkpoint; playtest.py)
    python cli.py self-test

``dump`` writes OUT/dump/chain0|chain1|chain2/<in-game path>. ARX-compressed
objects are written decompressed (``--raw`` keeps them as stored); the
manifest records the stored size and sha1, so ``verify`` can recompress and
prove the round trip. Chain 0 is identical on both discs and is taken once.
"""
from __future__ import annotations

import argparse
import csv
import fnmatch
import hashlib
import os
import signal
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if hasattr(signal, "SIGPIPE"):
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)

from chains import CHAINS, ChainReader, available_chains, disc_number  # noqa: E402
from iso9660 import BOOT_RE, IsoImage                                    # noqa: E402
from sniff import sniff                                                  # noqa: E402
from toc import parse_toc                                                # noqa: E402
import region                                                            # noqa: E402

MANIFEST_FIELDS = ["area", "path", "sector", "size", "compressed", "usize", "sha1",
                   "kind", "disc", "bigfile", "bigfile_offset"]


def _entries(iso: IsoImage, chain: int):
    reader = ChainReader(iso, chain)
    return reader, parse_toc(bytes(reader.toc_bytes()), CHAINS[chain][0])


def _sources(isos):
    """chain -> IsoImage, taking each chain from the first image that has it."""
    have = {}
    images = [IsoImage(path) for path in isos]
    region.warn_mixed(images)            # Japan Disc 1 + USA Disc 2, say
    for iso in images:
        for c in available_chains(iso):
            have.setdefault(c, iso)
    return have


BUILD_NAMES = {"us": "USA retail", "jp": "Japan retail", "demo": "Episode II demo (Xenosaga Freaks)",
               "unknown": "unknown build"}


def cmd_region(args) -> int:
    """Which build each image is, read from the image: the boot executable's
    serial, the game executable's sha256 against the profile's, where its text
    lives, and how many objects each data chain holds. Reads only."""
    import hashlib

    images = [IsoImage(path) for path in args.iso]
    rc = 0
    for path, iso in zip(args.iso, images):
        prof = region.region_of(iso)
        serial = iso.boot_elf_name() or "(no boot executable)"
        print(f"image    {path}")
        print(f"serial   {serial}")
        print(f"build    {prof.name}  {BUILD_NAMES.get(prof.name, prof.name)}")
        if prof.name == "unknown":
            print("         list, dump and browse read it; every writer refuses it "
                  f"(known: {', '.join(sorted(region.PROFILES))})")
            rc = 1
        else:
            try:
                name, data = region.executable(iso)
                got = hashlib.sha256(data).hexdigest()
                same = got == prof.exe_sha256
                print(f"exe      {name}  sha256 {got}")
                print("         " + ("the executable the kit's addresses were read from" if same else
                                     "NOT the executable the kit's addresses were read from: "
                                     "the writers and the font tools refuse it"))
                rc |= 0 if same else 1
            except region.ElfError as e:
                print(f"exe      {e}")
                rc = 1
            text = {"sbl": f"string banks (.sbl) in the {prof.lang_dir}\\ folders",
                    "inline": "inline in the scripts (.sb), EUC-JP"}.get(prof.text, prof.text)
            print(f"text     {text}")
            print(f"fonts    {', '.join(prof.fonts)}")
            print(f"battle   {prof.batdat}")
        for chain in available_chains(iso):
            _, entries = _entries(iso, chain)
            packed = sum(1 for e in entries if e.compressed)
            print(f"chain {chain}  {len(entries):,} objects" + (f", {packed} ARX-compressed" if packed else ""))
        print()
    if region.warn_mixed(images):
        rc = 1
    return rc


def cmd_list(args) -> int:
    for chain, iso in sorted(_sources(args.iso).items()):
        if args.chain is not None and chain != args.chain:
            continue
        _, entries = _entries(iso, chain)
        for e in entries:
            flag = "C" if e.compressed else " "
            print(f"chain{chain} {flag} {e.sector:>9} {e.size:>11} {e.path}")
    return 0


# browse renders the music with these two (the driver's tables, libsd's reverb
# presets), so dump always copies them; --code copies the rest of the code
MUSIC_IOP = {"IOP\\KORGIVAG.IRX", "IOP\\LIBSD.IRX"}


def cmd_dump(args) -> int:
    import arx

    out = Path(args.out)
    rows = []
    for chain, iso in sorted(_sources(args.iso).items()):
        if args.chain is not None and chain != args.chain:
            continue
        reader, entries = _entries(iso, chain)
        if args.glob:
            entries = [e for e in entries if fnmatch.fnmatch(e.path.lower(), args.glob.lower())]
        print(f"chain {chain} (disc {disc_number(iso)}): {len(entries)} entries", file=sys.stderr)
        for i, e in enumerate(entries):
            dest = out / "dump" / f"chain{chain}" / Path(*e.path.split("\\"))
            dest.parent.mkdir(parents=True, exist_ok=True)
            h = hashlib.sha1()
            if e.compressed:
                raw = reader.read(e.byte_offset, e.size)
                h.update(raw)
                payload = raw if args.raw else arx.decompress(raw)
                dest.write_bytes(payload)
                head = payload[:16]
            else:
                head = b""
                with open(dest, "wb") as fh:
                    for block in reader.read_iter(e.byte_offset, e.size):
                        if not head:
                            head = bytes(block[:16])
                        h.update(block)
                        fh.write(block)
            try:
                bigfile, local = reader.locate(e.byte_offset)
            except ValueError:                   # relocated past the chain by a --grow write
                bigfile, local = "(relocated)", reader.toc_lba * 2048 + e.byte_offset
            rows.append({
                "area": f"chain{chain}", "path": e.path, "sector": e.sector, "size": e.size,
                "compressed": int(e.compressed), "usize": e.usize or "", "sha1": h.hexdigest(),
                "kind": sniff(head, e.path), "disc": disc_number(iso),
                "bigfile": bigfile, "bigfile_offset": local,
            })
            if (i + 1) % 1000 == 0:
                print(f"  {i + 1}/{len(entries)}", file=sys.stderr)
    seen = set()
    for path in args.iso:
        iso = IsoImage(path)
        cdir = out / "browse" / "code"
        for name, f in iso.files.items():
            code = args.code and (name.endswith((".OVL", ".IRX", ".IMG")) or BOOT_RE.match(name))
            if f.is_dir or name in seen or not (code or name in MUSIC_IOP):
                continue
            seen.add(name)
            data = bytes(iso.read_file(name))
            dest = cdir / name.replace("\\", "/")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            rows.append({"area": "code", "path": name, "sector": f.lba, "size": f.size,
                         "compressed": 0, "usize": "", "sha1": hashlib.sha1(data).hexdigest(),
                         "kind": sniff(data[:16], name), "disc": disc_number(iso),
                         "bigfile": "(iso fs)", "bigfile_offset": f.lba * 2048})
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=MANIFEST_FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} rows to {out / 'manifest.csv'}", file=sys.stderr)
    return 0


def cmd_verify(args) -> int:
    """Re-hash the dump against the manifest. Decompressed ARX objects are
    recompressed with the kit's clone of Monolith's packer: a byte-identical
    result proves both directions of the codec on that object."""
    import arx

    out = Path(args.out)
    bad = checked = rearx = 0
    with open(out / "manifest.csv", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row["area"] == "code":
                p = out / "browse" / "code" / Path(*row["path"].split("\\"))
            else:
                p = out / "dump" / row["area"] / Path(*row["path"].split("\\"))
            if not p.exists():
                print(f"MISSING {p}")
                bad += 1
                continue
            data = p.read_bytes()
            if int(row["compressed"]) and not data.startswith(b"ARX\x00"):
                data = arx.compress(data)
                rearx += 1
            checked += 1
            if len(data) != int(row["size"]) or hashlib.sha1(data).hexdigest() != row["sha1"]:
                print(f"MISMATCH {p}")
                bad += 1
    print(f"verified {checked} objects ({rearx} recompressed from their decompressed dump), {bad} problems")
    return 1 if bad else 0


def cmd_browse(args) -> int:
    from browse import ALL_KINDS, build_browse

    kinds = [k.strip() for k in (args.kinds or ",".join(ALL_KINDS)).split(",") if k.strip()]
    unknown = [k for k in kinds if k not in ALL_KINDS]
    if unknown:
        print(f"unknown kind(s): {', '.join(unknown)} (choose from {', '.join(ALL_KINDS)})",
              file=sys.stderr)
        return 2
    return build_browse(Path(args.out), kinds, limit=args.limit, movie_audio=args.movie_audio)


def _motion_sources(byp_all, chain, stem, x, args):
    """(sources for xap.add_to_glb, notes) for `model`: the --motion files (DISCPATH or
    DISCPATH#0,1 for chosen slots), else every same-stem .xap on the disc; --face adds the
    face clips of motion\\face_all.fap whose run-D count equals the skeleton's. Clips whose
    run counts differ from the skeleton's are flagged by xap.add_to_glb (left out with
    --matched-only)."""
    import arx
    import xap

    def find(path):
        hits = byp_all.get(path.lower().replace("/", "\\"), [])
        hits = sorted(hits, key=lambda h: h[0] != chain)     # the model's own chain first
        return hits[0] if hits else None

    def load(path):
        hit = find(path)
        if hit is None:
            raise xap.XapError(f"{path}: not on this disc")
        _, reader, ent = hit
        data = reader.read(ent.byte_offset, ent.size)
        if ent.compressed:
            data = arx.decompress(data)
        return ent.path, xap.parse(data)

    def label(disc_path):
        return disc_path.replace("\\", "/").rsplit(".", 1)[0]

    glob_slots = [int(v) for v in args.slots.split(",") if v.strip()] if args.slots else None
    wanted = []
    if args.motion:
        for m in args.motion:
            path, _, sl = m.partition("#")
            wanted.append((path, [int(v) for v in sl.split(",") if v.strip()] if sl else glob_slots))
    else:
        paths = sorted({h[2].path for key, hits in byp_all.items()
                        if key.endswith(".xap") and key.rsplit("\\", 1)[-1][:-4] == stem
                        for h in hits})
        wanted = [(pth, glob_slots) for pth in paths]
    sources, notes = [], []
    for path, sl in wanted:
        disc_path, xp = load(path)
        sources.append((label(disc_path), xp, sl, xp.magic == b"FAP "))
    if args.face and not any(s[3] for s in sources):
        disc_path, xp = load("motion\\face_all.fap")
        fit = sorted(s for c, sl in xp.clips() if c.counts.get("D", 0) == x.counts["D"] for s in sl)
        if fit:
            sources.append((label(disc_path), xp, fit, True))
        else:
            notes.append(f"--face: no clip of {disc_path} has {x.counts['D']} run-D blocks")
    return sources, notes


def cmd_model(args) -> int:
    """One model straight from the disc to a .glb: the .pxy mesh with the texture pages
    (.txy) and skeleton (.xhr) of the same name, and the motion clips (.xap / .fap) as
    glTF animations (docs/MOTION.md)."""
    import pxy
    import txy
    import xhr

    want = args.path.lower()
    stem = want[:-4] if want.endswith(".pxy") else want
    sources = sorted(_sources([args.iso]).items())
    byp_all = {}
    for chain, iso in sources:
        reader, entries = _entries(iso, chain)
        for ent in entries:
            byp_all.setdefault(ent.path.lower(), []).append((chain, reader, ent))
    for chain, iso in sources:
        hits = [h for h in byp_all.get(stem + ".pxy", []) if h[0] == chain]
        if not hits:
            continue
        _, reader, e = hits[0]
        byp = {k: ent for k, v in byp_all.items() for ch, _, ent in v if ch == chain}
        read = lambda ent: reader.read(ent.byte_offset, ent.size)
        mesh = pxy.parse(read(e))
        t, x = byp.get(stem + ".txy"), byp.get(stem + ".xhr")
        txy_data = read(t) if t else None
        try:
            tex_entries = txy.parse(txy_data)["entries"] if txy_data else None
        except Exception:
            txy_data = tex_entries = None
        skel = xhr.parse(read(x)) if x else None
        r = pxy.check(mesh, tex_entries)
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            blob = pxy.to_glb(mesh, txy_data, skel)
        except pxy.PxyError as err:                  # skeleton shorter than the mesh's joint list
            if skel is None:
                raise
            print(f"skeleton not used: {err}", file=sys.stderr)
            blob, skel = pxy.to_glb(mesh, txy_data, None), None
        motion = "no"
        if args.no_motion:
            motion = "off"
        elif skel is None:
            motion = "no (no skeleton)"
        else:
            import xap
            short = stem.rsplit("\\", 1)[-1]
            try:
                srcs, notes = _motion_sources(byp_all, chain, short, skel, args)
                for n in notes:
                    print(f"motion: {n}", file=sys.stderr)
                if srcs:
                    blob, summ, skipped = xap.add_to_glb(blob, skel, srcs,
                                                         matched_only=args.matched_only)
                    for sm in summ:
                        if sm["counts_differ"]:
                            print(f"motion: {sm['name']}: run counts differ from the skeleton's "
                                  f"(clip/xhr), not known to fit it; written with the counts "
                                  f"in its name (--matched-only leaves it out)", file=sys.stderr)
                    for sk in skipped:
                        print(f"motion: {sk['name']} left out: run counts differ from the "
                              f"skeleton's (clip/xhr {xap.mismatch_text(sk['counts'])})",
                              file=sys.stderr)
                    differ = sum(1 for sm in summ if sm["counts_differ"])
                    motion = (f"{len(summ)} animations from "
                              f"{', '.join(s[0] for s in srcs)}")
                    if differ:
                        motion += f" ({differ} with run counts that differ, flagged)"
                    if skipped:
                        motion += f", {len(skipped)} left out (run counts differ)"
            except (xap.XapError, ValueError, KeyError) as err:   # never blocks the mesh
                print(f"motion not decoded: {err}", file=sys.stderr)
                motion = "not decoded"
        out.write_bytes(blob)
        print(f"{e.path}: {r.get('triangles', '?')} triangles, textures {'yes' if txy_data else 'no'}, "
              f"skeleton {'yes' if skel else 'no'}, motion: {motion}, checks "
              f"{'all pass' if not r['failed'] else 'FAILED: ' + '; '.join(r['failed'])} -> {out}")
        return 0
    print(f"{args.path}: no such .pxy on this disc (see `list`)", file=sys.stderr)
    return 1


def cmd_sb(args) -> int:
    import sb
    import sbl

    for chain, iso in sorted(_sources([args.iso]).items()):
        reader, entries = _entries(iso, chain)
        byp = {e.path.lower(): e for e in entries}
        e = byp.get(args.path.lower())
        if e is None:
            continue
        s = sb.parse(reader.read(e.byte_offset, e.size))
        bank = byp.get(region.bank_path(e.path).lower())   # None on Japan: inline text
        strings = sbl.parse(reader.read(bank.byte_offset, bank.size)) if bank else None
        print(sb.listing(s, strings))
        return 0
    print(f"no script {args.path!r} on this disc", file=sys.stderr)
    return 1


def cmd_natives(args) -> int:
    """Every native the disc's scripts call: class.function, how often, from how many
    scripts, and the argument-type signatures seen (most common first). With --out,
    also natives.tsv, one disassembly per script under listings/, and (for the demo's
    inline-text scripts) strings.tsv: every string a pushtext names."""
    import collections
    import sb

    calls, scripts, sigs = collections.Counter(), collections.defaultdict(set), collections.defaultdict(collections.Counter)
    strings, n = [], 0
    out = Path(args.out) if args.out else None
    for chain, iso in sorted(_sources(args.iso).items()):
        reader, entries = _entries(iso, chain)
        for e in entries:
            if e.ext not in ("sb", "bin") or (args.glob and not fnmatch.fnmatch(e.path.lower(), args.glob.lower())):
                continue
            data = reader.read(e.byte_offset, e.size)
            if data[:4] != sb.MAGIC:
                continue
            s = sb.parse(data)
            n += 1
            for name, types in sb.native_calls(s):
                calls[name] += 1
                scripts[name].add(e.path)
                sigs[name][types] += 1
            if out:
                dest = out / "listings" / Path(*e.path.split("\\")).with_suffix(".txt")
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(sb.listing(s) + "\n", encoding="utf-8")
                strings += [(e.path, off, text) for off, text in s.inline_strings()]
    print(f"{n} scripts, {len(calls)} natives, {sum(calls.values())} calls")
    rows = []
    for name in sorted(calls, key=lambda k: (k.split(".")[0], k)):
        sig = "; ".join(f"({', '.join(t)}) x{c}" for t, c in sigs[name].most_common(3))
        rows.append((name, calls[name], len(scripts[name]), sig))
        print(f"  {name:<28} {calls[name]:>6} calls {len(scripts[name]):>4} scripts  {sig}")
    if out:
        out.mkdir(parents=True, exist_ok=True)
        with open(out / "natives.tsv", "w", encoding="utf-8") as fh:
            fh.write("native\tcalls\tscripts\tsignatures\n")
            fh.writelines(f"{a}\t{b}\t{c}\t{d}\n" for a, b, c, d in rows)
        if strings:
            with open(out / "strings.tsv", "w", encoding="utf-8") as fh:
                fh.write("script\toffset\ttext\n")
                for p, o, t in strings:
                    t = t.replace("\t", " ").replace("\n", "\\n")
                    fh.write(f"{p}\t{o:#x}\t{t}\n")
        print(f"wrote {out / 'natives.tsv'}" + (f", {len(strings)} strings" if strings else "") + f", {n} listings")
    return 0


def cmd_recolor(args) -> int:
    import recolor

    if args.xtx:
        if not args.out:
            print("recolor --xtx needs --out (a new file; the input image is never patched)", file=sys.stderr)
            return 2
        return recolor.run_xtx(args.iso, args.out, args.xtx, args.hue)
    rules = recolor._rules(args.preset or (None if args.rule else "kosmos-hair"), args.rule)
    return recolor.run(args.iso, args.out, rules, args.hue, args.preview, args.dry_run)


def cmd_texture_import(args) -> int:
    import teximport

    if not args.out and not (args.dry_run or args.verify_roundtrip):
        print("texture-import needs --out (a new file; the input image is never patched), "
              "or --dry-run / --verify-roundtrip", file=sys.stderr)
        return 2
    if not (args.tree or args.textures or args.xtx or args.models or args.verify_roundtrip):
        print("texture-import needs --tree (the copy of your browse folder with the edited PNGs), "
              "or --textures / --xtx / --models", file=sys.stderr)
        return 2
    return teximport.run_args(args)


def cmd_text_export(args) -> int:
    from textpack import export_text

    return export_text(args.iso, args.out)


def cmd_text_import(args) -> int:
    from textpack import import_text

    return import_text(args.iso, args.text, args.out, grow=args.grow, rebase=args.rebase)


def cmd_exe_export(args) -> int:
    import exetext

    return exetext.export(args.iso, args.out)


def cmd_exe_import(args) -> int:
    import exetext

    return exetext.import_(args.iso, args.text, args.out, retail_iso=args.retail)


def cmd_text_coverage(args) -> int:
    import coverage

    return coverage.cmd(args.iso, verify=args.verify, tsv=args.tsv, tex_words=args.tex_words)


def cmd_dialogue(args) -> int:
    import dialogue

    return dialogue.run(args.iso, Path(args.out), voice=args.voice, only=args.only)


def cmd_patch(args) -> int:
    from repack import RepackError, patch_copy

    replacements = {}
    for spec in args.set:
        try:
            target, src = spec.split("=", 1)
            chain_s, path = target.split(":", 1)
            chain = int(chain_s[5:] if chain_s.startswith("chain") else chain_s)
        except ValueError:
            print(f"bad --set {spec!r} (want 'chain0:some\\path=file')", file=sys.stderr)
            return 2
        replacements[(chain, path)] = Path(src).read_bytes()
    try:
        patch_copy(args.iso, args.out, replacements, grow=args.grow,
                   relocate=set(replacements) if args.relocate else ())
    except (RepackError, region.UnknownBuild) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    return 0


def cmd_statsheet_export(args) -> int:
    """The battle HUD sheet (stat.xtx) with every sprite in the palette its draw code names."""
    import statsheet

    return statsheet.cmd_export(args.iso, None, args.out)


def cmd_statsheet_import(args) -> int:
    import statsheet

    return statsheet.cmd_import(args.iso, None, args.png, args.out)


def cmd_font_extract(args) -> int:
    """The region's two fonts (font0/font1 .us or .tex) as files, four PNG sheets
    each, the metrics as CSV, and the byte -> cell -> metric table of this build."""
    import font
    from repack import read_entry

    iso = IsoImage(args.iso)
    prof = region.region_of(iso)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        adr = font.Addressing.from_iso(iso)
    except font.FontError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    for name in prof.fonts:
        (out / name).write_bytes(read_entry(args.iso, 0, name))
        font.cmd_extract(str(out / name), str(out))
        font.write_table(out / f"{Path(name).stem}_bytes.csv", adr, font.Font.load(out / name))
    return 0


def cmd_font_rebuild(args) -> int:
    import font

    try:
        return font.cmd_rebuild(args.ref, args.sheets, args.out, args.metrics, args.allow_unchanged)
    except font.FontError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1


def cmd_lang_scan(args) -> int:
    import langpack

    return langpack.run("scan", args)


def cmd_lang_encode(args) -> int:
    import langpack

    return langpack.run("encode", args)


def cmd_lang_preview(args) -> int:
    import langpack

    return langpack.run("preview", args)


def cmd_tx_build(args) -> int:
    import txbuild

    try:
        txbuild.build(args.project, args.retail, args.out, overwrite=args.overwrite)
    except (txbuild.tc.TxBuildError, ValueError) as e:   # BuildError, ProjectError, codec
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


def cmd_tx_rebase(args) -> int:
    import txrebase
    return txrebase.run(args.usa, args.japan, getattr(args, "src", None), args.out)


def cmd_tx_audio(args) -> int:
    import txaudio
    return txaudio.run(args.base, args.donor, args.out, args.only, args.overwrite)


def cmd_tx_catalog(args) -> int:
    import json

    import txcatalog

    cat = txcatalog.build_catalog(args.iso)
    Path(args.out).write_text(json.dumps(cat, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {len(cat['rows'])} rows in {len(cat['cats'])} categories to {args.out}")
    for note in cat["notes"]:
        print(f"note: {note}")
    return 0


def cmd_tx_selftest(args) -> int:
    import txbuild

    return txbuild.selftest_all(args.iso, args.scratch)


def cmd_tx_cache(args) -> int:
    import txcache

    return txcache.main(["--clear"] if args.clear else [])


SELF_TESTS = ("region", "udf", "font", "toc", "txy", "pngread", "texenc", "teximport", "embedded", "recolor", "sbl", "sb", "vsf", "prj",
              "sniff", "songfx", "spu2synth", "smallfiles", "toolfind", "gui", "dialogue",
              "minidisc", "moviesub", "textcodec", "textpack", "glyphs", "langpack", "statsheet", "exetext",
              "coverage", "txplaceholder", "txscreens", "vif", "gltf", "xhr", "xap", "pxy", "models_sweep", "vuprog", "txbuild", "xtx",
              "txeditor_page", "playtest")


def cmd_self_test(args) -> int:
    import importlib

    rc = 0
    for name in SELF_TESTS:
        if name == "gui" and getattr(sys, "frozen", False):
            print("--- gui: in the app bundle the window runs its own --self-test")
            continue
        try:
            mod = importlib.import_module(name)
        except ImportError as e:            # a missing module or requirement fails the run
            print(f"--- {name}: FAILED to import ({e}); "
                  "install the requirements: python -m pip install -r requirements.txt")
            rc |= 1
            continue
        print(f"--- {name}")
        try:
            rc |= mod.self_test() or 0
        except Exception as e:              # a crash is a failure, and the other modules still run
            print(f"FAIL  {name}: the self-test stopped with {type(e).__name__}: {e}")
            rc |= 1
    return rc


def _utf8_output() -> None:
    """Print UTF-8 whatever the console's code page is: the kit prints Arabic,
    Devanagari and the game's ⟦NN⟧ escapes, which a cp1252 pipe on Windows
    cannot encode."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, ValueError):
            pass


def main(argv=None) -> int:
    _utf8_output()
    ap = argparse.ArgumentParser(description="Xenosaga Episode II (USA) disc extractor")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("region", help="which build each image is (USA, Japan, the demo), its executable's "
                       "hash and where its text lives; reads only")
    p.add_argument("--iso", action="append", required=True, help="disc image (repeat for more)")
    p.set_defaults(func=cmd_region)

    p = sub.add_parser("list", help="print every TOC entry")
    p.add_argument("--iso", action="append", required=True)
    p.add_argument("--chain", type=int)
    p.set_defaults(func=cmd_list)

    for name in ("dump", "extract"):
        p = sub.add_parser(name, help="unpack the disc(s) into OUT/dump + manifest.csv")
        p.add_argument("--iso", action="append", required=True,
                       help="a disc image; give Disc 1 and Disc 2 to get all three chains")
        p.add_argument("--out", required=True)
        p.add_argument("--chain", type=int)
        p.add_argument("--glob", help="only paths matching this (case-insensitive) pattern")
        p.add_argument("--raw", action="store_true", help="keep ARX objects compressed")
        p.add_argument("--code", action="store_true", help="also copy SLUS, overlays and every IOP module (the sound driver "
                       "and libsd, which the music render reads, are always copied)")
        p.set_defaults(func=cmd_dump)

    p = sub.add_parser("verify", help="re-hash a dump against its manifest")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("browse", help="convert a dump into viewable files under OUT/browse")
    p.add_argument("--out", required=True)
    p.add_argument("--kinds")
    p.add_argument("--limit", type=int, help="convert at most N objects per kind (sampling)")
    p.add_argument("--movie-audio", choices=("adx", "ac3", "both"), default="adx",
                   help="movies: ADX stereo as AAC (default), the AC3 5.1 track copied, or both tracks")
    p.set_defaults(func=cmd_browse)

    p = sub.add_parser("model", help="one model from the disc to a .glb for Blender (browse does them all)")
    p.add_argument("--iso", required=True)
    p.add_argument("--path", required=True, help="e.g. 'model\\char\\pc\\kosmos00.pxy'")
    p.add_argument("--out", required=True, help="the .glb to write")
    p.add_argument("--motion", action="append", metavar="DISCPATH[#SLOTS]",
                   help="a .xap / .fap on the disc to add as animations, e.g. 'motion\\shion00.xap' or "
                        "'yamamoto\\mot\\kosm00.xap#0,1' (repeatable; default: every same-stem .xap)")
    p.add_argument("--slots", help="only these slots, e.g. 0,1,2 (default: every non-empty slot)")
    p.add_argument("--face", action="store_true",
                   help="also add the face clips of motion\\face_all.fap that fit the skeleton")
    p.add_argument("--no-motion", action="store_true", help="mesh and skeleton only")
    p.add_argument("--matched-only", action="store_true",
                   help="leave out clips whose block counts differ from the skeleton's "
                        "(written by default with the counts in the animation name: not "
                        "known to be made for this skeleton)")
    p.set_defaults(func=cmd_model)

    p = sub.add_parser("sb", help="disassemble one script, dialogue inline")
    p.add_argument("--iso", required=True)
    p.add_argument("--path", required=True)
    p.set_defaults(func=cmd_sb)

    p = sub.add_parser("natives", help="every script native with call counts and argument types (+ listings)")
    p.add_argument("--iso", action="append", required=True)
    p.add_argument("--glob", help="only scripts whose path matches (e.g. 'yamamoto\\think\\*')")
    p.add_argument("--out", help="write natives.tsv, listings/ and strings.tsv here")
    p.set_defaults(func=cmd_natives)

    p = sub.add_parser("recolor", help="hue-shift named textures in every copy on a disc copy")
    p.add_argument("--iso", required=True)
    p.add_argument("--out", help="the modded copy to write (the original is never changed)")
    p.add_argument("--preset", choices=("kosmos-hair",), help="default when no --rule: kosmos-hair")
    p.add_argument("--rule", action="append", default=[], help="entry-name glob=all|blue, repeatable")
    p.add_argument("--hue", type=float, default=0.92, help="target hue 0..1 (0.92 = pink)")
    p.add_argument("--preview", help="write before/after PNGs of every edited entry here")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--xtx", help="colourise this true-colour .xtx instead (e.g. 'yajima\\titleobj.xtx')")
    p.set_defaults(func=cmd_recolor)

    p = sub.add_parser("texture-import", help="write edited PNGs (textures, UI sheets, model .glb images) back "
                                              "into a copy of the disc")
    import teximport
    teximport.add_arguments(p)
    p.set_defaults(func=cmd_texture_import)

    p = sub.add_parser("text-export", help="dialogue and menu text to an editable UTF-8 tree")
    p.add_argument("--iso", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_text_export)

    p = sub.add_parser("dialogue", help="every dialogue line in play order, movie subtitles as SRT, voice clips")
    p.add_argument("--iso", action="append", required=True,
                   help="a disc image; give Disc 1 and Disc 2 for every scene and movie")
    p.add_argument("--out", required=True)
    p.add_argument("--voice", action="store_true",
                   help="also cut one WAV per timed line from the movies and event voice tracks (needs ffmpeg)")
    p.add_argument("--only", action="append", help="only scenes/movies whose name contains this (repeatable)")
    p.set_defaults(func=cmd_dialogue)

    p = sub.add_parser("text-import", help="write an edited text tree back into a copy of the disc")
    p.add_argument("--iso", required=True)
    p.add_argument("--text", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--grow", action="store_true",
                   help="relocate a text bank that outgrows its slot to the end of the image, within "
                        "the room the game's loader has (read from code; not yet seen in the running game)")
    p.add_argument("--rebase", action="store_true",
                   help="apply the text to this disc even though it is not the one it was exported from "
                        "(another revision, or an image that is already patched); the manifest check is skipped")
    p.set_defaults(func=cmd_text_import)

    p = sub.add_parser("exe-export", help="the strings in the executables (boot ELF, OV01, OV02) to an editable tree")
    p.add_argument("--iso", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_exe_export)

    p = sub.add_parser("exe-import", help="write edited executable strings in place into a copy of the disc (run last)")
    p.add_argument("--iso", required=True)
    p.add_argument("--text", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--retail", help="the retail disc image: start from its executables, so an image that was "
                                    "exe-patched before can be done again")
    p.set_defaults(func=cmd_exe_import)

    p = sub.add_parser("text-coverage", help="every place the game shows text, and what the kit does with each "
                                             "(counts from the disc)")
    p.add_argument("--iso", action="append", required=True, help="a disc image; give Disc 1 and Disc 2 for both")
    p.add_argument("--verify", action="store_true",
                   help="also export everything and check that the unedited trees import as no change")
    p.add_argument("--tsv", help="also write the report as a TSV file")
    p.add_argument("--tex-words", action="store_true",
                   help="also list the texture entries with words a player reads (they need picture editing)")
    p.set_defaults(func=cmd_text_coverage)

    p = sub.add_parser("font-extract", help="the fonts as PNG sheets + metrics CSV + the byte-to-cell table")
    p.add_argument("--iso", required=True)
    p.add_argument("--out", required=True, help="directory for font0/font1, sheet PNGs, metrics CSV")
    p.set_defaults(func=cmd_font_extract)

    p = sub.add_parser("statsheet-export",
                       help="the battle HUD sheet (stat.xtx: digits, battle words, portraits) as a PNG in its colours")
    p.add_argument("--iso", required=True)
    p.add_argument("--out", required=True, help="directory for stat.png, stat-unassigned.png, statsheet.json")
    p.set_defaults(func=cmd_statsheet_export)

    p = sub.add_parser("statsheet-import", help="an edited stat.png back into a stat.xtx (then: patch)")
    p.add_argument("--iso", required=True, help="the disc the PNG was exported from")
    p.add_argument("--png", required=True, help="the edited stat.png (1024x256)")
    p.add_argument("--out", required=True, help="directory for stat.xtx and statsheet-out.json")
    p.set_defaults(func=cmd_statsheet_import)

    p = sub.add_parser("font-rebuild", help="a font file from edited sheets (and metrics)")
    p.add_argument("--ref", required=True, help="the retail font file to start from")
    p.add_argument("--sheets", required=True, help="directory with edited sheet PNGs")
    p.add_argument("--metrics", help="edited metrics CSV")
    p.add_argument("--allow-unchanged", action="store_true",
                   help="write a copy of the reference when no sheet or metrics were found (otherwise refused)")
    p.add_argument("--out", required=True, help="font file to write")
    p.set_defaults(func=cmd_font_rebuild)

    p = sub.add_parser("patch", help="replace objects in a copy of the disc")
    p.add_argument("--iso", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--set", action="append", required=True)
    p.add_argument("--grow", action="store_true",
                   help="relocate an object that outgrows its slot to the end of the image")
    p.add_argument("--relocate", action="store_true",
                   help="append every --set object at the end of the image even if it fits (tests relocation)")
    p.set_defaults(func=cmd_patch)

    import langpack
    p = sub.add_parser("lang-scan", help="shape a translated tree in a new alphabet and draw its glyphs into "
                       "font0.us and font1.us (USA)")
    langpack.add_scan_args(p)
    p.set_defaults(func=cmd_lang_scan)

    p = sub.add_parser("lang-encode", help="turn a translated tree into the same tree with the new glyphs as "
                       "codes, ordered, wrapped and size-checked")
    langpack.add_encode_args(p)
    p.set_defaults(func=cmd_lang_encode)

    p = sub.add_parser("lang-preview", help="draw one line with the rebuilt font to a PNG")
    langpack.add_preview_args(p)
    p.set_defaults(func=cmd_lang_preview)

    p = sub.add_parser("tx-build", help="build a translated copy of the disc from a translation-editor "
                       "project (the editor's Build button runs this)")
    p.add_argument("--project", required=True, help="translation-editor project (.json)")
    p.add_argument("--retail", required=True, help="the untouched image the project was made from (only read)")
    p.add_argument("--out", required=True, help="translated ISO to write")
    p.add_argument("--overwrite", action="store_true", help="replace --out if it already exists")
    p.set_defaults(func=cmd_tx_build)

    p = sub.add_parser("tx-audio", help="a copy of a disc with the OTHER release's voices and movies: an undub "
                       "(USA disc or a translation built from it, Japanese voices), or the other way round")
    p.add_argument("--base", required=True, help="the disc whose text you keep: an original, or one the "
                                                 "translation editor built (only read)")
    p.add_argument("--from", dest="donor", required=True,
                   help="the other release's image of the same disc number: its voices and movies are used (only read)")
    p.add_argument("--out", required=True, help="disc image to write")
    p.add_argument("--only", choices=("voices", "movies"), help="swap only the voice files, or only the movies")
    p.add_argument("--overwrite", action="store_true", help="replace --out if it already exists")
    p.set_defaults(func=cmd_tx_audio)

    p = sub.add_parser("tx-rebase", help="a project for the JAPANESE disc's language set that carries the USA "
                       "disc's English, or a translation made on the USA disc (a first step: see "
                       "docs/TRANSLATION-EDITOR.md); the voices are chosen separately with tx-audio")
    p.add_argument("--usa", required=True, help="the untouched USA image (only read)")
    p.add_argument("--japan", required=True, help="the untouched Japanese image of the same disc number (only read)")
    p.add_argument("--from", dest="src", help="a translation-editor project made for the USA disc")
    p.add_argument("--out", required=True, help="project file to write, for the Japanese disc")
    p.set_defaults(func=cmd_tx_rebase)

    p = sub.add_parser("tx-catalog", help="every translatable string of a disc as one JSON table (the "
                       "translation editor's catalog)")
    p.add_argument("--iso", required=True, help="an untouched Episode II disc image (only read)")
    p.add_argument("--out", required=True, help="JSON file to write")
    p.set_defaults(func=cmd_tx_catalog)

    p = sub.add_parser("tx-selftest", help="check the translation editor against your own USA disc: every reader, "
                       "then test builds on clones in the scratch folder, read back and deleted (a few minutes)")
    p.add_argument("--iso", required=True, help="an untouched USA disc image of Episode II (only read)")
    p.add_argument("--scratch", help="where the test builds are written and deleted again (default: the system's "
                   "temporary place; on the disc image's own APFS volume they cost almost no space)")
    p.set_defaults(func=cmd_tx_selftest)

    p = sub.add_parser("tx-cache", help="where the translation editor keeps what it read from your discs, and how "
                       "big that is; --clear deletes it (your projects are never in it)")
    p.add_argument("--clear", action="store_true", help="delete the cache's entries")
    p.set_defaults(func=cmd_tx_cache)

    import playtest                         # tx-play: see a line in PCSX2 at a checkpoint (playtest.py)
    playtest.add_commands(sub)

    p = sub.add_parser("self-test", help="run every module's self-test")
    p.set_defaults(func=cmd_self_test)

    if (argv is None and len(sys.argv) == 1 and getattr(sys, "frozen", False)
            and os.name == "nt"):        # double-clicked in Explorer: say where to go, don't flash shut
        ap.print_help()
        print("\nThis is the command-line tool. For the window, double-click "
              "Xenosaga-II-Extractor.exe next to it.")
        try:
            input("Press Enter to close.")
        except EOFError:
            pass
        return 0
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
