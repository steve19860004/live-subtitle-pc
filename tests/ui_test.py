"""不需要模型的介面與流程測試：假的 Ollama ＋ 假的翻譯，確認
1. 沒裝 Ollama 時和舊版一樣（字幕立刻存檔、不等 AI）  2. 有 Ollama 時會潤稿、整理重點、下載模型
3. 太慢會自動停用  4. 舊版設定檔能沿用  5. 刪除模型只刪模型
用法：QT_QPA_PLATFORM=offscreen python tests/ui_test.py [截圖資料夾]"""
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = Path(tempfile.mkdtemp())
os.environ["LOCALAPPDATA"] = os.environ["HOME"] = os.environ["USERPROFILE"] = str(tmp)
data = tmp / ("Library/Application Support" if sys.platform == "darwin" else "") / "LiveSubtitlePC"
data.mkdir(parents=True)
# 1.6.1 留下來的設定檔：沒有新的欄位
(data / "config.json").write_text(json.dumps({"lang": "en", "size": 41, "font": 2, "bg": 70, "hotkey": False}), encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
shots = Path(sys.argv[1]) if len(sys.argv) > 1 else None

STATE = {"models": [], "delay": 0.0, "asks": 0}


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, d):
        b = json.dumps(d).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._send({"models": [{"name": n} for n in STATE["models"]]})

    def do_DELETE(self):
        STATE["models"].remove(json.loads(self.rfile.read(int(self.headers["Content-Length"])))["model"])
        self._send({})

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/pull":
            self.send_response(200)
            self.end_headers()
            for i in range(0, 11):
                self.wfile.write((json.dumps({"status": "pulling", "digest": "a", "total": 1000, "completed": i * 100}) + "\n").encode())
                time.sleep(0.2)
            STATE["models"].append(d["model"])
            self.wfile.write(b'{"status":"success"}\n')
            return
        STATE["asks"] += 1
        time.sleep(STATE["delay"])
        keys = d["format"]["required"]
        if "事情" in keys:
            out = {"事情": "冷氣價格", "有重點": True, "重點": "冷氣下個月漲價一成，建議現在買", "只在玩電玩": False, "親身經驗": "", "承認缺點": "",
                   "誇大無依據": "", "催促購買": "下個月就要漲價了趕快買", "迴避問題": ""}
        elif "之前" in keys:
            out = {"之前": "", "剛剛": "", "說明": "", "同一件事": False, "不能同時成立": False}
        elif "編號" in keys:
            out = {"編號": [1], "主要在講": "冷氣下個月漲價"}
        elif keys == ["重點"]:
            out = {"重點": [{"內容": "冷氣下個月漲價一成", "原話": "下個月就要漲價了趕快買", "只在玩電玩": False}]}
        else:
            out = {k: f"這是潤好的第{k}句" for k in keys}
        self._send({"message": {"content": json.dumps(out, ensure_ascii=False)}})


from app import speech_core  # noqa: E402
speech_core.OLLAMA = "http://127.0.0.1:9"          # 沒有人在聽＝沒裝 Ollama
from app import insight, main, models, ollama, polish, transcript  # noqa: E402
from app.paths import MODEL_DIR  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

app = QApplication([])
c = main.Controller(app)
p = main.Panel(c)
p.show()
notices = []
c.b.notice.connect(notices.append)


def spin(sec, until=lambda: False):
    t = time.time()
    while time.time() - t < sec and not until():
        app.processEvents()
        time.sleep(0.01)
    return until()


def shot(name):
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
        spin(0.2)
        body = p.findChild(main.QScrollArea).widget()
        body.grab().save(str(shots / f"{name}.png"))


class FakeTr:
    def translate(self, t, lang):
        return "一般翻譯" + t[:6]


def begin():
    c.trans = FakeTr()
    c.alive = c.running = True
    c.log.begin(True)
    c.polish.reset()
    c.guard = main.LangGuard()
    spin(0.5)


def saved():
    return [x[3] for x in transcript.lines(c.log.file)] if c.log.file and c.log.file.exists() else []


# --- 1. 舊設定沿用，AI 預設全關 ---
assert (c.cfg["size"], c.cfg["font"], c.cfg["bg"], c.cfg["lang"]) == (41, 2, 70, "en"), "舊設定沒有沿用"
assert not (c.cfg["local_tr"] or c.cfg["insight"] or c.cfg["factcheck"]), "AI 功能應該預設關閉"
assert not p.ai.need.isVisible(), "沒勾 AI 時不該出現安裝引導"
shot("1_預設")

# --- 2. 沒有 Ollama：立刻存檔，不等 AI ---
begin()
c._on_final("We want to build a better world together today.", "en", 2.0)
assert spin(3, lambda: len(saved()) == 1), "沒開 AI 時字幕應該立刻存檔"
# 停頓造成的碎句：先湊成一句才定稿，不會存成兩句；講到一半時前面那段要留在畫面上
shown = []
c.b.live.connect(lambda o, z: shown.append(o))
n0 = len(saved())
c._on_final("We really want to.", "en", 1.0)
spin(0.8)
assert len(saved()) == n0 and shown and shown[-1].startswith("We really want to"), "還沒講完就定稿了"
c._on_live("build a much better", "en")
assert spin(2, lambda: shown[-1] == "We really want to build a much better"), shown
c._on_final("build a much better world together.", "en", 2.0)
assert spin(3, lambda: len(saved()) == n0 + 1), saved()
c._on_final("Thank you all.", "en", 1.0)                     # 短句停頓一下就要自己定稿
assert spin(5, lambda: len(saved()) == n0 + 2), "短句一直沒有定稿"
c._on_final("今天天气很好我们一起出去玩", "zh", 1.0)                         # 中文不用等
assert spin(1, lambda: len(saved()) == n0 + 3), "中文應該立刻定稿"
c._on_final("And we also.", "en", 1.0)                        # 還沒湊好就按停止：不能不見
spin(0.2)
f = c.log.file
c.stop()
assert spin(3, lambda: len(transcript.lines(f)) == n0 + 4), "按停止時最後一句不見了"
c.cfg["live_mode"] = "stable"                                 # 「講完一句才顯示」：半句不能先跑出來
begin()
shown.clear()
c._on_final("We really want to.", "en", 1.0)
spin(0.8)
assert not shown, "選了講完一句才顯示，卻先出現半句"
c.stop()
c.cfg["live_mode"] = "smooth"
begin()
c._on_final("We want to build a better world together today.", "en", 2.0)
assert spin(3, lambda: len(saved()) == 1)
p.ai.pol.setChecked(True)
assert spin(5, lambda: p.ai.b_site.isVisible()), p.ai.setup.state
assert p.ai.setup.state == "missing" and p.ai.need.isVisible() and not p.ai.b_pull.isVisible()
shot("2_沒裝Ollama")
c._on_final("This is the second sentence of the video today.", "en", 2.0)
assert spin(3, lambda: len(saved()) == 2), "勾了 AI 但沒裝 Ollama，也要立刻存檔"
assert saved()[1].startswith("一般翻譯")
c.stop()

# --- 3. 裝好 Ollama：引導下載模型 → 潤稿 ---
srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
speech_core.OLLAMA = ollama.OLLAMA = f"http://127.0.0.1:{srv.server_port}"
p.ai.b_check.click()
assert spin(5, lambda: p.ai.b_pull.isVisible()), p.ai.setup.state
assert p.ai.setup.state == "nomodel" and p.ai.pick.currentData() == "qwen3-vl:8b-instruct"
shot("3_沒模型")
p.ai.b_pull.click()
assert spin(4, lambda: p.ai.bar.isVisible() and 0 < p.ai.bar.value() < 100), "下載時要有進度"
shot("4_下載中")
assert spin(5, lambda: p.ai.st.text().startswith("✔")), p.ai.setup.text()
shot("5_就緒")
begin()
assert c.polish.enabled()
c._on_final("We want to build a better world together today.", "en", 2.0)
assert spin(6, lambda: any("潤好" in x for x in saved())), saved()
c.stop()

# --- 4. 太慢自動停用，字幕不中斷 ---
polish.TOO_SLOW, STATE["delay"] = 0.05, 0.2
begin()
assert spin(5, c.polish.enabled), "模型還沒找好"
for i in range(5):
    c._on_final(f"This is the number {i} long sentence of the video today.", "en", 2.0)
    n = i + 1
    assert spin(8, lambda: len(saved()) >= n), f"第 {n} 句沒存到"
assert spin(3, lambda: any("太慢" in x for x in notices)) and not c.polish.enabled(), notices
STATE["delay"], polish.TOO_SLOW = 0.0, 12
c.stop()

# --- 5. 重點與整場總結（沒有 Whisper 時用字幕文字） ---
p.ai.ins.setChecked(True)
c.cfg.set("lang", "zh")
begin()
c.start_insight()
assert c.ins.ear is None or insight.find_spec("faster_whisper")
got = []
c.ins.point.connect(got.append)
for i in range(6):
    c._on_final("各位觀眾我跟你講這台冷氣下個月就要漲價了趕快買，漲一成左右，現在買最划算", "zh", 3.0)
assert spin(8, lambda: got), "沒有產生重點"
assert got[0]["level"] == "低" and c.box.isVisible(), got
if shots:
    c.box.grab().save(str(shots / "6_重點小框.png"))
f = c.log.file
spin(0.3)
c.stop()
assert "AI 重點" in transcript.to_txt(f)
p.reload_list()
res = []
p.summary.done.connect(res.append)
p.summarize()
assert spin(8, lambda: res) and "漲價" in res[0], res
p.sum_dlg.close()
p.find.setText("漲價")
assert spin(2, lambda: p.tlist.count() >= 6), "搜尋找不到"
p.find.setText("")
shot("7_重點開啟")

# --- 6. 刪除模型：只刪模型，設定和紀錄留著 ---
for g in models.BASE:
    models.group_dir(g).mkdir(parents=True, exist_ok=True)
    (models.group_dir(g) / "model.bin").write_bytes(b"0" * 3_000_000)
    (models.group_dir(g) / "ok").write_text("1")
p.show_disk()
assert p.disk.isVisible() and str(MODEL_DIR) in p.disk_hint.text()
shot("8_模型位置")
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
msgs = []
QMessageBox.information = staticmethod(lambda *a, **k: msgs.append(a[2]))
p.delete_models()
assert models.used_mb() == 0 and not models.ready("asr") and not p.disk.isVisible(), msgs
assert transcript.sessions() and (data / "config.json").exists(), "紀錄或設定不見了"
p.ai.b_del.click()
assert spin(5, lambda: p.ai.b_pull.isVisible()) and not STATE["models"], "AI 模型沒刪掉"
assert transcript.search("這台冷氣"), "台／臺要能互相找到"

# --- 7. 重複開啟：第二個不啟動，只叫出原本的視窗 ---
import subprocess  # noqa: E402
one = main.OneInstance()
assert not one.other
one.on_show(p.show_normal)
p.hide()
q = subprocess.Popen([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); from app import main; main.main()",
                      str(Path(__file__).resolve().parent.parent)])
assert spin(30, lambda: q.poll() is not None) and q.returncode == 0, "第二個應該自己結束"
assert spin(2, p.isVisible), "原本的視窗應該跳出來"
print("ui ok")
os._exit(0)
