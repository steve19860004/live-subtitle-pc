"""英文大數字（million／billion）翻中文很容易差十倍：先算好對照給 AI，翻完再核對一次"""
import re

WORDS = dict(zip("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
                 "eighteen nineteen".split(), range(1, 20)))
WORDS.update(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10)))
WORDS.update(a=1, half=0.5)
SCALE = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}
_W = "|".join(sorted(WORDS, key=len, reverse=True))
_EN = re.compile(rf"(?<![\w.])(\d[\d,]*(?:\.\d+)?|(?:{_W})(?:[ -](?:{_W}))?)(\s+hundred)?[\s-]+(thousand|million|billion|trillion)\b", re.I)
_CN = {c: i for i, c in enumerate("零一二三四五六七八九")} | {"兩": 2, "〇": 0}
_ZH = re.compile(r"(\d[\d,]*(?:\.\d+)?|[零〇一二兩三四五六七八九十百千點]+)?\s*(半)?\s*([十百千]?[萬億兆])?")


def en_values(text):
    """[(原文片段, 數值)]"""
    out = []
    for m in _EN.finditer(text):
        n = m[1].lower().replace(",", "")
        v = float(n) if n[0].isdigit() else sum(WORDS[w] for w in re.split(r"[ -]", n))
        if n.startswith("half"):
            v = 0.5                               # half a million
        out.append((m[0].strip(), v * (100 if m[2] else 1) * SCALE[m[3].lower()]))
    return out


def _cn(s):
    if "點" in s:
        a, b = s.split("點", 1)
        return _cn(a) + sum(_CN.get(c, 0) / 10 ** (i + 1) for i, c in enumerate(b))
    total = cur = 0
    for c in s:
        if c in "十百千":
            total += (cur or 1) * {"十": 10, "百": 100, "千": 1000}[c]
            cur = 0
        else:
            cur = _CN.get(c, 0)
    return total + cur


def zh_values(text):
    """中文裡的數值；「一億兩千萬」會同時收進各段和相加的結果"""
    vals, run, end = [], 0.0, -1
    for m in _ZH.finditer(text):
        if not m[1]:
            continue
        s, u = m[1], m[3] or ""
        v = float(s.replace(",", "")) if s[0].isdigit() else _cn(s)
        for c in u:
            v *= {"十": 10, "百": 100, "千": 1000, "萬": 1e4, "億": 1e8, "兆": 1e12}[c]
        run = run + v if m.start() == end else v
        end = m.end()
        vals += [v, run]
    return vals


def zh_text(v):
    for name, k in (("兆", 1e12), ("億", 1e8), ("萬", 1e4)):
        if v >= k:
            return f"{v / k:g}{name}"
    return f"{v:g}"


# 「好幾萬」這類不精確的大數字：(英文, 給 AI 的說法, 中文裡要有, 不能有)
FUZZY = [(re.compile(rf"\b{a}\b", re.I), b, c, d) for a, b, c, d in (
    (r"hundreds of thousands", "數十萬", "十萬", ""), (r"tens of thousands", "數萬", "萬", "[十百千]萬"),
    (r"hundreds of millions", "數億", "億", "[十百千]億"), (r"tens of millions", "數千萬", "千萬", ""),
    (r"hundreds of billions", "數千億", "千億", ""), (r"tens of billions", "數百億", "百億", ""),
    (r"(?<!of )millions of|multi[- ]?million", "數百萬", "百萬", ""), (r"(?<!of )billions of|multi[- ]?billion", "數十億", "十億", ""),
    (r"(?<!of )trillions of|multi[- ]?trillion", "數兆", "兆", ""))]


def fuzzy(text):
    return [(m[0], b, c, d) for r, b, c, d in FUZZY for m in [r.search(text)] if m]


def hint(text):
    x = [(a, zh_text(v)) for a, v in en_values(text)] + [(a, b) for a, b, _, _ in fuzzy(text)]
    return "（數字：" + "、".join(f"{a} ＝ {b}" for a, b in x) + "）" if x else ""


def ok(orig, zh):
    for _, _, need, bad in fuzzy(orig):
        if need not in zh or (bad and re.search(bad, zh)):
            return False
    vals = zh_values(zh)
    return all(any(abs(z - v) <= v * 0.001 for z in vals) for _, v in en_values(orig))
