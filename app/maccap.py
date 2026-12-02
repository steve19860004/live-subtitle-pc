"""macOS：用內附的 maccap（Core Audio process tap，macOS 14.2 以上）錄電腦正在播放的聲音。

maccap all              錄整台電腦
maccap app <bundleID>   只錄某個程式（含它的 Helper 子程式，例如瀏覽器分頁）
stdout 是單聲道 float32，stderr 第一行是「ok <取樣率>」。結束碼 3＝要錄的程式換了行程，重新啟動即可。
"""
import subprocess
import threading
import time

import numpy as np

from .audio import Resampler
from .paths import asset


def audio_apps():
    """目前正在出聲的程式：[(bundleID, 顯示名稱)]"""
    apps = []
    try:
        out = subprocess.run([asset("maccap"), "list"], capture_output=True, timeout=5).stdout.decode("utf-8", "ignore")
        for line in out.splitlines():
            if "\t" in line:
                bid, name = line.split("\t", 1)
                if bid and all(bid != a[0] for a in apps):
                    apps.append((bid, name.strip() or bid))
    except Exception:
        pass
    return sorted(apps, key=lambda a: a[1].lower())


class MacCapture:
    """on_chunk(samples: np.ndarray float32 16kHz) 約每 0.1 秒呼叫一次。app_id 為空字串＝整台電腦。"""

    def __init__(self, on_chunk, on_error=None, app_id=""):
        self.on_chunk = on_chunk
        self.on_error = on_error or (lambda m: None)
        self.app_id = app_id
        self.running = False
        self.proc = None

    def start(self):
        self.running = True
        threading.Thread(target=self._run, daemon=True, name="maccap").start()

    def stop(self):
        self.running = False
        p = self.proc
        if p and p.poll() is None:
            try:
                p.terminate()  # 讓 maccap 自己拆掉錄音裝置
            except Exception:
                pass

    def _run(self):
        warned_missing = False
        while self.running:
            args = [asset("maccap")] + (["app", self.app_id] if self.app_id else ["all"])
            try:
                # stdin 用管線：這個程式結束時 maccap 會自己跟著結束
                self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            except Exception as e:
                self.on_error(f"無法啟動錄音（{e}）")
                return
            first = self.proc.stderr.readline().decode("utf-8", "ignore").strip()
            if not first.startswith("ok"):
                err = first or (self.proc.stderr.read() or b"").decode("utf-8", "ignore").strip()
                self.proc.wait()
                if not self.running:
                    return
                if self.app_id and "找不到" in err:
                    if not warned_missing:
                        warned_missing = True
                        self.on_error("還沒聽到這個程式的聲音，讓它開始播放後就會開始翻譯")
                else:
                    self.on_error(f"擷取聲音失敗：{err or '未知錯誤'}")
                time.sleep(2)
                continue
            warned_missing = False
            rate = int(first.split()[1]) if len(first.split()) > 1 else 48000
            rs = Resampler(rate)
            block = rate // 10 * 4  # 0.1 秒
            got_sound = False
            t0 = time.time()
            while self.running:
                data = self.proc.stdout.read(block)
                if not data:
                    break
                x = np.frombuffer(data[: len(data) // 4 * 4], dtype="<f4")
                if not got_sound:
                    if np.abs(x).max(initial=0) > 1e-4:
                        got_sound = True
                    elif time.time() - t0 > 20 and not self.app_id:
                        got_sound = True  # 只提醒一次
                        self.on_error("錄到的都是靜音：請到「系統設定 → 隱私權與安全性 → 螢幕與系統錄音」"
                                      "允許本程式的「僅限系統錄音」，或確認電腦正在播放聲音")
                self.on_chunk(rs(x.astype(np.float32)))
            if not self.running:
                return
            self.proc.wait()
            time.sleep(0.3)  # 程式換了行程或錄音中斷：重新接上
