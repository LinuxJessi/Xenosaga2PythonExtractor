"""txspeakers.py — speaker names for the translation editor's "By speaker" view.

On Episode I the cutscene scripts pass Japanese name-box text even on the USA
disc, so that kit ships a table from the Japanese name to the English label
(``txspeakers.json``, paired from two discs). Episode II needs none: on the USA
discs a field or message-window line carries its own ``[Name]`` tag in
English, and the row's ``ctx`` is that name (``txfam_txt``). ``load()``
therefore answers an empty table unless a ``txspeakers.json`` is put beside
this file, which the page then applies the same way (Japanese name -> label).

Cutscene lines (``cfe.setMes``, 1,642 shown rows on USA Disc 1) and battle
lines (``bat.msgPut``, 567) have no speaker, and the game keeps none for them
anywhere (looked for 2026-11-26, ``NO_SPEAKER`` below). The editor lists them
in "By speaker" under "Speaker not recorded" instead of inventing names.
"""
from __future__ import annotations

import json
from pathlib import Path

TABLE = Path(__file__).resolve().parent / "txspeakers.json"

# Where a cutscene or battle line's speaker could have been, and what is there
# (USA Disc 1 and Japan Disc 1, 2026-11-26). Shown by nothing; it is the record
# behind the editor's "Speaker not recorded" node.
NO_SPEAKER = (
    "cfe.setMes(text, first frame, last frame, voice, flag) is the only call that shows a cutscene "
    "line (xenosaga2-decompiled symbols/script_natives.tsv: (text, int, int, text, int) x1946). "
    "Its handler FUN_0024dc78 fills one 0x44c-byte record per call: +0x00 first frame, +0x04 last "
    "frame, +0x08 the flag, +0x0C the text (0x400 bytes), +0x40C the voice name; nothing else.",
    "The voice is not per line: of the 1,946 calls on USA Disc 1, the 1,649 with a line all pass "
    "an empty voice; the 91 that name one (cfevent/BE6302/BE6302) have an empty text and name the "
    "whole event's voice track; the other 206 pass an empty text and "
    "an empty voice. The flag is 0 except on 3 calls (sc8040 "
    "and sc8050); what it does is not traced, and only 0 or 1 is ever passed, not a name or an id.",
    "The Japanese discs make the same calls with the line inline in the script, again with no "
    "name (sc6302's three lines; the speaker is known only because the third says "
    "'My name is Richard!').",
    "bat.msgPut(x, y, text, a, b, c) -> FUN_00a9ffd8 -> FUN_00a9c3a0(x, y, text, a, b, c), the "
    "last three defaulting to 60, 428, 40: no unit or actor. Its lines include narration "
    "('Overload (strength down).', 'Analysis complete.') as well as speech.",
    "Voice files: one track per event, so their names do not name speakers; the 54 one-line "
    "clips named by speaker (S-03-09-20\\030920_Albedo_01 ...) are named by no script "
    "(docs/DIALOGUE.md).",
)


def load() -> dict:
    try:
        data = json.loads(TABLE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}
