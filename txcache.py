"""txcache.py — the translation editor's cache on disk (Episode II).

Reading every string of a disc takes several seconds (the scene scripts are
walked to tell shown text from debug prints), and pairing the USA text with
the Japanese takes about as long, so both results are kept between runs.
This module is the ONE place that decides where, how much and for how long;
``txcatalog``, ``txsource``, ``txproject`` (the whole-image checks) and
``txtarget`` (the installed-font index) store through it.

Where::

    $XS2_TX_CACHE/xs2-txeditor                 when set (a sub-folder of the folder you choose)
    ~/Library/Caches/xs2-txeditor              macOS
    %LOCALAPPDATA%\\xs2-txeditor\\Cache          Windows
    $XDG_CACHE_HOME/xs2-txeditor               elsewhere (default ~/.cache/xs2-txeditor)

Never inside the kit's own folder, and never in a folder that holds the disc
image being read: a location that is either is refused and the platform
default is used (``cache_dir``), or, for a disc folder, the entry is simply
not written (``store(avoid=...)``).

What::

    catalog-<content id>-<code stamp>.json.gz  one per disc image and kit version
    source-<key>.json.gz                       one per (USA disc, Japanese disc) pairing
    fonts-v1.json                              the installed-font index (small)
    image-check-v1.json                        which images were found to be untouched retail discs
                                               (``txproject.image_check``; small)

An entry is named by what it was made from. The content id
(``txcatalog.content_id``) is a hash over the disc's retail id (its boot
executable, overlays and tables of contents) AND the bytes of every text
object and both fonts, so a copy whose text was changed in place at the same
sizes has its own entry and never reads the retail one. The stamp is a hash
over the code of every module the rows come from, so another version of the
kit makes its own entry too. The payload repeats its kind, key and stamp and
is checked on read: a truncated or foreign file is a miss (and is removed),
never an error.

How much: entries are gzip-compressed (a catalog is about half a megabyte,
not 7). After every write the folder is pruned: catalogs made by another version of the code
go first, then anything not used for 60 days, then the least recently used
until at most 8 catalogs, 6 pairings and 300 MB remain. "Used" is the file's
modification time, which a hit refreshes, so no index file can go stale.

Only files this module names are ever deleted: ``clear`` and ``prune`` match
the patterns above (and the leftovers of an interrupted write, ``xs2tx-*.tmp``),
so pointing ``XS2_TX_CACHE`` at a folder with other things in it loses nothing.

The versions before this module kept everything in ``~/.cache/xs2-txeditor``
on every system, uncompressed and never pruned. The first run with the cache
in its usual place removes those catalogs and pairings (their format is no
longer read) and carries the two small files over (the font index and the
whole-image checks: making them again reads every installed font and every
disc image); ``clear`` removes what is left there. With ``XS2_TX_CACHE`` set
the old folder is never touched: only the folder you named is.

    python txcache.py                  where it is, what is in it
    python txcache.py --clear          delete the entries
    python cli.py tx-cache [--clear]   the same
    python txcache.py --self-test
"""
from __future__ import annotations

import gzip
import json
import os
import re
import sys
import tempfile
import time
import zlib
from pathlib import Path
from typing import Iterable, List, Optional

ROOT = Path(__file__).resolve().parent
APP = "xs2-txeditor"
ENV = "XS2_TX_CACHE"
FORMAT = 1
MAX_ENTRIES = {"catalog": 8, "source": 6}
MAX_BYTES = 300 * 1024 * 1024
MAX_AGE_DAYS = 60
TMP_AGE = 3600                       # a temp file older than this belongs to a write that died

_ENTRY = re.compile(r"^(catalog|source)-([0-9a-f]{8,64})(?:-([0-9a-f]{8,64}))?\.json\.gz$")
_PLAIN = re.compile(r"^(?:fonts|image-check)-v\d+\.json$")
_TMP = re.compile(r"^xs2tx-.*\.tmp$")
# what the versions before this module wrote into ~/.cache/xs2-txeditor
_LEGACY = re.compile(r"^(?:[0-9a-f]{40}\.json|source-[0-9a-f]{8,64}\.json|fonts-v\d+\.json|image-check\.json|"
                     r"tmp[a-z0-9_]+\.tmp)$")
# old small files whose content is still read: {old name: name here}
_LEGACY_KEPT = {"fonts-v1.json": "fonts-v1.json", "image-check.json": "image-check-v1.json"}

_checked_legacy = [False]
_legacy_override: List[Optional[Path]] = [None]      # the self-test's stand-in for ~/.cache/xs2-txeditor


def _inside(p: Path, parent: Path) -> bool:
    try:
        p.resolve().relative_to(parent.resolve())
        return True
    except (ValueError, OSError):
        return False


def default_dir() -> Path:
    home = Path.home()
    if sys.platform == "darwin":
        return home / "Library" / "Caches" / APP
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA")
        return (Path(base) if base else home / "AppData" / "Local") / APP / "Cache"
    base = os.environ.get("XDG_CACHE_HOME")
    return (Path(base) if base else home / ".cache") / APP


def legacy_dir() -> Path:
    return _legacy_override[0] or Path.home() / ".cache" / APP


def _from_env() -> Optional[Path]:
    env = os.environ.get(ENV, "").strip()
    if not env:
        return None
    p = Path(env).expanduser() / APP                # its own sub-folder: nothing of yours is beside its files
    return None if _inside(p, ROOT) else p


def cache_dir() -> Path:
    """The cache folder (not created here). ``$XS2_TX_CACHE`` wins unless it is
    inside the kit's folder, which is refused."""
    p = _from_env()
    if p is not None:
        return p
    env = os.environ.get(ENV, "").strip()
    if env:
        print(f"[txcache] {ENV}={env} is inside the kit's folder; using {default_dir()} instead", file=sys.stderr)
    return default_dir()


def _owned(name: str) -> bool:
    return bool(_ENTRY.match(name) or _PLAIN.match(name) or _TMP.match(name))


def _files(d: Path) -> List[Path]:
    try:
        return [p for p in d.iterdir() if p.is_file() and not p.is_symlink() and _owned(p.name)]
    except OSError:
        return []


def _unlink(p: Path) -> int:
    try:
        n = p.stat().st_size
        p.unlink()
        return n
    except OSError:
        return 0


def _legacy_files() -> List[Path]:
    d = legacy_dir()
    try:
        return [p for p in d.iterdir() if p.is_file() and not p.is_symlink() and _LEGACY.match(p.name)]
    except OSError:
        return []


def _drop_legacy(keep_small: bool) -> int:
    """Remove what earlier versions left in ~/.cache/xs2-txeditor (only their own
    file names; the folder goes when it is then empty). ``keep_small``: the font
    index and the image checks are carried over to the cache folder first when it
    has none. -> bytes removed."""
    d, new = legacy_dir(), cache_dir()
    try:
        same = d.exists() and d.resolve() == new.resolve()
    except OSError:
        same = False
    gone = 0
    for p in _legacy_files():
        if same and _PLAIN.match(p.name):
            continue                                   # the font index keeps its name and its format
        to = _LEGACY_KEPT.get(p.name)
        if keep_small and to and not (new / to).exists():
            try:
                new.mkdir(parents=True, exist_ok=True)
                (new / to).write_bytes(p.read_bytes())
            except OSError:
                pass
        gone += _unlink(p)
    if not same:
        try:
            d.rmdir()                                  # only when empty
        except OSError:
            pass
    return gone


def _clean_legacy() -> None:
    """Once per process, and only while the cache is in its usual place (module
    docstring): drop the old-format entries, keep the two small files."""
    if _checked_legacy[0]:
        return
    _checked_legacy[0] = True
    if _from_env() is None:
        _drop_legacy(keep_small=True)


def entry_name(kind: str, key: str, stamp: str = "") -> str:
    if kind not in MAX_ENTRIES or not re.fullmatch(r"[0-9a-f]{8,64}", key) or \
            (stamp and not re.fullmatch(r"[0-9a-f]{8,64}", stamp)):
        raise ValueError(f"not a cache entry: {kind!r} {key!r} {stamp!r}")
    return f"{kind}-{key}" + (f"-{stamp}" if stamp else "") + ".json.gz"


def load(kind: str, key: str, stamp: str = "") -> Optional[dict]:
    """The stored value, or None (absent, unreadable, or not what its name says)."""
    _clean_legacy()
    p = cache_dir() / entry_name(kind, key, stamp)
    try:
        with gzip.open(p, "rt", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict) or data.get("format") != FORMAT or data.get("kind") != kind \
                or data.get("key") != key or data.get("stamp", "") != stamp:
            raise ValueError("not this entry")
    except FileNotFoundError:
        return None
    except (OSError, ValueError, EOFError, zlib.error):
        _unlink(p)                                     # truncated, damaged or foreign: a miss, and gone
        return None
    try:
        os.utime(p, None)                              # "used now": what pruning goes by
    except OSError:
        pass
    return data.get("value")


def store(kind: str, key: str, value, stamp: str = "", avoid: Iterable[str] = ()) -> Optional[Path]:
    """Write one entry (atomically), then prune. ``avoid`` = folders the cache
    must not be in (the disc images' folders): the entry is then not written.
    Returns the file, or None when nothing was written."""
    _clean_legacy()
    d = cache_dir()
    for a in avoid:
        try:
            if d.resolve() == Path(a).resolve():
                print(f"[txcache] {d} holds a disc image; nothing is cached there (set {ENV} to "
                      f"another folder)", file=sys.stderr)
                return None
        except OSError:
            continue
    name = entry_name(kind, key, stamp)
    tmp = None
    try:
        d.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(d), prefix="xs2tx-", suffix=".tmp")
        with os.fdopen(fd, "wb") as raw:
            with gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=5, mtime=0) as gz:
                gz.write(json.dumps({"format": FORMAT, "kind": kind, "key": key, "stamp": stamp,
                                     "value": value}, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        os.replace(tmp, d / name)
        tmp = None
    except OSError as exc:
        print(f"[txcache] could not write {d / name}: {exc}", file=sys.stderr)
        return None
    finally:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    prune(keep=name)
    return d / name


def plain_path(name: str) -> Path:
    """Path of a small uncompressed file of the cache (the font index, the image checks)."""
    if not _PLAIN.match(name):
        raise ValueError(f"not a cache file name: {name!r}")
    _clean_legacy()
    return cache_dir() / name


def prune(keep: str = "", now: Optional[float] = None) -> List[str]:
    """Apply the limits (module docstring). ``keep`` = an entry just written:
    it stays, and catalogs with another code stamp go."""
    now = time.time() if now is None else now
    d = cache_dir()
    gone: List[str] = []
    stats = []
    for p in _files(d):
        try:
            st = p.stat()
        except OSError:
            continue
        stats.append((p, st.st_mtime, st.st_size))
    kept = _ENTRY.match(keep) if keep else None
    left = []
    for p, mt, size in stats:
        m = _ENTRY.match(p.name)
        drop = False
        if _TMP.match(p.name):
            drop = now - mt > TMP_AGE
        elif m:
            if p.name == keep:
                drop = False
            elif kept and m.group(1) == "catalog" == kept.group(1) and m.group(3) != kept.group(3):
                drop = True                            # made by another version of the code
            elif now - mt > MAX_AGE_DAYS * 86400:
                drop = True
        if drop:
            _unlink(p)
            gone.append(p.name)
        else:
            left.append((p, mt, size))
    for kind, most in MAX_ENTRIES.items():
        mine = sorted((x for x in left if (_ENTRY.match(x[0].name) or [None, None])[1] == kind),
                      key=lambda x: (x[0].name == keep, x[1]), reverse=True)
        for p, _mt, _size in mine[most:]:
            _unlink(p)
            gone.append(p.name)
            left = [x for x in left if x[0] != p]
    # (only the entries count: the font list, the image checks and a fresh temporary file are
    # not evicted here, so their bytes must not empty the cache of everything else)
    total = sum(x[2] for x in left if _ENTRY.match(x[0].name))
    for p, _mt, size in sorted((x for x in left if _ENTRY.match(x[0].name) and x[0].name != keep),
                               key=lambda x: x[1]):
        if total <= MAX_BYTES:
            break
        _unlink(p)
        gone.append(p.name)
        total -= size
    return gone


def info() -> dict:
    """{"path", "exists", "bytes", "entries": [{"name", "kind", "bytes", "used"}], "limits",
    "old": {"path", "files", "bytes"}} (``old``: entries of earlier versions still in
    ~/.cache/xs2-txeditor; they stay only while ``$XS2_TX_CACHE`` is set)."""
    _clean_legacy()
    d = cache_dir()
    entries = []
    for p in sorted(_files(d)):
        try:
            st = p.stat()
        except OSError:
            continue
        m = _ENTRY.match(p.name)
        entries.append({"name": p.name, "kind": m.group(1) if m else (p.name.rsplit("-v", 1)[0] if _PLAIN.match(p.name) else "temp"),
                        "bytes": st.st_size,
                        "used": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))})
    old = [p for p in _legacy_files() if not _owned(p.name) or legacy_dir().resolve() != d.resolve()]
    old_bytes = 0
    for p in old:
        try:
            old_bytes += p.stat().st_size
        except OSError:
            pass
    return {"path": str(d), "exists": d.is_dir(), "bytes": sum(e["bytes"] for e in entries),
            "entries": entries, "env": ENV, "from_env": _from_env() is not None,
            "old": {"path": str(legacy_dir()), "files": len(old), "bytes": old_bytes},
            "limits": {"catalogs": MAX_ENTRIES["catalog"], "pairings": MAX_ENTRIES["source"],
                       "megabytes": MAX_BYTES // (1024 * 1024), "days": MAX_AGE_DAYS}}


def clear() -> dict:
    """Delete this module's files (nothing else in the folder) and, while the
    cache is in its usual place, the entries earlier versions left in
    ~/.cache/xs2-txeditor. -> {"removed", "bytes", "path"}"""
    d = cache_dir()
    n = b = 0
    for p in _files(d):
        size = _unlink(p)
        if size or not p.exists():
            n += 1
            b += size
    try:
        d.rmdir()                                      # only when now empty
    except OSError:
        pass
    old = old_bytes = 0
    if _from_env() is None:
        old = len(_legacy_files())
        old_bytes = _drop_legacy(keep_small=False)
        old -= len(_legacy_files())
        _checked_legacy[0] = True
    return {"removed": n + old, "bytes": b + old_bytes, "path": str(d)}


def describe() -> str:
    i = info()
    lines = [f"cache folder: {i['path']}" + ("  (from $" + ENV + ")" if i["from_env"] else "")
             + ("" if i["exists"] else "  (not created yet)"),
             f"{len(i['entries'])} file(s), {i['bytes'] / 1e6:.1f} MB; kept: at most {i['limits']['catalogs']} disc "
             f"images, {i['limits']['pairings']} pairings, {i['limits']['megabytes']} MB, {i['limits']['days']} days "
             f"unused"]
    for e in i["entries"]:
        lines.append(f"  {e['bytes'] / 1e6:7.1f} MB  {e['used']}  {e['name']}")
    if i["old"]["files"]:
        lines.append(f"{i['old']['files']} file(s), {i['old']['bytes'] / 1e6:.1f} MB, of earlier versions in "
                     f"{i['old']['path']} (no longer read; left alone while ${ENV} is set)")
    return "\n".join(lines)


# ---------------------------------------------------------------------------

def selftest() -> int:
    ok = True

    def check(cond, what):
        nonlocal ok
        print(("ok   " if cond else "FAIL ") + what)
        ok = ok and bool(cond)

    old_env = os.environ.get(ENV)
    top = Path(tempfile.mkdtemp(prefix="xs2tx-cache-test-"))
    was_checked, was_legacy = _checked_legacy[0], _legacy_override[0]
    _checked_legacy[0] = True                          # the test never touches the real old folder
    _legacy_override[0] = top / "old-none"
    real_default = globals()["default_dir"]
    import contextlib
    import io
    said = io.StringIO()                               # what the two refusals below print to stderr
    try:
        os.environ[ENV] = str(ROOT / "cache-inside-kit")
        with contextlib.redirect_stderr(said):
            inside = cache_dir()
        check(inside == default_dir() and "inside the kit's folder" in said.getvalue(),
              "a location inside the kit's folder is refused, and says so")
        os.environ[ENV] = str(top)
        check(cache_dir() == top / APP, f"${ENV} names the folder (the cache is its {APP} sub-folder)")
        tmp = top / APP
        tmp.mkdir()
        a, b = "a" * 40, "b" * 40
        s1, s2 = "1" * 16, "2" * 16
        check(load("catalog", a, s1) is None, "absent entry: a miss")
        p = store("catalog", a, {"rows": [1, 2, 3], "é": "œ"}, s1)
        check(p is not None and p.name == f"catalog-{a}-{s1}.json.gz" and load("catalog", a, s1) == {"rows": [1, 2, 3], "é": "œ"},
              "store / load round trip (gzip)")
        check(load("catalog", b, s1) is None and load("catalog", a, s2) is None,
              "another disc image or another code stamp never reads this entry")
        (tmp / f"catalog-{b}-{s1}.json.gz").write_bytes(p.read_bytes())
        check(load("catalog", b, s1) is None and not (tmp / f"catalog-{b}-{s1}.json.gz").exists(),
              "an entry whose payload is another's is a miss, and removed")
        (tmp / f"catalog-{b}-{s1}.json.gz").write_bytes(p.read_bytes()[:40])
        check(load("catalog", b, s1) is None and not (tmp / f"catalog-{b}-{s1}.json.gz").exists(),
              "a truncated entry is a miss, and removed")
        good = p.read_bytes()
        (tmp / f"catalog-{b}-{s1}.json.gz").write_bytes(good[:20] + bytes(x ^ 0x5A for x in good[20:60]) + good[60:])
        check(load("catalog", b, s1) is None and not (tmp / f"catalog-{b}-{s1}.json.gz").exists(),
              "an entry with a damaged stream is a miss, and removed")
        store("catalog", a, {"v": 2}, s2)
        check(not (tmp / f"catalog-{a}-{s1}.json.gz").exists() and load("catalog", a, s2) == {"v": 2},
              "a catalog made by another version of the code is pruned when the new one is written")
        t0 = time.time() - 1000
        for k in range(8):
            (tmp / entry_name("source", f"{k:040x}")).write_bytes(b"x" * 10)
            os.utime(tmp / entry_name("source", f"{k:040x}"), (t0 + k, t0 + k))
        prune()
        left = sorted(x.name for x in tmp.iterdir() if x.name.startswith("source-"))
        check(len(left) == MAX_ENTRIES["source"] and entry_name("source", f"{0:040x}") not in left
              and entry_name("source", f"{7:040x}") in left, "the least recently used pairings go first (6 kept)")
        prune(keep=f"catalog-{a}-{s2}.json.gz", now=time.time() + (MAX_AGE_DAYS + 1) * 86400)
        check(not [x for x in tmp.iterdir() if x.name.startswith("source-")], "entries unused for 60 days go")
        other = tmp / "my-notes.txt"
        other.write_text("keep me")
        (tmp / "sub").mkdir()
        (tmp / "sub" / f"catalog-{a}-{s1}.json.gz").write_text("x")
        store("catalog", a, {"v": 3}, s2)
        plain_path("fonts-v1.json").write_text("[]")
        i = info()
        check(i["path"] == str(tmp) and {e["kind"] for e in i["entries"]} == {"catalog", "fonts"} and i["bytes"] > 0,
              "info lists this module's files and their size")
        r = clear()
        check(r["removed"] == 2 and other.read_text() == "keep me" and (tmp / "sub" / f"catalog-{a}-{s1}.json.gz").exists(),
              "clear removes this module's files only (a stranger's file and a sub-folder stay)")
        with contextlib.redirect_stderr(said):
            beside = store("catalog", a, {"v": 4}, s2, avoid=[str(tmp)])
        check(beside is None and "holds a disc image" in said.getvalue(),
              "a folder that holds a disc image is not written to, and says so")
        try:
            entry_name("catalog", "../../etc", "")
            check(False, "a key that is not a hash is refused")
        except ValueError:
            check(True, "a key that is not a hash is refused")
        # what the earlier versions left in ~/.cache/xs2-txeditor (a stand-in folder here)
        old = top / "old"
        old.mkdir()
        _legacy_override[0] = old
        for name, body in ((a + ".json", "{}"), ("source-" + b + ".json", "{}"), ("fonts-v1.json", '{"f": 1}'),
                           ("image-check.json", '{"i": 1}'), ("mine.txt", "keep")):
            (old / name).write_text(body)
        _checked_legacy[0] = False
        load("catalog", a, s1)
        check(sorted(x.name for x in old.iterdir()) == sorted([a + ".json", "source-" + b + ".json", "fonts-v1.json",
                                                               "image-check.json", "mine.txt"]),
              f"with ${ENV} set the old folder is left alone")
        i = info()
        r = clear()
        check(i["old"]["files"] == 4 and i["old"]["path"] == str(old) and len(list(old.iterdir())) == 5,
              "info counts the old entries; clear does not touch them either")
        new = top / "usual" / APP
        os.environ.pop(ENV, None)
        globals()["default_dir"] = lambda: new
        _checked_legacy[0] = False
        load("catalog", a, s1)
        check([x.name for x in old.iterdir()] == ["mine.txt"]
              and json.loads((new / "fonts-v1.json").read_text()) == {"f": 1}
              and json.loads((new / "image-check-v1.json").read_text()) == {"i": 1},
              "in its usual place: old catalogs and pairings are removed, the font index and the image checks "
              "are carried over, a stranger's file stays")
        (old / (a + ".json")).write_text("{}")
        r = clear()
        check(r["removed"] == 3 and [x.name for x in old.iterdir()] == ["mine.txt"] and not new.exists(),
              "in its usual place, clear also removes old entries")
    finally:
        globals()["default_dir"] = real_default
        _checked_legacy[0], _legacy_override[0] = was_checked, was_legacy
        if old_env is None:
            os.environ.pop(ENV, None)
        else:
            os.environ[ENV] = old_env
        import shutil
        shutil.rmtree(top, ignore_errors=True)
    print("selftest", "passed" if ok else "FAILED")
    return 0 if ok else 1


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--clear", action="store_true", help="delete the cache's entries")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return selftest()
    if a.clear:
        r = clear()
        print(f"removed {r['removed']} file(s), {r['bytes'] / 1e6:.1f} MB, from {r['path']}")
        return 0
    print(describe())
    return 0


if __name__ == "__main__":
    sys.exit(main())
