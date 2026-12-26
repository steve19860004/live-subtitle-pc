"""用真的 Ollama 測：程式內下載模型的進度、潤稿、重點（CI 的處理器很慢，只驗證流程和格式）"""
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PySide6.QtCore import QCoreApplication  # noqa: E402
from app import ollama, polish, s2t  # noqa: E402
from app.speech_core import SpeechPoints  # noqa: E402

app = QCoreApplication([])
cfg = {"local_tr": True, "insight_model": ""}
s = ollama.Setup(cfg)
s.check()
print("一開始：", s.state, s.text())
assert s.state == "nomodel", s.state
MODEL = "qwen3.5:4b"
s.pull(MODEL)
seen, last = set(), ""
while s.pulling:
    if s.total:
        seen.add(s.done * 100 // s.total)
    if s.text() != last and len(seen) % 20 == 0:
        last = s.text()
        print(last, flush=True)
    time.sleep(0.2)
time.sleep(1)
print("下載後：", s.state, s.text(), "進度樣本", len(seen))
assert s.state == "ready" and s.model == MODEL and len(seen) > 5, s.error

s2t.warm_up()
polish.TIMEOUT = 900
p = polish.Polisher(cfg)
while not p.enabled():
    time.sleep(0.2)
src = ["We want to build something that lasts,", "and about 120 million people already use it every day.", "I was completely blown away by that."]
t = time.time()
out = p.translate(src)
print(f"潤稿 {time.time() - t:.0f} 秒")
for a, b in zip(src, out):
    print("  ", a, "→", b)
assert out and len(out) == 3 and any(polish.usable(b, a) for a, b in zip(src, out))

sp = SpeechPoints(p.model)
for x in ("這台冷氣我自己家裡裝了三年，冷房效果我覺得很好。", "不過老實說室外機真的有點吵，晚上睡覺會聽到，這是它的缺點，介意的話就不要買這台。",
          "另外下個月原廠會漲價一成，所以想換的人可以先跟師傅問價錢。"):
    sp.add(x)
t = time.time()
print("重點：", sp.run(contra=False), f"{time.time() - t:.0f} 秒")
s.delete(MODEL)
time.sleep(5)
print("刪除後：", s.state)
assert s.state == "nomodel"
print("ollama ok")
os._exit(0)
