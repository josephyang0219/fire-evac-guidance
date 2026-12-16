# 火場避難動態指引系統 — AI 開工須知

回覆一律用繁體中文。本檔只放入口，細節看下面兩份；不要整個 repo 掃描（`fire_evac_v2/` 有 2 GB 本機資料、`retrain/` 有大量影像）。

| 要找什麼 | 讀哪裡 |
|---|---|
| 每個資料夾、每份文件是什麼，哪份是最新、哪份已被取代 | `docs/索引.md` |
| 做完／做一半／沒開始／待決定（摘要） | `docs/進度.md` |
| 每日細節、分工、誰負責哪塊 | 現行任務板在楊恩祈筆電的開發 worktree（路徑見 `docs/索引.md`）；本 repo 的 `docs/專案架構與任務板.md` 是 11-24 快照 |

## 協作

- 組員與其他 AI 對話都直接推 `main`：開工先 `git pull --ff-only`，改完測過 `git pull --rebase` 後馬上推。
- 不 commit `secrets.h`、`hotspots.json`、Wi-Fi 密碼或金鑰；不放超過 50 MB 的檔案；實拍影像（`retrain/real/`）不進 git。
- 改 hub_node 並要 OTA 前，看 `fire_evac_v2/firmware/hub_node/README.md` 最後一個版號再加一，並記一行。

## 硬規則（踩過的坑）

- 板子：FQBN `ideasHatch:AmebaPro2:Ameba_HUB-8735_ultra`，SDK 固定 4.0.15，必帶 `04_CameraOption=ps5268`；NN 的 RGB 串流用第 3 號通道。
- 正式節點 hub_node 用 `fire_evac_v2/tools/build_hub_node.py --ota` 編，模型放 SD 卡 `NN_MDL/yolov7_tiny.nb`（不是 Flash）。推 `ota.bin` 前 grep 確認 SSID 是現場熱點、不是預設的 FireDemo（曾因此要 USB 重燒）。
- 現場（裝在模型上的板子）只能拔插電源：不能按 RST/BOOT、不能 USB 燒錄。韌體必須拔插就能自己恢復。
- 下載模式時不要插拔 SD 卡（曾冒白煙）。
- OLED 全部 0x3C、不改焊，全用軟體 I²C（hub_node 內 HAL 硬體 I²C 不通）。I²C 掃描要送 1 byte，0 byte 對任何位址都回 0。
- `physical_model/fire_model.blend` 是唯一正確的實體模型，一律開複本，原檔不改。
- 板子 IP 拔插後會變；COM 埠、IP 一律現查，不沿用文件裡的舊值。
