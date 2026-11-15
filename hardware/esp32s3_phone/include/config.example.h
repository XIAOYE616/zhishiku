#pragma once

// Copy your own values here. The token must match hardware/phone.local.json.
#define WIFI_SSID "YOUR_WIFI_SSID"
#define WIFI_PASSWORD "YOUR_WIFI_PASSWORD"

#define SERVER_HOST "192.168.1.100"   // the PC running the workbench, never 127.0.0.1
#define SERVER_PORT 8891
#define LINK_PATH "/api/phone/link"
#define LINK_TOKEN "YOUR_LOCAL_PAIRING_TOKEN"

// Relative mouse steps needed to cross the whole screen once.
// Calibrate with the workbench: slide to one edge, count steps, repeat.
#define HID_MAX_X 1200
#define HID_MAX_Y 2600
