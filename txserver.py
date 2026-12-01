"""txserver.py — server side of the translation editor page (/editor, /tx/*).

gui.Handler delegates here before its own routes:

    if txserver.handle_get(self, url.path, url.query): return
    if txserver.handle_post(self, url.path, body_bytes, content_type): return

Both return False for any path that is not ``/editor`` or under ``/tx/``.
They answer through the handler's own ``_send`` / ``_send_json``.

Reads (catalog, checks, previews) run in-process because they are fast
and read-only. Writes go to two places only: the project JSON the
translator picked (atomic temp + rename) and, for Build, gui's existing
``/run/tx-build`` Job which shells out to ``cli.py tx-build`` like every
other card, so the CLI and the GUI keep one code path for ISO writes.

Safety: a per-launch token (``TOKEN``) is baked into the served page and
every POST must carry it in ``X-TX-Token``; requests whose Host header is
not the loopback address are refused, so another web page in the same
browser cannot drive the editor (or overwrite a project) by guessing the
port. Game text is never interpolated into HTML here; the page inserts
it with textContent.

Development: with ``TX_FAKE=1`` in the environment, ``/tx/catalog``
serves a tiny built-in catalog (and ``/tx/check`` / ``/tx/preview`` fall
back to a minimal token checker and plain textpack encoding when txcodec
is not importable), so the page can be exercised before the family
readers exist. Never set it for real work.

    python3 txserver.py selftest [--iso RETAIL]     # headless route test
    PORT=8932 python3 txserver.py serve              # page alone, no gui.py
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import sys
import threading
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import parse_qs, quote

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import txproject  # noqa: E402
import txbackup  # noqa: E402

TOKEN = secrets.token_hex(16)
FAKE = os.environ.get("TX_FAKE") == "1"
try:
    import txcodec as tc  # noqa: E402
except ImportError:          # TX_FAKE=1 may run before the codec is importable (see the module notes)
    if not FAKE:
        raise
    tc = None
MAX_BODY = 64 * 1024 * 1024

_LOCK = threading.Lock()
_CATALOGS: Dict[tuple, dict] = {}       # (iso path, mtime) -> catalog + index


# ---------------------------------------------------------------------------
# catalog
# ---------------------------------------------------------------------------

FAKE_ROWS = [
    {"id": "txt:0:cf/en/fake.sbl:0001", "fam": "txt", "cat": "Dialogue — field", "grp": "sc1010", "ord": 1,
     "src": "[Canaan]What is this thing?", "ctx": "Canaan", "px_kind": "window",
     "font": "field", "ctl": "us", "measure": "font1", "px": 410, "lim": None, "lock": None, "hide": None},
    {"id": "txt:0:cf/en/fake.sbl:0002", "fam": "txt", "cat": "Dialogue — field", "grp": "sc1010", "ord": 2,
     "src": "[chaos]It's a save point.", "ctx": "chaos", "px_kind": "window",
     "font": "field", "ctl": "us", "measure": "font1", "px": 410, "lim": None, "lock": None, "hide": None},
    {"id": "txt:0:cf/en/fake2.sbl:0001", "fam": "txt", "cat": "Dialogue — field", "grp": "sc1020", "ord": 1,
     "src": "[chaos]It's a save point.", "ctx": "chaos", "px_kind": "window",
     "font": "field", "ctl": "us", "measure": "font1", "px": 410, "lim": None, "lock": None, "hide": None},
    {"id": "txt:0:cf/en/fake2.sbl:0000", "fam": "txt", "cat": "Script resources", "grp": "sc1020", "ord": 2,
     "src": "ce000_062", "ctx": "", "font": "field", "ctl": "us", "measure": None, "px": None,
     "lim": None, "lock": None, "hide": "not shown: no script passes it to a text native"},
    {"id": "txt:0:yosikawa/MainMenu.txd:0066", "fam": "txt", "cat": "Menus", "grp": "MainMenu.txd", "ord": 66,
     "src": "$zoom13;Required C.Pt: %d", "ctx": "",
     "font": "field", "ctl": "us", "measure": "font1", "px": None, "lim": None, "lock": None, "hide": None},
    {"id": "txt:0:yosikawa/Tutorial.txd:0001", "fam": "txt", "cat": "Skill tutorial", "grp": "Tutorial.txd", "ord": 1,
     "src": "%p", "ctx": "", "font": "field", "ctl": "us", "measure": "font1", "px": None, "lim": None,
     "lock": "a tutorial command, not text (the game runs it)", "hide": "tutorial command"},
    {"id": "exe:BOOT:0068b678", "fam": "exe", "cat": "Program text", "grp": "Boot program (saves, shops, status)",
     "ord": 0, "src": "Saving...", "ctx": "", "font": "field", "ctl": "exe", "measure": "font1",
     "px": None, "lim": 15, "lock": None, "hide": None},
    {"id": "exe:BOOT:00a83180", "fam": "exe", "cat": "Program text", "grp": "Title screen and memory card (OV02)",
     "ord": 1, "src": "⟦19⟧⟦03⟧Start game?\nYes", "ctx": "", "font": "field", "ctl": "exe",
     "measure": "font1", "px": None, "lim": 71, "lock": None, "hide": None},
] + [
    {"id": f"txt:0:cf/en/fake3.sbl:{i:04d}", "fam": "txt", "cat": "Dialogue — cutscenes", "grp": "sc2010",
     "ord": i, "src": f"[KOS-MOS]Line {i}: target acquired.", "ctx": "KOS-MOS", "font": "field", "px_kind": "widest",
     "ctl": "us", "measure": "font0", "px": 454, "lim": None, "lock": None, "hide": None}
    for i in range(240)
]


def _fake_catalog() -> dict:
    from txcatalog import aggregate, build_tree
    rows = aggregate([[dict(r) for r in FAKE_ROWS]], log=lambda m: None)
    return {"rows": rows, "cats": build_tree(rows), "retail_id": "fake",
            "notes": ["TX_FAKE=1: built-in sample catalog, not the disc"]}


# Locks (F44). ``_LOCK`` guards the in-memory tables only: it is never held while
# a disc is read, a catalog is built, a font is loaded or JSON is written. Cold
# work runs in ``_single_flight``: one build per key, the other requests for
# that key wait for it, requests for anything else (another disc, a save, a
# project read) go on. Saves and project I/O take ``_PROJECT_LOCK`` alone.
class _Flight:
    __slots__ = ("done", "value", "error")

    def __init__(self):
        self.done = threading.Event()
        self.value = None
        self.error: Optional[BaseException] = None


_FLIGHTS: Dict[tuple, _Flight] = {}


def _single_flight(key: tuple, fn):
    """``fn()`` once per ``key`` at a time: a second caller with the same key
    waits for the first one's result (or its error); other keys never wait."""
    with _LOCK:
        f = _FLIGHTS.get(key)
        owner = f is None
        if owner:
            f = _FLIGHTS[key] = _Flight()
    if not owner:
        f.done.wait()
        if f.error is not None:
            raise f.error
        return f.value
    try:
        f.value = fn()
        return f.value
    except BaseException as exc:
        f.error = exc
        raise
    finally:
        with _LOCK:
            _FLIGHTS.pop(key, None)
        f.done.set()


def _build_catalog(path: str) -> dict:
    """The catalog builder (txcatalog.build_catalog; the self-test swaps in a slow fake)."""
    import txcatalog
    return txcatalog.build_catalog(path)


def get_catalog(iso: str) -> dict:
    """Catalog for ``iso``, cached in memory per (path, mtime). A cold build
    holds no lock another request needs (see ``_single_flight``)."""
    if FAKE:
        key = ("<fake>", 0)
    else:
        p = Path(iso).expanduser()
        if not p.is_file():
            raise FileNotFoundError(f"no such ISO: {iso}")
        key = (str(p.resolve()), p.stat().st_mtime_ns)
    with _LOCK:
        for old in [k for k in _CATALOGS if k[0] == key[0] and k != key]:
            del _CATALOGS[old]              # the same path, changed on disk since: superseded
            _LENGTH_GUIDES.pop(old[0], None)
        cat = _CATALOGS.get(key)
    if cat is not None:
        return cat

    def build() -> dict:
        with _LOCK:
            done = _CATALOGS.get(key)
        if done is not None:                # built by a flight that ended meanwhile
            return done
        c = _fake_catalog() if FAKE else _build_catalog(key[0])
        c["_index"] = {r["id"]: r for r in c["rows"]}
        c["_iso"] = key[0] if not FAKE else iso
        # one id per read of this file state: both wire parts carry it (the page refuses
        # hidden rows that belong to another read of the disc)
        c["_rev"] = hashlib.sha1(repr(key).encode("utf-8")).hexdigest()[:16]
        _decorate_start(c)
        c["_wire_lock"] = threading.Lock()
        with _LOCK:
            _CATALOGS[key] = c
        if not FAKE:
            threading.Thread(target=_warm_families, args=(key[0],), daemon=True).start()
        return c
    return _single_flight(("catalog",) + key, build)


def _decorate_start(cat: dict) -> None:
    """The start-up screens (txscreens): each row on one gets ``screen``, each
    row drawn with the small header font gets ``small_font``, and the page's
    "Start of the game" table goes with the catalog (``_start``). No family
    reader is changed; a failure here leaves the catalog as it was."""
    try:
        import txscreens
        txscreens.decorate(cat["rows"])
        cat["_start"] = txscreens.wire(cat["rows"])
    except Exception as exc:
        cat["_start"] = None
        print(f"txserver: start-of-game table not built: {type(exc).__name__}: {exc}", file=sys.stderr)


def _warm_families(iso: str) -> None:
    """Load the family readers' rows in the background (the catalog may come
    from the disk cache), so the first per-row family check is instant."""
    import importlib
    import txcatalog
    for name in txcatalog.FAMILIES:
        try:
            importlib.import_module(name).validate({}, iso)
        except Exception:
            pass
    try:                    # measuring every original line takes seconds: not on the first typed line
        _length_guides(iso)
    except Exception:
        pass


def catalog_part_bytes(cat: dict, part: str, gz: bool) -> bytes:
    """JSON bytes of one compact part ("main" = visible rows plus the tree and
    notes, "hidden" = rows hidden by default), built once per catalog and kept
    with it, raw and gzipped."""
    import gzip
    import txcatalog
    with cat.setdefault("_wire_lock", threading.Lock()):     # this catalog's own lock, not _LOCK
        cache = cat.setdefault("_wire", {})
        key = (part, gz)
        if key not in cache:
            raw = cache.get((part, False))
            if raw is None:
                payload = txcatalog.compact(cat["rows"], part)
                payload["rev"] = cat.get("_rev", "")
                if part == "main":
                    payload.update({"cats": cat["cats"], "retail_id": cat.get("retail_id", ""),
                                    "build": "us" if FAKE or tc is None else tc.build_of(cat.get("_iso") or ""),
                                    "notes": cat.get("notes", []), "fake": FAKE,
                                    "start": cat.get("_start"),
                                    "total": len(cat["rows"])})
                raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                cache[(part, False)] = raw
            if gz:
                cache[key] = gzip.compress(raw, 6)
        return cache[key]


def _current() -> Optional[dict]:
    """The catalog of a request that names no disc: the ONE catalog this
    server has loaded. With two discs open (two tabs on different discs)
    there is no "current" one: the request must name its disc, and is refused
    (LookupError -> 404) rather than answered from the other tab's disc."""
    with _LOCK:
        cats = list(_CATALOGS.values())
    if len(cats) > 1:
        raise LookupError("two discs are open in this editor; the request must name its disc (iso)")
    return cats[0] if cats else None


def _sole_iso() -> Optional[str]:
    """The image of the ONE catalog this server has loaded (None with none or
    several): what a request that names no disc is about."""
    with _LOCK:
        cats = list(_CATALOGS.values())
    return (str(cats[0].get("_iso") or "") or None) if len(cats) == 1 else None


def _rows_for(body: dict) -> dict:
    """Catalog of the request's ``iso`` (the page always sends it), else the
    only one loaded (``_current``). The catalog carries its own image path in
    ``_iso``, so a check never mixes one image's rows with another's fonts."""
    iso = body.get("iso")
    if iso:
        return get_catalog(iso)
    cat = _current()
    if cat is None:
        raise LookupError("no catalog loaded yet; open a retail ISO first")
    return cat


# ---------------------------------------------------------------------------
# disc detection (the editor's step 1 picker)
# ---------------------------------------------------------------------------

# txproject.retail_id of the untouched Xenosaga Episode II images. Each was checked against
# the whole-image CRC32 its archive records (txproject.RETAIL_IMAGES, which also holds the
# sizes and CRCs): USA Disc 1 D7485A6C, USA Disc 2 7EA27985, Japan Disc 1 398EAEF1,
# Japan Disc 2 0F55C58F. A Japan disc is a source disc (Advanced → translate
# from Japanese) or a base disc with the limits in docs/TRANSLATION-EDITOR.md.
KNOWN_RETAIL_IDS = set(txproject.RETAIL_IMAGES)
_DISC_INFO: Dict[tuple, dict] = {}
# The retail id covers the executables, overlays and TOC only, so a texture mod
# (an in-place, same-length change) keeps it (F54). ``detect_discs`` also checks
# the whole image against the archive CRC32 (txproject.image_check: read once per
# file state, then cached on disk); it waits up to DETECT_WAIT seconds in all and
# lists a disc still being read as "checking" (a later /tx/detect has the answer).
DETECT_WAIT = 20.0


class _ImageJob:
    """One waiting or running whole-image read (``join`` waits for its end)."""
    __slots__ = ("path", "rid", "done")

    def __init__(self, path: str, rid: str):
        self.path, self.rid, self.done = path, rid, threading.Event()

    def join(self, timeout: Optional[float] = None) -> None:
        self.done.wait(timeout)

    def is_alive(self) -> bool:
        return not self.done.is_set()


# R13: the reads run one at a time on one worker (four discs side by side are about
# 18 GB; read at once they seek against each other on a USB or spinning disk). The
# disc asked for first (``first``) goes to the front of the queue.
_IMAGE_JOBS: Dict[str, _ImageJob] = {}
_IMAGE_ERRORS: Dict[str, str] = {}
_IMAGE_QUEUE: List[_ImageJob] = []
_IMAGE_WORKER: List[threading.Thread] = []


def _image_worker() -> None:
    while True:
        with _LOCK:
            if not _IMAGE_QUEUE:
                _IMAGE_WORKER.clear()
                return
            job = _IMAGE_QUEUE.pop(0)
        try:
            txproject.image_check(job.path, job.rid)
            _IMAGE_ERRORS.pop(job.path, None)
        except Exception as exc:     # say so (the next detect tries again)
            _IMAGE_ERRORS[job.path] = f"{type(exc).__name__}: {exc}"
        finally:
            with _LOCK:
                if _IMAGE_JOBS.get(job.path) is job:
                    del _IMAGE_JOBS[job.path]
            job.done.set()


def _image_job(path: str, rid: str, first: bool = False) -> Optional[_ImageJob]:
    """The queued or running read of ``path`` for txproject.image_check (one per
    path; None when the answer is already known)."""
    if txproject.cached_image_check(path) is not None:
        return None
    with _LOCK:
        job = _IMAGE_JOBS.get(path)
        if job is None or not job.is_alive():
            job = _IMAGE_JOBS[path] = _ImageJob(path, rid)
            _IMAGE_QUEUE.append(job)
        if first and job in _IMAGE_QUEUE:
            _IMAGE_QUEUE.remove(job)
            _IMAGE_QUEUE.insert(0, job)
        if not _IMAGE_WORKER:
            t = threading.Thread(target=_image_worker, daemon=True, name="xs2-image-check")
            _IMAGE_WORKER.append(t)
            t.start()
    return job


def _image_state(path: str) -> dict:
    """{"state": "retail" | "modified" | "unknown" | "checking" | "error", "message"}."""
    got = txproject.cached_image_check(path)
    if got is not None:
        return got
    with _LOCK:
        running = path in _IMAGE_JOBS
    if not running and path in _IMAGE_ERRORS:
        return {"state": "error", "message": f"its retail id matches, but the whole image could not be read "
                                            f"to compare it with the retail disc, so it is not known to be "
                                            f"untouched ({_IMAGE_ERRORS[path]})"}
    return {"state": "checking", "message": "reading the whole image to compare it with the retail disc"}


def _disc_info(path: str) -> dict:
    """{"xs1": bool (an image this editor reads; the key keeps Episode I's name), "rid": str}
    for one .iso, cached per (path, size, mtime, inode)."""
    st = os.stat(path)
    key = (path, st.st_size, st.st_mtime_ns, st.st_ino)
    info = _DISC_INFO.get(key)
    if info is None:
        info = {"xs1": False, "rid": ""}
        try:
            from iso9660 import IsoImage
            iso = IsoImage(path)
            try:
                elf = iso.boot_elf_name() or ""
            finally:
                iso.close()
            if elf.upper() in txproject.BOOT_ELFS:
                info["xs1"] = True
                info["rid"] = txproject.retail_id(path)
        except Exception:
            pass
        _DISC_INFO[key] = info
    return info


def detect_discs(first: str = "") -> List[dict]:
    """Xenosaga Episode II images in the usual places, the untouched
    retail image(s) first: [{"path", "retail": bool}]. Other games and
    discs are left out (gui.detect_isos keeps the first ten .iso of any
    kind, which can push the right disc off its list)."""
    import gui
    cands: list = []
    for root, depth in ((gui.ROOT.parent, 2), (Path.home() / "Downloads", 2),
                        (Path.home() / "Desktop", 3), (Path.home() / "Documents", 3)):
        try:
            if root.is_dir():
                gui._walk_for_isos(root, depth, 400, cands)
        except OSError:
            continue
    out, seen = [], set()
    for p in cands:
        s = str(p)
        if s in seen:
            continue
        seen.add(s)
        try:
            info = _disc_info(s)
        except OSError:
            continue
        if info["xs1"]:
            out.append({"path": s, "rid": info["rid"]})
    return _classify_discs(out, DETECT_WAIT, first)


def _classify_discs(out: List[dict], wait: float, first: str = "") -> List[dict]:
    """[{"path", "rid"}] -> [{"path", "retail", "content", "note", "build"}], the retail
    ones first (``build`` = "USA Disc 1" … for an image with a retail id, else ""); waits up to ``wait`` s in all for the whole-image reads (F54). The
    reads are queued one at a time, ``first`` (a path: the disc the page has
    chosen) ahead of the others."""
    import time
    deadline = time.monotonic() + wait
    order = sorted(out, key=lambda d: d["path"] != first)
    jobs = [(d, _image_job(d["path"], d["rid"], d["path"] == first)) for d in order
            if d["rid"] in KNOWN_RETAIL_IDS]
    for d, t in jobs:
        if t is not None:
            t.join(max(0.0, deadline - time.monotonic()))
    for d in out:
        rid = d.pop("rid")
        if rid not in KNOWN_RETAIL_IDS:
            d.update(retail=False, content="changed", build="",
                     note="a changed copy: its executables or table of contents are not the retail ones")
            continue
        ic = _image_state(d["path"])
        # "checking" and "error": listed by its retail id (a slow or failing disk must not
        # hide the real disc); the page asks again for the answer. Only "retail" was
        # confirmed by the whole-image read; the page marks only that one as untouched
        d.update(retail=ic["state"] != "modified", content=ic["state"], note=ic.get("message", ""),
                 confirmed=ic["state"] == "retail", build=txproject.RETAIL_IMAGES[rid][2])
    # the retail ones first, and among them USA before Japan (the usual base), Disc 1 before
    # Disc 2: the page shows each disc's build next to its file name, whatever the file is called
    out.sort(key=lambda d: (not d["retail"], not d["build"].startswith("USA"), d["build"]))
    return out


# ---------------------------------------------------------------------------
# checks and previews
# ---------------------------------------------------------------------------

_FONTS: Dict[str, dict] = {}


def _txcodec():
    try:
        import txcodec
        return txcodec
    except ImportError:
        if FAKE:
            return None
        raise


def _fonts(iso: str) -> dict:
    tc = _txcodec()
    if tc is not None:
        return tc.load_fonts(iso)
    return {}


_FAKE_TOK = re.compile(r"(?:⟦[0-9A-Fa-f]{2}⟧)+|\$[A-Za-z][^;$\n]{0,40};|%[-+0-9.]*[dsxXcp]|&\d\d")


def _fake_check(text: str, row: dict) -> dict:
    errors, warnings = [], []
    a, b = Counter(_FAKE_TOK.findall(row["src"])), Counter(_FAKE_TOK.findall(text))
    if a != b:
        missing = list((a - b).elements())
        extra = list((b - a).elements())
        hard = any(t.startswith(("⟦", "$", "&")) for t in missing + extra)
        msg = f"protected tokens differ (missing {missing}, extra {extra})"
        (errors if hard else warnings).append(msg)
    nbytes = len(text.encode("utf-8"))
    if row.get("lim") is not None and nbytes > row["lim"]:
        errors.append(f"{nbytes} bytes > limit {row['lim']}")
    return {"ok": not errors, "errors": errors, "warnings": warnings + ["(TX_FAKE check)"],
            "nbytes": nbytes, "px": None}


def _face(row: dict) -> str:
    """The face a row is drawn with: its width face (font0 for movies and
    cutscene lines, font1 for everything else)."""
    f = row.get("face") or row.get("measure")
    return f if f in ("font0", "font1") else "font1"


_CODE_RE = re.compile(r"⟦[0-9A-Fa-f]{2}⟧")


def _small_font_note(row: dict, text: str) -> Optional[str]:
    """The header-font warning (txscreens.HEADER_FACE): that font has Latin
    letters and digits only, so any other letter in the text shows blank."""
    note = row.get("small_font")
    if not note or text == row.get("src"):
        return None
    plain = _CODE_RE.sub("", text)
    return note if any(ord(c) > 0x7E for c in plain) else None


END_MARK = "\u00a1\u00fc"      # ¡ü: EUC-JP A1FC (●), the mark at the end of many battle lines


def _end_mark_note(row: dict, text: str) -> Optional[str]:
    """The USA codec shows the battle window's ● mark as the two signs ¡ü, so it
    is easy to delete by mistake. A warning when the translation has fewer."""
    n = (row.get("src") or "").count(END_MARK)
    if not n or text == row.get("src") or text.count(END_MARK) >= n:
        return None
    return (f"the original has \u00a1\u00fc (the game draws \u25cf, the battle window's end mark) "
            f"{'once' if n == 1 else f'{n} times'}; keep it as in the original")


def check_one(row: dict, text: str, iso: Optional[str], target: Optional[dict] = None,
              others: Optional[List[Tuple[dict, str]]] = None) -> dict:
    """One row's checks. ``target`` is the resolved project target
    (``resolve_target_body``); for a target that draws new letters the text
    goes through ``_target_row_check`` first, so the editor refuses what the
    build's glyph plan refuses and the codec sees ordinary glyph codes.
    ``others`` = [(row, translation)] of the other edited lines of the same
    file; used for movie subtitles, whose lines share one byte room
    (the result's ``movie_room``, ``txfam_txt.subtitle_room``)."""
    if row.get("lock"):
        return {"ok": False, "errors": [f"locked: {row['lock']}"], "warnings": [],
                "nbytes": None, "px": None}
    if target and target.get("kind") == "invalid":
        return {"ok": False, "errors": [f"the project's language setup is not valid ({target.get('error')}); "
                                        f"open step 2 (Language setup) and choose the language again"],
                "warnings": [], "nbytes": None, "px": None}
    tc = _txcodec()
    if tc is None:
        return _fake_check(text, row)
    pre_errors: List[str] = []
    pre_warnings: List[str] = []
    checked = text
    glyphs = ""
    if target and target.get("kind", "builtin") != "builtin":
        pre_errors, checked, glyphs, pre_warnings = _target_row_check(row, text, target)
        if checked is None:
            return {"ok": False, "errors": pre_errors, "warnings": pre_warnings,
                    "nbytes": None, "px": None, "glyphs": glyphs}
    measure = None
    if row.get("measure") and iso and not glyphs:
        # new letters have no retail width: the width is known after the build
        try:
            measure = _fonts(iso).get(row["measure"])
        except Exception:
            measure = None
    try:
        with tc.glyph_codes() if glyphs else _nullctx():
            res = tc.check(checked, row["src"], row["font"], row["ctl"], limit_bytes=row.get("lim"),
                           measure=measure, width_px=row.get("px"), face=_face(row))
    except Exception as exc:
        return {"ok": False, "errors": [f"checker failed: {type(exc).__name__}: {exc}"],
                "warnings": [], "nbytes": None, "px": None}
    tag = _talk_tag(row, checked)
    if tag and res.get("px_lines") and measure is not None:
        # the field window does not draw the [Name] tag: measure the words alone
        try:
            data = tc.from_display(checked[len(tag):], row["font"], row["ctl"], _face(row))[0]
            pxl = _px_lines(tc, measure, row, data)
            res["px_lines"], res["px"] = pxl, max(pxl)
        except Exception:
            pass
    px_estimate = False
    if glyphs and row.get("measure") and iso and (target or {}).get("kind") in ("script-hybrid", "script"):
        # the drawn letters are measured as "m" (15 px; "W", 18 px, for a wide East Asian
        # letter; nothing for a combining mark), as /tx/wrap does for script-hybrid: about as
        # wide as a drawn glyph, so the line gets a width and the over-guide note. For a whole
        # new script it is an estimate (the real advances are known after the build)
        try:
            m = _fonts(iso).get(row["measure"])
            if m is not None:
                stand = "".join(_stand_in(c) if c in glyphs else c for c in text)
                stand = stand[len(_talk_tag(row, stand)):]
                data = tc.from_display(stand, row["font"], row["ctl"], _face(row))[0]
                pxl = _px_lines(tc, m, row, data)
                if pxl:
                    res["px_lines"], res["px"] = pxl, max(pxl)
                    px_estimate = target.get("kind") == "script"
        except Exception:
            pass
    errors = pre_errors + [e for e in res.get("errors", []) if e not in pre_errors]
    warnings = pre_warnings + [w for w in res.get("warnings", []) if w not in pre_warnings]
    mates = _same_movie(row, others, target) if iso and not FAKE else {}
    coded = bool(glyphs) | bool(mates.pop("", None))
    room = None
    if iso and not FAKE and (text != row["src"] or mates):
        with tc.glyph_codes() if coded else _nullctx():
            fe, fw = _family_rules(row, checked, iso, mates)
        errors += [e for e in fe if e not in errors]
        warnings += [w for w in fw if w not in warnings]
    if iso and not FAKE and row.get("cat") == "Movie subtitles":
        try:
            import txfam_txt
            with tc.glyph_codes() if coded else _nullctx():
                room = txfam_txt.subtitle_room(iso, row["id"], {**mates, row["id"]: checked})
        except Exception:
            room = None
    rtl = bool((target or {}).get("rtl"))
    for note in (_speaker_tag_note(row, text, rtl), _rtl_lead_note(row, text) if rtl else None,
                 _small_font_note(row, text), _end_mark_note(row, text)):
        if note and note not in warnings:
            warnings.append(note)
    out = {"ok": not errors, "errors": errors, "warnings": warnings,
           "nbytes": res.get("nbytes"), "px": res.get("px")}
    n_warn = len(warnings)
    if room is not None:
        out["movie_room"] = room
    if glyphs:
        out["glyphs"] = glyphs
    if px_estimate:
        out["px_estimate"] = True
    if iso and not FAKE and text != row["src"] and res.get("px_lines"):
        _length_warnings(row, res["px_lines"], iso, out)
        if px_estimate and rtl:
            out.pop("wide", None)       # /tx/wrap does not break right-to-left lines
        if px_estimate and (out.get("wide") or len(out["warnings"]) > n_warn):
            out["warnings"].append("the width of new letters is an estimate here (each counted about as wide "
                                   "as an \"m\"); the build draws them, then look at this screen in the emulator")
    return out


# ---------------------------------------------------------------------------
# length guides: how long the original game's own text of each kind ever gets
# ---------------------------------------------------------------------------
# Most rows have no hard limit (dialogue grows freely on the disc), so nothing
# stops a translation from running past its text box on screen. What can be
# known without booting the game is what retail itself does: per category,
# the widest line and the largest number of lines any original string has.
# A translation past both is flagged (a warning: the box sizes themselves are
# not decoded, so this is a guide, like the px guides).

_LENGTH_GUIDES: Dict[str, Dict[str, dict]] = {}


def _est_lines(px_lines: List[int], width: int) -> int:
    """Lines on screen when each line wider than ``width`` is wrapped."""
    return sum(max(1, -(-w // width)) for w in px_lines)


def _length_guides(iso: str) -> Dict[str, dict]:
    """Per category, over the visible, unlocked field-font rows of ``iso``:
    ``total`` = the longest original string (px of all its lines added up),
    ``lines`` = the most line breaks + 1 in one original string, ``est`` = the
    most lines on screen of one original string once lines wider than the
    row's own px guide are wrapped (rows that have a guide)."""
    key = str(iso)
    got = _LENGTH_GUIDES.get(key)
    if got is not None:
        return got
    return _single_flight(("guides", key), lambda: _LENGTH_GUIDES.get(key) or _build_length_guides(key))


def _build_length_guides(key: str) -> Dict[str, dict]:
    iso = key
    tc = _txcodec()
    src_px: Dict[str, List[int]] = {}
    out: Dict[str, dict] = {"": src_px}     # "" = each row's own original, by id
    try:
        fonts = _fonts(iso)
        rows = get_catalog(iso)["rows"]
    except Exception:
        return {}
    for r in rows:
        if r.get("hide") or r.get("lock") or not r.get("measure") or r.get("font") != tc.FIELD:
            continue
        m = fonts.get(r["measure"])
        if m is None:
            continue
        try:
            data = tc.from_display(r["src"][len(_talk_tag(r, r["src"])):], r["font"], r["ctl"], _face(r))[0]
        except Exception:
            continue
        pxl = src_px[r["id"]] = _px_lines(tc, m, r, data)
        g = out.setdefault(r["cat"], {"total": 0, "lines": 0, "est": 0})
        g["total"] = max(g["total"], sum(pxl))
        g["lines"] = max(g["lines"], len(pxl))
        if r.get("px"):
            g["est"] = max(g["est"], _est_lines(pxl, int(r["px"])))
    _LENGTH_GUIDES[key] = out
    return out


def _px_lines(tc, m, row: dict, data: bytes) -> List[int]:
    return [m.width_of_bytes(x) for x in tc.split_lines(data, row["ctl"])]      # $codes; have no width


# What a row's px is (txfam_txt sets ``px_kind``): the field window, which wraps
# and pages a long line by itself and cuts the [Name] speaker tag off before
# drawing (docs/ALPHABETS.md, "Wrapping"); or the widest original line of the
# kind (subtitles and cutscene lines, which the game never wraps).
PX_WINDOW, PX_WIDEST = "window", "widest"
_TALK_TAG = re.compile(r"^\[[^\[\]\n]{1,64}\]")       # txfam_txt._SPEAKER (SPEAKER_MAX)


def _is_window(row: dict) -> bool:
    return row.get("px_kind") == PX_WINDOW


def _talk_tag(row: dict, text: str) -> str:
    """The leading [Name] tag of ``text`` on a field-window row (the game never
    draws it), else "". Only window rows: a bracket elsewhere is real text
    (the skill tutorial's "[Class Lv] ...")."""
    if not _is_window(row):
        return ""
    m = _TALK_TAG.match(text or "")
    return m.group(0) if m else ""


_LEAD_MARK = re.compile(r"^([:\uff1a\u30fb\-\u2013\u2014*\u2022>]+)( +)")


def _rtl_lead_note(row: dict, text: str) -> Optional[str]:
    """Right-to-left targets: the original starts with a mark and spaces (the
    menu's ":  End Setup", drawn right of a button icon) and the translation
    starts the same way. The build reverses the line, so the mark would show at
    the right end, away from the icon (seen in PCSX2, N'Ko, MainMenu.txd
    0226/0227). Typed at the end it shows on the left."""
    m = _LEAD_MARK.match(row.get("src") or "")
    if not m or not text or text == row.get("src") or not text.startswith(m.group(1)):
        return None
    mark = m.group(1)
    return (f"the original starts with {mark!r} and spaces, drawn next to what stands left of the line "
            f"(a button icon in the menus). A right-to-left build reverses the line, so a {mark!r} typed "
            f"first shows at the right end, away from it. Type it at the end instead: "
            f"\"<your words>{m.group(2)}{mark}\"")


def _speaker_tag_note(row: dict, text: str, rtl: bool = False) -> Optional[str]:
    """A warning when a field-window original starts with a [Name] tag and the
    translation does not start with the same tag. The game leaves the tag out
    of the window only at the very start of the text (FUN_00282380); By
    speaker sorts by it. In a right-to-left text box the tag typed first shows
    on the right, which is still the start."""
    want = _talk_tag(row, row.get("src") or "")
    if not want or not text or text == row.get("src"):
        return None
    got = _talk_tag(row, text)
    if got == want:
        return None
    if got:
        return (f"this line starts with the speaker tag {got}; the original has {want}. By speaker sorts "
                f"the lines by the tag, so this line moves to another speaker. Keep {want} unless that is "
                f"what you want")
    where = (" It is further on in your text now, where the game would draw it as words."
             if want in text else "")
    return (f"the original starts with the speaker tag {want} and your text does not. Put {want} first, "
            f"exactly as in the original: the game hides it only at the start of the line, and By speaker "
            f"sorts the lines by it.{where}" + (" In a right-to-left text box the start of the line is on "
                                               "the right: type the tag first" if rtl else ""))


def _length_warnings(row: dict, px_lines: List[int], iso: str, out: dict) -> None:
    """Adds to a check result: ``len_pct`` (drawn length against the original,
    100 = the same), ``wide`` (a line is past the row's px guide and can be
    wrapped), and a warning when the text is longer than anything the original
    game shows in this category."""
    guides = _length_guides(iso)
    g = guides.get(row.get("cat"))
    if not g:
        return
    src_pxl = guides[""].get(row["id"]) or []
    total, src = sum(px_lines), sum(src_pxl)
    if src:
        out["len_pct"] = round(100 * total / src)
    if row.get("px") and _is_window(row):
        # the game wraps the line itself and goes on in the next box: what matters is how many
        # window lines (boxes) it fills against its original, never a line past the edge
        width = int(row["px"])
        est, src_est = _est_lines(px_lines, width), _est_lines(src_pxl or [0], width)
        if est > src_est and (est >= src_est + 2 and 2 * est > 3 * src_est or est > g["est"]):
            out["warnings"].append(f"the game wraps this to about {est} lines in the window; the original "
                                   f"takes about {src_est}. It still shows, over more boxes: shorten it if "
                                   f"you can, then look at this screen in the emulator")
    elif row.get("px"):
        width = int(row["px"])
        if max(px_lines) > width and g["lines"] > 1 and _wrap_width(row, iso):
            out["wide"] = True
        est = _est_lines(px_lines, width)
        if est > g["est"] and est > _est_lines(src_pxl or [0], width):
            out["warnings"].append(f"about {est} lines on screen; no original text of this kind takes "
                                   f"more than {g['est']}. It may not fit its box: shorten it, then "
                                   f"look at this screen in the emulator")
    elif total > g["total"] and total > src:
        out["warnings"].append(f"longer than any original text of this kind ({total} px of letters; "
                               f"the longest original has {g['total']}). It may not fit its box: "
                               f"shorten it, then look at this screen in the emulator")


def _wrap_width(row: dict, iso: str) -> Optional[int]:
    if _is_window(row):                 # the field window wraps by itself: the editor never breaks its lines
        return None
    return int(row["px"]) if row.get("px") else None


_GLUE_BEFORE = set("?!:;»”)")          # French spacing: never start a line with these
_WORD_RE = re.compile(r"[^ ]+")


def wrap_text(row: dict, text: str, iso: str, stand_in: str = "") -> str:
    """Break the lines of ``text`` that are wider than the row's width (see
    ``_wrap_width``) at spaces. Lines that fit, and line breaks already there,
    are kept. ``$codes;`` hold no space, so they are never split. Letters in
    ``stand_in`` (the few a script-hybrid target adds to the game font) are
    measured as "m". A [Name] tag the game does not draw is left out of the
    measure and put back at the start."""
    tc = _txcodec()
    width = _wrap_width(row, iso)
    m = _fonts(iso).get(row.get("measure")) if row.get("measure") else None
    if not width or m is None:
        return text
    tag = _talk_tag(row, text)
    text = text[len(tag):]

    def px(line: str) -> int:
        if stand_in:
            line = "".join(_stand_in(c) if c in stand_in else c for c in line)
        data = tc.from_display(line, row["font"], row["ctl"], _face(row))[0]
        return m.width_of_bytes(data)

    res = []
    for line in text.split("\n"):
        try:
            if px(line) <= width:
                res.append(line)
                continue
            words = []
            for w in _WORD_RE.findall(line):
                if words and w and all(c in _GLUE_BEFORE for c in w):
                    words[-1] += " " + w
                elif words and words[-1] in ("«", "“", "("):
                    words[-1] += " " + w
                else:
                    words.append(w)
            cur = ""
            for w in words:
                cand = w if not cur else cur + " " + w
                if cur and px(cand) > width:
                    res.append(cur)
                    cur = w
                else:
                    cur = cand
            if cur:
                res.append(cur)
        except ValueError:              # a letter the font lacks: leave the line alone
            res.append(line)
    return tag + "\n".join(res)


class _nullctx:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


# ---------------------------------------------------------------------------
# per-row checks for targets that draw new letters (txtarget)
# ---------------------------------------------------------------------------

_CMAPS: Dict[tuple, Optional[frozenset]] = {}
_CMAP_LOCK = threading.Lock()


def _cmap(path: str, face: int = 0) -> Optional[frozenset]:
    """Code points of one font face (cached per path, face, mtime); None when
    the font cannot be read or fonttools is missing."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = (path, int(face), st.st_mtime_ns)
    with _CMAP_LOCK:
        if key in _CMAPS:
            return _CMAPS[key]
    try:
        import txtarget
        cm = txtarget.font_cmap(path, int(face))
        val = frozenset(cm) if cm is not None else None
    except Exception:
        val = None
    with _CMAP_LOCK:
        _CMAPS[key] = val
    return val


def _stand_in(c: str) -> str:
    """What a letter drawn from the target's font is measured as before the build."""
    import unicodedata
    if not _drawn(c):
        return "" if not c.isspace() else c
    return "W" if unicodedata.east_asian_width(c) in ("W", "F") else "m"


def _drawn(c: str) -> bool:
    """A character that needs its own glyph in a font (not a combining mark,
    which the shaper places from its base letter, and not a space)."""
    import unicodedata
    return not c.isspace() and unicodedata.category(c) not in ("Mn", "Me")


def _char_list(chars: str, n: int = 12) -> str:
    import txcodec as tc
    shown = " ".join(chars[:n]) + (" …" if len(chars) > n else "")
    names = ", ".join(tc.char_name(c) for c in chars[:2])
    return f"{shown} ({names}{', ...' if len(chars) > 2 else ''})"


def _target_row_check(row: dict, text: str, t: dict):
    """What the build's glyph plan (txtarget.plan_glyphs / _plan_field /
    _check_font / _encode_with) would refuse for this row, before the codec
    runs. -> (errors, text for the codec with every new letter replaced by a
    glyph code, or None when the codec need not run; the new letters;
    warnings)."""
    import unicodedata
    import txcodec as tc
    import txtarget as tt
    font = row.get("font") or tc.FIELD
    face = _face(row)
    errors: List[str] = []
    warnings: List[str] = []
    cov = tt.coverage(text, t, font, face)
    if font == tc.ASCII:
        if cov["impossible"]:
            errors.append(f"drawn by the tag font (window title ribbons), which has only A-Z a-z 0-9 "
                          f": / . - and space and no room for new letters; {_char_list(cov['impossible'])} "
                          f"cannot be drawn there. Keep this row in Latin letters (transliterate it) "
                          f"or leave it untranslated")
            return errors, None, "", warnings
        return errors, text, "", warnings
    if cov["impossible"]:
        errors.append(f"cannot draw {_char_list(cov['impossible'])}")
    if t.get("rtl") and row.get("ctl") == "exe" and text != row["src"]:
        ends = _exe_edge_codes(row["src"])
        if ends:
            errors.append(f"this program string has a control code at the start or end of a line "
                          f"({' '.join(ends[:4])}), and a right-to-left build swaps those ends: the code "
                          f"would act on the wrong side of the line. Leave this string untranslated "
                          f"(or in Latin letters) until the build handles it")
    glyph = cov["glyph"]
    if not glyph:
        return errors, text, "", warnings
    battle = font == tc.BATTLE
    fpath = t.get("battle_font") if battle else t.get("font")
    fface = int((t.get("battle_face") if battle else t.get("face")) or 0)
    where = "battle labels" if battle else "dialogue and menus"
    need = "".join(c for c in glyph if _drawn(c))
    if not tt.new_letters_possible():
        errors.append(f"{_char_list(need or glyph)}: not in the Japan disc's font, and new letters cannot be "
                      f"drawn into the Japan font. Write the line without, or use a USA disc as the base for "
                      f"this language")
        return errors, None, glyph, warnings
    if not fpath and not battle:
        try:                                   # a few missing Latin letters: the build takes a font itself
            t2 = tt.with_font(t, glyph)
            fpath, fface = t2.get("font"), int(t2.get("face") or 0)
        except tt.TargetError as exc:
            errors.append(str(exc))
            return errors, None, glyph, warnings
    if not fpath:
        errors.append(f"{_char_list(need or glyph)} must be drawn from a font file for {where}, and "
                      f"none is chosen: pick one in step 2 (Language setup)")
    elif not Path(fpath).is_file():
        errors.append(f"the font file {fpath} does not exist (step 2, Language setup)")
    else:
        cmap = _cmap(fpath, fface)
        if cmap is not None:
            miss = "".join(c for c in need if ord(c) not in cmap)
            if miss:
                errors.append(f"the font {_font_label(fpath, fface)} has no letter for "
                              f"{_char_list(miss)}; pick a font that covers them (step 2)")
    # (a code in the middle of a right-to-left line is handled by the build: langpack warns)
    # every new letter becomes a glyph code, as in a build, so the codec and
    # the family rules see ordinary text (bytes: 2 a letter in the field font,
    # 1 in the battle grid; the build may differ where letters join)
    subs = {}
    for i, c in enumerate(sorted(set(glyph))):
        subs[c] = tc.glyph_char((0x80 + i % 0x60) if battle else (0xB0A1 + (i // 94) * 0x100 + i % 94))
    checked = "".join(subs.get(c, c) for c in unicodedata.normalize("NFC", text))
    if row.get("lim") is not None:
        warnings.append(f"{len(set(glyph))} new letter(s): the byte count is an estimate until the "
                        f"build places them")
    return errors, checked, glyph, warnings


_EXE_EDGE = re.compile(r"^(?:⟦[0-9A-Fa-f]{2}⟧)+|(?:⟦[0-9A-Fa-f]{2}⟧)+$")


def _exe_edge_codes(src: str) -> List[str]:
    """Control-code runs (⟦XX⟧...) at the start or end of a line of a program
    string's original text."""
    out: List[str] = []
    for line in (src or "").split("\n"):
        out += [m.group(0) for m in _EXE_EDGE.finditer(line)]
    return out


_FAMILY_MODULES = {"txt": "txfam_txt", "exe": "txfam_exe"}


def _same_movie(row: dict, others: Optional[List[Tuple[dict, str]]], target: Optional[dict]) -> Dict[str, str]:
    """{id: text as the codec sees it} of the other edited lines of the movie a
    subtitle row belongs to (with the key "" set when a text holds glyph codes,
    so the caller opens ``glyph_codes``). Empty for any other row."""
    if row.get("cat") != "Movie subtitles" or not others:
        return {}
    stem = row["id"].rsplit(":", 1)[0]
    out: Dict[str, str] = {}
    for r, t in others:
        if r is None or r["id"] == row["id"] or r["id"].rsplit(":", 1)[0] != stem or t == r["src"] or not t:
            continue
        if target and target.get("kind", "builtin") != "builtin":
            _e, checked, glyphs, _w = _target_row_check(r, t, target)
            if checked is None:
                continue
            if glyphs:
                out[""] = "1"
            t = checked
        out[r["id"]] = t
    return out


def _family_rules(row: dict, text: str, iso: str, mates: Optional[Dict[str, str]] = None):
    """The build's own per-row rules (what text-import and exe-import refuse:
    slots and buffers, field sizes, kept codes, the memory-card placeholder)
    plus the text family's notes on battle banners, so the editor says what
    the build will say. ``mates`` are other edits planned together with this
    row (the other lines of a movie). -> (errors, warnings)."""
    name = _FAMILY_MODULES.get(row.get("fam") or row["id"].split(":", 1)[0])
    if name is None:
        return [], []
    try:
        import importlib
        mod = importlib.import_module(name)
        errors = list(mod.validate({**(mates or {}), row["id"]: text}, iso).get(row["id"], []))
        warnings: List[str] = []
        if hasattr(mod, "warnings") and row.get("cat") == "Battle banners":
            warnings = list(mod.warnings({row["id"]: text}, iso).get(row["id"], []))
    except Exception as exc:
        return [f"family check failed: {type(exc).__name__}: {exc}"], []
    return errors, warnings


def _png_urls(pngs) -> List[str]:
    return ["data:image/png;base64," + base64.b64encode(p).decode("ascii") for p in pngs]


def preview_png(row: dict, text: str, iso: str, target: Optional[dict] = None) -> dict:
    """{"pngs": [data URL per line], "png": first, "face": "font0"|"font1"}
    (+ "font_label" when new letters were drawn from the target's font)"""
    face = _face(row)
    ctl = row.get("ctl") or "us"
    if ctl == "sjis":
        raise ValueError("the save title is drawn by the PS2's memory-card browser, not by the game's "
                         "font; no preview here")
    text = text[len(_talk_tag(row, text)):]        # the field window never draws the [Name] tag
    if target and target.get("kind") == "invalid":
        raise ValueError(f"the project's language setup is not valid ({target.get('error')}): "
                         f"open step 2 (Language setup)")
    if target and target.get("kind", "builtin") != "builtin":
        import txtarget as tt
        if tt.coverage(text, target, "field", face)["glyph"]:
            if not tt.new_letters_possible():
                raise ValueError("new letters cannot be drawn into the Japan disc's font, so there is nothing "
                                 "to show for them")
            if not target.get("font"):
                try:                           # a few missing Latin letters: the font the build would take
                    target = tt.with_font(target, tt.coverage(text, target, "field", face)["glyph"])
                except tt.TargetError as exc:
                    raise ValueError(str(exc)) from None
            if not target.get("font"):
                raise ValueError("these letters are drawn from a font file: choose one in step 2 "
                                 "(Language setup) to see them")
            try:
                pngs, _enc = tt.preview(iso, target, text, "field", face, ctl)
            except tt.TargetError as exc:
                raise ValueError(str(exc)) from None
            urls = _png_urls(pngs)
            auto = target.get("font_auto")
            return {"pngs": urls, "png": urls[0] if urls else None, "face": face, "warnings": [],
                    "font_label": "preview with " + (auto["label"] if auto else
                                                     _font_label(target["font"], target.get("face", 0)))}
    tc = _txcodec()
    data, warnings = tc.from_display(text, row["font"], ctl, face)
    font = _fonts(iso)[face]
    urls = _png_urls([font.render(line, 2) for line in tc.split_lines(data, ctl)])
    return {"pngs": urls, "png": urls[0] if urls else None, "face": face, "warnings": list(warnings)}


# ---------------------------------------------------------------------------
# step 2, Language setup: source text, target language, font, try-it preview
# ---------------------------------------------------------------------------
# Everything here reads; nothing writes. The page keeps the choice in the
# project (project["target"], project["source"], project["language_name"]).
# txtarget is being extended with a language registry (languages(query),
# detect_scripts(text), profile_for_custom(name, sample), capacity(...));
# each is used when present and replaced by a smaller local answer when not.

_PROFILE_KEYS = ("code", "name", "endonym", "kind", "script", "rtl", "alphabet", "lacking",
                 "sample", "fonts", "registry", "ready", "font_auto")


def _clean_profile(p: dict) -> dict:
    out = {k: p.get(k) for k in _PROFILE_KEYS if k in p}
    out.setdefault("code", "")
    out.setdefault("name", out["code"])
    out.setdefault("endonym", "")
    out.setdefault("kind", "builtin")
    out.setdefault("script", "")
    out["rtl"] = bool(out.get("rtl"))
    for k in ("alphabet", "lacking", "sample"):
        out[k] = str(out.get(k) or "")
    out["fonts"] = list(out.get("fonts") or [])
    try:
        import txtarget as tt
        out["tight"] = out["script"] in tt.TIGHT_SCRIPTS      # the default the build uses (resolve_target)
    except Exception:
        out["tight"] = False
    try:
        # what the open disc needs for it: ready / auto (a few letters, from the kit's own font) /
        # font (the translator chooses one) / none (a Japan disc takes no new letters)
        out.update(tt.readiness(out))
    except Exception:
        out.setdefault("ready", "ready" if out["kind"] == "builtin" else "font")
        out.setdefault("font_auto", None)
    for k in ("script_name", "aliases", "region", "regions", "speakers", "notes"):
        if p.get(k):
            out[k] = p[k]
    if not out.get("script_name"):
        out["script_name"] = _script_display(out["script"], out["sample"] + out["alphabet"])
    return out


def _script_display(code: str, sample: str = "") -> str:
    """A script's name for people: the registry's when it has one, else the
    Unicode name of the sample's letters (Cherokee, Devanagari, Nko...)."""
    import txtarget as tt
    names = getattr(tt, "SCRIPT_NAMES", None)
    if isinstance(names, dict) and names.get(code):
        return str(names[code])
    found = _scripts_in(sample)
    if found:
        return found[0]["name"]
    return code


_UNAME_RE = re.compile(r"^(.*?) (?:CAPITAL |SMALL )?(?:LETTER|SYLLABLE|CHARACTER|DIGIT|VOWEL|SIGN|"
                       r"MARK|LIGATURE|IDEOGRAPH|NUMBER|CONSONANT|TONE|ABBREVIATION|MEDIAL|COMBINING|"
                       r"FINAL|INITIAL|PUNCTUATION|SUBJOINED|INDEPENDENT|DEPENDENT)\b")


def _scripts_in(text: str) -> List[dict]:
    """[{"name", "count", "letters"}] of the scripts of ``text``'s letters, by
    the Unicode character names (no table): most letters first, Latin last
    unless it is the only one."""
    import unicodedata
    counts: Counter = Counter()
    letters: Dict[str, str] = {}
    for c in dict.fromkeys(text or ""):
        cat = unicodedata.category(c)
        if not (cat.startswith("L") or cat in ("Mn", "Mc", "Nd")) or ord(c) < 0x80 and cat == "Nd":
            continue
        try:
            nm = unicodedata.name(c)
        except ValueError:
            continue
        if nm.startswith("CJK "):
            key = "Han"
        else:
            m = _UNAME_RE.match(nm)
            key = (m.group(1) if m else nm.split()[0]).title()
        n = sum(1 for x in text if x == c)
        counts[key] += n
        letters[key] = letters.get(key, "") + c
    # a name cut short by an unusual character name ("OL CHIKI MU TTUDDAG" -> "Ol")
    # joins the longer name it starts ("Ol Chiki")
    for k in list(counts):
        longer = [o for o in counts if o != k and o.startswith(k + " ")]
        if longer:
            counts[longer[0]] += counts.pop(k)
            letters[longer[0]] += letters.pop(k)
    out = [{"name": k, "count": n, "letters": letters[k]} for k, n in counts.most_common()]
    out.sort(key=lambda d: (d["name"] == "Latin" and len(out) > 1, -d["count"]))
    return out


def list_languages(query: str = "") -> List[dict]:
    """Target languages for the setup list (txtarget.languages when present,
    else TARGETS filtered by English name, endonym or code)."""
    import txtarget as tt
    q = (query or "").strip().lower()
    if hasattr(tt, "languages"):
        try:
            got = tt.languages(query or "")
            return [_clean_profile(p) for p in got if isinstance(p, dict) and p.get("code") != "other"]
        except Exception:
            pass
    out = []
    for p in tt.TARGETS:
        if p["code"] == "other":
            continue
        hay = " ".join((p["code"], p["name"], p.get("endonym", ""))).lower()
        if not q or q in hay:
            out.append(_clean_profile(p))
    return out


def custom_language(name: str, sample: str, code: str = "") -> dict:
    """The kind, scripts and direction of a language the list lacks, from a
    sample sentence (txtarget.profile_for_custom when present)."""
    import unicodedata
    import txcodec as tc
    import txtarget as tt
    sample = unicodedata.normalize("NFC", sample or "")
    scripts = _scripts_in(sample)
    prof = None
    if hasattr(tt, "profile_for_custom"):
        try:
            prof = tt.profile_for_custom(name, sample)
        except Exception:
            prof = None
    if not isinstance(prof, dict):
        iso_script = ""
        if hasattr(tt, "detect_scripts"):
            try:
                ds = tt.detect_scripts(sample)
                if isinstance(ds, dict):
                    ds = sorted(ds.items(), key=lambda kv: -(kv[1] if isinstance(kv[1], (int, float)) else 0))
                for it in ds or []:
                    sc = it.get("script") if isinstance(it, dict) else (it[0] if isinstance(it, (list, tuple)) else it)
                    if sc and sc not in ("Zyyy", "Zinh", "Latn"):
                        iso_script = str(sc)
                        break
                    if sc == "Latn" and not iso_script:
                        iso_script = "Latn"
            except Exception:
                iso_script = ""
        letters = "".join(c for c in dict.fromkeys(sample) if not c.isspace())
        blt = tt.coverage(letters, "builtin")
        scr = tt.coverage(letters, "script")
        names = {d["name"] for d in scripts}
        if names & {"Hiragana", "Katakana"}:
            kind = "japanese"           # kana: resolve_target treats it as "script" (every letter drawn)
        elif names - {"Latin"}:
            kind = "script"             # any other script: every letter drawn from a font
        elif not blt["impossible"]:
            kind = "builtin"            # Latin letters the accent block already has
        else:
            kind = "script-hybrid"      # Latin with a few letters drawn from a font
        rtl_n = sum(1 for c in sample if unicodedata.bidirectional(c) in ("R", "AL"))
        ltr_n = sum(1 for c in sample if unicodedata.bidirectional(c) == "L")
        prof = {"code": code or "other", "name": name or "My language", "endonym": "", "kind": kind,
                "script": iso_script if iso_script and (iso_script != "Latn" or kind != "script") else "",
                "rtl": rtl_n > ltr_n, "alphabet": "", "sample": sample,
                "lacking": scr["glyph"] if kind != "builtin" else ""}
    prof = _clean_profile(prof)
    if code:
        prof["code"] = code
    if name:
        prof["name"] = name
    prof["sample"] = prof["sample"] or sample
    prof["scripts"] = scripts
    prof["custom"] = True
    if not prof.get("script_name"):
        prof["script_name"] = scripts[0]["name"] if scripts else ""
    elif scripts and prof["script_name"] == prof.get("script"):
        prof["script_name"] = scripts[0]["name"] if scripts[0]["name"] != "Latin" or len(scripts) == 1 \
            else prof["script_name"]
    return prof


def resolve_target_body(t: Optional[dict], language: str = "") -> dict:
    """project["target"] as the page sends it -> txtarget.resolve_target."""
    import txtarget as tt
    t = dict(t or {})
    proj = {"target": {k: v for k, v in t.items() if k in tt._TARGET_KEYS}, "language": language or t.get("code", "")}
    return tt.resolve_target(proj)


def needed_letters(target: dict, extra: str = "") -> str:
    """Letters of the target language (alphabet, sample, the script's probe
    letters, plus ``extra``: the project's own text) that need a glyph."""
    import txtarget as tt
    prof = tt.profile(target.get("code", "")) or {}
    probe = getattr(tt, "_PROBE", {}).get(target.get("script") or prof.get("script") or "", "")
    text = (prof.get("alphabet") or "") + (prof.get("sample") or "") + probe + (target.get("sample") or "") + (extra or "")
    cov = tt.coverage(text, target)
    return "".join(c for c in cov["glyph"] if _drawn(c))


_FONT_ALL: Dict[str, object] = {"ready": False, "faces": None, "thread": None}


def _all_faces() -> List[dict]:
    """Every installed outline face with its cmap (built once, ~3 s)."""
    import txtarget as tt
    with _CMAP_LOCK:
        if _FONT_ALL["faces"] is not None:
            return _FONT_ALL["faces"]
    faces = []
    for f in tt._font_index():
        cm = _cmap(f["path"], f["face"])
        if cm:
            faces.append(dict(f, _cmap=cm))
    with _CMAP_LOCK:
        _FONT_ALL["faces"] = faces
    return faces


def _warm_fonts() -> None:
    """Read every installed font's cmap in the background (once), so the
    font list of the Language setup answers at once."""
    with _CMAP_LOCK:
        if _FONT_ALL["thread"] is not None or FAKE:
            return
        _FONT_ALL["thread"] = threading.Thread(target=lambda: _safe(_all_faces), daemon=True)
        _FONT_ALL["thread"].start()


def _safe(fn):
    try:
        return fn()
    except Exception:
        return None


def _font_label(path: str, face: int = 0) -> str:
    """The font's own family (and style unless Regular), from the installed
    index or the file's name table; the file name as a last resort."""
    try:
        import txtarget as tt
        for f in tt._font_index():
            if f["path"] == path and f["face"] == int(face or 0):
                st = f.get("style") or ""
                return f["family"] + ("" if st.lower() in ("regular", "") else " " + st)
        faces = tt._open_faces(path)
        ft = faces[int(face or 0)]
        fam, st = tt._name(ft, 1), tt._name(ft, 2)
        if fam:
            return fam + ("" if st.lower() in ("regular", "") else " " + st)
    except Exception:
        pass
    return Path(path).name


# Ties between fonts that draw every letter go to plain, widely installed
# sans faces (they stay readable at the game's 20-odd pixel size), and away
# from monospace, typewriter, display and condensed families.
_CLEAR_FAMILIES = ("noto sans", "helvetica neue", "helvetica", "arial", "pt sans", "segoe ui", "dejavu sans",
                   "liberation sans", "open sans", "lucida grande", "verdana", "tahoma", "geneva", "apple sd gothic",
                   "hiragino sans", "pingfang", "kohinoor", "geeza pro", "sf arabic", "arial hebrew", "thonburi",
                   "kefa", "mshtakan", "kailasa")
_ODD_WORDS = ("mono", "typewriter", "courier", "black", "narrow", "condensed", "comic", "chalk", "marker",
              "papyrus", "script", "brush", "stencil", "impact", "trattatello", "herculanum", "zapfino",
              "unicode ms", "symbol", "dings", "webdings", "bodoni", "didot", "rounded")


_NAME_PART = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")


def _named_after(name: str, words: List[str]) -> bool:
    """True when ``name`` (a font family or file name) carries one of ``words``
    as whole parts of the name: "Noto Sans Cherokee", "NotoSansNKo-Regular" and
    "Arial Hebrew" are named after Cherokee, N'Ko and Hebrew. A word inside a
    longer one does not count ("Palatino" is not named after Latin, which used
    to put that serif face first for every Latin-script language)."""
    parts = [t.lower() for t in _NAME_PART.findall(name or "")]
    flat = "".join(parts)
    starts, ends, n = set(), set(), 0
    for t in parts:
        starts.add(n)
        n += len(t)
        ends.add(n)
    for w in words:
        w = re.sub(r"[^a-z0-9]", "", (w or "").lower())
        if len(w) < 3:
            continue
        i = flat.find(w)
        while i >= 0:
            if i in starts and i + len(w) in ends:
                return True
            i = flat.find(w, i + 1)
    return False


def rank_fonts(chars: str, prefer: List[str], limit: int = 14) -> List[dict]:
    """Installed faces ranked by how many of ``chars`` they draw; ties go to a
    family named after the language or script (``prefer``), then Noto, then
    Regular styles. -> [{path, face, family, style, label, covers, missing}]"""
    need = [c for c in dict.fromkeys(chars) if _drawn(c)]
    if not need:
        return []
    words = [w for w in prefer if w and len(w) > 2]
    rows = []
    for f in _all_faces():
        cm = f["_cmap"]
        have = sum(1 for c in need if ord(c) in cm)
        if not have:
            continue
        fam = f["family"] or Path(f["path"]).stem
        named = _named_after(fam, words) or _named_after(Path(f["path"]).stem, words)
        low = fam.lower()
        clear = next((i for i, c in enumerate(_CLEAR_FAMILIES) if low.startswith(c)), len(_CLEAR_FAMILIES))
        odd = any(w in low for w in _ODD_WORDS)
        rows.append((-(have / len(need)), "nastaliq" in low,
                     fam.startswith(".") or "lastresort" in low, not named,
                     not f.get("noto"), odd, (f.get("style") or "").lower() not in ("regular", "w3", "book", "roman", ""),
                     clear, low, f["path"], f["face"], f, have))
    rows.sort(key=lambda r: r[:11])
    out, seen = [], set()
    for r in rows:
        f, have = r[11], r[12]
        key = (f["family"], f.get("style"))
        if key in seen:
            continue
        seen.add(key)
        out.append({"path": f["path"], "face": f["face"], "family": f["family"], "style": f.get("style", ""),
                    "label": _font_label(f["path"], f["face"]), "covers": round(have / len(need), 4),
                    "missing": "".join(c for c in need if ord(c) not in f["_cmap"])[:40]})
        if len(out) >= limit:
            break
    return out


def font_info(path: str, chars: str = "") -> dict:
    """Faces of one font file and how much of ``chars`` each draws."""
    import txtarget as tt
    p = Path(path).expanduser()
    if not p.is_file():
        raise FileNotFoundError(f"no font file at {p}")
    if p.suffix.lower() not in (".ttf", ".otf", ".ttc", ".otc"):
        raise ValueError("a font file is .ttf, .otf, .ttc or .otc")
    try:
        faces = tt._open_faces(str(p))
    except ImportError:
        raise ValueError(tt.shaping_available()[1]) from None
    except Exception as exc:
        raise ValueError(f"cannot read the font {p.name}: {exc}") from None
    need = [c for c in dict.fromkeys(chars or "") if _drawn(c)]
    out = []
    for i, ft in enumerate(faces):
        cm = _cmap(str(p), i) or frozenset()
        have = sum(1 for c in need if ord(c) in cm)
        fam, st = tt._name(ft, 1), tt._name(ft, 2)
        out.append({"face": i, "family": fam, "style": st,
                    "label": (fam or p.stem) + ("" if st.lower() in ("regular", "") else " " + st),
                    "covers": round(have / len(need), 4) if need else None,
                    "missing": "".join(c for c in need if ord(c) not in cm)[:40]})
    return {"path": str(p), "faces": out}


def target_preview(iso: str, target_in: dict, text: str, face: str = "font1") -> dict:
    """The Try-it box: ``text`` drawn as the game would after a build, with
    the target's font for the letters the retail font lacks."""
    import txcodec as tc
    import txtarget as tt
    t = resolve_target_body(target_in, target_in.get("code", ""))
    face = face if face in ("font0", "font1") else "font1"
    text = (text or "")[:400]
    ttf = t.get("font") or None
    if ttf and not Path(ttf).is_file():
        return {"error": f"the font file {ttf} does not exist"}
    auto = None
    if not ttf:                                    # a few missing Latin letters: the font the build would take
        try:
            t = tt.with_font(t, tt.coverage(text, t, tc.FIELD, face)["glyph"])
            ttf, auto = t.get("font") or None, t.get("font_auto")
        except tt.TargetError:
            pass
    cov = tt.coverage(text, t, tc.FIELD, face, ttf=ttf, ttf_face=t.get("face", 0))
    info = {"native": cov["native"], "glyph": "".join(c for c in cov["glyph"] if _drawn(c)),
            "impossible": cov["impossible"], "missing": cov.get("missing_in_font") or "",
            "kind": t["kind"], "rtl": bool(t.get("rtl")),
            "font_label": (auto["label"] if auto else _font_label(ttf, t.get("face", 0))) if ttf else "",
            "font_auto": bool(auto)}
    if info["glyph"] and not tt.new_letters_possible():
        return dict(info, error=f"{_char_list(info['glyph'])}: not in the Japan disc's font, and new letters "
                                f"cannot be drawn into the Japan font. This language needs a USA disc as the base")
    if cov["impossible"]:
        what = ("the game font has no letter for it and this language is set up as built in: "
                "choose a language that draws new letters, or \"My language isn't listed\"") \
            if t["kind"] == "builtin" else "no build can draw it"
        return dict(info, error=f"{_char_list(cov['impossible'])}: {what}")
    if info["glyph"] and not ttf:
        return dict(info, error=f"{_char_list(info['glyph'])} are drawn from a font file: choose one "
                                f"below", need_font=True)
    if info["missing"]:
        return dict(info, error=f"{info['font_label']} has no letter for {_char_list(info['missing'])}")
    if not text.strip():
        return dict(info, pngs=[])
    try:
        if t["kind"] == "builtin" or not info["glyph"]:
            data, _w = tc.from_display(text, tc.FIELD, "us", face)
            font = _fonts(iso)[face]
            pngs = [font.render(line, 2) for line in tc.split_lines(data, "us")]
        else:
            pngs, _enc = tt.preview(iso, t, text, tc.FIELD, face, "us")
    except (tt.TargetError, tc.TxEncodeError, ValueError) as exc:
        return dict(info, error=str(exc))
    return dict(info, pngs=_png_urls(pngs))


def target_capacity(iso: str, target_in: dict, edits: Dict[str, str]) -> Optional[object]:
    """txtarget.capacity(target, rows, edits) when the module has it."""
    import txtarget as tt
    if not hasattr(tt, "capacity"):
        return None
    t = resolve_target_body(target_in, target_in.get("code", ""))
    cat = get_catalog(iso)
    rows = cat["_index"]
    edits = {k: str(v) for k, v in (edits or {}).items() if k in rows and v}
    try:
        return tt.capacity(t, rows, edits)
    except TypeError:
        return tt.capacity(t, {k: rows[k] for k in edits}, edits)


# Japanese source (txsource): aligned once per pair of discs, in a thread so
# the page can show progress. The result stays in memory for this run, and
# txsource.align keeps a copy in the editor's cache folder (txcache), so
# a relaunch reads it back in about a second instead of aligning again.
_SOURCE_JOBS: Dict[tuple, dict] = {}


def _source_key(usa: str, src: str) -> tuple:
    a, b = Path(usa).expanduser().resolve(), Path(src).expanduser().resolve()
    return (str(a), a.stat().st_mtime_ns, str(b), b.stat().st_mtime_ns)


def source_job(usa: str, src: str) -> dict:
    import txsource
    if not Path(usa).expanduser().is_file():
        raise FileNotFoundError(f"no such ISO: {usa}")
    if not Path(src).expanduser().is_file():
        raise FileNotFoundError(f"no such ISO: {src}")
    key = _source_key(usa, src)
    with _LOCK:
        job = _SOURCE_JOBS.get(key)
        if job is None:
            for k in [k for k, j in _SOURCE_JOBS.items() if k[0] == key[0] and j["state"] != "running"]:
                del _SOURCE_JOBS[k]        # the same image paired with another (or changed) disc: superseded
            job = {"state": "running", "log": "starting", "result": None, "error": None, "wire": {},
                   "wire_lock": threading.Lock()}
            _SOURCE_JOBS[key] = job

            def run():
                try:
                    rows = get_catalog(key[0])["rows"] if not FAKE else None
                    job["log"] = "aligning the two discs"
                    res = txsource.align(key[0], key[2], rows=rows,
                                         log=lambda m: job.__setitem__("log", str(m)[:200]))
                    job["result"] = res
                    job["state"] = "done"
                except Exception as exc:   # SourceError carries a readable message
                    job["error"] = str(exc) if isinstance(exc, ValueError) else f"{type(exc).__name__}: {exc}"
                    job["state"] = "error"
            threading.Thread(target=run, daemon=True).start()
    return job


def source_wire(job: dict, gz: bool) -> bytes:
    import gzip
    with job["wire_lock"]:            # this job's own lock: JSON and gzip of a big result take a while
        if (gz,) not in job["wire"]:
            raw = job["wire"].get((False,))
            if raw is None:
                r = job["result"]
                raw = json.dumps({"state": "done", "source": r.get("source"), "texts": r.get("texts", {}),
                                  "partial": r.get("partial", []), "stats": r.get("stats", {}),
                                  "by_cat": r.get("by_cat", {}), "notes": r.get("notes", [])},
                                 ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                job["wire"][(False,)] = raw
            if gz:
                job["wire"][(True,)] = gzip.compress(raw, 6)
        return job["wire"][(gz,)]


def identify_source(path: str) -> dict:
    import txsource
    p = Path(path).expanduser()
    if not p.is_file():
        return {"kind": None, "ok": False, "message": f"no file at {p}"}
    kind = txsource.identify_disc(str(p))
    msgs = {"jp": (True, "Xenosaga Episode II (Japan, SLPS_253.68 / SLPS_253.69): the Japanese text is read from it"),
            "usa": (False, "this is a USA disc; the Japanese source is a Japanese disc of Episode II"),
            None: (False, "not a Xenosaga Episode II disc this editor can read the Japanese from")}
    ok, msg = msgs.get(kind, msgs[None])
    return {"kind": kind, "ok": ok, "message": msg, "path": str(p)}


# ---------------------------------------------------------------------------
# request plumbing
# ---------------------------------------------------------------------------

def _q(query) -> dict:
    if isinstance(query, dict):
        return {k: (v[0] if isinstance(v, list) else v) for k, v in query.items()}
    return {k: v[0] for k, v in parse_qs(query or "", keep_blank_values=True).items()}


def _host_ok(handler) -> bool:
    host = (handler.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
    return host in ("127.0.0.1", "localhost", "::1")


def _err(handler, status: int, msg: str) -> bool:
    handler._send_json(status, {"error": msg})
    return True


def page_html() -> str:
    from txeditor_page import EDITOR_HTML
    import txspeakers
    spk = json.dumps(txspeakers.load(), ensure_ascii=False).replace("</", "<\\/")
    html = EDITOR_HTML.replace("__TX_TOKEN__", TOKEN).replace(
        "__TX_FAKE__", "true" if FAKE else "false").replace("__TX_SPEAKERS__", spk)
    if os.environ.get("XS2_EDITOR_ONLY") == "1":    # the stand-alone Translation Editor: no extractor to go back to
        html = html.replace(BACK_LINK, "", 1)
    return html


BACK_LINK = '<a class="back" href="/">&larr; Extractor cards</a>'


def cache_info() -> dict:
    """Where the editor's cache is and what is in it (txcache.info), plus what
    this server holds in memory."""
    import txcache
    out = txcache.info()
    with _LOCK:
        out["in_memory"] = len(_CATALOGS)
    return out


# Routes that must go on when the disc a request names is gone (its drive unplugged, the
# file moved): finding discs, and saving or backing up the project, which need no disc.
_NO_DISC_NEEDED = ("/tx/detect", "/tx/project", "/tx/backups")


def _disc_name(rid: str) -> str:
    rec = txproject.RETAIL_IMAGES.get(rid)
    return rec[2] if rec else f"another disc image (retail id {(rid or '?')[:10]}…)"


def _open_rid(iso: str) -> str:
    """The retail id of the catalog this server has open for ``iso`` (what the page
    shows; no disc read), or "" when it has none: a save then goes on unchecked."""
    if not iso:
        return ""
    try:
        me = str(Path(iso).expanduser().resolve())
    except OSError:
        return ""
    with _LOCK:
        cat = next((c for k, c in _CATALOGS.items() if k[0] == me), None)
    if cat is not None:
        return str(cat.get("retail_id") or "")
    # no catalog in memory (the editor was started again under an open page): the id is
    # read from the image itself, 6.5 MB once per file state. A disc that is gone or cannot
    # be read gives "": saving one's work must not depend on the disc
    try:
        st = os.stat(me)
        key = (me, st.st_size, st.st_mtime_ns)
        if key not in _RID_OF:
            _RID_OF.clear()
            _RID_OF[key] = txproject.retail_id(me)
        return _RID_OF[key]
    except Exception:
        return ""


_RID_OF: Dict[tuple, str] = {}


def _request_build(iso: Optional[str], strict: bool = False) -> str:
    """The build whose fonts judge a request: that of the disc it names, else of the
    one catalog open (``_sole_iso``), else USA (``txcodec.use_build``). ``strict``: a
    named disc that does not exist is refused (FileNotFoundError: a 404) instead of
    being answered with the USA rules (``txcodec.build_of`` says "us" for a file it
    cannot open, so a moved Japan disc got the USA language table)."""
    if FAKE or tc is None:
        return "us"
    if strict and iso:
        try:
            found = Path(str(iso)).expanduser().is_file()
        except OSError:
            found = False
        if not found:
            raise FileNotFoundError(f"no such disc image: {iso} (moved or deleted? choose the disc again)")
    iso = iso or _sole_iso() or ""
    return tc.build_of(iso) if iso else "us"


def _use_build(iso: Optional[str], strict: bool = False):
    return _nullctx() if tc is None else tc.use_build(_request_build(iso, strict))


def handle_get(handler, path: str, query) -> bool:
    if path != "/editor" and not path.startswith("/tx/"):
        return False
    if not _host_ok(handler):        # before the disc a request names is opened
        return _err(handler, 403, "editor routes answer on the loopback address only")
    q = _q(query)
    try:
        scope = _use_build(q.get("iso", "") or q.get("usa", ""), strict=path not in _NO_DISC_NEEDED)
    except FileNotFoundError as exc:
        return _err(handler, 404, str(exc))
    with scope:
        return _handle_get(handler, path, q)


def handle_post(handler, path: str, body_bytes: bytes, content_type: str = "") -> bool:
    if path != "/editor" and not path.startswith("/tx/"):
        return False
    # every guard before the disc a request names is opened
    if not _host_ok(handler):
        return _err(handler, 403, "editor routes answer on the loopback address only")
    if not secrets.compare_digest(handler.headers.get("X-TX-Token", ""), TOKEN):
        return _err(handler, 403, "missing or wrong X-TX-Token (reload the editor page)")
    if len(body_bytes or b"") > MAX_BODY:
        return _err(handler, 413, "request too large")
    try:
        body = json.loads((body_bytes or b"{}").decode("utf-8") or "{}")
    except ValueError as exc:
        return _err(handler, 400, f"body must be JSON ({exc})")
    if not isinstance(body, dict):
        return _err(handler, 400, "body must be a JSON object")
    iso = body.get("iso", "")
    try:
        scope = _use_build(iso if isinstance(iso, str) else "", strict=path not in _NO_DISC_NEEDED)
    except FileNotFoundError as exc:
        return _err(handler, 404, str(exc))
    with scope:
        return _handle_post(handler, path, body)


def _handle_get(handler, path: str, q: dict) -> bool:
    try:
        if path == "/editor":
            handler._send(200, page_html(), "text/html; charset=utf-8")
            return True
        if path == "/tx/cache":
            handler._send_json(200, cache_info())
            return True
        if path == "/tx/detect":
            handler._send_json(200, {"discs": [] if FAKE else detect_discs(q.get("iso", ""))})
            return True
        if path == "/tx/catalog":
            iso = q.get("iso", "")
            if not iso and not FAKE:
                return _err(handler, 400, "missing ?iso=")
            cat = get_catalog(iso)
            part = q.get("part", "main")
            if part == "rows":      # the old list-of-dicts shape, for scripts and debugging
                payload = {k: v for k, v in cat.items() if not k.startswith("_")}
                payload["fake"] = FAKE
                handler._send(200, json.dumps(payload, ensure_ascii=False), "application/json; charset=utf-8")
                return True
            if part not in ("main", "hidden"):
                return _err(handler, 400, "part must be main, hidden or rows")
            gz = "gzip" in (handler.headers.get("Accept-Encoding") or "").lower()
            body = catalog_part_bytes(cat, part, gz)
            headers = {"Vary": "Accept-Encoding"}
            if gz:
                headers["Content-Encoding"] = "gzip"
            handler._send(200, body, "application/json; charset=utf-8", headers)
            return True
        if path == "/tx/project":
            p = q.get("path", "")
            if not p:
                return _err(handler, 400, "missing ?path=")
            fp = Path(p).expanduser()
            if not fp.is_file():
                return _err(handler, 404, f"no project file at {fp}")
            with _PROJECT_LOCK:            # the project and the version a later save names belong together
                payload = {"path": str(fp), "project": txproject.load(str(fp)), "mtime": _mtime(fp)}
            handler._send_json(200, payload)
            return True
        if path == "/tx/languages":
            import txtarget
            _warm_fonts()
            ok, msg = txtarget.shaping_available()
            handler._send_json(200, {"languages": list_languages(q.get("q", "")),
                                     "registry": hasattr(txtarget, "languages"),
                                     "capacity": hasattr(txtarget, "capacity"),
                                     "shaping": {"ok": ok, "message": msg}})
            return True
        if path == "/tx/identify-source":
            handler._send_json(200, identify_source(q.get("path", "")))
            return True
        if path == "/tx/source":
            usa, src = q.get("usa", ""), q.get("src", "")
            if not usa or not src:
                return _err(handler, 400, "missing ?usa= or ?src=")
            job = source_job(usa, src)
            if job["state"] == "running":
                handler._send_json(200, {"state": "running", "log": job["log"]})
            elif job["state"] == "error":
                with _LOCK:      # let the next request try again (another disc, a fixed path)
                    _SOURCE_JOBS.pop(_source_key(usa, src), None)
                handler._send_json(200, {"state": "error", "error": job["error"]})
            else:
                gz = "gzip" in (handler.headers.get("Accept-Encoding") or "").lower()
                headers = {"Vary": "Accept-Encoding"}
                if gz:
                    headers["Content-Encoding"] = "gzip"
                handler._send(200, source_wire(job, gz), "application/json; charset=utf-8", headers)
            return True
        if path == "/tx/export-tsv":
            p = q.get("path", "")
            if not p:
                return _err(handler, 400, "missing ?path=")
            project = txproject.load(str(Path(p).expanduser()))
            cat = get_catalog(q["iso"]) if q.get("iso") else _current()
            if cat is None:
                return _err(handler, 409, "no catalog loaded yet; open a retail ISO first")
            text = txproject.export_tsv(project, cat["rows"], only_translated=q.get("only") == "1")
            name = Path(p).stem + ".tsv"
            handler._send(200, text, "text/tab-separated-values; charset=utf-8",
                          {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})
            return True
    except txproject.ProjectError as exc:
        return _err(handler, 400, str(exc))
    except (FileNotFoundError, LookupError) as exc:
        return _err(handler, 404, str(exc))
    except Exception as exc:
        return _err(handler, 500, f"{type(exc).__name__}: {exc}")
    return _err(handler, 404, "no such editor route")


_PROJECT_LOCK = threading.Lock()


def _body_target(body: dict) -> Optional[dict]:
    """The resolved target a check / preview request names (``target`` = the
    project's target, ``language`` = its language), or None for the builtin
    path (no target, or one that draws nothing new)."""
    if FAKE or not (body.get("target") or body.get("language")):
        return None
    try:
        t = resolve_target_body(body.get("target"), str(body.get("language") or ""))
    except Exception as exc:         # not checked as built in: the row says the setup is broken
        return {"kind": "invalid", "error": str(exc) or type(exc).__name__}
    return t if t.get("kind", "builtin") != "builtin" else None


def _backups(handler, body: dict) -> bool:
    """POST /tx/backups {path, action, ...}: list | checkpoint (label, project)
    | restore (backup) | copy (dest, project, overwrite). See txbackup."""
    p = str(body.get("path") or "")
    if not p or Path(p).suffix.lower() != ".json":
        return _err(handler, 400, "missing project path (.json)")
    fp = Path(p).expanduser()
    act = str(body.get("action") or "list")
    data = None
    if body.get("project") is not None:
        data = txproject.dumps(txproject.normalise(body["project"])).encode("utf-8")
    try:
        with _PROJECT_LOCK:
            if act == "list":
                pass
            elif act == "checkpoint":
                made = txbackup.checkpoint(str(fp), str(body.get("label") or ""), data)
                handler._send_json(200, {"made": made, "backups": txbackup.list_backups(str(fp)),
                                         "folder": str(txbackup.folder(str(fp)))})
                return True
            elif act == "restore":
                if body.get("mtime") and str(body["mtime"]) != _mtime(fp):
                    return _err(handler, 409, f"{fp.name} changed since this tab last saved it (another tab?): "
                                              f"reopen it, then restore")
                before = txbackup.restore(str(fp), str(body.get("backup") or ""))
                handler._send_json(200, {"before": before, "project": txproject.load(str(fp)),
                                         "mtime": _mtime(fp), "backups": txbackup.list_backups(str(fp)),
                                         "folder": str(txbackup.folder(str(fp)))})
                return True
            elif act == "copy":
                if data is None:
                    data = fp.read_bytes()
                out = txbackup.save_copy(data, str(body.get("dest") or ""), bool(body.get("overwrite")))
                handler._send_json(200, {"copy": out})
                return True
            else:
                return _err(handler, 400, f"unknown action {act!r}")
    except (txbackup.BackupError, txproject.ProjectError) as exc:
        return _err(handler, 422, str(exc))
    except OSError as exc:
        return _err(handler, 500, f"{type(exc).__name__}: {exc}")
    handler._send_json(200, {"backups": txbackup.list_backups(str(fp)), "folder": str(txbackup.folder(str(fp)))})
    return True


def _retail_id_of(iso: str) -> str:
    """The retail id of an image: from its loaded catalog when there is one
    (no read), else txproject.retail_id (about 6.5 MB read). No lock held."""
    try:
        p = Path(iso).expanduser()
        key = (str(p.resolve()), p.stat().st_mtime_ns)
    except OSError:
        return ""
    with _LOCK:
        cat = _CATALOGS.get(key)
    if cat is not None and cat.get("retail_id"):
        return str(cat["retail_id"])
    try:
        return txproject.retail_id(key[0])
    except Exception:           # not a readable Episode II image: the save goes on without an id
        return ""


def _mtime(fp: Path) -> str:
    """Version stamp of a project file (a string: ns mtimes exceed JS integers)."""
    try:
        return str(fp.stat().st_mtime_ns)
    except OSError:
        return ""


def _handle_post(handler, path: str, body: dict) -> bool:
    """The POST routes; ``handle_post`` has checked the host, the token and the body."""
    if path.startswith("/tx/play/"):            # Play in PCSX2: checkpoints + launch (playtest.py)
        import playtest
        return playtest.handle(handler, path, body)
    try:
        if path == "/tx/project":
            p = body.get("path") or ""
            if not p:
                return _err(handler, 400, "missing path")
            fp = Path(p).expanduser()
            if fp.suffix.lower() != ".json":
                return _err(handler, 400, "project files must end in .json")
            rid = None              # read before _PROJECT_LOCK: a save never waits on a disc read
            if isinstance(body.get("project"), dict) and not body["project"].get("retail_id") \
                    and body.get("iso") and not FAKE:
                rid = _retail_id_of(str(body["iso"]))
            rid_open = _open_rid(str(body.get("iso") or "")) if not FAKE else ""
            with _PROJECT_LOCK:
                if body.get("create") and fp.exists():
                    return _err(handler, 409, f"{fp} already exists; open it instead")
                # last-writer-wins would let a second tab (or another program)
                # silently drop translations: a save names the version it
                # started from, and a file changed since then is not replaced
                base = body.get("mtime")
                if not isinstance(body.get("project"), dict):
                    return _err(handler, 400, "missing project")
                want = str(body["project"].get("retail_id") or "")
                if want and rid_open and rid_open != "fake" and want != rid_open:
                    # a project of another disc is read-only while this disc is open: the page
                    # says so before it saves; this is the same rule for any other caller
                    handler._send_json(409, {
                        "error": f"{fp.name} is a project for {_disc_name(want)}, and the disc open is "
                                 f"{_disc_name(rid_open)}: it is read-only here and nothing was saved. Open or "
                                 f"make a project for this disc (step 2)",
                        "mismatch": True, "project_disc": want, "open_disc": rid_open})
                    return True
                if not body.get("create") and base and not fp.exists():
                    # "gone": the page then offers to save it again where it was (a POST with create)
                    handler._send_json(409, {"error": f"{fp.name} was deleted or moved since it was opened here; "
                                                      f"not recreated without asking", "gone": True})
                    return True
                if not body.get("create") and not base and fp.exists():
                    base = ""        # an update that names no version may not replace a file: answer with the file
                if base is not None and fp.exists() and str(base) != _mtime(fp):
                    handler._send_json(409, {
                        "error": f"{fp.name} was changed elsewhere (another editor tab?) since "
                                 f"it was opened here; not overwritten",
                        "conflict": True, "project": txproject.load(str(fp)),
                        "mtime": _mtime(fp)})
                    return True
                project = body["project"]
                if rid:
                    project["retail_id"] = rid
                backup, backup_error = None, None
                if not body.get("create") and fp.exists():
                    try:                 # the file as it was, at most every 10 minutes (txbackup)
                        backup = txbackup.auto(str(fp))
                    except OSError as exc:
                        backup_error = f"{type(exc).__name__}: {exc}"
                txproject.save(str(fp), project)
                handler._send_json(200, {"ok": True, "path": str(fp), "backup": backup, "backup_error": backup_error,
                                         "project": txproject.load(str(fp)), "mtime": _mtime(fp)})
            return True
        if path == "/tx/backups":
            return _backups(handler, body)
        if path == "/tx/cache/clear":
            import txcache
            res = txcache.clear()
            res["note"] = ("the files are gone; a disc already open in this window stays in memory until "
                           "the editor is closed")
            handler._send_json(200, res)
            return True
        if path == "/tx/preflight":
            # the build's own checks over the whole project, nothing written (txbuild.preflight);
            # "glyphs": false leaves drawing the new letters to the build that follows
            iso = body.get("iso")
            if not isinstance(body.get("project"), dict):
                return _err(handler, 400, "missing project")
            if FAKE or not iso:
                # (a real editor with no disc named has checked nothing: not a pass)
                handler._send_json(200, {"ok": bool(FAKE), "errors": {}, "warnings": {}, "edits": 0, "drafts": 0,
                                         "script": False, "planned": False,
                                         "notes": ["no disc: nothing to check against"]})
                return True
            import txbuild
            import txtarget
            with txtarget._PREVIEW_LOCK:       # the letters are drawn by the kit's language tool, one caller at a time
                res = txbuild.preflight(txproject.normalise(body["project"]), str(iso),
                                        glyphs=body.get("glyphs") is not False)
            handler._send_json(200, res)
            return True
        if path == "/tx/custom-language":
            handler._send_json(200, custom_language(str(body.get("name", "")), str(body.get("sample", "")),
                                                    str(body.get("code", "") or "")))
            return True
        if path == "/tx/fonts":
            t = resolve_target_body(body.get("target"), str(body.get("language", "")))
            t["sample"] = str((body.get("target") or {}).get("sample", "") or "")
            chars = needed_letters(t, str(body.get("chars", ""))[:20000])
            prefer = [str(x) for x in body.get("prefer") or []] + [t.get("name", "")]
            # the right regional forms of Han characters and the usual system face per script
            sc = str(t.get("script") or "")
            code = str(t.get("code") or "")
            prefer += {"Hans": ["PingFang SC", "Heiti SC"], "Hant": ["PingFang TC", "Heiti TC"],
                       "Kore": ["Apple SD Gothic Neo"], "Jpan": ["Hiragino Sans"]}.get(sc, [])
            if code == "ja":
                prefer += ["Hiragino Sans"]
            elif code.startswith("zh") and not sc:
                prefer += ["PingFang SC" if "Hant" not in code else "PingFang TC"]
            handler._send_json(200, {"chars": chars, "fonts": rank_fonts(chars, prefer)})
            return True
        if path == "/tx/font-info":
            try:
                handler._send_json(200, font_info(str(body.get("path", "")), str(body.get("chars", ""))[:20000]))
            except ValueError as exc:
                return _err(handler, 422, str(exc))
            return True
        if path == "/tx/target-preview":
            iso = body.get("iso") or (_current() or {}).get("_iso")
            if not iso:
                return _err(handler, 409, "choose the disc first (step 1): the preview uses its fonts")
            handler._send_json(200, target_preview(str(iso), body.get("target") or {},
                                                   str(body.get("text", "")), str(body.get("face", "font1"))))
            return True
        if path == "/tx/capacity":
            iso = body.get("iso") or (_current() or {}).get("_iso")
            if not iso:
                return _err(handler, 409, "choose the disc first (step 1)")
            res = target_capacity(str(iso), body.get("target") or {}, body.get("edits") or {})
            handler._send_json(200, {"available": res is not None, "capacity": res})
            return True
        if path == "/tx/check":
            cat = _rows_for(body)
            idx = cat["_index"]
            iso = cat.get("_iso")
            target = _body_target(body)
            out = {}
            for it in body.get("items") or []:
                row = idx.get(it.get("id"))
                if row is None:
                    out[it.get("id")] = {"ok": False, "errors": ["unknown id"], "warnings": [],
                                         "nbytes": None, "px": None}
                    continue
                others = None
                if row.get("cat") == "Movie subtitles" and isinstance(body.get("edits"), dict):
                    # the other translated lines of the movie: they share its byte room
                    stem = row["id"].rsplit(":", 1)[0] + ":"
                    others = [(idx.get(k), str(v)) for k, v in body["edits"].items()
                              if isinstance(k, str) and k.startswith(stem)]
                out[row["id"]] = check_one(row, str(it.get("text", "")), iso, target, others)
            handler._send_json(200, {"results": out})
            return True
        if path == "/tx/wrap":
            cat = _rows_for(body)
            row = cat["_index"].get(body.get("id"))
            if row is None:
                return _err(handler, 404, "unknown id")
            text = str(body.get("text", ""))
            target = _body_target(body)
            kind = (target or {}).get("kind", "builtin")
            if FAKE or not cat.get("_iso") or kind not in ("builtin", "script-hybrid", "script") or (
                    kind == "script" and (target or {}).get("rtl")):
                handler._send_json(200, {"text": text, "changed": False})
                return True
            # script-hybrid and a left-to-right new script: the letters the game font lacks are
            # measured as "m" (about as wide as a drawn glyph; check_one does the same)
            stand_in = ""
            if kind in ("script-hybrid", "script"):
                import txtarget
                stand_in = txtarget.coverage(text, target, row.get("font") or "field", _face(row))["glyph"]
            new = wrap_text(row, text, str(cat["_iso"]), stand_in)
            handler._send_json(200, {"text": new, "changed": new != text})
            return True
        if path == "/tx/preview":
            cat = _rows_for(body)
            row = cat["_index"].get(body.get("id"))
            if row is None:
                return _err(handler, 404, "unknown id")
            iso = cat.get("_iso")
            if FAKE and not (iso and Path(str(iso)).is_file()):
                return _err(handler, 409, "TX_FAKE: give a real ISO path to render previews")
            try:
                res = preview_png(row, str(body.get("text", "")), str(iso), _body_target(body))
            except ValueError as exc:   # includes txcodec.TxEncodeError
                return _err(handler, 422, str(exc))
            handler._send_json(200, res)
            return True
        if path == "/tx/import-tsv":
            cat = _rows_for(body)
            project, n, problems = txproject.import_tsv(
                str(body.get("tsv", "")), body.get("project") or txproject.new_project(),
                cat["rows"], state=body.get("state") or "draft")
            handler._send_json(200, {"project": project, "applied": n, "problems": problems})
            return True
        if path == "/tx/group":
            op = body.get("op")
            if op == "format":
                items = [(int(n), str(t)) for n, t in body.get("items") or []]
                handler._send_json(200, {"text": txproject.format_group(items, body.get("language", ""))})
                return True
            if op == "parse":
                parsed, notes = txproject.parse_group(str(body.get("text", "")))
                handler._send_json(200, {"items": {str(k): v for k, v in parsed.items()},
                                         "notes": notes})
                return True
            return _err(handler, 400, "op must be 'format' or 'parse'")
    except txproject.ProjectError as exc:
        return _err(handler, 400, str(exc))
    except (FileNotFoundError, LookupError) as exc:
        return _err(handler, 404, str(exc))
    except Exception as exc:
        return _err(handler, 500, f"{type(exc).__name__}: {exc}")
    return _err(handler, 404, "no such editor route")


# ---------------------------------------------------------------------------
# standalone harness (dev + selftest) — mirrors gui.Handler's helpers
# ---------------------------------------------------------------------------

def _make_server(port: int):
    import http.server
    import socketserver
    from urllib.parse import urlparse

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def _send(self, status, body, content_type="text/plain", extra_headers=None):
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra_headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _send_json(self, status, payload):
            self._send(status, json.dumps(payload), "application/json")

        def do_GET(self):  # noqa: N802
            url = urlparse(self.path)
            if handle_get(self, url.path, url.query):
                return
            if url.path == "/":
                return self._send(302, "", extra_headers={"Location": "/editor"})
            if url.path in ("/detect", "/browse-fs"):
                import gui
                if url.path == "/detect":
                    return self._send_json(200, {"isos": gui.detect_isos(), "default_iso": ""})
                q = _q(url.query)
                return self._send_json(200, gui.list_dir(q.get("path", ""), q.get("filter") or None))
            self._send(404, "not found")

        def do_POST(self):  # noqa: N802
            url = urlparse(self.path)
            n = int(self.headers.get("Content-Length", "0") or 0)
            body = self.rfile.read(n) if n else b""
            if handle_post(self, url.path, body, self.headers.get("Content-Type", "")):
                return
            self._send(404, "not found")

    class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
        daemon_threads = True
        allow_reuse_address = True

    return S(("127.0.0.1", port), H)


def selftest(iso: Optional[str]) -> int:
    """Drive every route through a real socket with urllib."""
    import tempfile
    import urllib.request
    global FAKE
    FAKE = not iso
    srv = _make_server(0)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    ok = True

    def check(cond, what):
        nonlocal ok
        print(("ok   " if cond else "FAIL ") + what)
        ok = ok and bool(cond)

    def req(method, path, body=None, token=True):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(base + path, data=data, method=method)
        r.add_header("Content-Type", "application/json")
        if token:
            r.add_header("X-TX-Token", TOKEN)
        try:
            with urllib.request.urlopen(r, timeout=600) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    check(not _named_after("Palatino", ["Latin"]) and not _named_after("Hannotate SC", ["Han"])
          and _named_after("Noto Sans NKo", ["N'Ko"]) and _named_after("NotoSansCherokee-Regular", ["Cherokee"])
          and _named_after("Apple SD Gothic Neo", ["Apple SD Gothic Neo"]) and _named_after("Arial Hebrew", ["Hebrew"]),
          "font ranking: a family is named after a language only by whole name parts (Palatino is not Latin)")
    st, raw = req("GET", "/tx/detect")
    check(st == 200 and isinstance(json.loads(raw).get("discs"), list), "GET /tx/detect")
    st, page = req("GET", "/editor")
    check(st == 200 and TOKEN.encode() in page and b"__TX_TOKEN__" not in page, "GET /editor injects token")
    # the detect re-poll is bounded by wall-clock time (each ask can wait DETECT_WAIT)
    check(b"const detectUntil = Date.now() + 5 * 60 * 1000;" in page and b"n < 24 &&" not in page
          and DETECT_WAIT < 60, "editor detect re-poll is time-bounded (5 min)")
    isoq = quote(iso or "fake")
    import gzip
    import time
    from txcatalog import expand
    t0 = time.time()
    st, raw = req("GET", f"/tx/catalog?iso={isoq}")
    cat = json.loads(raw) if st == 200 else {}
    st2, raw2 = req("GET", f"/tx/catalog?iso={isoq}&part=hidden")
    hid = json.loads(raw2) if st2 == 200 else {"n": 0, "col": {}, "dict": {}}
    rows = (expand(cat) if cat.get("n") else []) + (expand(hid) if hid.get("n") else [])
    check(st2 != 200 or (bool(cat.get("rev")) and cat.get("rev") == hid.get("rev")),
          "both catalog parts carry the same revision (the page refuses hidden rows of another read)")
    check(st == 200 and st2 == 200 and rows and len(rows) == cat.get("total"),
          f"GET /tx/catalog main {cat.get('n')} + hidden {hid.get('n')} rows "
          f"({len(raw):,} + {len(raw2):,} B, {time.time() - t0:.2f} s)")
    start = cat.get("start") or {}
    check(isinstance(start.get("screens"), list) and start.get("header") and start.get("pictures"),
          f"the catalog carries the start-of-game table ({len(start.get('screens') or [])} screens, "
          f"{len(start.get('pictures') or [])} pictures)")
    hdr = {"src": "  Select", "small_font": "note"}
    import txbuild as _tb
    P = "txt:0:yosikawa/MainMenu.txd:"
    padded, ids = _tb.pad_menu_ends({
        P + "0382": "Subt\u00edtulos: s\u00ed",                 # one-byte í at the end
        P + "0380": "S\u00ed.",                                 # a full stop after it
        P + "0381": "R\u00e9serve \u00d7",                      # × is a pair (A1 DF), as retail "Stock ×"
        P + "0383": "\u27e682\u27e7\u27e683\u27e7\u27e681\u27e7",   # three one-byte glyph codes (Russian "нет")
        P + "0384": "\u27e682\u27e7\u27e683\u27e7",             # two
        P + "0385": "s\u00ed\nno, caf\u00e9\nfin",              # a break after í and after é
        "txt:0:cf/en/sc8001.sbl:0006": "s\u00ed"})              # not a menu string
    check(sorted(ids) == [P + "0382", P + "0383", P + "0385"]
          and padded[P + "0382"].endswith("s\u00ed ") and padded[P + "0383"].endswith("\u27e7 ")
          and padded[P + "0385"] == "s\u00ed \nno, caf\u00e9 \nfin" and padded[P + "0381"].endswith("\u00d7")
          and _tb.menu_line_dangles(b"s\xed") and not _tb.menu_line_dangles(b"s\xed ")
          and not _tb.menu_line_dangles(b"\xa1\xdf") and not _tb.menu_line_dangles(b""),
          "a menu line that would take its own end gets a space from the build (typed letters and new ones, "
          "each line of a string); a pair such as \u00d7 and a line ending in a full stop are left alone")
    check(_small_font_note(hdr, "  \u0627\u062e\u062a\u0631") == "note" and _small_font_note(hdr, "  Elige") is None
          and _small_font_note(hdr, "  Select") is None and _small_font_note({"src": "x"}, "\u0627") is None,
          "the header-font note: new letters on a header row only")
    bm = {"src": "$col808080;I'll charge EC to 200.\u00a1\u00fc"}
    check(_end_mark_note(bm, "Cobrar\u00e9 200 EC.") and _end_mark_note(bm, "Cobrar\u00e9 200 EC.\u00a1\u00fc") is None
          and _end_mark_note(bm, bm["src"]) is None and _end_mark_note({"src": "Costs \u00a35"}, "x") is None,
          "the battle end mark note: only when a translation drops \u00a1\u00fc")
    if iso:
        st, hraw = req("POST", "/tx/check", {"iso": iso, "items": [
            {"id": "exe:BOOT:0068b688", "text": "  Elige"},
            {"id": "txt:0:yosikawa/MainMenu.txd:0009", "text": "E.S. \u00c1sher"},
            {"id": "txt:0:yosikawa/MainMenu.txd:0207", "text": "\u00bfBuscar datos de Episode I?"}]})
        res = json.loads(hraw).get("results", {}) if st == 200 else {}
        hw = lambda i: any("small header font" in w for w in (res.get(i) or {}).get("warnings", []))
        check(st == 200 and not hw("exe:BOOT:0068b688") and hw("txt:0:yosikawa/MainMenu.txd:0009")
              and not hw("txt:0:yosikawa/MainMenu.txd:0207"),
              f"check: the header-font warning on a name-card row with a new letter, not on Latin or a "
              f"normal row ({ {k: v.get('warnings') for k, v in res.items()} })")
        scr = {s["key"]: s for s in start.get("screens") or []}
        check(scr.get("clear") and "txt:0:yosikawa/MainMenu.txd:0520" in scr["clear"]["ids"]
              and scr.get("opening") and "txt:0:cf/en/sc8001.sbl:0006" in scr["opening"]["ids"],
              "start-of-game screens on the disc: clear data check (Yes 0520) and the opening scene (sc8001 0006)")
    st, legacy = req("GET", f"/tx/catalog?iso={isoq}&part=rows")
    lrows = json.loads(legacy).get("rows", []) if st == 200 else []
    check(sorted(r["id"] for r in lrows) == sorted(r["id"] for r in rows), "part=rows has the same ids")
    r = urllib.request.Request(base + f"/tx/catalog?iso={isoq}", headers={"Accept-Encoding": "gzip"})
    with urllib.request.urlopen(r, timeout=600) as resp:
        enc, zbody = resp.headers.get("Content-Encoding"), resp.read()
    check(enc == "gzip" and gzip.decompress(zbody) == raw,
          f"gzip when accepted ({len(zbody):,} B)")
    edit = next((r for r in rows if not r["lock"] and not r.get("hide") and r["font"] == "field"
                 and r.get("ctl") != "sjis"), rows[0] if rows else None)
    st, _ = req("POST", "/tx/check", {"items": [{"id": edit["id"], "text": "x"}]}, token=False)
    check(st == 403, "POST without token -> 403")
    st, raw = req("POST", "/tx/check", {"items": [{"id": edit["id"], "text": edit["src"]},
                                                 {"id": "nope", "text": "x"}]})
    res = json.loads(raw).get("results", {}) if st == 200 else {}
    check(st == 200 and edit["id"] in res and res["nope"]["ok"] is False, f"POST /tx/check {res.get(edit['id'])}")
    with tempfile.TemporaryDirectory() as td:
        pp = os.path.join(td, "proj (fr).json")
        proj = txproject.new_project("fr", cat.get("retail_id", ""))
        proj["translations"][edit["id"]] = {"text": "Élan « ¿sí? »\nœ", "state": "done"}
        st, _ = req("POST", "/tx/project", {"path": pp, "project": proj})
        st2, raw = req("GET", "/tx/project?path=" + quote(pp))
        check(st == 200 and st2 == 200 and json.loads(raw)["project"]["translations"] == proj["translations"],
              "project save/load")
        st, _ = req("POST", "/tx/project", {"path": pp, "create": True, "project": proj})
        check(st == 409, "create refuses to overwrite")
        # two tabs: B saves from the version it opened after A already saved over it
        m0 = json.loads(raw)["mtime"]
        a = dict(proj, translations={**proj["translations"], "x:a": {"text": "A", "state": "draft"}})
        st, ra = req("POST", "/tx/project", {"path": pp, "project": a, "mtime": m0})
        b = dict(proj, translations={**proj["translations"], "x:b": {"text": "B", "state": "draft"}})
        st2, rb = req("POST", "/tx/project", {"path": pp, "project": b, "mtime": m0})
        on_disk = txproject.load(pp)["translations"]
        check(st == 200 and st2 == 409 and json.loads(rb).get("conflict") and "x:a" in on_disk
              and "x:b" not in on_disk, "a save from a stale version is refused (409), not last-writer-wins")
        st, _ = req("POST", "/tx/project", {"path": pp, "project": b, "mtime": json.loads(ra)["mtime"]})
        check(st == 200, "a save naming the current version goes through")
        st, tsv = req("GET", f"/tx/export-tsv?path={quote(pp)}&iso={isoq}")
        st2, raw = req("POST", "/tx/import-tsv", {"tsv": tsv.decode("utf-8"), "project": txproject.new_project("fr")})
        back = json.loads(raw) if st2 == 200 else {}
        check(st == 200 and back.get("applied") == 1 and
              back["project"]["translations"][edit["id"]]["text"] == "Élan « ¿sí? »\nœ",
              f"TSV export/import round-trip ({back.get('problems')})")
    _measure_unit_tests(check)
    with tempfile.TemporaryDirectory() as td:
        pp = os.path.join(td, "p.json")
        st, _ = req("POST", "/tx/project", {"path": pp, "create": True})
        check(st == 400 and not os.path.exists(pp), f"a save with no project is refused ({st})")
        st, _ = req("POST", "/tx/project", {"path": pp, "create": True, "project": txproject.new_project("fr")})
        st2, raw = req("POST", "/tx/project", {"path": pp, "project": txproject.new_project("de")})
        check(st == 200 and st2 == 409 and json.loads(raw).get("conflict"),
              f"an update that names no version does not replace the file ({st2})")
        m = json.loads(raw).get("mtime")
        # restore from a tab whose copy is stale: refused, the file stays as it is
        st, raw = req("POST", "/tx/backups", {"path": pp, "action": "checkpoint", "label": "t"})
        bk = (json.loads(raw).get("made") or "") if st == 200 else ""
        st, _ = req("POST", "/tx/backups", {"path": pp, "action": "restore", "backup": bk, "mtime": "1"})
        check(bool(bk) and st == 409, f"a restore from a tab that opened an older version is refused ({st})")
        st, raw = req("POST", "/tx/backups", {"path": pp, "action": "restore", "backup": bk, "mtime": m})
        check(st == 200, f"a restore naming the current version goes through ({st})")
        m = json.loads(raw).get("mtime", m)
        os.remove(pp)
        st, raw = req("POST", "/tx/project", {"path": pp, "project": txproject.new_project("de"), "mtime": m})
        check(st == 409 and not os.path.exists(pp) and json.loads(raw).get("gone") is True,
              f"a project deleted since it was opened is not recreated, and the reply says it is gone ({st})")
        st, raw = req("POST", "/tx/project", {"path": pp, "project": txproject.new_project("de"), "create": True})
        check(st == 200 and os.path.exists(pp), f"saving it again where it was (create) writes it ({st})")
    st, raw = req("POST", "/tx/group", {"op": "format", "items": [[1, "a\nb"], [2, "c"]]})
    txt = json.loads(raw)["text"]
    st2, raw = req("POST", "/tx/group", {"op": "parse", "text": "noise\n" + txt})
    check(json.loads(raw)["items"] == {"1": "a\nb", "2": "c"}, "group format/parse")
    if iso:
        # a request that names a disc that is gone is refused, not answered with the USA
        # rules; a save still goes through (it needs no disc)
        gone_iso = os.path.join(tempfile.gettempdir(), "xs2-no-such-disc-%d.iso" % os.getpid())
        st, raw = req("GET", f"/tx/languages?q=fr&iso={quote(gone_iso)}")
        check(st == 404 and "no such disc image" in json.loads(raw).get("error", ""),
              f"a request naming a disc that is gone is a 404, not the USA rules ({st})")
        with tempfile.TemporaryDirectory() as td2:
            pp2 = os.path.join(td2, "gone-disc (fr).json")
            pr = dict(txproject.new_project("fr"), retail_id="0" * 40)
            st, raw = req("POST", "/tx/project", {"path": pp2, "project": pr, "create": True, "iso": gone_iso})
            check(st == 200 and os.path.exists(pp2), f"a project still saves while its disc is gone ({st})")
            # a project of another disc is read-only while this disc is open (the catalog is in memory)
            pp3 = os.path.join(td2, "other-disc (fr).json")
            st, raw = req("POST", "/tx/project", {"path": pp3, "project": pr, "create": True, "iso": iso})
            j3 = json.loads(raw) if raw else {}
            check(st == 409 and j3.get("mismatch") and not os.path.exists(pp3) and "read-only" in j3.get("error", ""),
                  f"a save of a project made for another disc is refused ({st})")
        # a later catalog load (another tab, another image) must not change what
        # a request that names its image is checked against
        with _LOCK:
            _CATALOGS[("<other>", 0)] = {"rows": [], "_index": {}, "_iso": None}
        st, raw = req("POST", "/tx/check", {"items": [{"id": edit["id"], "text": edit["src"]}], "iso": iso})
        check(st == 200 and json.loads(raw)["results"][edit["id"]]["ok"],
              "check names its image: another catalog loaded later does not answer it")
        st2, _ = req("POST", "/tx/check", {"items": [{"id": edit["id"], "text": edit["src"]}]})
        check(st2 == 404, f"with two discs open, a check that names no disc is refused ({st2}), "
                          f"not answered from the other disc")
        with _LOCK:
            del _CATALOGS[("<other>", 0)]
        tut = next((r for r in rows if r["lock"] and "tutorial command" in r["lock"]), None)
        if tc.build_of(iso) == "jp":
            # a Japan disc: no program strings (USA build only); its font has Cyrillic and kanji
            # but no accented Latin; dialogue a pushtext alone names may grow (sb.rewrite_inline)
            fld = next(r for r in rows if r["cat"].startswith("Dialogue") and r["cat"].endswith("field")
                       and not r["lock"] and not r["hide"] and r["lim"] is None)
            st, raw = req("POST", "/tx/check", {"items": [
                {"id": fld["id"], "text": "[Канаан]Что это? Точка сохранения, и она гораздо длиннее оригинала."},
                {"id": edit["id"], "text": "\u00bfQu\u00e9?"}], "iso": iso})
            res = json.loads(raw)["results"]
            check(res[fld["id"]]["ok"], f"Japan disc: a Russian line longer than the original checks OK "
                                        f"({res[fld['id']]['errors'][:1]})")
            check(not res[edit["id"]]["ok"], f"Japan disc: accented Spanish is refused, its font lacks the letters "
                                             f"({res[edit['id']]['errors'][:1]})")
            st, raw = req("GET", "/tx/languages?iso=" + quote(iso))
            kinds = {l["code"]: l["kind"] for l in json.loads(raw).get("languages", [])}
            check(kinds.get("ru") == "builtin" and kinds.get("ja") == "builtin" and kinds.get("es") == "script-hybrid",
                  f"Japan disc: the language list judges its font (ru {kinds.get('ru')}, ja {kinds.get('ja')}, "
                  f"es {kinds.get('es')})")
            ready = {l["code"]: l.get("ready") for l in json.loads(raw).get("languages", [])}
            st, raw = req("POST", "/tx/check", {"items": [{"id": edit["id"], "text": "\u00bfQu\u00e9?"}], "iso": iso,
                                                "target": {"code": "es"}, "language": "es"})
            said = " ".join(json.loads(raw)["results"][edit["id"]]["errors"]) if st == 200 else ""
            check(ready.get("ru") == "ready" and ready.get("es") == "none" and ready.get("fr") == "none"
                  and ready.get("ar") == "none" and "Japan" in said and "font file" not in said,
                  f"Japan disc: a language that needs new letters is marked as needing a USA disc, and a line "
                  f"with such a letter says so instead of asking for a font ({said[:90]})")
            st, raw = req("POST", "/tx/preflight", {"iso": iso, "glyphs": False, "project": dict(
                txproject.new_project("es", cat.get("retail_id", "")),
                translations={edit["id"]: {"text": "\u00bfQu\u00e9?", "state": "done"}})})
            pf = json.loads(raw) if st == 200 else {}
            check(st == 200 and not pf.get("ok") and any("USA disc" in n for n in pf.get("notes", [])),
                  f"Japan disc: the whole-project check says new letters need a USA disc ({pf.get('notes')})")
            srv.shutdown()
            print("selftest", "passed" if ok else "FAILED")
            return 0 if ok else 1
        slot = next(r for r in rows if r["fam"] == "exe" and not r["lock"] and not r["hide"] and r["lim"]
                    and "\u27e6" not in r["src"])
        fld = next(r for r in rows if r["cat"].startswith("Dialogue") and r["cat"].endswith("field")
                   and not r["lock"] and not r["hide"])
        oe = "C\u0153ur"
        items = [{"id": slot["id"], "text": slot["src"] + "x" * (slot["lim"] + 1)},
                 {"id": fld["id"], "text": "[Canaan]\u00bfQu\u00e9 es esto? \u00a1Un punto de guardado!"},
                 {"id": edit["id"], "text": oe}]
        if tut:
            items.append({"id": tut["id"], "text": "Bonjour"})
        st, raw = req("POST", "/tx/check", {"items": items, "iso": iso})
        res = json.loads(raw)["results"]
        check(not res[slot["id"]]["ok"] and any("slot" in e or "room" in e for e in res[slot["id"]]["errors"]),
              f"a program string over its slot is an error in the editor, as in the build "
              f"({res[slot['id']]['errors'][:1]})")
        check(res[fld["id"]]["ok"] and res[fld["id"]].get("px"),
              f"Spanish with inverted marks and accents checks OK and is measured ({res[fld['id']].get('px')} px)")
        check(not res[edit["id"]]["ok"], f"the oe ligature is refused for a language the font draws as it is "
                                         f"({res[edit['id']]['errors'][:1]})")
        if tut:
            check(not res[tut["id"]]["ok"], "a tutorial command is locked")
        import txtarget
        ttf = txtarget._find_font("Arial.ttf", "DejaVuSans.ttf", "arial.ttf")
        if ttf:
            tgt = {"code": "fr", "font": ttf}
            st, raw = req("POST", "/tx/check", {"items": [{"id": edit["id"], "text": oe}], "iso": iso,
                                                "target": tgt, "language": "fr"})
            r1 = json.loads(raw)["results"][edit["id"]]
            check(r1["ok"] and r1.get("glyphs") == "\u0153", f"with a font chosen, the oe ligature is a new letter ({r1})")
            st, raw = req("POST", "/tx/preview", {"id": edit["id"], "text": oe + " na\u00eff", "iso": iso,
                                                  "target": tgt, "language": "fr"})
            prv = json.loads(raw) if raw else {}
            check(st == 200 and str(prv.get("png", "")).startswith("data:image/png;base64,")
                  and "font_label" in prv, f"preview with a new letter ({st} {str(prv)[:80]})")
            st, raw = req("POST", "/tx/target-preview", {"iso": iso, "target": {"code": "ru", "font": ttf},
                                                         "text": "\u041f\u0440\u0438\u0432\u0435\u0442"})
            tp = json.loads(raw) if raw else {}
            check(st == 200 and tp.get("pngs"), f"the Try-it box draws Russian ({st} {str(tp)[:100]})")
        _measure_iso_tests(check, req, rows, iso, ttf)
        st, raw = req("GET", "/tx/languages?q=span")
        langs = json.loads(raw).get("languages", []) if st == 200 else []
        check(any(p["code"] == "es" and p["kind"] == "builtin" for p in langs), "GET /tx/languages: Spanish is built in")
        # a few missing Latin letters: nothing to choose, the kit's own font has them
        st, raw = req("GET", "/tx/languages?iso=" + isoq)
        by = {p["code"]: p for p in (json.loads(raw).get("languages", []) if st == 200 else [])}
        fr = by.get("fr", {})
        check(fr.get("kind") == "script-hybrid" and fr.get("ready") == "auto" and "DejaVu" in str(fr.get("font_auto"))
              and by.get("es", {}).get("ready") == "ready" and by.get("ru", {}).get("ready") == "font"
              and by.get("de", {}).get("ready") == "auto",
              f"GET /tx/languages: French and German are ready with a few letters added from "
              f"{fr.get('font_auto')}; Russian needs a font chosen")
        st, raw = req("POST", "/tx/check", {"items": [{"id": edit["id"], "text": oe}], "iso": iso,
                                            "target": {"code": "fr"}, "language": "fr"})
        r0 = json.loads(raw)["results"][edit["id"]] if st == 200 else {}
        st, raw = req("POST", "/tx/preview", {"id": edit["id"], "text": oe, "iso": iso,
                                              "target": {"code": "fr"}, "language": "fr"})
        prv = json.loads(raw) if raw else {}
        st2, raw = req("POST", "/tx/target-preview", {"iso": iso, "target": {"code": "fr"}, "text": oe})
        tp = json.loads(raw) if raw else {}
        check(r0.get("ok") and r0.get("glyphs") == "\u0153" and st == 200 and "DejaVu" in str(prv.get("font_label"))
              and st2 == 200 and tp.get("pngs") and tp.get("font_auto") is True,
              f"French with no font chosen: the oe ligature checks OK and is drawn from the kit's font in the "
              f"line preview and the Try-it box ({r0.get('errors')}, {prv.get('font_label')})")
        # the whole-project check (txbuild.preflight): what the build would refuse, row by row
        lockrow = next(r for r in rows if r["lock"])
        okp = dict(txproject.new_project("fr", cat.get("retail_id", "")),
                   translations={edit["id"]: {"text": oe, "state": "done"}})
        badp = dict(okp, translations={**okp["translations"], lockrow["id"]: {"text": "Bonjour", "state": "done"}})
        st, raw = req("POST", "/tx/preflight", {"project": badp, "iso": iso, "glyphs": False})
        pf = json.loads(raw) if st == 200 else {}
        check(st == 200 and not pf.get("ok") and lockrow["id"] in pf.get("errors", {}),
              f"POST /tx/preflight names a translation the build would refuse ({pf.get('errors')})")
        st, raw = req("POST", "/tx/preflight", {"project": okp, "iso": iso})
        pf = json.loads(raw) if st == 200 else {}
        st2, _ = req("POST", "/tx/preflight", {"iso": iso})
        st3, _ = req("POST", "/tx/preflight", {"project": okp, "iso": iso}, token=False)
        check(st == 200 and pf.get("ok") and pf.get("script") and pf.get("planned")
              and any("DejaVu Sans" in n for n in pf.get("notes", [])) and st2 == 400 and st3 == 403,
              f"POST /tx/preflight passes a French project with no font, its letters drawn as in a build "
              f"({pf.get('notes')}); no project is a 400, no token a 403")
        st, raw = req("POST", "/tx/preview", {"id": edit["id"], "text": edit["src"]})
        prv = json.loads(raw) if raw else {}
        check(st == 200 and str(prv.get("png", "")).startswith("data:image/png;base64,"),
              f"POST /tx/preview ({st} {str(prv)[:120]})")
    st, raw = req("GET", "/tx/cache")
    ci = json.loads(raw) if st == 200 else {}
    st2, _ = req("POST", "/tx/cache/clear", {}, token=False)
    check(st == 200 and ci.get("path") and "bytes" in ci and st2 == 403,
          f"GET /tx/cache says where the cache is ({ci.get('path')}, {ci.get('bytes', 0) / 1e6:.1f} MB); "
          f"clearing needs the token")
    if not iso:
        st, raw = req("POST", "/tx/preflight", {"project": txproject.new_project("fr")})
        check(st == 200 and json.loads(raw).get("ok") is bool(FAKE) and json.loads(raw).get("notes"),
              "POST /tx/preflight with no disc answers that nothing was checked (not a pass)")
    was = os.environ.get("XS2_EDITOR_ONLY")
    os.environ["XS2_EDITOR_ONLY"] = "1"
    try:
        solo = page_html()
    finally:
        if was is None:
            os.environ.pop("XS2_EDITOR_ONLY", None)
        else:
            os.environ["XS2_EDITOR_ONLY"] = was
    check(BACK_LINK in page.decode("utf-8") and "Extractor cards" not in solo and "guide-link" in solo,
          "the stand-alone Translation Editor's page has no link back to extractor cards")
    _lock_tests(check, req)
    _detect_tests(check)
    srv.shutdown()
    print("selftest", "passed" if ok else "FAILED")
    return 0 if ok else 1


def _lock_tests(check, req) -> None:
    """F44: a cold catalog build (a fake builder that waits on a gate) holds up
    nothing but the requests for that same disc: a save, a project read and
    another disc's catalog all answer meanwhile; one build per disc; an error
    reaches every waiter and the next request tries again."""
    import tempfile
    import time
    global FAKE, _build_catalog, _warm_families
    gate, started, calls = threading.Event(), threading.Event(), []

    def slow(path: str) -> dict:
        calls.append(path)
        if path.endswith("slow.iso"):
            started.set()
            gate.wait(60)
        if path.endswith("bad.iso"):
            time.sleep(0.3)
            raise RuntimeError("cannot read this one")
        return {"rows": [{"id": "x:" + Path(path).stem, "src": "a"}], "cats": [], "retail_id": "", "notes": []}
    saved = (FAKE, _build_catalog, _warm_families)
    td = tempfile.mkdtemp(prefix="xs2-lock-")
    td = str(Path(td).resolve())            # the builder is handed resolved paths (/private/var on macOS)
    isos = {n: os.path.join(td, n + ".iso") for n in ("slow", "other", "bad")}
    for fp in isos.values():
        with open(fp, "wb") as fh:
            fh.write(b"\0" * 4096)
    keys = []
    try:
        FAKE, _build_catalog, _warm_families = False, slow, (lambda iso: None)
        got: dict = {}
        t1 = threading.Thread(target=lambda: got.__setitem__(1, get_catalog(isos["slow"])), daemon=True)
        t2 = threading.Thread(target=lambda: got.__setitem__(2, get_catalog(isos["slow"])), daemon=True)
        t1.start()
        check(started.wait(10), "lock test: the slow fake catalog build has started")
        t2.start()
        pp = os.path.join(td, "proj.json")
        t = time.time()
        st, raw = req("POST", "/tx/project", {"path": pp, "create": True, "iso": isos["slow"],
                                              "project": txproject.new_project("fr")})
        m = json.loads(raw).get("mtime") if st == 200 else None
        st2, _ = req("POST", "/tx/project", {"path": pp, "mtime": m,
                                             "project": dict(txproject.new_project("fr"),
                                                             translations={"a": {"text": "b", "state": "done"}})})
        st3, _ = req("GET", f"/tx/project?path={quote(pp)}")
        dt = time.time() - t
        check(st == 200 and st2 == 200 and st3 == 200 and dt < 5 and not gate.is_set(),
              f"lock test: create, save and read a project while a catalog build runs ({st} {st2} {st3}, {dt:.2f} s)")
        t = time.time()
        oc = get_catalog(isos["other"])
        check(oc["rows"][0]["id"] == "x:other" and time.time() - t < 5 and t1.is_alive(),
              f"lock test: another disc's catalog is built meanwhile ({time.time() - t:.2f} s)")
        st, _ = req("POST", "/tx/check", {"items": [{"id": "x:other", "text": "a"}], "iso": isos["other"]})
        check(st == 200, f"lock test: a check on the other disc answers meanwhile ({st})")
        gate.set()
        t1.join(10)
        t2.join(10)
        check(got.get(1) is not None and got.get(1) is got.get(2) and calls.count(isos["slow"]) == 1,
              f"lock test: two requests for one cold disc share one build ({calls.count(isos['slow'])} build(s))")
        errs = []

        def bad():
            try:
                get_catalog(isos["bad"])
            except RuntimeError as exc:
                errs.append(str(exc))
        bt = [threading.Thread(target=bad, daemon=True) for _ in range(2)]
        for x in bt:
            x.start()
        for x in bt:
            x.join(10)
        check(len(errs) == 2 and calls.count(isos["bad"]) <= 2, f"lock test: a failed build's error reaches its waiters ({errs})")
        n = calls.count(isos["bad"])
        bad()
        check(calls.count(isos["bad"]) == n + 1, "lock test: after a failed build the next request tries again")
        keys = [k for k in _CATALOGS if k[0].startswith(str(Path(td).resolve()))]
    finally:
        gate.set()
        FAKE, _build_catalog, _warm_families = saved
        with _LOCK:
            for k in [k for k in _CATALOGS if k[0].startswith(str(Path(td).resolve()))] + keys:
                _CATALOGS.pop(k, None)
        import shutil
        shutil.rmtree(td, ignore_errors=True)


def _detect_tests(check) -> None:
    """F54: a copy whose retail id is retail but whose bytes differ (a texture mod)
    is listed as changed; a slow read is listed as "checking", not held up."""
    import tempfile
    import time
    import zlib
    saved = (txproject.IMAGE_CHECK_CACHE, dict(txproject.RETAIL_IMAGES), set(KNOWN_RETAIL_IDS),
             dict(txproject._IMAGE_CHECKS), txproject.image_crc32)
    gate = threading.Event()
    with tempfile.TemporaryDirectory() as td:
        try:
            txproject.IMAGE_CHECK_CACHE = Path(td) / "image-check.json"
            body = bytes(range(256)) * 32
            rid = "e" * 40
            txproject.RETAIL_IMAGES[rid] = (len(body), zlib.crc32(body), "Test Disc")
            KNOWN_RETAIL_IDS.add(rid)
            fps = {n: os.path.join(td, n + ".iso") for n in ("retail", "texmod", "patched", "slow")}
            for n, fp in fps.items():
                with open(fp, "wb") as fh:
                    fh.write(body if n != "texmod" else body[:3000] + b"\x01" + body[3001:])
            got = {Path(d["path"]).stem: d for d in _classify_discs(
                [{"path": fps["texmod"], "rid": rid}, {"path": fps["retail"], "rid": rid},
                 {"path": fps["patched"], "rid": "0" * 40}], 10)}
            check(got["retail"]["retail"] and got["retail"]["content"] == "retail",
                  "detect: the untouched image is listed as retail")
            check(not got["texmod"]["retail"] and got["texmod"]["content"] == "modified"
                  and "in-place" in got["texmod"]["note"],
                  f"detect: a texture-modded copy (retail id unchanged) is a changed copy ({got['texmod']['note'][:60]})")
            check(not got["patched"]["retail"] and got["patched"]["content"] == "changed",
                  "detect: a copy with another retail id is a changed copy")
            def slow_crc(path, progress=None):
                gate.wait(30)
                return saved[4](path, progress)
            txproject.image_crc32 = slow_crc
            t = time.time()
            d = _classify_discs([{"path": fps["slow"], "rid": rid}], 0.3)[0]
            check(d["content"] == "checking" and d["retail"] and time.time() - t < 3,
                  f"detect: a slow read is listed as checking within the wait ({time.time() - t:.2f} s)")
            with _LOCK:
                job = _IMAGE_JOBS.get(fps["slow"])
            gate.set()
            if job is not None:
                job.join(10)
            d = _classify_discs([{"path": fps["slow"], "rid": rid}], 0.3)[0]
            check(d["content"] == "retail", "detect: the next detect has the finished answer")
            gone = os.path.join(td, "gone.iso")
            with open(gone, "wb") as fh:
                fh.write(body)

            def broken(path, progress=None):
                raise OSError("Input/output error")
            txproject.image_crc32 = broken
            d = _classify_discs([{"path": gone, "rid": rid}], 5)[0]
            check(d["content"] == "error" and d["retail"] and not d["confirmed"] and "Input/output" in d["note"]
                  and "not known to be untouched" in d["note"],
                  f"detect: an image that cannot be read says so, and is not confirmed retail ({d['content']})")
            check(got["retail"]["confirmed"] and not got["texmod"]["confirmed"],
                  "detect: only a disc the whole-image read found untouched is confirmed")
            # R13: reads run one at a time, the disc asked for first ahead of the others
            gate2 = threading.Event()
            seen: List[str] = []
            active = [0, 0]

            def one_at_a_time(path, progress=None):
                with _LOCK:
                    active[0] += 1
                    active[1] = max(active[1], active[0])
                seen.append(Path(path).stem)
                gate2.wait(10)
                with _LOCK:
                    active[0] -= 1
                return zlib.crc32(body)
            txproject.image_crc32 = one_at_a_time
            names = ("q1", "q2", "q3")
            qs = {n: os.path.join(td, n + ".iso") for n in names}
            for fp in qs.values():
                with open(fp, "wb") as fh:
                    fh.write(body)
            ds = _classify_discs([{"path": qs[n], "rid": rid} for n in names], 0.3, first=qs["q3"])
            time.sleep(0.2)
            gate2.set()
            for n in names:
                with _LOCK:
                    job = _IMAGE_JOBS.get(qs[n])
                if job is not None:
                    job.join(10)
            check(active[1] == 1 and seen[:1] == ["q3"] and sorted(seen) == sorted(names)
                  and all(d["content"] == "checking" for d in ds),
                  f"detect: whole-image reads run one at a time, the chosen disc first ({seen}, at most {active[1]})")
        finally:
            gate.set()
            for job in list(_IMAGE_JOBS.values()):
                job.join(10)
            txproject.IMAGE_CHECK_CACHE = saved[0]
            txproject.RETAIL_IMAGES.clear()
            txproject.RETAIL_IMAGES.update(saved[1])
            KNOWN_RETAIL_IDS.clear()
            KNOWN_RETAIL_IDS.update(saved[2])
            txproject._IMAGE_CHECKS.clear()
            txproject._IMAGE_CHECKS.update(saved[3])
            txproject.image_crc32 = saved[4]


def _measure_unit_tests(check) -> None:
    """Measuring rules that need no disc: which rows have a speaker tag the game
    does not draw, which rows Wrap to fit leaves alone, and the right-to-left
    program-string error."""
    win = {"id": "t:w", "fam": "txt", "px": 410, "px_kind": PX_WINDOW, "ctl": "us", "font": "field"}
    tut = {"id": "t:t", "fam": "txt", "px": None, "px_kind": None, "ctl": "us", "font": "field"}
    sub = {"id": "t:s", "fam": "txt", "px": 454, "px_kind": PX_WIDEST, "ctl": "us", "font": "field"}
    check(_talk_tag(win, "[Canaan]Hello there.") == "[Canaan]" and _talk_tag(win, "Hello [x]") == ""
          and _talk_tag(tut, "[Class Lv] Class Level") == "" and _talk_tag(sub, "[KOS-MOS]Hi") == "",
          "the [Name] tag is cut off only on field-window rows (a tutorial's [Class Lv] stays text)")
    _long = "[Mass-Produced 100-Series Observational Unit]"
    check(_talk_tag(win, _long + "Halt.") == _long and _talk_tag(win, "[" + "x" * 80 + "]Hi") == "",
          "a 43-character [Name] tag is cut off too (txfam_txt.SPEAKER_MAX); an 80-character bracket run is text")
    check(_wrap_width(win, "") is None and _wrap_width(sub, "") == 454,
          "Wrap to fit leaves field-window rows to the game; a subtitle wraps at its guide")
    check(_exe_edge_codes("⟦19⟧⟦03⟧Start game?\nYes⟦0A⟧") == ["⟦19⟧⟦03⟧", "⟦0A⟧"]
          and _exe_edge_codes("Saving...") == [], "control codes at the ends of a program string's lines")
    # R7: the speaker tag left out, moved or changed
    wsrc = dict(win, src="[Shion]Hey! Didn't I tell you?")
    n1 = _speaker_tag_note(wsrc, "¡Eh! ¿No te dije?")
    n2 = _speaker_tag_note(wsrc, "¡Eh! [Shion]", rtl=True)
    check(n1 and "[Shion] first" in n1 and "right-to-left" not in n1 and n2 and "draw it as words" in n2
          and "right-to-left" in n2 and _speaker_tag_note(wsrc, "[Shion]¡Eh!") is None
          and "another speaker" in (_speaker_tag_note(wsrc, "[Chion]¡Eh!") or "")
          and _speaker_tag_note(dict(sub, src="[KOS-MOS]Hi"), "Hola") is None,
          "a field line without its speaker tag gets a warning; with it, none; a subtitle never")
    # R24: a leading ':  ' next to a button icon in a right-to-left build
    menu = {"id": "t:m", "fam": "txt", "src": ":  End Setup", "ctl": "us", "font": "field"}
    n3 = _rtl_lead_note(menu, ":  ߓߊ߲߫")
    check(n3 and "at the end" in n3 and _rtl_lead_note(menu, "ߓߊ߲߫  :") is None
          and _rtl_lead_note(dict(menu, src="End Setup"), ":  x") is None,
          "right-to-left: a menu line that keeps the leading ':  ' gets a warning")
    # R25: what a new letter is measured as before the build
    check(_stand_in("ߓ") == "m" and _stand_in("漢") == "W" and _stand_in("ّ") == ""
          and _stand_in(" ") == " ", "new letters are measured as m, a wide one as W, a combining mark as nothing")
    if tc is None:
        return
    exe = {"id": "exe:BOOT:0", "fam": "exe", "src": "⟦19⟧⟦03⟧Start game?", "ctl": "exe", "font": "field",
           "measure": "font1", "lim": None}
    errs = _target_row_check(exe, "\u0627\u0628\u062f\u0623", {"code": "ar", "kind": "script", "rtl": True,
                                                         "script": "Arab", "font": ""})[0]
    check(any("swaps those ends" in e for e in errs), f"right-to-left: a program string with an edge code is "
                                                       f"an error ({errs[:1]})")
    errs = _target_row_check(dict(exe, src="Saving..."), "\u0627\u0628",
                             {"code": "ar", "kind": "script", "rtl": True, "script": "Arab", "font": ""})[0]
    check(not any("swaps those ends" in e for e in errs), "right-to-left: no edge code, no such error")
    bad = check_one(dict(exe, src="Saving..."), "x", None, {"kind": "invalid", "error": "kind must be ..."})
    check(not bad["ok"] and "not valid" in bad["errors"][0], "an invalid language setup is an error, not built in")


def _measure_iso_tests(check, req, rows: List[dict], iso: str, ttf: Optional[str]) -> None:
    """Length guides on the real disc: the speaker tag, len_pct, wide, Wrap to fit
    (field window: never; subtitles and cutscene lines: at the guide, also for a
    script-hybrid target)."""
    win = next((r for r in rows if r.get("px_kind") == PX_WINDOW and not r["lock"] and not r["hide"]
                and _talk_tag(r, r["src"]) and "\n" not in r["src"] and "$" not in r["src"]), None)
    cut = next((r for r in rows if r.get("px_kind") == PX_WIDEST and not r["lock"] and not r["hide"]
                and r["px"] and "\n" not in r["src"] and r["cat"].startswith("Dialogue")), None)
    check(win is not None and cut is not None, "the catalog marks field-window and widest-line rows (px_kind)")
    if win is None or cut is None:
        return
    tag = _talk_tag(win, win["src"])
    body = win["src"][len(tag):]
    st, raw = req("POST", "/tx/check", {"items": [{"id": win["id"], "text": win["src"]}], "iso": iso})
    r0 = json.loads(raw)["results"][win["id"]]
    st, raw = req("POST", "/tx/check", {"items": [{"id": win["id"], "text": tag + body + " " + body}], "iso": iso})
    r2 = json.loads(raw)["results"][win["id"]]
    m = _fonts(iso)[_face(win)]
    want = m.width_of_bytes(tc.from_display(body, win["font"], win["ctl"], _face(win))[0])
    check(r0.get("px") == want, f"the speaker tag is not measured ({tag} {r0.get('px')} px, the words alone {want})")
    check(r2.get("len_pct") and 180 <= r2["len_pct"] <= 220, f"len_pct: the words twice is about 200 ({r2.get('len_pct')})")
    long = tag + " ".join([body] * 12)
    st, raw = req("POST", "/tx/check", {"items": [{"id": win["id"], "text": long}], "iso": iso})
    rl = json.loads(raw)["results"][win["id"]]
    check(not rl.get("wide") and any("lines in the window" in w for w in rl["warnings"]),
          f"a field-window line twelve times as long: no Wrap to fit, a warning by lines ({rl['warnings'][-1:]})")
    st, raw = req("POST", "/tx/wrap", {"id": win["id"], "text": long, "iso": iso})
    check(st == 200 and json.loads(raw)["changed"] is False, "Wrap to fit leaves a field-window line alone")
    words = (cut["src"] + " ") * 3
    st, raw = req("POST", "/tx/check", {"items": [{"id": cut["id"], "text": words.strip()}], "iso": iso})
    rc = json.loads(raw)["results"][cut["id"]]
    check(rc.get("wide") is True, f"a cutscene line past its widest-original guide is wide ({rc.get('px')} > {cut['px']})")
    st, raw = req("POST", "/tx/wrap", {"id": cut["id"], "text": words.strip(), "iso": iso})
    wr = json.loads(raw)
    fm = _fonts(iso)[_face(cut)]
    widths = [fm.width_of_bytes(tc.from_display(x, cut["font"], cut["ctl"], _face(cut))[0])
              for x in wr["text"].split("\n")]
    check(wr["changed"] and len(widths) > 1 and max(widths) <= cut["px"],
          f"Wrap to fit breaks a cutscene line at its guide ({widths} <= {cut['px']})")
    # R7 on the disc: the tag left out is a warning, not an error
    st, raw = req("POST", "/tx/check", {"items": [{"id": win["id"], "text": body}], "iso": iso})
    rt = json.loads(raw)["results"][win["id"]]
    check(rt["ok"] and any("speaker tag" in w for w in rt["warnings"]),
          f"a field line without its {tag} tag: OK with a warning ({rt['warnings'][-1:]})")
    # R1: a choice keeps its number of options
    cho = next((r for r in rows if r["cat"] == "Choices" and not r["lock"] and not r["hide"]
                and r["src"].count("\n") == 1 and r["ctl"] == "us"), None)
    if cho:
        st, raw = req("POST", "/tx/check", {"items": [{"id": cho["id"], "text": "CAMBIO PARA RESTAURAR"}], "iso": iso})
        r1 = json.loads(raw)["results"][cho["id"]]
        st, raw = req("POST", "/tx/check", {"items": [{"id": cho["id"], "text": "S\u00ed\nNo"}], "iso": iso})
        r2c = json.loads(raw)["results"][cho["id"]]
        check(not r1["ok"] and any("2 options" in e for e in r1["errors"]) and r2c["ok"],
              f"a choice joined onto one line is an error; two lines pass ({r1['errors'][:1]})")
    # R3: the subtitles of one movie share a byte room; the check says how much is left
    subs = [r for r in rows if r["cat"] == "Movie subtitles" and not r["lock"] and not r["hide"]
            and r["src"].strip() and "\n" not in r["src"] and r["ctl"] == "us"]
    if subs:
        s0 = subs[0]
        mates = [r for r in subs[1:] if r["id"].rsplit(":", 1)[0] == s0["id"].rsplit(":", 1)[0]]
        st, raw = req("POST", "/tx/check", {"items": [{"id": s0["id"], "text": s0["src"] + "a"}], "iso": iso})
        rs = json.loads(raw)["results"][s0["id"]]
        room = rs.get("movie_room") or {}
        check(room.get("used") == 1 and "left" in room.get("note", ""),
              f"a subtitle row says how much room its movie has left ({room.get('note')})")
        if mates and room.get("spare", 99) < 8:
            sp = room["spare"]
            edits = {mates[0]["id"]: mates[0]["src"] + "a" * sp}
            st, raw = req("POST", "/tx/check", {"items": [{"id": s0["id"], "text": s0["src"] + "a"}], "iso": iso,
                                                 "edits": edits})
            rs2 = json.loads(raw)["results"][s0["id"]]
            check(not rs2["ok"] and rs2.get("movie_room", {}).get("left") == -1
                  and any("another line of the same movie" in e for e in rs2["errors"]),
                  f"two lines of a movie that fit alone but not together: an error on the line checked "
                  f"({(rs2['errors'] or ['?'])[0][:90]})")
    # R25: a new-script cutscene line gets an estimated width
    import txtarget as _tt
    ar_font = _tt._find_font("GeezaPro.ttc", "NotoSansArabic-Regular.ttf", "arial.ttf")
    art = {"code": "ar", "kind": "script", "rtl": True, "script": "Arab", "font": ar_font or ""}
    st, raw = req("POST", "/tx/check", {"items": [{"id": cut["id"], "text": "\u0645\u0631\u062d\u0628\u0627 " * 30}],
                                         "iso": iso, "target": art, "language": "ar"})
    ra = json.loads(raw)["results"][cut["id"]]
    check(ra.get("px") and ra.get("px_estimate") and not ra.get("wide")
          and any("estimate" in w for w in ra["warnings"]),
          f"a long Arabic cutscene line gets an estimated width and a note, no Wrap to fit ({ra.get('px')} px)")
    if ttf:
        hy = "C\u0153ur " + words.strip()
        st, raw = req("POST", "/tx/check", {"items": [{"id": cut["id"], "text": hy}], "iso": iso,
                                             "target": {"code": "fr", "kind": "script-hybrid", "font": ttf},
                                             "language": "fr"})
        rh = json.loads(raw)["results"][cut["id"]]
        check(rh.get("wide") is True and rh.get("px"),
              f"a French line with \u0153 gets a width and Wrap to fit on the page ({rh.get('px')} px)")
        st, raw = req("POST", "/tx/wrap", {"id": cut["id"], "text": hy, "iso": iso,
                                            "target": {"code": "fr", "kind": "script-hybrid", "font": ttf},
                                            "language": "fr"})
        wr = json.loads(raw)
        check(st == 200 and wr["changed"] and wr["text"].replace("\n", " ") == hy,
              f"Wrap to fit works for a script-hybrid target (French with \u0153) ({st})")


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("selftest", help="route test (fake catalog unless --iso)")
    s.add_argument("--iso")
    sub.add_parser("serve", help="serve /editor alone on $PORT (dev)")
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        return selftest(a.iso)
    port = int(os.environ.get("PORT", "8932"))
    srv = _make_server(port)
    print(f"editor on http://127.0.0.1:{port}/editor  (TX_FAKE={'1' if FAKE else '0'})")
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
