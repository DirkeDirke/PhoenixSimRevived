"""Read-only scan for HID usage constants in PhoenixRC.exe."""

from __future__ import annotations

import sys
from pathlib import Path

import pefile
from capstone import Cs, CS_ARCH_X86, CS_MODE_32


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: python scan_phoenix_constants.py PhoenixRC.exe")
    path = Path(sys.argv[1])
    pe = pefile.PE(str(path), fast_load=False)
    data = path.read_bytes()
    base = pe.OPTIONAL_HEADER.ImageBase
    dis = Cs(CS_ARCH_X86, CS_MODE_32)
    needles = {bytes((0x30,)): "usage X", bytes((0x31,)): "usage Y", bytes((0x32,)): "usage Z",
               bytes((0x33,)): "usage Rx", bytes((0x34,)): "usage Ry", bytes((0x35,)): "usage Rz",
               bytes((0x36,)): "usage Slider", bytes((0x37,)): "usage Dial"}
    for needle, label in needles.items():
        hits = []
        start = 0
        while True:
            pos = data.find(needle, start)
            if pos < 0:
                break
            for section in pe.sections:
                raw_start = section.PointerToRawData
                raw_end = raw_start + section.SizeOfRawData
                if raw_start <= pos < raw_end:
                    va = base + section.VirtualAddress + pos - raw_start
                    if section.Characteristics & 0x20000000:
                        hits.append(va)
                    break
            start = pos + 1
        print(f"{label}: {len(hits)} executable byte hits")
        for va in hits[:80]:
            offset = pe.get_offset_from_rva(va - base)
            snippet = data[max(0, offset - 8):offset + 12]
            decoded = " | ".join(f"{i.address:08x}: {i.mnemonic} {i.op_str}" for i in dis.disasm(snippet, va - 8))
            print(f"  0x{va:x}: {snippet.hex(' ')} :: {decoded}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
