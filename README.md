# GTMC Car (丰云行) Home Assistant Integration

[English](./README.md) | [简体中文](./README_zh.md)

This custom component integrates GAC Toyota **GTMC (丰云行)** vehicles into Home Assistant. It allows you to monitor real-time vehicle diagnostics, fuel/range status, and location, and offers remote controls for locks, flash lights, and the air conditioning (AC) system.

---

## 🌟 Key Features

* 🚗 **Real-time Vehicle Status**:
  * **Doors & Windows**: Live open/closed tracking of passenger doors and windows (`binary_sensor`).
  * **Headlights & Taillights**: High-beam and rear light switch monitors (`binary_sensor`).
* 📊 **Trip & Fuel Statistics**:
  * **Odometer & Range**: Total mileage (ODO) and remaining cruising distance (`sensor`).
  * **Remaining Fuel**: Percent percentage of fuel left (`sensor`).
  * **Average Fuel Consumption**: Average fuel worn per 100km (`sensor`).
* 📍 **Vehicle GPS Tracking**:
  * Real-time latitude and longitude coordinates along with update timestamps (available as state attributes of the range sensor).
* ⚡ **Remote Commands**:
  * 🔒 **Door Lock**: Lock/Unlock doors remotely (`lock`).
  * 💡 **Find Car**: Control headlights flashing (`switch`).
  * ❄️ **Climate Control (AC Switch)**: Turn vehicle air conditioning (AC) ON and OFF (`switch`).
* 🔐 **Cryptographic Signatures & Security**:
  * Fully supports GAC Toyota's latest client verification protocols. Automatically signs payloads using AES-128-ECB hashes (`X-Request-Signature`) and SHA-1 timestamps (`signature`) to bypass `500 Internal Server Error` on remote control requests.

---

## 📦 Installation

### Manual Installation

1. Copy the `custom_components/har_device` folder into your Home Assistant's configuration directory under `custom_components/`.
2. Restart Home Assistant.

---

## ⚙️ Configuration

1. In Home Assistant, go to **Settings -> Devices & Services -> Add Integration**.
2. Search for **GTMC Car (丰云行)** (or **har_device**) and select it.
3. Choose a setup method:

   **Option A: Import a capture file (recommended)**

   1. Install a packet-capture tool on your phone (iOS: Stream / Thor; Android: HttpCanary) or on your computer (mitmproxy / Charles).
   2. Open the 丰云行 app, go to the **home or vehicle-control page**, and perform a normal action (viewing vehicle status is enough), then stop capturing.
   3. Export the **HAR** file and copy its full contents.
   4. In the integration config, choose "Import capture file", paste it and continue. The integration **auto-extracts** `phone` / `vin` / `user_id` / `token`; any missing field is left blank for you to fill in.

   **Option B: Manual entry**

   Fill in the four fields directly:
   * `phone`: Registered phone number for the 丰云行 app.
   * `vin`: Vehicle Identification Number (chassis number, 17 chars).
   * `user_id`: Your 丰云行 user ID.
   * `token`: The authorization bearer token (`Authorization`) obtained via app intercept/HAR capture.

> [!IMPORTANT]
> **It is highly recommended to use a Family Sharing (sub-account) to log in and obtain the Token for this integration.**
> If you use the owner's primary account token, logging back into the mobile app will invalidate the token and kick the integration offline. Using a shared family account keeps both the app and Home Assistant online concurrently.

*Note: Multi-vehicle setup is fully supported. If you own multiple GTMC vehicles, simply repeat the setup process for each VIN.*

> [!TIP]
> **Token expired?**
> When the integration detects an expired or kicked token (`resultCode: 40303`), it automatically opens a **reauthorization** screen. Paste a freshly captured token there — no need to delete and re-add the integration.


---

## 🛡️ Security Disclaimer

* **Credential Safety**: This integration runs entirely on your local Home Assistant instance. All credentials (token, phone number, VIN) are securely saved in Home Assistant's internal database (`config_entries`) and are never sent to external servers.
* **Disclaimer**: This integration is unofficial and not associated with GAC Toyota. Please use the remote control and unlock functions in safe environments.
