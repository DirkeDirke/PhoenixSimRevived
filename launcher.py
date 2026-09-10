import sys, os, re, shutil, struct, subprocess, json, threading, tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path

PATCH_STRING_FIND  = b"vid_1781&pid_0898"
PATCH_VID_FIND     = bytes([0x3D, 0x81, 0x17, 0x00, 0x00])
PATCH_PID_FIND     = bytes([0x3D, 0x98, 0x08, 0x00, 0x00])
PATCH_AUTH_FIND    = bytes([0x3B, 0xC8, 0x75, 0x27])
PATCH_AUTH_REPLACE = bytes([0x3B, 0xC8, 0x90, 0x90])

def find_all(data, pattern):
    offsets, start = [], 0
    while True:
        idx = data.find(pattern, start)
        if idx == -1: break
        offsets.append(idx)
        start = idx + 1
    return offsets

def patch_exe(exe_path, vid, pid):
    vid, pid = vid.lower(), pid.lower()
    vid_int, pid_int = int(vid, 16), int(pid, 16)
    new_string  = f"vid_{vid}&pid_{pid}".encode("ascii")
    new_vid_cmp = bytes([0x3D]) + struct.pack("<I", vid_int)
    new_pid_cmp = bytes([0x3D]) + struct.pack("<I", pid_int)
    if len(new_string) != len(PATCH_STRING_FIND):
        return False, "VID/PID must each be exactly 4 hex characters."
    backup = exe_path.with_suffix(".exe.bak")
    if not backup.exists():
        shutil.copy2(exe_path, backup)
    data = bytearray(backup.read_bytes())
    for find, replace, name in [
        (PATCH_STRING_FIND, new_string,        "VID/PID string"),
        (PATCH_VID_FIND,    new_vid_cmp,       "VID integer"),
        (PATCH_PID_FIND,    new_pid_cmp,       "PID integer"),
        (PATCH_AUTH_FIND,   PATCH_AUTH_REPLACE, "Auth bypass"),
    ]:
        offsets = find_all(data, find)
        if not offsets:
            return False, f"Pattern not found: '{name}'. Wrong EXE version?"
        for off in offsets:
            data[off:off + len(replace)] = replace
    exe_path.write_bytes(data)
    return True, "OK"

def get_controllers():
    try:
        # Get ALL HID devices plus their BusReportedDeviceDesc
        # Buffer size increased as safeguard against PowerShell wrapping and breaking JSON parsing
        # Encoding enforced to prevent special characters in e g vendor names breaking the parsing
        cmd = ('powershell -NoProfile -Command "'
               "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
               "$OutputEncoding = [System.Text.Encoding]::UTF8; "
               "try { $Host.UI.RawUI.BufferSize = New-Object Management.Automation.Host.Size(8192,50) } catch {}; "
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
        r = subprocess.run(cmd, capture_output=True, shell=True, timeout=100)
        stdout = r.stdout.decode('utf-8-sig')
        devices = json.loads(stdout or "[]")
        if isinstance(devices, dict): devices = [devices]

        # Build a VID/PID -> real name lookup from USB\ parent entries
        # These reliably have the actual product name (e.g. "SPEKTRUM DXS")
        usb_names = {}
        for d in devices:
            iid     = d.get("InstanceId", "")
            product = d.get("ProductName") or ""
            if iid.startswith("USB\\") and product:
                m = re.search(r"VID_([0-9A-Fa-f]{4})&PID_([0-9A-Fa-f]{4})", iid)
                if m:
                    key = (m.group(1).upper(), m.group(2).upper())
                    usb_names[key] = product

        # Now build the controller list from HID\ game controller entries
        seen, out = set(), []
        generic = {"hid-compliant game controller", "usb input device",
                   "hid-compliant device", "hid-compliant vendor-defined device"}
        for d in devices:
            iid      = d.get("InstanceId", "")
            friendly = d.get("FriendlyName", "")
            product  = d.get("ProductName") or ""
            m = re.search(r"VID_([0-9A-Fa-f]{4})&PID_([0-9A-Fa-f]{4})", iid)
            if not m: continue
            vid, pid = m.group(1).upper(), m.group(2).upper()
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
        self.exe_path = base / "Simulator.exe"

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
        self.status.config(text="Scanning controllers. This might take a while...")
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
            ok, msg = patch_exe(self.exe_path, vid, pid)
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
