"""設定畫面「⑤ AI 加強」：潤稿、重點、查證，和 Ollama 的安裝引導。全部選用、預設關閉。"""
import webbrowser

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressBar,
                               QPushButton, QVBoxLayout, QWidget)

from . import ollama


def hint(t):
    return QLabel(t, wordWrap=True, objectName="hint")


def box():
    w = QWidget()
    v = QVBoxLayout(w)
    v.setContentsMargins(0, 0, 0, 0)
    return w, v


class AiBox(QGroupBox):
    def __init__(self, c, set_restart):
        super().__init__("⑤ AI 加強（選用）")
        self.c, self.cfg, self.set_restart = c, c.cfg, set_restart
        self.setup = ollama.Setup(self.cfg)
        self.setup.changed.connect(self.refresh)
        self.tick = QTimer(self, interval=500, timeout=self.refresh)      # 下載進度
        v = QVBoxLayout(self)
        v.addWidget(hint("在你自己的電腦上跑 AI，免費、不上傳。需要 NVIDIA 或 AMD 獨立顯示卡（建議 8GB 以上）；"
                         "沒有的話不用理這一區，一般字幕照常使用。"))

        # 三個功能
        self.pol = QCheckBox("AI 潤稿翻譯：看前後文重翻，外語影片更通順", checked=self.cfg["local_tr"])
        self.ins = QCheckBox("AI 重點：邊看邊整理重點和真誠度（可拖曳的小框）", checked=self.cfg["insight"])
        self.fact = QCheckBox("即時查證：自動上網查重點說的對不對", checked=self.cfg["factcheck"])
        v.addWidget(self.pol)
        self.pol_note = hint("先顯示一般翻譯，整句講完再換成 AI 翻的版本；字幕紀錄也存這個版本。")
        v.addWidget(self.pol_note)
        v.addWidget(self.ins)
        self.ins_w, iv = box()
        iv.addWidget(hint("閒聊和遊戲喊叫不會顯示，所以有時會安靜一陣子。重點會一起存進字幕紀錄的 TXT。\n"
                          "「真誠度」是看講法可不可信（有沒有親身經驗、誇大、催買、前後矛盾），不是測謊，AI 也會看錯，僅供參考，請不要拿來指控別人。"))
        iv.addWidget(self.fact)
        self.fact_w, fv = box()
        key = QLineEdit(self.cfg["search_key"], echoMode=QLineEdit.Password)
        key.setPlaceholderText("選用：Ollama 網頁搜尋金鑰（填了查得更廣）")
        key.textChanged.connect(lambda t: self.cfg.set("search_key", t.strip()))
        fv.addWidget(key)
        fv.addWidget(hint("查維基百科和 GDELT 全球新聞，免費。只送出搜尋關鍵字，不送聲音和整段字幕；判斷在你的電腦上做。\n"
                          "找得到原句佐證才會判斷，其他一律顯示「查不到」。這是初步參考，重要的事請點來源自己確認。"))
        iv.addWidget(self.fact_w)
        v.addWidget(self.ins_w)

        # 安裝引導：勾了任何一項才出現
        self.need, nv = box()
        self.st = QLabel(wordWrap=True)
        nv.addWidget(self.st)
        self.bar = QProgressBar(maximum=100)
        nv.addWidget(self.bar)
        self.pick = QComboBox()
        for m, t in ollama.MODELS:
            self.pick.addItem(t, m)
        nv.addWidget(self.pick)
        row = QHBoxLayout()
        self.b_site = QPushButton("安裝 Ollama（開啟官網）", clicked=lambda: webbrowser.open(ollama.SITE))
        self.b_open = QPushButton("開啟 Ollama", clicked=self._launch)
        self.b_pull = QPushButton("下載這個模型", clicked=lambda: self.setup.pull(self.pick.currentData()))
        self.b_stop = QPushButton("取消下載", clicked=self.setup.cancel)
        self.b_check = QPushButton("重新檢查", clicked=self.setup.refresh)
        self.b_del = QPushButton("刪除 AI 模型（釋放空間）", clicked=self._delete)
        for b in (self.b_site, self.b_open, self.b_pull, self.b_stop, self.b_check, self.b_del):
            row.addWidget(b)
        nv.addLayout(row)
        self.use = QComboBox()
        self.use.activated.connect(lambda i: (set_restart("insight_model", self.use.itemData(i)), self.setup.refresh()))
        nv.addWidget(self.use)
        v.addWidget(self.need)

        self.pol.toggled.connect(self._polish)
        self.ins.toggled.connect(self._insight)
        self.fact.toggled.connect(lambda x: (self.cfg.set("factcheck", x), self.refresh()))
        self.setup.refresh()
        self.refresh()

    def wanted(self):
        return self.cfg["local_tr"] or self.cfg["insight"]

    def _launch(self):
        ollama.launch()
        self.st.setText("正在開啟 Ollama…")
        QTimer.singleShot(5000, self.setup.refresh)

    def _delete(self):
        m = self.setup.model
        if m and QMessageBox.question(self, "即時繁中字幕", f"要從 Ollama 刪除 {m} 嗎？\n\n其他也在用這個模型的程式會一起受影響；"
                                      "之後要再用 AI 加強，需要重新下載。") == QMessageBox.Yes:
            self.setup.delete(m)

    def _polish(self, x):
        self.cfg.set("local_tr", x)
        if x:
            self.setup.refresh()
            self.c.polish.reset()
        self.refresh()

    def _insight(self, x):
        self.cfg.set("insight", x)
        if x:
            self.setup.refresh()
            if self.c.running:
                self.c.start_insight()
        else:
            self.c.stop_insight()
        self.refresh()

    def refresh(self):
        s = self.setup
        self.pol_note.setVisible(self.cfg["local_tr"])
        self.ins_w.setVisible(self.cfg["insight"])
        self.fact_w.setVisible(self.cfg["factcheck"])
        self.need.setVisible(self.wanted())
        self.st.setText(s.text())
        self.bar.setVisible(bool(s.pulling))
        self.bar.setValue(int(s.done * 100 / s.total) if s.total else 0)
        idle = not s.pulling
        self.pick.setVisible(idle and s.state == "nomodel")
        self.b_site.setVisible(idle and s.state == "missing")
        self.b_open.setVisible(idle and s.state == "off")
        self.b_pull.setVisible(idle and s.state == "nomodel")
        self.b_stop.setVisible(not idle)
        self.b_check.setVisible(idle and s.state != "ready")
        self.b_del.setVisible(idle and s.state == "ready")
        self.tick.start() if s.pulling else self.tick.stop()
        names = ollama.selectable(s.names)
        self.use.setVisible(idle and s.state == "ready" and len(names) > 1)
        if [self.use.itemData(i) for i in range(1, self.use.count())] != names:
            self.use.clear()
            self.use.addItem("使用的模型：自動選擇", "")
            for n in names:
                self.use.addItem("使用的模型：" + n, n)
        self.use.setCurrentIndex(max(0, self.use.findData(self.cfg["insight_model"])))
