#!/bin/bash
# 다시기억 자동 실행 켜기/끄기
#   ./auto.sh on    15분마다 새 녹음·사진을 알아서 처리 (맥이 켜져 있을 때)
#   ./auto.sh off   자동 실행 끄기
#   ./auto.sh log   최근 자동 실행 기록 보기
#   ./auto.sh now   지금 한 번 바로 실행
set -e

DIR="$(cd "$(dirname "$0")" && pwd)"
PY="$DIR/.venv/bin/python"
LABEL="com.dasigieok.inbox"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$DIR/data/auto.log"
ICLOUD="$HOME/Library/Mobile Documents/iCloud~is~workflow~my~workflows/Documents/다시기억"
DOMAIN="gui/$(id -u)"

case "$1" in
  on)
    if [ ! -x "$PY" ]; then
      echo "❌ 먼저 설치부터: python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt"
      exit 1
    fi
    mkdir -p "$HOME/Library/LaunchAgents" "$DIR/data"
    # 아이폰 단축어가 저장할 iCloud 폴더 미리 만들기 (아이폰 '파일' 앱의 iCloud Drive > Shortcuts > 다시기억)
    mkdir -p "$ICLOUD" 2>/dev/null && echo "📁 iCloud 폴더 준비: iCloud Drive/Shortcuts/다시기억" \
      || echo "⚠️  iCloud 폴더를 못 만들었어요. 아이폰 단축어를 한 번 실행하면 자동으로 생겨요."

    # launchd: 맥에 내장된 예약 실행 기능. 로그인해 있는 동안 15분(900초)마다 실행
    # PATH에 brew 경로를 넣어야 ffmpeg/ffprobe를 찾을 수 있음
    cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PY</string>
    <string>$DIR/inbox.py</string>
    <string>--auto</string>
  </array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>StartInterval</key><integer>900</integer>
  <key>RunAtLoad</key><true/>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
    <key>PYTHONUNBUFFERED</key><string>1</string>
  </dict>
  <key>StandardOutPath</key><string>$LOG</string>
  <key>StandardErrorPath</key><string>$LOG</string>
</dict>
</plist>
EOF
    launchctl bootout "$DOMAIN" "$PLIST" 2>/dev/null || true
    launchctl bootstrap "$DOMAIN" "$PLIST"
    echo "✅ 자동 실행 켜짐: 15분마다 inbox와 iCloud 폴더를 확인해요."
    echo "   기록 보기: ./auto.sh log    끄기: ./auto.sh off"
    ;;
  off)
    launchctl bootout "$DOMAIN" "$PLIST" 2>/dev/null || true
    rm -f "$PLIST"
    echo "⏹  자동 실행 꺼짐"
    ;;
  log)
    if [ -f "$LOG" ]; then tail -n 40 "$LOG"; else echo "아직 자동 실행 기록이 없어요."; fi
    ;;
  now)
    launchctl kickstart -p "$DOMAIN/$LABEL" >/dev/null && echo "▶️  실행 시작. 결과는 ./auto.sh log" \
      || echo "❌ 자동 실행이 꺼져 있어요. ./auto.sh on 먼저"
    ;;
  *)
    echo "사용법: ./auto.sh on | off | log | now"
    ;;
esac
