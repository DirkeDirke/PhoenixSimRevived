import sys, os, re, shutil, struct, subprocess, json, threading, tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path

PATCH_STRING_FIND  = b"vid_1781&pid_0898"
PATCH_VID_FIND     = bytes([0x3D, 0x81, 0x17, 0x00, 0x00])
PATCH_PID_FIND     = bytes([0x3D, 0x98, 0x08, 0x00, 0x00])
PATCH_AUTH_FIND    = bytes([0x3B, 0xC8, 0x75, 0x27])
PATCH_AUTH_REPLACE = bytes([0x3B, 0xC8, 0x90, 0x90])
PATCH_DEVICE_RE = re.compile(rb"vid_([0-9a-fA-F]{4})&pid_([0-9a-fA-F]{4})")
BLE_PATH_TOKEN = b"bbab"
# Phoenix's HID worker allocates its raw input buffer from HIDP_CAPS. The
# wired TX16 path uses a 20-byte report; the BLE path reports 18 bytes. The
# BLE-only patch keeps the reader buffer at 20 bytes so a normalized report
# can be consumed without changing the wired path.
BLE_INPUT_LENGTH_FIND = bytes([0x0F, 0xB7, 0x47, 0x20])
BLE_INPUT_LENGTH_REPLACE = bytes([0x66, 0xB8, 0x14, 0x00])

def find_all(data, pattern):
    offsets, start = [], 0
    while True:
        idx = data.find(pattern, start)
        if idx == -1: break
        offsets.append(idx)
        start = idx + 1
    return offsets


def extract_vid_pid(instance_id):
    """Extract VID/PID from USB and Bluetooth HID instance IDs.

    USB HID devices normally use ``VID_1234&PID_5678``. Bluetooth HID
    devices exposed through HID over GATT commonly use
    ``VID&011234_PID&5678``; the leading ``01`` identifies the Bluetooth
    vendor/product encoding and is not part of the four-digit VID.
    """
    usb = re.search(r"VID_([0-9A-Fa-f]{4})&PID_([0-9A-Fa-f]{4})", instance_id)
    if usb:
        return usb.group(1).upper(), usb.group(2).upper()

    bluetooth = re.search(
        r"VID&01([0-9A-Fa-f]{4})_PID&([0-9A-Fa-f]{4})", instance_id
    )
    if bluetooth:
        return bluetooth.group(1).upper(), bluetooth.group(2).upper()
    return None


def get_hidapi_controllers():
    """Enumerate HID devices using hidapi, including Bluetooth HID devices.

    hidapi sees both USB HID and HID-over-GATT devices through the same API.
    This avoids relying on the PnP instance-ID format, which differs between
    USB and Bluetooth and can also be unavailable to a non-elevated process.
    """
    try:
        import hid
    except ImportError:
        return []

    seen, out = set(), []
    generic = {"", "hid-compliant game controller", "usb input device",
               "hid-compliant device", "hid-compliant vendor-defined device"}
    for device in hid.enumerate():
        try:
            vid = int(device.get("vendor_id", 0))
            pid = int(device.get("product_id", 0))
        except (TypeError, ValueError):
            continue
        if not vid or not pid or (vid, pid) in seen:
            continue
        seen.add((vid, pid))

        manufacturer = device.get("manufacturer_string") or ""
        product = device.get("product_string") or ""
        name = product if product.lower() not in generic else manufacturer
        if not name:
            name = manufacturer or "HID device"
        if manufacturer.strip().lower() == "elrs":
            name = f"ELRS BLE Joystick ({product or 'HID'})"
        out.append((f"{name} (VID={vid:04X} PID={pid:04X})",
                    f"{vid:04X}", f"{pid:04X}"))
    return out


def find_patch_target(base):
    """Find the Phoenix binary that contains the HID validation code."""
    candidates = [base / "PhoenixRC.exe", base / "Simulator.exe"]

    def has_device_signature(data):
        """Return whether data has a Phoenix HID string/comparison pair."""
        for match in PATCH_DEVICE_RE.finditer(data):
            old_vid = int(match.group(1), 16)
            old_pid = int(match.group(2), 16)
            vid_cmp = bytes([0x3D]) + struct.pack("<I", old_vid)
            pid_cmp = bytes([0x3D]) + struct.pack("<I", old_pid)
            if vid_cmp in data and pid_cmp in data:
                return True
        return False

    for candidate in candidates:
        if not candidate.exists():
            continue
        try:
            data = candidate.read_bytes()
        except OSError:
            continue
        if (PATCH_STRING_FIND in data or PATCH_AUTH_FIND in data or
                has_device_signature(data)):
            return candidate

    # A successful prior run replaces the embedded device string, so the
    # current executable no longer contains the original signature. Its
    # rollback backup does. Prefer that executable instead of falling back to
    # a different Phoenix binary that happens to exist in the same folder.
    for candidate in candidates:
        backup = candidate.with_suffix(".exe.bak")
        if not backup.exists():
            continue
        try:
            if has_device_signature(backup.read_bytes()):
                return candidate
        except OSError:
            continue

    # Keep a useful error path if neither binary contains a recognizable
    # signature. Simulator.exe is the main executable in this installation.
    return next((p for p in (candidates[1], candidates[0]) if p.exists()),
                candidates[1])

def patch_exe(exe_path, vid, pid):
    vid, pid = vid.lower(), pid.lower()
    vid_int, pid_int = int(vid, 16), int(pid, 16)
    new_string  = f"vid_{vid}&pid_{pid}".encode("ascii")
    if len(new_string) != len(PATCH_STRING_FIND):
        return False, "VID/PID must each be exactly 4 hex characters."

    backup = exe_path.with_suffix(".exe.bak")

    # Prefer the existing backup only when it still contains a recognizable
    # device signature. If another patcher created that backup, it may no
    # longer contain the original 1781:0898 Phoenix signature.
    current_data = exe_path.read_bytes()
    backup_data = backup.read_bytes() if backup.exists() else b""

    def locate_pair(data):
        """Return the first complete string/comparison signature in data."""
        for match in PATCH_DEVICE_RE.finditer(data):
            old_vid = match.group(1).decode("ascii").lower()
            old_pid = match.group(2).decode("ascii").lower()
            old_vid_cmp = bytes([0x3D]) + struct.pack("<I", int(old_vid, 16))
            old_pid_cmp = bytes([0x3D]) + struct.pack("<I", int(old_pid, 16))
            if old_vid_cmp in data and old_pid_cmp in data:
                return (match.start(), match.end(), old_vid, old_pid,
                        old_vid_cmp, old_pid_cmp)
        return None

    # Prefer a backup only when it contains a complete signature. This avoids
    # selecting an unrelated or partially patched backup.
    source = backup_data if locate_pair(backup_data) else current_data
    data = bytearray(source)

    # Locate the device identity currently embedded in the EXE. This supports
    # original Phoenix files as well as EXEs already patched for USB 1209:4F54
    # or another HID device.
    located = locate_pair(data)
    if located is None:
        return False, "No recognizable Phoenix HID VID/PID signature found in the EXE."
    string_offset, string_end, old_vid, old_pid, old_vid_cmp, old_pid_cmp = located

    replacements = [
        (old_vid_cmp, bytes([0x3D]) + struct.pack("<I", vid_int),
         "VID integer"),
        (old_pid_cmp, bytes([0x3D]) + struct.pack("<I", pid_int),
         "PID integer"),
    ]
    # Phoenix compares the device path as a substring. USB paths contain
    # ``vid_XXXX&pid_YYYY``; the TX16 BLE path contains ``bbab``. Keep the
    # original string slot size and zero-fill the unused bytes.
    path_token = (BLE_PATH_TOKEN if (vid, pid) == ("e502", "bbab")
                  else new_string)
    slot_size = string_end - string_offset
    if len(path_token) > slot_size:
        return False, "The BLE path token does not fit the EXE string slot."
    data[string_offset:string_end] = path_token.ljust(slot_size, b"\0")

    for find, replace, name in replacements:
        offsets = find_all(data, find)
        if not offsets:
            return False, f"Pattern not found: '{name}'. Wrong EXE version?"
        for off in offsets:
            data[off:off + len(replace)] = replace

    # The other patcher may already have changed this branch. Accept either
    # the original branch (patch it) or the already-patched NOP form.
    if PATCH_AUTH_FIND in data:
        data[:] = data.replace(PATCH_AUTH_FIND, PATCH_AUTH_REPLACE)
    elif PATCH_AUTH_REPLACE not in data:
        return False, "Phoenix authentication patch was not found in the EXE."

    if (vid, pid) == ("e502", "bbab"):
        offsets = find_all(data, BLE_INPUT_LENGTH_FIND)
        if len(offsets) != 1:
            return False, (
                "BLE input-length patch expected one Phoenix HID allocation "
                f"site, found {len(offsets)}. Wrong EXE version?"
            )
        offset = offsets[0]
        data[offset:offset + len(BLE_INPUT_LENGTH_REPLACE)] = BLE_INPUT_LENGTH_REPLACE

    if not backup.exists():
        shutil.copy2(exe_path, backup)
    exe_path.write_bytes(data)
    return True, f"OK (changed VID/PID {old_vid}:{old_pid} to {vid}:{pid})"

def get_controllers():
    # Use hidapi first. It handles both USB HID and Bluetooth HID-over-GATT,
    # including the TX16 BLE device (ELRS VID E502 / PID BBAB).
    hid_controllers = get_hidapi_controllers()
    if hid_controllers:
        return hid_controllers

    try:
        # Get ALL HID devices plus their BusReportedDeviceDesc
        cmd = ('powershell -NoProfile -Command "'
               "$devices = Get-PnpDevice -Class HIDClass | Where-Object {$_.Status -eq 'OK'}; "
               "$out = foreach ($d in $devices) { "
               "  $desc = (Get-PnpDeviceProperty -InstanceId $d.InstanceId "
               "    -KeyName 'DEVPKEY_Device_BusReportedDeviceDesc' "
               "    -ErrorAction SilentlyContinue).Data; "
               "  [PSCustomObject]@{ "
               "    FriendlyName=$d.FriendlyName; "
               "    InstanceId=$d.InstanceId; "
               "    ProductName=$desc } }; "
               "$out | ConvertTo-Json -Compress\"")
        r = subprocess.run(cmd, capture_output=True, text=True, shell=True, timeout=20)
        devices = json.loads(r.stdout or "[]")
        if isinstance(devices, dict): devices = [devices]

        # Build a VID/PID -> real name lookup from USB\ parent entries
        # These reliably have the actual product name (e.g. "SPEKTRUM DXS")
        usb_names = {}
        for d in devices:
            iid     = d.get("InstanceId", "")
            product = d.get("ProductName") or ""
            if iid.startswith("USB\\") and product:
                parsed = extract_vid_pid(iid)
                if parsed:
                    key = parsed
                    usb_names[key] = product

        # Now build the controller list from HID\ game controller entries
        seen, out = set(), []
        generic = {"hid-compliant game controller", "usb input device",
                   "hid-compliant device", "hid-compliant vendor-defined device"}
        for d in devices:
            iid      = d.get("InstanceId", "")
            friendly = d.get("FriendlyName", "")
            product  = d.get("ProductName") or ""
            parsed = extract_vid_pid(iid)
            if not parsed: continue
            vid, pid = parsed
            if (vid, pid) in seen: continue
            seen.add((vid, pid))

            # Priority: USB parent name > BusReportedDeviceDesc > FriendlyName
            name = usb_names.get((vid, pid)) or product or friendly
            if not name or name.lower() in generic:
                name = friendly
            out.append((f"{name} (VID={vid} PID={pid})", vid, pid))
        return out
    except:
        return []

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PhoenixRC Launcher")
        self.resizable(False, False)

        # Find game exe relative to launcher location
        base = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).parent
        self.exe_path = find_patch_target(base)

        self.controllers = []

        tk.Label(self, text="Controller:").grid(row=0, column=0, padx=10, pady=(15,5), sticky="w")
        self.ctrl_var = tk.StringVar()
        self.combo = ttk.Combobox(self, textvariable=self.ctrl_var, state="readonly", width=45)
        self.combo.grid(row=0, column=1, padx=(0,10), pady=(15,5))

        tk.Button(self, text="↺", command=self._refresh, width=3).grid(
            row=0, column=2, padx=(0,10), pady=(15,5))

        self.status = tk.Label(self, text="", fg="gray")
        self.status.grid(row=1, column=0, columnspan=3, padx=10, pady=(0,5))

        self.btn = tk.Button(self, text="Launch PhoenixRC", command=self._launch, width=20)
        self.btn.grid(row=2, column=0, columnspan=3, pady=(0,15))

        self.geometry("480x130")
        self._refresh()

    def _refresh(self):
        self.status.config(text="Scanning controllers...")
        def scan():
            self.controllers = get_controllers()
            names = [c[0] for c in self.controllers]
            self.combo["values"] = names
            if names:
                self.combo.current(0)
                self.after(0, lambda: self.status.config(text=""))
            else:
                self.after(0, lambda: self.status.config(text="No controllers found."))
        threading.Thread(target=scan, daemon=True).start()

    def _launch(self):
        idx = self.combo.current()
        if idx < 0 or idx >= len(self.controllers):
            messagebox.showerror("Error", "Please select a controller.")
            return
        if not self.exe_path.exists():
            messagebox.showerror("Error", f"Simulator.exe not found.\nExpected: {self.exe_path}")
            return
        _, vid, pid = self.controllers[idx]
        self.btn.config(state="disabled")
        self.status.config(text="Patching...")
        def go():
            try:
                ok, msg = patch_exe(self.exe_path, vid, pid)
            except PermissionError:
                ok, msg = False, (
                    f"Cannot modify {self.exe_path.name}. "
                    "Close PhoenixRC and try again."
                )
            except OSError as exc:
                ok, msg = False, f"Cannot modify {self.exe_path.name}: {exc}"
            if not ok:
                self.after(0, lambda: messagebox.showerror("Patch failed", msg))
                self.after(0, lambda: self.btn.config(state="normal"))
                self.after(0, lambda: self.status.config(text="Patch failed."))
                return
            self.after(0, lambda: self.status.config(text="Launching..."))
            subprocess.Popen([str(self.exe_path)], cwd=str(self.exe_path.parent))
            self.after(1000, self.destroy)
        threading.Thread(target=go, daemon=True).start()

if __name__ == "__main__":
    App().mainloop()
