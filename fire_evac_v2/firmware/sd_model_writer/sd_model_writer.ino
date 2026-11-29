// 不用讀卡機：板子透過 Wi-Fi 從筆電下載模型，寫進自己 SD 卡的 NN_MDL/yolov7_tiny.nb，再讀回來核對。
// 筆電端：在放模型的資料夾執行  python -m http.server 3001（資料夾裡的檔名要叫 yolov7_tiny.nb）
// 板子流程（v3，換成 v6 七類模型）：連熱點 → 開 OTA → 掛載 SD 卡（印容量）→
//   卡上已是 v6：不動，RESULT OK。
//   卡上有別的模型：先改名成 NN_MDL/yolov7_tiny_6cls.bak（不複製、不刪，位元組不變；備份已存在就停下不動）→
//   下載到 .tmp → 讀回算 CRC32 → 改名成正式檔名 → 再讀回核對。
// 還原版（編譯時最前面加 #define WRITER_RESTORE 1）：把 .bak 改回 yolov7_tiny.nb，v6 改名成 yolov7_tiny_v6.nb。
// v3.1：結果另外以 GET /result/<MAC>/<OK|FAIL|INFO>/<說明>/<crc32> 打到筆電 :3001，看 http.server 的 log 就知道每台結果。
// 程式也開 OTA（ota_server.py），寫完之後可以直接無線推 hub_node。序列埠每行 [SD] 開頭，結果是 "[SD] RESULT ..."。
// 編譯：FQBN 加 :08_OTAMode=Enable,06_LoadNNModelSource=sd；Wi-Fi 設定在 secrets.h（不進 git）。
#include <WiFi.h>
#include "AmebaFatFS.h"
#include "OTA.h"
#include "secrets.h"
#include "sd_net.h"
#include <stdlib.h>

#ifdef WRITER_RESTORE
#define FW_TAG "sd_model_writer v3.1 (restore)"
#else
#define FW_TAG "sd_model_writer v3.1"
#endif
#define MODEL_HOST OTA_SERVER_IP        // 筆電熱點 IP
#define MODEL_PORT 3001
#define MODEL_URL "/yolov7_tiny.nb"
// v6 七類（retrain/experiments/small7_results/convert_v6/yolov7_tiny_v6_576x320.nb，SHA-256 a47fa699…0422eb7）
#define NEW_LEN 4505536L
#define NEW_CRC 0x1BEE5528u
// 舊 6 類（SDK variants/common_nn_models/yolov7_tiny.nb）：只用來在序列埠標示備份的是哪一個
#define OLD_LEN 4544192L
#define OLD_CRC 0x4E1E4AD7u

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

char macStr[13];

// FW v3.1: the result also goes to the laptop as  GET /result/<MAC>/<OK|FAIL>/<what>/<crc32>  on MODEL_PORT, so the
// http.server log (stderr) shows every board's outcome without a serial cable. 404 there is expected and harmless.
void result(const char *code, const char *msg, uint32_t crc = 0) {
  Serial.print("[SD] RESULT "); Serial.print(code); Serial.print(": "); Serial.println(msg);
  char url[160]; int k = sprintf(url, "/result/%s/%s/", macStr, code);
  for (const char *m = msg; *m && k < 140; m++) url[k++] = (*m == ' ' || *m == ';' || *m == '(' || *m == ')') ? '_' : *m;
  sprintf(url + k, "/%08lX", (unsigned long)crc);
  for (int i = 0; i < 3; i++) { int s = sd_open(MODEL_HOST, MODEL_PORT, url); if (s >= 0) { char c; sd_read(s, &c, 1); sd_close(s); break; } delay(1000); }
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
  if (!headerDone || !statusOk || contentLen != NEW_LEN) {
    Serial.println("[SD] laptop is not serving the v6 model (wrong size or no HTTP 200)");
    sd_close(sock); return false;
  }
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
  Serial.print("[SD] downloaded "); Serial.print(gotLen); Serial.print(" bytes in "); Serial.print(millis() - t0); Serial.print(" ms crc32="); Serial.println(crc, HEX);
  return gotLen == contentLen && crc == NEW_CRC;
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

const char *modelName(long len, uint32_t crc) {
  if (len == NEW_LEN && crc == NEW_CRC) return "v6 7-class";
  if (len == OLD_LEN && crc == OLD_CRC) return "old 6-class";
  return "unknown";
}

void printFile(const char *tag, const char *path, long len, uint32_t crc) {
  Serial.print("[SD] "); Serial.print(tag); Serial.print(" "); Serial.print(path);
  Serial.print(" size="); Serial.print(len); Serial.print(" crc32="); Serial.print(crc, HEX);
  Serial.print(" ("); Serial.print(modelName(len, crc)); Serial.println(")");
}

void setup() {
  Serial.begin(115200);
  Serial.println("[SD] boot " FW_TAG);
  int st = WL_IDLE_STATUS;
  while (st != WL_CONNECTED) { st = WiFi.begin(ssid, pass); delay(2000); }
  Serial.print("[SD] IP="); Serial.println(WiFi.localIP());
  byte mac[6]; WiFi.macAddress(mac);
  sprintf(macStr, "%02X%02X%02X%02X%02X%02X", mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
  Serial.print("[SD] MAC "); Serial.println(macStr);
  ota.start_OTA_threads(OTA_SERVER_PORT, otaServer);   // whatever happens below, hub_node can be pushed back by OTA

  if (!fs.begin()) { result("FAIL", "SD card mount failed (no card / bad card / not FAT32)"); return; }
  Serial.print("[SD] root="); Serial.print(fs.getRootPath());
  Serial.print(" free MB="); Serial.print((long)(fs.get_free_space() / 1024 / 1024));
  Serial.print(" used MB="); Serial.println((long)(fs.get_used_space() / 1024 / 1024));

  char dir[64], tmp[96], fin[96], bak[96], v6[96];
  sprintf(dir, "%sNN_MDL", fs.getRootPath());
  sprintf(tmp, "%sNN_MDL/yolov7_tiny.tmp", fs.getRootPath());
  sprintf(fin, "%sNN_MDL/yolov7_tiny.nb", fs.getRootPath());
  sprintf(bak, "%sNN_MDL/yolov7_tiny_6cls.bak", fs.getRootPath());
  sprintf(v6, "%sNN_MDL/yolov7_tiny_v6.nb", fs.getRootPath());
  if (!fs.exists(dir)) fs.mkdir(dir);

  long len = 0, len2 = 0; uint32_t crc = 0, crc2 = 0;
  bool haveFin = fs.exists(fin) && readBack(fin, len, crc);
  bool haveBak = fs.exists(bak) && readBack(bak, len2, crc2);
  if (haveFin) printFile("now", fin, len, crc); else { Serial.print("[SD] now "); Serial.print(fin); Serial.println(" missing"); }
  if (haveBak) printFile("backup", bak, len2, crc2);

#ifdef WRITER_RESTORE
  if (!haveBak) { result("FAIL", "no backup to restore; nothing changed"); return; }
  if (haveFin) {
    if (fs.exists(v6)) fs.remove(v6);
    if (!fs.rename(fin, v6)) { result("FAIL", "rename current model aside; nothing changed"); return; }
  }
  if (!fs.rename(bak, fin)) { result("FAIL", "rename backup back (current model is at yolov7_tiny_v6.nb)"); return; }
  if (!readBack(fin, len, crc) || len != len2 || crc != crc2) { result("FAIL", "restored file differs"); return; }
  printFile("RESULT OK restored", fin, len, crc); result("OK", "restored", crc);
#else
  if (haveFin && len == NEW_LEN && crc == NEW_CRC) { printFile("RESULT OK already installed", fin, len, crc); result("OK", "already installed", crc); return; }
  if (haveFin) {
    if (haveBak) { result("FAIL", "backup already exists and current model is not v6; nothing changed"); return; }
    if (!fs.rename(fin, bak)) { result("FAIL", "could not rename current model to backup; nothing changed"); return; }
    if (!readBack(bak, len2, crc2) || len2 != len || crc2 != crc) { result("FAIL", "backup read-back differs"); return; }
    printFile("backed up", bak, len2, crc2); result("INFO", len2 == OLD_LEN && crc2 == OLD_CRC ? "backed up old 6-class" : "backed up unknown model", crc2);
  }
  long dlLen = 0, rbLen = 0; uint32_t dlCrc = 0, rbCrc = 0;
  if (!download(tmp, dlLen, dlCrc)) { result("FAIL", "download (old model kept as yolov7_tiny_6cls.bak)"); return; }
  if (!readBack(tmp, rbLen, rbCrc) || rbLen != dlLen || rbCrc != dlCrc) {
    Serial.print("[SD] read-back len="); Serial.print(rbLen); Serial.print(" crc="); Serial.println(rbCrc, HEX);
    result("FAIL", "read-back mismatch"); return;
  }
  if (fs.exists(fin)) { result("FAIL", "destination appeared; preserved"); return; }
  if (!fs.rename(tmp, fin)) { result("FAIL", "rename"); return; }
  if (!readBack(fin, rbLen, rbCrc) || rbLen != NEW_LEN || rbCrc != NEW_CRC) { result("FAIL", "final file missing or differs"); return; }
  printFile("RESULT OK installed", fin, rbLen, rbCrc); result("OK", "installed", rbCrc);
#endif
}

void loop() { delay(1000); }
