"""txsource.py — show the Japanese original next to each USA string.

The translation editor's rows are keyed to a USA disc of Episode II. A
translator who reads Japanese is better served by the line the writers wrote,
so this module finds, for every USA row it can, the matching string on a
Japanese disc of the game (SLPS_253.68 / SLPS_253.69). Nothing is written to
either disc; the result is a ``{row id: Japanese text}`` map the editor shows
as the "original".

Public API (the same as the Episode I kit's txsource)::

    sources(iso_path_usa) -> [{"id": "en-usa", ...}, {"id": "ja-disc", ..., "needs": ...}]
    identify_disc(path) -> "usa" | "jp" | None
    align(usa_iso, source_iso, rows=None, log=print, use_cache=True) -> {
        "source": "ja-disc" | "en-usa", "texts": {row_id: display text},
        "partial": [], "stats": {family: counts}, "by_cat": {category: counts},
        "detail": {...}, "notes": [str]}
    disc_id(path) -> sha1 hex
    class SourceError(ValueError)

The result is cached in memory and through ``txcache``
(``source-<hash>.json.gz`` in the editor's cache folder); the hash covers both
discs' content ids (``txcatalog.content_id``: executables, tables of contents
and every text object, so a changed copy of either disc is paired afresh), the
code of every reader used and the row list, so a relaunch reads the pairing
back in about a second instead of walking both discs again.

How the two builds are paired (and why that is safe). Both carry the same
scripts; the USA build moved their text out into string banks:

* **Script text** (dialogue, messages, choices, battle lines and banners).
  The Japanese disc has the same ``cf\\scNNNN.sb`` and ``model\\map\\*.bin``
  scripts with the strings inside them (a text push is a byte offset); the
  USA scripts push a bank line number. Each script is walked on both discs
  (``dialogue.native_calls``) into its text arguments in code order, with the
  native each one is passed to. When the two lists name the same natives in
  the same order, the n-th USA string is the n-th Japanese one. When they do
  not (a line added or cut in localisation), only the runs where the native
  names agree on both sides are paired (``difflib``), and the rest of that
  script gets no Japanese. A USA string paired with two different Japanese
  strings keeps the first.
* **Menus** (``yosikawa\\*.txd``): the same file on both discs; paired by entry
  number when both have the same number of entries, else not at all.
* **Battle text** (``batdat.us`` / ``batdat.bin``): by place in a section, for
  the sections that have the same number of strings on both discs.
* **Quest files** (``iwase\\*.txt``): by record and field name.
* **Movie subtitles** (``movie\\en\\X.txt`` / ``movie\\X.txt``): by cue number,
  for the movies with the same number of text cues on both discs.
* **Program text**: not paired (the two executables differ; the kit reads the
  USA one only).

The selftest reports the share of visible rows paired per category and checks
the pairing where it can be checked without reading Japanese: a paired
dialogue line has a ``[speaker]`` tag on both sides or on neither, and the
game's ``$codes;`` agree for most pairs.

    python3 txsource.py selftest --usa USA.iso --source JAPAN.iso
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Callable, Dict, List, Optional

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SOURCE_ID = "ja-disc"
VERSION = 2          # 2: the result also names each Japanese row's USA twin ("back", for txundub)


class SourceError(ValueError):
    """A disc the Japanese cannot be read from; the message says why."""


def identify_disc(path: str) -> Optional[str]:
    import region
    from iso9660 import IsoImage
    try:
        iso = IsoImage(path)
    except Exception:
        return None
    try:
        name = region.region_of(iso).name
    except Exception:
        return None
    finally:
        iso.close()
    return {"us": "usa", "jp": "jp"}.get(name)


def sources(iso_path_usa: Optional[str] = None) -> List[dict]:
    return [{"id": "en-usa", "label": "English (USA disc)"},
            {"id": SOURCE_ID, "label": "Japanese (Japanese disc of Episode II)",
             "needs": "path to the Japanese ISO (Disc 1 for a Disc 1 project, Disc 2 for Disc 2)"}]


def disc_id(path: str) -> str:
    import txproject
    return txproject.retail_id(path)


def _stats(rows: List[dict], texts: Dict[str, str]):
    stats: Dict[str, Counter] = {}
    by_cat: Dict[str, Counter] = {}
    for r in rows:
        for key, table in ((r["fam"], stats), (r["cat"], by_cat)):
            c = table.setdefault(key, Counter())
            hit = r["id"] in texts
            c["rows"] += 1
            c["aligned" if hit else "unaligned"] += 1
            if not r.get("hide"):
                c["visible"] += 1
                c["visible_aligned"] += hit
    keys = ("rows", "aligned", "unaligned", "visible", "visible_aligned")
    return ({k: {x: int(v[x]) for x in keys} for k, v in stats.items()},
            {k: {x: int(v[x]) for x in keys} for k, v in by_cat.items()})


_CACHE: Dict[tuple, dict] = {}


def _code_stamp() -> str:
    """Hash of this module and every reader the rows come from (the
    catalog's own list, so the two caches go stale together)."""
    import importlib.util
    import txcatalog
    h = hashlib.sha1(json.dumps(txcatalog._family_stamp()).encode())
    try:
        spec = importlib.util.find_spec("txsource")
        origin = getattr(spec, "origin", None) if spec is not None else None
        if origin and origin.endswith(".py") and Path(origin).is_file():
            h.update(Path(origin).read_bytes())
        elif spec is not None and spec.loader is not None:
            code = spec.loader.get_code("txsource")
            if code is not None:
                h.update(txcatalog._code_digest(code))
    except Exception:
        h.update(b"-")
    return h.hexdigest()


def _rows_key(rows: List[dict]) -> str:
    h = hashlib.sha1()
    for r in rows:
        h.update(f"{r['id']}\0{r.get('cat')}\0{bool(r.get('hide'))}\n".encode("utf-8", "replace"))
    return h.hexdigest()


def _disk_key(usa_iso: str, source_iso: str, rows: List[dict]) -> str:
    """The pairing's name in the cache (txcache): both discs by content, so a copy of
    either whose text changed in place never reads the retail pairing."""
    import txcatalog
    return hashlib.sha1("\0".join((str(VERSION), txcatalog.content_id(usa_iso), txcatalog.content_id(source_iso),
                                   _code_stamp(), _rows_key(rows))).encode()).hexdigest()


def align(usa_iso: str, source_iso: str, rows: Optional[List[dict]] = None,
          log: Callable[[str], None] = print, use_cache: bool = True) -> dict:
    import txfam_txt as fx
    if identify_disc(usa_iso) != "usa":
        raise SourceError(f"{Path(usa_iso).name} is not a USA disc of Xenosaga Episode II")
    kind = identify_disc(source_iso)
    if rows is None:
        import txcatalog
        rows = txcatalog.build_catalog(usa_iso, log=lambda m: None)["rows"]
    if kind == "usa":
        texts = {r["id"]: r["src"] for r in rows if r["src"].strip()}
        st, bc = _stats(rows, texts)
        return {"source": "en-usa", "texts": texts, "partial": [], "stats": st, "by_cat": bc,
                "detail": {}, "notes": ["the source is a USA disc: the English is shown"]}
    if kind != "jp":
        raise SourceError(f"{Path(source_iso).name} is not a Japanese disc of Xenosaga Episode II "
                          f"(SLPS_253.68 / SLPS_253.69)")
    key = tuple((str(Path(p).resolve()), Path(p).stat().st_mtime_ns) for p in (usa_iso, source_iso))
    if use_cache and key in _CACHE:
        return _CACHE[key]
    import txcache
    try:
        disk = _disk_key(usa_iso, source_iso, rows) if use_cache else None
    except Exception as exc:                      # an unreadable disc: no disk cache, the walk below says why
        log(f"no disk cache: {exc}")
        disk = None
    if disk is not None:
        data = txcache.load("source", disk)
        if isinstance(data, dict) and data.get("version") == VERSION and data.get("source") == SOURCE_ID:
            data.pop("version", None)
            data["notes"] = list(data.get("notes", [])) + ["(from cache)"]
            _CACHE[key] = data
            return data
    t0 = time.time()
    log("reading the USA disc's text")
    us = fx._state(usa_iso)
    log("reading the Japanese disc's text")
    jp = fx._state(source_iso)
    texts: Dict[str, str] = {}
    back: Dict[str, str] = {}             # Japanese row id -> the USA row it was paired with
    detail: Counter = Counter()
    notes: List[str] = []

    def put(rid: str, text: str, what: str, jid: Optional[str] = None) -> None:
        if rid in us.by_id and jid and jid in jp.by_id:
            back.setdefault(jid, rid)
        if rid in us.by_id and text.strip() and rid not in texts:
            texts[rid] = text
            detail[what] += 1

    def jp_src(chain: int, path: str, key_: str) -> Optional[str]:
        r = jp.by_id.get(fx.row_id(chain, path, key_))
        return r["src"] if r else None

    # -- scripts: text arguments in code order ---------------------------------
    log("pairing the scripts by code position")
    jp_paths = {o.entry.path.lower(): o for o in jp.objs.values()}
    for spath, (where, ucalls) in us.calls.items():
        hit = jp.calls.get(spath)
        bank = us.objs.get(where)
        if hit is None or bank is None:
            detail["scripts without a Japanese twin"] += 1
            continue
        (jchain, jpath), jcalls = hit
        jobj = jp_paths.get(jpath)
        if jobj is None:
            detail["scripts whose Japanese text the kit left out"] += 1
            continue
        un, jn = [n for n, _ in ucalls], [n for n, _ in jcalls]
        if un == jn:
            pairs = list(zip(ucalls, jcalls))
            detail["scripts paired whole"] += 1
        else:
            pairs = []
            for a, b, size in difflib.SequenceMatcher(None, un, jn, autojunk=False).get_matching_blocks():
                pairs += list(zip(ucalls[a:a + size], jcalls[b:b + size]))
            detail["scripts paired in part"] += 1
        for (_n, uv), (_m, jv) in pairs:
            text = jp_src(jchain, jobj.entry.path, f"@{jv:#x}")
            if text is not None:
                put(fx.row_id(bank.chain, bank.entry.path, f"{uv:04d}"), text, "script strings",
                    fx.row_id(jchain, jobj.entry.path, f"@{jv:#x}"))

    # -- files with the same shape on both discs ---------------------------------
    def by_key(uo, jo, what: str, same_count: bool = True) -> None:
        up, jq = uo.view.pieces, jo.view.pieces
        if same_count and len(up) != len(jq):
            notes.append(f"{uo.entry.path}: {len(up)} strings on the USA disc, {len(jq)} on the Japanese; not paired")
            return
        jmap = {p.key: p for p in jq}
        for p in up:
            q = jmap.get(p.key)
            if q is not None:
                put(fx.row_id(uo.chain, uo.entry.path, p.key), fx.tc.display_text(q.tree, jo.ctl), what,
                    fx.row_id(jo.chain, jo.entry.path, q.key))

    for (chain, low), uo in us.objs.items():
        name = uo.kind.name
        if name == "menu":
            jo = jp.objs.get((chain, low))
            if jo is not None:
                by_key(uo, jo, "menu entries")
        elif name == "quest":
            jo = jp.objs.get((chain, low))
            if jo is not None:
                by_key(uo, jo, "quest texts", same_count=False)
        elif name == "battle":
            jo = next((o for o in jp.objs.values() if o.kind.name == "battle"), None)
            if jo is None:
                continue
            usec = Counter(p.key.split(".")[0] for p in uo.view.pieces)
            jsec = Counter(p.key.split(".")[0] for p in jo.view.pieces)
            jmap = {p.key: p for p in jo.view.pieces}
            for p in uo.view.pieces:
                sec = p.key.split(".")[0]
                if usec[sec] == jsec.get(sec) and p.key in jmap:
                    put(fx.row_id(uo.chain, uo.entry.path, p.key), fx.tc.display_text(jmap[p.key].tree, jo.ctl),
                        "battle strings", fx.row_id(jo.chain, jo.entry.path, p.key))
        elif name == "subtitle":
            jlow = low.replace("\\en\\", "\\")
            jo = next((o for (c, l), o in jp.objs.items() if l == jlow and o.kind.name == "subtitle"), None)
            if jo is None:
                continue
            ut = [p for p in uo.view.pieces if fx.tc.strip_tokens(p.tree).strip()]
            jt = [p for p in jo.view.pieces if fx.tc.strip_tokens(p.tree).strip()]
            if len(ut) != len(jt):
                notes.append(f"{uo.entry.path}: {len(ut)} text cues on the USA disc, {len(jt)} on the Japanese; "
                             f"not paired")
                continue
            for p, q in zip(ut, jt):
                put(fx.row_id(uo.chain, uo.entry.path, p.key), fx.tc.display_text(q.tree, jo.ctl), "subtitle cues",
                    fx.row_id(jo.chain, jo.entry.path, q.key))
    st, bc = _stats(rows, texts)
    notes.insert(0, "program text (the executables) has no Japanese here: the two builds' executables differ")
    res = {"source": SOURCE_ID, "texts": texts, "back": back, "partial": [], "stats": st, "by_cat": bc,
           "detail": {"txt": dict(detail)}, "notes": notes[:40]}
    log(f"paired {len(texts)} rows in {time.time() - t0:.1f} s")
    _CACHE[key] = res
    if disk is not None:
        txcache.store("source", disk, dict(res, version=VERSION),
                      avoid=[str(Path(p).expanduser().resolve().parent) for p in (usa_iso, source_iso)])
    return res


_TAG = re.compile(r"\$[A-Za-z][^;$\n]{0,40};")


def selftest(usa: str, source: Optional[str]) -> int:
    ok = True

    def chk(cond, what):
        nonlocal ok
        print(("ok   " if cond else "FAIL ") + what)
        ok = ok and bool(cond)

    chk(identify_disc(usa) == "usa", f"{Path(usa).name} is a USA disc")
    chk([s["id"] for s in sources(usa)] == ["en-usa", SOURCE_ID], "two sources are offered")
    try:
        align(usa, usa.replace(".iso", ".nope"))
        chk(False, "a missing source is refused")
    except (SourceError, OSError):
        chk(True, "a missing source is refused")
    if not source:
        print("selftest", "passed" if ok else "FAILED")
        return 0 if ok else 1
    chk(identify_disc(source) == "jp", f"{Path(source).name} is a Japanese disc")
    import txcatalog
    rows = txcatalog.build_catalog(usa, log=lambda m: None)["rows"]
    t = time.time()
    res = align(usa, source, rows, log=lambda m: None)
    texts = res["texts"]
    print(f"     {len(texts)} rows paired in {time.time() - t:.1f} s; detail {res['detail']}")
    for cat, c in res["by_cat"].items():
        if c["visible"]:
            print(f"     {cat:<28} {c['visible_aligned']:>5} of {c['visible']:>5} shown rows "
                  f"({100 * c['visible_aligned'] / c['visible']:.1f}%)")
    byid = {r["id"]: r for r in rows}
    dlg = [k for k in texts if byid[k]["cat"].startswith("Dialogue") and not byid[k]["hide"]]
    vis = [r for r in rows if r["cat"].startswith("Dialogue") and not r["hide"]]
    chk(len(dlg) > 0.9 * len(vis), f"Japanese for {len(dlg)} of {len(vis)} shown dialogue rows")
    tagged = [k for k in dlg if byid[k]["src"].startswith("[")]
    agree = sum(1 for k in tagged if texts[k].startswith("["))
    bare = [k for k in dlg if not byid[k]["src"].startswith("[")]
    agree2 = sum(1 for k in bare if not texts[k].startswith("["))
    chk(agree >= 0.98 * len(tagged) and agree2 >= 0.95 * max(1, len(bare)),
        f"a line with a [speaker] tag faces one with a tag ({agree} of {len(tagged)}), "
        f"one without faces one without ({agree2} of {len(bare)})")
    jp_like = sum(1 for k in dlg if any(ord(c) >= 0x3040 for c in texts[k]))
    chk(jp_like >= 0.98 * len(dlg), f"the paired text is Japanese ({jp_like} of {len(dlg)} dialogue rows have kana or kanji)")
    codes = [k for k in texts if _TAG.search(byid[k]["src"])]
    same = sum(1 for k in codes if sorted(_TAG.findall(byid[k]["src"])) == sorted(_TAG.findall(texts[k])))
    print(f"     rows with $codes;: {len(codes)}, the same codes on both sides in {same}")
    chk(not codes or same >= 0.6 * len(codes), "the game's $codes; agree in most paired rows that have any")
    for k in dlg[:4]:
        print(f"     {byid[k]['src'][:44]!r}  <-  {texts[k][:30]!r}")
    _CACHE.clear()                       # as after a relaunch: the pairing comes from the cache folder (txcache)
    t = time.time()
    again = align(usa, source, rows, log=lambda m: None)
    chk("(from cache)" in again.get("notes", []) and again["texts"] == texts,
        f"after a relaunch the pairing is read back from the cache ({time.time() - t:.1f} s)")
    print("selftest", "passed" if ok else "FAILED")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("selftest")
    s.add_argument("--usa", required=True)
    s.add_argument("--source")
    a = ap.parse_args(argv)
    return selftest(a.usa, a.source)


if __name__ == "__main__":
    sys.exit(main())
