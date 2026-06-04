# Recon Scout v5.6 Field Edition

Recon Scout v5.6 Field Edition is a passive ESP32-S3 Wi-Fi/BLE field logger with a gamified, mobile-friendly dashboard.

## New in v5.6

- Recon Score + Levels
- Achievements
- Mission System
- Field Badges
- Discovery Timeline
- Device Cards
- Bottom mobile navigation
- Signal Hunter
- Live Activity / serial-style dashboard log
- Duplicate-free inventory
- Readable First Seen / Last Seen timestamps
- ESP32 local activity log at `192.168.4.1/logs`
- Flask dashboard activity log at `/logs`

## What it does not do

- No deauth
- No handshake capture
- No credential capture
- No packet injection
- No random open-network connection
- No unauthorized port scanning

## Firmware setup

Open:

```text
firmware/ReconScout_v5_6/ReconScout_v5_6.ino
```

Change:

```cpp
const char* HOME_SSID = "YOUR_WIFI_NAME";
const char* HOME_PASS = "YOUR_WIFI_PASSWORD";
const char* SERVER_URL = "http://YOUR_SERVER_IP:5000/upload";
const char* EVENT_URL = "http://YOUR_SERVER_IP:5000/event";
```

## Server setup

```bash
cd server
chmod +x install.sh run.sh
./install.sh
./run.sh
```

Open:

```text
http://YOUR_SERVER_IP:5000
```
