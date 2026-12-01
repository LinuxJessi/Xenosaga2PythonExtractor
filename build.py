#!/usr/bin/env python3
"""build.py — package the kit into self-contained one-folder bundles.

    python build.py            # the extractor kit, for THIS platform
    python build.py --editor   # the Translation Editor on its own (a separate download)
    python build.py --all      # both
    python build.py --clean    # wipe the previous output of what is built first

Drives the two PyInstaller specs in ``packaging/`` and writes, under
``packaging/dist/`` (or ``--distpath``):

    Xenosaga-II-Extractor-windows/     (built on Windows)
      Xenosaga-II-Extractor.exe        the GUI launcher: double-click this
      Xenosaga-II-Translation-Editor.exe   the same GUI, opened on the translation editor
      xeno-cli.exe                     the engine the GUI drives
    Xenosaga-II-Extractor.app          (built on macOS: double-click this)
    Xenosaga-II-Extractor-macos/       (same build, bare folder form)

    Xenosaga-II-Translation-Editor-windows/   (--editor, built on Windows)
      Xenosaga-II-Translation-Editor.exe      the editor alone: no extractor cards
      xeno-cli.exe                            the engine its Build runs
    Xenosaga-II-Translation-Editor.app (--editor, macOS: a real app with its own
                                       runtime; it needs no Extractor app next to it)
    Xenosaga-II-Translation-Editor-macos/     (same build, bare folder form)

Both binaries of a bundle live in one folder, so the GUI always finds its
engine beside it. Ship the platform folder (zip it), or on macOS the .app.
After a build the bundle's own self-tests are run (``xeno-cli self-test`` and
the windowed program's ``--self-test``), so a bundle that is missing a module,
a required package or the kit's font fails here, not on someone else's machine.

PyInstaller does not cross-compile: build Windows binaries on Windows, the
.app on macOS. Output and work files stay inside packaging/ (ignored by
packaging/.gitignore) unless ``--distpath`` / ``--workpath`` move them, never
at the repository root.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SPEC = ROOT / "packaging" / "xenosaga2-extractor.spec"
EDITOR_SPEC = ROOT / "packaging" / "translation-editor.spec"

PLATFORM = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
NAME = "Xenosaga-II-Extractor"
TR_NAME = "Xenosaga-II-Translation-Editor"


START_HERE = """Xenosaga II Extractor
====================

1. Double-click  Xenosaga-II-Extractor.exe
   Your web browser opens the kit's window (it runs on your own computer;
   nothing is uploaded). Keep the program running while you use it.

2. If Windows says "Windows protected your PC": click "More info", then
   "Run anyway". The program is not code-signed, so Windows warns the
   first time.

3. In the window, follow "Start here": unpack your disc images (.iso),
   then convert them. You need your own copy of the game; no game data
   comes with the kit.

Do not run it from inside the zip: extract the whole folder first
(right-click the zip > Extract All).

Xenosaga-II-Translation-Editor.exe opens the same window directly on
the translation editor, for translating the game's text.

xeno-cli.exe is the command-line version, for typing commands in a
terminal. The _internal folder holds what the program needs; leave it
next to the .exe files.

Help and pictures: https://github.com/LinuxJessi/Xenosaga2PythonExtractor
"""


EDITOR_START_HERE = """Xenosaga II Translation Editor
==============================

1. Double-click  Xenosaga-II-Translation-Editor.exe
   Your web browser opens the editor (it runs on your own computer;
   nothing is uploaded). Keep the program running while you use it.

2. If Windows says "Windows protected your PC": click "More info", then
   "Run anyway". The program is not code-signed, so Windows warns the
   first time.

3. In the editor, follow the steps at the top: choose your disc image
   (.iso), set up your language, translate, build. You need your own copy
   of the game; no game data comes with the editor.

Do not run it from inside the zip: extract the whole folder first
(right-click the zip > Extract All).

xeno-cli.exe is the engine the Build button runs. The _internal folder
holds what the program needs; leave it next to the .exe files.

Guide: https://github.com/LinuxJessi/Xenosaga2PythonExtractor/blob/main/docs/TRANSLATING.md
"""


def _run_selftest(argv) -> bool:
    try:
        r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=900)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"  could not run {argv[0]}: {exc}")
        return False
    tail = (r.stdout + r.stderr).strip().splitlines()[-1:] or ["(no output)"]
    print(f"  {' '.join(Path(a).name if i == 0 else a for i, a in enumerate(argv))}: "
          f"exit {r.returncode}, {tail[0]}")
    if r.returncode:                    # say which checks failed, not only the last line
        for line in (r.stdout + r.stderr).splitlines():
            if "FAIL" in line or "Traceback" in line or "Error" in line:
                print("    " + line.encode("ascii", "backslashreplace").decode("ascii"))
    return r.returncode == 0


def _pyinstaller(pyinstaller, spec: Path, dist: Path, a) -> None:
    args = ["--noconfirm", "--distpath", str(dist), "--workpath", str(Path(a.workpath).resolve()), str(spec)]
    if a.clean:
        args.insert(0, "--clean")
    print(f"=== pyinstaller {' '.join(args)} ===", flush=True)
    pyinstaller(args)


def build_extractor(pyinstaller, dist: Path, a) -> bool:
    bundle, app = dist / f"{NAME}-{PLATFORM}", dist / f"{NAME}.app"
    if a.clean:
        shutil.rmtree(bundle, ignore_errors=True)
        if sys.platform == "darwin":
            shutil.rmtree(app, ignore_errors=True)
    _pyinstaller(pyinstaller, SPEC, dist, a)
    ext = ".exe" if sys.platform == "win32" else ""
    gui, cli, tr = bundle / f"{NAME}{ext}", bundle / f"xeno-cli{ext}", bundle / f"{TR_NAME}{ext}"
    ok = gui.exists() and cli.exists() and tr.exists()
    print("\n" + "-" * 60)
    print(f"bundle : {bundle}")
    print(f"  GUI  : {gui.name}  {'OK' if gui.exists() else 'MISSING'}")
    print(f"  CLI  : {cli.name}  {'OK' if cli.exists() else 'MISSING'}")
    print(f"  editor: {tr.name}  {'OK' if tr.exists() else 'MISSING'}")
    if sys.platform == "darwin":
        app_ok = (app / "Contents" / "MacOS" / NAME).exists()
        print(f"  app  : {app.name}  {'OK' if app_ok else 'MISSING'}")
        ok = ok and app_ok
    if ok and not a.no_self_test:
        print("self-tests from the bundle:")
        ok = _run_selftest([str(cli), "self-test"]) and ok
        ok = _run_selftest([str(gui), "--self-test"]) and ok
    if ok and sys.platform == "win32":
        (bundle / "START HERE.txt").write_text(START_HERE, encoding="utf-8")
    return ok


def build_editor(pyinstaller, dist: Path, a) -> bool:
    """The Translation Editor as its own bundle (packaging/translation-editor.spec)."""
    bundle, app = dist / f"{TR_NAME}-{PLATFORM}", dist / f"{TR_NAME}.app"
    # (earlier builds made a launcher-only app of this name that needed the Extractor app
    # beside it: it has no xeno-cli of its own, and is removed)
    if a.clean or (app.exists() and not (app / "Contents" / "MacOS" / "xeno-cli").exists()):
        shutil.rmtree(bundle, ignore_errors=True)
        shutil.rmtree(app, ignore_errors=True)
    _pyinstaller(pyinstaller, EDITOR_SPEC, dist, a)
    ext = ".exe" if sys.platform == "win32" else ""
    ed, cli = bundle / f"{TR_NAME}{ext}", bundle / f"xeno-cli{ext}"
    ok = ed.exists() and cli.exists() and not (bundle / f"{NAME}{ext}").exists()
    print("\n" + "-" * 60)
    print(f"editor : {bundle}")
    print(f"  GUI  : {ed.name}  {'OK' if ed.exists() else 'MISSING'}")
    print(f"  CLI  : {cli.name}  {'OK' if cli.exists() else 'MISSING'}")
    if sys.platform == "darwin":
        app_ok = all((app / "Contents" / "MacOS" / n).exists() for n in (TR_NAME, "xeno-cli"))
        print(f"  app  : {app.name}  {'OK' if app_ok else 'MISSING'}")
        ok = ok and app_ok
    if ok and not a.no_self_test:
        print("self-tests from the bundle:")
        ok = _run_selftest([str(cli), "self-test"]) and ok
        ok = _run_selftest([str(ed), "--self-test"]) and ok
    if ok and sys.platform == "win32":
        (bundle / "START HERE.txt").write_text(EDITOR_START_HERE, encoding="utf-8")
    return ok


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--clean", action="store_true", help="wipe the previous output of what is built first")
    ap.add_argument("--editor", action="store_true", help="build the stand-alone Translation Editor instead")
    ap.add_argument("--all", action="store_true", help="build the extractor and the stand-alone editor")
    ap.add_argument("--distpath", default=str(ROOT / "packaging" / "dist"),
                    help="where the bundles are written (default: packaging/dist/)")
    ap.add_argument("--workpath", default=str(ROOT / "packaging" / "build"),
                    help="PyInstaller's work folder (default: packaging/build/)")
    ap.add_argument("--no-self-test", action="store_true", help="skip running the bundles' self-tests")
    a = ap.parse_args(argv)

    try:
        from PyInstaller.__main__ import run as pyinstaller
    except ImportError:
        sys.exit("PyInstaller is not installed in this Python.\n"
                 "  python -m pip install pyinstaller\n"
                 "then re-run:  python build.py")
    for mod, why in (("numpy", "the music renderer"), ("fontTools", "new alphabets: glyph outlines"),
                     ("uharfbuzz", "new alphabets: shaping")):
        try:
            __import__(mod)
        except ImportError:
            sys.exit(f"{mod} ({why}) is not installed in this Python, and the bundle must carry it.\n"
                     "  python -m pip install -r requirements.txt\n"
                     "then re-run:  python build.py")
    for spec in (SPEC, EDITOR_SPEC):
        if not spec.exists():
            sys.exit(f"spec not found: {spec}")
    font = ROOT / "fonts" / "DejaVuSans.ttf"
    if not font.is_file():
        sys.exit(f"the kit's own font is missing: {font}\n"
                 "a build of French, German or Polish takes its missing letters from it, so every bundle carries it")

    dist = Path(a.distpath).resolve()
    results = {}
    if a.all or not a.editor:
        results["extractor"] = build_extractor(pyinstaller, dist, a)
    if a.all or a.editor:
        results["editor"] = build_editor(pyinstaller, dist, a)
    ok = all(results.values())
    if ok:
        mac = sys.platform == "darwin"
        ship = []
        if "extractor" in results:
            ship.append(f"{NAME}.app" if mac else f"{NAME}-{PLATFORM}/ (zip it)")
        if "editor" in results:
            ship.append(f"{TR_NAME}.app" if mac else f"{TR_NAME}-{PLATFORM}/ (zip it: the editor's own download)")
        print(f"\nDone. Ship {' and '.join(ship)}.")
    else:
        print("\nBuild incomplete or a bundled self-test failed: " +
              ", ".join(k for k, v in results.items() if not v) + "; see the output above.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
