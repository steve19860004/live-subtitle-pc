"""選用功能「AI 重點」：把聽到的內容整理成重點＋真誠度，顯示在可拖曳的小框。

文字來源：
- 一般：直接用翻好的繁中字幕
- 從原始碼執行、而且另外裝了 faster-whisper：中文影片會用 Whisper large-v3-turbo（顯示卡）再聽一次，背景音樂下比較準
分析交給本機 Ollama。關閉時完全不載入任何東西，不影響字幕。"""
import collections
import html
import datetime
import os
import queue
import threading
import time
import traceback
import urllib.parse
import webbrowser
from importlib.util import find_spec

import numpy as np
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton,
                               QVBoxLayout, QWidget)

from . import s2t, transcript
from .ollama import pick_model
from .paths import DATA_DIR, TRANSCRIPT_DIR
from .speech_core import SpeechPoints, clean_speech, installed_models, summarize

LIGHT = {"高": "#6fdc8c", "中": "#ffc15e", "低": "#ff8a80", "無法判斷": "#b0b0b0"}
WHISPER = "large-v3-turbo"
TOO_SLOW = 40        # 分析一次超過這麼多秒，連續兩次就停，免得拖慢整台電腦


def log_error(where):
    try:
        with open(DATA_DIR / "insight_errors.log", "a", encoding="utf-8") as f:
            f.write(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {where}\n{traceback.format_exc()}\n")
    except Exception:
        pass


def add_cuda_path():
    try:
        import nvidia
        for base in list(nvidia.__path__):
            for sub in ("cublas", "cudnn"):
                d = os.path.join(base, sub, "bin")
                if os.path.isdir(d):
                    os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
                    os.add_dll_directory(d)
    except Exception:
        pass


class Ear:
    """用 Whisper 聽中文；不是中文就不出字（那種情況用翻好的字幕）"""

    def __init__(self, on_text, on_status):
        self.on_text, self.on_status = on_text, on_status
        self.q = queue.Queue(maxsize=600)
        self.running, self.paused, self.ok = True, False, False
        self.lang = ""                # 最近一段聽起來是什麼語言
        threading.Thread(target=self._run, daemon=True, name="insight-ear").start()

    def feed(self, x):
        if self.running and not self.paused:
            try:
                self.q.put_nowait(x)
            except queue.Full:
                pass

    def stop(self):
        self.running = False

    def _run(self):
        try:
            add_cuda_path()
            from faster_whisper import WhisperModel
            m = WhisperModel(WHISPER, device="cuda", compute_type="int8_float16")
            list(m.transcribe(np.zeros(16000, np.float32), beam_size=1, language="zh")[0])
        except Exception:
            log_error("Whisper 無法使用，改用字幕文字分析")
            self.on_status("這台電腦跑不動 Whisper，改用字幕文字來分析")
            return
        self.ok = True
        self.on_status("")
        buf = np.zeros(0, np.float32)
        other = skip = 0              # 連續幾段不是中文／接下來略過幾段
        while self.running:
            try:
                buf = np.concatenate([buf, self.q.get(timeout=0.3)])
            except queue.Empty:
                continue
            if len(buf) < 16000 * 5:
                continue
            rms = float(np.sqrt(np.mean(buf ** 2)))
            if len(buf) < 16000 * 12 and float(np.sqrt(np.mean(buf[-6400:] ** 2))) > 0.25 * rms:
                continue              # 等講話停頓再切，避免一句被切成兩半
            chunk, buf = buf, np.zeros(0, np.float32)
            if rms < 0.002:
                continue
            if skip:
                skip -= 1
                continue
            try:
                segs, info = m.transcribe(chunk, beam_size=5, vad_filter=True, condition_on_previous_text=False,
                                          initial_prompt="以下是繁體中文的句子，包含標點符號。" if self.lang == "zh" else None)
                if info.language_probability > 0.6:
                    self.lang = info.language
                if self.lang != "zh":
                    other += 1
                    skip = 4 if other >= 3 else 0      # 確定是外語就偶爾聽一下，把顯示卡讓給翻譯
                    continue
                other = 0
                t = "".join(g.text for g in segs if g.no_speech_prob < 0.6 and g.avg_logprob > -1.0
                            and g.compression_ratio < 2.4)
                t = clean_speech(s2t.ensure_tw(t.strip()))
                if t:
                    self.on_text(t)
            except Exception:
                log_error("Whisper 辨識錯誤")


class Insight(QObject):
    point = Signal(dict)
    status = Signal(str)

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.running = self.paused = False
        self.q = queue.Queue()
        self.ear = None
        self.file = None
        from .factcheck import Checker
        self.checker = Checker(cfg, log_error)

    def start(self, use_ear, session=None):
        """use_ear：有聲音可以聽；session：這次字幕紀錄檔（重點存在旁邊）"""
        self.stop()
        self.running, self.paused = True, False
        self.q = queue.Queue()
        self.file = (session or TRANSCRIPT_DIR / f"{datetime.datetime.now():%Y%m%d_%H%M%S}.tsv").with_suffix(".points")
        self.t0 = time.time()
        self.checker.reset()
        self.foreign = False          # 外語影片：文字是翻譯來的，不查前後矛盾
        self.ear = Ear(self.q.put, self.status.emit) if use_ear and find_spec("faster_whisper") else None
        threading.Thread(target=self._run, args=(self.q,), daemon=True, name="insight").start()

    def stop(self):
        self.running = False
        self.checker.reset()
        if self.ear:
            self.ear.stop()
            self.ear = None

    def pause(self, on):
        self.paused = on
        if self.ear:
            self.ear.paused = on

    def feed(self, x):
        if self.ear:
            self.ear.feed(x)

    def subtitle(self, zh, lang):
        """每一句講完的字幕。中文而且 Whisper 正常時不用（避免同一句算兩次）"""
        if not self.running or self.paused or not zh:
            return
        if self.ear and self.ear.ok and (lang == "zh" or self.ear.lang == "zh"):
            return
        self.foreign = lang != "zh"
        self.q.put(clean_speech(zh))

    def _run(self, q):
        names = installed_models()
        if names is None:
            self.status.emit("找不到 Ollama，請到設定的 ⑤ 看怎麼安裝或開啟")
            return
        model = pick_model(names, self.cfg["insight_model"])
        if not model:
            self.status.emit("還沒下載 AI 模型，請到設定的 ⑤ 下載")
            return
        sp, slow, first = SpeechPoints(model), 0, True
        self.status.emit(f"聆聽中…（{model}）")
        while self.running and q is self.q:
            try:
                x = q.get(timeout=0.5)
                sp.add(x)
                self._heard(x)
            except queue.Empty:
                pass
            if not sp.due():
                continue
            try:
                self.status.emit("整理重點中…")
                t = time.time()
                r = sp.run(contra=not self.foreign)
                if not (self.running and q is self.q):
                    return
                if r:
                    self._save(r)
                    self.point.emit(r)
                    self.checker.put(r, "\n".join(sp.batch), model, self.file, int(time.time() - self.t0))
                took = time.time() - t
                slow, first = (slow + 1 if took > TOO_SLOW and not first else 0), False      # 第一次包含載入模型，不算
                if slow >= 2:
                    self.running = False
                    self.status.emit("這台電腦跑 AI 太慢，已停止 AI 重點（字幕不受影響）")
                    return
                self.status.emit(f"聆聽中…（上次分析 {took:.1f} 秒）")
            except Exception as e:
                log_error("重點分析錯誤")
                self.status.emit(f"分析失敗：{str(e)[:60]}")

    def _heard(self, x):
        """存下 AI 實際聽到的文字，整場總結用（中文時比字幕準）"""
        if x:
            try:
                with open(self.file.with_suffix(".heard"), "a", encoding="utf-8") as f:
                    f.write(f"{int(time.time() - self.t0)}\t{x}\n")
            except Exception:
                log_error("聽寫存檔失敗")

    def _save(self, r):
        s = int(time.time() - self.t0)
        lv = "" if r["level"] == "無法判斷" else f"（真誠度：{r['level']}｜{r['reason']}｜原話：「{r['quote']}」）"
        try:
            with open(self.file, "a", encoding="utf-8") as f:
                f.write(f"[{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}] {r['point']}{lv}\n")
        except Exception:
            log_error("重點存檔失敗")


class Summary(QObject):
    """整場總結：背景執行，結果存成 <紀錄>.summary"""
    progress = Signal(str)
    done = Signal(str)

    def __init__(self, cfg):
        super().__init__()
        self.cfg, self.busy, self.cancel = cfg, False, False

    def start(self, session):
        if self.busy:
            return False
        self.busy, self.cancel = True, False
        threading.Thread(target=self._run, args=(session,), daemon=True, name="summary").start()
        return True

    def _run(self, f):
        try:
            text = self._make(f)
        except Exception as e:
            log_error("整場總結錯誤")
            text = f"總結失敗：{str(e)[:100]}"
        self.busy = False
        self.done.emit("" if self.cancel else text)

    def _make(self, f):
        names = installed_models()
        if names is None:
            return "這個功能需要免費的 Ollama。\n請到設定的 ⑤ 勾選「AI 重點」，照畫面上的步驟安裝，再回來按一次。"
        model = pick_model(names, self.cfg["insight_model"])
        if not model:
            return "還沒下載 AI 模型。請到設定的 ⑤ 勾選「AI 重點」，下載模型後再按一次。"
        entries = read_entries(f)
        if sum(len(x) for _, x in entries) < 80:
            return "這份紀錄太短，沒有可以總結的內容。"
        r = summarize(model, entries, stop=lambda: self.cancel,
                      progress=lambda i, n: self.progress.emit(f"AI 正在看第 {i + 1}／{n} 段…（再按一次取消）"))
        if r is None:
            return ""
        if not r["items"]:
            return "這場大多是閒聊或遊戲喊叫，沒有找到重要內容。"
        out = ([f"主要在講：{r['about']}", ""] if r["about"] else [])
        for t, p, q in r["items"]:
            out += [f"[{hms(t)}] {p}", f"　　原話：「{q}」"]
        text = "\n".join(out)
        f.with_suffix(".summary").write_text(text, encoding="utf-8")
        return text


def hms(s):
    return f"{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}"


def read_entries(f):
    """[(秒, 文字)]。中文用 AI 聽寫的版本；沒有或內容太少就用字幕"""
    sub = [(st // 1000, clean_speech(z or o)) for st, _, o, z in transcript.lines(f)]
    heard, h = [], f.with_suffix(".heard")
    if h.exists():
        for ln in h.read_text(encoding="utf-8").splitlines():
            t, _, x = ln.partition("\t")
            if t.isdigit() and x:
                heard.append((int(t), x))
    size = lambda e: sum(len(x) for _, x in e)
    return [e for e in (heard if size(heard) > 0.6 * size(sub) else sub) if e[1]]


class SummaryDialog(QDialog):
    def __init__(self, parent, title):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(560, 420)
        v = QVBoxLayout(self)
        self.text = QPlainTextEdit(readOnly=True)
        self.text.setStyleSheet("font-size:15px")
        v.addWidget(self.text)
        row = QHBoxLayout()
        row.addWidget(QPushButton("複製", clicked=lambda: QApplication.clipboard().setText(self.text.toPlainText())))
        row.addWidget(QPushButton("關閉", clicked=self.close))
        v.addLayout(row)


class InsightBox(QWidget):
    """置頂小框：重點、真誠度、原話，下面是前幾則"""

    def __init__(self, cfg):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.cfg, self._drag = cfg, None
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowOpacity(0.93)
        self.setFixedWidth(400)
        self.setStyleSheet("InsightBox{background:#1c1f24} QLabel{color:#fff;font-family:'Microsoft JhengHei UI'}"
                           "QPushButton{color:#aaa;border:none;font-size:15px} QPushButton:hover{color:#fff}")
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 8, 14, 12)
        v.setSpacing(4)
        row = QHBoxLayout()
        self.st = self._label("AI 重點準備中…", "color:#8f96a3;font-size:12px")
        row.addWidget(self.st, 1)
        self.check = QPushButton("🔍 查證", clicked=self.search)
        self.check.setStyleSheet("font-size:12px")
        self.check.setToolTip("用瀏覽器 Google 搜尋這則重點（按了才會把這句話送出去）")
        self.check.hide()
        row.addWidget(self.check)
        x = QPushButton("✕", clicked=self.hide)
        x.setToolTip("先收起來（有新重點會再出現；要關閉請到設定）")
        row.addWidget(x)
        v.addLayout(row)
        self.main = self._label("", "font-size:19px;font-weight:bold")
        self.lv = self._label("", "")
        self.quote = self._label("", "color:#c8ccd4;font-size:13px")
        self.fact = self._label("", "font-size:14px")
        self.fact.setTextFormat(Qt.RichText)
        self.fact.setOpenExternalLinks(True)
        self.old = self._label("", "color:#8f96a3;font-size:13px")
        for w in (self.main, self.lv, self.quote, self.fact, self.old):
            v.addWidget(w)
            w.hide()
        self.past = collections.deque(maxlen=3)

    def _label(self, t, css):
        w = QLabel(t, wordWrap=True)
        w.setTextFormat(Qt.PlainText)
        w.setStyleSheet(css)
        return w

    def search(self):
        webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(self.main.text()))

    def begin(self):
        self.past.clear()
        self.check.hide()
        for w in (self.main, self.lv, self.quote, self.fact, self.old):
            w.setText("")
            w.hide()
        self.place()
        self.show()

    def place(self):
        from PySide6.QtGui import QGuiApplication
        g = QGuiApplication.primaryScreen().availableGeometry()
        p = self.cfg.get("insight_pos") or [g.right() - 420, g.top() + 40]
        inside = any(s.availableGeometry().contains(p[0] + 40, p[1] + 20) for s in QGuiApplication.screens())
        self.move(*(p if inside else [g.right() - 420, g.top() + 40]))
        self.adjustSize()

    def hide_from_capture(self, on):
        """讀畫面字幕模式：讓小框不被截圖拍到，才不會把自己的字當成影片字幕"""
        try:
            import ctypes
            ctypes.windll.user32.SetWindowDisplayAffinity(int(self.winId()), 0x11 if on else 0)
        except Exception:
            pass

    def set_status(self, t):
        if t:
            self.st.setText("AI 重點｜" + t)

    def checking(self, r):
        if r["point"] == self.main.text():
            self._fact('<span style="color:#8f96a3">🔎 查證中…</span>')

    def checked(self, x):
        """查證結果。已經換下一則重點時，標明是哪個說法"""
        mine, v = x["point"] == self.main.text(), x["verdict"]
        if not v:
            if mine:
                self._fact("")
            return
        if v == "查不到":                      # 大多數都查不到，縮成一行小字，不要洗版（完整內容在匯出的 TXT）
            if mine:
                self._fact('<span style="color:#6f7683;font-size:12px">查不到公開資料佐證</span>')
            return
        e, d = html.escape, x["doc"]
        mark, color = {"有根據": ("✔", "#6fd08c"), "與資料不符": ("✘", "#ff8a80")}.get(v, ("？", "#c8ccd4"))
        t = f'<span style="color:{color}"><b>{mark} 查證：{v}</b></span>　「{e(x["claim"])}」<br>{e(x["why"])}'
        if d:
            t += f'<br><a style="color:#8ab4f8" href="{e(d["url"], quote=True)}">來源：{e(d["site"])} {e(d["date"])}</a>'
        self._fact(t)

    def _fact(self, t):
        self.fact.setText(t)
        self.fact.setVisible(bool(t))
        self.adjustSize()

    def add(self, r):
        if self.main.text():
            self.past.appendleft(self.main.text())
        known = r["level"] != "無法判斷"
        for w, t in ((self.main, r["point"]),
                     (self.lv, f"真誠度：{r['level']}　{r['reason']}" if known else ""),
                     (self.quote, f"原話：「{r['quote']}」" if r["quote"] else ""),
                     (self.old, "\n".join("・" + x for x in self.past))):
            w.setText(t)
            w.setVisible(bool(t))
        self.check.show()
        self.fact.hide()
        self.lv.setStyleSheet(f"color:{LIGHT[r['level']]};font-size:14px;font-weight:bold")
        self.adjustSize()
        self.show()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            self.cfg.set("insight_pos", [self.x(), self.y()])
