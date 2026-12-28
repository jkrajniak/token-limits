import plistlib
from pathlib import Path

from token_limits.launch_agent import (
    LAUNCH_AGENT_LABEL,
    is_start_at_login_enabled,
    set_start_at_login,
)


def test_launch_agent_toggle_writes_and_removes_plist(tmp_path: Path) -> None:
    plist_path = tmp_path / f"{LAUNCH_AGENT_LABEL}.plist"
    assert is_start_at_login_enabled(plist_path) is False

    assert (
        set_start_at_login(
            True,
            plist_path=plist_path,
            program_arguments=["/opt/bin/token-limits"],
        )
        is True
    )
    assert is_start_at_login_enabled(plist_path) is True

    with plist_path.open("rb") as fh:
        data = plistlib.load(fh)
    assert data["Label"] == LAUNCH_AGENT_LABEL
    assert data["ProgramArguments"] == ["/opt/bin/token-limits"]
    assert data["RunAtLoad"] is True
    assert data["KeepAlive"] is False
    assert "PATH" in data["EnvironmentVariables"]

    assert set_start_at_login(False, plist_path=plist_path) is False
    assert is_start_at_login_enabled(plist_path) is False
    assert not plist_path.exists()
