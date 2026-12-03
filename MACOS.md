# Mac 版移植說明

歡迎幫忙做 Mac 版！作者沒有 Mac，所以這份文件把需要知道的事都整理在這裡。

## 目前狀態（實驗版）

| 功能 | Windows | Mac |
|---|---|---|
| 介面、字幕條（置頂、可拖曳、點擊穿透） | ✅ | ✅ 同一份程式（PySide6） |
| 辨識（SenseVoice／Whisper／台語 Breeze-ASR-26） | ✅ | ✅ CI 在 macOS 上實際跑過辨識＋翻譯測試 |
| 翻譯（NLLB-200／Gemini） | ✅ | ✅ |
| 讀畫面字幕（mss 截圖＋RapidOCR） | ✅ | ⚠️ 應該可以，要在「隱私權與安全性 → 螢幕錄製」允許 |
| 抓電腦播放的聲音 | ✅ WASAPI loopback | ⚠️ 暫時要裝 BlackHole（見下方），**待改成 ScreenCaptureKit** |
| 只聽某個 App | ✅ `proccap.exe` | ❌ 選項先隱藏，**待做** |
| 全域快捷鍵 | ✅ Ctrl+Alt+Z | ❌ **待做** |
| 模型存放位置 | `%LOCALAPPDATA%\LiveSubtitlePC` | `~/Library/Application Support/LiveSubtitlePC` |

每次推到 main，GitHub Actions 的 `mac` 工作會在 macOS（Apple Silicon，macos-latest）上：安裝套件 → 下載模型跑辨識翻譯測試 → 用 PyInstaller 打包成 `.app` → 啟動自我測試 → 發佈到固定的 [Mac 實驗版頁面](https://github.com/steve19860004/live-subtitle-pc/releases/tag/mac-experimental)（不用登入，直接下載：[LiveSubtitleMac-experimental.zip](https://github.com/steve19860004/live-subtitle-pc/releases/download/mac-experimental/LiveSubtitleMac-experimental.zip)）。

## 在 Mac 上直接跑原始碼

```bash
git clone https://github.com/steve19860004/live-subtitle-pc
cd live-subtitle-pc
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
curl -fsSL -o assets/silero_vad.onnx https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx
python run.py            # 開程式
python run.py --selftest # 只檢查元件能不能載入，結果寫在 selftest.log
```

端對端測試（下載模型後）：`python tests/e2e.py <放 wav 的資料夾> --no-whisper`，做法可參考 `.github/workflows/build.yml` 的 `mac` 工作。

## 暫時的抓聲音方法：BlackHole

macOS 沒有 Windows 那種「錄喇叭播放的聲音」，目前先用免費的虛擬音效卡轉接：

1. 安裝 [BlackHole 2ch](https://github.com/ExistentialAudio/BlackHole)（`brew install blackhole-2ch`）。
2. 打開「音訊 MIDI 設定」→ 左下角 ＋ →「製作多重輸出裝置」→ 勾選你的喇叭／耳機和 BlackHole 2ch。
3. 系統設定 → 聲音 → 輸出，選剛剛的「多重輸出裝置」（這樣自己聽得到，程式也收得到）。
4. 程式會自動找名稱含 `BlackHole`／`Loopback`／`Soundflower` 的輸入裝置來錄（`app/audio.py`）。

## 要移植的地方（依重要程度）

### 1. 抓聲音：`app/audio.py` → ScreenCaptureKit（最重要）

- 介面很簡單：`LoopbackCapture(on_chunk, on_error)`，`start()`／`stop()`，每 0.1 秒呼叫一次 `on_chunk(np.float32 陣列, 16kHz 單聲道)`。任何取樣率都可以用 `Resampler(rate)` 轉成 16k。
- 建議做法：比照 Windows 的 `native/proccap.cpp`，寫一個 Swift 小工具（例如 `native/maccap.swift`），用 **ScreenCaptureKit**（macOS 13+，`SCStreamConfiguration.capturesAudio = true`、`excludesCurrentProcessAudio = true`）抓系統聲音，把 16k 單聲道 s16 PCM 寫到 stdout；Python 端用 `subprocess` 讀（可以直接參考 `app/proccap.py` 的 `ProcessCapture`）。
  - 第一次執行要使用者允許「螢幕錄製」（macOS 15 起是「螢幕與系統錄音」）。
  - 也可以考慮 macOS 14.4+ 的 Core Audio Process Tap（`AudioHardwareCreateProcessTap`），只要「系統錄音」權限。
- CI 編譯 Swift：在 `mac` 工作加 `swiftc -O native/maccap.swift -o assets/maccap`。

### 2. 只聽某個 App：`app/proccap.py`

- ScreenCaptureKit 的 `SCContentFilter` 可以只包含某個 `SCRunningApplication`，同一個 Swift 工具加參數就能做到（例如 `maccap --app com.google.Chrome`、`maccap list` 列出 App）。
- 做好後把 `app/main.py` 裡 `sys.platform == "win32"` 的判斷（`only_proc` 和 `app_box`）放寬到 Mac。

### 3. 全域快捷鍵：`app/hotkey.py`

- 目前非 Windows 直接 `return False`。Mac 可以用 `pynput` 的 `GlobalHotKeys`（要「輔助使用」權限）或 Carbon `RegisterEventHotKey`。建議 Cmd+Option+Z。
- `app/main.py` 裡提到 Ctrl+Alt+Z 的文字也要依平台顯示。

### 4. 打包與發佈

- PyInstaller 在 Mac 上 `--add-data` 用冒號 `assets:assets`（Windows 是分號）。
- 沒有 Apple Developer（每年 99 美元）簽章與公證時，使用者第一次打開要到「系統設定 → 隱私權與安全性」按「強制打開」。教學請寫清楚。
- 螢幕錄製權限是綁在程式簽章上的；沒簽章的版本每次更新可能要重新允許一次。

## 程式架構速覽

| 檔案 | 用途 | 跨平台？ |
|---|---|---|
| `run.py` | 進入點（先設定 HTTPS 憑證 `app/net.py`） | ✅ |
| `app/main.py` | 介面、字幕條、控制流程、自我測試 | ✅（有少數 `win32` 判斷） |
| `app/asr.py` | VAD 切句＋SenseVoice／Whisper／台語辨識 | ✅ |
| `app/taigi.py` | 台語模型（CTranslate2 Whisper，numpy 算梅爾頻譜） | ✅ |
| `app/translate.py` | NLLB 翻譯 | ✅ |
| `app/gemini.py` | Gemini 輔助翻譯（選用） | ✅ |
| `app/screen.py` | 讀畫面字幕 | ✅（需螢幕錄製權限） |
| `app/models.py` | 模型下載（續傳、鏡像） | ✅ |
| `app/audio.py` | 抓聲音 | ⚠️ Windows／Mac 暫用 BlackHole |
| `app/proccap.py`＋`native/proccap.cpp` | 只聽某程式 | ❌ Windows 限定 |
| `app/hotkey.py` | 全域快捷鍵 | ❌ Windows 限定 |
| `app/paths.py` | 資料夾位置、版本號 | ✅ |

## 貢獻方式

- 本專案是 **GPLv3**：修改後的版本也要維持開源、保留來源與授權說明。
- 建議 fork 後發 Pull Request 回來，Windows 和 Mac 放在同一個專案一起更新；CI 會自動在 Windows 和 Mac 上編譯測試。
- Mac 相關的程式請用 `sys.platform == "darwin"` 包起來，不要影響 Windows 版。
- 有問題可以開 Issue，或到臉書 Claude Taiwan 社團的原文留言。
