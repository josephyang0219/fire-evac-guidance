// Copy to secrets.h (same folder) and fill in. secrets.h is in .gitignore and must never be committed.
// Anything left out falls back to the defaults in hub_node.ino (FireDemo / 192.168.137.1:8000 / OTA on :3000).
#pragma once
#define WIFI_SSID "your-hotspot"
#define WIFI_PASS "your-password"
// FW 2.20: optional hotspots 2 and 3 (tried in order when the one before fails; the console can replace the list later).
// WIFI_HOSTn = the laptop's address on that hotspot; "" = the gateway (the laptop itself when it hosts the hotspot).
// #define WIFI_SSID2 "my-phone"
// #define WIFI_PASS2 "phone-password"
// #define WIFI_HOST2 "172.20.10.2"
// #define WIFI_SSID3 ""
// #define WIFI_PASS3 ""
// #define WIFI_HOST3 ""
#define EVAC_SERVER_IP "192.168.137.1"   // laptop running fire_evac_v2/app/server.py
#define EVAC_SERVER_PORT 8000
#define OTA_SERVER_IP "192.168.137.1"    // laptop running fire_evac_v2/tools/ota_server.py
#define OTA_SERVER_PORT 3000
