# ComfyUI 角色工作流批量編輯器 (ComfyBatchEditor)

直覺、深色卡片式介面的 ComfyUI 工作流批量修改工具，支援 **Windows** 與 **Arch Linux**。

## 主要功能

- **一鍵載入／拖放資料夾**：自動掃描資料夾內所有 `.json` 工作流，自動偵測目前的角色特徵、角色 LoRA 與內衣顏色。
- **角色特徵提示詞替換**：批量替換角色特徵段落（支援連續多次更換不同角色，自動過濾舊的絲襪標籤避免重複）。
- **角色 LoRA 替換**：精準更新角色 LoRA 節點（支援純檔名如 `xxx.safetensors` 與強度微調，不影響其他風格／光影 LoRA）。
- **內衣顏色切換**：一鍵切換 `black` / `white`，自動同步更新 `lace bra` 與有出現的 `lace underwear`。
- **額外衣物與獨立排除清單**：支援 `black/white thighhighs` 與 `black/white pantyhose`（切換時自動取代舊標籤），右側清單可勾選排除不想加上額外衣物的工作流，並支援**記住常用排除名單**。
- **差異預覽與安全輸出**：套用前可預覽每個檔案修改前後的 Prompt 與 LoRA 差異；支援「另存新資料夾（保留原檔名）」或「覆寫原檔（自動備份至 `_backup`）」。
- **預設開啟執行日誌**：自動寫入程式同目錄下的 `logs/comfy_batch_editor.log`（最多保留 5 份 2MB 滾動日誌），介面右上角「執行日誌」可一鍵複製日誌用於排錯。

---

## 執行與打包方式

### Arch Linux
- 已編譯好的單一執行檔位於：`dist/ComfyBatchEditor`（雙擊或終端機執行 `./ComfyBatchEditor` 即可）。
- 若要從原始碼重新打包：
  ```bash
  python -m venv .venv
  .venv/bin/pip install -r requirements.txt
  ./build_linux.sh
  ```

### Windows
- 在 Windows 環境下雙擊執行 `build_windows.bat`，會自動建立虛擬環境並打包出 `dist\ComfyBatchEditor.exe`（單一執行檔，雙擊即開）。
- 或者將專案推送到 GitHub，`.github/workflows/build.yml` 會自動在雲端同時編譯好 `ComfyBatchEditor.exe`（Windows）與 `ComfyBatchEditor`（Linux）。
