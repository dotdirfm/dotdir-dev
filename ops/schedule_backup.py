import plistlib, subprocess, os
from pathlib import Path

base = Path.home() / "Library/Application Support/DotDir Backups"
label = "dev.dotdir.registry-backup"
path = Path.home() / "Library/LaunchAgents" / f"{label}.plist"
path.parent.mkdir(parents=True, exist_ok=True)
path.write_bytes(
    plistlib.dumps(
        dict(
            Label=label,
            ProgramArguments=["/bin/bash", str(base / "backup.sh")],
            RunAtLoad=True,
            StartCalendarInterval=dict(Hour=10, Minute=15),
            StandardErrorPath=str(base / "backup.log"),
        )
    )
)
subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", path], check=True)
