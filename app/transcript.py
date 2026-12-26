"""字幕紀錄：自動記下每一句（時間、原文、繁中），可匯出 TXT／SRT。時間從開始字幕起算。"""
import threading
import time
from datetime import datetime
from pathlib import Path

from .paths import EXPORT_DIR, TRANSCRIPT_DIR


class Transcript:
    def __init__(self):
        self.file = None
        self.start = 0.0
        self.last_end = 0
        self.lock = threading.Lock()

    def begin(self, enabled=True):
        with self.lock:
            if not enabled:
                self.file = None
                return
            self.file = TRANSCRIPT_DIR / (datetime.now().strftime("%Y%m%d_%H%M%S") + ".tsv")
            self.start = time.time()
            self.last_end = 0
            files = sorted(TRANSCRIPT_DIR.glob("*.tsv"), reverse=True)
            for old in files[50:]:
                old.unlink(missing_ok=True)
                for x in (".points", ".heard", ".summary", ".checks"):
                    old.with_suffix(x).unlink(missing_ok=True)

    def end(self):
        with self.lock:
            self.file = None

    def add(self, orig, zh, dur=0.0):
        self.write(self.stamp(orig, zh, dur), orig, zh)

    def stamp(self, orig, zh, dur=0.0):
        """先記下這句的時間，等翻譯定稿再寫入。沒在記錄回傳 None"""
        with self.lock:
            if not self.file or not (orig or zh):
                return None
            now = int((time.time() - self.start) * 1000)
            d = int(dur * 1000) if dur > 0 else min(6000, 800 + max(len(zh), len(orig) // 3) * 180)
            st = max(self.last_end, now - d - 300)
            en = max(st + 800, now + 1200)
            self.last_end = en
            return self.file, st, en

    def write(self, at, orig, zh):
        if not at:
            return
        file, st, en = at
        with self.lock:
            clean = lambda s: s.replace("\t", " ").replace("\n", " ").strip()
            with open(file, "a", encoding="utf-8") as f:
                f.write(f"{st}\t{en}\t{clean(orig)}\t{clean(zh)}\n")


def sessions():
    return [f for f in sorted(TRANSCRIPT_DIR.glob("*.tsv"), reverse=True) if f.stat().st_size > 0]


def lines(f: Path):
    out = []
    for ln in f.read_text(encoding="utf-8").splitlines():
        p = ln.split("\t")
        if len(p) >= 4:
            out.append((int(p[0]), int(p[1]), p[2], p[3]))
    return out


def label(f: Path):
    try:
        t = datetime.strptime(f.stem, "%Y%m%d_%H%M%S").strftime("%m/%d %H:%M")
    except ValueError:
        t = f.stem
    return f"{t}（{len(lines(f))} 句）"


def search(word, limit=200):
    """在所有紀錄的字幕和重點裡找字，回傳 [(紀錄檔, 顯示文字)]，新的在前"""
    norm = lambda s: s.lower().replace("臺", "台")
    word, out = norm(word.strip()), []
    for f in sessions() if word else []:
        day = label(f).split("（")[0]
        for st, _, o, z in lines(f):
            if word in norm(z + " " + o):
                out.append((f, f"{day} [{_hms(st, False)}] {z or o}"))
        pts = f.with_suffix(".points")
        if pts.exists():
            out += [(f, f"{day} ★{ln}") for ln in pts.read_text(encoding="utf-8").splitlines() if word in norm(ln)]
        if len(out) >= limit:
            break
    return out[:limit]


def _hms(ms, srt):
    h, m, s, x = ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{x:03d}" if srt else f"{h:02d}:{m:02d}:{s:02d}"


def to_txt(f):
    out = [f"即時繁中字幕 紀錄 {label(f)}", "（時間從開始字幕起算）", ""]
    for st, en, o, z in lines(f):
        out.append(f"[{_hms(st, False)}] {z or o}")
        if o and z:
            out.append(f"           {o}")
    sm = f.with_suffix(".summary")
    if sm.exists():
        out[2:2] = ["", "── AI 整場總結 ──", sm.read_text(encoding="utf-8").strip(), "", "── 字幕 ──"]
    pts = f.with_suffix(".points")
    if pts.exists():
        out += ["", "── AI 重點（真誠度是看講法可不可信，不是測謊，僅供參考）──", pts.read_text(encoding="utf-8").strip()]
    ck = f.with_suffix(".checks")
    if ck.exists():
        out += ["", "── 查證（AI 對照公開資料的初步判斷，可能有誤，請點來源確認）──", ck.read_text(encoding="utf-8").strip()]
    return "\n".join(out) + "\n"


def to_srt(f, bilingual=True):
    out = []
    for i, (st, en, o, z) in enumerate(lines(f), 1):
        out += [str(i), f"{_hms(st, True)} --> {_hms(en, True)}", z or o]
        if bilingual and o and z:
            out.append(o)
        out.append("")
    return "\n".join(out)


def export(f, kind):
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    if kind == "txt":
        dest, text = EXPORT_DIR / f"字幕_{f.stem}.txt", to_txt(f)
    elif kind == "srt2":
        dest, text = EXPORT_DIR / f"字幕_{f.stem}_雙語.srt", to_srt(f, True)
    else:
        dest, text = EXPORT_DIR / f"字幕_{f.stem}_中文.srt", to_srt(f, False)
    dest.write_text(text, encoding="utf-8-sig")  # 加 BOM，記事本與播放器都不會亂碼
    return dest
