"""AI 加強功能（選用）的準備工作：看 Ollama 裝了沒、開了沒，並在程式裡直接下載 AI 模型。
Ollama 和模型都裝在使用者自己的電腦上，分析不會上傳。沒裝也完全不影響一般字幕。"""
import json
import os
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from .speech_core import OLLAMA, installed_models

SITE = "https://ollama.com/download"
# (模型, 選單說明)。第一個是推薦；只有這裡列的會自動使用，其他裝好的要自己選
MODELS = [("qwen3-vl:8b-instruct", "推薦：比較準，下載約 6.2GB，顯示卡 8GB 以上"),
          ("qwen3.5:4b", "較小：下載約 3.4GB，顯示卡 6GB 可用，準確度較低")]
AUTO = [m for m, _ in MODELS] + ["qwen3-vl:4b-instruct"]


def pick_model(names, want=""):
    """使用者選的優先，否則挑測試過的模型。不帶 -instruct 的 qwen3-vl 是思考版，會回空白"""
    if want in names:
        return want
    return next((k for k in AUTO if k in names), "")


def selectable(names):
    return [n for n in names if "instruct" in n or "qwen3.5" in n]


def app_path():
    """已安裝但沒開啟時，用來幫使用者打開 Ollama"""
    if sys.platform == "win32":
        p = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama app.exe"
        return p if p.exists() else None
    if sys.platform == "darwin":
        p = Path("/Applications/Ollama.app")
        return p if p.exists() else None
    return None


def launch():
    p = app_path()
    if p:
        subprocess.Popen(["open", str(p)] if sys.platform == "darwin" else [str(p)], close_fds=True)


class Setup(QObject):
    """state：checking 檢查中／missing 沒裝／off 裝了沒開／nomodel 沒模型／ready 可以用"""
    changed = Signal()

    def __init__(self, cfg):
        super().__init__()
        self.cfg, self.state, self.names, self.model = cfg, "checking", [], ""
        self.pulling, self.error, self.done, self.total = "", "", 0, 0
        self._cancel = self._busy = self._again = False

    def refresh(self):
        """背景檢查，不卡畫面"""
        self._again = True                      # 檢查到一半又按一次：查完再查一次，才是最新的
        if self._busy:
            return
        self._busy = True

        def run():
            try:
                while self._again:
                    self._again = False
                    self.check()
            finally:
                self._busy = False
                self.changed.emit()
        threading.Thread(target=run, daemon=True, name="ollama-check").start()

    def check(self):
        names = installed_models()
        self.names = names or []
        self.model = pick_model(self.names, self.cfg["insight_model"])
        self.state = ("ready" if self.model else "nomodel" if names is not None else "off" if app_path() else "missing")

    def cancel(self):
        self._cancel = True

    def pull(self, name):
        """下載模型；中斷後再按一次會接續（Ollama 會記得下載到哪）"""
        if self.pulling:
            return
        self.pulling, self.error, self.done, self.total, self._cancel = name, "", 0, 0, False
        self.changed.emit()

        def run():
            try:
                self._pull(name)
            except Exception as e:
                self.error = str(e)[:120]
            self.pulling = ""
            try:
                self.check()
            finally:
                self.changed.emit()
        threading.Thread(target=run, daemon=True, name="ollama-pull").start()

    def _pull(self, name):
        req = urllib.request.Request(OLLAMA + "/api/pull", data=json.dumps({"model": name, "stream": True}).encode(),
                                     headers={"Content-Type": "application/json"})
        parts, ok = {}, False
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=300) as r:
            for line in r:
                if self._cancel:
                    return
                d = json.loads(line or b"{}")
                if d.get("error"):
                    raise RuntimeError(d["error"])
                if d.get("digest") and d.get("total"):
                    parts[d["digest"]] = (d.get("completed") or 0, d["total"])
                    self.done, self.total = (sum(x[i] for x in parts.values()) for i in (0, 1))
                ok = ok or d.get("status") == "success"
        if not ok:
            raise RuntimeError("下載沒有完成，請再按一次（會接續下載）")

    def delete(self, name):
        """刪除 AI 模型，釋放硬碟空間"""
        def run():
            try:
                req = urllib.request.Request(OLLAMA + "/api/delete", data=json.dumps({"model": name}).encode(), method="DELETE",
                                             headers={"Content-Type": "application/json"})
                urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=60).close()
                self.error = ""
            except Exception as e:
                self.error = str(e)[:120]
            self.check()
            self.changed.emit()
        threading.Thread(target=run, daemon=True, name="ollama-delete").start()

    def text(self):
        if self.pulling:
            gb = lambda b: f"{b / 1e9:.1f}"
            pct = f"（{self.done * 100 // self.total}%）" if self.total else ""
            return f"下載 {self.pulling}… {gb(self.done)} / {gb(self.total)} GB{pct}" if self.total else f"準備下載 {self.pulling}…"
        if self.error:
            return f"AI 模型處理失敗：{self.error}（可以再按一次）"
        return {"checking": "檢查中…",
                "missing": "還沒安裝 Ollama（免費的本機 AI 程式）。① 按「安裝 Ollama」到官網下載安裝，② 裝好後回來按「重新檢查」。",
                "off": "Ollama 已安裝，但沒有開啟。",
                "nomodel": "Ollama 已開啟，還差 AI 模型。選一個按「下載」：",
                "ready": f"✔ AI 已就緒（{self.model}）"}[self.state]
