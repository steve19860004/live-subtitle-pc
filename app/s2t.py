"""簡體 → 台灣繁體（含台灣慣用詞）。字典取自 OpenCC（Apache 2.0），最長詞優先比對。"""
from .paths import asset

_dicts = None


def _load(name):
    m, mx = {}, 1
    with open(asset(name), encoding="utf-8") as f:
        for line in f:
            i = line.find("\t")
            if i > 0:
                k = line[:i]
                m[k] = line[i + 1:].rstrip("\n")
                mx = max(mx, len(k))
    return m, mx


def warm_up():
    global _dicts
    if _dicts is None:
        _dicts = (_load("s2t.txt"), _load("tw.txt"), _load("custom.txt"))


def _apply(d, s):
    m, mx = d
    out, i, n = [], 0, len(s)
    while i < n:
        for L in range(min(mx, n - i), 0, -1):
            v = m.get(s[i:i + L])
            if v is not None:
                out.append(v)
                i += L
                break
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


def convert(s: str) -> str:
    if not s:
        return s
    warm_up()
    st, tw, cu = _dicts
    return tidy_tw(_apply(cu, _apply(tw, _apply(st, s))))


def tidy_tw(s: str) -> str:
    """台灣寫法：羣→群、萬億→兆"""
    return s.replace("羣", "群").replace("萬億", "兆")


def ensure_tw(s: str) -> str:
    """AI 或 Whisper 的輸出多半已經是繁體；再轉一次會變成「演演算法」。有簡體字才整句轉"""
    try:
        s.encode("cp950")
        return tidy_tw(s)
    except UnicodeEncodeError:
        pass
    if any("\u4e00" <= c <= "\u9fff" and not _big5(c) for c in s):
        return convert(s).replace("演演算法", "演算法")
    return tidy_tw(s)


def _big5(c):
    try:
        c.encode("cp950")
        return True
    except UnicodeEncodeError:
        return False
