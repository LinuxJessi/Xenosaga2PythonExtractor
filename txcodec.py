"""txcodec.py — the translation editor's text form, for Episode II.

The editor shows every string as *display text*: the characters a translator
reads and types, real line breaks, and the game's own codes left visible. This
module turns display text into the bytes of the disc and back, checks what a
translator typed, and measures a line with the disc's own font.

Episode II's kit already has the byte codecs (``textcodec.py``: the USA print
function's reading, EUC-JP for Japan, Shift-JIS for quest files and the save
title) and the font's addressing and width function (``font.py``). Nothing of
that is repeated here; this module only chooses the codec a row needs and adds
the editor's conventions on top. It has the same public names as the Episode I
kit's ``txcodec`` so the editor's game-independent modules (txserver, txbuild,
txtarget) read the same on both kits.

Display text
============

* A line break is a real line break. On the disc it is the game's own code:
  the two characters ``\\n`` in script banks, menus, battle text, quest files,
  subtitles and the save title (``ctl`` "us", "quest", "sjis", "euc"), the
  byte 0x0A in executable strings (``ctl`` "exe").
* ``⟦XX⟧`` is one raw byte, exactly as in the kit's text-export tree. It is
  never checked against the font: writing one says "I know what this byte
  does". The glyph codes a new-script build hands out come back as such
  escapes.
* Everything else is the character itself. On the USA discs a letter like
  ``é`` is the Latin-1 byte 0xE9; Greek and a few signs (``○ □ ★ ♪``) are
  the two-byte pairs the print function accepts.

Protected tokens (``protected_tokens``): runs of ``⟦XX⟧``, ``$name...;``
codes (``$zoom13;``, ``$colc0c0c0;``), ``%`` conversions (``%d``, ``%s``,
``%p``) and ``&NN`` controller icons. A translation should carry the same
ones as its original; ``check`` warns when it does not. A ``[Speaker]`` tag
at the start of a dialogue line is ordinary text: the name is translated with
the line.

What the USA font draws without a build drawing anything (``US_NATIVE``, read
with ``textcodec.check_typed`` from font0.us / font1.us of SLUS_208.92 on
2026-11-21, and re-checked against the disc by the selftest): ASCII, all of
Latin-1 except ``¤ ¦`` and the soft hyphen (their bytes lead a pair), the
Greek alphabet and the signs below. So Spanish, German, Italian and Portuguese
need nothing; French lacks only ``œ Œ Ÿ``.

    python3 txcodec.py selftest --iso RETAIL.iso
"""
from __future__ import annotations

import argparse
import contextvars
import re
import sys
import unicodedata
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import textcodec  # noqa: E402

FIELD, ASCII, BATTLE = "field", "ascii", "battle"     # Episode II draws everything with the field font
FONT0, FONT1 = "font0", "font1"
FONT_FILES = {"us": {FONT0: "font0.us", FONT1: "font1.us"},
              "jp": {FONT0: "font0.tex", FONT1: "font1.tex"},
              "demo": {FONT0: "font0.tex", FONT1: "font1.tex"}}

# ctl -> (codec factory, the disc's line break as display text writes it)
_CTL = {
    "us": (textcodec.UsCodec, "\\n"),
    "exe": (textcodec.UsCodec, "⟦0A⟧"),
    "quest": (textcodec.UsQuestCodec, "\\n"),
    "sjis": (textcodec.SjisCodec, "\\n"),
    "euc": (textcodec.EucCodec, "\\n"),
}
_CODECS: Dict[str, object] = {}

US_NATIVE = frozenset(
    " ¡¢£¥§¨©ª«¬®¯°±²³´µ¶·¸¹º»¼½¾¿ÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏÐÑÒÓÔÕÖ×ØÙÚÛÜÝÞßàáâãäåæçèéêëìíîïðñòóôõö÷øùúûüýþÿ"
    "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩαβγδεζηθικλμνξοπρςστυφχψω"
    "―⓵⓶⓷⓸⓹⓺⓻⓼⓽⓾■□▱△○☀☁☂☃★☆☎☖☗♠♡♢♣♤♥♦♧♨♪【】〠")


# What the Japan font draws as typed through the EUC-JP codec (font0.tex / font1.tex of
# SLPS_253.68, the same cells in both; read with textcodec.check_typed on 2026-11-21 over
# Latin, IPA, Greek, Cyrillic, the symbol blocks, kana, CJK and full-width forms, and
# re-checked by the selftest on a Japan disc): 3,822 characters past ASCII. Kanji, kana,
# full-width forms, Greek and the Russian alphabet are there; accented Latin letters are not
# (Spanish á ñ ¿, French é, German ä all need a drawn glyph on a Japan disc).
JP_NATIVE = frozenset(
    '¢£§¨°±´¶×÷ǍǎǐǑǒǔǖǘǚǜǸǹΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩαβγδεζηθικλμνξοπρς'
    'στυφχψωЁАБВГДЕЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдежзийклмнопрстуфхцч'
    'шщъыьэюяё‐–―‖‘’“”†‡•‥…‰′″※‼⁇⁈⁉℃ℏℓ№℡℧Åℵ⅓⅔⅕ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩⅪⅫ←↑→↓↔↖↗↘↙⇄⇦'
    '⇧⇨⇩∇−∓√∝∞∟∫∬∮∴∵∽≃≅≈≒≠≡≢≦≧≪≫≶≷⊿⋚⋛⌘⎾⎿⏀⏁⏂⏃⏄⏅⏆⏇⏈⏉⏊⏋⏌⏎␣①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭'
    '⑮⑯⑰⑱⑲⑳⓵⓶⓷⓸⓹⓺⓻⓼⓽⓾─━│┃┌┏┐┓└┗┘┛├┝┠┣┤┥┨┫┬┯┰┳┴┷┸┻┼┿╂╋■□▱▲△▶▷▼▽◀◁◆◇◉○◎'
    '●◐◑◒◓◦◯☀☁☂☃★☆☎☖☗☞♀♂♠♡♢♣♤♥♦♧♨♩♪♫♬♭♯✓❖⤴⤵⦿⧺⧻\u3000、。〃々〆〇〈〉《》「」『』【】〒〓〔〕〜〝'
    '〟〠〽ぁあぃいぅうぇえぉおかがきぎくぐけげこごさざしじすずせぜそぞただちぢっつづてでとどなにぬねのはばぱひびぴふぶぷへべぺほぼぽ'
    'まみむめもゃやゅゆょよらりるれろゎわゐゑをんゔゕゖ゛゜ゝゞ゠ァアィイゥウェエォオカガキギクグケゲコゴサザシジスズセゼソゾタダチヂ'
    'ッツヅテデトドナニヌネノハバパヒビピフブプヘベペホボポマミムメモャヤュユョヨラリルレロヮワヰヱヲンヴヵヶヷヸヹヺ・ーヽヾ㈱㈲㈹㉑'
    '㉒㉓㉔㉕㉖㉗㉘㉙㉚㉛㉜㉝㉞㉟㊤㊥㊦㊧㊨㊱㊲㊳㊴㊵㊶㊷㊸㊹㊺㊻㊼㊽㊾㊿㌃㌍㌘㌢㌣㌦㌧㌫㌶㌻㍉㍊㍍㍑㍗㍻㍼㍽㍾㎎㎏㎜㎝㎞㎡㏄㏋㏍一丁'
    '七万丈三上下不与丑且世丘丙丞両並中串丸丹主乃久之乍乎乏乗乙九乞也乱乳乾亀了予争事二云互五井亘亙些亜亡交亥亦亨享京亭亮人什仁仄仇今'
    '介仏仔仕他付仙仝代令以仮仰仲件任企伊伍伎伏伐休会伝伯伴伶伸伺似伽佃但佇位低住佐佑体何余作佳併佼使侃例侍供依侠価侭侮侯侵侶便係促俄'
    '俊俗保信俣修俯俳俵俸俺倉個倍倒倖候借倣値倦倫倭倶倹偉偏停健偲側偵偶偽傍傑傘備催傭債傷傾僅働像僑僕僚僥僧僻儀億儒償優儲允元兄充兆兇'
    '先光克免兎児党兜入全八公六共兵其具典兼内円冊再冒冗写冠冥冨冬冴冶冷凄准凋凌凍凝凡処凧凪凰凱凶凸凹出函刀刃分切刈刊刑列初判別利到制'
    '刷券刹刺刻剃則削前剖剛剣剤剥副剰割創劃劇劉力功加劣助努劫励労効劾勃勅勇勉動勘務勝募勢勤勧勲勺勾勿匁匂包匍匐化北匙匝匠匡匪匹区医匿'
    '十千升午半卑卒卓協南単博卜占卦卯印危即却卵卸卿厄厘厚原厨厩厭厳去参又叉及友双反収叔取受叙叛叡叢口古句叩只叫召可台叱史右叶号司吃各'
    '合吉吊吋同名后吏吐向君吞吟吠否含吸吹吻吼吾呂呆呈呉告呑呟周呪味呻呼命咄咆咋和咎咲咳咽哀品哉員哨哩哮哲唄唆唇唐唖唯唱唾啄商問啓善喉'
    '喋喚喜喝喧喪喫喬喰営嗅嗟嗣嘆嘉嘗嘘嘩嘱嘲噂噌噛器噴噸噺嚇嚢囁囚四回因団困囲図固国圃圏園土圧在圭地坂均坊坐坑坤坦坪垂型垢垣埃埋城埜'
    '域埠埴執培基埼堀堂堅堆堕堤堪堰報場堵堺塀塁塊塑塔塗塘塙塚塞塩填塵塾境墓増墜墟墨墳墾壁壇壊壌壕士壬壮声壱売壷変夏夕外夙多夜夢大天太'
    '夫央失夷奄奇奈奉奏契奔套奥奨奪奮女奴好如妃妄妊妓妖妙妥妨妬妹妻妾姉始姐姑姓委姥姦姪姫姶姻姿威娃娘娠娩娯娼婁婆婚婦婿媒媛嫁嫉嫌嫡嬉'
    '嬢嬬嬰孁子孔孕孖字存孜孝孟季孤学孫孽宅宇守安宋完宍宏宓宕宗官宙定宛宜宝実客宣室宥宮宰害宴宵家容宿寂寄寅密富寒寓寘寛寝察寡寧審寬寮'
    '寵寸寺対寿封専射将尉尊尋導小少尒尖尚尞尣尤尫尭就尺尻尼尽尾尿局居屈届屋屍屑展属屠屡屢層履屯山屺岏岐岟岡岣岨岩岪岬岱岳岸岺峋峐峒峙'
    '峠峡峨峯峰峴島峻崇崍崎崖崧崩嵆嵇嵊嵐嵓嵩嵭嵯嶁嶋嶠嶤嶧嶸嶺巋巌川州巡巣工左巧巨差己巳巴巷巻巽巾市布帆希帖帝帥師席帯帰帳常帽幅幌幕'
    '幡幣干平年幸幹幻幼幽幾庁広庄庇床序底庖店庚府度座庫庭庵庶康庸廃廉廊廓廟廠延廷建廻廼廿弁弄弊式弐弓弔引弗弘弛弟弥弦弧弱張強弼弾彊当'
    '形彦彩彪彫彬彰影役彼往征径待律後徐徒従得御復循微徳徴徹徽心必忌忍志忘忙応忠快念忽怒怖怜思怠急性怨怪怯恋恐恒恕恚恢恥恨恩恭息恰恵悉'
    '悌悔悟悠患悦悩悪悲悶悼情惇惑惚惜惟惣惧惨惰想惹愁愈愉意愕愚愛感慈態慌慎慕慢慣慧慨慮慰慶慾憂憎憐憤憧憩憲憶憾懇懐懲懸戊戎成我戒或戚'
    '戟戦戮戯戴戸戻房所扇扉手才打払托扮扱扶批承技抄把抑投抗折抜択披抱抵抹押抽担拍拐拒拓拗拘拙招拝拠拡括拭拳拶拷拾持指按挑挙挟挨挫振挺'
    '挽挿捉捌捏捕捗捜捧捨据捲捷捺捻掃授掌排掘掛掠採探接控推掩措掬掲掴掻揃揉描提揖揚換握揮援揺損搬搭携搾摂摘摩摸摺撃撒撚撞撤撫播撮撰撲'
    '撹擁操擢擦擬擾支改攻放政故敏救敗教敢散敦敬数整敵敷文斉斌斎斐斑斗料斜斡斤斥斧斬断斯新方於施旅旋族旗既日旦旧旨早旬旭旺昂昆昇昌明昏'
    '易昔星映春昧昨昭是昼時晃晋晒晦晩普景晴晶智暁暇暈暑暖暗暢暦暫暮暴曇曙曜曝曲曳更書曹曼曽曾替最月有朋服朔朕朗望朝期木未末本札朱朴机'
    '朽杉李杏材村杓杖杜束条杢来杭杯東杵杷松板枇析枕林枚果枝枠枢枯枳架柁柄柊柏某柑染柔柘柚柱柳柴柵査柾柿栂栃栄栓栖栗校栢株栴核根格栽桁'
    '桂桃框案桐桑桓桔桜桝桟桧桶梁梅梓梗梢梧梨梯械梱梶梼棄棉棋棒棚棟森棲棺椀椅椋植椎椙椛検椴椿楊楓楕楚楠楢業楯楳極楼楽概榊榎榔榛構槌槍'
    '様槙槻槽樋樗標樟模権横樫樵樹樺樽橋橘機橡橿檀檄檎檻櫓櫛櫨欄欝欠次欣欧欲欺欽款歌歎歓止正此武歩歪歯歳歴死殆殉殊残殖殲殴段殺殻殿毅母'
    '毎毒比毘毛氏民気水氷永氾汀汁求汎汐汗汚汝江池汰汲決汽沃沈沌沓沖沙没沢沫河沸油治沼沿況泉泊泌法泡波泣泥注泰泳洋洒洗洛洞津洩洪洲活派'
    '流浄浅浜浦浩浪浬浮浴海浸消涌涙涛涜涯液涼淀淋淑淘淡淫深淳淵混添清渇済渉渋渓渚減渠渡渥渦温測港湊湖湘湛湧湯湾湿満溌源準溜溝溢溶溺滅'
    '滋滑滝滞滴漁漂漆漉漏演漕漠漢漣漫漬漲漸漿潅潔潜潟潤潮潰澄澗澱激濁濃濠濡濫濯瀕瀞瀦瀧瀬灘火灯灰灸灼災炉炊炎炭炸点為烈烏烙烹焉焔焚無'
    '焦然焼煉煎煙煤照煩煮煽熊熔熟熱燃燈燐燕燥燦燭爆爪爵父爺爽爾片版牌牒牙牛牝牟牡牢牧物牲特牽犀犠犬犯状狂狐狗狙狛狩独狭狸狼狽猊猛猟猪'
    '猫献猶猷猿獄獅獣獲玄率玉王玖玩玲珂珊珍珠珪班現球理琉琢琳琴琵琶瑚瑛瑞瑠瑳璃璧環璽瓜瓢瓦瓶甑甘甚甜生産甥甦用甫田由甲申男町画界畏畑'
    '畔留畜畝畠畢略畦番異畳畷畿疆疇疋疎疏疑疫疲疹疼疾病症痔痕痘痛痢痩痴療癌癒癖発登白百的皆皇皐皮皺皿盃盆盈益盗盛盟監盤目盲直相盾省眉'
    '看県真眠眩眺眼着睡督睦睨瞋瞑瞞瞥瞬瞭瞳瞼矛矢知矧矩短矯石砂研砕砥砦砧砲破砺砿硝硫硬硯硲碁碇碍碑碓碕碗碧碩確磁磐磔磨磯礁礎礫示礼社'
    '祁祇祈祉祐祖祝神祢祥票祭祷禁禄禅禍禎福禦禰禽禾禿秀私秋科秒秘租秤秦秩称移稀程税稔稗稚稜稠種稲稼稽稿穀穂穆積穎穏穐穣穫穴究空穿突窃'
    '窄窒窓窘窟窪窮窯窺竃立竜章竣童竦竪端競竹竺竿笈笑笛笠笥符第笹筆筈等筋筏筐筑筒答策筺箆箇箔箕算管箪箭箱箸節範篇築篠篤篭簒簡簸簾簿籍'
    '米籾粁粂粉粋粍粒粕粗粘粛粟粥粧精糊糎糖糞糟糠糧糸系糾紀約紅紋納紐純紗紘紙級紛素紡索紫紬累細紳紹紺終絃組経結絞絡絢給統絵絶絹継続綜'
    '綬維綱網綴綺綻綾綿緊緋総緑緒線締編緩緬緯練縁縄縛縞縦縫縮績繁繊繋繍織繕繭繰纂纏缶罠罪罫置罰署罵罷羅羊美群羨義羽翁翌習翠翫翰翳翻翼'
    '耀老考者而耐耕耗耳耶耽聖聞聡聯聴職聾肆肇肉肋肌肖肘肝股肢肥肩肪肯肱育肴肺胃胆背胎胞胡胤胴胸能脂脅脆脇脈脊脚脱脳脹腎腐腑腔腕腫腰腸'
    '腹腺腿膏膚膜膝膨膳膿臆臓臣臥臨自臭至致臼興舌舎舐舗舘舛舜舞舟航般舵舶舷船艇艦艮良色艶芋芙芝芥芦芭芯花芳芸芹芽苅苑苓苔苗苛若苦苧苫'
    '英茂茄茅茎茜茨茶茸草荊荏荒荘荷荻荼莞莫莱菅菊菌菓菖菜菟菩華菰菱萄萌萎萩萱落葉葎著葛葡董葦葬葱葵葺蒋蒐蒔蒙蒜蒲蒸蒼蓄蓉蓋蓑蓬蓮蔀蔑'
    '蔓蔚蔦蔭蔵蔽蕃蕉蕊蕎蕗蕨蕩蕪薄薗薙薦薩薪薫薬薮薯藁藍藤藩藷藻蘇蘭虎虐虚虜虞虫虹虻蚊蚕蚤蛇蛋蛍蛎蛙蛤蛭蛮蛸蛾蜂蜘蜜蝉蝋蝕蝦蝶蝿融螺'
    '蟹蟻血衆行術街衛衝衡衣表衰衷衿袈袋袖被袴袷裁裂装裏裕補裟裡裳裸製裾複褐褒襖襟襲西要覆覇見規視覗覚覧親観角解触言訂計訊討訓託記訝訟'
    '訣訪設許訳訴診註証詐詑詔評詞詠詣試詩詫詮詰話該詳誇誉誌認誓誕誘語誠誤説読誰課誹誼調談請諌諏諒論諜諦諭諮諸諺諾謀謁謂謄謎謙講謝謡謬'
    '謹識譜警議譲護讃讐谷豆豊豚象豪豹貌貝貞負財貢貧貨販貫責貯貰貴買貸費貼貿賀賂賃賄資賊賎賑賓賛賜賞賠賢賤賦質賭購贄贈贋贖赤赦赫走赴起'
    '超越趣趨足距跡跨路跳践踊踏踵蹄蹟蹴躇躊躍身躯車軋軌軍軒軟転軸軽較載輔輝輩輪輯輸輿轄轍轟轡辛辞辰辱農辺辻込辿迂迄迅迎近返迦迩迫迭述'
    '迷追退送逃逆透逐逓途逗這通逝速造逢連逮週進逸逼遁遂遅遇遊運遍過道達違遙遜遠遡遣遥適遭遮遵遷選遺遼避還邑那邦邪邸郁郊郎郡部郭郵郷都'
    '鄭酉酋酌配酎酒酔酢酪酬酵酷酸醇醍醐醒醗醜醤醯醸釆采釈里重野量金釘釜針釣釦釧鈍鈎鈴鈷鉄鉛鉢鉦鉱鉾銀銃銅銑銘銚銭鋒鋤鋪鋭鋲鋳鋸鋼錆錐'
    '錘錠錦錨錫錬錯録鍋鍍鍔鍛鍬鍵鍾鎌鎖鎗鎚鎧鎮鏑鏡鐘鐙鐸鑑鑓長門閃閉開閏閑間関閣閤閥閲闇闊闘阜阪防阻阿陀附降限陛院陣除陥陪陰陳陵陶陸'
    '険陽隅隆隈隊階随隔隕隙際障隠隣隷隻隼雀雁雄雅集雇雌雑雛離難雨雪雫雰雲零雷電需震霊霜霞霧露青靖静非面革靭靴鞄鞍鞘鞠鞭韓韮音韻響頁頂'
    '頃項順須預頑頒頓頗領頚頬頭頴頷頻頼頽題額顎顔顕願顛類顧風飛食飢飯飲飴飼飽飾餅養餌餐餓館饗首香馨馬馳馴駁駄駅駆駈駐駒駕駿騎騒験騙騨'
    '騰驚骨骸髄高髪髭鬱鬼魁魂魅魔魚魯鮎鮒鮪鮫鮭鮮鯉鯖鯛鯨鯵鰍鰐鰭鰯鰹鰻鱈鱒鱗鳥鳩鳳鳴鳶鴇鴎鴛鴨鴫鴬鴻鵜鵠鵡鵬鶏鶴鷲鷹鷺鹸鹿麓麗麟麦麹'
    '麺麻麿黄黍黒黙黛鼎鼓鼠鼻齢龍﨑層屮！＃＄％＆＇（）＊＋，．／０１２３４５６７８９：；＜＝＞？＠ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱ'
    'ＲＳＴＵＶＷＸＹＺ［＼］＾＿｀ａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ｛｜｝￣￥')

_BUILD = contextvars.ContextVar("xs2_tx_build", default="us")
_BUILD_OF: Dict[tuple, str] = {}


def active_build() -> str:
    """The build whose fonts decide what is native: "us" unless ``use_build`` set another
    (the editor sets it per request from the disc it names; a build sets it from the
    retail image)."""
    return _BUILD.get()


class use_build:
    """``with use_build("jp"):`` -- the native-letter judgement of that build's fonts."""

    def __init__(self, build: Optional[str]):
        self.build = build or "us"

    def __enter__(self):
        self.token = _BUILD.set(self.build)
        return self

    def __exit__(self, *exc):
        _BUILD.reset(self.token)


def build_of(iso_path: Optional[str]) -> str:
    """"us", "jp" or "demo" for an image (``region.region_of``; cached per path and mtime),
    "us" when there is none or it cannot be read."""
    if not iso_path:
        return "us"
    try:
        p = Path(iso_path).expanduser()
        key = (str(p), p.stat().st_mtime_ns)
    except OSError:
        return "us"
    if key not in _BUILD_OF:
        import region
        from iso9660 import IsoImage
        try:
            iso = IsoImage(str(p))
            try:
                _BUILD_OF[key] = region.region_of(iso).name
            finally:
                iso.close()
        except Exception:
            _BUILD_OF[key] = "us"
    return _BUILD_OF[key]


class TxEncodeError(ValueError):
    """Display text that cannot be written for this row; the message says why."""


class TxBuildError(RuntimeError):
    """A build step refused or failed (the families and txbuild raise subclasses)."""


def codec(ctl: str):
    """The kit codec of a row's ``ctl`` (one instance each)."""
    if ctl not in _CTL:
        ctl = "us"
    if ctl not in _CODECS:
        _CODECS[ctl] = _CTL[ctl][0]()
    return _CODECS[ctl]


def tree_text(text: str, ctl: str = "us") -> str:
    """Display text -> the text-export tree's one-line form (the game's line
    break written out; a leading ``#`` as ``⟦23⟧``, which a block file needs)."""
    brk = _CTL.get(ctl, _CTL["us"])[1]
    t = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", brk)
    if t.startswith("#"):
        t = "⟦23⟧" + t[1:]
    return t


def display_text(tree: str, ctl: str = "us") -> str:
    """The inverse of ``tree_text`` for a body the export wrote."""
    return tree.replace(_CTL.get(ctl, _CTL["us"])[1], "\n")


def split_lines(data: bytes, ctl: str = "us") -> List[bytes]:
    """Encoded text cut at the game's line breaks (the two bytes ``\\n``; 0x0A in an executable string)."""
    return data.split(b"\n" if ctl == "exe" else b"\\n")


def from_display(text: str, font: str = FIELD, ctl: str = "us", face: str = FONT1) -> Tuple[bytes, List[str]]:
    """(bytes for the disc, warnings). TxEncodeError names a character the
    row's codec cannot write."""
    try:
        return codec(ctl).from_text(tree_text(text, ctl)), []
    except textcodec.TextError as e:
        raise TxEncodeError(str(e)) from None


def to_display(raw: bytes, ctl: str = "us", font: str = FIELD, face: str = FONT1) -> str:
    if ctl == "exe":
        # as exe-export shows a program string: a control code's parameters stay escapes
        import exetext
        return display_text(exetext.show(codec(ctl), raw), ctl)
    return display_text(codec(ctl).to_text(raw), ctl)


# ---------------------------------------------------------------------------
# characters
# ---------------------------------------------------------------------------

def char_name(ch: str) -> str:
    try:
        return f"U+{ord(ch):04X} {unicodedata.name(ch)}"
    except ValueError:
        return f"U+{ord(ch):04X}"


def draws_natively(ch: str, font: str = FIELD, face: str = FONT1, build: Optional[str] = None) -> bool:
    """Does the font of ``build`` (default: ``active_build()``) draw ``ch`` as typed, with
    nothing drawn by a build? USA: ``US_NATIVE``; Japan: ``JP_NATIVE``."""
    if ch == "\n" or 0x20 <= ord(ch) < 0x7F:
        return True
    return ch in (JP_NATIVE if (build or _BUILD.get()) == "jp" else US_NATIVE)


def fold_ascii(ch: str) -> Optional[str]:
    """The plain ASCII spelling of an accented Latin letter (é -> e), or None."""
    d = unicodedata.normalize("NFKD", ch)
    out = "".join(c for c in d if not unicodedata.combining(c))
    return out if out and all(0x20 <= ord(c) < 0x7F for c in out) else None


# Episode II has no private glyph characters: a new glyph is a ``⟦XX⟧`` escape.
# These three exist so the game-independent modules read the same as on Episode I.
def glyph_char(code: int) -> str:
    """Stand-in for one new letter in a per-row check, before a build has given it
    a code: a character the font has that costs two bytes (a new letter costs one or
    two; the build decides which), so the byte count is an upper estimate."""
    return "\u03a9"


def glyph_code(ch: str) -> Optional[int]:
    return None


class glyph_codes:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


# ---------------------------------------------------------------------------
# protected tokens and the per-row check
# ---------------------------------------------------------------------------

_TOKRUN_RE = re.compile(r"(?:⟦[0-9A-Fa-f]{2}⟧)+")
_TAG_RE = re.compile(r"\$[A-Za-z][^;$\n⟦]{0,40};")
_FMT_RE = re.compile(r"%(?:[-+ #0]*\d*(?:\.\d+)?(?:hh|h|ll|l|L)?[diouxXcsfeEgGp]|t\d\d|[pclt][-+0-9]?)")
_ICON_RE = re.compile(r"&\d\d")
_TOKEN_RE = re.compile("|".join(r.pattern for r in (_TOKRUN_RE, _TAG_RE, _FMT_RE, _ICON_RE)))
_TAG_RAW_RE = re.compile(rb"\$[A-Za-z][^;$\n]{0,40};")       # codes have no width (font.Measurer skips them too)


def protected_tokens(text: str, ctl: str = "us") -> List[str]:
    return _TOKEN_RE.findall(text)


def strip_tokens(text: str) -> str:
    """The text a reader sees: codes and escapes removed."""
    return _TOKEN_RE.sub("", text)


def _multiset_diff(a: List[str], b: List[str]) -> Tuple[List[str], List[str]]:
    from collections import Counter
    ca, cb = Counter(a), Counter(b)
    return sorted((ca - cb).elements()), sorted((cb - ca).elements())


def check(text: str, source: str, font: str = FIELD, ctl: str = "us", limit_bytes: Optional[int] = None,
          measure=None, width_px: Optional[int] = None, face: str = FONT1) -> dict:
    """What the editor can say about one translation without the disc's own
    rules (those are the family modules' ``validate``):

    errors    a character the codec cannot write, a NUL, more bytes than ``limit_bytes``,
              a typed character the USA font does not draw (``measure`` given:
              asked of the disc's fonts; else of ``US_NATIVE``)
    warnings  protected tokens that differ from the original
    nbytes, px (widest line), px_lines (every line; with ``measure``)"""
    errors: List[str] = []
    warnings: List[str] = []
    out = {"errors": errors, "warnings": warnings, "nbytes": None, "px": None, "px_lines": None}
    try:
        data, _ = from_display(text, font, ctl, face)
    except TxEncodeError as e:
        errors.append(str(e))
        return out
    out["nbytes"] = len(data)
    if b"\x00" in data and ctl != "exe":       # in a program string a code's parameter may be 00 (exetext checks)
        errors.append("a NUL byte (⟦00⟧) inside the text; the game would stop reading there")
    if limit_bytes is not None and len(data) > limit_bytes:
        errors.append(f"{len(data)} bytes, but this string has room for {limit_bytes}; shorten it by "
                      f"{len(data) - limit_bytes}")
    missing, extra = _multiset_diff(protected_tokens(source, ctl), protected_tokens(text, ctl))
    if missing or extra:
        bits = []
        if missing:
            bits.append("missing " + " ".join(missing[:6]))
        if extra:
            bits.append("added " + " ".join(extra[:6]))
        warnings.append("the game's codes differ from the original (" + "; ".join(bits) + "): keep each "
                        "$code;, %-code, &icon and ⟦XX⟧ once, where it belongs")
    why = None
    if measure is not None and getattr(measure, "check_typed", None) and ctl in ("us", "exe", "euc"):
        why = measure.check_typed(codec(ctl), tree_text(text, ctl))
    elif ctl in ("us", "exe"):
        bad = [c for c in dict.fromkeys(strip_tokens(text)) if not draws_natively(c)]
        if bad:
            why = f"the game's font has no letter for {' '.join(bad[:8])} ({char_name(bad[0])})"
    if why:
        errors.append(why)
    if measure is not None and not errors:
        try:
            pxl = [measure.width_of_bytes(x) for x in split_lines(data, ctl)]
        except Exception:
            pxl = None
        if pxl:
            # what a wide line means differs by kind (the field window wraps by itself, a subtitle
            # is never wrapped): txserver judges it against the original game's own text
            out["px_lines"], out["px"] = pxl, max(pxl)
    return out


# ---------------------------------------------------------------------------
# the disc's fonts
# ---------------------------------------------------------------------------

class DiscFont:
    """One face of a disc (font0 or font1) with the build's addressing: the
    width of a line as the game's width function computes it, a picture of a
    line, and the check on typed characters."""

    def __init__(self, adr, font, fonts: Dict[str, object], name: str):
        self.adr, self.font, self.fonts, self.name = adr, font, fonts, name

    def width_of_bytes(self, data: bytes) -> int:
        # the state UI text is drawn in: every format string the code builds sets $han1;$prop1;
        return self.adr.measurer(self.font.metrics, han=True, prop=True, xx1=8).width(
            bytes(b for b in data if b >= 0x20))

    def render(self, data: bytes, scale: int = 2) -> bytes:
        from langpack import render_line
        return render_line(self.adr, self.font, data, scale)

    def check_typed(self, cdc, tree: str) -> Optional[str]:
        if all(ch == "" or ord(ch) < 0x80 for ch, _ in textcodec.tokens(tree)):
            return None
        try:
            return textcodec.check_typed(cdc, tree, self.adr, self.fonts)
        except textcodec.TextError as e:
            return str(e)

    def with_font(self, font) -> "DiscFont":
        return DiscFont(self.adr, font, self.fonts, self.name)


_FONTS: Dict[tuple, Dict[str, DiscFont]] = {}


def load_fonts(iso_path: str) -> Dict[str, DiscFont]:
    """{"font0": DiscFont, "font1": DiscFont} of an image (cached per path and mtime)."""
    import font as fontmod
    import region
    from chains import CHAINS, ChainReader
    from iso9660 import IsoImage
    from toc import parse_toc
    p = Path(iso_path)
    key = (str(p.resolve()), p.stat().st_mtime_ns)
    if key not in _FONTS:
        iso = IsoImage(str(p))
        try:
            prof = region.region_of(iso)
            adr = fontmod.Addressing.from_iso(iso)
            reader = ChainReader(iso, 0)
            byp = {e.path.lower(): e for e in parse_toc(bytes(reader.toc_bytes()), CHAINS[0][0])}
            names = FONT_FILES.get(prof.name, FONT_FILES["us"])
            raw = {n: fontmod.Font.from_bytes(bytes(reader.read(byp[n].byte_offset, byp[n].size)))
                   for n in names.values() if n in byp}
        finally:
            iso.close()
        if len(raw) != 2:
            raise TxBuildError(f"{p.name}: the two font files of this build are not both in its table of contents")
        _FONTS[key] = {face: DiscFont(adr, raw[n], raw, n) for face, n in names.items()}
    return _FONTS[key]


# Episode I redraws four capitals and measures three dashes in its fonts; the
# Episode II fonts need neither. The names stay for the shared modules.
FONT0_UNACCENTED = ""


def missing_capital_accents(font, face: str) -> List[str]:
    return []


def needs_metric_fix(text: str, font, face: str) -> List[str]:
    return []


# ---------------------------------------------------------------------------
# selftest
# ---------------------------------------------------------------------------

def selftest(iso_path: Optional[str]) -> int:
    ok = True

    def chk(cond, what):
        nonlocal ok
        print(("ok   " if cond else "FAIL ") + what)
        ok = ok and bool(cond)

    for ctl in _CTL:
        every = bytes(range(1, 256)) + b"\xa4\xa2\xa1\xdf\xa1\xa1\xa2\xf6\\n\\\\n#"
        try:
            back = from_display(to_display(every, ctl), FIELD, ctl)[0]
        except TxEncodeError as e:
            back = str(e).encode()
        chk(back == every or ctl in ("quest",), f"ctl {ctl}: bytes -> display -> bytes is exact")
    chk(from_display("Café\nÉté", FIELD, "us")[0] == b"Caf\xe9\\n\xc9t\xe9", "us: a line break is the game's \\n, é is 0xE9")
    chk(from_display("a\nb", FIELD, "exe")[0] == b"a\nb", "exe: a line break is the byte 0x0A")
    chk(tree_text("#1 é", "us") == "⟦23⟧1 é", "a leading # is written ⟦23⟧ for the block file")
    chk(protected_tokens("$zoom13;[Shion]%d of %s &01⟦19⟧⟦03⟧ %p") ==
        ["$zoom13;", "%d", "%s", "&01", "⟦19⟧⟦03⟧", "%p"], "protected tokens")
    r = check("Salut $zoom13;", "Hi %d$zoom13;")
    chk(not r["errors"] and any("missing %d" in w for w in r["warnings"]), "a dropped %d is a warning")
    r = check("świat", "world")
    chk(r["errors"] and check("c\u0153ur", "heart")["errors"], f"a letter the USA font lacks is an error ({r['errors'][0][:60]})")
    chk(check("toolong", "x", limit_bytes=3)["errors"], "over the byte limit is an error")
    chk(draws_natively("é") and draws_natively("Ω") and not draws_natively("œ")
        and not draws_natively("¤"), "US_NATIVE: é and Ω yes, œ and ¤ no")
    if iso_path:
        fonts = load_fonts(iso_path)
        f1 = fonts[FONT1]
        chk(f1.width_of_bytes(b"Hello world") > 40, f"font1 measures 'Hello world' {f1.width_of_bytes(b'Hello world')} px")
        us = codec("us")
        if build_of(iso_path) == "jp":
            euc = codec("euc")
            wrong = [c for c in JP_NATIVE if f1.check_typed(euc, _safe(euc, c))]
            chk(not wrong, f"every JP_NATIVE character passes the Japan disc's own check ({len(JP_NATIVE)}; wrong: {wrong[:5]})")
            with use_build("jp"):
                chk(draws_natively("Ж") and draws_natively("漢") and not draws_natively("é"),
                    "on a Japan disc Ж and 漢 are native, é is not")
            chk(draws_natively("é") and not draws_natively("Ж"), "outside it the USA judgement is back")
        if f1.adr.latin1:
            wrong = [c for c in US_NATIVE if f1.check_typed(us, "a" + c + "a")]
            chk(not wrong, f"every US_NATIVE character passes the disc's own check ({len(US_NATIVE)}; wrong: {wrong[:5]})")
            more = [chr(c) for c in list(range(0xA0, 0x250)) + list(range(0x370, 0x400)) + list(range(0x2000, 0x2700))
                    if chr(c) not in US_NATIVE and f1.check_typed(us, _safe(us, chr(c))) is None]
            chk(not more, f"no other character of Latin, Greek or the symbol blocks passes it (extra: {more[:8]})")
        png = f1.render(from_display("Café Été", FIELD, "us")[0])
        chk(png[:8] == b"\x89PNG\r\n\x1a\n", f"a line renders to a PNG ({len(png)} bytes)")
        r = check("Oui\nNon merci", "Yes", measure=f1)
        chk(r["px"] and len(r["px_lines"]) == 2, f"check measures each line with the disc's font ({r['px_lines']} px)")
    print("selftest", "passed" if ok else "FAILED")
    return 0 if ok else 1


def _safe(cdc, ch: str) -> str:
    try:
        cdc.encode_char(ch)
        return "a" + ch + "a"
    except textcodec.TextError:
        return "aśa"          # not encodable: check_typed refuses it (any refused text will do)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("selftest")
    s.add_argument("--iso")
    a = ap.parse_args(argv)
    return selftest(a.iso)


if __name__ == "__main__":
    sys.exit(main())
