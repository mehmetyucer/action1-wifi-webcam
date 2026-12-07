"""Minimal DUML frame encoder (CRC-8 and CRC-16) for Osmo Action (2019) Wi-Fi datalink."""

from __future__ import annotations

import struct


def _make_crc8_table(poly: int = 0x8C) -> tuple[int, ...]:
    table = []
    for i in range(256):
        val = i
        for _ in range(8):
            val = (val >> 1) ^ poly if (val & 1) else (val >> 1)
        table.append(val)
    return tuple(table)


def _make_crc16_table(poly: int = 0x8408) -> tuple[int, ...]:
    table = []
    for i in range(256):
        val = i
        for _ in range(8):
            val = (val >> 1) ^ poly if (val & 1) else (val >> 1)
        table.append(val)
    return tuple(table)


_CRC8_TABLE = _make_crc8_table()
_CRC16_TABLE = _make_crc16_table()


def crc8(data: bytes, init: int = 0x77) -> int:
    crc = init
    for b in data:
        crc = _CRC8_TABLE[(crc ^ b) & 0xFF]
    return crc


def crc16(data: bytes, init: int = 0x3692) -> int:
    crc = init
    for b in data:
        crc = (crc >> 8) ^ _CRC16_TABLE[(crc ^ b) & 0xFF]
    return crc & 0xFFFF


def build_duml_frame(
    sender: int,
    receiver: int,
    seq: int,
    flags: int,
    cmd_set: int,
    cmd_id: int,
    payload: bytes = b"",
) -> bytes:
    """Encode a standard 0x55 DUML frame with header CRC-8 and trailing CRC-16."""
    length = 13 + len(payload)
    head = struct.pack("<BH", 0x55, (1 << 10) | (length & 0x3FF))
    body = (
        head
        + bytes((crc8(head),))
        + struct.pack("<BBHBBB", sender, receiver, seq & 0xFFFF, flags, cmd_set, cmd_id)
        + payload
    )
    return body + struct.pack("<H", crc16(body))
