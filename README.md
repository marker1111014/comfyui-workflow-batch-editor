# ComfyUI 工作流批量工具 (ComfyBatchEditor)

專為 ComfyUI 角色工作流設計的深色桌面批量編輯工具，支援 **Windows** 與 **Arch Linux**。

## 主要功能

- **支援 `.json` 與 ComfyUI `.png` 圖片資料夾**：
  - 可直接選擇或拖放包含 `.json` 或 ComfyUI 產圖 `.png` 的資料夾，自動讀取內嵌工作流。
  - 若尚未設定路徑，啟動時會自動掃描執行檔同目錄（及子資料夾）是否有工作流並自動載入。
  - 載入 PNG 資料夾時提供 **「還原檔名」**（比對既有 `.json` 資料夾的姿勢標籤，把流水號還原成 `01bra_lace.json` 等原檔名）與 **「匯出 JSON」**。
- **日常換角（「日常換角」分頁）**：
  - 自動偵測目前角色特徵與 LoRA，並支援 **常用角色 Preset 記憶**（一鍵切換多組角色設定）。
  - 支援內衣切換（保持／黑色／白色／**全裸 `nude, nipples`**）、絲襪（`thighhighs` / `pantyhose`）與人物表情（`happy` / `shy`）。
  - 右側清單可勾選控制「絲襪套用範圍」（取消勾選 = 排除絲襪，其餘角色／LoRA／內衣／表情仍同步更新），並支援記憶常用排除名單與單檔差異預覽。
- **一鍵產出 6 種服裝資料夾**：
  - 點擊底部 **「產出 6 種服裝」**，自動建立 `bra`、`nude`、`bra and thighhigh`、`nude and thighhigh`、`bra and pantyhose`、`nude and pantyhose` 共 6 個資料夾。
- **節點批量設定（「節點設定」分頁）**：
  - 可批量修改所有 LoRA 節點檔名與強度、`UNETLoader`、`CLIPLoader`、`VAELoader`、負向提示詞、`KSampler`、`EmptyLatentImage` 等參數（同步更新 `widgets_values` 與 `widgets_values_named`），並支援 **從範本 `.json` / `.png` 一鍵匯入差異**。
- **背景非同步處理與預設日誌**：
  - 掃描與批次輸出於背景執行不卡頓介面；預設寫入 `logs/comfy_batch_editor.log` 滾動日誌，右上角「執行日誌」可一鍵複製排錯。

---

## 執行與打包方式

### 直接下載執行（Windows / Arch Linux）
- 至 GitHub Releases 下載對應平台的壓縮檔，**解壓縮到資料夾內**後執行其中的 `ComfyBatchEditor.exe`（Windows）或 `ComfyBatchEditor`（Arch Linux）。

### 從原始碼執行或重新打包
```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
```
- Linux：`./build_linux.sh`（產出於 `dist/ComfyBatchEditor/`）
- Windows：雙擊 `build_windows.bat`（產出於 `dist\ComfyBatchEditor\`）
