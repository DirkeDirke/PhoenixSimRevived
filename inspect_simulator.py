from pathlib import Path
import sys
import re


def offsets(data: bytes, pattern: bytes) -> list[int]:
    result = []
    start = 0
    while True:
        found = data.find(pattern, start)
        if found < 0:
            return result
        result.append(found)
        start = found + 1


patterns = {
    "original VID": bytes.fromhex("3d 81 17 00 00"),
    "original PID": bytes.fromhex("3d 98 08 00 00"),
    "USB VID 1209": bytes.fromhex("3d 09 12 00 00"),
    "USB PID 4F54": bytes.fromhex("3d 54 4f 00 00"),
    "BLE VID E502": bytes.fromhex("3d 02 e5 00 00"),
    "BLE PID BBAB": bytes.fromhex("3d ab bb 00 00"),
    "auth branch": bytes.fromhex("3b c8 75 27"),
    "patched auth": bytes.fromhex("3b c8 90 90"),
}

for name in sys.argv[1:]:
    path = Path(name)
    data = path.read_bytes()
    print(path)
    for match in re.finditer(rb"vid_([0-9a-fA-F]{4})&pid_([0-9a-fA-F]{4})", data):
        vid, pid = match.group(1).decode(), match.group(2).decode()
        vid_cmp = bytes([0x3D]) + int(vid, 16).to_bytes(4, "little")
        pid_cmp = bytes([0x3D]) + int(pid, 16).to_bytes(4, "little")
        print(f"  string {match.group(0)!r} at {match.start()} "
              f"cmp_vid={data.count(vid_cmp)} cmp_pid={data.count(pid_cmp)}")
    for label, pattern in patterns.items():
        found = offsets(data, pattern)
        if found:
            print(f"  {label}: {len(found)} at {found[:10]}")
    for marker in (b"vid_e502&pid_bbab", b"vid_1781&pid_0898", b"BBAB", b"bbab"):
        for found in offsets(data, marker):
            lo = max(0, found - 32)
            hi = min(len(data), found + len(marker) + 32)
            print(f"  {marker!r} at {found}: {data[lo:hi].hex(' ')}")
