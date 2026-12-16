# 路口方向協定（1F、2F 天花板各 9 塊 OLED）

舊版是「每台 HUB 驅動 2～3 個路口的 LED」，伺服器依照板子位置回傳固定順序的 `leds` 陣列。
新版改成**伺服器只回傳該樓層 9 個路口各自的方向**，每台板子用韌體裡的設定表自己挑出要顯示的路口，伺服器不管分配。

**現行布置（2026-11-18，取代方案 D）**：8 台鏡頭 HUB 直接驅動 18 塊 OLED，不用 H5/H6/H7、不用多工器。
接線、側窗、線長檢查見 [`wiring_8hub/`](../../../wiring_8hub/README.md)。

| 板子 | 顯示的路口（1F；2F 同位置，代號 `J2(i,j)`） | 接法 |
|---|---|---|
| 鏡頭 HUB 1N／2N | J(-1,1) 西北、J(0,1) 北臂、J(0,0) 中心 | 角落 Pin3/4；北臂 Pin0/1；中心 Pin18/19（FW 2.13 起；以前寫在 S 座） |
| 鏡頭 HUB 1E／2E | J(1,1) 東北、J(1,0) 東臂 | 角落 Pin3/4；東臂 Pin0/1 |
| 鏡頭 HUB 1S／2S | J(1,-1) 東南、J(0,-1) 南臂 | 角落 Pin3/4；南臂 Pin0/1 |
| 鏡頭 HUB 1W／2W | J(-1,-1) 西南、J(-1,0) 西臂 | 角落 Pin3/4；西臂 Pin0/1 |

- **三條全部是軟體 I²C，全部出廠位址 0x3C**（不改焊，使用者 11-23 決定；三條改軟體，2026-11-24）。接線和原本一樣：
  角落 SDA Pin3（PE_4）／SCL Pin4（PE_3）；十字臂 SDA Pin0（PF_2）／SCL Pin1（PF_1）；中心 SDA Pin18（PF_5）／SCL Pin19（PF_6）。
- 伺服器回應的 `junctions` 只含該板子所在樓層的 9 個路口（1F `J(i,j)`、2F `J2(i,j)`）。
- `hub_oled/`（H5/H6/H7）已不用，保留檔案只供參考。

螢幕都由 EvacOled 函式庫驅動（`oled_fw/libraries/EvacOled`）：

| 匯流排（`SlotConfig.bus`） | 預設腳位（`setBusPins()` 可改） | 做法 | 一張 128x64 |
|---|---|---|---|
| `Bus::Wire0` | SDA 3／SCL 4 | 軟體 I²C | 約 18–29 ms |
| `Bus::Wire1` | SDA 0／SCL 1 | 軟體 I²C | 約 18–29 ms |
| `Bus::Soft` | SDA 18／SCL 19 | 軟體 I²C | 約 18–29 ms |

- 軟體 I²C 用 HAL `gpio_t`，**不用 `pinMode`**（那個每次都會印警告，一張圖要好幾秒）。資料位元推挽輸出，只有第 9 拍才把 SDA 切成輸入讀 ACK；每個 byte 都檢查 ACK，NACK 就送 STOP 結束，不會卡住。時間是 wire1_test v12（老闆分支 61febcff）三條全軟體實測的結果。
- 開機時每塊最多探測 3 次（第一輪偶爾誤判沒接）；探測一定送 2 bytes（NOP）。「更新中」畫面（`drawBitmap()`）和 `scan()` 都走同一套匯流排。
- **HAL 硬體 I²C 保留成選項，預設不用**：`oled.useHardwareI2C(true)` 會讓 Wire0／Wire1 改走 HAL `i2c_t`（100 kHz，每筆等 TX_COMPLETE，約 0.12 秒／張）。
  - wire1_test v11 單獨跑時正常。
  - 但在 hub_node 裡（鏡頭＋NN＋SD 都在跑）實測完全不通：探測 W0 0/10、W1 0/9，等待時間拉長到 20 ms 也一樣，原因未明。
  - 可能的方向（沒有證實）：鏡頭的 ISP/VOE 用自己的 `i2c_id` 控制感測器，SDK release note 提到「I2c resource protection」，可能佔用或鎖住了 I²C 控制器。
- **腳位不能被其他程式碰到**：
  - hub_node 沒有 `Wire.begin()`、`pinMode`、`digitalWrite`、`analogRead`、`SPI`、`Serial1/2`。
  - hub_node 用到的 WiFi、Multimedia（鏡頭）、NeuralNetwork、FileSystem（SD）、OTA 函式庫原始碼裡，沒有 `Wire.begin`、`i2c_init`，也沒有 PE_3／PE_4／PF_1／PF_2／PF_5／PF_6。
  - core 只有 `analogRead()` 會碰 PF_1／PF_2，hub_node 沒用。
  - LED 在 Pin25/26，LOG UART 在 Pin16/17。
  - 預先編譯的 HAL 內部無法讀到，只能等上板確認。

### 2026-11-24 整合測試找到的三個問題（已修，只到編譯通過）

| 問題 | 原因 | 修正 |
|---|---|---|
| 鏡頭沒有啟動 | `tools/build_hub_node.py` 的 FQBN 沒有 `04_CameraOption`，SDK 預設成 JXF37 | 腳本加 `--camera`（預設 `ps5268`），兩種編譯都帶 `:04_CameraOption=ps5268` |
| 鏡頭和 NN 都沒啟動，序列埠出現 `RGB output only on ch4`、`str3 paring fail`、`hal_video_str2cmd fail` | NN 的 RGB 串流用了 1 號通道；SDK 規定 RGB 只能用 3 號通道 | `CH_NN 3`（configVideoChannel／getStream／channelBegin 三處都改）；JPEG 快照留在 `CH_JPG 0`，`Camera.getImage(CH_JPG, …)` → `POST /api/dev/<MAC>/frame` 的流程不變 |
| Pin0/1、Pin3/4 的 OLED 沒有畫面（`OLEDs 1/3`） | HAL 硬體 I²C 在 hub_node 裡不通，見上 | 三條全部改軟體 I²C，接線不變 |

11-26：四台已 OTA 上板（本機版號暫記 2.7，內容＝d7be3cf 的 FW 2.6）；GitHub 版拿掉了板上 LED 閃燈，之後補回。

11-26 **FW 2.8**（只到編譯通過，還沒上板）：防卡死。① 硬體看門狗 10 秒（`WDT.h`，`setup()` 結束才啟動，`loop()` 每圈 refresh，OTA 下載時 loop 照跑也照 refresh）；② 所有 POST 改走 `hub_net.c`（直接用 lwIP socket：connect／送出／收回覆共用一個時限，偵測回報 1.5 秒、快照 2 秒，超時就關 socket 丟掉這次）——SDK 的 `WiFiClient` connect 沒有逾時、送出逾時 30 秒，是 11-26 三台卡死的原因；③ 快照最多每 2 秒一張（`SNAP_MS` 500→2000），中控台鏡頭牆「即時更新」預設不勾。
11-26 **FW 2.9**（只到編譯通過，還沒上板）：每台鏡頭可個別調 ISP、不用重燒。`devices.json` 每台可選填 `isp`（`awb` 0 手動／1 自動、`red`／`blue` 白平衡增益 256–2047（只在 awb=0 有效，伺服器會自動補 awb=0）、`sat`／`con` 0–100、`bri` −64～64、`gray` 0/1；鍵名照 SDK `CameraSetting`，SDK 沒有可設定的色溫），中控台「裝置配置」的「鏡頭調整」欄填 `sat=30 red=400` 按 Enter 即存。偵測回覆帶 `"isp":{…},"ispv":n`（ispv＝內容的檢查碼，0＝預設，放最後，回覆被截斷就不套用）；板子只在 ispv 變了才 `reset()` 回 SDK 預設再套用，序列埠印 `[ISP] v… sat=30 …`。ISP 是整顆感測器的設定，NN 看到的畫面也會跟著變。
11-29 **FW 2.10**：給 v6 七類模型用，程式只改版本號。類別數不用設：SDK `yolo_postprocess`（`libarduino.a` 的 `model_yolo.c`，反組譯確認）執行時用「輸出通道數 ÷ 3 − 5」算，36 通道就是 7 類，也沒有類別上限。換模型只要換 SD 卡上的 `NN_MDL/yolov7_tiny.nb`（用 `sd_model_writer` v3，舊檔改名成 `yolov7_tiny_6cls.bak`）。ota.bin 2,576,388 bytes，SHA-256 `511db644…ffe50d2`。
11-29 **FW 2.10 上板**：405B／436B／33C1／0280 的 SD 換成 v6（舊檔改名 `NN_MDL/yolov7_tiny_6cls.bak`），全部 OTA 到 2.10 後在線，0280 有出現類別 6。**OTA 注意**：映像表頭位移 724 是建置時間戳，開機時選時間比較新的那份；要推的映像必須比板上那份晚建（例如先推寫入工具、再推 hub_node 時，hub_node 要重新建置），否則下載成功、重開後卻還是舊程式。

11-29 **FW 2.11**（6 台已 OTA 上板：1N／1E／1S／2N／2E／2W；333A、33C1 當死中，要先按 RST）。① **看門狗改用 AON**（`HUB_WDT_AON 1`，0 = 舊的一般看門狗），而且從 `setup()` 一開始就啟動（30 秒，進 `loop()` 前改 10 秒）；2.8–2.10 到 `setup()` 結束才啟動。405B 實測：一般與 AON 看門狗在 `hang`（delay 不餵狗）／`spin`（忙等）／`lock`（關中斷死迴圈）三種卡法都會在 9–10 秒重開，開機原因分別是 0x1／0x2，所以 2.10 的看門狗本身沒壞。② **開機印重開原因**（AON 暫存器 0x40009104：bit0 一般看門狗、bit1 AON 看門狗，印完清掉）。上 2.11 時 405B／0280／404B／43C8 的 bit0 都是 1：2.10 期間都被一般看門狗重開過，只是沒人發現。OTA 重開本身不會設這個 bit（實測 0x0）。③ **卡住點回報**：`loop()` 停 5 秒、8 秒時，另一個工作會印 `[STALL] loop() stuck N s at <步驟>`。405B 在看門狗重開後，曾連續幾次 loop 只跑一輪就停住被重開，卡在哪一步要等下次出現。④ **偵測回報改每秒 1 次**（`POST_MS` 1000，`"fps"` 跟著改；8 台原本每秒共 40 筆 POST，懷疑壓垮熱點或 lwIP）。`LINK_TIMEOUT_MS` 3→5 秒，和伺服器的 5 秒上線窗一樣；伺服器只用最新一筆、上線看 5 秒窗，不用改。代價：OLED 方向最慢約 1 秒才更新（原本約 0.2 秒）。⑤ 序列埠測試指令 `wdt0`／`wdt1`／`hang N`／`spin N`／`lock`／`wdtinfo`（見 §4 序列埠）。所有 COM 埠的記錄工具：`fire_evac_v2/tools/com_logger.ps1 -Start`（背景常駐，每行加時間戳，`-Last` 看最後幾行）。**還沒證實**：當死的那兩台（沒有序列埠輸出、ping 不通、2.10 的看門狗沒有重開）能不能被 AON 救回來，要等下次發生、看記錄工具抓到的最後一行。

12-01 **FW 2.12**（編譯通過，還沒上板）：① 預覽快照改用有時限的取圖。SDK `Camera.getImage()` 送出要求後就 `while (image_addr == 0) delay(10)`，**沒有逾時**。11-29 22:36 起，405B／0280／404B／43C8 在要預覽時同時卡在這裡，被 AON 看門狗重開後 11–17 秒又卡住，5 分鐘內各重開 11–12 次（`[STALL] ... at Camera.getImage`）。現在最多等 1.5 秒；失敗就 60 秒不拍，連續 3 次失敗就到重開前都不拍，偵測和 OLED 照常。② OLED top 照 as-built（115 repo `claude/oled-asbuilt` 的 `OLED個別配置表.md`）：1S／2S 的東南角 S→W、中心 S→N，其餘 14 塊本來就相符。角落（Wire0 Pin3/4）＝鏡頭右側，十字臂（Wire1 Pin0/1）＝鏡頭前方。

12-01 **FW 2.13**（編譯通過，還沒上板）：中心 OLED 照實際接線移到 **N 座**（1N／2N 的 Pin18/19，`Bus::Soft`），N 座驅動 3 塊、S 座 2 塊。top 維持 N：top 是畫面上緣在平面圖上的方位，由孔決定，和由哪台板子驅動無關。開機時逐塊印出偵測結果，例如 `OLED J2(0,0) Pin18/19: none`。2.12 的 1S 顯示 `OLEDs 2/3`，就是因為中心那塊不在 S 板上。

12-01 **FW 2.14**（編譯通過，還沒上板）：2F 方向測試（`/api/dirtest` 依序指北、東、南、西，從下方拍照）的結果：十字臂和中心 5 塊全對；4 個角落都把要求的方向多轉了 90° 順時針（指北顯示東、指東顯示南…），是單純的旋轉，鏡像沒錯。所以 2F 角落 top 各往順時針改一格：J2(-1,1) E→S、J2(1,1) S→W、J2(1,-1) W→N、J2(-1,-1) N→E。1F 角落還沒測（板子沒上電），先不改。**上板後複測（18:22–18:25，使用者目視）：2F 九塊指北、指東、指南都正確，2F 方向驗證通過。**

12-01 **FW 2.15**（編譯通過，還沒上板）：修正預覽保護。19:02 USB 集線器斷電，4 台一起重開。333A、43C8 在開機後 2–4 秒就去抓 JPEG，那時鏡頭還在初始化（`hal_voe_send2voe too long ... cmd 0x206`），之後 60 秒、120 秒的重試也失敗，第 3 次就被 2.12 的規則永久關掉預覽。現在：開機後 20 秒內不拍；失敗後 60 秒重試，連續失敗就加倍間隔，最長 5 分鐘，不會永久關閉；成功一次計數就歸零（印 `[SNAP] JPEG ok again`）。

12-01 **FW 2.16**（編譯通過，還沒上板）：鏡頭自救。

- **現象**：USB 燒錄、按 RST、拔插 USB 或集線器壓降後重開，有時鏡頭完全沒有影像，預覽一直失敗、NN 也沒有結果；OTA 後的軟體重開（`sys_reset`）就正常。出現過的板子：333A、43C8、336D。開機訊息和正常時一樣，看不出差別。
- **偵測**：
  - 用 `ObjDet.setResultCallback` 計算 NN 結果數。每次推論都會呼叫一次，沒有物件也算。
  - 回報 JSON 多了 `"nn"`：每秒結果數，5 秒平均。
- **自救條件**：30 秒沒有 NN 結果，或預覽連續失敗 3 次（約 3 分鐘）。
- **自救步驟**：
  - 第 1 次：重開兩個鏡頭通道（`channelEnd` → `channelBegin`）。
  - 還是不行：第 2 次 `sys_reset()`。
  - 兩次之後就放棄，只印訊息，不再重開。
- **重開次數的記錄**：
  - 記在 AON 暫存器 `AON_SW_DBG1`（0x40009058），以 0xCA3E 為標記。軟體重開和看門狗重開都會保留，斷電後歸零。
  - 鏡頭連續正常 60 秒，次數就清為 0。
- **序列埠訊息**：
  - 開機印 `camera rescues so far N`。
  - 正常時印 `[CAM] ok, x NN results/s`；死掉時印 `[CAM] dead ... rescue 1/2|2/2`。
  - 兩種訊息都附 `sensor status`、`fcs`（`video_get_video_sensor_status()`、`voe_boot_fsc_status()`），用來比較冷開機和軟體重開。
- **測試指令** `camdead`：假裝 NN 沒有結果。30 秒後重開通道，再 30 秒後 `sys_reset`；重開後應印出 `camera rescues so far 2`。
- **冷開機和 sys_reset 為什麼不同（未證實）**：
  - SDK 沒有 sensor 上電延遲或重新上電的參數可以設。
  - `video_peri_info_t` 有 rst／pwdn／pwr_ctrl 腳位，但由 VOE 韌體控制，Arduino 層看不到。
  - `video_init_peri()`／`video_deinit_peri()`／`video_reset_fw()` 存在，但沒有文件，2.16 沒有用。
  - 推測是 sensor 的上電或 reset 時序：冷開機時 sensor 和 SoC 一起上電；`sys_reset` 時 sensor 一直有電，VOE 重新初始化就順利。要比對兩種開機的 `sensor status`／`fcs` 才能確認。

12-01 **FW 2.17**（編譯通過，還沒上板）：1F 四個角落照 2.14 的 2F 修正，top 往順時針轉一格：J(-1,1) E→S、J(1,1) S→W、J(1,-1) W→N、J(-1,-1) N→E。使用者說 1F 的接法和 2F 一樣。十字臂和中心 J(0,0) 不變，其餘同 2.16。上板後要用 `/api/dirtest` 目視驗證。

12-01 **FW 2.18**（編譯通過，還沒上板）：修正 2.16／2.17 的鏡頭自救重開迴圈。

- **現象**：333A 上 2.17 後，大約每分鐘重開一次。鏡頭一直沒有影像，NN 也沒有結果。
- **原本的推測（已被推翻）**：當時以為 `AON_SW_DBG1` 在 `sys_reset` 後會被清掉。23:16 用 336D 的 COM3 實測：2.16 先做了第 1 次自救（寫入 0xCA3E0001），OTA 重開（也是 `sys_reset`）後，2.18 開機讀到 `AON_SW_DBG1 0xCA3E0001`，**計數有保留**。333A 的「重開」其實只是 boots 1→2，就是 2.17 照設計做的那一次 `sys_reset`；重開後鏡頭恢復，有偵測結果，沒有形成迴圈。
- **336D 的實測（COM3）**：
  - USB 開機（2.16）：`[CAM] dead: 30 s without NN result … sensor status 1, fcs 0, NN results 0` → 重開通道沒有用。
  - `sys_reset` 後（2.18）：16 秒內 `[CAM] ok, 6 NN results/s`，60 秒後 `rescue count cleared`。
  - 也就是說，**通道重開救不回來，`sys_reset` 救得回來**。sensor status／fcs 在好壞兩種情況都是 1／0，不能用來判斷。
- **改成存 flash 也不行**：SDK 的 FlashMemory 只能寫 0xFD000 起的區域，這段落在 fw1（0x60000–0x460000）裡面，會蓋到韌體。
- **2.18 的規則**：
  - 只有 NN 完全沒有結果時才會重開機。
  - 只有預覽失敗時：每次開機最多重開一次通道，不重開機。
  - 重開通道每次開機最多一次。
  - `sys_reset` 要等開機滿 5 分鐘才會執行。所以就算計數沒有保留，最多也只是約每 5 分鐘重開一次。如果計數有保留，重開 2 次後就停。
- **測試指令 `camdead`**：30 秒後重開通道，開機滿 5 分鐘後 `sys_reset`。
- 2.18 的 5 分鐘等待是保險，不是必要的；如果要讓鏡頭更快恢復，可以縮短或拿掉。

12-01 **FW 2.19**（編譯通過，還沒上板）：連線斷斷續續時，OLED 不要一直暗掉。

- **現象**：23:23–23:33 的 10 分鐘內，336D 的 COM3 記錄到 8 次 `link lost`，每次 OLED 暗約 1.3 秒。推測原因：筆電同時用 5 GHz ch149 連 iPhone 上網，又用 2.4 GHz ch11 開熱點，無線電來回切換，使回覆延遲或被截斷。
- **修改**：
  - `LINK_TIMEOUT_MS` 5→15 秒：15 秒內都沒有完整回覆，才把 OLED 關掉；在這之前維持最後一個方向。
  - POST 沒有回覆，或回覆不完整（沒有 `slot`、或 JSON 沒有以 `}` 結尾）時，立刻重送一次，不等下一個 1 秒週期。序列埠印 `[LINK] reply missing/cut, resent: ok|failed again (retries N, failed M)`。
  - `REBOOT_MS`（60 秒沒有回覆就 `sys_reset`）維持不變。
- **伺服器同時加上方向遲滯**（`app/server.py` 的 `steady_dirs()`）：
  - 路口原本的方向，只有在新方向連續 2.5 秒都是最佳、而且維持原方向的成本比最佳多 5% 以上時，才會切換。
  - 原方向被封住、沒有路，或成本多出 25% 以上（煙、火、阻塞）時，立刻切換。
  - dirtest 不受影響；模擬（sim）模式不套用遲滯。

## 1. 路口編號

1F 井字型共 9 個路口，座標是 (i·99, j·99) mm，i、j 都是 −1、0、1。編號寫成 `J(i,j)`，例如 `J(-1,1)`：

```
            北 (+y)
  J(-1,1) ── J(0,1) ── J(1,1)
     │          │         │
  J(-1,0) ── J(0,0) ── J(1,0)     東 (+x)
     │          │         │
  J(-1,-1) ─ J(0,-1) ─ J(1,-1)
```

- 樓梯：W 樓梯在 `J(-1,1)`（西北角），E 樓梯在 `J(1,-1)`（東南角）。
- 出口：EXIT_W 在 `J(-1,0)`～`J(-1,-1)` 那段的中間，EXIT_E 在 `J(1,0)`～`J(1,1)` 那段的中間。
- 回傳陣列固定依 西北、北、東北、西、中、東、西南、南、東南 的順序（`evac.JUNCTION_ORDER`），但韌體一律**用 id 查**，不靠順序。

## 2. 方向值

| dir | 意思 | OLED 建議畫法 |
|---|---|---|
| `N` `S` `E` `W` | 往北／南／東／西走（地圖方位，+y 是北） | 箭頭 |
| `UP` / `DOWN` | 從這裡的樓梯上樓／下樓（只會出現在兩個樓梯路口） | 樓梯圖示＋上／下 |
| `X` | 沒有安全路線（例如兩個出口都被封住） | 叉叉，或「原地待援」 |

### 沒有方向時的預設畫面：全黑

| 情況 | 鏡頭 HUB（`hub_node`） | H5/H6/H7（`hub_oled`） |
|---|---|---|
| 開機、還沒收到第一筆回應 | 全黑 | 全黑 |
| 超過 3 秒（`LINK_TIMEOUT_MS`）沒有有效回應：Wi-Fi 斷、伺服器關掉、回應不完整 | 全黑（回應裡要找得到自己的路口才算有效） | 全黑（這台的路口要全部找得到才算有效） |
| 還沒在中控台指派位置 | 全黑 | —（身分在編譯時就決定，不用指派） |
| 中控台按「閃燈」 | 目前的方向閃爍；還沒有方向就閃 X | — |

選全黑的理由：斷線時伺服器已經看不到現場。如果停在舊的箭頭，可能把人帶往斷線後才起火的地方；
如果顯示 X，又等於告訴大家「沒有出路」，可能讓人原地不動。全黑代表「這裡沒有指引」，大家會改看其他還亮著的螢幕。
序列埠會印 `link lost`，方便除錯。

> 注意：OLED 裝在天花板上，人是**從下面往上看**。伺服器的 N/S/E/W 是地圖方位；換算成螢幕上的箭頭由 EvacOled 處理，
> 依據是每塊的 `top`（螢幕上緣朝哪個方位）和 `ceiling`（朝下裝，左右鏡像）。目前全部先假設上緣朝北、朝下裝，裝好後要逐塊確認。

## 3. HTTP

### 板子回報偵測（FW 2.11 起每秒 1 次；2.6–2.10 每約 200 ms）

`POST /api/dev/<MAC>/detections`，body 跟以前一樣：`{"seq","fps","fw","dets":[[cls,cx,cy,w,h,conf],...]}`

回應（伺服器輸出的是不含空白的緊湊 JSON，韌體靠這一點做字串比對）：

（以下是模擬情境 3「東側起火＋東出口北段櫃子倒下」的實際輸出，板子在 1E）

```json
{"leds":["S","W","W"],
 "junctions":[{"id":"J(-1,1)","dir":"S"},{"id":"J(0,1)","dir":"W"},{"id":"J(1,1)","dir":"W"},
              {"id":"J(-1,0)","dir":"S"},{"id":"J(0,0)","dir":"W"},{"id":"J(1,0)","dir":"S"},
              {"id":"J(-1,-1)","dir":"N"},{"id":"J(0,-1)","dir":"W"},{"id":"J(1,-1)","dir":"W"}],
 "slot":"1E","node":"E","blink":0,"snap":0}
```

| 欄位 | 說明 |
|---|---|
| `junctions` | **新**：1F 9 個路口的方向，每筆 `{id, dir}`。不管板子在哪個位置，或還沒指派位置，都會送 |
| `leds` | **舊**，保留做相容：依舊版 `HUB_LEDS` 表，列出這個位置那 2～3 個路口的方向。新韌體不用，之後會移除 |
| `slot` / `node` | 中控台指派的位置（`1N`…`2E`），`""` 表示還沒指派 |
| `blink` | 1 = 中控台按了「閃燈」 |
| `snap` | 1 = 中控台開著預覽：最多每 2 秒上傳一張 JPEG 到 `/api/dev/<MAC>/frame`（FW 2.8；整張 2 秒內送不完就放棄這張），偵測回報固定每秒 1 次（2.10 以前約每 200 ms）。伺服器收到一次預覽要求會讓這個值維持 15 秒，網頁約每 5 秒重要一次 |

舊的 `POST /api/hub/<hub>/detections`、`GET /api/hub/<hub>/leds` 回應裡也會多帶 `junctions`。

### 只拿方向

`GET /api/junctions` → `{"junctions":[...]}`（格式同上）。給不做偵測的顯示節點、或除錯用。
WebSocket 廣播的 state 也多了 `junctions` 欄位。

### H5/H6/H7 輪詢與心跳

每台每 300 ms 送 `GET /api/junctions?node=H5&seq=<遞增>&fw=<版本>`（`node` 依序是 H5、H6、H7），回應跟上面一樣。
有帶 `node` 時，伺服器會把它記成顯示節點的心跳；不帶參數時行為不變。
`GET /api/displays` → `{"displays":{"H5":{"online":true,"age":0.1,"loss":0.0,"n":123,"ip":"…","fw":"holed-1.0"},"H6":{…},"H7":{…}}}`。H5、H6、H7 一定都會列出來，還沒輪詢過的就是 `online:false`。
（5 秒內有輪詢就算 online；loss 由 seq 的跳號計算），WebSocket 的 state 也多了 `displays`。
**4 台鏡頭 HUB 的協定完全沒變。**

## 4. 韌體設定表

### 鏡頭 HUB：`hub_node.ino` 的 `OLED_MAP`

每塊 OLED 一列：`{位置, SlotConfig}`。`SlotConfig` 是 EvacOled 的格式：`{路口 id, bus, addr, muxChannel, panel, top, ceiling}`，
路口 id 直接用伺服器的 `J(i,j)`，所以回應交給 `oled.applyJson()` 就會挑出自己的路口。4 台燒同一份，位置在執行時由中控台決定。

```cpp
{"1N", OLED("J(-1,1)",  Bus::Wire0, EVAC_CORNER_ADDR, kNoMux)},
{"1E", OLED("J(1,1)",   Bus::Wire0, EVAC_CORNER_ADDR, kNoMux)},
{"1S", OLED("J(1,-1)",  Bus::Wire0, EVAC_CORNER_ADDR, kNoMux)},
{"1W", OLED("J(-1,-1)", Bus::Wire0, EVAC_CORNER_ADDR, kNoMux)},
```

18 塊全部用出廠位址 0x3C，不改焊。三條匯流排各自獨立，同一條線上最多只有一塊，位址不會衝突。`EVAC_CORNER_ADDR` 巨集只是沿用舊版的寫法，留著但不需要改。中心在 S 座的軟體 I²C（`Bus::Soft`），腳位是 `hub_node.ino` 開頭的 `SOFT_SDA_PIN 18`、`SOFT_SCL_PIN 19`。每個位置最多 `MAX_OWN`（4）塊。
（若要用編譯參數改巨集：AmebaPro2 只讀 `build.extra_flags`，而且要保留 `boards.txt` 第 108 行原本的旗標，否則 `Arduino.h` 會報「Please choose between Flash or SD card」。）
2F 的位置（`2N`…）沒有列：2F 板子照樣回報偵測，只是不顯示。

### H5/H6/H7：`hub_oled.ino` 開頭的 `NODE_ID` 與 `SLOTS`

三台燒同一份。燒錄前把開頭的 `#define NODE_ID 5` 改成 5、6 或 7，對應表也寫在同一個地方：

```cpp
#define OLED(id, addr) {id, Bus::Wire0, addr, kNoMux, Panel::P128x64, Compass::N, true}
#if NODE_ID == 5
const SlotConfig SLOTS[] = {OLED("J(0,-1)", 0x3C), OLED("J(1,0)", 0x3D)};    // 南、東
#elif NODE_ID == 6
const SlotConfig SLOTS[] = {OLED("J(-1,0)", 0x3C), OLED("J(0,1)", 0x3D)};    // 西、北
#elif NODE_ID == 7
const SlotConfig SLOTS[] = {OLED("J(0,0)", 0x3C)};                           // 中心
#endif
```

每台最多 2 塊（Wire 上的 0x3C 和 0x3D）。用 0x3D 的那塊（H5 的東、H6 的北）要改焊模組背面的位址電阻。
也可以不改檔案，在編譯時加 `--build-property "build.extra_flags=-DARDUINO_SDK -DARDUINO_AMBPRO2 -DBOARD_AMB82_HUB8735 -DBOARD_AMB82_HUB8735_ULTRA {build.usb_flags} {build.menu_flags} -DNODE_ID=6"`
（原因和下面 0x3D 那段一樣：要保留板子原本的旗標）。

### 序列埠（115200）

```
slot 1E, OLEDs 1/1
[OLED J(1,1)] -> W
link lost
FW 2.11, boot reason 0x2 = AON watchdog reset      ← 開機第一行（0x1 = 一般看門狗、0x2 = AON 看門狗，印完清掉）
watchdog on (30 s, AON)                             ← setup() 一開始；進 loop() 前改成 10 s
[STALL] loop() stuck 5 s at POST detections, up 183 s   ← loop() 停 5 秒、8 秒各印一次，接著看門狗重開
```

FW 2.11 測試指令（序列埠送一行）：`wdt0`／`wdt1` 切一般／AON 看門狗，`hang N`（loop 裡 `delay` N 秒不餵狗）、
`spin N`（忙等 N 秒）、`lock`（關中斷死迴圈），`wdtinfo`；2.16 加 `camdead`（假裝鏡頭沒有影像，測試自救流程）。開著 `tools/com_logger.ps1` 時，把指令寫進
`%LOCALAPPDATA%\fire_evac_comlog\send\COMx.txt` 就會送出。

H5/H6/H7 會印 `H6 OLED online 2/2`、`[OLED 0x3D J(0,1)] -> E`、`link ok` 或 `link lost -> dark`。

## 5. 驗證

### OLED 方向測試（2026-12-01，`app/server.py` 的 `DIRTEST`）

讓兩層所有路口同時顯示同一個方向，用眼睛檢查每塊 OLED 的 top 和鏡像有沒有設對：

```powershell
Invoke-RestMethod -Method Post "http://127.0.0.1:8000/api/dirtest?dir=N&sec=60"   # 全部指北 60 秒
Invoke-RestMethod -Method Post "http://127.0.0.1:8000/api/dirtest?dir=E&sec=60"   # 全部指東
Invoke-RestMethod -Method Post "http://127.0.0.1:8000/api/dirtest?dir=off"        # 結束，回到正常方向
```

- 指北時，每個箭頭都要指向模型實體的北側。轉了 90° 或 180° 的，是那塊的 top 設錯。
- 指北正確、但指東時指向西的，是鏡像設錯（`ceiling` 旗標）。
- 板子每秒收一次回覆，所以約 1 秒後才會切換。時間到了自動結束（5～600 秒）。websocket 也可以送 `{"type":"dirtest","dir":"N","sec":60}`。

- 路線規則：`cd fire_evac_v2/sim && python junction_check.py`（需要 numpy）。共 8 種火、煙、障礙物配置，檢查每個路口：
  箭頭沒有指向牆或被封住的走廊；有其他路時不指向起火走廊；跟著箭頭走會到出口或樓梯，而且不會繞圈；
  只有真的無路可走才顯示 X。輸出在 `sim/junction_check_output.md`。
- 伺服器 HTTP：`python server_smoke_test.py`（伺服器要先跑在 8765），輸出在 `sim/server_smoke_test_output.md`。
- **9 塊 OLED 端對端**：`python server_oled_test.py`，會自己啟動伺服器（8766），測完關掉。
  - 用暫時的 `devices.json` 把 4 個假 MAC 指派到 1N/1E/1S/1W，走跟韌體相同的 `/api/dev/<MAC>/detections`；H5、H6、H7 各自用 `?node=Hn&seq=N` 輪詢，並確認 `/api/displays` 的 online 和掉包計算。
  - 每塊板子的回應照 `applyJson()` 的規則套到自己的螢幕；OLED 設定表直接從兩份 `.ino` 讀出來。
  - 結果和本機 evac、`junction_check_output.md` 對照。輸出在 `sim/server_oled_test_output.md`。
- 編譯（EvacOled 用 `--library` 帶入）：

  ```
  arduino-cli compile --config-file <yaml，directories.data = %LOCALAPPDATA%\Arduino15> --fqbn ideasHatch:AmebaPro2:Ameba_HUB-8735_ultra --library oled_fw/libraries/EvacOled fire_evac_v2/firmware/hub_node
  arduino-cli compile （同上） fire_evac_v2/firmware/hub_oled                       # H5（預設 NODE_ID 5）
  arduino-cli compile （同上） --build-property "build.extra_flags=…原本的旗標… -DNODE_ID=6" fire_evac_v2/firmware/hub_oled   # H6，H7 同理
  ```

  hub_node 的模型用 `DEFAULT_YOLOV7TINY`，讀的是 SDK 裡已經換成本組模型的 `yolov7_tiny.nb`（跟 hub_model_test、people_flow 相同的做法）。

## 6. OTA 無線更新（2026-11-23 加入，只到編譯通過，還沒上板）

不開 OTA 時，行為和原本完全相同，只有兩處不同：FW 從 2.3 改成 2.4；Wi-Fi 與伺服器位址可以用 `secrets.h` 覆蓋（不放這個檔就用原本的預設值）。

### 6.1 怎麼編譯

```
python fire_evac_v2/tools/build_hub_node.py        --config-file <yaml>    # 一般版：模型放 flash
python fire_evac_v2/tools/build_hub_node.py --ota  --config-file <yaml>    # OTA 版：模型放 SD 卡
```

- yaml 的 `directories.data` 要指向 `%LOCALAPPDATA%\Arduino15`；腳本會清掉 `LANG`／`LC_*`，build path 預設用 `%TEMP%\hbn`、`%TEMP%\hbo` 這種短的 ASCII 路徑。
- OTA 版的 FQBN 是 `ideasHatch:AmebaPro2:Ameba_HUB-8735_ultra:04_CameraOption=ps5268,08_OTAMode=Enable,06_LoadNNModelSource=sd`（一般版是 `…:04_CameraOption=ps5268`；`--camera f37` 可換鏡頭）。
- 編完會把 `ameba_pro2_tools/1.4.1/ota.bin` 立刻複製成 `fire_evac_v2/tools/ota_out/hub_node_fw<FW>_ota.bin`，因為 SDK 每次編譯都會覆蓋這個檔。`ota_out/` 不進 git。

**為什麼 OTA 版要經過腳本、不能直接編 `hub_node/`**（2026-11-23 實際驗證）：

1. SDK 的 `ino_validation` 是**照文字**掃描 `.ino` 裡的 `modelSelect(...)`，`#if` 的分支和註解也會被掃到：
   - flash 模式：最後一行 `modelSelect` 要是 `DEFAULT_YOLOV7TINY`，否則報「Model (.nb file) missing」。
   - SD 模式：只要有任何一行 `modelSelect` 用 `DEFAULT_…`，就報「Model selection mismatched」；改用 `CUSTOMIZED_YOLOV7TINY`（= `SD_YOLOV7TINY`，讀 `sd:/NN_MDL/yolov7_tiny.nb`）才會過。

   所以同一個 `.ino` 不可能兩種模式都過。腳本會產生 `<build path>_sketch/hub_node_ota/hub_node_ota.ino`，只把那一行換成 `CUSTOMIZED_YOLOV7TINY`。
2. `boards.txt` 雖然有 `build.ota_mode_flags=-DArduino_OTA_MODE`，但**沒有任何編譯規則用到它**（`build.menu_flags` 只放了 STD_PRINTF 和 LOAD_MODEL），所以 SDK **不會**替程式定義 `Arduino_OTA_MODE`。腳本產生的 sketch 第一行會寫 `#define Arduino_OTA_MODE 1`。
3. 防呆：如果定義了 `Arduino_OTA_MODE`，卻沒有用 SD 卡模型，編譯會直接 `#error`。

用 Arduino IDE 的話：先用腳本 `--ota --dry-run` 產生 sketch，再用 IDE 開那個資料夾，選單選 OTA Mode: Enable、NN Model Load From: SD Card。

### 6.2 身分：維持「MAC → 主伺服器指派的位置」，8 台共用同一個 ota.bin

查過交接 repo 的 hub_node（a0479ba），韌體裡**沒有** NODE_ID、樓層之類每台不同的編譯常數：
- `OLED_MAP` 一張表就列了 8 個位置（1N…2W）的 18 塊螢幕。
- 板子的位置是執行時才決定的：伺服器用 MAC 查 `devices.json`，在每次回應的 `slot` 欄位告訴板子，板子再從 `OLED_MAP` 挑出自己的螢幕。

所以 **8 台本來就是同一個 ota.bin**，這次不用改。另外兩種做法比較差：

| 做法 | 缺點 |
|---|---|
| SD 卡放設定檔 | 每張卡都要個別改；卡片插錯就跑錯位置；SD 卡現在也拿來放模型，每次準備卡片都要多一個步驟 |
| 韌體內建 MAC 對照表 | 換一塊板子就要重編、重推；所有板子都要更新才能生效 |
| **現行：中控台指派（維持）** | 換板子只要在中控台下拉選單改一下，不用重編，也不用碰 SD 卡 |

### 6.3 SD 卡準備（OTA 版每台都要一張）

1. microSD，格式化成 **FAT32**（建議 32 GB 以下，用 Windows 內建格式化就好）。
2. 在卡的根目錄建資料夾 **`NN_MDL`**（大小寫要一樣）。
3. 把目前用的模型（轉檔時輸入尺寸 576×320，和 flash 版放在 SDK `variants/common_nn_models/yolov7_tiny.nb` 的是同一份）複製進去，檔名改成 **`yolov7_tiny.nb`**。完整路徑：`sd:/NN_MDL/yolov7_tiny.nb`（SDK `libraries/NeuralNetwork/src/SD_Model.cpp` 寫死的）。
4. 卡片插到板子上再開機。之後換模型只要換卡上的檔案，不用 OTA；OTA 只更新程式。

### 6.4 更新流程

第一次要先用 USB 燒一次 OTA 版。arduino-cli upload 搭配自訂 build path 會找不到成品，要直接呼叫 `image_windows.exe`，參數照 `platform.txt` 的 `upload.pattern`。之後每次更新的步驟：

1. 改 `hub_node.ino` 的 `FW`（例如 `"2.5"`），執行 `build_hub_node.py --ota`。
2. `python fire_evac_v2/tools/ota_server.py serve --bin fire_evac_v2/tools/ota_out/hub_node_fw2.5_ota.bin --expect-fw 2.5`（port 3000）。
3. 另開一個視窗執行 `python ota_server.py status`，確認 8 台都在線、狀態都是 IDLE。名字從 hub_node 每 30 秒送一次的 `/api/nodeinfo` 來。
4. `python ota_server.py update all`（或只更新指定的幾台：`update 1N 2S`）。伺服器會一台一台照順序更新，每台的成功或失敗原因寫在 status 的「結果」欄：
   - 「離線」或「不是 IDLE，要先按 RST」：還沒開始就被擋下。
   - 「沒有開始下載」或「下載沒有完成（送出 x/y bytes）」：下載階段出問題。
   - 「下載完但沒有重開（板子拒收映像）」：狀態停在 COMPLETED，要按 RST。
   - 「重開了，但 FW 是舊版」：可能開回了舊分區。
   - 預設一台失敗就停下，後面的板子標成「略過」；加 `--keep-going` 則繼續下一台。

更新時板子的行為：
- 螢幕顯示「更新中」（不顯示方向），停止回報偵測結果。主伺服器會把這台當成離線，它負責的走廊沿用最後的狀態。
- 更新成功會自動重開機；失敗時，狀態停在 COMPLETED 超過 15 秒，板子就自己回到正常運作，等下次按 RST 再更新。

「更新中」的畫面由 `tools/gen_ota_banner.py` 用微軟正黑體粗體產生（`ota_banner.h`），直接寫進 SSD1306。文字**不鏡像**，因為從下往上看到的是螢幕正面。

### 6.5 資源檢查（讀 SDK 原始碼推論，沒有上板量測）

- **OTA 執行緒 1**（堆疊 1024）：每約 3.5 秒連線到 OTA 伺服器並 POST 狀態，在自己的執行緒裡阻塞，不影響 `loop()`。OTA 伺服器沒開時，序列埠會一直印「Connection to server failed」。
- **OTA 執行緒 2**（堆疊 2048）：`WiFiServer(5000)` 用預設的阻塞模式（`lwip_accept`），沒有連線時就是在等，不會空轉吃 CPU。
- **port 5000**：hub_node 本身不開任何 server port，主伺服器只是被動接收連線，不衝突。
- **堆疊單位**：`os_thread_create_arduino` 把數字直接交給 CMSIS-RTOS 的 `stacksize`，是 bytes 還是 words（4 KB 或 8 KB）沒有查證。
- **記憶體**：OTA.cpp 有幾個全域變數（`char buffer[1024]`、`JsonDocument`、`String`）。ArduinoJson 7.0.4 序列化到 String 前會先清空字串，所以回報內容不會越來越長。
- **下載任務**：優先權是 `tskIDLE_PRIORITY+1`，堆疊 1024。下載期間 `loop()` 會暫停偵測回報，每次 `delay(100)` 讓出 CPU。但 NN 的串流執行緒還在跑，和下載搶 CPU、搶記憶體的程度**沒有量測**。
- **I²C**：「更新中」畫面只在 `loop()` 裡寫，和 EvacOled 同一個執行緒，不會同時搶匯流排。
- **Wi-Fi**：`loop()` 每 30 秒多一次對 OTA 伺服器的短 POST，共用同一個 `WiFiClient`，依序執行。
  - 筆電在、但 OTA 伺服器沒開：連線會馬上被拒絕。
  - 筆電整台連不到：可能卡在 lwIP 的連線逾時；這時主伺服器本來也連不到，失敗後會退避成 5 分鐘一次。
- **flash**（arduino-cli 報的 Sketch 大小）：一般版 9,990,144 bytes（59%，含模型）；OTA 版 9,576,448 bytes（57%，不含模型，含 OTA 程式）；`ota.bin` 2,654,212 bytes（firmware.bin＋4 bytes 檢查碼）。OTA 版的符號與字串確認有 `otaInLoop`、`sendNodeInfo`、`start_OTA_threads`、`/api/nodeinfo`；一般版裡完全沒有。

### 6.6 還沒驗證

- 整套都還沒上板：「更新中」畫面、失敗後自動恢復、`/api/nodeinfo` 都只確認到編譯通過，和伺服器的模擬自測（`tools/ota_selftest.py`，8 台模擬板子，結果在 `tools/ota_selftest_output.md`）。
- 從 SD 卡載入模型的速度、OTA 版第一次 USB 燒錄的指令、更新後是否確實開進新分區，都要實機確認。
- OTA 執行緒加上 NN 串流和 EvacOled 一起跑時的記憶體與延遲。
- 8 台同時在熱點上時，回報的流量和依序更新所需的總時間：單台實測一輪的時間，乘以 8，再加上重開機的時間。

## FW 2.5：Wi-Fi 斷線自動處理（2026-11-25）

- 原因：11/25 有兩台板子掉出熱點後一直離線（熱點的裝置表裡也沒有它們），因為 2.4 以前只在 `setup()` 連一次 Wi-Fi。
- 2.5：`loop()` 裡 Wi-Fi 斷了每 5 秒重連一次；超過 60 秒沒收到伺服器回應就 `sys_reset()` 重開（OTA 執行緒、鏡頭一起重新啟動）。OTA 下載中（`otaInLoop()`）不會觸發。
- 注意：伺服器關掉超過 1 分鐘，板子會每分鐘重開一次，伺服器回來後就恢復。
- 編譯：`tools/build_hub_node.py --ota` 在使用者電腦（SDK 4.0.15）通過，ota.bin 2,572,292 bytes。**OTA 要在開熱點、IP 192.168.137.1 的那台電腦推**（韌體裡 OTA 伺服器位址寫死），並且用那台的 `secrets.h` 編譯（熱點名稱不是預設的 FireDemo）。


## FW 2.6：固定回報頻率＋訊號與重開診斷（2026-11-25）

- 原因：2.5 在中控台開著預覽（鏡頭牆）時，迴圈縮短到 30 ms 而且每圈都回報，每台每秒 15～22 次；伺服器每筆都重算、推送，跟不上，板子請求逾時、60 秒後被 2.5 的看門狗重開，中控台上就常見「4 台有 2 台離線」。8 台會更嚴重。
- 2.6：偵測結果固定每 200 ms 回報一次（每秒 5 次），預覽快照最多每 500 ms 一張；回報多帶 `rssi`（Wi-Fi 訊號 dBm）與 `up`（開機秒數），中控台顯示訊號強弱、開機多久，並從開機秒數變小算出重開次數。
- 伺服器同時改為每秒最多推送 5 次狀態，卡住的網頁 0.5 秒沒收就斷開（`app/server.py`）；這部分不用重燒，pull 後重開伺服器就生效。
- 編譯：`build_hub_node.py --ota` 在使用者電腦（SDK 4.0.15）通過，ota.bin 2,572,292 bytes（和前幾版相同大小，是固定大小的映像）。OTA 時用 `--expect-fw 2.6`。尚未上板。

## FW 2.20：三組熱點、中控台手動切換（2026-12-02，編譯通過，尚未上板）

板子記住 3 組熱點（SSID、密碼、中控台位址），但**只連「使用中」那一組，完全不會自己換**（使用者要求「不要自動切換」）：

- **開機**：只連使用中那一組，連不上就一直重試。
- **斷線**：重連同一組。沒收到伺服器回覆超過 60 秒就重開，重開後還是連同一組（和 2.19 相同）。
- **換熱點**：只能在中控台手動切換。板子收到新清單，發現第 1 組不是目前連的熱點，就改連第 1 組。
- 清單存在 flash `0xFF0000`。這塊是 16 MB NOR 的最後 64 KB，兩種分割表都沒用到；SDK 的 `FlashMemory` 預設位址 0xFD000 在 fw1 裡面，不能用。OTA 更新不會覆蓋這塊。
- 序列埠 `wifi` 印出清單和目前使用哪一組（不印密碼）。

**中控台**（開發者控制台 → 熱點設定）

1. 填 3 組 SSID、密碼、中控台位址，按「儲存清單」。密碼留空表示沿用已存的。
   - 中控台位址是筆電在那個熱點上的 IP。留空時用閘道，適用筆電自己開的 Windows 熱點（192.168.137.1）。
   - 手機熱點要填筆電連上手機後拿到的 IP，卡片上會列出筆電目前的 IP。
2. 在線板子下一次回報（約 1 秒）就會收到並存進 flash。卡片顯示「已更新 N/N」，裝置表的韌體欄顯示每台目前的 `SSID #組別 ✓`（沒拿到新清單則顯示「舊清單」）。
3. 等全部 ✓ 後，再按那一組的「切換到這組」。那一組會排到第一位，所有板子改連過去。還有板子沒拿到清單時伺服器會拒絕切換，避免有板子不知道新熱點的密碼（可以勾「強制」略過）。
4. 板子要能連到中控台，筆電本身也要在那個熱點上。
5. **切錯熱點救不回來**：如果切到連不上的熱點，例如沒開、密碼錯、連線數超過上限，或中控台位址錯了，所有板子都會斷線，中控台也叫不回它們。恢復方法有兩個：
   - 開一個 SSID、密碼都和新的第 1 組相同的熱點，讓筆電也連上那個熱點，再切回原本的熱點。
   - 逐台用 USB 重燒。重燒會不會清掉 flash 裡的清單，取決於燒錄工具會不會清除 0xFF0000。如果沒清掉，就要先把 flash 清除。

清單存在 `app/hotspots.json`。這個檔不進 git，已列在 `.git/info/exclude`。第一次啟動時會從 `secrets.h` 讀第 1 組。密碼不會出現在 state 廣播、log 或網頁上。

`secrets.h` 也可以編譯預設的第 2、3 組（只有切換時才會用到）：`WIFI_SSID2`/`WIFI_PASS2`/`WIFI_HOST2`、`WIFI_SSID3`/…（見 `secrets.example.h`）。

協定：detections 加上 `"ssid"`、`"wl"`（1–3）、`"wifiv"`。回覆加上 `"wifiv"`（清單檢查碼）、`"wgo"`（切換計數）。板子的 wifiv 不同時，才另外加 `"wifi":[["ssid","pass","host"],...]`。SSID、密碼裡不能有 `"` 或 `\`，因為板子不解跳脫字元，伺服器會擋。FW 2.19 以前的板子回覆格式不變。

**注意**

- Windows 熱點最多連 8 台，8 片板子剛好用滿。
- 手機熱點多半有連線數上限（常見 5–10 台），而且筆電也要連上去。
- 筆電同一張網卡同時連上游又開熱點，會在 5 GHz／2.4 GHz 之間切換而斷訊。
- 熱點要用 2.4 GHz、WPA2。

## FW 2.21：閃燈也閃板載 LED（2026-12-02，編譯通過，尚未上板）

中控台按「閃燈」（維持 6 秒）時，除了 OLED 閃爍，板載藍、綠 LED（variant.h：`LED_B` = D26、`LED_G` = D25，不是 OLED 用的腳）也會每 0.25 秒亮滅一次，方便找出每台板子的實際位置。回覆 blink=0，或 2.5 秒沒收到 blink=1，LED 就關掉。主迴圈不會因此等待。

## FW 2.22：鏡頭自救不設上限、開機錯開、冷開機重試（2026-12-02，編譯通過，尚未上板）

鏡頭卡死時，先在程式內重開通道最多 3 次（開機 12 秒沒有 NN 結果算失敗；fcs 0 時 6 秒）。之後照舊等開機滿 5 分鐘才 sys_reset，次數不設上限，所以約每 5 分鐘重試一次。連續正常 10 分鐘後，AON 計數歸零。鏡頭和 NPU 依槽位錯開 0–3 秒啟動（槽位存在 AON；不知道時用 MAC 決定）。拔電重插的流程：AON 暫存器沒有 magic，就判定是上電，計數從 0 開始；setup() 一開始等 1.5 秒後立刻 sys_reset，讓鏡頭一律在暖開機時初始化（目前只有 sys_reset 救得回鏡頭）。暖開機後 10 秒內沒有 NN 結果就馬上再 sys_reset，不必等 5 分鐘，也不重開通道；上電後最多連續 4 次。用完才改走一般流程，不會放棄。所有等待都會餵 10 秒看門狗。回報新增 `cam`（start/ok/retry/dead/snap）與 `camr`（sys_reset 次數），`nn` 改成無條件進位，有結果就不會是 0。中控台遇到以下情況，那格會標「鏡頭停」：板子回報 nn=0（開機 15 秒後）、狀態是 dead/retry，或預覽要畫面超過 10 秒都沒有新圖。

## FW 2.23：試連其他熱點，失敗一定回 6267（2026-12-02，編譯通過，尚未上板）

第 1 組 6267 是「家」，編譯時寫死在板子裡。中控台的「試連這組」會讓板子去連目標熱點，90 秒內必須連上 Wi-Fi，並從那組的中控台位址拿到回覆；做不到就立刻回 6267。之後每次回報都會帶 `wres`，中控台裝置表會顯示原因：成功、找不到 SSID、密碼錯、連不到中控台。試連成功後，如果在那組上 60 秒沒拿到中控台回覆，就回 6267（顯示 `lost`），不會再去試第三組。斷電或重開一律先連 6267。WiFi.begin 和掃描期間看門狗會暫時放寬到 30 秒，結束後恢復。序列埠可以用 `wifitry N` 測試。FW 2.20–2.22 的板子不看 `wtry`，收到新的切換指令只會回第 1 組。

## FW 2.24：每塊 OLED 每 20 秒重新初始化，回報 `ol`（2026-12-15，8 台 OTA 上板，18/18 塊有回應）

起因：1F 西北、西南角 OLED 不亮，改用筆電 USB 供電後恢復，判定是供電壓降。SSD1306 欠壓重置後停在「顯示關閉」，但仍回 ACK，程式庫察覺不到。EvacOled 新增 `setRefreshPeriod()`（hub_node 設 20 秒）：每塊定期重送初始化（不先關顯示，設計上不閃）、重畫並強制重送顯示開，每次 `update()` 最多做一塊；送不到的照舊標離線、每 2 秒重試。每次回報多帶 `ol`（每塊 OLED 一個字元，1 有回應、0 沒回應，順序同 `OLED_MAP`），中控台攝影機格子用黃字標出沒回應的 OLED。是否看得到閃爍還沒目視確認。
