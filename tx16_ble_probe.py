"""Inspect a TX16 BLE HID device without modifying Phoenix RC.

Requires the hidapi Python package:
    py -m pip install hidapi

Examples:
    py tx16_ble_probe.py --list
    py tx16_ble_probe.py --match TX16 --dump 10

The report bytes are intentionally not decoded yet. BLE HID report layouts
vary with the TX16 firmware/module, so decoding is based on observed data.
"""

from __future__ import annotations

import argparse
import importlib
import sys
import time
from typing import Any


def load_hid() -> Any:
    try:
        return importlib.import_module("hid")
    except ImportError as exc:
        raise SystemExit(
            "Missing dependency. Install it with: py -m pip install hidapi"
        ) from exc


def text(value: object) -> str:
    if value is None:
        return ""
    return str(value).replace("\r", " ").replace("\n", " ")


def describe(device: dict[str, Any]) -> str:
    vid = int(device.get("vendor_id", 0))
    pid = int(device.get("product_id", 0))
    return (
        f"VID={vid:04X} PID={pid:04X} "
        f"manufacturer={text(device.get('manufacturer_string'))!r} "
        f"product={text(device.get('product_string'))!r} "
        f"serial={text(device.get('serial_number'))!r} "
        f"path={text(device.get('path'))!r}"
    )


def list_devices(hid: Any, match: str | None) -> list[dict[str, Any]]:
    devices = list(hid.enumerate())
    needle = (match or "").casefold()
    selected: list[dict[str, Any]] = []
    for device in devices:
        line = describe(device)
        if needle and needle not in line.casefold():
            continue
        selected.append(device)
    return selected


def dump_reports(device_info: dict[str, Any], seconds: float) -> None:
    hid = load_hid()
    device = hid.device()
    path = device_info.get("path")
    if path is None:
        raise SystemExit("The selected HID device has no openable path.")
    device.open_path(path)
    device.set_nonblocking(True)
    print(f"Opened: {describe(device_info)}")
    print("timestamp_ms,bytes_hex")
    deadline = time.perf_counter() + seconds
    count = 0
    try:
        while time.perf_counter() < deadline:
            report = device.read(256)
            if report:
                now_ms = time.perf_counter_ns() / 1_000_000
                print(f"{now_ms:.3f},{bytes(report).hex(' ')}", flush=True)
                count += 1
            else:
                time.sleep(0.001)
    finally:
        device.close()
    print(f"Captured {count} reports in {seconds:.3f} seconds.")


def dump_descriptor(device_info: dict[str, Any]) -> None:
    hid = load_hid()
    device = hid.device()
    path = device_info.get("path")
    if path is None:
        raise SystemExit("The selected HID device has no openable path.")
    device.open_path(path)
    try:
        descriptor = device.get_report_descriptor()
    finally:
        device.close()
    print(f"Descriptor for: {describe(device_info)}")
    print(f"Length: {len(descriptor)} bytes")
    print(bytes(descriptor).hex(" "))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="list HID devices")
    parser.add_argument(
        "--match",
        help="case-insensitive text filter, for example TX16 or Radiomaster",
    )
    parser.add_argument(
        "--dump",
        type=float,
        metavar="SECONDS",
        help="capture raw reports from the matching device",
    )
    parser.add_argument(
        "--descriptor",
        action="store_true",
        help="print the HID report descriptor for the matching device",
    )
    args = parser.parse_args()

    hid = load_hid()
    devices = list_devices(hid, args.match)
    if args.list or (args.dump is None and not args.descriptor):
        for index, device in enumerate(devices):
            print(f"[{index}] {describe(device)}")
        if not devices:
            print("No matching HID devices found.")
        return 0

    if len(devices) != 1:
        print(f"Expected exactly one matching device; found {len(devices)}:")
        for index, device in enumerate(devices):
            print(f"[{index}] {describe(device)}")
        return 2

    if args.descriptor:
        dump_descriptor(devices[0])
        return 0

    dump_reports(devices[0], args.dump)
    return 0


if __name__ == "__main__":
    sys.exit(main())
