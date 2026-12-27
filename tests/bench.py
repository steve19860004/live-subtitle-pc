"""字幕品質比較（改版前後都能跑）：用 FLEURS 真人朗讀，照真實速度餵聲音，量
翻得準不準（chrF）、跳字（已經顯示的字被改掉多少）、句子碎不碎、定稿要等多久。
用法：python tests/bench.py 程式資料夾 en|ja 句數 輸出.json   （需要先下載模型和 /tmp/fleurs）"""
import csv
import json
import os
import sys
import time
import wave
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
repo, lang, n, out = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
sys.path.insert(0, repo)
import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from app import main, s2t  # noqa: E402
from app.asr import Recognizer  # noqa: E402

D = Path("/tmp/fleurs")
SRC = {"en": "en_us", "ja": "ja_jp"}[lang]


def rows(code):
    return list(csv.reader(open(D / code / "dev.tsv", encoding="utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE))


ref = {r[0]: s2t.convert(r[2]) for r in rows("cmn_hans_cn")}
picked, seen = [], set()
for r in rows(SRC):
    f = D / SRC / "dev" / r[1]
    if r[0] in ref and r[0] not in seen and f.exists():
        seen.add(r[0])
        picked.append((r[0], f, r[2]))
picked = picked[:n]


def load(f):
    import soundfile
    x, sr = soundfile.read(str(f), dtype="float32")
    assert sr == 16000
    return x / max(0.05, float(abs(x).max())) * 0.6


app = QApplication([])
main.hotkey.start = lambda *a: None
c = main.Controller(app)
c.cfg.update(lang="auto", record=False, local_tr=False, insight=False, gemini_tr=False)
c.trans = main.Translator()
c.trans.load()
ev = []
t0 = [0.0]
c.b.live.connect(lambda o, z: ev.append((time.time() - t0[0], "live", o, z)))
c.b.final.connect(lambda o, z, w: ev.append((time.time() - t0[0], "final", o, z)))
c.alive = c.running = True
c.asr = Recognizer(c.cfg, c._on_live, c._on_final, lambda m: print("·", m, flush=True))
c.asr.start()
end = time.time() + 6
while time.time() < end:
    app.processEvents(); time.sleep(0.02)

GAP = 4.5                       # 句子之間留空，這樣每句字幕一定對得到是哪一句
spans, audio, at = [], [], 0.0
for _, f, _ in picked:
    x = load(f)
    spans.append((at, at + len(x) / 16000))
    audio += [x, np.zeros(int(GAP * 16000), dtype=np.float32)]
    at += len(x) / 16000 + GAP
audio = np.concatenate(audio + [np.zeros(16000 * 4, dtype=np.float32)])
t0[0] = time.time()
for i in range(0, len(audio), 1600):
    c.asr.feed(audio[i:i + 1600])
    while time.time() - t0[0] < (i + 1600) / 16000:
        app.processEvents(); time.sleep(0.004)
end = time.time() + 6
while time.time() < end:
    app.processEvents(); time.sleep(0.02)

import sacrebleu  # noqa: E402
hyp, wait, first, res = [], [], [], []
erased = total = finals = tiny = 0
for i, (a, b) in enumerate(spans):
    nxt = spans[i + 1][0] if i + 1 < len(spans) else 1e9
    mine = [e for e in ev if a + 0.3 <= e[0] < nxt + 0.3]
    fs = [e for e in mine if e[1] == "final"]
    hyp.append("，".join(e[3] for e in fs))
    if fs:
        wait.append(fs[-1][0] - b)
    if mine:
        first.append(mine[0][0] - a)
    prev = ""
    for _, k, _, z in mine:                 # 同一句裡，已經顯示的字被改掉幾個
        same = 0
        for x, y in zip(prev, z):
            if x != y:
                break
            same += 1
        erased += len(prev) - same
        prev = "" if k == "final" else z
        if k == "final":
            finals += 1
            total += len(z)
            tiny += len(z) <= 6
    res.append({"chrF": round(sacrebleu.sentence_chrf(hyp[-1], [ref[picked[i][0]]]).score, 1), "id": picked[i][0], "原文": picked[i][2], "參考": ref[picked[i][0]], "字幕": [e[3] for e in fs], "聽到": [e[2] for e in fs],
                "過程": [[round(e[0] - a, 1), e[1], e[3]] for e in mine]})
refs = [ref[p[0]] for p in picked]
r = {"語言": lang, "句數": len(picked), "chrF": round(sacrebleu.corpus_chrf(hyp, [refs]).score, 4),
     "BLEU": round(sacrebleu.corpus_bleu(hyp, [refs], tokenize="zh").score, 4),
     "每100字被改掉": round(erased / max(1, total) * 100, 1), "每句切成幾段": round(finals / len(picked), 2),
     "太短的碎句": tiny, "講完到定稿_秒": round(float(np.mean(wait)), 2), "第一次出字_秒": round(float(np.mean(first)), 2),
     "沒字幕的句子": sum(not h for h in hyp)}
print(json.dumps(r, ensure_ascii=False), flush=True)
Path(out).write_text(json.dumps({"結果": r, "明細": res}, ensure_ascii=False, indent=1), encoding="utf-8")
os._exit(0)
