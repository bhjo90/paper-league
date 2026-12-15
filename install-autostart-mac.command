#!/bin/bash
set -eu
cd -- "$(dirname -- "$0")"
exec python3 -B - "$PWD" <<'PY'
"""Install the current user's Paper League LaunchAgent on macOS."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile

if sys.platform != "darwin":
    sys.exit("Run this file on a Mac.")
if sys.version_info < (3, 9):
    sys.exit("Paper League needs Python 3.9 or later.")

root = Path(sys.argv[1]).resolve()
entry = root / "arena.py"
if not entry.is_file():
    sys.exit("arena.py is missing. Wait for the folder to finish syncing, then run this again.")

label = "local.paperleague.arena"
domain = f"gui/{os.getuid()}"
service = f"{domain}/{label}"
agents = Path.home() / "Library" / "LaunchAgents"
agents.mkdir(parents=True, exist_ok=True)
target = agents / f"{label}.plist"
plist = {
    "Label": label,
    # The launcher keeps the app's own Python environment up to date before starting it.
    "ProgramArguments": ["/bin/bash", str(root / "run-mac.command")],
    "RunAtLoad": True,
    # Retry if the synced folder was unavailable when the login session started.
    "KeepAlive": {"SuccessfulExit": False},
    "ThrottleInterval": 30,
}
data = plistlib.dumps(plist)
ctl = "/bin/launchctl"
loaded = subprocess.run([ctl, "print", service], stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL).returncode == 0
changed = not target.is_file() or target.read_bytes() != data
if changed:
    with tempfile.NamedTemporaryFile(dir=agents, delete=False) as f:
        temporary = Path(f.name)
        f.write(data)
    try:
        subprocess.run(["/usr/bin/plutil", "-lint", str(temporary)], check=True)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    if loaded:
        subprocess.run([ctl, "bootout", service], check=True)
        loaded = False
subprocess.run([ctl, "enable", service], check=True)
if not loaded:
    subprocess.run([ctl, "bootstrap", domain, str(target)], check=True)
subprocess.run([ctl, "print", service], stdout=subprocess.DEVNULL, check=True)
print("Registered. Paper League opens by itself from the next login on this Mac.")
try:
    # Share the registration result with the other computers through the synced data folder.
    receipt = root / "data" / "mac-autostart.json"
    receipt.parent.mkdir(exist_ok=True)
    model = subprocess.check_output(["/usr/sbin/sysctl", "-n", "hw.model"], text=True).strip()
    with tempfile.NamedTemporaryFile(dir=receipt.parent, delete=False, mode="w", encoding="utf-8") as f:
        proof = Path(f.name)
        json.dump({"label": label, "model": model, "registered": True,
                   "checkedAt": datetime.now(timezone.utc).isoformat()}, f)
    try:
        os.replace(proof, receipt)
    finally:
        proof.unlink(missing_ok=True)
except (OSError, subprocess.SubprocessError):
    print("Registered, but the receipt could not be written to the data folder.")
PY
