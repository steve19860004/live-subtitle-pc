"""電腦上離線翻譯 → 台灣繁體中文。

macOS 26 以上優先用系統內建的 Apple 翻譯（mactr）；其他系統、或 Apple 不支援的語言，用 NLLB-200（CTranslate2 int8）。"""
import re
import threading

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


# NLLB 的中文字典缺「镑」等少數字：想寫這些字時會輸出未知字（解碼成「⁇」）。
# 禁止輸出未知字後，「英镑」有時會變成「英 ??」，在這裡補回來；其他殘留的「⁇」直接拿掉。
_POUND = re.compile(r"英\s*(?:⁇\s*|\?\s*\?|？\s*？)")
_UNK = re.compile(r"\s*⁇\s*")


def fix_unk(zh: str) -> str:
    return _UNK.sub("", _POUND.sub("英鎊", zh))


def tidy(zh: str) -> str:
    zh = fix_unk(zh)
    zh = zh.strip().strip(_TRAIL)
    zh = "".join(_HALF.get(c, c) for c in zh)
    return re.sub(r"(?<=[\u4e00-\u9fff])\.(?=[\u4e00-\u9fff])", "。", zh)


class AppleTranslator:
    """macOS 26 以上：用內附的 mactr 呼叫系統內建的 Apple 翻譯（離線、品質比 NLLB 好）。
    只翻「語言包已安裝」的來源語言；其他情況回傳 None，由呼叫端改用 NLLB。"""

    ALIAS = {"no": "nb"}  # 本程式的語言代碼 → Apple 的代碼
    TIMEOUT = 10          # 秒：mactr 沒回應就重啟，這一句改用 NLLB

    def __init__(self):
        self.langs = set()
        self.proc = None
        self.lines = None
        self._lock = threading.Lock()

    def load(self) -> bool:
        import os
        import subprocess
        from .paths import asset
        exe = asset("mactr")
        if not os.access(exe, os.X_OK):
            return False
        try:
            r = subprocess.run([exe, "langs"], capture_output=True, timeout=20)
        except Exception:
            return False
        if r.returncode != 0:
            return False  # 例如 macOS 26 以前的系統
        self.langs = {ln.split("\t")[0] for ln in r.stdout.decode("utf-8", "ignore").splitlines()
                      if ln.endswith("\tinstalled")}
        return bool(self.langs) and self._start()

    def _start(self) -> bool:
        import json
        import queue
        import subprocess
        from .paths import asset
        self.proc = subprocess.Popen([asset("mactr"), "serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL)
        self.lines = queue.Queue()
        proc, q = self.proc, self.lines

        def reader():  # 另一個執行緒讀回應，主流程才能設逾時
            for raw in proc.stdout:
                q.put(raw)
            q.put(None)
        threading.Thread(target=reader, daemon=True, name="mactr").start()
        try:
            return bool(json.loads(q.get(timeout=self.TIMEOUT)).get("ready"))
        except Exception:
            self.close()
            return False

    def close(self):
        if self.proc:
            try:
                self.proc.kill()
            except Exception:
                pass
        self.proc = None

    def supports(self, lang: str) -> bool:
        return self.ALIAS.get(lang, lang) in self.langs

    def translate(self, text: str, lang: str):
        import json
        import queue
        with self._lock:
            if self.proc is None or self.proc.poll() is not None:
                if not self._start():
                    return None
            req = json.dumps({"src": self.ALIAS.get(lang, lang), "text": text}, ensure_ascii=False) + "\n"
            try:
                self.proc.stdin.write(req.encode("utf-8"))
                self.proc.stdin.flush()
                raw = self.lines.get(timeout=self.TIMEOUT)
            except (OSError, queue.Empty):
                self.close()  # 卡住或掛掉：下一句重新啟動
                return None
            if raw is None:
                self.close()
                return None
            try:
                r = json.loads(raw)
            except ValueError:
                return None
            return r.get("text") if r.get("ok") else None


class Translator:
    def __init__(self):
        self._tr = None
        self._sp = None
        self._lock = threading.Lock()
        self._apple = None

    def load(self):
        import sys
        if sys.platform == "darwin":
            a = AppleTranslator()
            if a.load():
                self._apple = a
        if self._apple is None:  # 有 Apple 翻譯時，NLLB 等到第一次需要才載入（省約 1.3GB 記憶體）
            self._load_nllb()
        s2t.warm_up()

    def _load_nllb(self):
        import ctranslate2
        import sentencepiece as spm
        d = models.group_dir("mt")
        self._sp = spm.SentencePieceProcessor(model_file=str(d / "sentencepiece.bpe.model"))
        self._tr = ctranslate2.Translator(str(d), device="cpu", compute_type="int8",
                                          inter_threads=1, intra_threads=4)

    @property
    def engine(self) -> str:
        return "apple" if self._apple else "nllb"

    def translate(self, text: str, lang: str) -> str:
        if lang == "zh":
            return s2t.convert(text)
        if self._apple and self._apple.supports(lang) and text.strip():
            zh = self._apple.translate(text, lang)
            if zh:
                # 和 NLLB 一樣：句尾不留句號；再轉一次台灣用語（套用 custom.txt 等詞庫）
                return s2t.convert(zh.strip().rstrip("。，"))
        return self._translate_nllb(text, lang)

    def _translate_nllb(self, text: str, lang: str) -> str:
        src = NLLB.get(lang, "eng_Latn")
        ps = pieces(text, lang)
        if not ps:
            return ""
        with self._lock:
            if self._tr is None:
                self._load_nllb()
            batch = [[src] + self._sp.encode(p, out_type=str) + ["</s>"] for p, _ in ps]
            # 實測：NLLB 輸出「簡體」比直接輸出繁體完整很多（繁體常漏翻），所以先翻簡體再轉台灣繁體
            r = self._tr.translate_batch(batch, target_prefix=[["zho_Hans"]] * len(batch), beam_size=4,
                                         max_decoding_length=160, repetition_penalty=1.1,
                                         disable_unk=True)  # 不輸出未知字（會顯示成「⁇」）
            outs = [tidy(self._sp.decode(x.hypotheses[0][1:])) for x in r]
        zh = "".join(o + ("" if o[-1] in "？！" else sep) for o, (_, sep) in zip(outs, ps) if o).rstrip("。，")
        return s2t.convert(zh)
