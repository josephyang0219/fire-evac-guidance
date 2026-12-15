/*
  HUB 8735 Ultra camera node — ONE sketch for every board (draft, not yet tested on hardware)

  No per-board settings: each board identifies itself by its Wi-Fi MAC address.
  The laptop server keeps a table  MAC -> position (1N 1W 1S 1E 2N 2W 2S 2E)  that you edit in the console
  (開發者控制台 → 裝置配置). Swapping boards around = change the dropdown, no re-flashing.

  Every 1 s (FW 2.11; 2.6-2.10 every 200 ms):  POST /api/dev/<MAC>/detections   {"seq","fps","fw","dets":[[cls,cx,cy,w,h,conf],...]}
    FW 2.20 adds "ssid" (hotspot in use), "wl" (its entry 1..3), "wifiv" (hotspot list version); the reply then carries
    "wifiv"/"wgo" and, while the board is behind, "wifi":[["ssid","pass","host"],...] (see "Wi-Fi list" below)
  Server answers: {"leds":["E","S"],"junctions":[{"id":"J(-1,1)","dir":"S"},...9 items],"slot":"1N","node":"N","blink":0,"snap":0}
    slot/node  position assigned in the console ("" = not assigned yet -> displays show "waiting")
    junctions  1F: one direction per junction J(i,j) at (i*99, j*99) mm, dir = N/S/E/W/UP/DOWN/X
    leds       old per-board LED list, still sent for compatibility; this sketch no longer uses it
    blink      1 = flash the displays (console "閃燈" button, to find this board physically); FW 2.21: also the on-board LEDs
    snap       1 = also upload a JPEG snapshot (console preview / "遮鏡頭指認" wizard)

  Which junction OLEDs a board drives is the OLED_MAP table below (by slot), not the server. Layout (2026-11-18, wiring_8hub/):
  the 8 camera HUBs drive all 18 ceiling OLEDs (1F + 2F, 9 each), no display-only HUBs, no multiplexer:
    corner OLED  -> Bus::Wire0 0x3C (Pin3 SDA / Pin4 SCL)   enters the breadboard seat through the new side window
    cross-arm    -> Bus::Wire1 0x3C (Pin0 SDA / Pin1 SCL)   enters through the seat's inner window
    centre       -> the N board's Bus::Soft 0x3C (Pin18 SDA / Pin19 SCL) -> N boards drive 3, the others 2 (2.13; was S)
  All 18 OLEDs keep the factory address 0x3C (no resoldering, 2026-11-23). All three buses are SOFTWARE I2C in
  EvacOled (2026-11-24): with camera + NN + SD running, the HAL hardware I2C never completed a transfer on the board
  (cause unknown), while software I2C worked (wire1_test v12, 18-29 ms per screen). Nothing in this sketch may touch
  pins 0, 1, 3, 4, 18, 19 (no Wire.begin(), pinMode(), SPI ...).
  Displays are drawn by the EvacOled library (oled_fw/libraries/EvacOled, pass it with --library).

  Board package: Realtek AmebaPro2 (Arduino IDE). Model: our yolov7_tiny.nb swapped into the SDK (DEFAULT_YOLOV7TINY), Tools -> NN Model Load from: Flash.

  OTA (wireless update): build with  python fire_evac_v2/tools/build_hub_node.py --ota  (FQBN ...:08_OTAMode=Enable,
  06_LoadNNModelSource=sd). That compiles a generated copy that defines Arduino_OTA_MODE (the SDK does NOT pass it to the
  compiler, despite boards.txt) and reads the model from the SD card. Without it this sketch behaves as before. With it:
    - the SDK's OTA threads report to fire_evac_v2/tools/ota_server.py (OTA_SERVER_IP:OTA_SERVER_PORT) and listen on TCP 5000
    - the model is read from the SD card: sd:/NN_MDL/yolov7_tiny.nb (the SDK refuses a flash model when OTA is on)
    - while an update runs the displays show "更新中" (no direction) and no detections are posted
    - every 30 s the board tells the OTA server its MAC / FW / slot (POST /api/nodeinfo), so the server can name boards
  Identity stays a runtime thing (MAC -> slot on the main server), so all 8 boards take the same ota.bin. See README.md.
  Wi-Fi / server addresses can be overridden in secrets.h (not in git, copy secrets.example.h).
*/
#include "WiFi.h"
#include "sys_api.h"                    // sys_reset(): Wi-Fi watchdog reboot
#include "WDT.h"                        // FW 2.8: hardware watchdog (wdt_api.h); FW 2.11: AON watchdog, see wdtUse()
#include "hub_net.h"                    // FW 2.8: HTTP POST with a hard time limit (hub_net.c)
#include "StreamIO.h"
#include "VideoStream.h"
#include "NNObjectDetection.h"
#include <EvacOled.h>
#if defined(Arduino_OTA_MODE) && !defined(Arduino_LOAD_MODEL_SD)
#error "OTA build needs the SD card model: FQBN ...:08_OTAMode=Enable,06_LoadNNModelSource=sd (use tools/build_hub_node.py --ota)"
#endif
#if __has_include("secrets.h")
#include "secrets.h"                    // local Wi-Fi / server settings, not in git (copy secrets.example.h)
#endif
// No ObjectClassList.h: the board only sends class indices; the server maps them to names (evac.CLASSES).

// ---------- same for every board ----------
#ifndef WIFI_SSID
#define WIFI_SSID "FireDemo"            // laptop hotspot
#endif
#ifndef WIFI_PASS
#define WIFI_PASS "firedemo123"
#endif
#ifndef EVAC_SERVER_IP
#define EVAC_SERVER_IP "192.168.137.1"  // laptop address on the hotspot
#endif
#ifndef EVAC_SERVER_PORT
#define EVAC_SERVER_PORT 8000
#endif
#ifndef OTA_SERVER_IP
#define OTA_SERVER_IP EVAC_SERVER_IP    // tools/ota_server.py, normally on the same laptop
#endif
#ifndef OTA_SERVER_PORT
#define OTA_SERVER_PORT 3000
#endif
// FW 2.20: up to 3 hotspots, switched by hand in the console only (see "Wi-Fi list" further down). WIFI_SSID / WIFI_PASS = entry 1; WIFI_SSID2 / WIFI_PASS2 /
// WIFI_HOST2 and ..3 are optional. WIFI_HOSTn = the laptop's address on that hotspot ("" = the gateway, i.e. the laptop
// itself when it hosts the hotspot). The console can replace the whole list at run time (saved in flash).
#ifndef WIFI_HOST
#define WIFI_HOST EVAC_SERVER_IP
#endif
char SERVER[16] = EVAC_SERVER_IP;       // FW 2.20: the laptop on the hotspot in use (set by wlJoin)
const int   PORT = EVAC_SERVER_PORT;
const char* FW = "2.24";               // bump for every OTA release: the OTA server checks it after the reboot
extern int wlCur;                       // FW 2.20 Wi-Fi list (defined further down; used by the serial test commands)
void wlPrint(); void wlSwitch(int k, const char* why); const char* wlSsid(); void wlStartTry(int k);
#define WL_MAX 3                        // here, not with the rest: the Arduino builder puts its prototypes above the sketch's own code
struct WlEntry { char ssid[33]; char pass[65]; char host[16]; };
struct WlStore { uint32_t magic; uint32_t ver; WlEntry e[WL_MAX]; uint32_t crc; };

// ---------- junction OLEDs: which displays this position drives (EDIT HERE) ----------
// One row per OLED: slot = console position (1N 1E 1S 1W 2N ...) + an EvacOled SlotConfig whose id is the junction id the
// server sends (1F "J(i,j)", 2F "J2(i,j)"). top = where the screen's top edge (= the pin header side) points, from
// wiring_8hub/wiring_8hub.json; ceiling = true (mounted face down, seen from below). Verify top once mounted.
// FW 2.11 (2026-12-01): tops checked against the as-built table (115 repo, branch claude/oled-asbuilt da263b16,
// oled_layout_8hub/OLED個別配置表.md): only the S seats differed -- SE corner S->W, centre S->N, both floors.
// Corner = Wire0 Pin3/4 = the OLED on the camera's right, cross-arm = Wire1 Pin0/1 = the one in front (user, 12-01).
// FW 2.13 (12-01): the centre OLED is wired to the N board's Pin18/19 (user: "2N ... 第三塊是中間位置，對應腳位 1819";
// the as-built centre hole is on the north arm, (0,9)), not the S board. top stays N: it is the compass direction of
// the screen's top edge in the floor plan, fixed by the hole, whichever board drives it. N boards 3 OLEDs, S boards 2.
// FW 2.14 (12-01): direction test (server /api/dirtest, N/E/S/W, photos from below): on 2F the 5 cross OLEDs were right,
// all 4 corners showed the asked direction turned 90 deg clockwise (N->E, E->S, ...), i.e. a pure rotation, mirroring
// fine -> each 2F corner top one step clockwise. 1F corners not tested yet (boards off), left as they were.
// software I2C pins per bus (Arduino pin numbers); the wiring is unchanged from the Wire/Wire1 days
#define CORNER_SDA_PIN 3                // PE_4
#define CORNER_SCL_PIN 4                // PE_3
#define ARM_SDA_PIN 0                   // PF_2
#define ARM_SCL_PIN 1                   // PF_1
#define SOFT_SDA_PIN 18                 // PF_5, centre OLED on the N boards (2.13)
#define SOFT_SCL_PIN 19                 // PF_6
#ifndef EVAC_CORNER_ADDR
#define EVAC_CORNER_ADDR 0x3C
#endif
using namespace evac;
#define OLED(id, bus, addr, top) {id, bus, addr, kNoMux, Panel::P128x64, Compass::top, true}
struct SlotOled { const char* slot; SlotConfig cfg; };
const SlotOled OLED_MAP[] = {
  // 1F                    junction     bus         address            screen top
  {"1N", OLED("J(-1,1)",  Bus::Wire0, EVAC_CORNER_ADDR, S)},    // NW corner (2.17: E->S, as 2F in 2.14)
  {"1N", OLED("J(0,1)",   Bus::Wire1, 0x3C,             S)},    // N cross-arm middle
  {"1N", OLED("J(0,0)",   Bus::Soft,  0x3C,             N)},    // centre: software I2C Pin18/19 (2.13: on the N board, as wired)
  {"1E", OLED("J(1,1)",   Bus::Wire0, EVAC_CORNER_ADDR, W)},    // NE corner (2.17: S->W)
  {"1E", OLED("J(1,0)",   Bus::Wire1, 0x3C,             W)},    // E cross-arm middle
  {"1S", OLED("J(1,-1)",  Bus::Wire0, EVAC_CORNER_ADDR, N)},    // SE corner (2.11: S->W, as-built hole; 2.17: W->N)
  {"1S", OLED("J(0,-1)",  Bus::Wire1, 0x3C,             N)},    // S cross-arm middle
  {"1W", OLED("J(-1,-1)", Bus::Wire0, EVAC_CORNER_ADDR, E)},    // SW corner (2.17: N->E)
  {"1W", OLED("J(-1,0)",  Bus::Wire1, 0x3C,             E)},    // W cross-arm middle
  // 2F: same layout (corners 0.5-1.75 mm further out, see wiring_8hub/README.md)
  {"2N", OLED("J2(-1,1)",  Bus::Wire0, EVAC_CORNER_ADDR, S)},   // 2.14: E->S (12-01 photo test)
  {"2N", OLED("J2(0,1)",   Bus::Wire1, 0x3C,             S)},
  {"2N", OLED("J2(0,0)",   Bus::Soft,  0x3C,             N)},   // 2.13: centre on the N board
  {"2E", OLED("J2(1,1)",   Bus::Wire0, EVAC_CORNER_ADDR, W)},   // 2.14: S->W
  {"2E", OLED("J2(1,0)",   Bus::Wire1, 0x3C,             W)},
  {"2S", OLED("J2(1,-1)",  Bus::Wire0, EVAC_CORNER_ADDR, N)},   // 2.11: S->W; 2.14: W->N
  {"2S", OLED("J2(0,-1)",  Bus::Wire1, 0x3C,             N)},
  {"2W", OLED("J2(-1,-1)", Bus::Wire0, EVAC_CORNER_ADDR, E)},   // 2.14: N->E
  {"2W", OLED("J2(-1,0)",  Bus::Wire1, 0x3C,             E)},
};
const int N_MAP = sizeof(OLED_MAP) / sizeof(SlotOled);
// FW 2.19 (12-01): 5 s -> 15 s. 23:23-23:33 336D logged 8 "link lost" in 10 min (OLEDs dark ~1.3 s each), most likely the
// laptop radio switching between its 5 GHz uplink (ch149) and the 2.4 GHz hotspot (ch11): replies late or cut off. Now the
// last direction stays up for LINK_TIMEOUT_MS without a complete reply, and a failed / cut-off POST is resent at once.
// REBOOT_MS (60 s without a reply -> sys_reset) is unchanged.
const unsigned long LINK_TIMEOUT_MS = 15000;  // no complete reply this long -> displays go dark (no stale arrow); 2.11: was 3 s at
                                              // 5 reports/s, now 5 s at 1/s (same as the server's 5 s "online" window)
// Wi-Fi watchdog (FW 2.5, 2026-11-25): two boards dropped off the hotspot and never came back -- setup() was the only
// place that joined Wi-Fi. Now: Wi-Fi down -> rejoin (at most every 5 s); still no server reply after REBOOT_MS -> reboot,
// which also restarts the OTA threads and the camera cleanly. Never while an OTA download is running (otaInLoop()).
const unsigned long WIFI_RETRY_MS = 5000;
const unsigned long REBOOT_MS = 60000;
unsigned long lastWifiTry = 0;
const unsigned long POST_MS = 1000;    // detections: 1 per second (FW 2.11; 2.6-2.10: 200 ms = 5/s, 8 boards = 40 POST/s on
                                       // one hotspot, suspected of overloading Wi-Fi / lwIP when 333A and 33C1 hung on 11-29)
const unsigned long SNAP_MS = 2000;    // FW 2.8: preview snapshots at most one every 2 s (was 500 ms)
// FW 2.8 (2026-11-26): with the camera wall open three of four boards froze for good -- loop() sat in a blocking
// client.write() of a snapshot (SDK send timeout 30 s, connect has none), so the 60 s reboot below never ran.
// Now every POST has one hard time limit (hub_net.c) and a hardware watchdog resets the board if loop() stops.
const uint32_t POST_BUDGET_MS = 1500;  // detections / node info: connect + send + reply
const uint32_t SNAP_BUDGET_MS = 2000;  // one JPEG (~15 KB): give up and drop this frame after 2 s
const uint32_t WDT_MS = 10000;         // hardware watchdog: no wdtRefresh() for 10 s -> reset
// FW 2.11 (2026-11-29): 2.8-2.10 used WDT wdt(0), the normal ("vendor") watchdog, and two boards still hung for good
// (333A, 33C1: no reports, no serial output, no reset). Now the always-on (AON) watchdog by default: HUB_WDT_AON 0 builds
// the old behaviour. The SDK's WDT class only wraps wdt_api (watchdog_init_arduino(ms, aon) / start / refresh / stop,
// liboutsrc.a wdt_api.c), so this sketch calls those directly and can switch at run time for the serial test below.
#ifndef HUB_WDT_AON
#define HUB_WDT_AON 1
#endif
int wdtAon = -1;                       // watchdog in use: 0 normal, 1 AON, -1 not started yet
void wdtRefresh() { if (wdtAon >= 0) watchdog_refresh(); }
const uint32_t WDT_BOOT_MS = 30000;    // FW 2.11: during setup() (Wi-Fi join ~7 s per try, camera + SD model ~2 s)
uint32_t wdtMs = WDT_MS;               // FW 2.23: the span wdtUse() set last (30 s in setup, 10 s after); wdtSpan() returns to it
void wdtUse(int aon, uint32_t ms = WDT_MS) {
  wdtMs = ms;
  if (wdtAon >= 0) watchdog_stop();    // stops the one that runs now (wdt_api remembers which)
  watchdog_init_arduino(ms, aon);
  watchdog_start();
  wdtAon = aon;
  Serial.print("watchdog on ("); Serial.print(ms / 1000); Serial.print(" s, "); Serial.print(aon ? "AON" : "normal"); Serial.println(")");
}
// AON boot reason register (rtl8735b_aon_type.h AON_REG_AON_BOOT_REASON, 0x40009104): bit0 = reset by the normal
// (vendor) watchdog, bit1 = reset by the AON watchdog, both write-1-to-clear. Printed and cleared at boot.
volatile uint32_t* const AON_BOOT_REASON = (volatile uint32_t*)0x40009104;
uint32_t bootReason = 0;
volatile const char* loopAt = "setup";   // FW 2.11: last step loop() reached (stallTask)
volatile uint32_t loopBeat = 0;
#define AT(x) (loopAt = (x))
bool camFake = false;                    // FW 2.16 test: "camdead" = act as if no NN result comes (until reboot)
// Serial test commands (115200, one per line), to prove the watchdog resets a stuck loop():
//   wdt0 / wdt1   switch to the normal / AON watchdog      hang N   loop() sleeps N s in delay() without refreshing
//   spin N        loop() busy-waits N s (other tasks run)   lock     interrupts off + endless loop (hard lock)
//   wdtinfo       which watchdog, uptime, boot reason
//   wifi          (2.20) hotspot list (no passwords) and the one in use     wifitry N (2.23) try entry N like the console
//   camdead       (2.16) pretend the camera is dead: 3 channel restarts 12 s apart, then sys_reset (from 5 min after boot)
void testCmd(String c) {
  c.trim();
  int n = c.indexOf(' ') > 0 ? c.substring(c.indexOf(' ') + 1).toInt() : 15;
  if (c == "wdt0" || c == "wdt1") { wdtUse(c == "wdt1"); return; }
  if (c.startsWith("wifitry")) { wlStartTry(n - 1); return; }   // FW 2.23 test: wifitry 2 = try entry 2 (1 = home)
  if (c == "wifi") { wlPrint(); Serial.print("[WIFI] in use #"); Serial.print(wlCur + 1); Serial.print(" "); Serial.print(wlSsid()); Serial.print(", server "); Serial.println(SERVER); return; }
  if (c == "camdead") { camFake = true; Serial.println("[TEST] camdead: NN results ignored until reboot"); return; }
  if (c == "wdtinfo") {
    Serial.print("[TEST] wdt="); Serial.print(wdtAon); Serial.print(" up="); Serial.print(millis() / 1000);
    Serial.print(" s boot reason 0x"); Serial.println(bootReason, HEX); return;
  }
  if (c.startsWith("hang") || c.startsWith("spin")) {
    bool spin = c.startsWith("spin");
    Serial.print("[TEST] "); Serial.print(spin ? "spin " : "hang "); Serial.print(n); Serial.print(" s, wdt=");
    Serial.println(wdtAon ? "AON" : "normal");
    unsigned long t0 = millis();
    for (int s = 1; s <= n; s++) {
      if (spin) while (millis() - t0 < (unsigned long)s * 1000) { }
      else delay(1000);
      Serial.print("[TEST] stuck "); Serial.print(s); Serial.println(" s");
    }
    Serial.println("[TEST] still alive: the watchdog did NOT reset"); return;
  }
  if (c == "lock") {
    Serial.print("[TEST] lock: interrupts off, wdt="); Serial.println(wdtAon ? "AON" : "normal");
    delay(50);
    __disable_irq();
    while (1) { }
  }
}
// FW 2.11: stall reporter. loop() marks where it is (AT("...")); a separate higher-priority task prints that mark when
// loop() has not come round for 5 s and again at 8 s, i.e. just before the 10 s watchdog reset, so the serial log
// (tools/com_logger.ps1) keeps the step that hung. 2026-11-29: right after watchdog resets, 405B stalled in loop()
// several times in a row and was reset each time -- this finds out where.
void stallTask(void*) {
  uint32_t reported = 0;
  for (;;) {
    vTaskDelay(500 / portTICK_PERIOD_MS);
    uint32_t beat = loopBeat, idle = millis() - beat;
    if (!beat || idle < 5000) { reported = 0; continue; }
    if (reported < 1 || (reported < 2 && idle >= 8000)) {
      reported++;
      Serial.print("[STALL] loop() stuck "); Serial.print(idle / 1000); Serial.print(" s at "); Serial.print((const char*)loopAt);
      Serial.print(", up "); Serial.print(millis() / 1000); Serial.println(" s");
    }
  }
}
void serialCmd() {
  static String line;
  while (Serial.available()) {
    char ch = Serial.read();
    if (ch == '\n' || ch == '\r') { if (line.length()) { AT("test command"); testCmd(line); } line = ""; }
    else if (line.length() < 24) line += ch;
  }
}
unsigned long lastPost = 0;
// FW 2.21 (2026-12-02): "閃燈" also blinks the on-board LEDs (variant.h: LED_B = D26 blue, LED_G = D25 green; not an OLED
// pin), so a board can be found by its LED. Toggled every LED_BLINK_MS from the top of loop() (no delay); stops when a
// reply says blink 0, or LED_HOLD_MS after the last reply that said blink 1 (no reply = no stale blinking).
const unsigned long LED_BLINK_MS = 250, LED_HOLD_MS = 2500;
unsigned long ledUntil = 0, ledToggledAt = 0;
bool ledOn = false;
void ledSet(bool on) { ledOn = on; digitalWrite(LED_B, on ? HIGH : LOW); digitalWrite(LED_G, on ? HIGH : LOW); }
void ledTick() {
  if (!ledUntil) return;
  if ((long)(millis() - ledUntil) >= 0) { ledUntil = 0; ledSet(false); return; }
  if (millis() - ledToggledAt >= LED_BLINK_MS) { ledToggledAt = millis(); ledSet(!ledOn); }
}

#define MAX_OWN 4
SlotConfig own[MAX_OWN]; int N_OWN = 0;       // this slot's displays (EvacOled keeps a pointer to this array)
EvacOled oled;
String mySlot = "?";                 // "?" = nothing received yet, so the first reply always runs defineSlot()
unsigned long lastReply = 0;
bool linkLost = false;
unsigned long linkRetries = 0, linkRetryFails = 0;     // FW 2.19
// a usable reply: has "slot" and the JSON object is closed (a reply cut off by the 2 KB buffer or a dropped link is not)
bool replyComplete(const String& r) {
  if (r.indexOf("\"slot\":") < 0) return false;
  int e = r.length() - 1;
  while (e >= 0 && (r[e] == ' ' || r[e] == 13 || r[e] == 10)) e--;   // CR, LF
  return e >= 0 && r[e] == '}';
}
#ifdef Arduino_OTA_MODE
unsigned long otaInfoAt = 0;          // next node-info report to the OTA server (0 = now)
#endif

CameraSetting camIsp;                // FW 2.9: per-board ISP tuning from the server (SDK examples ISPControl/*)
int ispApplied = 0;                  // "ispv" of the reply last applied (0 = SDK defaults)
// FW 2.9 (2026-11-26): camera tuning per board without reflashing. The reply carries "ispv" (checksum, 0 = defaults) and
// "isp":{"awb":0,"red":400,"blue":300,"sat":30,"con":50,"bri":0,"gray":0} (any subset; ranges checked by the SDK and
// the server). A new ispv -> back to the SDK defaults, then set the keys that are there, then one line on the serial port.
// The ISP is the sensor's, so this also changes what the NN sees (gray=1 or very low sat may cost detections).
void applyIsp(const String& resp) {
  int v = jInt(resp, "ispv");
  if (v == ispApplied) return;
  ispApplied = v;
  camIsp.reset();
  String line = "[ISP] v" + String(v) + ":";
  int p = resp.indexOf("\"isp\":{");
  if (v && p >= 0) {
    String o = resp.substring(p + 6, resp.indexOf('}', p) + 1);       // just the isp object, so keys cannot collide
    if (jHas(o, "awb"))  { int x = jInt(o, "awb");  camIsp.setAWB(x);          line += " awb=" + String(x); }
    if (jHas(o, "red"))  { int x = jInt(o, "red");  camIsp.setRedBalance(x);   line += " red=" + String(x); }
    if (jHas(o, "blue")) { int x = jInt(o, "blue"); camIsp.setBlueBalance(x);  line += " blue=" + String(x); }
    if (jHas(o, "sat"))  { int x = jInt(o, "sat");  camIsp.setSaturation(x);   line += " sat=" + String(x); }
    if (jHas(o, "con"))  { int x = jInt(o, "con");  camIsp.setContrast(x);     line += " con=" + String(x); }
    if (jHas(o, "bri"))  { int x = jInt(o, "bri");  camIsp.setBrightness(x);   line += " bri=" + String(x); }
    if (jHas(o, "gray")) { int x = jInt(o, "gray"); camIsp.setGrayMode(x);     line += " gray=" + String(x); }
  } else line += " SDK defaults";
  Serial.println(line);
}

// FW 2.24 (2026-12-15): 1F NW + SW corner OLEDs stayed dark (NW reported "none" since 12-02) and lit up again once the
// boards were powered from the laptop's USB -> supply sag. An SSD1306 that browns out resets to "display off" but still
// ACKs, so the library never noticed. Now every OLED gets its init sequence (without the leading display-off, no flicker)
// plus a full redraw every OLED_REFRESH_MS, one display per update(); one that does not ACK goes offline and is retried
// every 2 s as before. Each report also carries "ol": one char per own OLED, '1' = answering, '0' = not (console shows it).
const uint32_t OLED_REFRESH_MS = 20000;
String oledStates() { String o; for (int k = 0; k < N_OWN; k++) o += oled.online(k) ? '1' : '0'; return o; }

void defineSlot(const String& slot) {
  oled.setAll(Sign::Off); oled.update();      // blank the old position's displays before re-pointing the library
  mySlot = slot; N_OWN = 0; camSlotSave(slot);   // FW 2.22: slot kept in AON for the next boot's stagger
  for (int r = 0; r < N_MAP && N_OWN < MAX_OWN; r++)
    if (slot == OLED_MAP[r].slot) own[N_OWN++] = OLED_MAP[r].cfg;
  uint8_t ok = oled.begin(own, N_OWN);
  oled.setRefreshPeriod(OLED_REFRESH_MS);     // FW 2.24: re-init + redraw each OLED every 20 s (see OLED_REFRESH_MS)
#ifdef Arduino_OTA_MODE
  otaInfoAt = 0;                              // tell the OTA server about the new slot right away
#endif
  Serial.print("slot "); Serial.print(slot.length() ? slot : String("(none)"));
  Serial.print(", OLEDs "); Serial.print(ok); Serial.print("/"); Serial.println(N_OWN);
  for (int k = 0; k < N_OWN; k++) {           // FW 2.13: which one did not answer (e.g. "OLED J2(0,0) Pin18/19: none")
    Serial.print("OLED "); Serial.print(own[k].id);
    Serial.print(own[k].bus == Bus::Wire0 ? " Pin3/4: " : own[k].bus == Bus::Wire1 ? " Pin0/1: " : " Pin18/19: ");
    Serial.println(oled.online(k) ? "ok" : "none");
  }
}

// log every display change on the serial port: [OLED J(1,1)] -> W
void logChanges(const Sign* before) {
  for (int k = 0; k < N_OWN; k++)
    if (oled.sign(k) != before[k]) { Serial.print("[OLED "); Serial.print(own[k].id); Serial.print("] -> "); Serial.println(signName(oled.sign(k))); }
}

// ---------- camera: channel 0 = small JPEG for snapshots, channel 3 = RGB for the NPU ----------
// RGB output only works on channel 3: with channel 1 the SDK prints "RGB output only on ch4" / "str3 paring fail"
// and neither camera nor NN start (found on the board 2026-11-24; hub_model_test uses CH_NN 3 too).
#define CH_JPG 0
#define CH_NN 3
#define NNW 576             // must match the input size used when converting yolov7_tiny.nb (16:9 camera -> no squash)
#define NNH 320
VideoSetting configJPG(VIDEO_VGA, 10, VIDEO_JPEG, 1);
VideoSetting configNN(NNW, NNH, 10, VIDEO_RGB, 0);
NNObjectDetection ObjDet;
StreamIO videoStreamerNN(1, 1);
// (FW 2.8: no WiFiClient any more -- POSTs go through hub_net.c)
unsigned long seq = 0, lastSnap = 0;
bool snapOn = false;                 // the console has a preview open for this board (reply "snap":1)
// FW 2.11: snapshot with a time limit. The SDK's Camera.getImage() (VideoStream.cpp) asks for a JPEG and then waits in
// while (image_addr == 0) delay(10) with NO time limit. 2026-11-29 22:36: 4 of 8 boards (405B 0280 404B 43C8) hung there
// at the same moment while previews were requested, the watchdog reset them and they hung again 11-17 s after every
// boot ([STALL] ... at Camera.getImage). Same request here, but give up after SNAP_WAIT_MS; then no snapshots for
// SNAP_PAUSE_MS, and none at all after SNAP_MAX_FAILS failures in a row (detections and OLEDs are what matter).
// FW 2.15 (12-01): 19:02 a USB hub power cut rebooted 4 boards; 333A and 43C8 asked for a JPEG 2-4 s after boot (camera
// start-up is slow: "hal_voe_send2voe too long ... cmd 0x206"), failed 3 times in a row (also 60 s and 120 s later) and
// switched previews off for good. Now: no snapshot in the first SNAP_BOOT_MS; after a failure wait 60 s, doubling per
// failure in a row up to SNAP_PAUSE_MAX_MS (5 min), never off for good; one success resets the count.
// The needed members are private: explicit template instantiation may name them (C++ [temp.explicit] access rule).
extern "C" void cameraSnapshot(void* p, int arg);       // cores/ambpro2/video_drv.h
template <typename Tag, typename Tag::type M> struct Rob { friend typename Tag::type get(Tag) { return M; } };
struct RobModules { typedef MMFModule (Video::*type)[4]; friend type get(RobModules); };
struct RobCtx { typedef mm_context_t* MMFModule::*type; friend type get(RobCtx); };
struct RobAddr { typedef uint32_t (*type)[4]; friend type get(RobAddr); };
struct RobLen { typedef uint32_t (*type)[4]; friend type get(RobLen); };
template struct Rob<RobModules, &Video::videoModule>;
template struct Rob<RobCtx, &MMFModule::_p_mmf_context>;
template struct Rob<RobAddr, &Video::image_addr>;
template struct Rob<RobLen, &Video::image_len>;
const uint32_t SNAP_WAIT_MS = 1500;
const unsigned long SNAP_BOOT_MS = 20000;      // FW 2.15: camera still starting up
const unsigned long SNAP_PAUSE_MS = 60000;     // first retry after a failure
const unsigned long SNAP_PAUSE_MAX_MS = 300000;
int snapFails = 0; unsigned long snapPausedAt = 0;
unsigned long snapPause() {                    // 60 s, 120 s, 240 s, then 300 s
  unsigned long p = SNAP_PAUSE_MS;
  for (int k = 1; k < snapFails && p < SNAP_PAUSE_MAX_MS; k++) p *= 2;
  return p < SNAP_PAUSE_MAX_MS ? p : SNAP_PAUSE_MAX_MS;
}
bool getImageTimed(int ch, uint32_t* addr, uint32_t* len) {
  volatile uint32_t* a = &(*get(RobAddr()))[ch];
  volatile uint32_t* l = &(*get(RobLen()))[ch];
  *a = 0; *l = 0;
  mm_context_t* ctx = (Camera.*get(RobModules()))[ch].*get(RobCtx());
  cameraSnapshot(ctx->priv, 1);                          // as Video::getImage: 1 = mode, not the channel
  unsigned long t0 = millis();
  while (!*a || !*l) {
    if (millis() - t0 > SNAP_WAIT_MS) { *addr = 0; *len = 0; return false; }
    delay(10);
  }
  *addr = *a; *len = *l;
  return true;
}
// FW 2.16 (12-01): camera self-rescue. After a USB flash, RST, USB unplug or a USB-hub voltage dip the camera sometimes
// gives nothing at all: every preview fails ([SNAP] no JPEG) and the NN never produces a result, while a software reset
// (sys_reset, as after an OTA) brings it back (seen on 333A, 43C8, 336D). The boot log looks the same on good and bad
// boots. Now: NN results are counted (ObjDet result callback, called once per inference, also with 0 objects); no NN
// result for CAM_DEAD_MS, or SNAP_DEAD_FAILS previews in a row failed -> rescue 1: restart both camera channels; still
// dead -> rescue 2: sys_reset(). At most these 2 per chain of boots: the count lives in an AON register (kept over
// sys_reset and watchdog resets, 0 after power-up), and is cleared once the camera has run CAM_OK_MS.
// FW 2.18 (12-01): 333A on 2.17 rebooted about once a minute (camera dead, NN never ran): the AON count most likely does
// NOT survive sys_reset, so every boot started again at rescue 1 (30 s) + sys_reset (60 s). Not proven (no serial log).
// Flash is no way out: the SDK FlashMemory area 0xFD000 lies inside fw1 (0x60000-0x460000). Now: sys_reset only when the
// NN gives nothing (failed previews alone: one channel restart per boot), and never in the first CAM_RESET_MIN_UP_MS, so
// even without a kept count it is at most one reboot per ~5 min; the AON count still stops it after 2 if it is kept.
// FW 2.22 (12-02): USB-hub power dips today left 336D and 333A with the camera dead after their 2 rescues were used up
// (frozen picture until unplugged), and 336D's camera often fails on a cold boot. Now:
// (1) no limit: after the channel restarts a sys_reset still waits until 5 min after boot, so a dead camera is retried
//     about every 5 min for ever; the count is cleared after 10 min of NN results.
// (2) camera / NPU start staggered 0-3 s by slot (kept in the AON register over sys_reset; MAC when unknown), so the
//     boards on one hub do not all draw their start-up current at once.
// (3) power-up (no magic in the AON register) waits another 1.5 s first; a start that gives no NN result (fcs 0: after
//     6 s, else 12 s) gets up to CAM_RESTART_TRIES channel restarts before the sys_reset path.
// (4) user, 12-02: "unplug and plug back in must always start". 336D gives 0 NN results after a power-up, and only a
//     sys_reset has ever brought such a camera back (channel restarts do not). So a power-up (AON register without
//     the magic = the AON domain lost power; the AON count starts again at 0) now does a sys_reset 1.5 s after the
//     top of setup(), before Wi-Fi and the camera, and the camera always starts on a warm boot. If that warm start
//     still gives no NN result in 10 s, sys_reset again at once (no 5-min wait, no channel restarts), up to
//     CAM_FAST_MAX boots in all; only after that the normal path (3 channel restarts, sys_reset ~every 5 min, no limit).
// "cam" in the report: start / ok / retry / dead / snap. Every wait refreshes the 10 s AON watchdog.
extern "C" int video_get_video_sensor_status(void);     // video_api.h (libarduino_sensor_sel.a): printed for diagnosis
extern "C" int voe_boot_fsc_status(void);
volatile uint32_t* const AON_SW_DBG1 = (volatile uint32_t*)0x40009058;   // AON_REG_AON_SW_DBG1, "SW use"
// bits 31..24 magic (absent = power-up), 23..16 boots in the power-up fast chain (0 = none), 15..8 slot index + 1
// (0 = unknown), 7..0 sys_resets for the camera. 2.16-2.21 wrote 0xCA3E00nn: field 23..16 = 0x3E is read as 0.
const uint32_t CAM_MAGIC = 0xCA000000, CAM_MAGIC_MASK = 0xFF000000;
const int CAM_FAST_MAX = 4;                    // FW 2.22: power-up chain: at most this many boots with a fast sys_reset
const unsigned long CAM_FAST_DEAD_MS = 10000;  //   ... each after this long without an NN result
const unsigned long CAM_DEAD_MS = 30000;       // camera was running: no NN result this long = dead
const unsigned long CAM_BOOT_DEAD_MS = 12000;  // FW 2.22: after boot / a channel restart: no NN result this long = failed
const unsigned long CAM_FCS0_DEAD_MS = 6000;   //   ... or this long when voe_boot_fsc_status() said 0
const int SNAP_DEAD_FAILS = 3;                 // or this many failed previews in a row (60 s + 120 s apart: ~3 min)
const unsigned long CAM_OK_MS = 600000;        // FW 2.22: NN results without a gap for 10 min = healthy, count to 0
const unsigned long CAM_RESTARTS_OK_MS = 60000;  // 1 min of NN results: channel restarts may be tried again
const int CAM_RESTART_TRIES = 3;               // FW 2.22: channel restarts (12 s apart) before the sys_reset path
const unsigned long CAM_RESET_MIN_UP_MS = 300000;   // FW 2.18: no sys_reset in the first 5 min after boot
const unsigned long CAM_COLD_WAIT_MS = 1500, CAM_STAGGER_MS = 3000;   // FW 2.22
volatile uint32_t nnFrames = 0;
uint32_t nnSeen = 0, nnRateBase = 0, nnLastRate = 0;
unsigned long camLastFrame = 0, camOkSince = 0, nnRateAt = 0;
int camRescues = 0, camRestarts = 0, camSlotIdx = 0, camFcs = -1, camFast = 0;
bool camStarting = true, snapRestarted = false, camCold = false;
const char* camState = "start";                // reported as "cam"
void nnCountCb(std::vector<ObjectDetectionResult>) { nnFrames++; }
void wdtDelay(unsigned long ms);
void camAonWrite() {
  *AON_SW_DBG1 = CAM_MAGIC | ((uint32_t)(camFast & 0xFF) << 16) | ((uint32_t)(camSlotIdx & 0xFF) << 8) | (uint32_t)(camRescues & 0xFF);
}
// FW 2.22: first thing in setup(). Power-up -> count 0, wait 1.5 s, sys_reset: the camera then starts on a warm boot.
void camPowerUpCheck() {
  uint32_t v = *AON_SW_DBG1;
  camCold = (v & CAM_MAGIC_MASK) != CAM_MAGIC;
  if (camCold) {
    camRescues = 0; camSlotIdx = 0; camFast = 1;
    camAonWrite();
    Serial.print("[CAM] power-up (AON_SW_DBG1 0x"); Serial.print(v, HEX);
    Serial.println(" has no magic): rescue count 0; sys_reset in 1.5 s so the camera starts on a warm boot");
    wdtDelay(CAM_COLD_WAIT_MS);
    sys_reset();
  }
  camRescues = (int)(v & 0xFF);
  camSlotIdx = (int)((v >> 8) & 0xFF); if (camSlotIdx > 8) camSlotIdx = 0;
  camFast = (int)((v >> 16) & 0xFF); if (camFast == 0x3E) camFast = 0;
  camCold = camFast > 0;                       // this boot belongs to a power-up chain
}
void wdtDelay(unsigned long ms) { unsigned long t0 = millis(); while (millis() - t0 < ms) { wdtRefresh(); delay(50); } wdtRefresh(); }
void camRescueSet(int n) { camRescues = n > 255 ? 255 : n; camAonWrite(); }
int slotIndex(const String& s) {               // "1E".."2W" -> 1..8, 0 = not a slot
  if (s.length() != 2 || (s[0] != '1' && s[0] != '2')) return 0;
  int d = String("ENSW").indexOf(s[1]);
  return d < 0 ? 0 : (s[0] - '1') * 4 + d + 1;
}
void camSlotSave(const String& slot) { int i = slotIndex(slot); if (i != camSlotIdx) { camSlotIdx = i; camAonWrite(); } }
// FW 2.22: called just before Camera.videoInit(): 0-3 s stagger
void camBootWait(uint8_t macLast) {
  unsigned long stag = (unsigned long)(camSlotIdx ? camSlotIdx - 1 : macLast % 8) * CAM_STAGGER_MS / 7;
  Serial.print("[CAM] warm boot"); if (camFast) { Serial.print(" "); Serial.print(camFast); Serial.print("/"); Serial.print(CAM_FAST_MAX); Serial.print(" after power-up"); }
  Serial.print(", stagger by "); Serial.print(camSlotIdx ? "slot " : "MAC "); Serial.print(stag);
  Serial.print(" ms; camera sys_resets so far "); Serial.print(camRescues); Serial.print(" (AON_SW_DBG1 0x");
  Serial.print(*AON_SW_DBG1, HEX); Serial.println(")");
  camAonWrite();                               // magic in (also over a 2.21 value): later resets count as warm boots
  wdtDelay(stag);
}
void camDiag() {
  Serial.print("sensor status "); Serial.print(video_get_video_sensor_status());
  Serial.print(", fcs "); Serial.print(voe_boot_fsc_status());
  Serial.print(", NN results "); Serial.print(nnFrames);
  Serial.print(", channel restarts "); Serial.print(camRestarts); Serial.print("/"); Serial.print(CAM_RESTART_TRIES);
  Serial.print(", sys_resets "); Serial.println(camRescues);
}
void camRestartChannels() {
  Serial.println("[CAM] restarting camera channels");
  Camera.channelEnd(CH_NN); Camera.channelEnd(CH_JPG);
  wdtDelay(1000);
  Camera.channelBegin(CH_JPG); wdtRefresh(); Camera.channelBegin(CH_NN);
  wdtRefresh();
  camLastFrame = millis(); snapFails = 0; camStarting = true;
}
void camCheck() {                              // once per report (1/s)
  unsigned long now = millis();
  uint32_t f = camFake ? nnSeen : nnFrames;
  if (now - nnRateAt >= 5000) { nnLastRate = (f - nnRateBase + 4) / 5; nnRateBase = f; nnRateAt = now; }  // reported as "nn"
  if (camFcs < 0) camFcs = voe_boot_fsc_status();
  bool fresh = f != nnSeen; nnSeen = f;
  if (fresh) {
    if (!camOkSince) camOkSince = now;
    camLastFrame = now; camStarting = false;
    if (camFast) { camFast = 0; camAonWrite(); }   // power-up chain done: the camera runs
    camState = snapFails >= SNAP_DEAD_FAILS ? "snap" : "ok";
    static bool said = false;
    if (!said && now - camOkSince > 5000) { said = true; Serial.print("[CAM] ok, "); Serial.print(nnLastRate); Serial.print(" NN results/s, "); camDiag(); }
    if (camRestarts && now - camOkSince > CAM_RESTARTS_OK_MS) camRestarts = 0;
    if (camRescues && now - camOkSince > CAM_OK_MS) { camRescueSet(0); Serial.println("[CAM] ok for 10 min, rescue count cleared"); }
    if (snapFails >= SNAP_DEAD_FAILS) {        // NN fine, previews failing: one channel restart per boot, never a reboot
      if (!snapRestarted) { snapRestarted = true; Serial.print("[CAM] previews failing, NN ok; "); camDiag(); camRestartChannels(); }
      else snapFails = 0;                      // keep retrying previews at the normal back-off, nothing more
    }
    return;
  }
  camOkSince = 0;
  if (camFast && camStarting) {                // FW 2.22: power-up chain: no NN result -> sys_reset at once
    if (now - camLastFrame < CAM_FAST_DEAD_MS) return;
    if (camFast < CAM_FAST_MAX) {
      Serial.print("[CAM] power-up chain boot "); Serial.print(camFast); Serial.print(": no NN result in 10 s; ");
      camDiag(); camFast++; camRescueSet(camRescues + 1);
      Serial.println("[CAM] sys_reset now (power-up chain, no 5-min wait)");
      camState = "retry"; delay(200); sys_reset();
    }
    camFast = 0; camAonWrite();                // chain used up: the normal path from here on
    Serial.println("[CAM] power-up chain used up: channel restarts, then sys_reset ~every 5 min");
  }
  unsigned long limit = !camStarting ? CAM_DEAD_MS : (camFcs == 0 ? CAM_FCS0_DEAD_MS : CAM_BOOT_DEAD_MS);
  if (now - camLastFrame < limit) return;
  if (camRestarts < CAM_RESTART_TRIES) {       // FW 2.22: a few channel restarts first (a start that failed, or a death)
    camRestarts++; camState = "retry";
    Serial.print("[CAM] no NN result for "); Serial.print((now - camLastFrame) / 1000); Serial.print(" s ");
    Serial.print(camStarting ? "(start failed" : "(was running"); Serial.print(camCold ? ", power-up); " : "); ");
    camDiag(); camRestartChannels();
    return;
  }
  camState = "dead";
  if (now < CAM_RESET_MIN_UP_MS) {             // FW 2.18: no sys_reset in the first 5 min -> at most one per ~5 min
    static bool told = false;
    if (!told) { told = true; Serial.println("[CAM] still dead after the channel restarts; sys_reset waits until 5 min after boot"); }
    return;
  }
  Serial.print("[CAM] dead: "); Serial.print((now - camLastFrame) / 1000); Serial.print(" s without NN result, ");
  Serial.print(snapFails); Serial.print(" previews failed in a row; "); camDiag();
  camRescueSet(camRescues + 1);
  Serial.print("[CAM] rescue "); Serial.print(camRescues); Serial.println(": sys_reset (no limit since 2.22: retried ~5 min after each boot)");
  delay(200);
  sys_reset();
}
char macStr[13];

// tiny helpers for the fixed-shape JSON reply (jHas: key present, so 0 can be told from "missing")
bool jHas(const String& s, const char* key) { return s.indexOf(String("\"") + key + "\":") >= 0; }
String jStr(const String& s, const char* key) {
  int p = s.indexOf(String("\"") + key + "\":\""); if (p < 0) return "";
  p += strlen(key) + 4; int q = s.indexOf('"', p); return q < 0 ? "" : s.substring(p, q);
}
int jInt(const String& s, const char* key) {
  int p = s.indexOf(String("\"") + key + "\":"); if (p < 0) return 0;
  return s.substring(p + strlen(key) + 3).toInt();
}

// one POST, never longer than budgetMs (hub_net.c); "" = failed or no reply. Body of the reply only.
String httpPost(const char* host, int port, const String& path, const char* type, const uint8_t* data, uint32_t len,
                uint32_t budgetMs = POST_BUDGET_MS) {
  static char reply[2048];
  IPAddress ip;
  if (!WiFi.hostByName(host, ip)) return "";        // our hosts are dotted IPs: no DNS traffic
  String head = String("POST ") + path + " HTTP/1.1\r\nHost: " + host + "\r\nContent-Type: " + type +
                "\r\nContent-Length: " + len + "\r\nConnection: close\r\n\r\n";
  int n = hub_http_post((uint32_t)ip, port, head.c_str(), head.length(), data, len, reply, sizeof(reply), budgetMs);
  if (n <= 0) return "";
  const char* b = strstr(reply, "\r\n\r\n");
  return String(b ? b + 4 : reply);
}
String httpPost(const String& path, const char* type, const uint8_t* data, uint32_t len, uint32_t budgetMs = POST_BUDGET_MS) {
  return httpPost(SERVER, PORT, path, type, data, len, budgetMs);
}

#ifdef Arduino_OTA_MODE
// ---------- OTA: SDK threads + what this sketch does around them ----------
#include "OTA.h"
extern "C" {
#include "ota_drv.h"                // g_otaState / OtaState[]: the SDK's OTA state (IDLE, ..., DOWNLOAD_IN_PROGRESS, ...)
}
#include "ota_banner.h"
OTA ota;
char otaServer[16] = OTA_SERVER_IP;               // FW 2.20: follows SERVER (the SDK keeps this pointer, reads it per use)
const unsigned long OTA_INFO_MS = 30000;          // node info to the OTA server every 30 s ...
const unsigned long OTA_INFO_BACKOFF_MS = 300000; // ... or every 5 min while it is not reachable
const unsigned long OTA_FAIL_MS = 15000;          // COMPLETED for this long without a reboot = the update failed
unsigned long otaCompletedAt = 0;
bool otaBusy = false, otaFailed = false;

// "更新中" on every display of this slot (through EvacOled, so on the software buses), no direction shown
void showOtaBanner() {
  oled.setAll(Sign::Off);                        // library state = dark; oled.begin() redraws if the update fails
  for (int k = 0; k < N_OWN; k++)
    oled.drawBitmap(k, own[k].panel == Panel::P128x64 ? OTA_BANNER_64 : OTA_BANNER_32);
}

// true while an update runs: loop() then skips detections and directions
bool otaInLoop() {
  const char* st = g_otaState;
  if (st == OtaState[0] || otaFailed) return false;
  if (!otaBusy) { otaBusy = true; Serial.print("[OTA] "); Serial.println(st); showOtaBanner(); }
  if (st == OtaState[3]) {                       // a good update goes on to REBOOT and resets; staying here = failed
    if (!otaCompletedAt) otaCompletedAt = millis();
    else if (millis() - otaCompletedAt > OTA_FAIL_MS) {
      otaFailed = true;
      Serial.println("[OTA] update failed, back to normal (press RST before the next try)");
      oled.begin(own, N_OWN);                    // forget the banner, the next reply redraws the directions
      return false;
    }
  }
  return true;
}

// MAC / FW / slot to the OTA server, so it can name boards (its own reports only carry the state)
void sendNodeInfo() {
  if ((long)(millis() - otaInfoAt) < 0) return;
  String b = String("{\"mac\":\"") + macStr + "\",\"fw\":\"" + FW + "\",\"slot\":\"" + mySlot + "\",\"ota\":\"" +
             (otaFailed ? "FAILED" : g_otaState) + "\"}";
  bool ok = httpPost(otaServer, OTA_SERVER_PORT, "/api/nodeinfo", "application/json", (const uint8_t*)b.c_str(), b.length()).length() > 0;
  otaInfoAt = millis() + (ok ? OTA_INFO_MS : OTA_INFO_BACKOFF_MS);
}
#endif

// ---------- Wi-Fi list (FW 2.20, 2026-12-02): up to 3 hotspots ----------
// FW 2.23 (2026-12-02, user: "以 6267 為基準，可以試其他熱點，失敗也一定要能連回 6267"): HOME = the compiled entry 1
// (WIFI_SSID in secrets.h, 6267), never taken from flash or the console.
//   - boot (power-up, reset): home only, retried until it joins.
//   - the console's "試連" (new "wgo" + "wtry" = entry 1..3): leave home for that entry. Within WL_TRY_MS (90 s) the board
//     must join it AND get a complete reply from that entry's server, otherwise straight back home. The result goes out in
//     every report as "wres" (ok / nossid / badpass / noserver / lost) + "wressid" until the next try.
//     nossid = the SSID was not in a scan and never joined; badpass = seen but never joined; noserver = joined, no reply.
//   - on a non-home hotspot after a good try: WL_AWAY_MS (60 s) without a server reply -> home ("lost"); never a third one.
//   - home: Wi-Fi lost -> rejoin home; REBOOT_MS without a reply (counted from the return home) -> reboot (as 2.19).
// Entries 2 and 3 (SSID / password / laptop address) come from the console list ("wifiv" checksum; "wifi" =
// [["ssid","pass","host"],...] while the board reports another wifiv), saved in flash. Every WiFi.begin / scan runs under
// a 30 s watchdog span (wdtSpan) so the 10 s AON watchdog cannot fire while it blocks. Passwords never go to the serial port.
// Flash: 0xFF0000 (last 64 KB block of the 16 MB NOR). Both SDK partition tables end at mp 0xFC0000 (OTA table: nn ends
// at 0xF00000), so nothing else lives there; the SDK FlashMemory default (0xFD000) is inside fw1 and is NOT usable.
#ifndef WIFI_SSID2
#define WIFI_SSID2 ""
#endif
#ifndef WIFI_PASS2
#define WIFI_PASS2 ""
#endif
#ifndef WIFI_HOST2
#define WIFI_HOST2 ""
#endif
#ifndef WIFI_SSID3
#define WIFI_SSID3 ""
#endif
#ifndef WIFI_PASS3
#define WIFI_PASS3 ""
#endif
#ifndef WIFI_HOST3
#define WIFI_HOST3 ""
#endif
extern "C" {
#include "flash_api.h"
}
const uint32_t WL_MAGIC = 0x57494649;            // "WIFI"
const uint32_t WL_FLASH_ADDR = 0xFF0000;
flash_t wlFlash;
WlStore wl;
int wlCur = 0, wlFails = 0, wgoSeen = -1;
unsigned long wlSince = 0;
const unsigned long WL_TRY_MS = 90000;           // FW 2.23: a try must reach the server within this, else home
const unsigned long WL_AWAY_MS = 60000;          // FW 2.23: away from home this long without a server reply -> home
int wlTry = -1;                                  // entry being tried (-1 = none)
unsigned long wlTryAt = 0, wlHomeSince = 0;
bool wlTryJoined = false, wlTrySeen = false;
String wlRes = "", wlResSsid = "";               // last try: ok / nossid / badpass / noserver / lost
bool wlFromFlash = false;

uint32_t wlCrc(const WlStore& s) {               // FNV-1a over everything before the crc field
  const uint8_t* p = (const uint8_t*)&s; uint32_t h = 2166136261u;
  for (size_t i = 0; i < offsetof(WlStore, crc); i++) { h ^= p[i]; h *= 16777619u; }
  return h;
}
int wlCount() { int n = 0; for (int k = 0; k < WL_MAX; k++) if (wl.e[k].ssid[0]) n++; return n; }
void wlSet(WlStore& s, int k, const char* ssid, const char* pass, const char* host) {
  strncpy(s.e[k].ssid, ssid, 32); strncpy(s.e[k].pass, pass, 64); strncpy(s.e[k].host, host, 15);
}
void wlHome() { memset(&wl.e[0], 0, sizeof wl.e[0]); wlSet(wl, 0, WIFI_SSID, WIFI_PASS, WIFI_HOST); }   // FW 2.23: entry 1 = compiled home
void wlDefaults() {                              // compiled list (secrets.h); ver 0 = "never got one from the console"
  memset(&wl, 0, sizeof wl); wl.magic = WL_MAGIC;
  wlSet(wl, 0, WIFI_SSID, WIFI_PASS, WIFI_HOST);
  int k = 1;
  if (strlen(WIFI_SSID2)) wlSet(wl, k++, WIFI_SSID2, WIFI_PASS2, WIFI_HOST2);
  if (strlen(WIFI_SSID3)) wlSet(wl, k++, WIFI_SSID3, WIFI_PASS3, WIFI_HOST3);
}
bool wlLoad() {
  WlStore t; flash_stream_read(&wlFlash, WL_FLASH_ADDR, sizeof t, (uint8_t*)&t);
  if (t.magic != WL_MAGIC || t.crc != wlCrc(t) || !t.e[0].ssid[0]) return false;
  for (int k = 0; k < WL_MAX; k++) { t.e[k].ssid[32] = 0; t.e[k].pass[64] = 0; t.e[k].host[15] = 0; }
  wl = t; return true;
}
bool wlSave() {
  wl.crc = wlCrc(wl);
  flash_erase_sector(&wlFlash, WL_FLASH_ADDR);
  flash_stream_write(&wlFlash, WL_FLASH_ADDR, sizeof wl, (uint8_t*)&wl);
  WlStore t; flash_stream_read(&wlFlash, WL_FLASH_ADDR, sizeof t, (uint8_t*)&t);
  return memcmp(&t, &wl, sizeof t) == 0;
}
void wlPrint() {                                 // never the passwords
  Serial.print("[WIFI] list v"); Serial.print(wl.ver); Serial.print(wlFromFlash ? " (flash)" : " (compiled)");
  for (int k = 0; k < WL_MAX; k++) if (wl.e[k].ssid[0]) {
    Serial.print(k == wlCur ? ", *" : ", "); Serial.print(k + 1); Serial.print(" "); Serial.print(wl.e[k].ssid);
    Serial.print(" @"); Serial.print(wl.e[k].host[0] ? wl.e[k].host : "gateway");
  }
  Serial.println();
}
// FW 2.23: WiFi.begin / scan block for several seconds: run them under a 30 s watchdog span, then back to wdtMs
void wdtSpan(uint32_t ms) { if (wdtAon < 0) return; watchdog_stop(); watchdog_init_arduino(ms, wdtAon); watchdog_start(); watchdog_refresh(); }
// join one entry; on success SERVER / otaServer point at the laptop on that hotspot
bool wlJoinEntry(const WlEntry& e, const char* tag) {
  Serial.print("[WIFI] joining "); Serial.print(tag); Serial.print(" "); Serial.println(e.ssid);
  wdtSpan(WDT_BOOT_MS);
  int st = e.pass[0] ? WiFi.begin((char*)e.ssid, e.pass) : WiFi.begin((char*)e.ssid);
  wdtSpan(wdtMs);
  wlSince = millis();
  if (st != WL_CONNECTED) { Serial.print("[WIFI] "); Serial.print(e.ssid); Serial.println(" failed"); return false; }
  if (e.host[0]) { strncpy(SERVER, e.host, 15); SERVER[15] = 0; }
  else { IPAddress g = WiFi.gatewayIP(); snprintf(SERVER, sizeof SERVER, "%d.%d.%d.%d", g[0], g[1], g[2], g[3]); }
#ifdef Arduino_OTA_MODE
  strcpy(otaServer, SERVER);
#endif
  Serial.print("[WIFI] joined "); Serial.print(e.ssid); Serial.print(", server "); Serial.print(SERVER);
  Serial.print(", "); Serial.print(WiFi.RSSI()); Serial.println(" dBm");
  return true;
}
bool wlJoin(int k) {
  char tag[4] = {'#', (char)('1' + k), 0};
  wlCur = k;
  return wlJoinEntry(wl.e[k], tag);
}
bool wlSeen(const char* ssid) {                  // is this SSID on the air (for the nossid / badpass result)
  wdtSpan(WDT_BOOT_MS);
  int n = WiFi.scanNetworks(); bool f = false;
  for (int i = 0; i < n; i++) if (!strcmp(WiFi.SSID(i), ssid)) f = true;
  wdtSpan(wdtMs);
  return f;
}
void wlSwitch(int k, const char* why) {          // leave the current hotspot for entry k
  Serial.print("[WIFI] switch to #"); Serial.print(k + 1); Serial.print(": "); Serial.println(why);
  WiFi.disconnect(); delay(200);
  lastWifiTry = millis(); wlFails = 0;
  if (!wlJoin(k)) wlFails = 1;                   // the rejoin code in wlCheck() keeps retrying this one
}
void wlGoHome(const char* why) {
  wlTry = -1; wlHomeSince = millis();
  wlSwitch(0, why);
}
void wlStartTry(int k) {                         // console "試連"
  if (k <= 0 || k >= WL_MAX || !wl.e[k].ssid[0]) { if (wlCur != 0 || wlTry >= 0) wlGoHome("console: back home"); return; }
  Serial.print("[WIFI] try #"); Serial.print(k + 1); Serial.print(" "); Serial.print(wl.e[k].ssid);
  Serial.print(": must reach its server within "); Serial.print(WL_TRY_MS / 1000); Serial.println(" s, else back home");
  wlTrySeen = wlSeen(wl.e[k].ssid);              // scanned while still on the current hotspot
  wlTry = k; wlTryJoined = false; wlRes = ""; wlResSsid = wl.e[k].ssid;
  wlSwitch(k, "console try");
  wlTryAt = millis();                            // after the (blocking) join: a reply after this came over the new one
  if (WiFi.status() == WL_CONNECTED) wlTryJoined = true;
}
// boot: home only, until it joins (2.19 waited the same way for its one hotspot)
void wlBootJoin() {
  wlFromFlash = wlLoad();
  if (!wlFromFlash) wlDefaults();
  wlHome();
  wlPrint();
  while (!wlJoin(0)) { wdtRefresh(); delay(1000); }
  wlHomeSince = millis();
}
const char* wlSsid() { return wl.e[wlCur].ssid; }
// reads the JSON string starting at r[i] == '"' (the server refuses " and \ in names / passwords: no escapes)
int jStrAt(const String& r, int i, char* out, int cap) {
  if (i < 0 || i >= (int)r.length() || r[i] != '"') return -1;
  int q = r.indexOf('"', i + 1); if (q < 0 || q - i - 1 >= cap) return -1;
  memcpy(out, r.c_str() + i + 1, q - i - 1); out[q - i - 1] = 0;
  return q + 1;
}
void wlFromReply(const String& r) {              // called with complete replies only
  int v = jInt(r, "wifiv"), p = r.indexOf("\"wifi\":[");
  if (v > 0 && (uint32_t)v != wl.ver && p >= 0) {
    WlStore t; memset(&t, 0, sizeof t); t.magic = WL_MAGIC; t.ver = v;
    int i = p + 8, n = 0;
    while (n < WL_MAX && i > 0 && i < (int)r.length() && r[i] == '[') {
      i = jStrAt(r, i + 1, t.e[n].ssid, 33); if (i < 0 || r[i] != ',') { i = -1; break; }
      i = jStrAt(r, i + 1, t.e[n].pass, 65); if (i < 0 || r[i] != ',') { i = -1; break; }
      i = jStrAt(r, i + 1, t.e[n].host, 16); if (i < 0 || r[i] != ']') { i = -1; break; }
      i++; n++;
      if (i < (int)r.length() && r[i] == ',') i++;
    }
    if (i < 0 || !n || !t.e[0].ssid[0] || r[i] != ']') { Serial.println("[WIFI] bad list in the reply, ignored"); }
    else {
      String cur = wlSsid();
      int was = wlCur;
      wl = t; wlHome();                          // entry 1 is always the compiled home
      bool ok = wlSave(); wlFromFlash = ok;
      wlCur = -1;
      for (int k = 0; k < WL_MAX; k++) if (wl.e[k].ssid[0] && cur == wl.e[k].ssid) wlCur = k;
      Serial.print(ok ? "[WIFI] new list saved to flash: " : "[WIFI] new list, flash write FAILED: "); wlPrint();
      if (wlCur < 0) { wlCur = was; wlGoHome("the hotspot in use left the list"); return; }
      if (wlTry >= 0) wlTry = wlCur;
    }
  }
  if (jHas(r, "wgo")) {
    int g = jInt(r, "wgo");
    if (wgoSeen < 0) wgoSeen = g;                 // first reply after boot: just remember it
    else if (g != wgoSeen) { wgoSeen = g; wlStartTry(jInt(r, "wtry") - 1); }   // FW 2.23: try that entry (1 = home)
  }
}
// once per report: a running try (90 s), away from home without the server (60 s), Wi-Fi lost -> rejoin
void wlCheck() {
  bool up = WiFi.status() == WL_CONNECTED;
  if (wlTry >= 0) {
    if (up) wlTryJoined = true;
    if (up && (long)(lastReply - wlTryAt) > 0) {
      wlTry = -1; wlRes = "ok";
      Serial.print("[WIFI] try ok: "); Serial.print(wlSsid()); Serial.println(" reaches its server");
      return;
    }
    if (millis() - wlTryAt > WL_TRY_MS) {
      wlRes = wlTryJoined ? "noserver" : wlTrySeen ? "badpass" : "nossid";
      Serial.print("[WIFI] try failed ("); Serial.print(wlRes); Serial.println(")");
      wlGoHome("try failed"); return;
    }
  } else if (wlCur != 0 && millis() - lastReply > WL_AWAY_MS) {
    wlRes = "lost"; wlResSsid = wlSsid();
    wlGoHome("60 s without the server away from home"); return;
  }
  if (up || millis() - lastWifiTry <= WIFI_RETRY_MS) return;
  lastWifiTry = millis();
  Serial.println("wifi lost, rejoining");
  AT("WiFi.begin (rejoin)"); if (wlJoin(wlCur)) wlFails = 0; else wlFails++;
}

void setup() {
  Serial.begin(115200);
  bootReason = *AON_BOOT_REASON;
  *AON_BOOT_REASON = bootReason | 0x3;                 // clear both watchdog flags (W1C), keep the other bits
  Serial.print("FW "); Serial.print(FW); Serial.print(", boot reason 0x"); Serial.print(bootReason, HEX);
  Serial.println((bootReason & 2) ? " = AON watchdog reset" : (bootReason & 1) ? " = normal watchdog reset" : "");
  wdtUse(HUB_WDT_AON, WDT_BOOT_MS);                    // FW 2.11: from the start, so a hang in setup() also resets
  camPowerUpCheck();                                   // FW 2.22: power-up -> sys_reset in 1.5 s (camera on a warm boot)
  pinMode(LED_B, OUTPUT); pinMode(LED_G, OUTPUT); ledSet(false);   // FW 2.21: on-board LEDs off until 閃燈
  oled.setBusPins(Bus::Wire0, CORNER_SDA_PIN, CORNER_SCL_PIN);   // all software I2C (default; HAL is off)
  oled.setBusPins(Bus::Wire1, ARM_SDA_PIN, ARM_SCL_PIN);
  oled.setBusPins(Bus::Soft, SOFT_SDA_PIN, SOFT_SCL_PIN);
  // FW 2.23: EVERY boot -- power-up (cold), the 2.22 cold-boot sys_reset, camera-rescue sys_reset, watchdog, 60 s reboot --
  // joins the compiled home (6267) only. A try lives in RAM (wlTry / wgo) and is gone after any reset; flash only holds
  // entries 2-3 and entry 1 is overwritten with the compiled home (wlHome). The first reply's wgo is only remembered,
  // never acted on, so a pending console try cannot pull a freshly booted board away. Unplug/replug = back on 6267.
  wlBootJoin();
  wdtRefresh();
  byte mac[6]; WiFi.macAddress(mac);
  sprintf(macStr, "%02X%02X%02X%02X%02X%02X", mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
  Serial.print("MAC "); Serial.println(macStr);      // also shown in the console
#ifdef Arduino_OTA_MODE
  ota.start_OTA_threads(OTA_SERVER_PORT, otaServer); // reports every ~4 s, listens on TCP 5000 for start_ota
#endif
  camBootWait(mac[5]);                                 // FW 2.22: 0-3 s stagger before camera / NPU
  Camera.configVideoChannel(CH_JPG, configJPG);
  Camera.configVideoChannel(CH_NN, configNN);
  Camera.videoInit();
  ObjDet.configVideo(configNN);
  // DEFAULT_YOLOV7TINY on purpose: the SDK copy variants/common_nn_models/yolov7_tiny.nb is our own model (flash build).
  // Class count: nothing to set. The SDK yolo_postprocess (libarduino.a, model_yolo.c) computes it at run time as
  // output channels / 3 - 5, so a 7-class model (36 channels) just works; FW 2.10 = first build for the v6 7-class model.
  // Keep this the ONLY model line: the SDK's ino_validation scans the text (#if branches and comments too) and wants
  // the default model for a flash build but no default model at all for an SD (= OTA) build. The OTA build therefore
  // goes through tools/build_hub_node.py, which writes a copy of this sketch with this one line switched to the
  // customized (SD card) model, sd:/NN_MDL/yolov7_tiny.nb.
  ObjDet.modelSelect(OBJECT_DETECTION, DEFAULT_YOLOV7TINY, NA_MODEL, NA_MODEL);
  ObjDet.setResultCallback(nnCountCb);                 // FW 2.16: counts NN results (camera health)
  ObjDet.begin();
  videoStreamerNN.registerInput(Camera.getStream(CH_NN));
  videoStreamerNN.setStackSize();
  videoStreamerNN.registerOutput(ObjDet);
  videoStreamerNN.begin();
  Camera.channelBegin(CH_JPG);
  Camera.channelBegin(CH_NN);
  // 2.8-2.10 started the watchdog only here, so a hang in camera / SD / model start-up was never reset. Now 30 s from
  // the top of setup(), 10 s from here on: loop() refreshes it every pass (also during an OTA download: the SDK threads
  // do the download, loop() keeps running every 100 ms; a reset mid-download just boots the old image again).
  wdtUse(HUB_WDT_AON);
  camLastFrame = millis();
  loopBeat = millis();
  xTaskCreate(stallTask, "stall", 1024, NULL, configMAX_PRIORITIES - 2, NULL);
}

void loop() {
  wdtRefresh();                         // FW 2.8: loop() stuck for WDT_MS -> hardware reset
  loopBeat = millis(); AT("loop top");
  serialCmd();                          // FW 2.11: watchdog test commands (testCmd)
  ledTick();                            // FW 2.21: on-board LED blink (閃燈), runs every pass, never waits
#ifdef Arduino_OTA_MODE
  AT("otaInLoop"); if (otaInLoop()) { delay(100); return; }    // updating: banner stays, no detections, Wi-Fi left to the download
  AT("sendNodeInfo"); sendNodeInfo();
#endif
  if (millis() - lastPost < POST_MS) { delay(10); return; }                    // FW 2.6: reports at a fixed rate (POST_MS)
  lastPost = millis();
  AT("camCheck"); camCheck();                                                  // FW 2.16: camera self-rescue
  AT("ObjDet.getResult"); std::vector<ObjectDetectionResult> res = ObjDet.getResult();
  // rssi = Wi-Fi signal (dBm), up = seconds since boot: the console shows both, so weak signal / reboots / power loss can be told apart
  String body = String("{\"seq\":") + (++seq) + ",\"fps\":" + (1000 / POST_MS) + ",\"fw\":\"" + FW + "\",\"rssi\":" + WiFi.RSSI() + ",\"up\":" + (millis() / 1000) + ",\"nn\":" + nnLastRate + ",\"cam\":\"" + camState + "\",\"camr\":" + camRescues + ",\"ol\":\"" + oledStates() + "\"" +
                ",\"ssid\":\"" + wlSsid() + "\",\"wifiv\":" + wl.ver + ",\"wl\":" + (wlCur + 1) +
                ",\"wres\":\"" + wlRes + "\",\"wressid\":\"" + wlResSsid + "\",\"dets\":[";   // FW 2.23: last try   // FW 2.20: hotspot in use
  for (size_t i = 0; i < res.size(); i++) {
    ObjectDetectionResult r = res[i];
    float cx = (r.xMin() + r.xMax()) / 2, cy = (r.yMin() + r.yMax()) / 2, w = r.xMax() - r.xMin(), h = r.yMax() - r.yMin();
    body += String(i ? "," : "") + "[" + r.type() + "," + String(cx, 4) + "," + String(cy, 4) + "," + String(w, 4) + "," + String(h, 4) + "," + String(r.score() / 100.0, 3) + "]";
  }
  body += "]}";
  AT("POST detections"); String resp = httpPost(String("/api/dev/") + macStr + "/detections", "application/json", (const uint8_t*)body.c_str(), body.length());
  if (!replyComplete(resp)) {                          // FW 2.19: no reply or cut off -> once more right away
    wdtRefresh(); linkRetries++;
    AT("POST detections (retry)"); resp = httpPost(String("/api/dev/") + macStr + "/detections", "application/json", (const uint8_t*)body.c_str(), body.length());
    bool ok = replyComplete(resp); if (!ok) linkRetryFails++;
    Serial.print("[LINK] reply missing/cut, resent: "); Serial.print(ok ? "ok" : "failed again");
    Serial.print(" (retries "); Serial.print(linkRetries); Serial.print(", failed "); Serial.print(linkRetryFails); Serial.println(")");
  }

  Sign before[MAX_OWN];
  for (int k = 0; k < N_OWN; k++) before[k] = oled.sign(k);
  if (resp.indexOf("\"slot\":") >= 0) {
    String slot = jStr(resp, "slot");
    AT("defineSlot"); if (slot != mySlot) defineSlot(slot);
    if (!slot.length()) oled.setAll(Sign::Off);                                   // not assigned yet: dark
    AT("applyJson"); int n = slot.length() ? oled.applyJson(resp.c_str()) : 0;                    // picks out our junction id(s)
    if (!slot.length() || n >= N_OWN) { lastReply = millis(); linkLost = false; } // a cut-off reply doesn't count
    bool blink = jInt(resp, "blink");                                            // "閃燈": current sign blinks
    for (int k = 0; k < N_OWN; k++) oled.setIndex(k, blink && oled.sign(k) == Sign::Off ? Sign::Blocked : oled.sign(k), blink);
    if (blink) ledUntil = millis() + LED_HOLD_MS;                                // FW 2.21: on-board LEDs blink too (ledTick)
    else if (ledUntil) { ledUntil = 0; ledSet(false); }
    snapOn = jInt(resp, "snap");
    AT("wifi list"); if (replyComplete(resp)) wlFromReply(resp);                              // FW 2.20: hotspot list / console switch
    AT("applyIsp"); if (jHas(resp, "ispv")) applyIsp(resp);                                     // FW 2.9: only when "ispv" changed (sent last, so a cut-off reply is skipped)
    bool snapPaused = millis() < SNAP_BOOT_MS || (snapFails && millis() - snapPausedAt < snapPause());
    if (snapOn && !snapPaused && millis() - lastSnap > SNAP_MS) {                 // snapshot only when the console asks
      AT("Camera.getImage"); uint32_t addr = 0, len = 0;
      if (getImageTimed(CH_JPG, &addr, &len)) {
        if (snapFails) Serial.println("[SNAP] JPEG ok again");
        snapFails = 0;
      }
      else {
        snapFails++; snapPausedAt = millis();
        Serial.print("[SNAP] no JPEG in 1.5 s, fail "); Serial.print(snapFails);
        Serial.print(", retry in "); Serial.print(snapPause() / 1000); Serial.println(" s");
      }
      AT("POST frame"); if (len) { wdtRefresh(); httpPost(String("/api/dev/") + macStr + "/frame", "image/jpeg", (const uint8_t*)addr, len, SNAP_BUDGET_MS); }
      lastSnap = millis();
    }
  }
  if (millis() - lastReply > LINK_TIMEOUT_MS && !linkLost) { linkLost = true; oled.setAll(Sign::Off); Serial.print("link lost ("); Serial.print(LINK_TIMEOUT_MS / 1000); Serial.println(" s without a complete reply)"); }
  AT("wlCheck"); wlCheck();            // dropped off the hotspot: rejoin it (WiFi.begin blocks; > WDT_MS = reset, which also rejoins)
  unsigned long since = (long)(lastReply - wlHomeSince) > 0 ? lastReply : wlHomeSince;   // FW 2.23: from the return home
  if (wlCur == 0 && wlTry < 0 && millis() - since > REBOOT_MS) {                // a minute at home without the server: start over
    Serial.print("no server reply for "); Serial.print((millis() - lastReply) / 1000); Serial.println(" s, rebooting");
    delay(200);
    sys_reset();
  }
  AT("logChanges"); logChanges(before);
  AT("oled.update"); oled.update();
  AT("delay"); delay(20);                            // FW 2.6: pacing is POST_MS / SNAP_MS above (2.5 ran 30 ms loops with the preview open
                                        // and posted every loop, 15-22 reports/s per board, and the server fell behind)
}
