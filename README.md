# 即時繁中字幕 電腦版（Windows）

電腦正在播放的**任何聲音**（瀏覽器、PotPlayer、VLC、LINE 通話、遊戲…）自動上**台灣繁體中文字幕**。

- 辨識：[SenseVoice](https://github.com/FunAudioLLM/SenseVoice)（透過 [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)），中／英／日／韓／粵，自動判斷語言；其他語言（法、德、西、俄、越、泰、印尼…）用 Whisper small 多語言模型
- **台語**：聯發科創新基地 [Breeze-ASR-26](https://huggingface.co/MediaTek-Research/Breeze-ASR-26)（Whisper large-v2 微調），聽台語直接寫成中文字，可夾雜華語；選「台語」時才下載（約 1.6GB），建議 8 核心以上的電腦
- 翻譯：Meta [NLLB-200](https://huggingface.co/facebook/nllb-200-distilled-600M)（CTranslate2 int8），20 多種語言 → 繁中，再用 OpenCC 轉台灣用語
- **讀畫面字幕**：影片本身有字幕（YouTube CC、遊戲字幕）時，直接讀字幕文字（[RapidOCR](https://github.com/RapidAI/RapidOCR)）再翻譯，可自動找字幕位置或手動框選
- 辨識和翻譯都在電腦上執行，不上傳、免費、不限次數
- 一次一句、一定一行，可中文＋原文雙語；三種字型、字級、底色、點擊穿透
- **少跳動**：停頓造成的碎句先湊成一句再翻；講過的不重翻；已經顯示的字不會一直換來換去
- 快捷鍵 **Ctrl + Alt + Z** 開／關字幕；工作列「字」圖示
- 字幕紀錄可搜尋、匯出 TXT／SRT

## 使用

1. 到 [Releases](../../releases/latest) 下載 `LiveSubtitlePC.zip`，解壓縮後執行 `LiveSubtitle.exe`
2. 第一次按「下載模型」（約 860MB）
3. 按「開始上字幕」或 Ctrl + Alt + Z

> Windows 可能跳出「Windows 已保護您的電腦」：按「其他資訊 → 仍要執行」（本程式未購買程式碼簽章）。

**更新**：下載新的 zip，解壓縮後直接用新的資料夾即可。設定、模型、字幕紀錄都會沿用，不用重新下載模型。

## AI 加強（選用，預設關閉）

有 NVIDIA 或 AMD 獨立顯示卡（建議 8GB 以上）的電腦，可以在設定的 ⑤ 打開。沒有顯示卡不用理它，一般字幕照常使用；電腦跑不動時也會自動停用。

- **AI 潤稿翻譯**：看前後文重翻整句，外語影片通順很多
- **AI 重點**：邊看邊整理講者說了什麼重點，並標出「真誠度」（看講法可不可信，**不是測謊**，僅供參考）
- **即時查證**：上網查重點說的對不對，附上來源；查不到就說查不到
- **AI 整場總結**：看完後挑出最重要的幾件事，附時間和原話

使用方法：在 ⑤ 勾選想要的功能，照畫面上的步驟安裝免費的 [Ollama](https://ollama.com)，再按「下載這個模型」（推薦 `qwen3-vl:8b-instruct`，約 6.2GB；顯示卡較小可選 `qwen3.5:4b`，約 3.4GB，準確度較低）。

## 哪些資料會離開電腦

- 一般字幕、AI 潤稿、AI 重點、整場總結：**都不會**，全部在你的電腦上做
- 下載模型：連到 Hugging Face、GitHub、Ollama
- Gemini 輔助翻譯（預設關閉）：把辨識好的文字送到 Google
- 即時查證（預設關閉）：把**搜尋關鍵字**送到維基百科和 GDELT；有填 Ollama 網頁搜尋金鑰時也會送到 Ollama。不送聲音和整段字幕
- 重點小框的「🔍 查證」：按下去才會用瀏覽器 Google 搜尋那則重點

## 檔案放在哪、怎麼移除乾淨

| 內容 | 位置 |
|---|---|
| 模型（約 860MB 起） | `%LOCALAPPDATA%\LiveSubtitlePC\models` |
| 設定、字幕紀錄 | `%LOCALAPPDATA%\LiveSubtitlePC` |
| 匯出的字幕 | 文件 → 即時繁中字幕 |
| AI 模型（有用 AI 加強才有） | 由 Ollama 保管 |

移除：在設定的 ② 按「刪除模型」、⑤ 按「刪除 AI 模型」，再刪掉程式資料夾。想連設定和紀錄一起刪，就把上面的 `LiveSubtitlePC` 資料夾也刪掉（在檔案總管的網址列貼上路徑就能打開）。

## Mac 版

目前是實驗版，歡迎有 Mac 的朋友幫忙移植，說明見 [MACOS.md](MACOS.md)。

## 授權

程式碼 GPLv3。簡繁字典來自 OpenCC（Apache 2.0）。SenseVoice 模型依其授權；Breeze-ASR-26 依其授權（本專案只轉成 CTranslate2 格式）；NLLB-200 模型為 CC-BY-NC 4.0（**限非商業使用**），模型於第一次使用時另行下載，不包含在本程式內。AI 加強使用的 Ollama 與 Qwen 模型由使用者自行下載，依其各自授權。查證資料來自維基百科與 [GDELT](https://www.gdeltproject.org/)。© 2026 steve19860004

## ☕ 支持開發・回報問題

本工具永久免費、不鎖功能，大部分改進來自網友回報。

- 覺得好用：[請開發者喝杯咖啡](https://steve19860004.github.io/timeline-macrodroid-guide/support.html?app=subtitlepc)
- 遇到問題或想要新功能：[回報 bug／提建議](https://github.com/steve19860004/live-subtitle-pc/issues/new/choose)（請附上機型、系統版本與操作步驟）
