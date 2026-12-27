"""NLLB-200（CTranslate2 int8）電腦上離線翻譯：20 多種語言 → 繁體中文，再轉台灣用語。"""
import re
import threading
from collections import OrderedDict

from . import models, s2t

NLLB = {
    "en": "eng_Latn", "ja": "jpn_Jpan", "ko": "kor_Hang",
    "fr": "fra_Latn", "de": "deu_Latn", "es": "spa_Latn", "pt": "por_Latn", "it": "ita_Latn",
    "ru": "rus_Cyrl", "uk": "ukr_Cyrl", "pl": "pol_Latn", "nl": "nld_Latn", "sv": "swe_Latn",
    "tr": "tur_Latn", "ar": "arb_Arab", "hi": "hin_Deva", "vi": "vie_Latn", "th": "tha_Thai",
    "id": "ind_Latn", "ms": "zsm_Latn", "tl": "tgl_Latn",
    # 其他 Whisper 認得、NLLB 也支援的常見語言
    "fa": "pes_Arab", "he": "heb_Hebr", "el": "ell_Grek", "cs": "ces_Latn", "hu": "hun_Latn",
    "ro": "ron_Latn", "da": "dan_Latn", "fi": "fin_Latn", "no": "nob_Latn", "bn": "ben_Beng",
    "ta": "tam_Taml", "ur": "urd_Arab", "my": "mya_Mymr", "km": "khm_Khmr", "lo": "lao_Laoo",
    "mn": "khk_Cyrl", "ne": "npi_Deva", "si": "sin_Sinh", "sw": "swh_Latn", "ca": "cat_Latn",
    "bg": "bul_Cyrl", "hr": "hrv_Latn", "sr": "srp_Cyrl", "sk": "slk_Latn",
}
NO_SPACE = {"ja", "zh", "th", "lo", "km", "my"}  # 不用空白分詞的語言


def lang_of(tag: str, text: str, setting: str) -> str:
    t = (tag or "").lower().strip("<|> ")
    if "zh" in t or "yue" in t:
        return "zh"
    if t in NLLB:
        return t
    if setting in ("zh", "yue", "nan"):
        return "zh"
    if setting not in ("auto", "multi"):
        return setting
    if any("぀" <= c <= "ヿ" for c in text):
        return "ja"
    if any("가" <= c <= "힯" for c in text):
        return "ko"
    if any("一" <= c <= "鿿" for c in text):
        return "zh"
    if any("Ѐ" <= c <= "ӿ" for c in text):
        return "ru"
    if any("؀" <= c <= "ۿ" for c in text):
        return "ar"
    if any("฀" <= c <= "๿" for c in text):
        return "th"
    if any("ऀ" <= c <= "ॿ" for c in text):
        return "hi"
    return "en"


_SENT = re.compile(r"(?<=[.!?。！？])\s*")
_CLAUSE = re.compile(r"(?<=[,，、;；])\s*")
_TRAIL = "。．.，,、；;：: "
_HALF = {",": "，", "?": "？", "!": "！", ";": "；", ":": "："}


def pieces(text: str, lang: str):
    """NLLB 遇到多句或長句容易漏翻：先按句號切，長句再按逗號切。回傳 [(片段, 後面接的標點)]"""
    out = []
    for sent in [x for x in _SENT.split(text.strip()) if x.strip()]:
        spaced = lang not in NO_SPACE and lang != "ko"
        n = len(sent.split()) if spaced else len(sent)
        parts = [x for x in _CLAUSE.split(sent) if x.strip()] if n > (14 if spaced else 26) else [sent]
        for i, p in enumerate(parts):
            out.append((p.strip(), "，" if i < len(parts) - 1 else "。"))
    return out


def fix_unknown(zh: str) -> str:
    """NLLB 不認得「赚、讶、镑」等字，會吐出 ⁇；能推測的補回來，其餘拿掉。
    （試過用 disable_unk 禁止輸出，雖然沒有 ⁇，但「賺錢」會變成「做一些錢」，反而更差）"""
    if "⁇" not in zh:
        return zh
    zh = re.sub(r"英\s*⁇", "英镑", re.sub(r"惊\s*⁇", "惊讶", zh))
    zh = re.sub(r"⁇(?=[^，。！？⁇]{0,8}[钱錢])", "赚", zh).replace("⁇", "")
    return re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff，。！？,!?])", "", zh)


FILLER = re.compile(r"^(and|but|so|now|was|were|is|are|the|a|an|or|then|well|oh|ok|okay|um+|uh+|hmm+|yeah|like|that|to|of|you know|i mean)?[\s.。,，!?…]*$", re.I)


# 很短的一聲雜音被聽成「I.」「1en」「En」，翻出來會變成「我是這樣的」；只有連接詞的碎句也沒有意義
JUNK = re.compile(r"^(i|\d+(en|an|un|in|em|m|n)|en|em|un|mm+|ah|eh|er|h+m+)[\s.。,，]*$", re.I)
GLUE = re.compile(r"^(?:(?:and|but|so|or|then|well|oh|ok|okay|um+|uh+|hmm+|like|the|a|to|of|because|you know|i mean)\b[\s,.，。…]*){2,3}$", re.I)


def is_filler(text: str, lang: str) -> bool:
    """「And.」「Was.」這種落單的碎字，硬翻只會翻錯"""
    t = text.strip()
    return lang == "en" and bool(FILLER.match(t) or JUNK.match(t) or GLUE.match(t))


def too_short(text: str, lang: str) -> bool:
    """講到一半、只有一兩個字的即時字幕：這時硬翻幾乎都是錯的，等多一點字再翻"""
    t = text.strip(" .。,，?？!！…")
    return len(t.split()) < 3 if lang not in NO_SPACE and lang != "ko" else len(t) < 4 and lang != "zh"


DANGLING = set("""and the a an of to that is are was were be been with for in on at by our your my his her their its we i you he she
they it who which because so but or from if when how as can will would could should into about than then whether while this these those
not just very really have has had do does did it's we're i'm i've we've you're they're there's let's think say said says like""".split())


class Joiner:
    """講話停頓一下就會被切成碎句（We want. / America's.）。先湊成像樣的一句再交給 AI 潤稿"""

    def __init__(self):
        self.parts, self.lang, self.last = [], "", 0.0

    def add(self, text, zh, at, lang, now):
        self.parts.append((text, zh, at))
        self.lang, self.last = lang, now

    def shown(self):
        """這幾段已經各自翻好顯示過了（AI 潤稿模式）"""
        return any(p[1] for p in self.parts)

    def words(self):
        t = " ".join(p[0] for p in self.parts)
        return len(t.split()) if self.lang not in NO_SPACE and self.lang != "ko" else len(re.sub(r"[\W_]", "", t)) / 2

    def preview(self, more=""):
        """湊到一半的句子＋正在講的這段（只給畫面看，不會記下來）"""
        gap = "" if self.lang in NO_SPACE else " "
        ps = [p[0].strip() for p in self.parts] + ([more.strip()] if more.strip() else [])
        return gap.join(p if i == len(ps) - 1 else p.rstrip(".") for i, p in enumerate(ps))

    def ready(self, now, speaking=False):
        """speaking＝對方已經開口講下一段：不算停頓，等那一段講完再一起翻"""
        if not self.parts:
            return False
        n, tail = self.words(), self.parts[-1][0].strip()
        w = re.sub(r"[^a-z']", "", tail.lower().split()[-1]) if tail.split() else ""
        whole = n >= 7 and not (self.lang == "en" and w in DANGLING) or (n >= 3 and tail[-1:] in "?？!！")
        return whole or n >= 24 or now - self.last > (9 if speaking else 2.2)

    def take(self):
        ps, self.parts = self.parts, []
        if self.lang in NO_SPACE:
            text = "".join(p[0] for p in ps)
        else:
            text = " ".join(p[0].strip().rstrip("." if i < len(ps) - 1 else "") for i, p in enumerate(ps))
        ats = [p[2] for p in ps if p[2]]
        at = (ats[0][0], ats[0][1], ats[-1][2]) if ats else None
        zh = "，".join(p[1].strip("，。 ") for p in ps if p[1])
        return text, zh, at, self.lang


class Stabilizer:
    """防跳字：「講到一半」的翻譯每次都會重翻，前面的字常常換來換去。
    新翻譯只是往後接就直接顯示；想改掉已經顯示的字，要連續兩次都這樣翻才換（最多慢一輪）。
    中文沒有空格，所以一個字一個字比，不像英文可以用單字比。"""

    def __init__(self):
        self.reset()

    def reset(self):
        self.shown = self.prev = ""

    @staticmethod
    def same(a, b):
        n = 0
        for x, y in zip(a, b):
            if x != y:
                break
            n += 1
        return n

    def update(self, zh):
        prev, self.prev = self.prev, zh
        at = self.same(self.shown, zh)
        if at >= len(self.shown) or self.same(prev, zh) > at:     # 只是變長，或上一次也這樣翻
            self.shown = zh
        return self.shown


class LangGuard:
    """整段都是韓文，突然冒出兩三個字的日文，幾乎都是語言判斷錯誤：略過。真的換語言時，長句或連續兩句就會放行"""

    def __init__(self):
        self.recent, self.odd = [], 0

    def misheard(self, text, lang):
        main = max(set(self.recent), key=self.recent.count) if len(self.recent) >= 4 else None
        short = len(re.sub(r"[\W_]", "", text)) < 7 and lang in ("ja", "ko", "zh")
        if main and lang != main and self.recent.count(main) >= 4 and short and not self.odd:
            self.odd = 1
            return True
        self.odd = 0
        self.recent = (self.recent + [lang])[-6:]
        return False


def tidy(zh: str) -> str:
    zh = fix_unknown(zh).strip().strip(_TRAIL)
    zh = "".join(_HALF.get(c, c) for c in zh)
    return re.sub(r"(?<=[\u4e00-\u9fff])\.(?=[\u4e00-\u9fff])", "。", zh)


class Translator:
    def __init__(self):
        self._tr = None
        self._sp = None
        self._lock = threading.Lock()
        self._done = OrderedDict()      # 翻過的片段：句子越講越長時，前面講完的不用重翻，字也不會變

    def load(self):
        import ctranslate2
        import sentencepiece as spm
        d = models.group_dir("mt")
        self._sp = spm.SentencePieceProcessor(model_file=str(d / "sentencepiece.bpe.model"))
        self._tr = ctranslate2.Translator(str(d), device="cpu", compute_type="int8",
                                          inter_threads=1, intra_threads=4)
        s2t.warm_up()

    def translate(self, text: str, lang: str) -> str:
        if lang == "zh":
            return s2t.convert(text)
        src = NLLB.get(lang, "eng_Latn")
        ps = pieces(text, lang)
        if not ps:
            return ""
        with self._lock:
            todo = list(dict.fromkeys(p for p, _ in ps if (src, p) not in self._done))
            if todo:
                batch = [[src] + self._sp.encode(p, out_type=str) + ["</s>"] for p in todo]
                # 實測：NLLB 輸出「簡體」比直接輸出繁體完整很多（繁體常漏翻），所以先翻簡體再轉台灣繁體
                r = self._tr.translate_batch(batch, target_prefix=[["zho_Hans"]] * len(batch), beam_size=4,
                                             max_decoding_length=160, repetition_penalty=1.1)
                for p, x in zip(todo, r):
                    self._done[(src, p)] = tidy(self._sp.decode(x.hypotheses[0][1:]))
            outs = [self._done[(src, p)] for p, _ in ps]
            for p, _ in ps:
                self._done.move_to_end((src, p))
            while len(self._done) > 300:
                self._done.popitem(last=False)
        zh = "".join(o + ("" if o[-1] in "？！" else sep) for o, (_, sep) in zip(outs, ps) if o).rstrip("。，")
        return s2t.convert(zh)
