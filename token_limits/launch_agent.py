"""macOS LaunchAgent management for Start at Login."""

from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

LAUNCH_AGENT_LABEL = "com.token-limits.app"
DEFAULT_LAUNCH_AGENT_PATH = (
    Path.home() / "Library" / "LaunchAgents" / f"{LAUNCH_AGENT_LABEL}.plist"
)


def resolve_program_arguments() -> list[str]:
    """Resolve the command that launchd should run at login."""
    # Bundled macOS .app (PyInstaller) runs its own frozen executable directly.
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable).resolve())]

    installed = shutil.which("token-limits")
    if installed:
        return [str(Path(installed).resolve())]

    local_bin = Path.home() / ".local" / "bin" / "token-limits"
    if local_bin.is_file() and os.access(local_bin, os.X_OK):
        return [str(local_bin)]

    return [sys.executable, "-m", "token_limits.ui.app"]


def build_launch_agent_plist(
    program_arguments: list[str] | None = None,
    *,
    label: str = LAUNCH_AGENT_LABEL,
) -> dict:
    """Build a LaunchAgent plist dictionary for starting without a terminal window."""
    args = program_arguments or resolve_program_arguments()
    home = str(Path.home())
    env_path = f"{home}/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
    return {
        "Label": label,
        "ProgramArguments": args,
        "RunAtLoad": True,
        "KeepAlive": False,
        "ProcessType": "Interactive",
        "EnvironmentVariables": {
            "PATH": env_path,
        },
    }


def is_start_at_login_enabled(plist_path: Path | None = None) -> bool:
    path = plist_path or DEFAULT_LAUNCH_AGENT_PATH
    return path.is_file()


def set_start_at_login(
    enabled: bool,
    *,
    plist_path: Path | None = None,
    program_arguments: list[str] | None = None,
) -> bool:
    """Enable or disable the LaunchAgent plist. Returns the new enabled state."""
    path = plist_path or DEFAULT_LAUNCH_AGENT_PATH
    if enabled:
        path.parent.mkdir(parents=True, exist_ok=True)
        plist_data = build_launch_agent_plist(program_arguments)
        tmp = path.with_suffix(".plist.tmp")
        with tmp.open("wb") as fh:
            plistlib.dump(plist_data, fh, fmt=plistlib.FMT_XML)
        tmp.replace(path)
        return True

    if path.exists():
        try:
            uid = os.getuid()
            subprocess.run(
                ["/bin/launchctl", "bootout", f"gui/{uid}", str(path)],
                capture_output=True,
                timeout=3.0,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass
        path.unlink(missing_ok=True)
    return False
