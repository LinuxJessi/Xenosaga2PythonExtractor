# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec — Xenosaga Episode II Python Extractor (release build).

The same shape as the Episode I and III kits: a one-folder bundle where a
single ``COLLECT`` puts BOTH binaries side by side, so the GUI always finds
its engine next to itself. Output goes under ``packaging/dist/`` (``build.py``
passes the paths), named for the platform so builds can coexist:

    packaging/dist/Xenosaga-II-Extractor-windows/   (built on Windows)
      Xenosaga-II-Extractor.exe     windowed launcher: the local web GUI
      Xenosaga-II-Translation-Editor.exe   the same GUI, opened on the translation editor
      xeno-cli.exe                  console: the CLI the GUI shells out to
      _internal/                    shared runtime

    packaging/dist/Xenosaga-II-Extractor.app        (built on macOS: double-click)
    packaging/dist/Xenosaga-II-Extractor-macos/     (same build, bare folder)

The Translation Editor is also its own download, built from
``translation-editor.spec`` (``python build.py --editor``).

Every top-level module of the kit is bundled as a hidden import, found by
listing the repository, so a module added later (and imported lazily by
cli.py) is never left out of a release.

AV-friendliness, as in the sibling kits: one-folder rather than one-file (no
unpacking to a temp dir at launch), ``upx=False``, the GUI without a console
window and the CLI with one.

PyInstaller does not cross-compile: run it on the OS you want binaries for.

Build (from the kit root):
    python -m pip install pyinstaller
    python build.py --clean
"""
import sys
from pathlib import Path

HERE = Path(SPECPATH).resolve()
REPO = HERE.parent

PLATFORM = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")

ICON = HERE / "icon.ico"
ICON_ARG = str(ICON) if ICON.exists() else None

# README/LICENSE ride along so the unpacked folder explains itself.
DATAS = [
    (str(REPO / "README.md"), "."),
    (str(REPO / "LICENSE"), "."),
    (str(HERE / "tools" / "TOOLS.txt"), "tools"),
]
DATAS = [(src, dst) for src, dst in DATAS if Path(src).exists()]
# DejaVu Sans and its licence: the letters a Latin-script language lacks in the game font are
# drawn from it (txtarget.BUNDLED_FONT). Required: a bundle without it fails its own self-test.
if not (REPO / "fonts" / "DejaVuSans.ttf").is_file():
    raise SystemExit("fonts/DejaVuSans.ttf is missing from the checkout: the kit's own font is required")
DATAS.append((str(REPO / "fonts"), "fonts"))

# A portable ffmpeg dropped into packaging/tools/ (the release workflow
# downloads one per OS) lands in the bundle under tools/, where toolfind.py
# looks before PATH.
FFMPEG = HERE / "tools" / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
BINARIES = [(str(FFMPEG), "tools")] if FFMPEG.exists() else []

# Every module of the kit (cli.py imports several of them lazily, inside the
# command functions; listing them all keeps a release complete).
HIDDEN = sorted(p.stem for p in REPO.glob("*.py") if p.stem not in ("gui", "cli", "build"))

# The translation editor's modules are imported lazily by gui.py and cli.py,
# so a checkout without them would still build; stop instead of shipping a
# release whose editor fails on first use.
_EDITOR = ("txbackup", "txbuild", "txcache", "txcatalog", "txcodec", "txeditor_page", "txfam_exe", "txfam_txt",
           "txlangs", "txplaceholder", "txproject", "txscreens", "txserver", "txsource", "txspeakers", "txtarget",
           "coverage", "udf", "statsheet")
_missing = [m for m in _EDITOR if m not in HIDDEN]
if _missing:
    raise SystemExit("translation editor modules missing from the checkout: " + ", ".join(_missing))

# The required packages (requirements.txt). numpy is found through the kit's
# imports; fontTools and uharfbuzz are imported lazily by glyphs.py, and zstandard
# by playtest.py (PCSX2 save states), so they are collected whole: fontTools loads
# its table modules by name at run time; uharfbuzz and zstandard are compiled extensions.
# A package missing from the build environment would leave a bundle that fails
# only when a translator first uses it, so the build stops here instead.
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
        binaries=BINARIES + EXTRA_BINARIES,
        datas=DATAS + EXTRA_DATAS,
        hiddenimports=HIDDEN + ["cli", "numpy", "fontTools", "uharfbuzz", "zstandard"] + EXTRA_HIDDEN,
        hookspath=[],
        runtime_hooks=[],
        # pkg_resources/setuptools: not used by the kit; with Apple's Python 3.9 PyInstaller
        # pulls pkg_resources in and its start-up hook dies on a missing "appdirs"
        excludes=["tkinter", "test", "unittest", "pkg_resources", "setuptools"],
        noarchive=False,
    )


gui_a = _analysis("gui.py")
cli_a = _analysis("cli.py")

gui_pyz = PYZ(gui_a.pure, gui_a.zipped_data)
cli_pyz = PYZ(cli_a.pure, cli_a.zipped_data)

gui_exe = EXE(
    gui_pyz,
    gui_a.scripts,
    [],
    exclude_binaries=True,
    name="Xenosaga-II-Extractor",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=ICON_ARG,
)

# The translation editor on its own: the same program as the GUI under a
# second name. gui.py opens the editor page first when its executable is
# called this (or is given --editor), so translators never pass through the
# extractor cards. Same PYZ and scripts: it costs one small launcher file.
tr_exe = EXE(
    gui_pyz,
    gui_a.scripts,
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
# without it the window's Build log stays empty until xeno-cli has finished.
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
    gui_exe,
    gui_a.binaries,
    gui_a.zipfiles,
    gui_a.datas,
    tr_exe,
    cli_exe,
    cli_a.binaries,
    cli_a.zipfiles,
    cli_a.datas,
    strip=False,
    upx=False,
    name=f"Xenosaga-II-Extractor-{PLATFORM}",
)

# macOS: also wrap the folder into a double-clickable .app. Both executables
# end up in Contents/MacOS/, so the GUI's sibling lookup for xeno-cli still
# resolves. PyInstaller ad-hoc-signs the bundle; a downloaded copy needs
# right-click -> Open once (unsigned developer).
if sys.platform == "darwin":
    ICNS = HERE / "icon.icns"
    app = BUNDLE(
        coll,
        name="Xenosaga-II-Extractor.app",
        icon=str(ICNS) if ICNS.exists() else None,
        bundle_identifier="io.github.linuxjessi.xenosaga2extractor",
        info_plist={
            "CFBundleName": "Xenosaga II Extractor",
            "CFBundleDisplayName": "Xenosaga II Extractor",
            "NSHighResolutionCapable": True,
        },
    )
