#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

PYTHON_BIN="${PYTHON_BIN:-.venv/bin/python}"
if [ ! -x "$PYTHON_BIN" ]; then
  PYTHON_BIN="python3"
fi

"$PYTHON_BIN" -m PyInstaller \
  --noconfirm \
  --clean \
  --onedir \
  --windowed \
  --name "ComfyBatchEditor" \
  --icon "assets/app_icon.png" \
  --add-data "assets/app_icon.png:assets" \
  --exclude-module PySide6.QtWebEngineCore \
  --exclude-module PySide6.QtWebEngineWidgets \
  --exclude-module PySide6.QtWebEngineQuick \
  --exclude-module PySide6.QtPdf \
  --exclude-module PySide6.QtQml \
  --exclude-module PySide6.QtQuick \
  --exclude-module PySide6.Qt3DCore \
  --exclude-module PySide6.QtMultimedia \
  --exclude-module PySide6.QtSql \
  --exclude-module PySide6.QtTest \
  --exclude-module pytest \
  main.py

rm -f dist/ComfyBatchEditor/_internal/libxkbcommon*.so* \
      dist/ComfyBatchEditor/_internal/libstdc++.so* \
      dist/ComfyBatchEditor/_internal/libgcc_s.so*

echo "Built Linux app folder: dist/ComfyBatchEditor/ComfyBatchEditor"
