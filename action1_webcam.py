#!/usr/bin/env python3
"""Action1 Wi-Fi Webcam: low-latency wireless webcam bridge for the original Osmo Action (2019).

Connects directly to the camera's Wi-Fi access point (192.168.2.1, UDP port 9004),
decodes the multi-slice 1280x720 H.264 live view with PyAV, and outputs to a
virtual webcam (Unity Video Capture or OBS Virtual Camera) plus a local browser
preview at http://127.0.0.1:8090/.

Unofficial and independent open-source project; not affiliated with DJI.
Licensed under GNU GPL-2.0.
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import io
import queue
import re
import socket
import struct
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from ctypes import wintypes
from functools import reduce
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import av
import numpy as np

from duml import build_duml_frame

LIVE_VIEW_SIZE = (1280, 720)
_HEADER = struct.Struct("<HHHBB")
VIDEO_HEADER_SIZE = 20
PICTURE_MAGIC = b"\x00\x00\x01\xff"
SEQ_STEP = 8
ACK_INTERVAL = 0.025
PING_INTERVAL = 1.5
RECEIVE_BUFFER = 2 << 20

_ACTION1_CHANNELS = (
    (100, 100, 1472, 20, 0, 10),
    (256, 400, 1472, 20, 0, 100),
    (20, 100, 1472, 20, 0, 100),
)
_ACTION1_TAIL = bytes((1, 1, 4, 10, 2))


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def find_h264_sps(data: bytes) -> int | None:
    """Return byte offset of the first H.264 SPS NAL unit start code, or None."""
    at = data.find(b"\x00\x00\x01")
    while at >= 0 and at + 3 < len(data):
        nal = data[at + 3]
        if not (nal & 0x80) and (nal & 0x1F) == 7:
            return at - 1 if at > 0 and data[at - 1] == 0 else at
        at = data.find(b"\x00\x00\x01", at + 3)
    return None


def link_packet(kind: int, session: int, seq: int, body: bytes) -> bytes:
    head = struct.pack("<HHHB", 0x8000 | ((8 + len(body)) & 0x3FFF), session, seq, kind)
    return head + bytes((reduce(int.__xor__, head, 0),)) + body


def action1_handshake_body(base_seq: int) -> bytes:
    body = struct.pack("<H", base_seq)
    for ch in _ACTION1_CHANNELS:
        body += struct.pack("<HHHHBH", *ch)
    return body + _ACTION1_TAIL


def action1_ack_body(v_cur: int, d_cur: int, e_cur: int, duml: bytes = b"") -> bytes:
    return (
        struct.pack("<HH4xHH4xHH4xH", v_cur, v_cur, d_cur, d_cur, e_cur, e_cur, len(duml))
        + duml
    )


class Action1FrameAssembler:
    """Reassembles Osmo Action (2019) H.264 slice units from UDP kind=2 video packets."""

    def __init__(self, deliver: Callable[[bytes, float], None]) -> None:
        self._deliver = deliver
        self._data = bytearray()
        self._need = 0
        self._first_packet = 0.0
        self._next_seq: int | None = None
        self._dropping = False
        self.units = 0
        self.truncated = 0

    def add(self, seq: int, payload: bytes, now: float) -> None:
        lost = self._next_seq is not None and seq != self._next_seq
        self._next_seq = (seq + SEQ_STEP) & 0xFFFF

        if payload[:4] == PICTURE_MAGIC and len(payload) >= 12:
            if self._data:
                self._flush(short=True)
            self._dropping = False
            hdr_len = payload[8] & 0x3F
            if hdr_len < 12 or hdr_len > len(payload):
                hdr_len = 12
            if payload[6] == 0xFF:
                self._need = int.from_bytes(payload[4:6], "little")
            else:
                self._need = int.from_bytes(payload[4:8], "little")
            self._first_packet = now
            chunk = payload[hdr_len:]
        elif self._need > 0:
            if lost:
                self._flush(short=True)
                self._dropping = True
                return
            chunk = payload
        else:
            if not self._dropping:
                self._dropping = True
                self.truncated += 1
            return

        take = chunk[: self._need]
        self._data += take
        self._need -= len(take)
        if self._need == 0:
            self._flush(short=False)

    def _flush(self, short: bool) -> None:
        data = bytes(self._data)
        self._data.clear()
        self._need = 0
        if short:
            self.truncated += 1
        if data:
            self.units += 1
            self._deliver(data, self._first_packet)


class Action1Decoder(threading.Thread):
    """Low-latency multi-slice H.264 decoder using PyAV codec.parse() + codec.decode()."""

    def __init__(self, on_frame: Callable[[av.VideoFrame, float], None], stop: threading.Event) -> None:
        super().__init__(daemon=True, name="action1-decoder")
        self.on_frame = on_frame
        self.stop_event = stop
        self._queue: queue.Queue[tuple[bytes, float] | None] = queue.Queue(maxsize=300)
        self.frames = 0
        self.errors = 0
        self.dropped = 0
        self._synced = False
        self._codec = self._make_codec()

    @staticmethod
    def _make_codec() -> av.CodecContext:
        codec = av.CodecContext.create("h264", "r")
        codec.options = {"flags": "low_delay+output_corrupt", "flags2": "fast"}
        codec.thread_type = "SLICE"
        return codec

    def feed(self, unit: bytes, first_packet: float = 0.0) -> None:
        try:
            self._queue.put_nowait((unit, first_packet))
        except queue.Full:
            self.dropped += 1

    def decode_unit_sync(self, unit: bytes, first_packet: float = 0.0) -> list[av.VideoFrame]:
        if not self._synced:
            off = find_h264_sps(unit)
            if off is None:
                return []
            self._synced = True
            unit = unit[off:]
            log("First H.264 SPS received: live video is flowing")

        out_frames: list[av.VideoFrame] = []
        try:
            for pkt in self._codec.parse(unit):
                for frame in self._codec.decode(pkt):
                    self.frames += 1
                    out_frames.append(frame)
                    self.on_frame(frame, first_packet)
                    first_packet = 0.0
        except av.error.FFmpegError:
            self.errors += 1
        return out_frames

    def run(self) -> None:
        while not self.stop_event.is_set():
            try:
                item = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if item is None:
                self._synced = False
                self._codec = self._make_codec()
                continue
            self.decode_unit_sync(item[0], item[1])


class Action1Datalink:
    """Direct UDP 9004 datalink for the original Osmo Action (2019)."""

    def __init__(
        self,
        host: str = "192.168.2.1",
        port: int = 9004,
        on_video: Callable[[bytes, float], None] | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.on_video = on_video
        self.stopped = threading.Event()
        self.session = 0x3230
        self.base_seq = 0x9180
        self._cursors = [self.base_seq, self.base_seq, (self.base_seq + 0x68) & 0xFFFF]
        self._ping_seq = 2
        self._last_video = 0.0
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        with contextlib.suppress(OSError):
            self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, RECEIVE_BUFFER)
        self._sock.bind(("0.0.0.0", 0))
        self._lock = threading.Lock()
        self.stats = {"packets": 0, "video_packets": 0, "video_bytes": 0}
        self.assembler = Action1FrameAssembler(self._deliver)

    def _deliver(self, unit: bytes, first_packet: float) -> None:
        if self.on_video:
            self.on_video(unit, first_packet)

    def _send_ack(self, with_ping: bool = False) -> None:
        duml = b""
        if with_ping:
            duml = build_duml_frame(0x02, 0x01, self._ping_seq, 0x00, 0x00, 0x00, b"\x01\x00")
            self._ping_seq = (self._ping_seq + 1) & 0xFFFF
        with self._lock:
            pkt = link_packet(4, self.session, 0, action1_ack_body(*self._cursors, duml))
            self._sock.sendto(pkt, (self.host, self.port))

    def _handshake(self) -> None:
        body = action1_handshake_body(self.base_seq)
        pkt = link_packet(0, self.session, 0, body)
        self._sock.settimeout(0.35)
        for _ in range(30):
            if self.stopped.is_set():
                return
            self._sock.sendto(pkt, (self.host, self.port))
            deadline = time.monotonic() + 0.35
            while time.monotonic() < deadline:
                try:
                    data, _ = self._sock.recvfrom(65535)
                except socket.timeout:
                    break
                if len(data) >= 8 and data[6] == 0:
                    log("Camera datalink handshake OK")
                    return
        raise RuntimeError(f"No handshake reply from {self.host}:{self.port}")

    def _ack_loop(self) -> None:
        last_ping = 0.0
        while not self.stopped.is_set():
            now = time.monotonic()
            need_ping = (now - last_ping) >= PING_INTERVAL
            try:
                self._send_ack(with_ping=need_ping)
                if need_ping:
                    last_ping = now
            except OSError:
                pass
            time.sleep(ACK_INTERVAL)

    def run(self) -> None:
        try:
            self._handshake()
            if self.stopped.is_set():
                return
            self._send_ack(with_ping=True)
            threading.Thread(target=self._ack_loop, daemon=True, name="action1-ack").start()
            self._sock.settimeout(0.25)
            while not self.stopped.is_set():
                try:
                    pkt, _ = self._sock.recvfrom(65535)
                except socket.timeout:
                    continue
                except OSError:
                    break
                now = time.perf_counter()
                self.stats["packets"] += 1
                if len(pkt) < VIDEO_HEADER_SIZE:
                    continue
                _, _, seq, kind, _ = _HEADER.unpack_from(pkt)
                if kind == 2:
                    self._cursors[0] = seq
                    self._last_video = time.monotonic()
                    self.stats["video_packets"] += 1
                    self.stats["video_bytes"] += len(pkt) - VIDEO_HEADER_SIZE
                    self.assembler.add(seq, pkt[VIDEO_HEADER_SIZE:], now)
                elif kind == 1 and len(pkt) >= 34:
                    if time.monotonic() - self._last_video > 0.5:
                        self._cursors[0] = struct.unpack_from("<H", pkt, 10)[0]
                    self._cursors[1] = struct.unpack_from("<H", pkt, 18)[0]
                elif kind == 3:
                    self._cursors[1] = seq
        finally:
            self.stopped.set()
            with contextlib.suppress(OSError):
                self._sock.close()

    def stop(self) -> None:
        self.stopped.set()


class Latency:
    def __init__(self) -> None:
        self._samples: list[float] = []
        self._lock = threading.Lock()

    def add(self, ms: float) -> None:
        with self._lock:
            self._samples.append(ms)

    def drain(self) -> tuple[float, float]:
        with self._lock:
            samples, self._samples = sorted(self._samples), []
        if not samples:
            return 0.0, 0.0
        return samples[len(samples) // 2], samples[min(len(samples) - 1, int(len(samples) * 0.95))]


def fit_rgb24(frame: av.VideoFrame, width: int, height: int) -> np.ndarray:
    if (frame.width, frame.height) == (width, height):
        return (frame if frame.format.name == "rgb24" else frame.reformat(format="rgb24")).to_ndarray()
    scale = min(width / frame.width, height / frame.height)
    w, h = max(2, int(frame.width * scale) & ~1), max(2, int(frame.height * scale) & ~1)
    img = frame.reformat(width=w, height=h, format="rgb24").to_ndarray()
    out = np.zeros((height, width, 3), dtype=np.uint8)
    x0, y0 = (width - w) // 2, (height - h) // 2
    out[y0 : y0 + h, x0 : x0 + w] = img
    return out


class Outputs:
    def __init__(self, use_vcam: bool, fps: int, backend: str = "auto") -> None:
        self.use_vcam = use_vcam
        self.fps = fps
        self.backend = backend
        self.cam = None
        self.latest: av.VideoFrame | None = None
        self.seq = 0
        self.cond = threading.Condition()
        self.latency = Latency()
        self._vcam_lock = threading.Lock()
        self._closed = False

    def open_vcam(self) -> None:
        if not self.use_vcam:
            return
        import pyvirtualcam

        width, height = LIVE_VIEW_SIZE
        candidates = ["unitycapture", "obs"] if self.backend == "auto" else [self.backend]
        for b in candidates:
            log(f"Opening virtual camera ({b})...")
            try:
                cam = pyvirtualcam.Camera(
                    width, height, self.fps, fmt=pyvirtualcam.PixelFormat.RGB, backend=b
                )
                with self._vcam_lock:
                    self.cam = cam
                log(f"Virtual camera ready: {cam.device} ({b}) {width}x{height} @ {self.fps} fps")
                return
            except Exception as error:
                log(f"Backend '{b}' unavailable: {error}")
        self.use_vcam = False
        log("No virtual camera backend available; running browser preview only.")
        log("Run setup_driver.bat to install Unity Video Capture, or install OBS Studio.")

    def on_frame(self, frame: av.VideoFrame, first_packet: float = 0.0) -> None:
        if self.use_vcam:
            self._to_vcam(frame)
        if first_packet:
            self.latency.add((time.perf_counter() - first_packet) * 1000)
        with self.cond:
            self.latest = frame
            self.seq += 1
            self.cond.notify_all()

    def _to_vcam(self, frame: av.VideoFrame) -> None:
        with self._vcam_lock:
            if self._closed or self.cam is None:
                return
            try:
                self.cam.send(fit_rgb24(frame, self.cam.width, self.cam.height))
            except Exception as error:
                log(f"Virtual camera stopped: {error}")
                self.use_vcam = False
                with contextlib.suppress(Exception):
                    self.cam.close()
                self.cam = None

    def close(self) -> None:
        with self._vcam_lock:
            self._closed = True
            if self.cam is not None:
                self.cam.close()
                self.cam = None


def start_preview(outputs: Outputs, port: int) -> None:
    page = (
        b"<!doctype html><title>Action 1 Wi-Fi Webcam</title>"
        b"<body style='margin:0;background:#111;display:grid;place-items:center;height:100vh'>"
        b"<img src='/stream' style='max-width:100%;max-height:100vh'>"
    )

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            pass

        def do_GET(self) -> None:
            if self.path == "/":
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(page)
                return
            if self.path not in ("/stream", "/snapshot.jpg"):
                self.send_error(404)
                return
            single = self.path == "/snapshot.jpg"
            if not single:
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.end_headers()
            last = -1
            while True:
                with outputs.cond:
                    outputs.cond.wait_for(lambda: outputs.seq != last, timeout=2)
                    frame, last = outputs.latest, outputs.seq
                if frame is None:
                    if single:
                        self.send_error(503, "No frame yet")
                        return
                    continue
                buf = io.BytesIO()
                frame.to_image().save(buf, "JPEG", quality=80)
                jpeg = buf.getvalue()
                try:
                    if single:
                        self.send_response(200)
                        self.send_header("Content-Type", "image/jpeg")
                        self.send_header("Content-Length", str(len(jpeg)))
                        self.end_headers()
                        self.wfile.write(jpeg)
                        return
                    self.wfile.write(
                        b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n"
                        % len(jpeg)
                        + jpeg
                        + b"\r\n"
                    )
                except OSError:
                    return
                time.sleep(1 / 20)

    class ReusableHTTPServer(ThreadingHTTPServer):
        allow_reuse_address = True

    server = ReusableHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True, name="preview").start()
    log(f"Preview ready: http://127.0.0.1:{port}/")


# ---- Windows Wi-Fi helpers (self-contained, stdlib only)

class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _InterfaceInfo(ctypes.Structure):
    _fields_ = [
        ("guid", _GUID),
        ("description", ctypes.c_wchar * 256),
        ("state", ctypes.c_uint),
    ]


class _InterfaceList(ctypes.Structure):
    _fields_ = [
        ("count", wintypes.DWORD),
        ("index", wintypes.DWORD),
        ("items", _InterfaceInfo * 1),
    ]


def _detect_saved_osmo_ssid() -> str | None:
    """Return the first saved Windows Wi-Fi profile starting with 'OsmoAction', if any."""
    if sys.platform != "win32":
        return None
    with contextlib.suppress(Exception):
        out = subprocess.check_output(
            ["netsh", "wlan", "show", "profiles"], text=True, errors="replace", timeout=3
        )
        for line in out.splitlines():
            m = re.search(r":\s*(OsmoAction[^\r\n]*)", line, re.IGNORECASE)
            if m:
                return m.group(1).strip()
    return None


def _trigger_wifi_connect(ssid: str, interface: str | None) -> None:
    """Silently trigger a Windows hardware Wi-Fi scan and connect to a saved profile."""
    if sys.platform != "win32":
        return
    with contextlib.suppress(Exception):
        wlan = ctypes.WinDLL("wlanapi.dll")
        handle = wintypes.HANDLE()
        version = wintypes.DWORD()
        if wlan.WlanOpenHandle(2, None, ctypes.byref(version), ctypes.byref(handle)) == 0:
            try:
                ptr = ctypes.c_void_p()
                if wlan.WlanEnumInterfaces(handle, None, ctypes.byref(ptr)) == 0 and ptr:
                    try:
                        lst = ctypes.cast(ptr, ctypes.POINTER(_InterfaceList)).contents
                        items = ctypes.cast(
                            ctypes.addressof(lst.items),
                            ctypes.POINTER(_InterfaceInfo * lst.count),
                        ).contents
                        for item in items:
                            wlan.WlanScan(handle, ctypes.byref(item.guid), None, None, None)
                    finally:
                        wlan.WlanFreeMemory(ptr)
            finally:
                wlan.WlanCloseHandle(handle, None)
    with contextlib.suppress(Exception):
        cmd = ["netsh", "wlan", "connect", f"name={ssid}"]
        if interface:
            cmd.append(f"interface={interface}")
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)


def wait_for_wifi_camera(
    max_seconds: int = 0, ssid: str | None = None, interface: str | None = None
) -> str:
    target_ssid = ssid or _detect_saved_osmo_ssid()
    hint = f" ({target_ssid})" if target_ssid else ""
    log(f"Waiting for camera Wi-Fi{hint}... Open 'Wireless Info' on your Osmo Action 1.")
    deadline = time.monotonic() + max_seconds if max_seconds > 0 else None
    last_try = 0.0

    while deadline is None or time.monotonic() < deadline:
        out = subprocess.check_output(["ipconfig"], text=True, errors="replace")
        in_wifi = False
        ipv4 = None
        gateway = None
        for line in out.splitlines():
            if not line.startswith(" ") and line.strip().endswith(":"):
                if interface:
                    in_wifi = f"Wireless LAN adapter {interface}:" in line
                else:
                    in_wifi = "Wireless LAN adapter" in line
                if in_wifi:
                    ipv4 = gateway = None
                continue
            if not in_wifi:
                continue
            if "IPv4" in line:
                m = re.search(r"(\d+\.\d+\.\d+\.\d+)", line)
                if m and not m.group(1).startswith("169.254."):
                    ipv4 = m.group(1)
            elif "Default Gateway" in line or "Varsay" in line:
                m = re.search(r"(\d+\.\d+\.\d+\.\d+)", line)
                if m:
                    gateway = m.group(1)
            if ipv4 and (gateway or ipv4.startswith("192.168.2.")):
                if not gateway:
                    parts = ipv4.split(".")
                    gateway = f"{parts[0]}.{parts[1]}.{parts[2]}.1"
                log(f"Wi-Fi connected ({ipv4}) -> camera {gateway}")
                return gateway

        now = time.monotonic()
        if target_ssid and now - last_try >= 5.0:
            last_try = now
            _trigger_wifi_connect(target_ssid, interface)
        time.sleep(0.75)

    raise TimeoutError("Timed out waiting for Wi-Fi connection to camera.")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Low-latency Wi-Fi webcam bridge for the original Osmo Action (2019)"
    )
    p.add_argument("--host", default="192.168.2.1", help="Camera IP address (default: 192.168.2.1)")
    p.add_argument("--port", type=int, default=9004, help="Camera UDP datalink port (default: 9004)")
    p.add_argument("--fps", type=int, default=30, help="Virtual camera FPS (default: 30)")
    p.add_argument(
        "--backend",
        choices=("auto", "unitycapture", "obs"),
        default="auto",
        help="Virtual camera backend (default: auto -> unitycapture first, then obs)",
    )
    p.add_argument("--no-vcam", action="store_true", help="Disable virtual camera (preview only)")
    p.add_argument("--preview-port", type=int, default=8090, help="Local preview port (0 to disable)")
    p.add_argument("--wait", action="store_true", help="Wait for Wi-Fi connection to camera")
    p.add_argument("--ssid", default=None, help="Saved Wi-Fi SSID to auto-connect (default: auto-detect OsmoAction-*)")
    p.add_argument("--interface", default=None, help="Windows Wi-Fi adapter name (default: any Wi-Fi adapter)")
    p.add_argument("--seconds", type=float, default=0.0, help="Stop after N seconds (0 = run until Ctrl+C)")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    stop = threading.Event()
    outputs = Outputs(not args.no_vcam, args.fps, backend=args.backend)
    outputs.open_vcam()
    decoder = Action1Decoder(outputs.on_frame, stop)
    decoder.start()
    if args.preview_port:
        start_preview(outputs, args.preview_port)

    try:
        while not stop.is_set():
            host = (
                wait_for_wifi_camera(
                    180 if args.seconds else 0, ssid=args.ssid, interface=args.interface
                )
                if args.wait
                else args.host
            )
            dl = Action1Datalink(host=host, port=args.port, on_video=decoder.feed)
            dl_thread = threading.Thread(target=dl.run, daemon=True, name="action1-datalink")
            dl_thread.start()

            start_time = time.monotonic()
            last_frames = outputs.seq
            last_report = start_time
            while dl_thread.is_alive():
                time.sleep(0.5)
                now = time.monotonic()
                if args.seconds and now - start_time >= args.seconds:
                    dl.stop()
                    stop.set()
                    break
                if now - last_report >= 2.0:
                    dt = now - last_report
                    frames = outputs.seq - last_frames
                    last_frames = outputs.seq
                    last_report = now
                    med, p95 = outputs.latency.drain()
                    log(
                        f"frames={outputs.seq} ({frames / dt:.1f} fps) "
                        f"video_pkts={dl.stats['video_packets']} "
                        f"errors={decoder.errors} "
                        f"latency={med:.1f}ms (p95 {p95:.1f}ms)"
                    )

            dl.stop()
            dl_thread.join(timeout=2.0)
            log(f"Session ended: frames={outputs.seq}, errors={decoder.errors}")
            if args.seconds or not args.wait:
                break
            log("Reconnecting in 2s...")
            time.sleep(2.0)
    except KeyboardInterrupt:
        log("Stopping...")
    finally:
        stop.set()
        outputs.close()


if __name__ == "__main__":
    main()
