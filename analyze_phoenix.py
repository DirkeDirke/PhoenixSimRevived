"""Read-only PE/HID analysis for PhoenixRC.exe."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pefile
from capstone import Cs, CS_ARCH_X86, CS_MODE_32, CS_MODE_64


INTERESTING = (
    "SetupDi",
    "HidD_",
    "HidP_",
    "CreateFile",
    "ReadFile",
    "HidP_GetUsageValue",
    "HidP_GetUsages",
    "HidP_GetScaledUsageValue",
    "DeviceIoControl",
)


def va_to_file_offset(pe: pefile.PE, va: int) -> int | None:
    image_base = pe.OPTIONAL_HEADER.ImageBase
    rva = va - image_base
    try:
        return pe.get_offset_from_rva(rva)
    except pefile.PEFormatError:
        return None


def find_rel32_callers(pe: pefile.PE, data: bytes, target: int) -> list[int]:
    """Find direct x86 CALL rel32 instructions targeting a VA."""
    image_base = pe.OPTIONAL_HEADER.ImageBase
    results: list[int] = []
    for section in pe.sections:
        if not section.Characteristics & 0x20000000:
            continue
        raw = section.get_data()
        section_va = image_base + section.VirtualAddress
        for index in range(0, max(0, len(raw) - 5)):
            if raw[index] != 0xE8:
                continue
            displacement = int.from_bytes(raw[index + 1:index + 5], "little", signed=True)
            call_va = section_va + index
            if call_va + 5 + displacement == target:
                results.append(call_va)
    return results


def main() -> int:
    if len(sys.argv) < 2:
        raise SystemExit("usage: python analyze_phoenix.py PhoenixRC.exe [--length N] [hex_va ...]")
    length = 0x180
    args = sys.argv[2:]
    if "--length" in args:
        index = args.index("--length")
        try:
            length = int(args[index + 1], 0)
        except (IndexError, ValueError) as exc:
            raise SystemExit("--length requires an integer, e.g. 0x80") from exc
        del args[index:index + 2]
    path = Path(sys.argv[1])
    pe = pefile.PE(str(path), fast_load=False)
    mode = CS_MODE_64 if pe.FILE_HEADER.Machine == 0x8664 else CS_MODE_32
    image_base = pe.OPTIONAL_HEADER.ImageBase
    print(f"file: {path}")
    print(f"machine: 0x{pe.FILE_HEADER.Machine:04x}")
    print(f"image_base: 0x{image_base:x}")

    imports: dict[str, int] = {}
    for entry in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []):
        dll = entry.dll.decode(errors="replace")
        for item in entry.imports:
            if not item.name:
                continue
            name = item.name.decode(errors="replace")
            if any(part in name for part in INTERESTING):
                va = image_base + item.address - image_base
                imports[name] = va
                print(f"import {name} @ 0x{va:x} ({dll})")

    data = path.read_bytes()
    targets: dict[str, int] = {}
    for needle in (b"USB interface", b"vid_e502&pid_bbab", b"vid_1781&pid_0898"):
        offset = data.lower().find(needle.lower())
        if offset >= 0:
            for section in pe.sections:
                start = section.PointerToRawData
                end = start + section.SizeOfRawData
                if start <= offset < end:
                    targets[needle.decode(errors="replace")] = (
                        image_base + section.VirtualAddress + offset - start
                    )
                    print(f"string {needle!r} @ file 0x{offset:x}, VA 0x{targets[needle.decode(errors='replace')]:x}")
                    break

    executable_sections = [s for s in pe.sections if s.Characteristics & 0x20000000]

    dis = Cs(CS_ARCH_X86, mode)
    dis.detail = False
    for raw_va in args:
        va = int(raw_va, 16)
        offset = va_to_file_offset(pe, va)
        if offset is None:
            print(f"\nVA 0x{va:x}: not mapped to a file offset")
            continue
        snippet = data[offset:offset + length]
        print(f"\ndisassembly at VA 0x{va:x}")
        for insn in dis.disasm(snippet, va):
            print(f"  {insn.address:08x}: {insn.mnemonic:7} {insn.op_str}")

    for raw_va in args:
        va = int(raw_va, 16)
        callers = find_rel32_callers(pe, data, va)
        if callers:
            print(f"\ndirect CALL xrefs to 0x{va:x}")
            for caller in callers:
                print(f"  0x{caller:x}")
        pointer = va.to_bytes(4, "little")
        print(f"data references to 0x{va:x}")
        for section in pe.sections:
            raw = section.get_data()
            base_file = section.PointerToRawData
            for index in range(0, max(0, len(raw) - 3)):
                if raw[index:index + 4] == pointer:
                    print(f"  file 0x{base_file + index:x}, VA 0x{image_base + section.VirtualAddress + index:x}")

    for name, target in {**imports, **targets}.items():
        target_bytes = target.to_bytes(8 if mode == CS_MODE_64 else 4, "little")
        print(f"\nxrefs to {name} (0x{target:x})")
        for section in executable_sections:
            raw = section.get_data()
            base_file = section.PointerToRawData
            for match in re.finditer(re.escape(target_bytes[-4:]), raw):
                file_offset = base_file + match.start()
                code_va = image_base + section.VirtualAddress + match.start()
                print(f"  candidate file 0x{file_offset:x}, VA 0x{code_va:x}")
                start = max(0, match.start() - 24)
                snippet = raw[start:min(len(raw), match.start() + 32)]
                dis = Cs(CS_ARCH_X86, mode)
                dis.detail = False
                for insn in dis.disasm(snippet, image_base + section.VirtualAddress + start):
                    print(f"    {insn.address:08x}: {insn.mnemonic:7} {insn.op_str}")
                break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
