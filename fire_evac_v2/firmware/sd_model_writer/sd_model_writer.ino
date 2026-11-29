// 不用讀卡機：板子透過 Wi-Fi 從筆電下載模型，寫進自己 SD 卡的 NN_MDL/yolov7_tiny.nb，再讀回來核對。
// 筆電端：在放模型的資料夾執行  python -m http.server 3001
// 板子流程：連熱點 → 掛載 SD 卡（印容量）→ 下載到 .tmp → 讀回算 CRC32 → 改名成正式檔名 → 印出大小與 CRC32。
// 程式也開 OTA（ota_server.py），寫完之後可以直接無線推 hub_node。
// 編譯：FQBN 加 :08_OTAMode=Enable,06_LoadNNModelSource=sd；Wi-Fi 設定在 secrets.h（不進 git）。
#include <WiFi.h>
#include "AmebaFatFS.h"
#include "OTA.h"
#include "secrets.h"
#include "sd_net.h"
#include <stdlib.h>

#define FW_TAG "sd_model_writer v2"
#define MODEL_HOST OTA_SERVER_IP        // 筆電熱點 IP
#define MODEL_PORT 3001
#define MODEL_URL "/yolov7_tiny.nb"

char ssid[] = WIFI_SSID;
char pass[] = WIFI_PASS;
char otaServer[] = OTA_SERVER_IP;
OTA ota;
AmebaFatFS fs;
static uint8_t buf[4096];

uint32_t crc32Update(uint32_t c, const uint8_t *p, size_t n) {
  c = ~c;
  while (n--) {
    c ^= *p++;
    for (int k = 0; k < 8; k++) c = (c >> 1) ^ (0xEDB88320u & (0u - (c & 1)));
  }
  return ~c;
}

bool download(const char *path, long &gotLen, uint32_t &crc) {
  int sock = sd_open(MODEL_HOST, MODEL_PORT, MODEL_URL);
  if (sock < 0) { Serial.println("[SD] connect/request failed"); return false; }
  char line[256]; int used = 0; long contentLen = -1; bool statusOk = false, headerDone = false;
  unsigned long t0 = millis();
  while (millis() - t0 < 10000) {
    char ch; if (sd_read(sock, &ch, 1) != 1) break;
    if (ch == '\n') {
      line[used] = 0;
      if (used == 0) { headerDone = true; break; }
      if (!strncmp(line, "HTTP/", 5)) statusOk = strstr(line, " 200 ") != NULL;
      if (!strncasecmp(line, "Content-Length:", 15)) contentLen = strtol(line + 15, NULL, 10);
      used = 0;
    } else if (ch != '\r') {
      if (used >= (int)sizeof(line)-1) break;
      line[used++] = ch;
    }
  }
  Serial.print("[SD] Content-Length="); Serial.println(contentLen);
  if (!headerDone || !statusOk || contentLen != 4544192L) { sd_close(sock); return false; }
  fs.remove(path);
  File f = fs.open(path);
  if (!f) { Serial.println("[SD] open for write failed"); sd_close(sock); return false; }
  gotLen = 0; crc = 0;
  t0 = millis();
  unsigned long lastByte = millis(), lastPrint = 0;
  while (gotLen < contentLen && millis() - lastByte < 15000) {
    int want = contentLen - gotLen;
    if (want > (int)sizeof(buf)) want = sizeof(buf);
    int n = sd_read(sock, buf, want);
    if (n <= 0) break;
    if (f.write(buf, n) != (size_t)n) { Serial.println("[SD] short write"); break; }
    crc = crc32Update(crc, buf, n);
    gotLen += n;
    lastByte = millis();
    if (millis() - lastPrint > 2000) { lastPrint = millis(); Serial.print("[SD] "); Serial.print(gotLen * 100 / contentLen); Serial.println("%"); }
  }
  f.close();
  sd_close(sock);
  Serial.print("[SD] downloaded "); Serial.print(gotLen); Serial.print(" bytes in "); Serial.print(millis() - t0); Serial.println(" ms");
  return gotLen == contentLen && crc == 0x4E1E4AD7u;
}

bool readBack(const char *path, long &len, uint32_t &crc) {
  File f = fs.open(path);
  if (!f) return false;
  len = 0; crc = 0;
  int n;
  while ((n = f.read(buf, sizeof(buf))) > 0) { crc = crc32Update(crc, buf, n); len += n; }
  f.close();
  return true;
}

void setup() {
  Serial.begin(115200);
  Serial.println("[SD] boot " FW_TAG);
  int st = WL_IDLE_STATUS;
  while (st != WL_CONNECTED) { st = WiFi.begin(ssid, pass); delay(2000); }
  Serial.print("[SD] IP="); Serial.println(WiFi.localIP());
  ota.start_OTA_threads(OTA_SERVER_PORT, otaServer);

  if (!fs.begin()) { Serial.println("[SD] RESULT FAIL: SD card mount failed (no card / bad card / not FAT32)"); return; }
  Serial.print("[SD] root="); Serial.print(fs.getRootPath());
  Serial.print(" free MB="); Serial.print((long)(fs.get_free_space() / 1024 / 1024));
  Serial.print(" used MB="); Serial.println((long)(fs.get_used_space() / 1024 / 1024));

  char dir[64], tmp[96], fin[96];
  sprintf(dir, "%sNN_MDL", fs.getRootPath());
  sprintf(tmp, "%sNN_MDL/yolov7_tiny.tmp", fs.getRootPath());
  sprintf(fin, "%sNN_MDL/yolov7_tiny.nb", fs.getRootPath());
  if (!fs.exists(dir)) fs.mkdir(dir);

  long dlLen = 0, rbLen = 0; uint32_t dlCrc = 0, rbCrc = 0;
  if (fs.exists(fin)) {
    if (readBack(fin, rbLen, rbCrc) && rbLen == 4544192L && rbCrc == 0x4E1E4AD7u)
      Serial.println("[SD] RESULT OK: existing model verified");
    else Serial.println("[SD] RESULT FAIL: existing model differs; preserved");
    return;
  }
  if (!download(tmp, dlLen, dlCrc)) { Serial.println("[SD] RESULT FAIL: download"); return; }
  if (!readBack(tmp, rbLen, rbCrc) || rbLen != dlLen || rbCrc != dlCrc) {
    Serial.print("[SD] RESULT FAIL: read-back mismatch len="); Serial.print(rbLen); Serial.print(" crc="); Serial.println(rbCrc, HEX);
    return;
  }
  if (fs.exists(fin)) { Serial.println("[SD] RESULT FAIL: destination appeared; preserved"); return; }
  if (!fs.rename(tmp, fin)) { Serial.println("[SD] RESULT FAIL: rename"); return; }
  if (!readBack(fin, rbLen, rbCrc) || rbLen != dlLen || rbCrc != dlCrc) { Serial.println("[SD] RESULT FAIL: final file missing"); return; }
  Serial.print("[SD] RESULT OK "); Serial.print(fin); Serial.print(" size="); Serial.print(rbLen);
  Serial.print(" crc32="); Serial.println(rbCrc, HEX);
}

void loop() { delay(1000); }
