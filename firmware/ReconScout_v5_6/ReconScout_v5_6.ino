
/*
  Recon Scout v5.6 Field Edition
  Passive ESP32-S3 Wi-Fi + BLE Field Logger

  Passive only:
  - No deauth
  - No handshake capture
  - No credential capture
  - No packet injection
  - No random open Wi-Fi connection
  - No port scanning
*/

#include <WiFi.h>
#include <WebServer.h>
#include <HTTPClient.h>
#include <LittleFS.h>
#include <BLEDevice.h>
#include <BLEScan.h>
#include <BLEAdvertisedDevice.h>

// ===== CHANGE THESE =====
const char* DEVICE_NAME = "ReconScout-V5_6";
const char* HOME_SSID = "YOUR_WIFI_NAME";
const char* HOME_PASS = "YOUR_WIFI_PASSWORD";
const char* SERVER_URL = "http://YOUR_SERVER_IP:5000/upload";
const char* EVENT_URL = "http://YOUR_SERVER_IP:5000/event";
// ========================

const char* LOCAL_AP_SSID = "ReconScout-V5_6";
const char* LOCAL_AP_PASS = "reconscout";

const char* LOG_FILE = "/recon_v56.csv";
const char* EVENT_FILE = "/events_v56.txt";

const int BUTTON_PIN = 0;

const unsigned long WIFI_SCAN_INTERVAL = 30000;
const unsigned long BLE_SCAN_INTERVAL = 45000;
const unsigned long UPLOAD_INTERVAL = 120000;

const size_t MAX_LOG_SIZE = 500000;
const size_t MAX_EVENT_SIZE = 30000;

unsigned long lastWiFiScan = 0;
unsigned long lastBLEScan = 0;
unsigned long lastUploadTry = 0;

int totalWiFiLogged = 0;
int totalBLELogged = 0;
int openNetworksSeen = 0;
int wpa3Seen = 0;
int uploadSuccessCount = 0;
int uploadFailCount = 0;

BLEScan* bleScanner;
WebServer server(80);

void createHeaderIfNeeded() {
  if (!LittleFS.exists(LOG_FILE)) {
    File f = LittleFS.open(LOG_FILE, "w");
    f.println("device,type,uptime_ms,name,address,rssi,channel,encryption,tag");
    f.close();
  }
}

void logEvent(String msg) {
  String line = "[" + String(millis() / 1000) + "s] " + msg;
  Serial.println(line);

  File f = LittleFS.open(EVENT_FILE, "a");
  if (f) {
    f.println(line);
    f.close();
  }

  File check = LittleFS.open(EVENT_FILE, "r");
  if (check) {
    size_t size = check.size();
    check.close();
    if (size > MAX_EVENT_SIZE) {
      LittleFS.remove(EVENT_FILE);
      File nf = LittleFS.open(EVENT_FILE, "w");
      if (nf) {
        nf.println("[event-log] rotated");
        nf.println(line);
        nf.close();
      }
    }
  }
}

void sendEventToServer(String msg) {
  if (WiFi.status() != WL_CONNECTED) return;

  HTTPClient http;
  http.begin(EVENT_URL);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-Name", DEVICE_NAME);

  String payload = "{\"device\":\"" + String(DEVICE_NAME) + "\",\"uptime\":" + String(millis() / 1000) + ",\"message\":\"" + msg + "\"}";
  int code = http.POST(payload);
  http.end();

  Serial.print("[EVENT] Server response: ");
  Serial.println(code);
}

String cleanCSV(String s) {
  s.replace("\"", "'");
  s.replace("\n", " ");
  s.replace("\r", " ");
  s.replace(",", " ");
  return s;
}

String encType(wifi_auth_mode_t type) {
  switch (type) {
    case WIFI_AUTH_OPEN: return "OPEN";
    case WIFI_AUTH_WEP: return "WEP";
    case WIFI_AUTH_WPA_PSK: return "WPA";
    case WIFI_AUTH_WPA2_PSK: return "WPA2";
    case WIFI_AUTH_WPA_WPA2_PSK: return "WPA/WPA2";
    case WIFI_AUTH_WPA2_ENTERPRISE: return "WPA2_ENTERPRISE";
    case WIFI_AUTH_WPA3_PSK: return "WPA3";
    case WIFI_AUTH_WPA2_WPA3_PSK: return "WPA2/WPA3";
    default: return "UNKNOWN";
  }
}

String classifyWiFi(String enc, int rssi) {
  if (enc == "OPEN") return "OPEN_NETWORK";
  if (enc == "WEP") return "WEAK_SECURITY";
  if (rssi > -45) return "STRONG_SIGNAL";
  return "NORMAL";
}

String classifyBLE(int rssi) {
  if (rssi > -45) return "CLOSE_BLE";
  return "NORMAL";
}

size_t getLogSize() {
  File f = LittleFS.open(LOG_FILE, "r");
  if (!f) return 0;
  size_t size = f.size();
  f.close();
  return size;
}

int getStoragePercent() {
  int percent = (getLogSize() * 100) / MAX_LOG_SIZE;
  if (percent > 100) percent = 100;
  return percent;
}

String uptimeString() {
  unsigned long seconds = millis() / 1000;
  unsigned long minutes = seconds / 60;
  unsigned long hours = minutes / 60;
  seconds %= 60;
  minutes %= 60;
  return String(hours) + "h " + String(minutes) + "m " + String(seconds) + "s";
}

void scanWiFi() {
  logEvent("[SCAN] Wi-Fi started");

  int count = WiFi.scanNetworks(false, true);
  File f = LittleFS.open(LOG_FILE, "a");

  if (!f) {
    logEvent("[ERROR] Could not open log file");
    WiFi.scanDelete();
    return;
  }

  for (int i = 0; i < count; i++) {
    String enc = encType(WiFi.encryptionType(i));
    String tag = classifyWiFi(enc, WiFi.RSSI(i));

    if (enc == "OPEN") openNetworksSeen++;
    if (enc == "WPA3" || enc == "WPA2/WPA3") wpa3Seen++;

    f.print(DEVICE_NAME); f.print(",WIFI,");
    f.print(millis()); f.print(",\"");
    f.print(cleanCSV(WiFi.SSID(i))); f.print("\",");
    f.print(WiFi.BSSIDstr(i)); f.print(",");
    f.print(WiFi.RSSI(i)); f.print(",");
    f.print(WiFi.channel(i)); f.print(",");
    f.print(enc); f.print(",");
    f.println(tag);

    totalWiFiLogged++;
  }

  f.close();
  WiFi.scanDelete();

  logEvent("[SCAN] Wi-Fi logged: " + String(count));
}

void scanBLE() {
  logEvent("[SCAN] BLE started");

  BLEScanResults* results = bleScanner->start(5, false);
  File f = LittleFS.open(LOG_FILE, "a");

  if (!f) {
    logEvent("[ERROR] Could not open log file");
    bleScanner->clearResults();
    return;
  }

  for (int i = 0; i < results->getCount(); i++) {
    BLEAdvertisedDevice d = results->getDevice(i);

    String name = d.haveName() ? String(d.getName().c_str()) : "UNKNOWN";
    String address = String(d.getAddress().toString().c_str());
    int rssi = d.getRSSI();
    String tag = classifyBLE(rssi);

    f.print(DEVICE_NAME); f.print(",BLE,");
    f.print(millis()); f.print(",\"");
    f.print(cleanCSV(name)); f.print("\",");
    f.print(address); f.print(",");
    f.print(rssi); f.print(",");
    f.print("N/A,BLE_ADV,");
    f.println(tag);

    totalBLELogged++;
  }

  f.close();
  bleScanner->clearResults();

  logEvent("[SCAN] BLE logged: " + String(results->getCount()));
}

void uploadLogs() {
  if (!LittleFS.exists(LOG_FILE)) {
    logEvent("[UPLOAD] No log file");
    return;
  }

  File f = LittleFS.open(LOG_FILE, "r");
  if (!f) {
    logEvent("[UPLOAD] Could not read log file");
    return;
  }

  String payload = f.readString();
  f.close();

  if (payload.length() < 100) {
    logEvent("[UPLOAD] Not enough data to upload");
    return;
  }

  HTTPClient http;
  http.begin(SERVER_URL);
  http.addHeader("Content-Type", "text/csv");
  http.addHeader("X-Device-Name", DEVICE_NAME);

  int code = http.POST(payload);

  if (code == 200) {
    LittleFS.remove(LOG_FILE);
    createHeaderIfNeeded();
    uploadSuccessCount++;
    logEvent("[UPLOAD] Success. Local log cleared");
    sendEventToServer("[UPLOAD] Success. Records sent to dashboard");
  } else {
    uploadFailCount++;
    logEvent("[UPLOAD] Failed. Server response: " + String(code));
  }

  http.end();
}

void tryUploadHome() {
  logEvent("[UPLOAD] Trying home Wi-Fi");

  WiFi.begin(HOME_SSID, HOME_PASS);

  unsigned long start = millis();

  while (WiFi.status() != WL_CONNECTED && millis() - start < 10000) {
    delay(500);
    Serial.print(".");
  }

  Serial.println();

  if (WiFi.status() == WL_CONNECTED) {
    logEvent("[UPLOAD] Connected. IP: " + WiFi.localIP().toString());
    sendEventToServer("[UPLOAD] Connected to home Wi-Fi");
    uploadLogs();
  } else {
    uploadFailCount++;
    logEvent("[UPLOAD] Home Wi-Fi unavailable");
  }

  WiFi.disconnect(false);
}

void protectLogSize() {
  if (getLogSize() > MAX_LOG_SIZE) {
    logEvent("[WARN] Log too large. Resetting local log");
    LittleFS.remove(LOG_FILE);
    createHeaderIfNeeded();
  }
}

String readEventsHTML() {
  if (!LittleFS.exists(EVENT_FILE)) {
    return "<p>No local events yet.</p>";
  }

  File f = LittleFS.open(EVENT_FILE, "r");
  if (!f) return "<p>Could not read events.</p>";

  String html = "<pre>";
  while (f.available()) {
    String line = f.readStringUntil('\n');
    line.replace("<", "&lt;");
    line.replace(">", "&gt;");
    html += line + "\n";
  }
  html += "</pre>";
  f.close();
  return html;
}

void handleStatusPage() {
  int storage = getStoragePercent();

  String html = "";
  html += "<html><head><title>Recon Scout v5.6</title>";
  html += "<meta name='viewport' content='width=device-width, initial-scale=1'>";
  html += "<style>";
  html += "body{font-family:Arial;background:#090909;color:#eee;padding:20px}";
  html += "h1{color:#00ff99}.card{background:#171717;padding:15px;border-radius:12px;margin:12px 0;border:1px solid #333}";
  html += ".bar{background:#333;border-radius:10px;overflow:hidden;height:16px}.fill{background:#00ff99;height:16px;width:" + String(storage) + "%}";
  html += "a{color:#00ff99}pre{white-space:pre-wrap;background:#111;padding:10px;border-radius:10px}";
  html += "</style></head><body>";
  html += "<h1>Recon Scout v5.6 Field Edition</h1>";
  html += "<div class='card'>";
  html += "<p>Status: Running</p>";
  html += "<p>Device: " + String(DEVICE_NAME) + "</p>";
  html += "<p>Uptime: " + uptimeString() + "</p>";
  html += "<p>Wi-Fi records this boot: " + String(totalWiFiLogged) + "</p>";
  html += "<p>BLE records this boot: " + String(totalBLELogged) + "</p>";
  html += "<p>Open networks seen this boot: " + String(openNetworksSeen) + "</p>";
  html += "<p>WPA3 networks seen this boot: " + String(wpa3Seen) + "</p>";
  html += "<p>Upload success count: " + String(uploadSuccessCount) + "</p>";
  html += "<p>Upload fail count: " + String(uploadFailCount) + "</p>";
  html += "<p>Local log size: " + String(getLogSize()) + " bytes</p>";
  html += "<p>Storage used: " + String(storage) + "%</p>";
  html += "<div class='bar'><div class='fill'></div></div>";
  html += "</div>";
  html += "<div class='card'>";
  html += "<p><a href='/logs'>Local Activity Log</a></p>";
  html += "<p><a href='/download'>Download local CSV</a></p>";
  html += "<p><a href='/force-upload'>Force upload</a></p>";
  html += "<p><a href='/clear-local'>Clear local ESP32 log</a></p>";
  html += "<p><a href='/clear-events'>Clear local event log</a></p>";
  html += "</div>";
  html += "</body></html>";

  server.send(200, "text/html", html);
}

void handleLogsPage() {
  String html = "";
  html += "<html><head><title>Recon Scout v5.6 Logs</title>";
  html += "<meta name='viewport' content='width=device-width, initial-scale=1'>";
  html += "<meta http-equiv='refresh' content='5'>";
  html += "<style>body{font-family:Arial;background:#090909;color:#eee;padding:20px}h1{color:#00ff99}a{color:#00ff99}pre{white-space:pre-wrap;background:#111;padding:12px;border-radius:10px;border:1px solid #333}</style>";
  html += "</head><body>";
  html += "<h1>Recon Scout v5.6 Local Activity</h1>";
  html += "<p><a href='/'>Back to Status</a></p>";
  html += readEventsHTML();
  html += "</body></html>";
  server.send(200, "text/html", html);
}

void handleDownload() {
  if (!LittleFS.exists(LOG_FILE)) {
    server.send(404, "text/plain", "No log file");
    return;
  }

  File f = LittleFS.open(LOG_FILE, "r");
  server.streamFile(f, "text/csv");
  f.close();
}

void handleForceUpload() {
  tryUploadHome();
  server.send(200, "text/plain", "Upload attempted. Check local logs and dashboard.");
}

void handleClearLocal() {
  LittleFS.remove(LOG_FILE);
  createHeaderIfNeeded();
  logEvent("[LOCAL] Local CSV log cleared");
  server.send(200, "text/plain", "Local log cleared.");
}

void handleClearEvents() {
  LittleFS.remove(EVENT_FILE);
  server.send(200, "text/plain", "Local event log cleared.");
}

void setup() {
  Serial.begin(115200);
  delay(3000);

  pinMode(BUTTON_PIN, INPUT_PULLUP);

  if (!LittleFS.begin(true)) {
    Serial.println("[ERROR] LittleFS mount failed.");
    return;
  }

  createHeaderIfNeeded();

  WiFi.mode(WIFI_AP_STA);
  WiFi.softAP(LOCAL_AP_SSID, LOCAL_AP_PASS);

  server.on("/", handleStatusPage);
  server.on("/logs", handleLogsPage);
  server.on("/download", handleDownload);
  server.on("/force-upload", handleForceUpload);
  server.on("/clear-local", handleClearLocal);
  server.on("/clear-events", handleClearEvents);
  server.begin();

  BLEDevice::init(DEVICE_NAME);
  bleScanner = BLEDevice::getScan();
  bleScanner->setActiveScan(false);
  bleScanner->setInterval(100);
  bleScanner->setWindow(99);

  logEvent("Recon Scout v5.6 Field Edition started");
  logEvent("Passive Wi-Fi + BLE field logger");
  logEvent("Local status page: http://192.168.4.1");
}

void loop() {
  server.handleClient();

  unsigned long now = millis();

  if (now - lastWiFiScan >= WIFI_SCAN_INTERVAL) {
    lastWiFiScan = now;
    scanWiFi();
  }

  if (now - lastBLEScan >= BLE_SCAN_INTERVAL) {
    lastBLEScan = now;
    scanBLE();
  }

  if (now - lastUploadTry >= UPLOAD_INTERVAL || digitalRead(BUTTON_PIN) == LOW) {
    lastUploadTry = now;
    tryUploadHome();
    delay(1000);
  }

  protectLogSize();
}
