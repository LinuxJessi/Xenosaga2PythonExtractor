"""txplaceholder.py — Japanese developer text left in the USA data.

Some USA rows are not English at all. They are Japanese notes and stand-in
names the developers left behind: 予備１ ("spare 1"), ＣＲＥ００６, 敵０1
("enemy 01"), 以下雑用データ ("misc data below"), テストメッセージ表示中
("test message showing"). The USA codec shows their bytes one by one, so the
editor saw junk like ``Í½È÷£±`` or ``£Ã£Ò£Å£°£°£¶``.

``classify(src)`` turns a row's display text back into its bytes (the same
bytes ``txcodec.from_display`` writes) and reads them as Japanese:
EUC-JP for the whole text, then Shift-JIS for the whole text (a few script
banks hold Shift-JIS), then EUC-JP run by run (a text that mixes Latin-1
letters with a Japanese run). A text is a placeholder when it has Japanese in
it and no letter of another script (Latin, Greek) outside the codes (``$col…;``, ``%d``, ``&01``).

So these stay ordinary text:
    Café, Señor              accented Latin-1 letters
    PlayStation⟦A4⟧⟦A5⟧2     a Japanese pair inside an English line
    MEMORY CARD slot £°      a full-width digit the game fills in, in English
    ...the enemies.¡ü        the battle window's end mark (●) after English

    python3 txplaceholder.py selftest
    python3 txplaceholder.py show "Í½È÷£±"
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Optional, Tuple

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

HIDE = "developer placeholder, not shown in the game"

_ESC = re.compile(r"⟦([0-9A-Fa-f]{2})⟧")
_HIGH_RUN = re.compile(rb"[\x80-\xff]+")


def _is_japanese(ch: str, halfwidth: bool = True) -> bool:
    o = ord(ch)
    return (0x3000 <= o <= 0x30FF          # CJK punctuation, hiragana, katakana
            or 0x3400 <= o <= 0x9FFF       # kanji
            or 0xFF01 <= o <= 0xFF60       # full-width letters and digits
            or 0xFFE0 <= o <= 0xFFEF
            or (halfwidth and 0xFF61 <= o <= 0xFF9F))   # half-width kana


def _to_bytes(src: str, ctl: str) -> Optional[bytes]:
    """The row's bytes, with each line break as 0x0A. The codec first; if it
    refuses the text, a plain reading (Latin-1 characters and ⟦XX⟧ escapes)."""
    try:
        import txcodec as tc
        data = tc.from_display(src, ctl=ctl)[0]
        return _exe_chars(data) if ctl == "exe" else data.replace(b"\\n", b"\n")
    except Exception:
        pass
    out = bytearray()
    pos = 0
    for m in _ESC.finditer(src):
        chunk = src[pos:m.start()]
        try:
            out += chunk.encode("latin-1")
        except UnicodeEncodeError:
            return None
        out.append(int(m.group(1), 16))
        pos = m.end()
    try:
        out += src[pos:].encode("latin-1")
    except UnicodeEncodeError:
        return None
    return bytes(out)


def _exe_chars(data: bytes) -> bytes:
    """A program string's character bytes: the print routine's control codes and their
    parameters left out (``exetext._print_chars``), line breaks kept. A written-out ``\\n``
    reads as a break too."""
    try:
        import exetext
        d = data + b"\0"
        toks, _ = exetext.print_tokens(d, 0, len(d))
        data = b"".join(d[a:z] for k, a, z in toks
                        if (k == "char" and d[a] >= 0x20) or d[a:z] == b"\n")
    except Exception:
        data = bytes(c for c in data if c >= 0x20 or c == 0x0A)
    return data.replace(b"\\n", b"\n")


def _euc_pairs(run: bytes) -> Tuple[str, bool]:
    """A run of high bytes read pair by pair as EUC-JP; a byte that starts no
    pair stays the Latin-1 character it is."""
    out, i, found = [], 0, False
    while i < len(run):
        ch = None
        if i + 1 < len(run):
            try:
                ch = run[i:i + 2].decode("euc_jp")
            except UnicodeDecodeError:
                ch = None
        if ch is not None and len(ch) == 1:
            out.append(ch)
            found = found or _is_japanese(ch)
            i += 2
        else:
            out.append(run[i:i + 1].decode("latin-1"))
            i += 1
    return "".join(out), found


def _decode(data: bytes) -> Optional[str]:
    """The bytes read as Japanese, or None when no reading gives any."""
    try:
        text = data.decode("euc_jp")
        if any(_is_japanese(c) for c in text):
            return text
    except UnicodeDecodeError:
        pass
    try:
        # Shift-JIS reads almost any Latin-1 byte as a half-width kana, so only
        # its two-byte characters count as Japanese here
        text = data.decode("cp932")
        if any(_is_japanese(c, halfwidth=False) for c in text):
            return text
    except UnicodeDecodeError:
        pass
    # run by run: Latin-1 letters stay as they are, EUC-JP pairs are read as Japanese
    parts, pos, found = [], 0, False
    for m in _HIGH_RUN.finditer(data):
        parts.append(data[pos:m.start()].decode("latin-1"))
        text, hit = _euc_pairs(m.group())
        parts.append(text)
        found = found or hit
        pos = m.end()
    parts.append(data[pos:].decode("latin-1"))
    return "".join(parts) if found else None


def classify(src: str, ctl: str = "us") -> Tuple[bool, Optional[str]]:
    """(is_placeholder, decoded). ``decoded`` is the text read as Japanese
    (None when it holds no Japanese). ``is_placeholder`` is True only when
    that reading has no letter of another script outside the codes."""
    if not src or not any(ord(c) >= 0x80 or c == "⟦" for c in src):
        return False, None
    if "⟦" not in src and not any(0xA1 <= ord(c) <= 0xFF for c in src):
        # no byte shown as a Latin-1 sign or an escape: the codec already shows the text as
        # it is meant, Japanese included (a Japan disc, the full-width save title); left alone
        return False, None
    data = _to_bytes(src, ctl)
    if data is None:
        return False, None
    text = _decode(data)
    if text is None:
        return False, None
    try:
        import txcodec as tc
        words = tc.strip_tokens(text)
    except Exception:
        words = text
    if any(c.isalpha() and not _is_japanese(c) for c in words):
        return False, text           # a letter of another script (Latin, accented, Greek): real text
    jp = sum(1 for c in words if _is_japanese(c, halfwidth=False))
    if jp == 0:
        return False, text           # half-width kana only: too weak a sign (two stray bytes make one)
    if jp == 1 and any(not (c.isascii() and (c.isdigit() or c.isspace())) for c in words
                       if not _is_japanese(c, halfwidth=False)):
        return False, text           # one stray pair among other bytes (an address, a table), not a note
    return True, text


# ---------------------------------------------------------------------------

def selftest() -> int:
    ok = True

    def chk(cond, what):
        nonlocal ok
        print(("ok   " if cond else "FAIL ") + what)
        ok = ok and bool(cond)

    yes = {
        "£Ã£Ò£Å£°£°£¶": "ＣＲＥ００６",
        "Í½È÷£±": "予備１",
        "Å¨£°1": "敵０1",
        "Å¨10": "敵10",
        "°Ê²¼»¨ÍÑ¥Ç¡¼¥¿": "以下雑用データ",
        "Í½È÷ÀâÌÀ": "予備説明",
        "11¥Æ¥¹¥È¥á¥Ã¥»¡¼¥¸\nÉ½¼¨Ãæ": "11テストメッセージ\n表示中",
        "12⟦A4⟧⟦CE⟧¿Í⟦A4⟧⟦C7⟧⟦A4⟧⟦B9⟧": "12の人です",
        # Shift-JIS in a USA bank (sc1110): テストメッセージ / 表示中, の人です
        "11⟦83⟧e⟦83⟧X⟦83⟧g⟦83⟧⟦81⟧⟦83⟧b⟦83⟧Z⟦81⟧[⟦83⟧W\n⟦95⟧\\⟦8E⟧⟦A6⟧⟦92⟧⟦86⟧":
            "11テストメッセージ\n表示中",
        "12⟦82⟧Ì⟦90⟧l⟦82⟧Å⟦82⟧·": "12の人です",
        "$col808080;Í½È÷": "$col808080;予備",
    }
    for s, want in yes.items():
        got = classify(s)
        chk(got == (True, want), f"placeholder {s!r} -> {got[1]!r}")
    no = ["Café", "Señor Ñoño", "Shion", "", "-reserve-", "PlayStation⟦A4⟧⟦A5⟧2",
          "Memory card (8MB) (for PlayStation⟦A4⟧⟦A5⟧2) in MEMORY CARD slot £°\nis full",
          "Costs £5", "$col808080;I'll charge EC to 200.¡ü", "Über straße", "αβ★○♪"]
    for s in no:
        chk(not classify(s)[0], f"not a placeholder: {s!r}")
    for s in ("à¡«", "¸¡«", "ðÐ+", "\n⟦D7⟧£<"):
        chk(not classify(s, "exe")[0], f"one stray pair among other bytes is not a note: {s!r}")
    chk(not classify("⟦8E⟧«")[0] and not classify("⟦8E⟧«⟦8E⟧Ý")[0],
        "half-width kana alone (EUC 0x8E pairs) is not a note")
    chk(classify("ＸｅｎｏｓａｇａＥＰＩＩ−００", "sjis") == (False, None),
        "text the codec already shows as Japanese is left alone (the save title)")
    chk(classify("Costs £5")[1] is None, "£ alone in real text is not read as Japanese")
    chk(classify("PlayStation⟦A4⟧⟦A5⟧2")[1] == "PlayStationぅ2", "mixed text is decoded but kept")
    # a Latin-1 letter beside a Japanese run: whole-text readings fail, the run is read alone
    chk(classify("Í½È÷ é") == (False, "予備 é"), "run by run: accented letter kept, run decoded")
    chk(classify("Í½È÷\xa0") == (True, "予備\xa0"), "run by run: a stray byte after the run")
    chk(classify("¿¡Ñ!")[0] is False, "Spanish signs alone are not read as half-width kana")
    # program strings: the print routine's codes and their parameters are left out before reading
    got = classify("⟦19⟧⟦00⟧⟦0C⟧⟦20⟧⟦20⟧⟦80⟧×⟦0C⟧⟦80⟧⟦80⟧⟦80⟧¥Ü¥¿¥ó¡§ÃæÃÇ", "exe")
    chk(got == (True, "×ボタン：中断"), f"exe: print codes left out before reading ({got})")
    got = classify("¥Ð¥È¥ë¡ü¥Î¥ó\\n¥É¥¦¡ü", "exe")
    chk(got == (True, "バトル●ノン\nドウ●"), f"exe: a written-out \\n is a break, not a letter n ({got})")
    chk(classify("¥»¡¼¥Ö¡¡%5dKbyte", "exe")[0] is False, "exe: Japanese with a Latin word is not a placeholder")
    print("selftest", "passed" if ok else "FAILED")
    return 0 if ok else 1


self_test = selftest     # the name cli.py self-test calls


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["selftest"]:
        return selftest()
    if argv[:1] == ["show"] and len(argv) == 2:
        print(classify(argv[1]))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
