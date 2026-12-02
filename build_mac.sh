#!/bin/bash
# 打包 macOS 版：dist/即時繁中字幕.app（Apple Silicon，macOS 14.2 以上）
# 用法：./build_mac.sh            （需要先建立 .venv 並安裝 requirements.txt）
set -euo pipefail
cd "$(dirname "$0")"
PY=.venv/bin/python
NAME="即時繁中字幕"
BID="io.github.livesubtitle.mac"
VER=$($PY -c 'import re;print(re.search(r"VERSION = \"(.+?)\"", open("app/paths.py",encoding="utf-8").read()).group(1))')

# 1. 錄音小程式 maccap（Core Audio process tap）、翻譯小程式 mactr（Apple 翻譯，macOS 26 以上才會用到）
xcrun swiftc -O -target arm64-apple-macos14.2 native/maccap.swift -o assets/maccap
xcrun swiftc -O -parse-as-library -target arm64-apple-macos14.2 native/mactr.swift -o assets/mactr

# 2. VAD 模型
[ -f assets/silero_vad.onnx ] || curl -fsSL -o assets/silero_vad.onnx \
  https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx

# 3. 圖示 .icns（從 icon.ico 轉）
if [ ! -f build/icon.icns ]; then
  mkdir -p build/icon.iconset
  sips -s format png assets/icon.ico --out build/icon.png >/dev/null
  for s in 16 32 128 256 512; do
    sips -z $s $s build/icon.png --out build/icon.iconset/icon_${s}x${s}.png >/dev/null
    sips -z $((s*2)) $((s*2)) build/icon.png --out build/icon.iconset/icon_${s}x${s}@2x.png >/dev/null
  done
  iconutil -c icns build/icon.iconset -o build/icon.icns
fi

# 4. PyInstaller
rm -rf "dist/$NAME.app" "dist/$NAME"
$PY -m PyInstaller --noconfirm --windowed --name "$NAME" --icon build/icon.icns \
  --osx-bundle-identifier "$BID" --target-arch arm64 \
  --add-data "assets:assets" --add-binary "assets/maccap:assets" --add-binary "assets/mactr:assets" \
  --exclude-module soundcard \
  --collect-all sherpa_onnx --collect-all ctranslate2 --collect-all rapidocr --collect-binaries onnxruntime \
  --hidden-import mss --hidden-import psutil --collect-binaries sentencepiece run.py

# 5. Info.plist：系統錄音／螢幕錄製權限說明、版本、最低系統版本
P="dist/$NAME.app/Contents/Info.plist"
plutil -replace NSAudioCaptureUsageDescription -string "錄電腦正在播放的聲音，即時辨識並翻成繁體中文字幕。" "$P"
plutil -replace NSScreenCaptureUsageDescription -string "「讀畫面字幕」模式會讀取螢幕上的字幕文字並翻譯。" "$P"
plutil -replace CFBundleShortVersionString -string "$VER" "$P"
plutil -replace CFBundleVersion -string "$VER" "$P"
plutil -replace LSMinimumSystemVersion -string "14.2" "$P"
plutil -replace NSHighResolutionCapable -bool true "$P"

# 6. ad-hoc 簽章（沒有 Apple 開發者憑證）
codesign --force --deep -s - "dist/$NAME.app"
codesign --verify --deep "dist/$NAME.app" && echo "簽章 OK"

# 7. selftest
"dist/$NAME.app/Contents/MacOS/$NAME" --selftest || true
LOG="$HOME/Library/Application Support/LiveSubtitleMac/selftest.log"
cat "$LOG"; grep -q '^ok' "$LOG"; rm -f "$LOG"
echo "完成：dist/$NAME.app"
