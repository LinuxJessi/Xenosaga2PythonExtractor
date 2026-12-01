"""txrebase.py — carry a translation over to the JAPANESE disc's language set.

Which disc a translation is BUILT on is a choice of its own: the Japanese
release's font and code hold a large character set natively, so some target
languages fit its set better than the USA one, whatever the translator read
while translating. This module makes a project for the Japanese disc out of the
text of the USA disc. (It is not an "undub": the voices and movies of a build are
chosen separately, with ``txaudio``.)

Every line of the Japanese disc that ``txsource`` can pair with a line of the USA
disc gets that line's text: the translation a USA-disc project has for it
(``src_project``), else the USA disc's own English. Nothing is written to either
disc; the result is a project file the editor opens on the Japanese disc, where
it is checked, completed and built like any other.

    python3 cli.py tx-rebase --usa USA.iso --japan JAPAN.iso --out "Japan set (EN).json"
    python3 cli.py tx-rebase --usa USA.iso --japan JAPAN.iso --from "My (ES).json" --out "Japan set (ES).json"

What it cannot carry over (the report says how many lines of each):

* lines with no twin on the other disc: most movie subtitles (the Japanese movies
  have no dialogue cues to replace), program text (the kit reads the USA
  executable only) and the skill tutorial;
* letters the Japanese font does not have. The USA font's own ä é ê Ä ® (codes
  A4A1-A4A5, hiragana on the Japanese disc) and any accented letter of a
  translation are written without the accent, and counted. New letters cannot be
  drawn into the Episode II Japanese font yet.
"""
from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import txcodec as tc          # noqa: E402
import txproject              # noqa: E402
import txsource               # noqa: E402

# the USA font's five own letters, kept at hiragana codes: what they become on the Japanese disc
USA_ONLY = {0xA1: b"a", 0xA2: b"e", 0xA3: b"e", 0xA4: b"A", 0xA5: b""}      # ä é ê Ä ®
# pairs the USA text uses that its gate does not read as pairs (the battle window's end
# mark A1FC, the memory card slot digits A3B0-A3B9): the same EUC-JP codes on both discs
_KEPT_PAIRS = {(0xA1, 0xFC)} | {(0xA3, d) for d in range(0xB0, 0xBA)}
_PLAIN = {"ß": "ss", "æ": "ae", "Æ": "AE", "ø": "o", "Ø": "O", "¿": "", "¡": "", "«": '"', "»": '"',
          "©": "(C)", "®": "", "°": " deg", "×": "x", "÷": "/", "ð": "d", "Ð": "D", "þ": "th", "Þ": "Th"}


class RebaseError(ValueError):
    pass


def plain(ch: str) -> str:
    """An accented Latin-1 letter without its accent (the Japanese font has none)."""
    if ch in _PLAIN:
        return _PLAIN[ch]
    base = "".join(c for c in unicodedata.normalize("NFKD", ch) if ord(c) < 0x80)
    return base or "?"


def to_japan_text(text: str, adr, jp_ctl: str = "euc") -> Tuple[str, int]:
    """A USA row's display text as display text for a Japanese row: (text, letters that
    lost an accent or a sign). The bytes are walked as the USA program reads them
    (``adr``: the USA disc's addressing): a two-byte code stays (the same EUC-JP code on
    both discs) unless it is one of the USA font's own five letters; a one-byte
    Latin-1 letter becomes its plain ASCII letter. TxEncodeError when the text cannot
    be read as USA text at all."""
    raw, _ = tc.from_display(text, ctl="us")
    out = bytearray()
    lost = 0
    i, n = 0, len(raw)
    while i < n:
        b = raw[i]
        if b < 0x80:
            out.append(b)
            i += 1
            continue
        nxt = raw[i + 1] if i + 1 < n else 0
        if adr.two_byte(b, nxt) or (b, nxt) in _KEPT_PAIRS:
            if b == 0xA4 and nxt in USA_ONLY:
                out += USA_ONLY[nxt]
                lost += 1
            else:
                out += bytes((b, nxt))
            i += 2
            continue
        out += plain(bytes((b,)).decode("latin-1")).encode("ascii", "replace")
        lost += 1
        i += 1
    return tc.to_display(bytes(out), ctl=jp_ctl), lost


def to_japan_sjis(text: str) -> Tuple[str, int]:
    """The same for a Japanese row kept in Shift-JIS (quests, citizens, treasure): its
    display text is plain Unicode, so only letters Shift-JIS has no code for lose
    their accent. Escapes (``⟦XX⟧``) are left as they are."""
    out, lost = [], 0
    for ch in text:
        if ord(ch) < 0x80 or ch in "⟦⟧":
            out.append(ch)
            continue
        try:
            ch.encode("shift_jis")
            out.append(ch)
        except UnicodeEncodeError:
            out.append(plain(ch))
            lost += 1
    return "".join(out), lost


def make(usa_iso: str, japan_iso: str, src_project: Optional[dict] = None,
         log: Callable[[str], None] = print) -> Tuple[dict, dict]:
    """(project for the Japanese disc, report). ``src_project``: a project made for the
    USA disc; its translations are used where it has one, the English elsewhere.
    report = {"rows", "paired", "filled", "from_project", "plain", "refused": {id: [why]},
              "unpaired": {category: visible rows with no twin}}"""
    import txfam_txt as fx
    if txsource.identify_disc(usa_iso) != "usa":
        raise RebaseError(f"{Path(usa_iso).name} is not a USA disc of Xenosaga Episode II")
    if txsource.identify_disc(japan_iso) != "jp":
        raise RebaseError(f"{Path(japan_iso).name} is not a Japanese disc of Xenosaga Episode II")
    tr: Dict[str, str] = {}
    lang = "en"
    if src_project is not None:
        src_project = txproject.normalise(src_project)
        usa_rid = txproject.retail_id(usa_iso)
        if src_project.get("retail_id") and src_project["retail_id"] != usa_rid:
            raise RebaseError("the project given with --from was not made for this USA disc")
        tr = {k: v["text"] for k, v in src_project["translations"].items() if v.get("text")}
        lang = src_project.get("language") or "en"
    log("pairing the two discs (the first time takes a minute or two)")
    res = txsource.align(usa_iso, japan_iso, log=lambda m: None)
    back = res.get("back") or {}
    usa_rows = {r["id"]: r for r in fx.rows(usa_iso)}
    adr = tc.load_fonts(usa_iso)["font0"].adr
    project = txproject.new_project(lang, txproject.retail_id(japan_iso))
    project["carried_from"] = {"usa": txproject.retail_id(usa_iso)}
    report = {"rows": 0, "paired": 0, "filled": 0, "from_project": 0, "plain": 0, "refused": {}, "unpaired": {},
              "same": 0, "refused_by_cat": {}}
    import glyphs
    edits: Dict[str, str] = {}
    cat_of: Dict[str, str] = {}
    for r in fx.rows(japan_iso):
        if r.get("hide") or r.get("lock"):
            continue
        report["rows"] += 1
        u = back.get(r["id"])
        urow = usa_rows.get(u) if u is not None else None
        usable = urow is not None and ((r.get("ctl") == "euc" and urow.get("ctl") == "us")
                                       or r.get("ctl") == "sjis")
        if usable and r.get("ctl") == "euc" and not tr.get(u):
            # a USA string that is still a developer's Japanese line is no English to carry over
            try:
                usable = glyphs.visible_retail(tc.from_display(urow["src"], ctl="us")[0])
            except tc.TxEncodeError:
                usable = False
        if not usable:
            report["unpaired"][r["cat"]] = report["unpaired"].get(r["cat"], 0) + 1
            continue
        report["paired"] += 1
        text = tr.get(u)
        if text:
            report["from_project"] += 1
        else:
            text = urow["src"]
        if not text.strip():
            continue
        try:
            jtext, lost = (to_japan_sjis(text) if r.get("ctl") == "sjis" else to_japan_text(text, adr, "euc"))
        except tc.TxEncodeError as e:
            report["refused"][r["id"]] = [str(e)]
            report["refused_by_cat"][r["cat"]] = report["refused_by_cat"].get(r["cat"], 0) + 1
            continue
        report["plain"] += lost
        if jtext != r["src"]:
            edits[r["id"]] = jtext
            cat_of[r["id"]] = r["cat"]
        else:
            report["same"] += 1
    log(f"checking {len(edits)} lines as a build of the Japanese disc would")
    bad = fx.validate(edits, japan_iso)
    for rid, why in bad.items():
        report["refused"][rid] = list(why)
        report["refused_by_cat"][cat_of.get(rid, "?")] = report["refused_by_cat"].get(cat_of.get(rid, "?"), 0) + 1
        edits.pop(rid, None)
    project["translations"] = {k: {"text": v, "state": "done"} for k, v in edits.items()}
    report["filled"] = len(edits)
    return project, report


def summary(report: dict) -> List[str]:
    out = [f"{report['filled']} of {report['rows']} lines of the Japanese disc now carry the other disc's text "
           f"({report['paired']} have a twin; {report['from_project']} from the project, the rest English)"]
    if report["plain"]:
        out.append(f"{report['plain']} letter(s) lost an accent or a sign (the Japanese font does not have them)")
    if report["refused"]:
        first = next(iter(report["refused"].items()))
        out.append(f"{len(report['refused'])} line(s) could not be carried over and keep their Japanese ("
                   + ", ".join(f"{c} {n}" for c, n in sorted(report["refused_by_cat"].items(), key=lambda kv: -kv[1]))
                   + f"); first: {first[0]}: {first[1][0][:120]}")
    if report["unpaired"]:
        out.append("lines with no twin on the USA disc, which keep their Japanese: "
                   + ", ".join(f"{c} {n}" for c, n in sorted(report["unpaired"].items(), key=lambda kv: -kv[1])))
    return out


def selftest(usa: Optional[str] = None, japan: Optional[str] = None) -> int:
    ok = True

    def check(cond, msg):
        nonlocal ok
        print(("ok   " if cond else "FAIL ") + msg)
        ok = ok and bool(cond)

    check(plain("é") == "e" and plain("Ä") == "A" and plain("ß") == "ss" and plain("ñ") == "n" and plain("¿") == "",
          "an accented letter is written without its accent; ß is ss")
    if usa:
        adr = tc.load_fonts(usa)["font0"].adr
        t, lost = to_japan_text("D⟦A4⟧⟦A1⟧mmerung caf⟦A4⟧⟦A2⟧ "
                                "PlayStation⟦A4⟧⟦A5⟧2", adr)
        check(t == "Dammerung cafe PlayStation2" and lost == 3,
              f"the USA font's own letters (ä é ®) become plain letters on the Japanese disc ({t!r})")
        t2, lost2 = to_japan_text("[Canaan]What is this thing?\nslot £° ¡ü", adr)
        back_us = tc.from_display(t2, ctl="euc")[0]
        check(t2.startswith("[Canaan]What is this thing?\n") and lost2 == 0
              and back_us.endswith(b"slot \xa3\xb0 \xa1\xfc"),
              "plain English, a speaker tag, a line break, the slot digit and the end mark come over byte for byte")
        t3, lost3 = to_japan_text("¿Dónde está el niño?", adr)
        check(t3 == "Donde esta el nino?" and lost3 == 4,
              f"a translation's accented letters are written plain and counted ({t3!r}, {lost3})")
    if usa and japan:
        import txfam_txt as fx
        project, report = make(usa, japan, log=lambda m: None)
        jp_rows = {r["id"]: r for r in fx.rows(japan)}
        tr = project["translations"]
        check(project["retail_id"] == txproject.retail_id(japan) and report["filled"] == len(tr) > 8000
              and all(k in jp_rows for k in tr),
              f"an English project for the Japanese disc: {report['filled']} lines filled of {report['rows']} "
              f"({report['paired']} paired, {len(report['refused'])} refused)")
        check(not fx.validate({k: v["text"] for k, v in list(tr.items())[:3000]}, japan),
              "the lines it fills pass the Japanese disc's own build checks")
        some = next((k for k, v in tr.items() if v["text"].startswith("[") and "]" in v["text"]), None)
        check(some is not None and jp_rows[some]["src"].startswith("["),
              "a line with a speaker tag lands on a Japanese line that has one")
        sp = {"format": 1, "language": "es", "retail_id": txproject.retail_id(usa), "translations": {}}
        back = txsource.align(usa, japan, log=lambda m: None)["back"]
        jid, uid = next((j, u) for j, u in back.items() if j in tr and not tr[j]["text"].startswith("["))
        sp["translations"][uid] = {"text": "Mañana", "state": "done"}
        p2, r2 = make(usa, japan, sp, log=lambda m: None)
        check(p2["language"] == "es" and p2["translations"][jid]["text"] == "Manana" and r2["from_project"] >= 1,
              "a USA-disc project's translation is used where it has one, the English elsewhere")
        for line in summary(report):
            print("     " + line[:200])
    print("selftest", "passed" if ok else "FAILED")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("--usa", required=True)
    m.add_argument("--japan", required=True)
    m.add_argument("--from", dest="src")
    m.add_argument("--out", required=True)
    t = sub.add_parser("selftest")
    t.add_argument("--usa")
    t.add_argument("--japan")
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        return selftest(a.usa, a.japan)
    return run(a.usa, a.japan, a.src, a.out)


def run(usa: str, japan: str, src: Optional[str], out: str) -> int:
    outp = Path(out).expanduser()
    if outp.exists():
        print(f"refused: {outp} already exists", file=sys.stderr)
        return 1
    try:
        sp = txproject.load(str(Path(src).expanduser())) if src else None
        project, report = make(usa, japan, sp)
    except (RebaseError, txproject.ProjectError, txsource.SourceError, OSError) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    txproject.save(str(outp), project)
    for line in summary(report):
        print(line)
    print(f"wrote {outp}. Open the Japanese disc in the translation editor, then this project; "
          f"or build it: python cli.py tx-build --project \"{outp}\" --retail JAPAN.iso --out OUT.iso")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
