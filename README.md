# PhoenixRC TX16 Launcher

A Windows Python launcher and diagnostic toolkit for using a Radiomaster
TX16S as a PhoenixRC controller over wired USB or ELRS BLE.

##Instructions

Run Phoenix DVD V5.5 setup. 
The online updates should work when you start PhoenixRC. If not manually add all upgrade packages as instructed on https://www.rc-thoughts.com/2020/12/phoenix-sim-is-back-online/index.html (With Many Thanks, RC-Thoughts.Com!) 

exit after update, and re-run until all updates are installed install, update 1..2 (v6.0.i) start phoenix...  it will tell you you need a dongle.  Bummer.  Exit Phoenix.   

Enter BLE joystick mode on your radio ELRS Lua script.  

Note : ensure ALL stick are centered, including the Throttle, or you 'll have calibration issues.   
Add the BLE device to your windows Bluetooth devices. "ELRS Joystick" should be in the BT device list.  

In Windows start menu run "setup usb game controllers". and Verify the Radiomaster is recognized as a BT joystick there. 
    the BLE connection is listed as an "8 axis 8 button device"  
    under advanced, set it as the default device.  Test will show you the joystick is working when you wiggle the sticks.  

Now make a BACKUP Copy of the PhoenixRC.exe file.  (so you can revert the launcher script pach if needed)   

obtain launcher.py or launcher.exe from github (https://github.com/DirkeDirke/PhoenixSimRevived) 

Copy the Launcher.py (or .exe) into the Phoenix RC install directory. (The .exe. is a package of the same script, so you do not need to have Python installed)   
Run the launcher script. select ELRS BLE joystick from the list. and select 'launch PhoenixRC"
Go trought the setup, it will tell you no transmitter connected.  continue until you can install the other plugins,  you can do those later.  

Now in PhoenixRC go to system - your transmitter  and select the 8 axis 8 button device, then 'calibrate' (start with ALL sticks centered!) 

Then System your controls - New Profile -  give it a neme and quick setup - may need to play with the mapping afterwards / invert channels as needed.  

Happy flying !   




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
