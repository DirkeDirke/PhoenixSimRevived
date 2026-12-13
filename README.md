# PhoenixRC TX16 Launcher

A Windows Python launcher and diagnostic toolkit for using a Radiomaster
TX16S as a PhoenixRC controller over wired USB or ELRS BLE.

## Upstream attribution

This project started from [effteGSX/PhoenixSimRevived](https://github.com/effteGSX/PhoenixSimRevived)
and retains its MIT licensing and attribution. This version adds TX16S USB/BLE
device detection, PhoenixRC compatibility patching, and HID diagnostics.

The PhoenixRC executables are third-party artifacts and are not part of this
MIT-licensed source project.

## Features

- Enumerates HID controllers through `hidapi`.
- Detects the TX16 wired device (`VID=1209 PID=4F54`).
- Detects the TX16 ELRS BLE device (`VID=E502 PID=BBAB`).
- Applies the PhoenixRC compatibility patch before launching PhoenixRC.
- Preserves `PhoenixRC.exe.bak` as a rollback copy when patching.
- Includes tools for HID descriptors, raw reports, and capture analysis.

## Requirements

- Windows
- Python 3.10 or newer
- PhoenixRC installed separately
- `hidapi`

Install the Python dependency:

```powershell
python -m pip install -r requirements.txt
```

## Build a standalone EXE

The launcher can be distributed as a single Windows executable. The target
computer does not need Python installed, but it still needs PhoenixRC and the
appropriate HID permissions/drivers.

From PowerShell on a build computer with Python installed, run:

```powershell
.\build_exe.ps1
```

The result is `dist\PhoenixRCLauncher.exe`. Copy that EXE to the PhoenixRC
installation directory, next to `PhoenixRC.exe` or `Simulator.exe`, before
running it.

## Run

From this directory:

```powershell
python launcher.py
```

Select the TX16 device, then launch PhoenixRC. PhoenixRC should be closed
before applying a patch because Windows may lock the executable.

## Diagnostics

List HID devices:

```powershell
python tx16_ble_probe.py --list
```

Show the selected device descriptor:

```powershell
python tx16_ble_probe.py --match ELRS --descriptor
```

The executable patch is intentionally specific to the PhoenixRC binary
signature found by the launcher. A failed signature check stops without
writing the executable.

## Safety and rollback

The launcher creates or uses `PhoenixRC.exe.bak` before writing a patched
`PhoenixRC.exe`. To restore the original installation, close PhoenixRC and
replace the patched executable with that backup using Windows Explorer.

The PhoenixRC executable and controller capture files are local artifacts;
they are excluded from Git by default.
