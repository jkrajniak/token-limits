from pathlib import Path

from token_limits.config import load_config, save_config
from token_limits.model import Snapshot
from token_limits.providers.base import Provider


class _StubProvider(Provider):
    def __init__(self, pid: str, detected: bool) -> None:
        self.id = pid
        self.name = pid.title()
        self.mark = pid[0].upper()
        self._detected = detected

    def detect(self) -> bool:
        return self._detected

    def fetch(self) -> Snapshot:
        return Snapshot(provider_id=self.id)


def test_first_launch_detects_and_writes_commented_config(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.toml"
    providers = [
        _StubProvider("claude", True),
        _StubProvider("antigravity", True),
        _StubProvider("openai", False),
    ]
    cfg = load_config(providers, path=cfg_path)
    assert cfg.load_error is None
    assert cfg.enabled_providers == ["claude", "antigravity"]
    assert cfg.display_mode == "used"
    assert cfg.show_percent is False
    assert cfg.refresh_interval_seconds == 300

    assert cfg_path.is_file()
    text = cfg_path.read_text(encoding="utf-8")
    assert "# TokenLimits configuration" in text
    assert 'enabled_providers = ["claude", "antigravity"]' in text


def test_save_preserves_user_comments(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text(
        '# My personal header comment\n'
        'refresh_interval_seconds = 180 # custom cadence\n'
        'display_mode = "used"\n'
        'show_percent = false\n'
        'enabled_providers = ["claude", "cursor"]\n'
        '# Keep this note about providers\n'
        'user_providers = []\n',
        encoding="utf-8",
    )

    cfg = load_config([], path=cfg_path)
    assert cfg.refresh_interval_seconds == 180
    assert cfg.enabled_providers == ["claude", "cursor"]

    cfg.show_percent = True
    cfg.display_mode = "remaining"
    cfg.enabled_providers = ["claude"]
    assert save_config(cfg) is True

    updated_text = cfg_path.read_text(encoding="utf-8")
    assert "# My personal header comment" in updated_text
    assert "# custom cadence" in updated_text
    assert "# Keep this note about providers" in updated_text

    reloaded = load_config([], path=cfg_path)
    assert reloaded.show_percent is True
    assert reloaded.display_mode == "remaining"
    assert reloaded.enabled_providers == ["claude"]
    assert reloaded.refresh_interval_seconds == 180


def test_invalid_config_uses_defaults_and_is_never_overwritten(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.toml"
    broken_content = 'enabled_providers = ["claude"\n# oops missing bracket\n'
    cfg_path.write_text(broken_content, encoding="utf-8")

    providers = [_StubProvider("claude", True), _StubProvider("cursor", False)]
    cfg = load_config(providers, path=cfg_path)
    assert cfg.load_error is not None
    assert "Invalid config.toml" in cfg.load_error
    assert cfg.enabled_providers == ["claude"]

    # Attempting to save must NOT overwrite the user's broken file
    cfg.show_percent = True
    assert save_config(cfg) is False
    assert cfg_path.read_text(encoding="utf-8") == broken_content


def test_refresh_interval_clamped_to_minimum_60(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text("refresh_interval_seconds = 15\n", encoding="utf-8")
    cfg = load_config([], path=cfg_path)
    assert cfg.refresh_interval_seconds == 60
