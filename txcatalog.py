"""txcatalog.py — every translatable string of the disc, as one catalog.

The translation editor shows one table of rows (schema in the family
modules: id, fam, cat, grp, ord, src, ctx, font, ctl, measure, px, px_kind,
lim, lock, hide, dup, and src_ja on a Japanese placeholder row: the text read
as Japanese, see txplaceholder). ``px_kind`` says what ``px`` is: "window" = the field
window, which wraps a long line itself; "widest" = the widest original line
of the kind (subtitles, cutscene lines); None = no width guide. Each text family has its own reader module:

    txfam_txt   everything text-export handles: dialogue banks, menus, the
                battle file, quest files, movie subtitles, the save title
    txfam_exe   the strings in the boot program and its overlays (exe-export)

This module only aggregates: it calls each family's ``rows(iso)``, keeps
the first row of any duplicated id, counts identical sources (the ``dup``
translation-memory hint) and builds the sidebar tree. A family module that
is missing or fails is skipped with a note, so the editor still opens with
whatever is available.

The result is cached through ``txcache`` (one gzip file per disc image in the
platform's cache folder, or ``$XS2_TX_CACHE``; bounded and pruned there). The
key is ``content_id``: the retail id (txproject.retail_id: boot ELF, overlays,
TOC files) hashed with the bytes of every text object and font, so even a copy
patched in place at the same sizes has its own entry; plus a hash of the code
of every module the rows come from, so editing a reader, adding one, or
upgrading a frozen release makes a new entry and the old one is pruned.
Nothing else is written; the ISO is only read.

    python3 txcatalog.py selftest --iso RETAIL
    python3 txcatalog.py dump --iso RETAIL --out catalog.json
"""
from __future__ import annotations

import importlib
import json
import os
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Callable, Dict, List, Optional

ROOT = Path(__file__).resolve().parent
FAMILIES = ("txfam_txt", "txfam_exe")
CACHE_VERSION = 5                    # 5: txcache entries; 4: src_ja on placeholder rows; 3: deterministic stamps

REQUIRED = ("id", "fam", "cat", "grp", "src")
DEFAULTS = {"ord": 0, "ctx": "", "font": "field", "ctl": "c0", "measure": None,
            "px": None, "px_kind": None, "lim": None, "lock": None, "hide": None}


def _log_stderr(msg: str) -> None:
    print(f"[txcatalog] {msg}", file=sys.stderr)


STAMPED = FAMILIES + ("txcatalog", "txcodec", "txplaceholder", "textpack", "textcodec", "exetext", "dialogue",
                      "sb", "sbl", "moviesub", "smallfiles", "region", "font")


def _family_stamp() -> List[list]:
    """(module, hash of its code) for every module the rows come from: the
    source file when there is one, else (a frozen build ships only
    bytecode) a deterministic digest of the code object, so a new release
    invalidates the cache too. (``marshal.dumps`` of a code object is not
    stable across processes, so it is never used here.)"""
    import hashlib
    import importlib.util
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    out = []
    for name in STAMPED:
        digest = None
        try:
            spec = importlib.util.find_spec(name)
            origin = getattr(spec, "origin", None) if spec is not None else None
            if origin and origin.endswith(".py") and os.path.isfile(origin):
                digest = hashlib.sha1(Path(origin).read_bytes()).hexdigest()[:16]
            elif spec is not None and spec.loader is not None:
                code = spec.loader.get_code(name)
                if code is not None:
                    digest = _code_digest(code).hex()[:16]
        except Exception:
            digest = None
        out.append([name, digest])
    return out


def _code_digest(code) -> bytes:
    """Deterministic digest of a code object: bytecode, names and constants,
    recursively, with set constants sorted (txsource uses the same)."""
    import hashlib
    h = hashlib.sha1()

    def walk(c):
        h.update(c.co_code)
        h.update(repr((c.co_names, c.co_varnames, c.co_argcount)).encode())
        for k in c.co_consts:
            if hasattr(k, "co_code"):
                walk(k)
            elif isinstance(k, frozenset):
                h.update(repr(sorted(repr(x) for x in k)).encode())
            else:
                h.update(repr(k).encode())

    walk(code)
    return h.digest()


def build_tree(rows: List[dict]) -> List[dict]:
    """[{cat, n, groups: [{grp, n}]}] in first-appearance order."""
    cats: Dict[str, Dict[str, int]] = {}
    for r in rows:
        g = cats.setdefault(r["cat"], {})
        g[r["grp"]] = g.get(r["grp"], 0) + 1
    return [{"cat": c, "n": sum(g.values()),
             "groups": [{"grp": k, "n": v} for k, v in g.items()]}
            for c, g in cats.items()]


def aggregate(per_family: List[List[dict]], log: Callable[[str], None] = _log_stderr) -> List[dict]:
    rows: List[dict] = []
    seen = set()
    dups = 0
    for fam_rows in per_family:
        for r in fam_rows:
            missing = [k for k in REQUIRED if k not in r]
            if missing:
                log(f"row without {missing}: {str(r)[:120]}")
                continue
            if r["id"] in seen:
                dups += 1
                continue
            seen.add(r["id"])
            row = dict(DEFAULTS)
            row.update(r)
            rows.append(row)
    if dups:
        log(f"{dups} rows had an id already used by an earlier row (kept the first)")
    counts = Counter(r["src"] for r in rows)
    for r in rows:
        r["dup"] = counts[r["src"]] - 1
    return rows


def _collect(iso_path: str, log) -> tuple:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    per, notes, complete = [], [], True
    for name in FAMILIES:
        try:
            mod = importlib.import_module(name)
        except ImportError as exc:
            if getattr(exc, "name", None) == name:
                notes.append(f"{name}: not installed yet, skipped")
            else:
                notes.append(f"{name}: import failed ({exc}), skipped")
                complete = False
            log(notes[-1])
            continue
        t = time.time()
        try:
            fam = list(mod.rows(iso_path))
        except Exception as exc:  # a broken reader must not take the editor down
            notes.append(f"{name}: rows() failed ({type(exc).__name__}: {exc}), skipped")
            log(notes[-1])
            complete = False
            continue
        log(f"{name}: {len(fam)} rows in {time.time() - t:.1f} s")
        per.append(fam)
        if hasattr(mod, "notes"):            # objects a reader left out, a build it does not read
            try:
                notes += [f"{name}: {n}" for n in mod.notes(iso_path)]
            except Exception:
                pass
    return per, notes, complete


def stamp_digest() -> str:
    """The code stamp as one short hash (part of the cache entry's name)."""
    import hashlib
    return hashlib.sha1(json.dumps([CACHE_VERSION, _family_stamp()]).encode()).hexdigest()[:16]


# what the rows are made from besides the executables and the tables of contents (which the
# retail id covers): every object textpack looks at, the scene scripts, and the fonts
# (font0/font1 .us on the USA discs, .tex on the Japan ones; the width guides are measured with them)
CONTENT_EXT = (".sbl", ".sb", ".bin", ".txd", ".us", ".txt", ".new", ".tex")


def content_id(iso_path: str, rid: Optional[str] = None) -> str:
    """sha1 over the retail id AND the stored bytes of every text object, scene
    script and font of the image: the key the catalog is cached under.

    The retail id alone (executables and tables of contents) does not see a
    same-length replacement written in place: a patched copy whose text changed
    without moving anything has the retail disc's id. Its text does differ, so
    this hash does; reading the 1,300-odd objects (about 46 MB) takes a fraction
    of a second, the parsing the cache saves takes several."""
    import hashlib
    from chains import CHAINS, ChainReader, available_chains
    from iso9660 import IsoImage
    from toc import parse_toc
    from txproject import retail_id
    h = hashlib.sha1((rid or retail_id(iso_path)).encode())
    iso = IsoImage(iso_path)
    try:
        for chain in available_chains(iso):
            reader = ChainReader(iso, chain)
            for e in parse_toc(bytes(reader.toc_bytes()), CHAINS[chain][0]):
                if e.size and e.path.lower().endswith(CONTENT_EXT):
                    h.update(f"{chain}\0{e.path.lower()}\0{e.size}\0".encode("utf-8", "replace"))
                    h.update(reader.read(e.byte_offset, e.size))
    finally:
        iso.close()
    return h.hexdigest()


def build_catalog(iso_path: str, use_cache: bool = True,
                  log: Callable[[str], None] = _log_stderr) -> dict:
    """{"rows": [...], "cats": [...], "retail_id": str, "notes": [str]}

    ``use_cache`` off: the cache is neither read nor written."""
    import txcache
    from txproject import retail_id
    rid = retail_id(iso_path)
    stamp = stamp_digest()
    key = content_id(iso_path, rid) if use_cache else rid
    if use_cache:
        data = txcache.load("catalog", key, stamp)
        try:
            if data is not None:
                return {"rows": data["rows"], "cats": data["cats"], "retail_id": rid,
                        "notes": list(data.get("notes", [])) + ["(from cache)"]}
        except (KeyError, TypeError):
            pass
    per, notes, complete = _collect(iso_path, log)
    rows = aggregate(per, log)
    cats = build_tree(rows)
    if complete and rows and use_cache:
        txcache.store("catalog", key, {"notes": notes, "rows": rows, "cats": cats}, stamp,
                      avoid=[str(Path(iso_path).expanduser().resolve().parent)])
    return {"rows": rows, "cats": cats, "retail_id": rid, "notes": notes}


# ---------------------------------------------------------------------------
# compact wire form for the editor page
#
# The full catalog is ~18k rows on a USA disc (~14k text + ~4k program strings)
# and several MB as a list of dicts, mostly repeated keys and repeated short
# values; many rows are hidden by default (debug prints, Japanese developer
# text, identifiers). The page gets
# column arrays instead: low-cardinality fields become an index into a per-field
# table (``dict``), the rest stay plain arrays, and the rows are split in two
# parts so the hidden ones are only sent when the translator asks for them.
# ``expand`` turns one part back into row dicts (used by the selftests).

COMPACT_VERSION = 2
DICT_FIELDS = ("fam", "cat", "grp", "ctx", "font", "ctl", "measure", "face", "px_kind", "lock", "hide")
PLAIN_FIELDS = ("id", "src", "ord", "px", "lim", "dup")
# fields only a few rows have: {"<j>": value} under ``sparse``, j = the row's place in the part
SPARSE_FIELDS = ("src_ja",)


def compact(rows: List[dict], part: str = "main") -> dict:
    """One part of the catalog as column arrays.

    part "main" = rows with no ``hide`` reason, "hidden" = the others, "all" =
    every row. ``ix`` is each row's position in the full catalog so the page can
    keep the original order after merging the two parts."""
    if part not in ("main", "hidden", "all"):
        raise ValueError(f"part must be main, hidden or all, not {part!r}")
    sel = [(i, r) for i, r in enumerate(rows)
           if part == "all" or (part == "main") == (not r.get("hide"))]
    tables: Dict[str, list] = {f: [] for f in DICT_FIELDS}
    lookup: Dict[str, dict] = {f: {} for f in DICT_FIELDS}
    col: Dict[str, list] = {f: [] for f in DICT_FIELDS + PLAIN_FIELDS}
    col["ix"] = []
    sparse: Dict[str, dict] = {f: {} for f in SPARSE_FIELDS}
    for i, r in sel:
        col["ix"].append(i)
        for f in DICT_FIELDS:
            v = r.get(f)
            k = lookup[f].get(v)
            if k is None:
                k = lookup[f][v] = len(tables[f])
                tables[f].append(v)
            col[f].append(k)
        for f in PLAIN_FIELDS:
            col[f].append(r.get(f, DEFAULTS.get(f)))
        for f in SPARSE_FIELDS:
            if r.get(f) is not None:
                sparse[f][str(len(col["ix"]) - 1)] = r[f]
    return {"v": COMPACT_VERSION, "part": part, "n": len(sel), "dict": tables, "col": col, "sparse": sparse}


def expand(part: dict) -> List[dict]:
    """Inverse of ``compact`` (fields absent from the source row come back as None)."""
    col, tables = part["col"], part["dict"]
    out = []
    for j in range(part["n"]):
        r = {f: tables[f][col[f][j]] for f in DICT_FIELDS}
        for f in PLAIN_FIELDS:
            r[f] = col[f][j]
        for f in SPARSE_FIELDS:
            r[f] = part.get("sparse", {}).get(f, {}).get(str(j))
        out.append(r)
    return out


# ---------------------------------------------------------------------------

def selftest(iso: str) -> int:
    ok = True

    def check(cond, what):
        nonlocal ok
        print(("ok   " if cond else "FAIL ") + what)
        ok = ok and bool(cond)

    fake = [[{"id": "a:1", "fam": "evt", "cat": "C1", "grp": "G1", "src": "Hi"},
             {"id": "a:2", "fam": "evt", "cat": "C1", "grp": "G2", "src": "Hi"}],
            [{"id": "a:1", "fam": "ovl", "cat": "C2", "grp": "G3", "src": "dup id"},
             {"id": "b:1", "fam": "ovl", "cat": "C2", "grp": "G3", "src": "Yo", "lim": 4}]]
    rows = aggregate(fake, log=lambda m: None)
    check([r["id"] for r in rows] == ["a:1", "a:2", "b:1"], "duplicate id keeps the first row")
    check([r["dup"] for r in rows] == [1, 1, 0], "dup counts")
    check(rows[0]["lock"] is None and rows[2]["lim"] == 4, "defaults filled, values kept")
    tree = build_tree(rows)
    check(tree == [{"cat": "C1", "n": 2, "groups": [{"grp": "G1", "n": 1}, {"grp": "G2", "n": 1}]},
                   {"cat": "C2", "n": 1, "groups": [{"grp": "G3", "n": 1}]}], "cats tree")
    rows[1]["hide"] = "debug print"
    main_p, hid_p = compact(rows, "main"), compact(rows, "hidden")
    check(main_p["col"]["ix"] == [0, 2] and hid_p["col"]["ix"] == [1], "compact splits main/hidden")
    back = expand(main_p) + expand(hid_p)
    check(all({k: r.get(k) for k in DICT_FIELDS + PLAIN_FIELDS + SPARSE_FIELDS} == b for r, b in
              zip([rows[0], rows[2], rows[1]], back)), "compact/expand round-trip")
    rows[2]["src_ja"] = "予備１"
    sp = compact(rows, "main")
    check(sp["sparse"] == {"src_ja": {"1": "予備１"}} and expand(sp)[1]["src_ja"] == "予備１"
          and expand(sp)[0]["src_ja"] is None, "src_ja travels sparse and comes back")
    del rows[2]["src_ja"]
    _cache_tests(check)
    if iso:
        t = time.time()
        cat = build_catalog(iso, use_cache=False, log=print)
        n = len(cat["rows"])
        print(f"     {n} rows, {len(cat['cats'])} categories in {time.time() - t:.1f} s; notes: {cat['notes']}")
        check(len({r['id'] for r in cat["rows"]}) == n, "ids unique in the real catalog")
        check(sum(c["n"] for c in cat["cats"]) == n, "tree counts add up")
        t = time.time()
        parts = [compact(cat["rows"], p) for p in ("main", "hidden")]
        sizes = [len(json.dumps(p, ensure_ascii=False, separators=(",", ":")).encode()) for p in parts]
        full = len(json.dumps(cat["rows"], ensure_ascii=False).encode())
        print(f"     compact: main {parts[0]['n']} rows {sizes[0]:,} B, hidden {parts[1]['n']} rows "
              f"{sizes[1]:,} B (full list of dicts {full:,} B) in {time.time() - t:.2f} s")
        merged = {r["id"]: r for p in parts for r in expand(p)}
        check(len(merged) == n and all(
            {k: r.get(k) for k in DICT_FIELDS + PLAIN_FIELDS + SPARSE_FIELDS} == merged[r["id"]]
            for r in cat["rows"]), "compact/expand round-trip on the real catalog")
        ph = [r for r in cat["rows"] if r.get("src_ja")]
        print(f"     {len(ph)} rows carry src_ja (Japanese developer text)")
    print("selftest", "passed" if ok else "FAILED")
    return 0 if ok else 1


def _cache_tests(check) -> None:
    """The cache key on discs built in code (``minidisc``; no game data): a copy
    whose text was changed in place at the same size keeps the retail id and
    still never reads the retail entry; nothing is written next to a disc."""
    import minidisc
    import sbl
    import txcache
    from txproject import retail_id
    files = {"font0.us": b"F" * 64, "cf\\en\\sc0001.sbl": sbl.build([b"Hello there.", b"Bye."])}
    real, env, calls = globals()["_collect"], os.environ.get(txcache.ENV), []

    def fake(path, log):
        calls.append(path)
        return [[{"id": "txt:1", "fam": "txt", "cat": "C", "grp": "G", "src": Path(path).name}]], [], True
    quiet = lambda m: None  # noqa: E731
    globals()["_collect"] = fake
    with tempfile.TemporaryDirectory() as td:
        try:
            discs = Path(td) / "discs"
            discs.mkdir()
            a, b = discs / "a.iso", discs / "b.iso"
            minidisc.build(a, files)
            raw = a.read_bytes()
            b.write_bytes(raw.replace(b"Hello there.", b"HELLO there."))
            check(raw.count(b"Hello there.") == 1 and retail_id(str(a)) == retail_id(str(b))
                  and content_id(str(a)) != content_id(str(b)) and content_id(str(a)) == content_id(str(a)),
                  "a copy with text changed in place has the retail id, and its own cache key (content_id)")
            os.environ[txcache.ENV] = str(Path(td) / "c")
            c1, c2 = build_catalog(str(a), log=quiet), build_catalog(str(a), log=quiet)
            c3 = build_catalog(str(b), log=quiet)
            made = sorted(p.name for p in txcache.cache_dir().iterdir())
            check(len(calls) == 2 and "(from cache)" in c2["notes"] and c2["rows"] == c1["rows"]
                  and "(from cache)" not in c3["notes"] and c3["rows"][0]["src"] == "b.iso"
                  and len(made) == 2 and all(n.startswith("catalog-") and n.endswith(".json.gz") for n in made),
                  "the catalog is read back from the cache; the changed copy is read afresh, into its own entry")
            build_catalog(str(a), use_cache=False, log=quiet)
            check(len(calls) == 3 and sorted(p.name for p in txcache.cache_dir().iterdir()) == made,
                  "use_cache off: the cache is neither read nor written")
            beside = Path(td) / "d" / txcache.APP           # a cache folder that holds the disc itself
            beside.mkdir(parents=True)
            (beside / "a.iso").write_bytes(raw)
            os.environ[txcache.ENV] = str(Path(td) / "d")
            with _quiet_stderr():
                build_catalog(str(beside / "a.iso"), log=quiet)
            check(sorted(p.name for p in beside.iterdir()) == ["a.iso"], "nothing is cached in a folder that holds the disc")
        finally:
            globals()["_collect"] = real
            if env is None:
                os.environ.pop(txcache.ENV, None)
            else:
                os.environ[txcache.ENV] = env


def _quiet_stderr():
    import contextlib
    import io
    return contextlib.redirect_stderr(io.StringIO())


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("selftest")
    s.add_argument("--iso")
    d = sub.add_parser("dump")
    d.add_argument("--iso", required=True)
    d.add_argument("--out", required=True)
    d.add_argument("--no-cache", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        return selftest(a.iso)
    cat = build_catalog(a.iso, use_cache=not a.no_cache, log=print)
    Path(a.out).write_text(json.dumps(cat, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(cat['rows'])} rows -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
