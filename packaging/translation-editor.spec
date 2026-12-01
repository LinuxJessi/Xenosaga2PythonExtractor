# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec — Xenosaga II Translation Editor, stand-alone.

The translation editor as its own download, apart from the extractor kit:
double-click it and the editor opens in the browser, with no extractor cards.
Two binaries in one folder (``packaging/dist/Xenosaga-II-Translation-Editor-<platform>/``):

* ``Xenosaga-II-Translation-Editor(.exe)`` — windowed; the editor's local web
  server (``gui.py``: started under this name, with no ``Xenosaga-II-Extractor``
  executable beside it, it is the editor only; see ``gui.editor_only``).
* ``xeno-cli(.exe)`` — console; the CLI the editor runs a Build with
  (``tx-build``), ``tx-selftest`` / ``tx-cache``, and the bundle's self-test.

On macOS the folder is also wrapped as ``Xenosaga-II-Translation-Editor.app``
(a real app, with its own runtime: it needs no Extractor app next to it). The
extractor's own bundle keeps its Translation editor button and second launcher.

The same modules, packages and data as ``xenosaga2-extractor.spec`` (the
editor's Build uses the kit's whole text pipeline: textpack, langpack, repack,
the family readers), minus the portable ffmpeg the extractor ships.

Build (from the kit root):
    python build.py --editor
"""
import sys
from pathlib import Path

HERE = Path(SPECPATH).resolve()
REPO = HERE.parent

PLATFORM = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")

ICON = HERE / "icon.ico"
ICON_ARG = str(ICON) if ICON.exists() else None

DATAS = [
    (str(REPO / "README.md"), "."),
    (str(REPO / "LICENSE"), "."),
]
DATAS = [(src, dst) for src, dst in DATAS if Path(src).exists()]
# DejaVu Sans and its licence: the letters a Latin-script language lacks in the game font are
# drawn from it (txtarget.BUNDLED_FONT). Required: a bundle without it fails its own self-test.
if not (REPO / "fonts" / "DejaVuSans.ttf").is_file():
    raise SystemExit("fonts/DejaVuSans.ttf is missing from the checkout: the kit's own font is required")
DATAS.append((str(REPO / "fonts"), "fonts"))

# Every module of the kit: cli.py imports them lazily and its self-test runs each one.
HIDDEN = sorted(p.stem for p in REPO.glob("*.py") if p.stem not in ("gui", "cli", "build"))

_EDITOR = ("txbackup", "txbuild", "txcache", "txcatalog", "txcodec", "txeditor_page", "txfam_exe", "txfam_txt",
           "txlangs", "txplaceholder", "txproject", "txscreens", "txserver", "txsource", "txspeakers", "txtarget",
           "coverage", "udf", "statsheet")
_missing = [m for m in _EDITOR if m not in HIDDEN]
if _missing:
    raise SystemExit("translation editor modules missing from the checkout: " + ", ".join(_missing))

# The required packages (requirements.txt), collected as in xenosaga2-extractor.spec.
import importlib.util
from PyInstaller.utils.hooks import collect_all
for _pkg in ("numpy", "fontTools", "uharfbuzz", "zstandard"):
    if importlib.util.find_spec(_pkg) is None:
        raise SystemExit(f"{_pkg} is not installed in the build environment: "
                         f"python -m pip install -r requirements.txt")
EXTRA_DATAS, EXTRA_BINARIES, EXTRA_HIDDEN = [], [], []
for _pkg in ("fontTools", "uharfbuzz", "zstandard"):
    _d, _b, _h = collect_all(_pkg)
    EXTRA_DATAS += _d
    EXTRA_BINARIES += _b
    EXTRA_HIDDEN += _h


def _analysis(entry):
    return Analysis(
        [str(REPO / entry)],
        pathex=[str(REPO)],
        binaries=EXTRA_BINARIES,
        datas=DATAS + EXTRA_DATAS,
        hiddenimports=HIDDEN + ["cli", "numpy", "fontTools", "uharfbuzz", "zstandard"] + EXTRA_HIDDEN,
        hookspath=[],
        runtime_hooks=[],
        excludes=["tkinter", "test", "unittest", "pkg_resources", "setuptools"],   # see xenosaga2-extractor.spec
        noarchive=False,
    )


ed_a = _analysis("gui.py")
cli_a = _analysis("cli.py")

ed_pyz = PYZ(ed_a.pure, ed_a.zipped_data)
cli_pyz = PYZ(cli_a.pure, cli_a.zipped_data)

ed_exe = EXE(
    ed_pyz,
    ed_a.scripts,
    [],
    exclude_binaries=True,
    name="Xenosaga-II-Translation-Editor",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=ICON_ARG,
)

# ("u", None, "OPTION") = python -u: a frozen program ignores PYTHONUNBUFFERED, so
# without it the editor's Build log stays empty until xeno-cli has finished.
cli_exe = EXE(
    cli_pyz,
    cli_a.scripts,
    [("u", None, "OPTION")],
    exclude_binaries=True,
    name="xeno-cli",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    icon=ICON_ARG,
)

coll = COLLECT(
    ed_exe,
    ed_a.binaries,
    ed_a.zipfiles,
    ed_a.datas,
    cli_exe,
    cli_a.binaries,
    cli_a.zipfiles,
    cli_a.datas,
    strip=False,
    upx=False,
    name=f"Xenosaga-II-Translation-Editor-{PLATFORM}",
)

if sys.platform == "darwin":
    ICNS = HERE / "icon.icns"
    app = BUNDLE(
        coll,
        name="Xenosaga-II-Translation-Editor.app",
        icon=str(ICNS) if ICNS.exists() else None,
        bundle_identifier="io.github.linuxjessi.xenosaga2translationeditor",
        info_plist={
            "CFBundleName": "Xenosaga II Translation Editor",
            "CFBundleDisplayName": "Xenosaga II Translation Editor",
            "NSHighResolutionCapable": True,
        },
    )
