// ESP32-S3 USB HID bridge for the Zhishiku phone workbench.
//
// The board connects to the PC over Wi-Fi, receives normalized (0-1000)
// actions, and injects them into the phone through its native USB port.
// Screenshots are taken by the PC over ADB, so keep wireless debugging on.
#include <Arduino.h>
#include <USB.h>
#include <USBHIDKeyboard.h>
#include <USBHIDMouse.h>
#include <WebSocketsClient.h>
#include <WiFi.h>
#include <ArduinoJson.h>

#include "config.h"

WebSocketsClient wsLink;
USBHIDMouse Mouse;
USBHIDKeyboard Keyboard;

static bool linked = false;
static unsigned long lastWifiAttempt = 0;

static void moveBy(long dx, long dy) {
  while (dx != 0 || dy != 0) {
    int stepX = (int)constrain(dx, -100L, 100L);
    int stepY = (int)constrain(dy, -100L, 100L);
    Mouse.move((int8_t)stepX, (int8_t)stepY, 0);
    dx -= stepX;
    dy -= stepY;
    delay(3);
  }
}

// Pointer acceleration makes absolute positioning drift, so every gesture
// starts by slamming the pointer into the top-left corner.
static void recenter() {
  moveBy(-(long)HID_MAX_X * 3, -(long)HID_MAX_Y * 3);
  delay(50);
}

static void tapAt(int x, int y) {
  recenter();
  moveBy((long)(x / 1000.0f * HID_MAX_X), (long)(y / 1000.0f * HID_MAX_Y));
  delay(25);
  Mouse.click(MOUSE_LEFT);
}

static void swipeTo(int x1, int y1, int x2, int y2, int durationMs) {
  recenter();
  long ax = (long)(x1 / 1000.0f * HID_MAX_X);
  long ay = (long)(y1 / 1000.0f * HID_MAX_Y);
  long bx = (long)(x2 / 1000.0f * HID_MAX_X);
  long by = (long)(y2 / 1000.0f * HID_MAX_Y);
  moveBy(ax, ay);
  Mouse.press(MOUSE_LEFT);
  const int steps = max(6, min(24, durationMs / 40));
  for (int index = 1; index <= steps; index++) {
    moveBy((bx - ax) / steps, (by - ay) / steps);
    delay(max(4, durationMs / steps));
  }
  moveBy(bx - ax - ((bx - ax) / steps) * steps, by - ay - ((by - ay) / steps) * steps);
  Mouse.release(MOUSE_LEFT);
}

static void typeText(const char* text) {
  for (const char* cursor = text; *cursor; cursor++) {
    if ((uint8_t)*cursor < 0x20 || (uint8_t)*cursor > 0x7E) continue;
    Keyboard.write((uint8_t)*cursor);
    delay(6);
  }
}

static void pressKey(const char* name) {
  if (!strcmp(name, "enter")) Keyboard.write(KEY_RETURN);
  else if (!strcmp(name, "back")) Keyboard.write(KEY_ESC);
  else if (!strcmp(name, "delete")) Keyboard.write(KEY_BACKSPACE);
  else if (!strcmp(name, "tab")) Keyboard.write(KEY_TAB);
  else if (!strcmp(name, "home")) Keyboard.write(KEY_HOME);
  else if (!strcmp(name, "recents")) Keyboard.write(KEY_MENU);
}

static bool execute(JsonObject action) {
  const char* type = action["type"] | "";
  if (!strcmp(type, "tap")) {
    tapAt(action["x"] | 500, action["y"] | 500);
    return true;
  }
  if (!strcmp(type, "swipe")) {
    swipeTo(action["x1"] | 500, action["y1"] | 500, action["x2"] | 500, action["y2"] | 500,
            action["duration_ms"] | 300);
    return true;
  }
  if (!strcmp(type, "type")) {
    typeText(action["text"] | "");
    return true;
  }
  if (!strcmp(type, "key")) {
    pressKey(action["key"] | "");
    return true;
  }
  return false;
}

static void sendJson(JsonDocument& doc) {
  String output;
  serializeJson(doc, output);
  wsLink.sendTXT(output);
}

static void sendHello() {
  JsonDocument doc;
  doc["type"] = "hello";
  doc["token"] = LINK_TOKEN;
  doc["fw"] = "0.1.0";
  doc["screen"]["w"] = 0;
  doc["screen"]["h"] = 0;
  doc["hid"]["max_x"] = HID_MAX_X;
  doc["hid"]["max_y"] = HID_MAX_Y;
  JsonArray caps = doc["caps"].to<JsonArray>();
  caps.add("tap");
  caps.add("swipe");
  caps.add("type");
  caps.add("key");
  sendJson(doc);
}

static void onMessage(uint8_t* payload, size_t length) {
  JsonDocument doc;
  if (deserializeJson(doc, payload, length) != DeserializationError::Ok) return;
  const char* type = doc["type"] | "";
  if (!strcmp(type, "ping")) {
    JsonDocument pong;
    pong["type"] = "pong";
    pong["ts"] = doc["ts"] | 0;
    sendJson(pong);
    return;
  }
  if (strcmp(type, "action") != 0) return;

  const char* id = doc["id"] | "";
  JsonObject action = doc["action"];
  bool ok = execute(action);

  JsonDocument reply;
  reply["type"] = "ack";
  reply["id"] = id;
  reply["ok"] = ok;
  if (!ok) reply["error"] = "unsupported action";
  sendJson(reply);
}

static void onEvent(WStype_t type, uint8_t* payload, size_t length) {
  if (type == WStype_CONNECTED) {
    linked = true;
    Serial.println("[link] connected");
    sendHello();
  } else if (type == WStype_DISCONNECTED) {
    linked = false;
    Serial.println("[link] disconnected");
  } else if (type == WStype_TEXT) {
    onMessage(payload, length);
  }
}

static void connectWifi() {
  if (WiFi.status() == WL_CONNECTED) return;
  if (millis() - lastWifiAttempt < 5000) return;
  lastWifiAttempt = millis();
  Serial.printf("[wifi] connecting to %s\n", WIFI_SSID);
  WiFi.disconnect();
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
}

void setup() {
  Serial.begin(115200);
  USB.begin();
  Mouse.begin();
  Keyboard.begin();

  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  connectWifi();

  wsLink.begin(SERVER_HOST, SERVER_PORT, LINK_PATH);
  wsLink.setReconnectInterval(3000);
  wsLink.onEvent(onEvent);
}

void loop() {
  connectWifi();
  wsLink.loop();
  if (linked && WiFi.status() != WL_CONNECTED) {
    linked = false;
  }
  delay(2);
}
