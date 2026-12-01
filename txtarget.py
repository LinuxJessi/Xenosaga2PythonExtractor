"""txtarget.py — the language a translation goes INTO, and how a build draws it.

The translation editor's source text is the English of the USA discs; its
target can be any language. What a build has to do depends on what the USA
font (font0.us / font1.us) can already draw:

* **builtin** — every letter of the language is in the font: ASCII and all of
  Latin-1 (``txcodec.US_NATIVE``: Spanish, German, Italian, Portuguese, Dutch,
  the Nordic languages...), plus the Greek alphabet. ``txcodec`` writes the
  retail bytes; nothing is drawn.
* **script-hybrid** — a Latin alphabet with a few letters Latin-1 lacks
  (French œ Œ Ÿ, Polish ł ś ż ć ń ą ę ź, Czech č ř ě ů, Turkish ğ ı ş, ...):
  the letters the font has stay retail, the others are drawn from a TrueType
  font into free font cells.
* **script** — a script the disc never had (Cyrillic, Arabic, Hebrew,
  Devanagari, Hangul, Thai, Georgian, Cherokee, Japanese, ...): every letter
  is shaped with HarfBuzz and drawn from a TrueType font. Right-to-left
  scripts are ordered, wrapped and (optionally) right-aligned at build time.

Episode I's kit has a fourth kind, **japanese** (its USA fonts keep the
Japanese kana and kanji). The Episode II USA fonts do not: the kana row holds
placeholder marks. A project that says "japanese" is built as "script".

Kinds are decided from the language's alphabet against the font
(``_kind_of``), never by hand; ``TARGETS`` is the table the editor offers,
``profile(code)`` one entry, ``coverage()`` the per-character answer for a set
of strings.

What a new-letter build does is the kit's own ``lang-scan`` / ``lang-encode``
(``langpack.py``, ``glyphs.py``, docs/ALPHABETS.md), driven here without the
translator ever seeing a tree (``plan_glyphs``):

1. The project's translations are written as a text-export tree and an
   exe-export tree in a temporary folder (``txfam_txt.write_tree``,
   ``txfam_exe.write_tree``): only the files the project touches, every other
   string of those files as on the disc.
2. ``lang-scan`` shapes that text with the project's font, draws the glyphs
   and gives each a code from the USA build's three tiers (lone bytes, A4
   pairs, AD pairs: 246 cells in all), keeping every cell the disc's
   retail text or the translation's own Latin-1 letters still use. It writes
   the two rebuilt font files. A translation that needs more distinct glyphs
   than that (Korean, Chinese, Japanese, a whole game in Ethiopic or an Indic
   script) is scanned again for an executable with the font's kanji rows
   opened: 1,271 cells, then 3,255 with the font's second block
   (``scan_fitting``; the build writes the executable patch last). Past that
   the build refuses, with the count and the room.
3. ``lang-encode`` turns the tree into the same tree with the new letters as
   ``⟦XX⟧`` escapes, right-to-left lines reordered and wrapped.
4. The encoded text of each edited row is read back from that tree and
   becomes the row's text for the rest of the build (``GlyphPlan.edits``); the
   families write it like any other text (escapes are never checked against
   the font), and ``txbuild`` patches the two font files.

Nothing derived is stored: the project holds only ``target`` (code, kind,
script, rtl, font path, face, size, align, wrap); the glyph set is made again
from the logical text on every build, so a build is reproducible from the
project and the font.

Rendering: ``px`` 18 and ``baseline`` 19 put Latin capitals where the retail
ones are (``lang-scan``'s defaults); a project can override them. A glyph is
never cut off: when ``lang-scan`` reports ink outside the 20x24 cell (tall
Arabic or Devanagari forms at 18 px), the scan is tried again a row higher
and then half a pixel smaller, and the build's log says what was used
(``_scan_fit``). The field window wraps dialogue by itself; it leaves a line
of up to 410 px alone (measured in the running game, docs/ALPHABETS.md), so a
right-to-left project is pre-wrapped at ``wrap`` pixels, 410 (``RTL_WRAP``)
when the project gives none.

Chinese characters and Japanese kana: the USA font has neither, and
``lang-scan`` by default leaves them alone as "the disc's own Japanese"
(``coverage`` lists them as impossible). For a Chinese or Japanese target
(``draws_han``: the target's script is Hani, Jpan, ...) the build passes
``lang-scan --han`` and they are new glyphs like any other letter, within the
font's room: 246 different characters as the game is, 1,271 or 3,255 when the
build opens the kanji rows for the project (``scan_fitting``). Hangul and every
alphabet or syllabary go through the same way. These full-width scripts are
drawn 17 px on baseline row 18 and every character advances 19 px
(``MONO_SCRIPTS``, lang-scan --mono), in the editor's preview and in the build.

Public API (for txserver / txcatalog / txbuild):

    TARGETS                      list of profile dicts (see profile())
    profile(code) -> dict|None   one profile: code, name, endonym, kind, script,
                                 rtl, sample, alphabet, fonts (Noto names),
                                 render {px, baseline}
    normalise_target(d) -> dict  clean project["target"] (raises TargetError)
    resolve_target(project)      profile defaults + project["target"] (+ language)
    coverage(texts, target, font="field", face="font1", ttf=None, ttf_face=0)
                                 -> {native, glyph, folded, impossible,
                                     missing_in_font, counts}
    system_fonts(script=None, chars=None) -> [{path, face, family, style,
                                 noto, scripts}] fonts installed on this machine
    suggest_fonts(target, chars=None) -> {"noto": [family], "installed": system_fonts()[:12]}
    shaping_available() -> (bool, message)
    needs_glyphs(target, rows, edits) -> bool
    room(retail) -> {"none": n, "kanji": n, "kanji2": n}   new letters a build can draw
    large_alphabet_note(retail, target, edits) -> dict|None   what Check project can say
    scan_fitting(retail, target, trees, out, log) -> (code, out, err, unlock)
    plan_glyphs(retail, target, rows, edits, log) -> GlyphPlan
    preview(retail, target, text, font="field", face="font1", ctl="us") -> ([png per line], encoded)

    python3 txtarget.py list
    python3 txtarget.py fonts --script Cyrl
    python3 txtarget.py coverage --code pl --text "Zażółć gęślą jaźń"
    python3 txtarget.py selftest --iso RETAIL [--out DIR]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import txcodec as tc  # noqa: E402

KINDS = ("builtin", "script-hybrid", "japanese", "script")     # "japanese" is read as "script" here
UNLOCKS = ("none", "kanji", "kanji2")        # font.UNLOCK_MODES: the executable unlocks a build may use for room
RTL_WRAP = 410               # px a right-to-left line is pre-wrapped at when the project gives no "wrap":
                             # the field window leaves lines up to 410 px alone (docs/ALPHABETS.md, measured)
FIELD_SPACE_PX = 5           # the field window's space advance ($xx1,4 + 1), which right-align padding needs


class TargetError(tc.TxBuildError):
    """A target the build cannot draw; the message says why (per row id)."""


# ---------------------------------------------------------------------------
# rendering defaults per script
# ---------------------------------------------------------------------------
# px = em size, baseline = cell row of the baseline. 18 on row 19 puts Latin
# capitals where the retail ones are (lang-scan's own defaults); a project overrides.
# xscale and the battle_* keys are Episode I's (its fonts are condensed and its
# battle HUD has a font of its own); they are accepted and not used here.
#
# Chinese characters, kana and Hangul: 17 px on baseline row 18 puts the ink on rows
# 3-19, 16-17 px wide, where the Japanese game's own kanji sit (font1.tex: rows 3-19,
# columns 1/2-18 for 2,900 of 2,965 kanji). At the Latin default (18 on 19) they are a
# row taller and lower than that. These scripts are also drawn full-width
# (``MONO_SCRIPTS``, lang-scan --mono): every character advances 19 px, as on the
# Japanese disc, instead of ink + 2, which made neighbours touch (seen in PCSX2,
# 2026-11-21, xs2-ingame-chinese-*.png). Episode III's kit made the same change
# (px 17) after its 20 px glyphs filled the cell edge to edge; Episode II's default
# was 18, so no glyph touched the cell's edge here.
_CJK_RENDER = {"px": 17.0, "baseline": 18, "xscale": 1.0}
MONO_SCRIPTS = ("Hani", "Hans", "Hant", "Jpan", "Hira", "Kana", "Hrkt", "Bopo", "Hang", "Kore")
RENDER: Dict[str, dict] = {sc: _CJK_RENDER for sc in MONO_SCRIPTS}
BATTLE_RENDER = {"battle_px": 18.0, "battle_baseline": 17, "battle_xscale": 1.0}
_DEFAULT_RENDER = {"px": 18.0, "baseline": 19, "xscale": 1.0}

# Noto families that cover each script (free, SIL OFL)
NOTO: Dict[str, List[str]] = {
    "Latn": ["Noto Sans", "Noto Serif"], "Cyrl": ["Noto Sans", "Noto Serif"],
    "Grek": ["Noto Sans", "Noto Serif"], "Armn": ["Noto Sans Armenian"],
    "Geor": ["Noto Sans Georgian"], "Hebr": ["Noto Sans Hebrew"],
    "Arab": ["Noto Sans Arabic", "Noto Naskh Arabic"], "Deva": ["Noto Sans Devanagari"],
    "Thai": ["Noto Sans Thai"], "Ethi": ["Noto Sans Ethiopic"],
    "Hang": ["Noto Sans KR"], "Hani": ["Noto Sans SC", "Noto Sans TC"],
    "Jpan": ["Noto Sans JP"],
}

# Characters a font must have to count as covering a script (system_fonts).
_PROBE: Dict[str, str] = {
    "Latn": "ąćęłńśźżčďěňřšťůžőűășțğışđĉĝĥĵŝŭ",
    "Cyrl": "абвгдеёжзийклмнопрстуфхцчшщъыьэюяАБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯіїєґ",
    "Grek": "αβγδεζηθικλμνξοπρστυφχψωςάέήίόύώΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ",
    "Armn": "ԱԲԳԴԵԶԷԸԹԺԻԼԽԾԿՀՁՂՃՄՅՆՇՈՉՊՋՌՍՎՏՐՑՒՓՔՕՖաբգդեզէըթժիլխծկհձղճմյնշոչպջռսվտրցւփքօֆ",
    "Geor": "აბგდევზთიკლმნოპჟრსტუფქღყშჩცძწჭხჯჰ",
    "Hebr": "אבגדהוזחטיכךלמםנןסעפףצץקרשת",
    "Arab": "ءآأؤإئابةتثجحخدذرزسشصضطظعغفقكلمنهوىيپچژگکی،؟",
    "Deva": "अआइईउऊएऐओऔकखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहािीुूेैोौंः्।",
    "Thai": "กขฃคฅฆงจฉชซฌญฎฏฐฑฒณดตถทธนบปผฝพฟภมยรลวศษสหฬอฮะาำิีึืุูเแโใไ่้๊๋",
    "Ethi": "ሀለሐመሠረሰሸቀበተቸኀነኘአከኸወዐዘዠየደጀገጠጨጰጸፀፈፐ።",
    "Hang": "가나다라마바사아자차카타파하한국어안녕세요",
    "Hani": "的一是不了人我在有他这中大来上国个到说们为子和你地出道也时年",
    "Jpan": "あいうえおかきくけこアイウエオカキクケコ日本語漢字",
}


# ---------------------------------------------------------------------------
# profiles
# ---------------------------------------------------------------------------
# (code, English name, endonym, script, rtl, alphabet beyond ASCII, sample,
#  kind for non-Latin scripts). Latin kinds are computed from the alphabet.
_RAW = [
    ("fr", "French", "Français", "Latn", False, "àâæçéèêëîïôœùûüÿÀÂÆÇÉÈÊËÎÏÔŒÙÛÜŸ«»",
     "Portez ce vieux whisky au juge blond qui fume. « Où est KOS-MOS ? »"),
    ("es", "Spanish", "Español", "Latn", False, "áéíñóúüÁÉÍÑÓÚÜ¿¡«»",
     "El veloz murciélago hindú comía feliz cardillo y kiwi. ¿Dónde está?"),
    ("de", "German", "Deutsch", "Latn", False, "äöüßÄÖÜ„“",
     "Victor jagt zwölf Boxkämpfer quer über den großen Sylter Deich."),
    ("it", "Italian", "Italiano", "Latn", False, "àèéìíîòóùúÀÈÉÌÍÎÒÓÙÚ",
     "Ma la volpe col suo balzo ha raggiunto il quieto Fido. Perché è così?"),
    ("pt", "Portuguese", "Português", "Latn", False, "áâãàçéêíóôõúÁÂÃÀÇÉÊÍÓÔÕÚ",
     "Luís argüia à Júlia que «brações, fé, chá, óxido, pôr, zângão» eram palavras."),
    ("pt-BR", "Portuguese (Brazil)", "Português (Brasil)", "Latn", False,
     "áâãàçéêíóôõúÁÂÃÀÇÉÊÍÓÔÕÚ", "À noite, vovô Kowalsky vê o ímã cair no pé do pinguim."),
    ("nl", "Dutch", "Nederlands", "Latn", False, "éëïöüèáóúÉËÏÖÜ",
     "Pa's wijze lynx bezag vroom het fikse aquaduct. Één, twee, drieëntwintig."),
    ("ca", "Catalan", "Català", "Latn", False, "àçéèíïòóúüÀÇÉÈÍÏÒÓÚÜ·",
     "Jove xef, porti whisky amb quinze glaçons d'hidrogen, coi! Col·lega."),
    ("sv", "Swedish", "Svenska", "Latn", False, "åäöÅÄÖ",
     "Flygande bäckasiner söka hwila på mjuka tuvor."),
    ("da", "Danish", "Dansk", "Latn", False, "æøåÆØÅ",
     "Høj bly gom vandt fræk sexquiz på wc."),
    ("no", "Norwegian", "Norsk", "Latn", False, "æøåÆØÅ",
     "Vår sære Zulu fra badeøya spilte jo whist og quickstep i min taxi."),
    ("fi", "Finnish", "Suomi", "Latn", False, "äöåšžÄÖÅŠŽ",
     "Törkylempijävongahdus. Šakki ja žirafi."),
    ("is", "Icelandic", "Íslenska", "Latn", False, "áðéíóúýþæöÁÐÉÍÓÚÝÞÆÖ",
     "Kæmi ný öxi hér, ykist þjófum nú bæði víl og ádrepa."),
    ("ga", "Irish", "Gaeilge", "Latn", False, "áéíóúÁÉÍÓÚ",
     "D'fhuascail Íosa Úrmhac na hÓighe Beannaithe pór Éava agus Ádhaimh."),
    ("af", "Afrikaans", "Afrikaans", "Latn", False, "êëéèîïôûÊËÉÈÎÏÔÛ",
     "Sê vir die mense: môre is ’n nuwe dag."),
    ("sq", "Albanian", "Shqip", "Latn", False, "çëÇË",
     "Unë jam KOS-MOS. Çfarë dëshironi?"),
    ("id", "Indonesian", "Bahasa Indonesia", "Latn", False, "",
     "Saya KOS-MOS. Apa yang bisa saya bantu?"),
    ("eo", "Esperanto", "Esperanto", "Latn", False, "ĉĝĥĵŝŭĈĜĤĴŜŬ",
     "Eĥoŝanĝo ĉiuĵaŭde. Laŭ Ludoviko Zamenhof bongustas freŝa ĉeĥa manĝaĵo."),
    ("pl", "Polish", "Polski", "Latn", False, "ąćęłńóśźżĄĆĘŁŃÓŚŹŻ",
     "Zażółć gęślą jaźń. Pchnąć w tę łódź jeża lub ośm skrzyń fig."),
    ("cs", "Czech", "Čeština", "Latn", False, "áčďéěíňóřšťúůýžÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ",
     "Příliš žluťoučký kůň úpěl ďábelské ódy."),
    ("sk", "Slovak", "Slovenčina", "Latn", False, "áäčďéíĺľňóôŕšťúýžÁÄČĎÉÍĹĽŇÓÔŔŠŤÚÝŽ",
     "Kŕdeľ šťastných ďatľov učí pri ústí Váhu mĺkveho koňa obhrýzať kôru."),
    ("sl", "Slovenian", "Slovenščina", "Latn", False, "čšžČŠŽ",
     "Hišničin bratec vzgaja polžke še čez zimo."),
    ("hr", "Croatian", "Hrvatski", "Latn", False, "čćđšžČĆĐŠŽ",
     "Gojazni đačić s biciklom drži hmelj i finu vatu u džepu nošnje."),
    ("hu", "Hungarian", "Magyar", "Latn", False, "áéíóöőúüűÁÉÍÓÖŐÚÜŰ",
     "Árvíztűrő tükörfúrógép."),
    ("ro", "Romanian", "Română", "Latn", False, "ăâîșțĂÂÎȘȚ",
     "Înjurând pițigăiat, zoofobul comandă vexat whisky și tequila."),
    ("tr", "Turkish", "Türkçe", "Latn", False, "çğıİöşüÇĞÖŞÜ",
     "Pijamalı hasta yağız şoföre çabucak güvendi."),
    ("et", "Estonian", "Eesti", "Latn", False, "äöõüšžÄÖÕÜŠŽ",
     "Põdur Zagrebi tšellomängija-följetonist Ciqo külmetas kehvas garaažis."),
    ("lt", "Lithuanian", "Lietuvių", "Latn", False, "ąčęėįšųūžĄČĘĖĮŠŲŪŽ",
     "Įlinkdama fechtuotojo špaga sublykčiojusi pragręžė apvalų arbūzą."),
    ("lv", "Latvian", "Latviešu", "Latn", False, "āčēģīķļņšūžĀČĒĢĪĶĻŅŠŪŽ",
     "Glāžšķūņa rūķīši dzērumā čiepj Baha koncertflīģeļu vākus."),
    ("vi", "Vietnamese", "Tiếng Việt", "Latn", False,
     "àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđĐ",
     "Tôi là KOS-MOS. Bạn cần giúp gì không?"),
    ("ja", "Japanese", "日本語", "Jpan", False, "", "こんにちは、シオン。漢字と仮名、そして叡智。",
     "japanese"),
    ("ru", "Russian", "Русский", "Cyrl", False, _PROBE["Cyrl"][:66],
     "Съешь же ещё этих мягких французских булок, да выпей чаю.", "script"),
    ("uk", "Ukrainian", "Українська", "Cyrl", False,
     "абвгґдеєжзиіїйклмнопрстуфхцчшщьюяАБВГҐДЕЄЖЗИІЇЙКЛМНОПРСТУФХЦЧШЩЬЮЯ’",
     "Чуєш їх, доцю, га? Кумедна ж ти, прощайся без ґольфів!", "script"),
    ("bg", "Bulgarian", "Български", "Cyrl", False,
     "абвгдежзийклмнопрстуфхцчшщъьюяАБВГДЕЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЬЮЯ",
     "Жълтата дюля беше щастлива, че пухът, който цъфна, замръзна като гьон.", "script"),
    ("sr", "Serbian (Cyrillic)", "Српски", "Cyrl", False,
     "абвгдђежзијклљмнњопрстћуфхцчџшАБВГДЂЕЖЗИЈКЛЉМНЊОПРСТЋУФХЦЧЏШ",
     "Фијуче ветар у шибљу, леди пасаже и куће иза њих и гунђа у оџацима.", "script"),
    ("el", "Greek", "Ελληνικά", "Grek", False, _PROBE["Grek"],
     "Ξεσκεπάζω την ψυχοφθόρα βδελυγμία.", "script"),
    ("hy", "Armenian", "Հայերեն", "Armn", False, _PROBE["Armn"],
     "Բարեւ, աշխարհ։", "script"),
    ("ka", "Georgian", "ქართული", "Geor", False, _PROBE["Geor"],
     "გამარჯობა, სამყარო!", "script"),
    ("ar", "Arabic", "العربية", "Arab", True, _PROBE["Arab"][:44],
     "مرحبا بالعالم! أنا KOS-MOS (3).", "script"),
    ("fa", "Persian", "فارسی", "Arab", True, _PROBE["Arab"],
     "سلام دنیا! من KOS-MOS هستم.", "script"),
    ("he", "Hebrew", "עברית", "Hebr", True, _PROBE["Hebr"],
     "שלום עולם! אני KOS-MOS.", "script"),
    ("hi", "Hindi", "हिन्दी", "Deva", False, _PROBE["Deva"],
     "नमस्ते दुनिया! मैं KOS-MOS हूँ।", "script"),
    ("th", "Thai", "ไทย", "Thai", False, _PROBE["Thai"],
     "สวัสดีชาวโลก", "script"),
    ("am", "Amharic", "አማርኛ", "Ethi", False, _PROBE["Ethi"],
     "ሰላም ዓለም።", "script"),
    ("ko", "Korean", "한국어", "Hang", False, "", "안녕하세요, 세계! 저는 KOS-MOS입니다.", "script"),
    ("zh-Hans", "Chinese (Simplified)", "简体中文", "Hani", False, "",
     "你好，世界！我是KOS-MOS。", "script"),
    ("zh-Hant", "Chinese (Traditional)", "繁體中文", "Hani", False, "",
     "你好，世界！我是KOS-MOS。", "script"),
]

# right-to-left scripts (used for custom "other" targets too)
RTL_SCRIPTS = {"Arab", "Hebr", "Syrc", "Thaa", "Nkoo", "Adlm", "Mand", "Samr", "Rohg"}

# Scripts whose letters join (a joining stroke, or the Devanagari/Bengali/Gurmukhi
# headline): their targets default to "tight" (lang-scan --tight). The game's print
# function (FUN_00197bb8) draws a blank column each side of every glyph, so without
# it every join shows a 2 px gap. Seen in PCSX2 on 2026-11-27: Arabic and N'Ko joined.
TIGHT_SCRIPTS = {"Arab", "Syrc", "Nkoo", "Adlm", "Mand", "Rohg", "Mong", "Deva", "Beng", "Guru"}


def _native_both(ch: str) -> bool:
    # font0.us and font1.us have the same cells. The table is the USA answer whatever build
    # is active when this module is first imported (adapt() gives the others).
    return tc.draws_natively(ch, build="us")


def _kind_of(script: str, alphabet: str, given: Optional[str]) -> Tuple[str, str]:
    """(kind, letters the retail fonts lack) for a profile."""
    if script != "Latn":
        return "script", ""               # also for Japanese: the USA fonts have no kana (see the docstring)
    lacking = "".join(c for c in dict.fromkeys(alphabet) if not _native_both(c))
    return ("builtin" if not lacking else "script-hybrid"), lacking


def _make_targets() -> List[dict]:
    out = []
    for rec in _RAW:
        code, name, endo, script, rtl, alphabet, sample = rec[:7]
        given = rec[7] if len(rec) > 7 else None
        kind, lacking = _kind_of(script, alphabet, given)
        out.append({
            "code": code, "name": name, "endonym": endo, "kind": kind, "script": script,
            "rtl": rtl, "alphabet": alphabet, "lacking": lacking, "sample": sample,
            "fonts": list(NOTO.get(script, ["Noto Sans"])),
            "render": dict(RENDER.get(script, _DEFAULT_RENDER)),
        })
    out.append({
        "code": "other", "name": "Other (custom script)", "endonym": "", "kind": "script",
        "script": "", "rtl": False, "alphabet": "", "lacking": "", "sample": "",
        "fonts": [], "render": dict(_DEFAULT_RENDER),
    })
    return out


# ---------------------------------------------------------------------------
# the language registry (txlangs.py): every other language and written form
# ---------------------------------------------------------------------------
# The 47 profiles above are the long-tested ones; txlangs adds the rest (382
# lines: Cherokee, Inuktitut, Navajo, Hawaiian, Yoruba, Tifinagh, N'Ko, Adlam,
# ...). Each registry line becomes a profile of the same shape; its kind is
# computed from its letters exactly as above. A registry line for a language
# that already has a profile only adds its regions and note.
SCRIPT_NAMES: Dict[str, str] = {
    "Latn": "Latin", "Cyrl": "Cyrillic", "Grek": "Greek", "Armn": "Armenian", "Geor": "Georgian",
    "Hebr": "Hebrew", "Arab": "Arabic", "Syrc": "Syriac", "Thaa": "Thaana", "Nkoo": "N'Ko",
    "Deva": "Devanagari", "Beng": "Bengali", "Guru": "Gurmukhi", "Gujr": "Gujarati", "Orya": "Odia",
    "Taml": "Tamil", "Telu": "Telugu", "Knda": "Kannada", "Mlym": "Malayalam", "Sinh": "Sinhala",
    "Thai": "Thai", "Laoo": "Lao", "Tibt": "Tibetan", "Mymr": "Myanmar", "Ethi": "Ethiopic",
    "Cher": "Cherokee", "Cans": "Canadian syllabics", "Khmr": "Khmer", "Mong": "Mongolian",
    "Tglg": "Baybayin", "Bugi": "Lontara", "Bali": "Balinese", "Sund": "Sundanese", "Java": "Javanese",
    "Olck": "Ol Chiki", "Mtei": "Meitei Mayek", "Vaii": "Vai", "Tfng": "Tifinagh", "Adlm": "Adlam",
    "Yiii": "Yi", "Bamu": "Bamum", "Osge": "Osage", "Hmnp": "Nyiakeng Puachue Hmong", "Lisu": "Lisu",
    "Cakm": "Chakma", "Lana": "Tai Tham", "Tavt": "Tai Viet", "Sylo": "Syloti Nagri", "Limb": "Limbu",
    "Copt": "Coptic", "Osma": "Osmanya", "Rohg": "Hanifi Rohingya", "Hang": "Hangul", "Hani": "Han",
    "Jpan": "Japanese", "Kana": "Katakana",
}
for _sc, _nm in SCRIPT_NAMES.items():
    NOTO.setdefault(_sc, ["Noto Sans " + _nm.replace("'", "").replace(" syllabics", " Canadian Aboriginal")
                          if _sc != "Cans" else "Noto Sans Canadian Aboriginal"])


def _generated(name: str) -> str:
    """Letter sets too big to type: '@ko' (KS X 1001 Hangul), '@zh-Hans'
    (GB 2312 level 1), '@zh-Hant' (Big5 frequent), '@ja' (JIS level 1 kanji +
    kana), '@iu' / '@cr' / '@oj' (Canadian syllabics by Unicode name)."""
    import unicodedata

    def rows(codec, hi, lo=(0xA1, 0xFE)):
        out = []
        for a in range(hi[0], hi[1] + 1):
            for b in range(lo[0], lo[1] + 1):
                try:
                    out.append(bytes((a, b)).decode(codec))
                except UnicodeDecodeError:
                    pass
        return "".join(out)
    if name == "ko":
        return rows("euc_kr", (0xB0, 0xC8))
    if name == "zh-Hans":
        return rows("gb2312", (0xB0, 0xD7))
    if name == "zh-Hant":
        return rows("big5", (0xA4, 0xC6), (0x40, 0xFE))
    if name == "ja":
        kana = "".join(chr(c) for c in range(0x3041, 0x3097)) + "".join(chr(c) for c in range(0x30A1, 0x30FB))
        return kana + rows("euc_jp", (0xB0, 0xCF))
    sets = getattr(_txlangs(), "CANS_SETS", {}).get(name)
    if sets:
        out = []
        for c in sets["consonants"]:
            for v in sets["vowels"]:
                for nm in (f"CANADIAN SYLLABICS {c}{v}",):
                    try:
                        out.append(unicodedata.lookup(nm))
                    except KeyError:
                        pass
        for f in sets["finals"]:
            for nm in (f"CANADIAN SYLLABICS FINAL {f}", f"CANADIAN SYLLABICS {f}"):
                try:
                    out.append(unicodedata.lookup(nm))
                    break
                except KeyError:
                    pass
        return "".join(dict.fromkeys(out))
    return ""


def _txlangs():
    try:
        import txlangs
        return txlangs
    except ImportError:
        return None


def _core(script: str) -> str:
    import unicodedata
    core = getattr(_txlangs(), "SCRIPT_CORE", {}).get(script, "")
    if isinstance(core, str):
        return _generated(core[1:]) if core.startswith("@") else core
    out = []
    for lo, hi in core:
        for cp in range(lo, hi + 1):
            ch = chr(cp)
            if unicodedata.category(ch)[0] in "LM":
                out.append(ch)
    return "".join(out)


def _letters(script: str, field: str) -> str:
    """The registry's letters field -> the alphabet (see txlangs' docstring)."""
    field = field.strip()
    base = ""
    extra = []
    for tok in field.split(" ") if field else []:
        if tok.startswith("@"):
            base += _generated(tok[1:])
        elif tok.startswith("="):
            base += tok[1:]
        else:
            extra.append(tok)
    explicit = base != ""
    extra_s = "".join(extra)
    if script == "Latn":
        ups = "".join(c.upper() for c in extra_s if len(c.upper()) == 1 and c.upper() != c)
        return "".join(dict.fromkeys(extra_s + ups))
    if not explicit:
        base = _core(script)
    letters = base + extra_s
    ups = "".join(c.upper() for c in letters if len(c.upper()) == 1 and c.upper() != c)
    return "".join(dict.fromkeys(letters + ups))


def _registry_targets(have: Dict[str, dict]) -> List[dict]:
    L = _txlangs()
    if L is None:
        return []
    samples = getattr(L, "SAMPLES", {})
    vertical = getattr(L, "VERTICAL", {})
    out = []
    for line in L.DATA.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        f = (line.split("|", 6) + [""] * 7)[:7]
        code, name, endo, scripts, letters, regions, note = (x.strip() for x in f)
        sc = (scripts.split() or ["Latn"])[0]
        extra = {"regions": regions.split(), "scripts": scripts.split()}
        notes = " ".join(x for x in (note, vertical.get(sc, "")) if x)
        if notes:
            extra["notes"] = notes
        if code.lower() in have:
            have[code.lower()].update(extra)
            continue
        alphabet = _letters(sc, letters)
        if sc == "Latn":
            # letters of the language's own name belong to its alphabet too (Kɪsukuma)
            own = "".join(c for c in endo if c.isalpha() and ord(c) > 0x7F)
            alphabet = "".join(dict.fromkeys(alphabet + own + "".join(
                c.upper() for c in own if len(c.upper()) == 1)))
        given = "japanese" if sc == "Jpan" else None
        kind, lacking = _kind_of(sc, alphabet, given)
        sample = samples.get(code, "")
        if not sample:
            # no sample sentence on file: the language's own name and some of its letters
            show = "".join(c for c in alphabet if c.islower() or not c.isupper())[:24]
            sample = (endo + " · KOS-MOS · " + show).strip(" ·")
        out.append(dict({
            "code": code, "name": name, "endonym": endo, "kind": kind, "script": sc,
            "rtl": sc in RTL_SCRIPTS, "alphabet": alphabet, "lacking": lacking, "sample": sample,
            "fonts": list(NOTO.get(sc, ["Noto Sans"])),
            "render": dict(RENDER.get(sc, _DEFAULT_RENDER)), "registry": True,
        }, **extra))
    return out


def _all_targets() -> List[dict]:
    base = _make_targets()
    other = base.pop()                       # "other" stays last
    have = {t["code"].lower(): t for t in base}
    for t in base:
        t.setdefault("script_name", SCRIPT_NAMES.get(t["script"], t["script"]))
    reg = _registry_targets(have)
    for t in reg:
        t["script_name"] = SCRIPT_NAMES.get(t["script"], t["script"])
    reg.sort(key=lambda t: t["name"].lower())
    return base + reg + [other]


TARGETS: List[dict] = _all_targets()
_BY_CODE = {t["code"].lower(): t for t in TARGETS}


def adapt(t: Optional[dict]) -> Optional[dict]:
    """``t`` with ``kind`` / ``lacking`` decided for the fonts of the build that is open
    (``txcodec.active_build``). The table holds the answer for the USA discs; on a Japan
    disc Russian and Japanese are built in and a Latin language with accents needs those
    letters drawn (``txcodec.JP_NATIVE``)."""
    if t is None or tc.active_build() == "us" or t.get("code") == "other":
        return t
    letters = "".join(c for c in dict.fromkeys((t.get("alphabet") or "") + (t.get("sample") or ""))
                      if not c.isspace() and ord(c) >= 0x80 and c != "·")   # · = the generated samples' separator
    lacking = "".join(c for c in letters if not tc.draws_natively(c))
    out = dict(t)
    if not lacking:
        out["kind"] = "builtin"
    elif t.get("script") == "Latn":
        out["kind"] = "script-hybrid"
    else:
        out["kind"] = "script"
    out["lacking"] = lacking if t.get("script") == "Latn" else ""
    out["build"] = tc.active_build()
    return out


def languages(query: str = "") -> List[dict]:
    """Every target language (the 47 tested profiles first, then the registry
    A-Z), filtered by code, English name, own name, script or region; kinds as
    the open build's fonts decide them (``adapt``)."""
    q = (query or "").strip().lower()
    out = []
    for t in TARGETS:
        if t["code"] == "other":
            continue
        hay = " ".join([t["code"], t["name"], t.get("endonym", ""), t.get("script_name", ""),
                        " ".join(t.get("regions", []))]).lower()
        if not q or q in hay or t["code"].lower() == q:
            out.append(adapt(t))
    return out


def profile(code: str) -> Optional[dict]:
    """The TARGETS entry for a language code (case-insensitive; "pt_BR" and
    "pt-br" both find pt-BR), adapted to the open build (``adapt``). A tag the
    list lacks falls back to its longest listed prefix: "pa-Arab-PK" finds
    pa-Arab (Shahmukhi, right to left) before pa (Gurmukhi)."""
    if not code:
        return None
    parts = code.replace("_", "-").lower().split("-")
    for n in range(len(parts), 0, -1):
        hit = _BY_CODE.get("-".join(parts[:n]))
        if hit:
            return adapt(hit)
    return adapt(None)


# ---------------------------------------------------------------------------
# project target
# ---------------------------------------------------------------------------
_TARGET_KEYS = {
    "code": str, "kind": str, "script": str, "language": str, "rtl": bool, "font": str,
    "face": int, "px": float, "baseline": int, "xscale": float, "align": str, "wrap": int, "tight": bool,
    "unlock": str,
    "battle_font": str, "battle_face": int, "battle_px": float, "battle_baseline": int,
    "battle_xscale": float,
}


def normalise_target(t: dict) -> dict:
    """Validate ``project["target"]``; returns a clean copy with only known keys:

    code      language code ("ru", "ar", "ja", "pl", "other", ...)
    kind      builtin | script-hybrid | japanese | script (default: the profile's)
    script    ISO 15924 code ("Cyrl"); required for kind script with code "other"
    language  BCP-47 tag for shaping (default: code)
    rtl       right-to-left paragraphs (default: the profile's)
    font      path of the TrueType/OpenType font new glyphs are drawn from
    face      face index inside a .ttc (default 0)
    px, baseline, xscale   glyph size, baseline row, horizontal squeeze
              (defaults: RENDER[script])
    align     "left" | "right" (right needs a wrap width; RTL dialogue)
    wrap      px to wrap translated lines at (0 = leave wrapping to the game;
              default: 0 for left-to-right, the row's guide / 370 px for RTL)
    tight     joining letters touch (lang-scan --tight; default: on for the
              scripts in TIGHT_SCRIPTS). Preview and build both read it.
    unlock    "none" | "kanji" | "kanji2": pin the executable unlock a build may
              use for room (default: as needed, see ``scan_fitting``). "none"
              refuses the unlock: the build then fails when the letters do
              not fit the retail executable's cells.
    battle_font, battle_face, battle_px, battle_baseline, battle_xscale
              the same for the battle HUD grid (default: font/face, 13 px)
    """
    if not isinstance(t, dict):
        raise TargetError("target must be an object")
    out: dict = {}
    for k, typ in _TARGET_KEYS.items():
        if k not in t or t[k] is None or t[k] == "":
            continue
        v = t[k]
        try:
            if typ is bool:
                if not isinstance(v, bool):
                    raise ValueError
            elif typ is int:
                if isinstance(v, bool) or int(v) != float(v):
                    raise ValueError
                v = int(v)
            elif typ is float:
                if isinstance(v, bool):
                    raise ValueError
                v = float(v)
            else:
                v = str(v)
        except (TypeError, ValueError):
            raise TargetError(f"{k}: expected {typ.__name__}, got {v!r}") from None
        out[k] = v
    if "kind" in out and out["kind"] not in KINDS:
        raise TargetError(f"kind must be one of {', '.join(KINDS)}, not {out['kind']!r}")
    if "align" in out and out["align"] not in ("left", "right"):
        raise TargetError("align must be 'left' or 'right'")
    if "unlock" in out and out["unlock"] not in UNLOCKS:
        raise TargetError(f"unlock must be one of {', '.join(UNLOCKS)}, not {out['unlock']!r}")
    for k in ("face", "battle_face", "wrap"):
        if out.get(k, 0) < 0:
            raise TargetError(f"{k} must not be negative")
    for k in ("px", "battle_px"):
        if k in out and not (6.0 <= out[k] <= 40.0):
            raise TargetError(f"{k} must be between 6 and 40")
    for k in ("xscale", "battle_xscale"):
        if k in out and not (0.3 <= out[k] <= 1.5):
            raise TargetError(f"{k} must be between 0.3 and 1.5")
    if "baseline" in out and not (8 <= out["baseline"] <= 23):
        raise TargetError("baseline must be a cell row 8..23")
    if "battle_baseline" in out and not (6 <= out["battle_baseline"] <= 17):
        raise TargetError("battle_baseline must be a cell row 6..17")
    return out


def resolve_target(project: dict) -> dict:
    """The full target a build uses: the profile of ``target.code`` (or of
    ``project["language"]``) with the project's own settings on top. An
    unknown language code with no target is "builtin" (the editor's
    original behaviour: the codec decides what can be written)."""
    given = normalise_target(project.get("target") or {})
    code = given.get("code") or project.get("language") or ""
    prof = profile(code) or {}
    script = given.get("script") or prof.get("script") or ""
    kind = given.get("kind") or prof.get("kind") or ("script" if script and script != "Latn"
                                                     else "builtin")
    if kind == "japanese":
        kind = "script"
    render = dict(RENDER.get(script, _DEFAULT_RENDER))
    t = {"code": code, "kind": kind, "script": script,
         "language": given.get("language") or (code if code and code != "other" else ""),
         "rtl": given.get("rtl", prof.get("rtl", script in RTL_SCRIPTS)),
         "font": given.get("font", ""), "face": given.get("face", 0),
         "px": given.get("px", render["px"]), "baseline": given.get("baseline", render["baseline"]),
         "xscale": given.get("xscale", render["xscale"]),
         "align": given.get("align", "left"), "wrap": given.get("wrap"),
         "tight": given.get("tight", script in TIGHT_SCRIPTS),
         "name": prof.get("name") or code or "?"}
    if script == "Latn" and "px" not in given and "baseline" not in given:
        t["fit"] = "latin"                           # sized to the disc's own Latin letters (latin_fit)
    if given.get("unlock"):
        t["unlock"] = given["unlock"]                # pinned (scan_fitting); otherwise as needed
    t["battle_font"] = given.get("battle_font", t["font"])
    t["battle_face"] = given.get("battle_face", t["face"] if "battle_font" not in given else 0)
    for k, v in BATTLE_RENDER.items():
        t[k] = given.get(k, v)
    return t


# ---------------------------------------------------------------------------
# what the retail fonts draw
# ---------------------------------------------------------------------------

def native_predicate(kind: str, font: str = tc.FIELD, face: str = tc.FONT1) -> Callable[[str], bool]:
    """ch -> bool: does the build leave ch to the retail font? The same
    for every kind: what the USA font draws as typed (txcodec.US_NATIVE),
    which is also what lang-scan leaves alone."""
    return tc.draws_natively


def left_alone(ch: str) -> bool:
    """Characters ``lang-scan`` never draws: it takes kana, Chinese characters,
    full-width forms and box drawing for the disc's own Japanese and passes
    them through (``langpack._is_native``; the selftest compares the two), and
    the USA font has no glyph for them."""
    o = ord(ch)
    return 0x3000 <= o <= 0x30FF or 0x3400 <= o <= 0x9FFF or 0xFF00 <= o <= 0xFFEF or 0x2500 <= o <= 0x25FF


HAN_SCRIPTS = ("Hani", "Hans", "Hant", "Jpan", "Hira", "Kana", "Hrkt", "Bopo")


def draws_han(target) -> bool:
    """Is this a Chinese or Japanese target? Its Chinese characters, kana and
    full-width forms are then new glyphs drawn from the project's font
    (``lang-scan --han``), within the font's free cells, instead of being
    left alone as the disc's own Japanese."""
    return isinstance(target, dict) and (target.get("script") or "") in HAN_SCRIPTS


def coverage(texts, target, font: str = tc.FIELD, face: str = tc.FONT1,
             ttf: Optional[str] = None, ttf_face: int = 0) -> dict:
    """Which characters of ``texts`` (a string or an iterable of strings) the
    retail font draws, and which a build must draw from a TrueType font.

    ``target`` is a profile, a resolved target or just a kind string.
    -> {"native": str, "glyph": str, "folded": str, "impossible": str,
        "missing_in_font": str|None, "counts": {ch: n}}
    native     drawn by the retail font as is
    glyph      need a new glyph (kinds other than builtin; field and battle font)
    folded     builtin battle/tag text: written as the nearest ASCII (warning)
    impossible no build can draw them here (builtin kind; the tag font;
               raw control characters)
    missing_in_font   glyph characters ``ttf`` has no glyph for (None
               without a ttf); needs fonttools
    Protected tokens (⟦XX⟧, $codes;) are not counted."""
    kind = target if isinstance(target, str) else (target or {}).get("kind", "builtin")
    if kind == "japanese":
        kind = "script"
    if isinstance(texts, str):
        texts = [texts]
    native = native_predicate(kind, font, face)
    han = draws_han(target)
    counts: Counter = Counter()
    for t in texts:
        t = unicodedata.normalize("NFC", tc._TOKRUN_RE.sub("", tc._TAG_RE.sub("", t or "")))
        counts.update(c for c in t if c != "\n")
    out = {"native": [], "glyph": [], "folded": [], "impossible": []}
    for ch in sorted(counts):
        if native(ch):
            out["native"].append(ch)
        elif ord(ch) < 0x20 or 0x7F <= ord(ch) < 0xA0 or tc.glyph_code(ch) is not None:
            out["impossible"].append(ch)
        elif kind == "builtin":
            out["impossible"].append(ch)
        elif unicodedata.category(ch) in ("Zl", "Zp", "Cc", "Co", "Cs", "Cn") or (left_alone(ch) and not han):
            out["impossible"].append(ch)
        elif unicodedata.category(ch) == "Cf" and ch not in "\u200c\u200d":
            out["impossible"].append(ch)
        else:
            out["glyph"].append(ch)
    res = {k: "".join(v) for k, v in out.items()}
    res["counts"] = dict(counts)
    res["missing_in_font"] = None
    if ttf and res["glyph"]:
        cmap = font_cmap(ttf, ttf_face)
        if cmap is not None:
            res["missing_in_font"] = "".join(
                c for c in res["glyph"] if ord(c) not in cmap
                and unicodedata.category(c) not in ("Mn", "Me"))
    return res


# ---------------------------------------------------------------------------
# fonts on this machine
# ---------------------------------------------------------------------------

def shaping_available() -> Tuple[bool, str]:
    """(True, versions) when fonttools and uharfbuzz import, else (False, how to fix)."""
    try:
        import fontTools
        import uharfbuzz
    except ImportError as e:
        return False, (f"the kit's font packages are missing ({e.name}): new scripts are drawn "
                       f"from TrueType fonts with fonttools and uharfbuzz, which the kit "
                       f"requires (requirements.txt). The launcher installs them; or run "
                       f"python3 -m pip install --user -r requirements.txt")
    return True, f"fonttools {fontTools.version}, uharfbuzz {uharfbuzz.__version__}"


def font_dirs() -> List[Path]:
    """System and user font folders of this platform (existing ones)."""
    home = Path.home()
    if sys.platform == "darwin":
        c = [Path("/System/Library/Fonts"), Path("/System/Library/Fonts/Supplemental"),
             Path("/Library/Fonts"), home / "Library/Fonts"]
    elif sys.platform == "win32":
        win = Path(os.environ.get("WINDIR", r"C:\Windows"))
        c = [win / "Fonts"]
        if os.environ.get("LOCALAPPDATA"):
            c.append(Path(os.environ["LOCALAPPDATA"]) / "Microsoft/Windows/Fonts")
    else:
        c = [Path("/usr/share/fonts"), Path("/usr/local/share/fonts"),
             home / ".fonts", home / ".local/share/fonts"]
    return [d for d in c if d.is_dir()]


_FONT_EXT = (".ttf", ".otf", ".ttc", ".otc")
# fonts whose cmap claims everything but whose glyphs are placeholders
_FONT_SKIP = re.compile(r"lastresort|braille|emoji", re.I)


def _quiet_fonttools() -> None:
    import logging
    logging.getLogger("fontTools").setLevel(logging.ERROR)


def _open_faces(path: str):
    from fontTools.ttLib import TTCollection, TTFont
    _quiet_fonttools()
    if path.lower().endswith((".ttc", ".otc")):
        return list(TTCollection(path, lazy=True).fonts)
    return [TTFont(path, lazy=True)]


def font_cmap(path: str, face: int = 0) -> Optional[Set[int]]:
    """Code points ``path`` (face ``face``) maps, or None without fonttools."""
    try:
        faces = _open_faces(str(path))
    except ImportError:
        return None
    except Exception as e:
        raise TargetError(f"cannot read the font {path}: {e}") from None
    if face >= len(faces):
        raise TargetError(f"{path} has {len(faces)} face(s); face {face} does not exist")
    return set((faces[face].getBestCmap() or {}).keys())


def _name(ft, nid: int) -> str:
    try:
        n = ft["name"].getDebugName(nid)
        return n or ""
    except Exception:
        return ""


_FONT_INDEX: Optional[List[dict]] = None


def _font_index() -> List[dict]:
    """Every outline font face installed here, with the scripts it covers
    (cached by ``txcache`` as fonts-v1.json, by path, size and mtime)."""
    global _FONT_INDEX
    if _FONT_INDEX is not None:
        return _FONT_INDEX
    import txcache
    cache_path = txcache.plain_path("fonts-v1.json")
    try:
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    files = []
    for d in font_dirs():
        for root, _dirs, names in os.walk(d):
            for n in sorted(names):
                if n.lower().endswith(_FONT_EXT) and not _FONT_SKIP.search(n):
                    files.append(os.path.join(root, n))
    out: List[dict] = []
    fresh = {}
    for p in sorted(set(files)):
        try:
            st = os.stat(p)
        except OSError:
            continue
        stamp = f"{st.st_size}:{int(st.st_mtime)}"
        hit = cache.get(p)
        if hit and hit.get("stamp") == stamp:
            faces = hit["faces"]
        else:
            faces = []
            try:
                for i, ft in enumerate(_open_faces(p)):
                    if not any(t in ft for t in ("glyf", "CFF ", "CFF2")):
                        continue
                    cmap = ft.getBestCmap() or {}
                    scripts = [s for s, probe in _PROBE.items()
                               if all(ord(c) in cmap for c in probe)]
                    faces.append({"face": i, "family": _name(ft, 1), "style": _name(ft, 2),
                                  "scripts": scripts})
            except ImportError:
                return []
            except Exception:
                faces = []
        fresh[p] = {"stamp": stamp, "faces": faces}
        for f in faces:
            out.append({"path": p, **f, "noto": "noto" in (f["family"] + p).lower()})
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        if fresh != cache:
            cache_path.write_text(json.dumps(fresh, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    _FONT_INDEX = out
    return out


def system_fonts(script: Optional[str] = None, chars: Optional[str] = None) -> List[dict]:
    """Installed outline fonts: [{path, face, family, style, noto, scripts}],
    Noto first, then by family. ``script`` keeps faces covering that script's
    probe letters (``_PROBE``); ``chars`` keeps faces that map every one of
    those characters (opens the candidate fonts again). Empty without
    fonttools."""
    fonts = _font_index()
    if script:
        fonts = [f for f in fonts if script in f["scripts"]]
    if chars:
        need = {ord(c) for c in chars if unicodedata.category(c) not in ("Mn", "Me")}
        keep = []
        for f in fonts:
            try:
                cmap = font_cmap(f["path"], f["face"])
            except TargetError:
                continue
            if cmap is not None and need <= cmap:
                keep.append(f)
        fonts = keep
    # system-internal faces (".SF ...") and calligraphic Nastaliq are poor
    # first choices for 20 px cells: list them last
    return sorted(fonts, key=lambda f: (f["family"].startswith(".") or "nastaliq" in f["family"].lower(),
                                        not f["noto"], f["style"].lower() not in ("regular", "w3"),
                                        f["family"].lower(), f["style"].lower(),
                                        f["path"], f["face"]))


def suggest_fonts(target: dict, chars: Optional[str] = None) -> dict:
    """{"noto": [family names to download], "installed": system_fonts(...)[:12]}."""
    script = target.get("script") or ""
    return {"noto": list(NOTO.get(script, ["Noto Sans"])),
            "installed": system_fonts(script or None, chars)[:12]}


# ---------------------------------------------------------------------------
# the font for a few missing letters, when the project names none
# ---------------------------------------------------------------------------
# French on the USA discs lacks three letters (œ Œ Ÿ), German its „ “ quotes,
# Polish nine letters, and so on: a Latin-script language whose other letters
# the disc already draws (kind script-hybrid). A translator should not have to
# know that a font file is involved, so a build that finds no font in the
# project takes one itself:
#
#   1. the kit's own DejaVu Sans 2.37 (fonts/, shipped with its licence: the
#      Bitstream Vera licence, DejaVu's changes are public domain), when it has
#      every needed letter: the same glyphs on every machine, so two people
#      building one project get the same disc;
#   2. else the best installed face that has every one of them (plain, common
#      sans families first; the order below is fixed, the check is exact).
#
# A font the project names always wins, and a named file that is missing is an
# error, never quietly replaced. Languages of another script (Russian, Arabic,
# Hindi...) are not given a font this way: every letter comes from the font
# there, so which one is the translator's choice (Language setup).
#
# A Japan disc as the base takes no new letter at all (lang-scan is written for
# the USA build: ``new_letters_possible``), so nothing here applies to it.
BUNDLED_FONT = ROOT / "fonts" / "DejaVuSans.ttf"
BUNDLED_LABEL = "DejaVu Sans (comes with the kit)"
_AUTO_CLEAR = ("noto sans", "helvetica neue", "helvetica", "arial", "pt sans", "segoe ui", "dejavu sans",
               "liberation sans", "open sans", "lucida grande", "verdana", "tahoma", "geneva")
_AUTO_ODD = ("mono", "typewriter", "courier", "black", "narrow", "condensed", "comic", "chalk", "marker",
             "papyrus", "script", "brush", "stencil", "impact", "trattatello", "herculanum", "zapfino",
             "unicode ms", "symbol", "dings", "webdings", "bodoni", "didot", "rounded")
_AUTO: Dict[str, Optional[dict]] = {}
_BUNDLED_CMAP: List[Optional[Set[int]]] = []


def _need(chars: str) -> str:
    return "".join(sorted({c for c in unicodedata.normalize("NFC", chars or "")
                           if not c.isspace() and unicodedata.category(c) not in ("Mn", "Me")}))


def bundled_cmap() -> Optional[Set[int]]:
    """Code points of the kit's own font (None when the file or fonttools is missing)."""
    if not _BUNDLED_CMAP:
        try:
            _BUNDLED_CMAP.append(font_cmap(str(BUNDLED_FONT)) if BUNDLED_FONT.is_file() else None)
        except TargetError:
            _BUNDLED_CMAP.append(None)
    return _BUNDLED_CMAP[0]


def new_letters_possible() -> bool:
    """Can a build on the open disc draw new letters into its font? Only on the
    USA discs: the kit's glyph allocation is written for their program
    (``langpack.cmd_scan`` refuses any other build)."""
    return tc.active_build() == "us"


def auto_font(chars: str, installed: bool = True) -> Optional[dict]:
    """The font for ``chars`` when the project names none (rule above).
    -> {"path", "face", "label", "source": "bundled" | "installed"} or None
    when no font here has every one of them. ``installed`` off: the bundled
    font or nothing (the language list uses it: no scan of every font)."""
    need = _need(chars)
    if not need:
        return None
    key = need + ("|i" if installed else "")
    if key in _AUTO:
        return _AUTO[key]
    out = None
    cm = bundled_cmap()
    if cm is not None and all(ord(c) in cm for c in need):
        out = {"path": str(BUNDLED_FONT), "face": 0, "label": BUNDLED_LABEL, "source": "bundled"}
    elif installed:
        def rank(f):
            low = (f["family"] or "").lower()
            clear = next((i for i, c in enumerate(_AUTO_CLEAR) if low.startswith(c)), len(_AUTO_CLEAR))
            return (low.startswith(".") or not low, any(w in low for w in _AUTO_ODD),
                    (f.get("style") or "").lower() not in ("regular", "w3", "book", "roman", ""),
                    clear, low, f["path"], f["face"])
        for f in sorted(_font_index(), key=rank):
            try:
                fc = font_cmap(f["path"], f["face"])
            except TargetError:
                continue
            if fc is not None and all(ord(c) in fc for c in need):
                st = f.get("style") or ""
                out = {"path": f["path"], "face": int(f["face"]), "source": "installed",
                       "label": (f["family"] or Path(f["path"]).stem) + ("" if st.lower() in ("regular", "") else " " + st)}
                break
    _AUTO[key] = out
    return out


def _lacking_of(target: dict) -> str:
    """The letters the open disc lacks for the target's language (its profile's)."""
    prof = profile(target.get("code") or "") or {}
    return (prof.get("lacking") or "") if prof.get("kind") == "script-hybrid" else ""


def with_font(target: dict, chars: str) -> dict:
    """``target``, with a font for ``chars`` (and the other letters its language
    lacks) when it needs one and names none: a copy with ``font`` / ``face`` set
    and ``font_auto`` = the label and source of the font taken. Unchanged for a
    builtin target, a target that names a font, a language of another script,
    or a disc that takes no new letters. Raises TargetError when a hybrid
    target's letters are in no font here."""
    if (target.get("kind") != "script-hybrid") or target.get("font") or not _need(chars) \
            or not new_letters_possible():
        return target
    ok, msg = shaping_available()
    if not ok:
        raise TargetError(msg)
    if not BUNDLED_FONT.is_file():       # a file the kit needs: never replaced by whatever is installed
        raise TargetError(f"the kit's own font is missing ({BUNDLED_FONT}), so the kit is incomplete: get the "
                          f"kit again, or choose a font file for {target.get('name') or target.get('code')} "
                          f"(Language setup)")
    f = auto_font(chars + _lacking_of(target))
    if f is None:
        raise TargetError(f"{target.get('name') or target.get('code')}: no font on this machine has "
                          f"{' '.join(_need(chars)[:12])}; choose a font file (Language setup, or \"font\" in "
                          f"the project's target)")
    out = dict(target)
    out["font"], out["face"] = f["path"], f["face"]
    out["font_auto"] = {"label": f["label"], "source": f["source"], "letters": _need(chars)}
    return out


def readiness(profile_: Optional[dict]) -> dict:
    """What a language needs on the open disc, in the words of the language
    list: {"ready": "ready" | "auto" | "font" | "none", "font_auto": label or None}.
    ``auto`` = a few letters the disc lacks, added from the kit's font by the
    build with nothing to choose; ``font`` = the translator chooses a font;
    ``none`` = it needs new letters and this disc (a Japan disc) takes none."""
    p = profile_ or {}
    kind = p.get("kind", "builtin")
    if kind == "builtin":
        return {"ready": "ready", "font_auto": None}
    if not new_letters_possible():
        return {"ready": "none", "font_auto": None}
    if kind == "script-hybrid" and p.get("lacking"):
        f = auto_font(p["lacking"], installed=False)
        if f is not None and shaping_available()[0]:
            return {"ready": "auto", "font_auto": f["label"]}
    return {"ready": "font", "font_auto": None}


# ---------------------------------------------------------------------------
# the glyph plan: lang-scan and lang-encode, driven for a project
# ---------------------------------------------------------------------------

FONT_NAMES = {tc.FONT0: "font0.us", tc.FONT1: "font1.us"}
_TREE_KIND = {"txt": "txfam_txt", "exe": "txfam_exe"}


def _face_of(row: dict) -> str:
    f = row.get("face") or row.get("measure")
    return f if f in (tc.FONT0, tc.FONT1) else tc.FONT1


def needs_glyphs(target: dict, rows: Dict[str, dict], edits: Dict[str, str]) -> bool:
    """Does any translation need a glyph the retail fonts lack?"""
    kind = target.get("kind", "builtin")
    if kind == "builtin":
        return False
    for rid, text in edits.items():
        if rid in rows and coverage(text, target)["glyph"]:
            return True
    return False


class GlyphPlan:
    """What a new-letter build writes besides the strings.

    edits      {id: display text}: the project's text with new letters as
               ``⟦XX⟧`` escapes, right-to-left lines already in display
               order; rows that need no glyph unchanged
    fonts      {"font0.us": bytes, "font1.us": bytes}: the rebuilt font files
    report     counts for the log / summary
    """

    def __init__(self):
        self.edits: Dict[str, str] = {}
        self.fonts: Dict[str, bytes] = {}
        self.report: Dict[str, object] = {}
        self.unlock = "none"            # the executable unlock the letters were placed for (scan_fitting)
        self.glyphset = None            # Episode I's name; unused here
        self.stat_xtx = None
        self.ovl_raw: Dict[tuple, bytes] = {}


def _ns(adder, argv: List[str]):
    """An argparse namespace built by one of langpack's own ``add_*_args``, so
    this module follows whatever options the kit's commands have."""
    p = argparse.ArgumentParser()
    adder(p)
    return p.parse_args([str(a) for a in argv])


_RESERVE: Dict[tuple, object] = {}


class _reserve_cache:
    """``glyphs.retail_reserve`` reads the whole disc's visible text (seconds)
    and depends on the image alone: keep its answer per image while the
    editor asks for one preview after another."""

    def __enter__(self):
        import glyphs
        self.mod, self.orig = glyphs, glyphs.retail_reserve

        def cached(iso_path, adr, candidates):
            p = Path(iso_path)
            key = (str(p.resolve()), p.stat().st_mtime_ns, tuple(sorted(candidates)))
            if key not in _RESERVE:
                _RESERVE[key] = self.orig(iso_path, adr, candidates)
            return dict(_RESERVE[key])
        glyphs.retail_reserve = cached
        return self

    def __exit__(self, *exc):
        self.mod.retail_reserve = self.orig
        return False


def _lang(cmd: str, ns) -> Tuple[int, str, str]:
    """Run one of langpack's commands quietly -> (exit code, stdout, stderr)."""
    import contextlib
    import io
    import langpack
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), _reserve_cache():
        code = langpack.run(cmd, ns)
    return code, out.getvalue(), err.getvalue()


def _refused(err: str, out: str) -> str:
    said = [ln for ln in err.splitlines() if ln.strip()]
    lines = [ln[len("refused: "):] for ln in said if ln.startswith("refused: ")]
    lines += [ln.strip() for ln in said if not ln.startswith(("refused: ", "note:", "warning:"))
              and not re.match(r"^\d+ problem", ln.strip())]
    lines += [ln.strip() for ln in out.splitlines() if ln.strip().startswith(("OVER ", "problem:"))]
    return "\n  ".join(lines[:40]) or "\n  ".join(said[:10]) or "the kit's language tool gave no reason"


def _check_font(path: str, face: int, chars: str, target: dict) -> None:
    if not path:
        raise TargetError(f"{target.get('name') or target.get('code')} needs letters the game's font does not "
                          f"have ({chars[:24]}): choose a font file to draw them from (step 2, Language setup)")
    if not Path(path).is_file():
        raise TargetError(f"the font file {path} does not exist")
    cmap = font_cmap(path, face)
    if cmap is not None:
        miss = "".join(c for c in chars if ord(c) not in cmap and unicodedata.category(c) not in ("Mn", "Me")
                       and not c.isspace())
        if miss:
            raise TargetError(f"the font {Path(path).name} has no letter for {' '.join(miss[:16])} "
                              f"({', '.join(tc.char_name(c) for c in miss[:3])}); choose a font that covers them")


def _langpack_scripts() -> Set[str]:
    """The script tags lang-scan can claim letters for (langpack._SCRIPT_RANGES).
    A right-to-left script missing there is scanned without --script (the config
    then takes every letter the disc cannot draw) instead of having all its
    letters refused as "of no scanned script" (N'Ko was, until 2026-11-27)."""
    return {tag for _lo, _hi, tag in _langpack()._SCRIPT_RANGES}


def is_mono(target) -> bool:
    """Is this a full-width script (Chinese characters, kana, Hangul)? Its glyphs
    are drawn centred in a 19 px cell and advance 19 (lang-scan --mono), so a
    line looks the same whichever font cells its letters get: the editor's
    preview of one line and a build of the whole project agree."""
    return isinstance(target, dict) and (target.get("script") or "") in MONO_SCRIPTS


def _scan_args(retail: str, target: dict, trees: List[str], out: str,
               px: Optional[float] = None, baseline: Optional[int] = None, unlock: str = "none") -> List[str]:
    argv = ["--iso", retail]
    for t in trees:
        argv += ["--text", t]
    argv += ["--font", target["font"], "--face", int(target.get("face") or 0),
             "--px", float(px or target.get("px") or _DEFAULT_RENDER["px"]),
             "--baseline", int(baseline or target.get("baseline") or _DEFAULT_RENDER["baseline"]), "--out", out]
    script = target.get("script") or ""
    if target.get("rtl") and script and script in _langpack_scripts():
        # a right-to-left script is named, so its words are ordered as such
        argv += ["--script", script, "--rtl"]
    elif target.get("rtl"):
        argv += ["--rtl"]
    lang = target.get("language") or ""
    if lang and lang != "other":
        argv += ["--language", lang]
    if draws_han(target):
        argv += ["--han"]
    if target.get("tight"):
        argv += ["--tight"]
    if is_mono(target):
        argv += ["--mono"]
    if unlock != "none":
        argv += ["--unlock", unlock]
    return argv


_CUT = "do not fit the 20x24 cell"

# Latin letters added to the game's own Latin (French œ, Polish ł): the size and
# baseline that make them sit like the disc's letters, measured from the disc's font.
# From the Episode III kit, 2026-11-28 (there an added œ stood 3 px taller and 2 px
# higher than its neighbours; here the default 18 px made it about 2 px taller).
_LATIN_FIT: Dict[tuple, Optional[dict]] = {}


def _xheight_ratio(font_path: str, face: int = 0) -> Optional[float]:
    """x-height of a font as a part of its em (OS/2 sxHeight, else the top of its x)."""
    try:
        import logging
        from fontTools.pens.boundsPen import BoundsPen
        from fontTools.ttLib import TTFont
        logging.getLogger("fontTools").setLevel(logging.ERROR)     # (some system fonts have odd dates)
        ft = TTFont(str(font_path), fontNumber=int(face or 0), lazy=True)
        em = float(ft["head"].unitsPerEm)
        xh = float(getattr(ft["OS/2"], "sxHeight", 0) or 0) if "OS/2" in ft else 0.0
        if xh <= 0:
            gs, name = ft.getGlyphSet(), (ft.getBestCmap() or {}).get(ord("x"))
            if not name:
                return None
            pen = BoundsPen(gs)
            gs[name].draw(pen)
            xh = float(pen.bounds[3]) if pen.bounds else 0.0
        return xh / em if xh > 0 and em > 0 else None
    except Exception:                                    # noqa: BLE001 - a font fontTools cannot read: no fit
        return None


def latin_fit(retail: str, font_path: str, face: int = 0) -> Optional[dict]:
    """{"px", "baseline"} that make a Latin letter drawn from ``font_path`` sit like
    the disc's own Latin letters: the same x-height and the same baseline row as
    the game font's x (USA: rows 11-18, so DejaVu Sans at 15.5 px on baseline 19).
    None when the disc's font or the font file cannot be measured."""
    if not retail or not font_path:
        return None
    def stamp(p):
        try:
            st = os.stat(str(p))
            return (st.st_size, st.st_mtime_ns)
        except OSError:
            return None
    key = (str(retail), stamp(retail), str(font_path), stamp(font_path), int(face or 0))
    if key in _LATIN_FIT:
        return _LATIN_FIT[key]
    out = None
    try:
        import font as fontmod
        df = tc.load_fonts(retail)["font0"]
        g = df.adr.glyph(b"x\x00", 0, han=True)
        slot = df.adr.metric_slot(g.cell, True)
        img = df.font.cell(g.cell + fontmod.PROP_CELL_SHIFT if slot is not None else g.cell)
        rows = [y for y, row in enumerate(img) if any(row)]
        ratio = _xheight_ratio(font_path, face)
        if rows and ratio:
            xh = rows[-1] - rows[0] + 1
            px = round((xh + 0.5) / ratio * 4) / 4       # half a pixel over: the round letters overshoot
            if 4 <= xh <= 16 and 10.0 <= px <= 24.0 and rows[-1] + 1 <= 23:
                out = {"px": px, "baseline": rows[-1] + 1}
    except Exception:                                    # noqa: BLE001 - no fit: the target's own size
        out = None
    if out is not None:                 # (a failure may be a passing one: measured again next time)
        _LATIN_FIT[key] = out
    return out


# _scan_fit with ``remember``: the try (size, baseline) that last worked for a font
# setting, so the editor's next preview starts there instead of scanning again at
# each size the letters were already too big for (each scan takes about a second).
# Each entry also keeps the letters every text that needed that try had in common:
# one of them is the letter that is too big. A text without all of them starts at
# the target's own size again, as a build does, so its preview is not drawn smaller.
_FIT_START: Dict[tuple, Tuple[int, frozenset]] = {}


def _fit_letters(text: str) -> frozenset:
    return frozenset(c for c in text if not c.isspace() and ord(c) > 0x7e)


def _fit_start(key: tuple, letters: Optional[frozenset]) -> int:
    """The try a remembered preview starts at: 0 unless the text has every
    letter the remembered texts had in common."""
    got = _FIT_START.get(key)
    if not got or letters is None:
        return 0
    start, culprits = got
    return start if culprits <= letters else 0


def _fit_remember(key: tuple, i: int, letters: Optional[frozenset]) -> None:
    if letters is None:
        return
    got = _FIT_START.get(key)
    if i == 0:
        return                  # fits at the target size: says nothing about the letter that did not
    if got and got[0] == i and (got[1] & letters):
        _FIT_START[key] = (i, got[1] & letters)
    else:
        _FIT_START[key] = (i, letters)


def _scan_fit(retail: str, target: dict, trees: List[str], out: str,
              log: Callable[[str], None] = lambda m: None, remember: bool = False,
              text: Optional[str] = None, unlock: str = "none") -> Tuple[int, str, str]:
    """``lang-scan`` at the target's size; when it reports a glyph that would be
    cut off, again with the baseline up to three rows higher, then half a pixel
    smaller at a time (down to 4 px less). -> (exit code, stdout, stderr) of
    the scan that worked, or of the last one. ``remember`` (the preview, which
    passes its ``text``) starts at the try that last worked for this font
    setting when the text has the letters that needed it; a build always
    starts at the target's own size."""
    import shutil
    px0 = float(target.get("px") or _DEFAULT_RENDER["px"])
    b0 = int(target.get("baseline") or _DEFAULT_RENDER["baseline"])
    if target.get("fit") == "latin" and target.get("font"):
        fit = latin_fit(retail, target["font"], int(target.get("face") or 0))
        if fit:                                # a Latin target that names no size: the disc's own letters
            px0, b0 = float(fit["px"]), int(fit["baseline"])
    tries = [(px0, b0)] + [(px0, b0 - d) for d in (1, 2, 3)]
    tries += [(px0 - 0.5 * s, b0 - d) for s in range(1, 9) for d in (0, 1, 2, 3)]
    res = (1, "", "no scan ran")
    key = (str(retail), target.get("font"), int(target.get("face") or 0), px0, b0, bool(target.get("rtl")),
           target.get("script") or "", target.get("language") or "", bool(target.get("tight")))
    letters = _fit_letters(text) if (remember and text is not None) else None
    start = _fit_start(key, letters) if remember else 0
    for i, (px, base) in enumerate(tries):
        if i < start or px < 8 or base < 12:
            continue
        shutil.rmtree(out, ignore_errors=True)
        res = _lang("scan", _ns(_langpack().add_scan_args,
                                _scan_args(retail, target, trees, out, px, base, unlock)))
        if res[0] == 0:
            if remember:
                _fit_remember(key, i, letters)
            if (px, base) != (px0, b0):
                log(f"  note: drawn at {px:g} px on baseline row {base} (not {px0:g} on {b0}) so that no "
                    f"glyph is cut off by the 20x24 cell")
            return res
        if _CUT not in res[2]:
            break
    return res


# Room for large alphabets. The USA executable can draw 246 new letters (USA Disc 1:
# 122 lone bytes, 59 A4 pairs, 65 AD pairs); Korean, Chinese, Japanese, Ethiopic and
# the Indic scripts need more. Its font files still hold the Japanese kanji cells,
# and two patches of the executable make them reachable (font.UNLOCK_SITES):
#   kanji    the pair gate also passes the kanji rows: 1,024 more cells (1,274)
#   kanji2   the font's second texture block is uploaded and drawn too: 3,008 more (3,258)
# A build asks for them only when the letters do not fit, the smaller one first.
# Unlike Episode III's unlock (the Japanese gate: every Latin-1 byte becomes a
# lead and all English text is re-encoded), this gate keeps every retail rule, so
# untranslated text is not touched: no shown retail line reads differently.
UNLOCK_ORDER = ("kanji", "kanji2")
_OUT_OF_CELLS = "out of font cells"
_ROOM: Dict[tuple, Dict[str, int]] = {}


def room(retail: str) -> Dict[str, int]:
    """{"none": n, "kanji": n, "kanji2": n}: how many new letters a build of this
    disc can draw as the executable is and with each unlock (``glyphs.capacity``
    with the disc's retail reserve; USA Disc 1: 246 / 1,274 / 3,258). Reads the
    disc's visible text once per image (seconds)."""
    import font as fontmod
    import glyphs
    p = Path(retail)
    key = (str(p.resolve()), p.stat().st_mtime_ns)
    if key not in _ROOM:
        from iso9660 import IsoImage
        iso = IsoImage(str(retail))
        try:
            adr = fontmod.Addressing.from_iso(iso).unlocked("none")
        finally:
            iso.close()
        t_all = glyphs.Tiers(adr.unlocked("kanji2"))
        every = set(t_all.all_codes) - set(t_all.reserved)
        with _reserve_cache():
            used = glyphs.retail_reserve(str(retail), adr, every)
        _ROOM[key] = glyphs.capacity(adr, {c: "retail text" for c in used})
    return dict(_ROOM[key])


def large_alphabet_note(retail: str, target: dict, edits: Dict[str, str]) -> Optional[dict]:
    """What "Check project" can say about room before a build, without drawing a
    glyph: None when the project's new letters fit the executable as it is, else
    {"letters": n, "room": room(retail), "unlock": "kanji" | "kanji2" | None,
    "pinned": the project's own "unlock" or None, "message": text}. ``letters``
    counts different characters; a script that is shaped (Arabic forms, Indic
    conjuncts) needs more glyphs than that, so the build's own count decides."""
    if target.get("kind", "builtin") == "builtin":
        return None
    chars: Set[str] = set()
    for text in edits.values():
        chars.update(coverage(text, target)["glyph"])
    n = len(chars)
    try:
        have = room(retail)
    except Exception:                       # noqa: BLE001 - not a USA disc: no unlock to offer
        return None
    if n <= have["none"]:
        return None
    pinned = target.get("unlock")
    need = next((m for m in UNLOCK_ORDER if n <= have[m]), None)
    name = target.get("name") or target.get("code") or "this language"
    if pinned == "none":
        msg = (f"{name}: {n} different new letters, and the game's font has room for {have['none']}. The project "
               f"pins \"unlock\": \"none\", so the build will refuse; remove the pin to let the build open the "
               f"font's kanji rows ({have['kanji']} letters, or {have['kanji2']} with the second font block).")
    elif need is None:
        msg = (f"{name}: {n} different new letters. The game's font has room for {have['kanji2']} at most "
               f"({have['none']} as the game is, {have['kanji']} with the kanji rows opened, {have['kanji2']} "
               f"with the font's second block as well); the build will refuse until fewer letters are used.")
    else:
        msg = (f"{name}: {n} different new letters; the game's font has room for {have['none']} as it is. "
               f"The build will use the large-alphabet mode: it patches the game program so that the font's "
               + (f"kanji rows can be drawn ({have['kanji']} letters)." if need == "kanji" else
                  f"kanji rows and its second block can be drawn ({have['kanji2']} letters).")
               + " Untranslated English text is not changed.")
    return {"letters": n, "room": have, "unlock": need, "pinned": pinned, "message": msg}


def scan_fitting(retail: str, target: dict, trees: List[str], out: str,
                 log: Callable[[str], None] = lambda m: None) -> Tuple[int, str, str, str]:
    """``_scan_fit`` with the executable as it is; when the letters do not fit its
    free cells ("out of font cells"), again with the kanji rows opened (unlock
    "kanji"), then with the font's second block as well ("kanji2"). A project may
    pin ``"unlock"`` in its target: "none" refuses the unlock, "kanji" and
    "kanji2" start there (and "kanji" still goes on to "kanji2" when it must).
    -> (exit code, stdout, stderr, the unlock used)."""
    pinned = target.get("unlock")
    first = pinned if pinned in UNLOCKS else "none"
    res = _scan_fit(retail, target, trees, out, log, unlock=first)
    if res[0] == 0 or _OUT_OF_CELLS not in res[2] or pinned == "none":
        return res + (first,)
    for mode in UNLOCK_ORDER[UNLOCK_ORDER.index(first) + 1 if first in UNLOCK_ORDER else 0:]:
        log("  the new letters do not fit the game's free font cells: "
            + ("opening the font's kanji rows (the game program is patched so it can draw them; "
               "1,024 more cells, untranslated text is not changed)" if mode == "kanji" else
               "still too many: also uploading the font's second block (3,008 kanji cells in all)"))
        res = _scan_fit(retail, target, trees, out, log, unlock=mode)
        if res[0] == 0 or _OUT_OF_CELLS not in res[2]:
            return res + (mode,)
    return res + (UNLOCK_ORDER[-1],)


def _row_refs(msg: str, retail: str, trees: Dict[str, Tuple[str, dict]]) -> str:
    """A kit tool's message with ``FILE ### KEY ...:`` replaced by the row id."""
    import importlib

    def sub(m):
        for fam in trees:
            try:
                rid = importlib.import_module(_TREE_KIND[fam]).row_of(retail, m.group(1), m.group(2))
            except Exception:
                rid = None
            if rid:
                return rid + ":"
        return m.group(0)
    return re.sub(r"(?m)^\s*(\S+\.txt) ### ([^:\n]+):", sub, msg)


# The rows the field window draws (talk.msgDtl, talk.smsg): a left-aligned box,
# so right-to-left text is padded to its right edge. Every other surface
# (cutscene lines, subtitles, battle, menus) centres or places the line itself;
# padding one of those pushed a cutscene line off the screen in the running
# game (PCSX2, 2026-11-21: nothing drawn), so they are never padded.
FIELD_WINDOW_CATS = ("Dialogue \u2014 field", "Messages & tutorials")


# A menu row (.txd) that starts with ``$rxN;`` was placed by hand: the code moves the
# pen N px right of the box's own start (FUN_00196460 adds N to the x position; the
# $code table at 0x63EAA0 in SLUS_208.92). In MainMenu.txd those rows sit in the
# clear-data pop-ups, each English line centred by eye (0209 "No clear data found."
# at 116, 0211 at 126, 0212 at 60, 0213 at 100). A right-to-left build keeps that
# centre for its own line: N + (English width - translated width) / 2. Rows with no
# $rx are drawn from the box's start, whose width the text does not give, so they
# stay left-aligned (docs/ALPHABETS.md, limits).
_LEAD_RX = re.compile(r"^((?:\$(?!rx)[A-Za-z][^;$\n]{0,40};)*)\$rx(\d+);")


def _recentre_rx(src: str, enc: str, width: Callable[[str], Optional[int]]) -> str:
    """``enc`` (an encoded RTL menu row) with its leading ``$rxN;`` moved so the
    line keeps the centre of ``src`` (the retail line with the same ``$rxN;``).
    Unchanged when either has no leading $rx, the numbers differ (the translator
    placed it), either text has a line break, or ``width`` cannot measure one
    (returns None)."""
    ms, me = _LEAD_RX.match(src or ""), _LEAD_RX.match(enc or "")
    if not ms or not me or ms.group(2) != me.group(2) or "\\n" in src or "\\n" in enc \
            or "\n" in src or "\n" in enc:
        return enc
    rx = int(ms.group(2))
    ws, we = width(src[ms.end():]), width(enc[me.end():])
    if ws is None or we is None:
        return enc
    new = max(0, int(round(rx + (ws - we) / 2)))
    return f"{me.group(1)}$rx{new};{enc[me.end():]}"


def _encode_args(target: dict, tree: str, glyphset: str, out: str, pad: bool = True) -> List[str]:
    argv = ["--text", tree, "--glyphset", glyphset, "--out", out]
    if target.get("rtl"):
        wrap = target.get("wrap")
        wrap = RTL_WRAP if wrap is None else int(wrap)
        if wrap:
            argv += ["--width-kind", f"bank={wrap}"]
        if pad and target.get("align") == "right" and wrap:
            argv += ["--align", "right", "--space-px", FIELD_SPACE_PX]
    return argv


def plan_glyphs(retail: str, target: dict, rows: Dict[str, dict], edits: Dict[str, str],
                log: Callable[[str], None] = print, scratch: Optional[str] = None) -> GlyphPlan:
    """The whole new-letter part of a build (see the module docstring).

    ``target``: resolve_target(project); ``rows``: {id: catalog row} for at
    least every edited id; ``edits``: {id: logical text}. Raises TargetError
    (nothing is written to any image by this function)."""
    import importlib
    import shutil
    import tempfile
    ok, msg = shaping_available()
    if not ok:
        raise TargetError(msg)
    plan = GlyphPlan()
    plan.edits = dict(edits)
    kind = target["kind"]
    errors: List[str] = []
    chars: Set[str] = set()
    for rid in sorted(edits):
        if rid not in rows:
            continue
        cov = coverage(edits[rid], target)
        if cov["impossible"]:
            errors.append(f"{rid}: cannot draw {cov['impossible'][:20]!r} "
                          f"({', '.join(tc.char_name(c) for c in cov['impossible'][:3])})")
        chars.update(cov["glyph"])
    if errors:
        raise TargetError(f"{len(errors)} translation(s) cannot be drawn; nothing was written:\n  "
                          + "\n  ".join(errors[:100]))
    letters = "".join(sorted(chars))
    plan.report.update({"kind": kind, "chars": letters, "letters": len(letters)})
    if not letters:
        return plan
    target = with_font(target, letters)          # a few missing Latin letters and no font named: the kit's own
    if target.get("font_auto"):
        fa = target["font_auto"]
        plan.report["font_auto"] = fa["label"]
        log(f"no font is chosen in the project: the {len(_need(letters))} letter(s) the disc lacks "
            f"({' '.join(_need(letters)[:16])}) are drawn from {fa['label']}"
            + ("" if fa["source"] == "bundled" else f" ({target['font']}; installed on this machine, so "
               f"another machine may pick another: name a font in the project to pin it)"))
    _check_font(target.get("font", ""), int(target.get("face") or 0), letters, target)
    work = Path(scratch or tempfile.mkdtemp(prefix="xs2-txglyph-"))
    try:
        per: Dict[str, Dict[str, str]] = {}
        split = bool(target.get("rtl")) and target.get("align") == "right"
        for rid, text in edits.items():
            fam = rid.split(":", 1)[0]
            if fam in _TREE_KIND and rid in rows:
                per.setdefault(fam, {})[rid] = unicodedata.normalize("NFC", text)
        trees: Dict[str, Tuple[str, dict]] = {}
        for fam, sub in per.items():
            mod = importlib.import_module(_TREE_KIND[fam])
            folder = work / f"tree-{fam}"
            shutil.rmtree(folder, ignore_errors=True)
            try:
                where = mod.write_tree(retail, sub, str(folder))
            except tc.TxBuildError as e:
                raise TargetError(str(e)) from None
            if where:
                trees[fam] = (str(folder), where)
        if not trees:
            return plan
        fonts = work / "fonts"
        shutil.rmtree(fonts, ignore_errors=True)
        code, out, err, plan.unlock = scan_fitting(retail, target, [t for t, _ in trees.values()], str(fonts), log)
        if code:
            raise TargetError("the new letters could not be placed in the game's font:\n  "
                              + _row_refs(_refused(err, out), retail, trees))
        plan.report["unlock"] = plan.unlock
        for ln in out.splitlines():
            s = ln.strip()
            if s.startswith(("scanned ", "tier ", "tight:", "unlock ", "warning:", "note:")):
                log("  " + s)
            m = re.match(r"scanned .*?(\d+) distinct glyphs.*?(\d+) new", s)
            if m:
                plan.report["glyphs"] = int(m.group(2))
        for fam, (folder, where) in trees.items():
            mod = importlib.import_module(_TREE_KIND[fam])
            # a right-aligned project is encoded twice: padded for the field window's
            # rows, unpadded for every other row (see FIELD_WINDOW_CATS)
            centred = {rid for rid in where if split and rows[rid].get("cat") not in FIELD_WINDOW_CATS}
            for pad, rids in ((True, set(where) - centred), (False, centred)):
                if not rids:
                    continue
                enc = work / f"enc-{fam}{'' if pad else '-c'}"
                shutil.rmtree(enc, ignore_errors=True)
                code, out, err = _lang("encode", _ns(_langpack().add_encode_args,
                                                     _encode_args(target, folder, str(fonts / "glyphset.json"),
                                                                  str(enc), pad=pad)))
                if code:
                    raise TargetError("the translation could not be written with the new letters:\n  "
                                      + _row_refs(_refused(err, out), retail, trees))
                for ln in out.splitlines():
                    if ln.strip().startswith(("warning:", "note:")):
                        log("  " + ln.strip())
                # a file lang-encode had nothing to change in is not copied: its rows keep their text
                have = {rid: w for rid, w in where.items() if rid in rids and (enc / w[0]).exists()}
                plan.edits.update(mod.read_tree(retail, str(enc), have))
        for name in FONT_NAMES.values():
            plan.fonts[name] = (fonts / name).read_bytes()
        if target.get("rtl"):
            plan.report["recentred"] = _recentre_rows(plan, rows, str(fonts / "glyphset.json"), log)
        plan.report["rows"] = sum(len(w) for _, w in trees.values())
    finally:
        if scratch is None:
            shutil.rmtree(work, ignore_errors=True)
    return plan


def _recentre_rows(plan: GlyphPlan, rows: Dict[str, dict], glyphset: str,
                   log: Callable[[str], None] = print) -> int:
    """Re-centre the RTL menu rows that start with ``$rxN;`` (``_recentre_rx``),
    measured with the rebuilt font1.us. -> how many rows moved."""
    import font as fontmod
    from glyphs import GlyphSet
    todo = [rid for rid in plan.edits if ".txd:" in rid and rid in rows and _LEAD_RX.match(rows[rid].get("src") or "")]
    if not todo:
        return 0
    adr = GlyphSet.load(glyphset).addressing()
    metrics = fontmod.Font.from_bytes(plan.fonts[FONT_NAMES[tc.FONT1]]).metrics

    def width(text: str) -> Optional[int]:
        try:
            data, _ = tc.from_display(text)
            return adr.measurer(metrics, han=True, prop=True, xx1=FIELD_SPACE_PX - 1).width(data)
        except (tc.TxEncodeError, fontmod.FontError):
            return None             # not measurable (a stray '$'): the row keeps its $rx
    moved = 0
    for rid in todo:
        new = _recentre_rx(rows[rid]["src"], plan.edits[rid], width)
        if new != plan.edits[rid]:
            plan.edits[rid] = new
            moved += 1
    if moved:
        log(f"  note: {moved} right-to-left menu row(s) that start with $rx re-centred on the English line")
    return moved


def _langpack():
    import langpack
    return langpack


# ---------------------------------------------------------------------------
# preview (editor)
# ---------------------------------------------------------------------------

_PREVIEW_LOCK = __import__("threading").Lock()


def preview(retail: str, target: dict, text: str, font: str = tc.FIELD, face: str = tc.FONT1,
            ctl: str = "us", scale: int = 2) -> Tuple[List[bytes], str]:
    """PNG(s) of ``text`` as the game would draw it after a build (one PNG per
    line), and the encoded display text. Glyphs are placed for this text
    alone, so the picture is right but the codes are not the ones a full
    build assigns."""
    import shutil
    import tempfile
    fonts = tc.load_fonts(retail)
    text = unicodedata.normalize("NFC", text or "")
    if target.get("kind", "builtin") == "builtin" or not coverage(text, target)["glyph"]:
        try:
            data, _ = tc.from_display(text, font, ctl, face)
        except tc.TxEncodeError as e:
            raise TargetError(str(e)) from None
        brk = b"\n" if ctl == "exe" else b"\\n"
        return [fonts[face].render(line, scale) for line in data.split(brk)], text
    ok, msg = shaping_available()
    if not ok:
        raise TargetError(msg)
    target = with_font(target, coverage(text, target)["glyph"])     # as plan_glyphs: the font a build would take
    _check_font(target.get("font", ""), int(target.get("face") or 0), coverage(text, target)["glyph"], target)
    kind = "exe" if ctl == "exe" else "bank"
    body = tc.tree_text(text, "exe" if ctl == "exe" else "us")
    work = Path(tempfile.mkdtemp(prefix="xs2-txpreview-"))
    try:
        tree = work / "tree" / "chain0" / "cf" / "en"
        tree.mkdir(parents=True)
        if kind == "bank":
            (tree / "preview.sbl.txt").write_text("# preview\n### 0000\n" + body + "\n", encoding="utf-8")
        else:
            (work / "tree" / "BOOT.exe.txt").write_text(
                "# exetext 1 file=preview role=boot\n### @0x00000000 max 4096 bytes\n" + body + "\n",
                encoding="utf-8")
        fdir = work / "fonts"
        with _PREVIEW_LOCK:
            code, out, err = _scan_fit(retail, target, [str(work / "tree")], str(fdir), remember=True,
                                       text=text)
            if code:
                raise TargetError(_refused(err, out))
            argv = ["--glyphset", str(fdir / "glyphset.json"), "--text", body, "--out", str(work / "line.png"),
                    "--scale", scale, "--face", face if face in FONT_NAMES else tc.FONT1, "--kind", kind]
            if target.get("rtl") and target.get("wrap"):
                argv += ["--width", int(target["wrap"])]
                if target.get("align") == "right":
                    argv += ["--align", "right", "--space-px", FIELD_SPACE_PX]
            code, out, err = _lang("preview", _ns(_langpack().add_preview_args, argv))
        if code:
            raise TargetError(_refused(err, out))
        encoded = out.splitlines()[0] if out.strip() else ""
        files = sorted(work.glob("line*.png"), key=lambda p: (len(p.name), p.name))
        return [p.read_bytes() for p in files], tc.display_text(encoded, "exe" if ctl == "exe" else "us")
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------------------
# selftest / CLI
# ---------------------------------------------------------------------------

def _find_font(*names: str) -> Optional[str]:
    for n in names:
        for d in font_dirs():
            p = d / n
            if p.is_file():
                return str(p)
    return None


SELFTEST_CASES = [
    # code, text, font file names to look for
    ("fr", "Cœur naïf, œuvre d'été", ("Arial.ttf", "DejaVuSans.ttf", "arial.ttf")),
    ("pl", "Zażółć gęślą jaźń", ("Arial.ttf", "DejaVuSans.ttf", "arial.ttf")),
    ("ru", "Съешь же ещё булок", ("Arial.ttf", "DejaVuSans.ttf", "arial.ttf")),
    ("chr", "ᏣᎳᎩ ᎦᏬᏂᎯᏍᏗ", ("PlantagenetCherokee.ttf", "Galvji.ttc", "gadugi.ttf")),
    ("ar", "مرحبا بالعالم", ("GeezaPro.ttc", "Arial.ttf", "DejaVuSans.ttf", "arial.ttf")),
    ("hi", "नमस्ते दुनिया", ("Kohinoor.ttc", "DevanagariMT.ttc", "ITFDevanagari.ttc", "Nirmala.ttf")),
    ("nqo", "ߒߞߏ ߞߊ߲ ߓߍ߯ ߘߌ߫", ("NotoSansNKo-Regular.ttf", "ebrima.ttf")),
]


def selftest(iso: Optional[str], out: Optional[str] = None) -> int:
    ok = True

    def chk(cond, what):
        nonlocal ok
        print(("ok   " if cond else "FAIL ") + what)
        ok = ok and bool(cond)

    # the remembered fit start: only a text with the letters that needed it starts smaller
    kk = ("selftest-fit",)
    _fit_remember(kk, 5, _fit_letters("абвг ж"))
    _fit_remember(kk, 5, _fit_letters("жзи"))
    chk(_FIT_START[kk] == (5, frozenset("ж")) and _fit_start(kk, _fit_letters("ёж!")) == 5
        and _fit_start(kk, _fit_letters("абв")) == 0 and _fit_start(kk, None) == 0,
        "a remembered fit size is used only for a text with the letter that needed it")
    _FIT_START.pop(kk, None)
    kinds = Counter(t["kind"] for t in TARGETS)
    chk(len(TARGETS) > 300 and set(kinds) <= {"builtin", "script-hybrid", "script"},
        f"{len(TARGETS)} languages: " + ", ".join(f"{k} {n}" for k, n in kinds.items()))
    want = {"es": "builtin", "it": "builtin", "pt": "builtin", "sv": "builtin", "nl": "builtin",
            "fr": "script-hybrid", "pl": "script-hybrid", "tr": "script-hybrid", "ru": "script", "ar": "script",
            "ja": "script", "ko": "script", "el": "script"}
    got = {c: profile(c)["kind"] for c in want}
    chk(got == want, f"kinds against the USA font: {got}")
    chk(profile("fr")["lacking"] and set(profile("fr")["lacking"]) <= set("œŒŸ"),
        f"French lacks only {profile('fr')['lacking']!r}")
    chk(profile("de")["lacking"] == "\u201e\u201c", "German has every letter; only its \u201e \u201c quotes "
                                                      "would be drawn from a font (\u00bb \u00ab are in the font)")
    chk(profile("ar")["rtl"] and not profile("ru")["rtl"], "Arabic is right-to-left, Russian is not")
    # the kit's own font for a few missing letters (auto_font / with_font / readiness)
    chk(BUNDLED_FONT.is_file() and (BUNDLED_FONT.parent / "DejaVuSans-LICENSE.txt").is_file(),
        f"the kit's own font and its licence are in {BUNDLED_FONT.parent} (the kit needs them: a build of French, "
        f"German or Polish takes its missing letters from this font)")
    f = auto_font("œŒŸ", installed=False)
    rd = {c: readiness(profile(c))["ready"] for c in ("fr", "de", "pl", "ru", "es")}
    chk(f is not None and f["source"] == "bundled" and readiness(profile("fr")) == {"ready": "auto", "font_auto": BUNDLED_LABEL}
        and rd == {"fr": "auto", "de": "auto", "pl": "auto", "ru": "font", "es": "ready"},
        f"a language that lacks a few letters is ready: the kit's own font has them ({rd})")
    t = resolve_target({"language": "fr"})
    t2 = with_font(t, "œ")
    chk(t["kind"] == "script-hybrid" and not t["font"] and t2.get("font") == str(BUNDLED_FONT)
        and (t2.get("font_auto") or {}).get("source") == "bundled" and with_font(t, "") is t
        and "font_auto" not in with_font(dict(t, font="/my/own.ttf"), "œ")
        and with_font(resolve_target({"language": "ru"}), "я").get("font", "") == "",
        "a French project that names no font gets the kit's; a font the project names wins; a language of "
        "another script is not given one")
    saved_cm = list(_BUNDLED_CMAP)             # a letter the kit's font lacks (here: a font with ASCII only)
    _AUTO.clear()
    _BUNDLED_CMAP[:] = [set(range(0x20, 0x7F))]
    try:
        f2, f3 = auto_font("œ"), auto_font("œ", installed=False)
    finally:
        _BUNDLED_CMAP[:] = saved_cm
        _AUTO.clear()
    chk(f3 is None and (f2 is None or (f2["source"] == "installed" and f2["path"] != str(BUNDLED_FONT))),
        f"a letter the kit's font lacks comes from the best installed font that has it "
        f"({f2['label'] if f2 else 'none installed here'}), and the language list does not promise it")
    with tc.use_build("jp"):
        rj = {c: readiness(profile(c))["ready"] for c in ("fr", "es", "ru", "ja", "ar")}
        chk(rj == {"fr": "none", "es": "none", "ru": "ready", "ja": "ready", "ar": "none"}
            and with_font(resolve_target({"language": "fr"}), "é").get("font", "") == "",
            f"on a Japan disc a language that needs new letters is told so, and is given no font ({rj})")
    t = resolve_target({"language": "ja", "target": {"code": "ja", "kind": "japanese"}})
    chk(t["kind"] == "script", "a project that says kind 'japanese' (Episode I) is built as 'script' here")
    cov = coverage("Cœur naïf $zoom13;⟦19⟧ %d", "script-hybrid")
    chk(cov["glyph"] == "œ" and "ï" in cov["native"] and "$" not in cov["native"],
        f"coverage: œ needs a glyph, ï is native, codes are not counted ({cov['glyph']!r})")
    chk(coverage("Cœur", "builtin")["impossible"] == "œ", "a builtin language cannot write œ")
    try:
        normalise_target({"px": 99})
        chk(False, "px 99 is refused")
    except TargetError:
        chk(True, "px 99 is refused")
    known = _langpack_scripts()
    named = sorted(sc for sc in RTL_SCRIPTS if sc in known)
    unnamed = sorted(sc for sc in RTL_SCRIPTS if sc not in known)
    stray = {sc: [c for c in _core(sc) if _langpack().script_of(c) != sc][:3] for sc in named}
    chk("Nkoo" in named and not any(stray.values()),
        f"lang-scan claims the letters of the right-to-left scripts it is told with --script ({' '.join(named)}); "
        f"others are scanned without --script ({' '.join(unnamed) or 'none'}) {stray if any(stray.values()) else ''}")
    nq = resolve_target({"language": "nqo", "target": {"code": "nqo", "font": "x.ttf"}})
    a = _scan_args("disc.iso", nq, ["tree"], "out")
    chk(nq["kind"] == "script" and nq["rtl"] and "--script" in a and a[a.index("--script") + 1] == "Nkoo"
        and "--rtl" in a,
        "N'Ko (nqo) is a right-to-left 'script' target scanned with --script Nkoo --rtl")
    # tight: joining scripts default on, so preview and build (both through _scan_args) pass --tight
    tt = {c: resolve_target({"language": c, "target": {"code": c, "font": "x.ttf"}}) for c in ("ar", "nqo", "hi", "ru", "he")}
    ta = {c: "--tight" in _scan_args("disc.iso", t_, ["tree"], "out") for c, t_ in tt.items()}
    off = resolve_target({"language": "ar", "target": {"code": "ar", "font": "x.ttf", "tight": False}})
    chk(ta == {"ar": True, "nqo": True, "hi": True, "ru": False, "he": False}
        and all(tt[c]["tight"] == ta[c] for c in ta) and "--tight" not in _scan_args("d", off, ["t"], "o")
        and normalise_target({"tight": True}) == {"tight": True},
        f"--tight is passed for Arabic, N'Ko and Hindi, not for Russian or Hebrew, and a project can turn it off ({ta})")
    fr_t = resolve_target({"language": "fr", "target": {"code": "fr"}})
    chk(fr_t.get("fit") == "latin" and "fit" not in resolve_target({"language": "fr", "target": {"code": "fr", "px": 18}})
        and "fit" not in resolve_target({"language": "ru", "target": {"code": "ru"}})
        and (not BUNDLED_FONT.is_file() or abs((_xheight_ratio(str(BUNDLED_FONT)) or 0) - 0.547) < 0.002),
        "added Latin letters are sized to the disc's letters unless the project names a size (x-height of the kit font read)")
    w10 = lambda s: 10 * len(re.sub(r"\$[A-Za-z][^;$]*;", "", s))
    rc = [_recentre_rx("$rx116;$ry30;No clear data found.", "$rx116;$ry30;abcd", w10),
          _recentre_rx("$rx116;No", "$rx90;abcd", w10), _recentre_rx("End setup?", "abcd", w10),
          _recentre_rx("$rx10;Short", "$rx10;a much longer translated line", w10),
          _recentre_rx("$rx10;Short", "$rx10;abc", lambda s: None)]
    chk(rc == ["$rx196;$ry30;abcd", "$rx90;abcd", "abcd", "$rx0;a much longer translated line", "$rx10;abc"],
        f"an RTL menu row that starts with $rx keeps the English line's centre; a moved $rx, a row without "
        f"one, and a line wider than the room are left or clamped at 0 ({rc})")
    # room for large alphabets: full-width scripts, the unlock key, the fitting order
    ko = resolve_target({"language": "ko", "target": {"code": "ko", "font": "x.ttf"}})
    zh = resolve_target({"language": "zh-Hans", "target": {"code": "zh-Hans", "font": "x.ttf"}})
    ru = resolve_target({"language": "ru", "target": {"code": "ru", "font": "x.ttf"}})
    chk((ko["px"], ko["baseline"], zh["px"], zh["baseline"], ru["px"], ru["baseline"]) == (17.0, 18, 17.0, 18, 18.0, 19)
        and profile("ja")["render"]["px"] == 17.0
        and resolve_target({"language": "ko", "target": {"code": "ko", "px": 19, "baseline": 19}})["px"] == 19.0,
        "Chinese, Japanese and Korean are drawn 17 px on baseline row 18 (the Japanese game's kanji box) unless "
        "the project says otherwise; other scripts stay 18 on 19")
    ak, az, ar_ = (_scan_args("disc.iso", t_, ["tree"], "out") for t_ in (ko, zh, ru))
    chk(is_mono(ko) and is_mono(zh) and not is_mono(ru) and "--mono" in ak and "--mono" in az and "--mono" not in ar_
        and "--unlock" not in ak
        and _scan_args("d", ko, ["t"], "o", unlock="kanji2")[-2:] == ["--unlock", "kanji2"],
        "full-width scripts are scanned with --mono (preview and build alike); --unlock only when asked for")
    chk(normalise_target({"unlock": "kanji"}) == {"unlock": "kanji"}
        and resolve_target({"language": "ko", "target": {"code": "ko", "unlock": "none"}})["unlock"] == "none"
        and "unlock" not in ko, "a project can pin \"unlock\"; without the pin the build decides")
    try:
        normalise_target({"unlock": "jp-gate"})
        chk(False, "an unknown unlock is refused")
    except TargetError:
        chk(True, "an unknown unlock is refused")
    import glyphs as _gl
    chk(tuple(_gl.UNLOCK_MODES) == UNLOCKS and UNLOCK_ORDER == UNLOCKS[1:], "txtarget's unlock names are glyphs.UNLOCK_MODES")
    real_fit = globals()["_scan_fit"]
    calls: List[str] = []
    fits = {"at": "kanji2"}

    def fake_fit(retail, target, trees, out, log=lambda m: None, remember=False, text=None, unlock="none"):
        calls.append(unlock)
        if fits["at"] == "cut":
            return 1, "", "refused: 3 glyph(s) do not fit the 20x24 cell and would be cut off"
        if unlock == fits["at"]:
            return 0, "scanned", ""
        return 1, "", "refused: out of font cells: 12 glyph(s) got no cell: ... Free cells: single 0"
    globals()["_scan_fit"] = fake_fit
    try:
        said: List[str] = []
        r1 = scan_fitting("d.iso", ko, ["t"], "o", said.append)
        chk(r1[0] == 0 and r1[3] == "kanji2" and calls == ["none", "kanji", "kanji2"] and len(said) == 2
            and "kanji rows" in said[0] and "second block" in said[1],
            f"letters past the free cells: scanned again with the kanji rows, then with the second block ({calls})")
        calls.clear()
        fits["at"] = "kanji"
        r2 = scan_fitting("d.iso", ko, ["t"], "o")
        chk(r2[3] == "kanji" and calls == ["none", "kanji"], "the smaller unlock is used when it is enough")
        calls.clear()
        fits["at"] = "none"
        r3 = scan_fitting("d.iso", ko, ["t"], "o")
        chk(r3[0] == 0 and r3[3] == "none" and calls == ["none"], "a language that fits is scanned once, with no unlock")
        calls.clear()
        fits["at"] = "kanji2"
        r4 = scan_fitting("d.iso", dict(ko, unlock="none"), ["t"], "o")
        chk(r4[0] == 1 and calls == ["none"] and "out of font cells" in r4[2],
            "a project that pins unlock none is refused, not unlocked")
        calls.clear()
        r5 = scan_fitting("d.iso", dict(ko, unlock="kanji"), ["t"], "o")
        chk(r5[3] == "kanji2" and calls == ["kanji", "kanji2"], "a project that pins kanji starts there and still goes on")
        calls.clear()
        fits["at"] = "never"
        r6 = scan_fitting("d.iso", ko, ["t"], "o")
        chk(r6[0] == 1 and calls == ["none", "kanji", "kanji2"] and "out of font cells" in r6[2],
            "more letters than every unlock holds: the last refusal comes back")
        calls.clear()
        fits["at"] = "cut"
        r7 = scan_fitting("d.iso", ko, ["t"], "o")
        chk(r7[0] == 1 and calls == ["none"], "any other refusal (a glyph cut off) is not answered with an unlock")
    finally:
        globals()["_scan_fit"] = real_fit
    real_room = globals()["room"]
    globals()["room"] = lambda retail: {"none": 246, "kanji": 1271, "kanji2": 3255}
    try:
        syl = lambda n: "".join(chr(0xAC00 + i) for i in range(n))      # noqa: E731
        n0 = large_alphabet_note("d.iso", ko, {"a": syl(200)})
        n1 = large_alphabet_note("d.iso", ko, {"a": syl(400), "b": syl(300)})
        n2 = large_alphabet_note("d.iso", ko, {"a": syl(2000)})
        n3 = large_alphabet_note("d.iso", ko, {"a": syl(4000)})
        n4 = large_alphabet_note("d.iso", dict(ko, unlock="none"), {"a": syl(400)})
        chk(n0 is None and n1["letters"] == 400 and n1["unlock"] == "kanji" and n2["unlock"] == "kanji2"
            and n3["unlock"] is None and "3255" in n3["message"] and n4["pinned"] == "none" and "pins" in n4["message"]
            and large_alphabet_note("d.iso", resolve_target({"language": "es"}), {"a": "hola"}) is None,
            "large_alphabet_note: nothing below 246 letters, then which mode a build will use, and the limit")
    finally:
        globals()["room"] = real_room
    have, msg = shaping_available()
    print("     shaping:", msg)
    if not iso:
        print("selftest", "passed" if ok else "FAILED")
        return 0 if ok else 1
    chk(have, "fonttools and uharfbuzz are importable (the kit requires them)")
    if have and BUNDLED_FONT.is_file() and tc.build_of(iso) != "jp":
        # an added Latin letter sits like the disc's own: same baseline row, x-height within a pixel
        import font as _fm
        from glyphs import TTFRenderer as _TR
        fit = latin_fit(iso, str(BUNDLED_FONT)) or {}
        df0 = tc.load_fonts(iso)["font0"]
        g0 = df0.adr.glyph(b"x\x00", 0, han=True)
        img0 = df0.font.cell(g0.cell + _fm.PROP_CELL_SHIFT if df0.adr.metric_slot(g0.cell, True) is not None else g0.cell)
        gx = [y for y, row in enumerate(img0) if any(row)]
        got = []
        if fit:
            bm = _TR(str(BUNDLED_FONT), fit["px"], fit["baseline"]).render_text("x", "u:x").bitmap
            got = [y for y, row in enumerate(bm) if any(row)]
        chk(bool(fit) and bool(got) and got[-1] == gx[-1] and abs(got[0] - gx[0]) <= 1,
            f"added Latin letters sit like the disc's own: the kit font's x on rows {got[:1]}-{got[-1:]} "
            f"beside the disc's x on rows {gx[0]}-{gx[-1]} ({fit})")
    import txcatalog
    cat = txcatalog.build_catalog(iso, log=lambda m: None)
    rows = {r["id"]: r for r in cat["rows"]}
    pick = {}
    for want_cat in ("Dialogue — field", "Menus", "Battle text", "Movie subtitles", "Program text"):
        r = next((r for r in cat["rows"] if r["cat"] == want_cat and not r["hide"] and not r["lock"]
                  and len(r["src"]) > 12 and r["lim"] is None), None) or \
            next((r for r in cat["rows"] if r["cat"] == want_cat and not r["hide"] and not r["lock"]
                  and (r["lim"] or 0) >= 30), None)
        if r:
            pick[want_cat] = r
    chk(len(pick) >= 4, f"rows to try in {len(pick)} categories")
    outdir = Path(out) if out else None
    if outdir:
        outdir.mkdir(parents=True, exist_ok=True)
    import txfam_txt
    for code, text, fonts in SELFTEST_CASES:
        ttf = _find_font(*fonts)
        if not ttf:
            print(f"     {code}: none of {fonts} is installed here; skipped")
            continue
        target = resolve_target({"language": code, "target": {"code": code, "font": ttf}})
        edits = {}
        for want_cat, r in pick.items():
            # lang-encode keeps battle and program strings within their own bytes
            room = r["lim"] if r["lim"] is not None else (len(r["src"]) if r["cat"] == "Battle text" else None)
            body = text if room is None else text[:max(2, room // 3)]
            edits[r["id"]] = txfam_txt.translate(r["src"], body)
        t0 = time.time()
        try:
            plan = plan_glyphs(iso, target, rows, edits, log=lambda m: None)
        except TargetError as e:
            chk(False, f"{code}: plan_glyphs refused: {str(e)[:300]}")
            continue
        changed = [k for k in edits if plan.edits[k] != edits[k]]
        plain = all(all(ord(c) < 0x100 or c in "⟦⟧" or tc.draws_natively(c) for c in plan.edits[k])
                    for k in edits)
        chk(len(changed) == len(edits) and plain and len(plan.fonts) == 2,
            f"{code} ({target['kind']}{', rtl' if target['rtl'] else ''}): {plan.report.get('letters')} letters "
            f"-> {plan.report.get('glyphs')} glyphs, {len(changed)} rows encoded as escapes, two fonts "
            f"({time.time() - t0:.1f} s)")
        import importlib
        per = {}
        for k, v in plan.edits.items():
            per.setdefault(k.split(":", 1)[0], {})[k] = v
        errs = {}
        for fam, sub in per.items():
            errs.update(importlib.import_module(_TREE_KIND[fam]).validate(sub, iso))
        chk(not errs, f"{code}: the families accept the encoded rows ({str(errs)[:200] if errs else 'all'})")
        t0 = time.time()
        try:
            pngs, enc = preview(iso, target, text)
            chk(pngs and pngs[0][:8] == b"\x89PNG\r\n\x1a\n" and "⟦" in enc,
                f"{code}: preview drew {len(pngs)} line(s) ({time.time() - t0:.2f} s)")
            if outdir:
                (outdir / f"preview-{code}.png").write_bytes(pngs[0])
            # R6: the next preview starts at the size that worked and reuses the decoded fonts
            t1 = time.time()
            pngs2, _enc = preview(iso, target, text + " " + text[:1])
            dt = time.time() - t1
            chk(pngs2, f"{code}: a second preview, at the size that fit ({dt:.2f} s)")
        except TargetError as e:
            chk(False, f"{code}: preview refused: {str(e)[:200]}")
    # N'Ko read back: the encoded row goes through the codec to glyph codes, and those
    # codes are exactly the cells HarfBuzz shaped (joining forms), words right to left
    ttf = _find_font("NotoSansNKo-Regular.ttf", "ebrima.ttf")
    if ttf and "Dialogue \u2014 field" in pick:
        import shutil
        import tempfile
        from glyphs import TTFRenderer
        nq = resolve_target({"language": "nqo", "target": {"code": "nqo", "font": ttf}})
        r = pick["Dialogue \u2014 field"]
        line = "\u07d2\u07de\u07cf \u07de\u07de\u07de"          # ߒߞߏ ߞߞߞ
        scratch = tempfile.mkdtemp(prefix="xs2-nqo-")
        try:
            plan = plan_glyphs(iso, nq, rows, {r["id"]: line}, log=lambda m: None, scratch=scratch)
            slots = json.loads((Path(scratch) / "fonts" / "glyphset.json").read_text(encoding="utf-8"))["slots"]
            by_code = {bytes.fromhex(v["bytes"]): k for k, v in slots.items()}
            data, _ = tc.from_display(plan.edits[r["id"]])


            def cells(w: bytes) -> list:
                out, i = [], 0
                while i < len(w):
                    n = 1 if w[i:i + 1] in by_code else 2      # a single byte, or an A4/AD pair
                    out.append(by_code.get(w[i:i + n]))
                    i += n
                return out
            got = [cells(w) for w in data.split(b" ")]
            rnd = TTFRenderer(ttf, float(nq.get("px") or _DEFAULT_RENDER["px"]),
                              int(nq.get("baseline") or _DEFAULT_RENDER["baseline"]))
            hb = _langpack().HBShaper(rnd, "Nkoo", "nqo")
            want = [hb.keys(w, True) for w in reversed(line.split(" "))]
            chk(got == want and len(set(want[0])) == 3,
                f"nqo read back: {data.hex(' ')} -> the shaped cells of 'ߞߞߞ ߒߞߏ' "
                f"(three forms of ka), right to left")
        except (TargetError, KeyError, ValueError) as e:
            chk(False, f"nqo read back: {str(e)[:300]}")
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
    # a builtin language needs no plan, and too many letters are refused with the count
    es = resolve_target({"language": "es"})
    chk(not needs_glyphs(es, rows, {next(iter(rows)): "¿Qué día es?"}), "Spanish needs no new glyph")
    lp = _langpack()
    probe = "\u3042\u30a2\u4e00\u9fa0\uff21\u2500\uac00\u0416\u0627\u13a0\u0153"
    if hasattr(lp, "_is_native"):
        chk(all(left_alone(c) == lp._is_native(c) for c in probe),
            "left_alone() is what lang-scan passes through as the disc's own Japanese")
    zh = resolve_target({"language": "zh-Hans"})
    cov = coverage("\u4f60\u597d \ud55c\uae00", zh)
    chk(not cov["impossible"] and set(cov["glyph"]) == set("\u4f60\u597d\ud55c\uae00"),
        "a Chinese target draws Chinese characters from a font (lang-scan --han), Hangul too")
    cov = coverage("\u4f60\u597d", resolve_target({"language": "ru"}))
    chk(set(cov["impossible"]) == set("\u4f60\u597d"),
        "in any other target Chinese characters stay the disc's own Japanese: impossible")
    have_room = globals()["room"](iso)        # (a local named room is the row limit above)
    chk(have_room == {"none": 246, "kanji": 1271, "kanji2": 3255} or tc.build_of(iso) != "us" or "Disc 1" not in str(iso),
        f"room for new letters on this disc: {have_room} (USA Disc 1: 246 / 1,271 / 3,255)")
    ttf = _find_font("AppleSDGothicNeo.ttc", "malgun.ttf", "NotoSansCJK-Regular.ttc")
    if ttf and "Dialogue \u2014 field" in pick and "Menus" in pick:
        import shutil
        import tempfile
        import font as fontmod
        from glyphs import GlyphSet
        ko = resolve_target({"language": "ko", "target": {"code": "ko", "font": ttf}})
        many = "".join(chr(c) for c in range(0xAC00, 0xAC00 + 28 * 300, 28))
        r, rm = pick["Dialogue \u2014 field"], pick["Menus"]
        line = "\ud55c\uad6d\uc5b4 KOS-MOS \u00c9\ub9c8 caf\u00e9"             # 한국어 KOS-MOS É마 café
        edits = {r["id"]: txfam_txt.translate(r["src"], many), rm["id"]: line}
        try:
            plan_glyphs(iso, dict(ko, unlock="none"), rows, edits, log=lambda m: None)
            chk(False, "300 different Hangul syllables with unlock none are refused")
        except TargetError as e:
            msg = " ".join(str(e).split())
            # this project types É and é itself: their two cells are kept, so the room is two less
            chk("out of font cells" in msg and f"room for {have_room['none'] - 2} new letters" in msg
                and f"{have_room['kanji'] - 2} with the kanji rows" in msg
                and f"{have_room['kanji2'] - 2} with the font's second block" in msg,
                f"300 different Hangul syllables, unlock pinned to none: refused with the room each mode has "
                f"({msg[msg.find('The font has room'):][:150]})")
        scratch = tempfile.mkdtemp(prefix="xs2-ko-")
        try:
            said: List[str] = []
            t0 = time.time()
            plan = plan_glyphs(iso, ko, rows, edits, log=said.append, scratch=scratch)
            gs = GlyphSet.load(Path(scratch) / "fonts" / "glyphset.json")
            adr = gs.addressing()
            tiers = Counter(v["tier"] for v in gs.slots.values())
            chk(plan.unlock == "kanji" and plan.report["unlock"] == "kanji" and gs.unlock == "kanji"
                and any("kanji rows" in m for m in said) and tiers["kanji"] > 0 and not tiers["single"]
                and all(len(bytes.fromhex(v["bytes"])) == 2 and v["cell"] < 2048 for v in gs.slots.values()),
                f"the same project without the pin: the build opens the kanji rows by itself ({dict(tiers)}, "
                f"every code two bytes, every cell below 2048; {time.time() - t0:.1f} s)")
            data, _ = tc.from_display(plan.edits[rm["id"]])
            cells, i = [], 0
            while i < len(data):
                g = adr.glyph(data + b"\x00", i)
                cells.append((g.length, g.cell))
                i += g.length
            want_e = adr.unlocked("none").glyph(b"\xc9 ", 0).cell
            chk(b"\xa5\xca" in data and (2, want_e) in cells and data.endswith(b"\xa5\xea")
                and all(n == 2 for n, c in cells if c is not None and c >= 197 and (n, c) != (1, want_e))
                and "caf" in plan.edits[rm["id"]],
                f"a menu row with Hangul and Latin-1: É in front of a syllable and é at the line's end are A5 codes "
                f"on their own cells ({plan.edits[rm['id']]!r})")
            # the editor's one-line preview and the build draw a full-width line alike
            f1 = fontmod.Font.from_bytes(plan.fonts[FONT_NAMES[tc.FONT1]])
            built = _langpack().render_line(adr, f1, data, 2, FIELD_SPACE_PX - 1)
            pngs, _enc = preview(iso, ko, line)
            pscratch = tempfile.mkdtemp(prefix="xs2-kop-")
            try:
                p1 = plan_glyphs(iso, ko, rows, {rm["id"]: line}, log=lambda m: None, scratch=pscratch)
                g1 = GlyphSet.load(Path(pscratch) / "fonts" / "glyphset.json")
                d1, _ = tc.from_display(p1.edits[rm["id"]])
                alone = _langpack().render_line(g1.addressing(), fontmod.Font.from_bytes(p1.fonts[FONT_NAMES[tc.FONT1]]),
                                                d1, 2, FIELD_SPACE_PX - 1)
            finally:
                shutil.rmtree(pscratch, ignore_errors=True)
            chk(p1.unlock == "none" and alone == built and bool(pngs),
                "the line drawn from a one-row project (no unlock, other cells and codes) is pixel for pixel the "
                "line drawn from the 300-syllable project's fonts: a full-width script looks the same in every cell")
        except (TargetError, KeyError, ValueError) as e:
            chk(False, f"Korean with the kanji rows: {str(e)[:300]}")
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
    print("selftest", "passed" if ok else "FAILED")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="the languages the editor offers")
    f = sub.add_parser("fonts", help="fonts installed here that cover a script")
    f.add_argument("--script")
    c = sub.add_parser("coverage", help="what a text needs")
    c.add_argument("--code", required=True)
    c.add_argument("--text", required=True)
    s = sub.add_parser("selftest")
    s.add_argument("--iso")
    s.add_argument("--out", help="folder for preview PNGs")
    a = ap.parse_args(argv)
    if a.cmd == "list":
        for t in TARGETS:
            print(f"{t['code']:<10} {t['kind']:<14} {t['script']:<5} {'rtl' if t['rtl'] else '   '} {t['name']}"
                  + (f"  lacks {t['lacking']}" if t.get("lacking") else ""))
        return 0
    if a.cmd == "fonts":
        for f_ in system_fonts(a.script):
            print(f"{f_['family']} {f_['style']}\t{f_['path']}#{f_['face']}\t{' '.join(f_['scripts'])}")
        return 0
    if a.cmd == "coverage":
        t = profile(a.code) or {"kind": "script"}
        cov = coverage(a.text, t)
        print(json.dumps({k: v for k, v in cov.items() if k != "counts"}, ensure_ascii=False, indent=1))
        return 0
    return selftest(a.iso, a.out)


if __name__ == "__main__":
    sys.exit(main())
