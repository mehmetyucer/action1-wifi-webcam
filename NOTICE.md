# Legal Notices & Third-Party Attributions

## Trademarks & Independence Disclaimer

This project is an **unofficial, independent open-source interoperability tool**.
It is **not affiliated with, endorsed by, or sponsored by SZ DJI Technology Co., Ltd.**
"DJI", "Osmo", "Osmo Action", and "DJI Mimo" are trademarks of SZ DJI Technology Co., Ltd.,
used solely to identify compatible hardware.

This repository contains **no DJI source code, firmware, SDKs, logos, or proprietary assets**,
and no code or assets from any third-party closed-source software.

This software is provided **"AS IS", without warranty of any kind** (see `LICENSE`).

## Third-Party Open-Source Dependencies

None of the following libraries or drivers are committed to this repository; they are installed
separately from their official upstream sources via `pip` or `setup_driver.bat` (or bundled when
building a GPL-2.0 executable via `build_exe.bat`):

| Component | Upstream | License |
|---|---|---|
| **PyAV** | https://github.com/PyAV-Org/PyAV | BSD-3-Clause (binary wheels bundle FFmpeg under LGPL-2.1 / GPL) |
| **NumPy** | https://github.com/numpy/numpy | BSD-3-Clause |
| **Pillow** | https://github.com/python-pillow/Pillow | MIT-CMU |
| **pyvirtualcam** | https://github.com/letmaik/pyvirtualcam | GPL-2.0 |
| **UnityCapture** (optional virtual webcam driver) | https://github.com/schellingb/UnityCapture | MIT (`UnityCaptureFilter`) / zlib (`UnityCapturePlugin`) |
| **OBS Studio** (optional virtual webcam backend) | https://obsproject.com/ | GPL-2.0 |

## Prior Open-Source Protocol Research

The wireless interoperability approach builds upon public community documentation of the
DJI DUML framing format and UDP datalink layer:

- **osmocam** by luisreysan — https://github.com/luisreysan/osmocam (MIT License)
- **osmosis** by Konrad Iturbe — https://github.com/KonradIT/osmosis (MIT License)
- **dji-firmware-tools** by o-gs — https://github.com/o-gs/dji-firmware-tools (GPL)
