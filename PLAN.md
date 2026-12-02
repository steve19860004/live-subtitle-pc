# Mac 版移植計畫（live-subtitle-pc → macOS）

來源：steve19860004/live-subtitle-pc，tag `v1.6.0-build20`（GPL-3.0）。工作分支：`mac-port`。
目標：Apple Silicon、macOS 14.2 以上，自己用的 `.app`。

## 設計決定
- 錄系統聲音：Core Audio process tap（`native/maccap.swift` → `assets/maccap`），取代 WASAPI loopback 與 `proccap.exe`。
  - 只需要「系統錄音」權限，不需要「螢幕錄製」。
  - `maccap list` 列出正在出聲的程式；`maccap all` 錄整台；`maccap app <bundleID>` 只錄某程式（含 Helper 子程式）。
- 快捷鍵：Carbon `RegisterEventHotKey`（⌃⌥Z），不需要輔助使用權限。
- 字型：蘋方（PingFang TC）、宋體（Songti TC）。
- 資料夾：`~/Library/Application Support/LiveSubtitleMac`。
- 打包：PyInstaller `.app`，ad-hoc 簽章。

## 條目
- [x] M1 取得原始碼、建立 `.venv`（Python 3.12），所有套件可載入
- [x] M2 `maccap` 錄音小程式（list／all／app／ids）
  - [x] 實作  - [x] 整台錄音實測（RMS 0.138）  - [x] 單一程式錄音實測（RMS 0.129）
- [x] M3 Python 端改寫：maccap.py、audio、proccap、hotkey（Carbon）、overlay（字型、全部桌面空間）、paths、main
- [x] M4 端對端
  - [x] `tests/e2e.py`：辨識＋翻譯＋Whisper＋OCR 全過（OCR 需 `E2E_FONT=Arial Unicode`）
  - [x] .app 實機：afplay 英文語音 → 字幕條顯示原文＋繁中
  - [x] Python ProcessCapture：程式重開後自動接上、無殘留行程
- [ ] M5 讀畫面字幕在 .app 實機測試（需要「螢幕錄製」權限）
- [x] M6 打包 `.app`＋selftest（`./build_mac.sh`，約 316MB）
- [x] M8 翻譯改用 Apple 翻譯（`native/mactr.swift`，macOS 26 以上）
  - [x] 實作：常駐 mactr＋Python `AppleTranslator`；Apple 不支援的語言退回 NLLB（NLLB 延遲載入）
  - [x] 測試：e2e 全過；不支援語言（fa）退回 NLLB；mactr 被結束後自動重啟
  - [x] .app 實機：英文語音 → 「英鎊」正確、無 ⁇
  - [x] NLLB 退回路徑：`disable_unk`＋「英 ⁇」補「英鎊」＋清掉殘留 ⁇
- [ ] M7 使用者實機驗收
  - [x] ⌃⌥Z 快捷鍵（使用者 2026-12-02 確認 Windows 鍵盤 Ctrl+Alt+Z 有反應）  - [ ] 選單列「字」圖示  - [ ] 只聽 Chrome／Safari
  - [ ] 全螢幕上方顯示字幕：Claude 已用全螢幕「文字編輯」實測（開、暫停、繼續）；待使用者用影片確認；全螢幕時拖曳字幕條未實測
  - [ ] 台語模型速度

## 已知事項
- 斷句（原專案 `pieces()`）只影響 NLLB：「??」會切出單獨的「?」被亂翻、「1.5」會切成「1。5」。Apple 翻譯整句送出，不受影響。
- 用模擬按鍵（computer-use）在「注音」輸入法下送 ⌃⌥Z 不會觸發；使用者實體按鍵在注音下正常（2026-12-02 確認）。
- 字幕條是 nonactivatingPanel（styleMask | 0x80），才能疊在其他 App 的全螢幕空間；只設 canJoinAllSpaces＋fullScreenAuxiliary 不夠。
- 快捷鍵紀錄：`~/Library/Application Support/LiveSubtitleMac/hotkey.log`（註冊結果與每次按下的時間）。
- 重新打包後「系統錄音」權限仍有效（2026-12-02 實測）。
- 沒有 Apple 開發者憑證，用 ad-hoc 簽章。每次重新打包，macOS 可能要重新允許「系統錄音」。
- numpy 在 macOS 的 matmul 會對 `taigi.log_mel` 發出 divide/overflow 警告；實測輸出為有限值，屬誤報。

## 變更紀錄
- 2026-12-02 建立計畫。
- 2026-12-02 完成 M1–M4、M6；.app 實機錄音→字幕成功。
- 2026-12-02 使用者回報 ⌃⌥Z 沒反應：實測可觸發；加暫停提示、hotkey.log、註冊失敗警告，重新打包。
- 2026-12-02 安裝到 /Applications/即時繁中字幕.app（ditto 複製，簽章驗證通過）。
- 2026-12-02 使用者回報全螢幕時字幕被蓋住：改成不搶焦點的面板，實測可顯示；重新打包並更新 /Applications。
- 2026-12-02 使用者要字幕透明：config bg 84→0（面板「底色深淺」滑桿可調；備份 config.json.bak-20261202），未改程式。
- 2026-12-02 使用者回報字幕出現 ⁇：查出是 NLLB 中文字典缺字；改用 Apple 翻譯（NLLB 作退回），重新打包並更新 /Applications。
