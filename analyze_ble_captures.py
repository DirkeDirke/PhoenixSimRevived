from pathlib import Path
import re
import sys


REPORT_RE = re.compile(r"^[0-9.]+,(?P<hex>(?:[0-9a-f]{2} ?)+)$", re.I)


def read_reports(path: Path) -> list[bytes]:
    reports = []
    for line in path.read_text(errors="replace").splitlines():
        match = REPORT_RE.match(line.strip())
        if match:
            reports.append(bytes.fromhex(match.group("hex")))
    return reports


for name in sys.argv[1:]:
    reports = read_reports(Path(name))
    if not reports:
        print(f"{name}: no reports")
        continue
    width = max(map(len, reports))
    print(f"--- {name}: {len(reports)} reports, {width} bytes")
    for index in range(width):
        values = [report[index] for report in reports if len(report) > index]
        if len(set(values)) > 1:
            print(f"byte {index:02}: min={min(values):02x} max={max(values):02x} "
                  f"unique={len(set(values))} values="
                  f"{' '.join(f'{value:02x}' for value in sorted(set(values))[:16])}")
