# Action 1 Wi-Fi Webcam

Use the **original Osmo Action (2019, 1st generation)** as a **low-latency wireless webcam** on Windows — directly over the camera's Wi-Fi access point, with **no RTMP lag** and **no OBS Studio required**.

Unlike newer generations (Action 2/3/4/5 Pro), the original 2019 Osmo Action never received native USB webcam (UVC) firmware and has no HDMI output. Streaming via RTMP adds 2–5 seconds of buffering lag. This tool connects directly to the camera's local UDP `9004` live-view stream, decodes its multi-slice H.264 feed with PyAV (~3–5 ms local processing latency), and outputs directly to a native Windows virtual webcam.

> **Disclaimer:** Unofficial, independent open-source project. Not affiliated with, endorsed by, or sponsored by SZ DJI Technology Co., Ltd. Contains no DJI firmware, SDK, or proprietary assets. See [NOTICE.md](NOTICE.md).

## Features

- **Ultra-low latency:** Direct UDP `9004` H.264 live view (~3–5 ms decode-to-webcam latency vs 2–5 s RTMP).
- **Standalone Windows Webcam (No OBS needed):** Outputs directly to **Unity Video Capture** (open-source MIT DirectShow driver) — ideal for feeding straight into **NVIDIA Broadcast**, Zoom, Discord, Google Meet, Microsoft Teams, Chrome, or OBS Studio.
- **OBS Virtual Camera fallback:** Automatically falls back to **OBS Virtual Camera** if Unity Video Capture is not installed.
- **Auto Wi-Fi connect & reconnect:** Automatically detects saved `OsmoAction-*` Windows Wi-Fi profiles and reconnects when the camera's Wireless Info screen is opened.
- **Built-in local preview:** Check framing anytime at `http://127.0.0.1:8090/`.

## Known Hardware Limitations (Original 2019 Osmo Action)

- **Resolution & FPS:** The camera's Wi-Fi live-view encoder outputs **1280×720 @ ~24 fps** (H.264, 5 slices/frame).
- **Video only:** The Wi-Fi live-view stream does not carry microphone audio; use your PC microphone.
- **Internet while streaming:** While your Wi-Fi adapter is connected to the camera's access point (`192.168.2.1`), use **Ethernet** or a **second USB Wi-Fi adapter** for internet access.
- **Power & heat:** For long webcam sessions, power the camera via USB-C and keep the front screen off to reduce heat.

## Quick Start (Windows)

### Step 1 — Install the Virtual Webcam Driver (One-Time)
Right-click **`setup_driver.bat`** → **Run as administrator**.
This downloads the official open-source [schellingb/UnityCapture](https://github.com/schellingb/UnityCapture) (MIT) driver directly from GitHub and registers **`Unity Video Capture`** in Windows.

*(Optional: If you already have OBS Studio installed and prefer `OBS Virtual Camera`, you can skip Step 1.)*

### Step 2 — Run the Webcam Bridge
- **Option A (Prebuilt `.exe` — no Python needed):**
  Download `Action1Webcam.exe` from the **Releases** page and run:
  ```bat
  Action1Webcam.exe --wait
  ```
- **Option B (Run from source — Python 3.10–3.14):**
  Double-click **`run.bat`** (automatically creates `.venv`, installs dependencies, and starts).

### Step 3 — Connect Your Osmo Action 1
1. On the camera, go to **Settings → Wireless Connection → Wi-Fi Frequency** and set **2.4 GHz** if your PC Wi-Fi adapter does not support 5.8 GHz.
2. Open **Settings → Wireless Connection → Wireless Info** on the camera.
3. Connect Windows Wi-Fi to your `OsmoAction-XXXXXX` network once (so Windows saves the password). After that, `Action1Webcam` will auto-connect whenever you open Wireless Info.
4. Select **`Unity Video Capture`** (or `OBS Virtual Camera`) in **NVIDIA Broadcast**, Zoom, Discord, Google Meet, Teams, or OBS Studio.

## CLI Options

```text
--host HOST            Camera IP address (default: 192.168.2.1)
--port PORT            Camera UDP datalink port (default: 9004)
--fps FPS              Virtual camera FPS (default: 30)
--backend {auto,unitycapture,obs}
                       Virtual camera backend (default: auto -> unitycapture first)
--no-vcam              Browser preview only (no virtual camera)
--preview-port PORT    Local preview HTTP port (default: 8090, 0 to disable)
--wait                 Wait for Wi-Fi connection and auto-reconnect on drop
--ssid SSID            Saved Wi-Fi profile name to auto-connect (default: auto-detect OsmoAction-*)
--interface NAME       Windows Wi-Fi adapter name (default: any Wi-Fi adapter)
--seconds N            Stop after N seconds (default: 0 = run until Ctrl+C)
```

## Building `Action1Webcam.exe` Yourself

```bat
build_exe.bat
```
Produces a standalone `dist\Action1Webcam.exe` using PyInstaller.

## License

Licensed under the **GNU General Public License v2.0 (GPL-2.0)** — see [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md).
You are free to download, modify, fork, and redistribute this software (in source or compiled `.exe` form) under the terms of the GPL-2.0.
