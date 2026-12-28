"""TOML configuration loading, first-launch detection, and comment-preserving saves."""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import tomlkit
from tomlkit.exceptions import TOMLKitError

from token_limits.providers.base import Provider
from token_limits.scheduler import DEFAULT_REFRESH_INTERVAL, MIN_REFRESH_INTERVAL

DEFAULT_CONFIG_DIR = Path.home() / ".config" / "token-limits"
DEFAULT_CONFIG_PATH = DEFAULT_CONFIG_DIR / "config.toml"
DEFAULT_USER_PROVIDERS_DIR = DEFAULT_CONFIG_DIR / "providers"


def default_config_path() -> Path:
    env_path = os.environ.get("TOKEN_LIMITS_CONFIG")
    if env_path:
        return Path(env_path).expanduser()
    return DEFAULT_CONFIG_PATH


def default_user_providers_dir(config_path: Path | None = None) -> Path:
    if config_path is not None:
        return config_path.parent / "providers"
    return default_config_path().parent / "providers"


@dataclass
class AppConfig:
    """User-configurable settings for token-limits."""

    refresh_interval_seconds: int = int(DEFAULT_REFRESH_INTERVAL)
    display_mode: str = "used"  # "used" or "remaining"
    show_percent: bool = False
    warning_threshold: float = 70.0
    critical_threshold: float = 90.0
    enabled_providers: list[str] = field(default_factory=list)
    user_providers: list[str] = field(default_factory=list)
    headline_windows: dict[str, str] = field(default_factory=dict)

    # Runtime-only metadata (never serialized)
    config_path: Path = field(default_factory=default_config_path)
    load_error: str | None = None

    @property
    def remaining_mode(self) -> bool:
        return self.display_mode == "remaining"

    def normalized(self) -> AppConfig:
        self.refresh_interval_seconds = max(
            int(MIN_REFRESH_INTERVAL),
            int(self.refresh_interval_seconds),
        )
        if self.display_mode not in ("used", "remaining"):
            self.display_mode = "used"
        self.warning_threshold = max(0.0, min(100.0, float(self.warning_threshold)))
        self.critical_threshold = max(
            self.warning_threshold,
            min(100.0, float(self.critical_threshold)),
        )
        self.enabled_providers = [
            str(p).strip() for p in self.enabled_providers if str(p).strip()
        ]
        self.user_providers = [
            str(p).strip() for p in self.user_providers if str(p).strip()
        ]
        self.headline_windows = {
            str(k).strip(): str(v).strip()
            for k, v in self.headline_windows.items()
            if str(k).strip() and str(v).strip()
        }
        return self


def _build_default_document(config: AppConfig) -> tomlkit.TOMLDocument:
    doc = tomlkit.document()
    doc.add(tomlkit.comment("TokenLimits configuration"))
    doc.add(tomlkit.comment("Settings changed from the menu preserve your comments."))
    doc.add(tomlkit.nl())

    doc.add(tomlkit.comment("Refresh interval in seconds (minimum 60, default 300)."))
    doc.add("refresh_interval_seconds", int(config.refresh_interval_seconds))
    doc.add(tomlkit.nl())

    doc.add(tomlkit.comment('Percentage display mode: "used" or "remaining".'))
    doc.add("display_mode", config.display_mode)
    doc.add(tomlkit.nl())

    doc.add(tomlkit.comment("Show percentage text next to each ring in the menu bar."))
    doc.add("show_percent", bool(config.show_percent))
    doc.add(tomlkit.nl())

    doc.add(tomlkit.comment("Warning and critical levels (always measured by % used)."))
    doc.add("warning_threshold", config.warning_threshold)
    doc.add("critical_threshold", config.critical_threshold)
    doc.add(tomlkit.nl())

    doc.add(tomlkit.comment("Enabled providers (auto-detected on first launch)."))
    enabled_arr = tomlkit.array()
    for pid in config.enabled_providers:
        enabled_arr.append(pid)
    doc.add("enabled_providers", enabled_arr)
    doc.add(tomlkit.nl())

    doc.add(
        tomlkit.comment(
            "Opt-in user provider scripts in ~/.config/token-limits/providers/."
        )
    )
    doc.add(
        tomlkit.comment(
            "Files there are only executed when listed here (e.g. \"custom.py\")."
        )
    )
    user_arr = tomlkit.array()
    for name in config.user_providers:
        user_arr.append(name)
    doc.add("user_providers", user_arr)
    doc.add(tomlkit.nl())

    doc.add(tomlkit.comment("Optional headline window per provider (window id or label)."))
    hw = tomlkit.table()
    hw.add(tomlkit.comment('Example: claude = "five_hour"'))
    for k, v in config.headline_windows.items():
        hw.add(k, v)
    doc.add("headline_windows", hw)
    return doc


def _detect_provider_ids(providers: Sequence[Provider]) -> list[str]:
    detected: list[str] = []
    for provider in providers:
        try:
            if provider.detect():
                detected.append(provider.id)
        except Exception:  # noqa: BLE001
            continue
    return detected


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(content, encoding="utf-8")
    tmp_path.replace(path)


def load_config(
    providers: Sequence[Provider],
    *,
    path: Path | None = None,
) -> AppConfig:
    """Load config from TOML, creating a commented default file on first launch.

    If the existing file has a syntax error, returns defaults with `load_error`
    set and never overwrites the invalid file.
    """
    cfg_path = path or default_config_path()

    if not cfg_path.exists():
        detected = _detect_provider_ids(providers)
        cfg = AppConfig(
            enabled_providers=detected,
            config_path=cfg_path,
        ).normalized()
        doc = _build_default_document(cfg)
        try:
            _atomic_write(cfg_path, tomlkit.dumps(doc))
        except OSError as exc:
            cfg.load_error = f"Could not write initial config: {exc.strerror or type(exc).__name__}"
        return cfg

    try:
        raw = cfg_path.read_text(encoding="utf-8")
    except OSError as exc:
        detected = _detect_provider_ids(providers)
        return AppConfig(
            enabled_providers=detected,
            config_path=cfg_path,
            load_error=f"Could not read config: {exc.strerror or type(exc).__name__}",
        ).normalized()

    try:
        doc = tomlkit.parse(raw)
    except TOMLKitError as exc:
        detected = _detect_provider_ids(providers)
        return AppConfig(
            enabled_providers=detected,
            config_path=cfg_path,
            load_error=f"Invalid config.toml: {exc}",
        ).normalized()

    def _get_int(key: str, default: int) -> int:
        val = doc.get(key, default)
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            return default
        return int(val)

    def _get_float(key: str, default: float) -> float:
        val = doc.get(key, default)
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            return default
        return float(val)

    def _get_bool(key: str, default: bool) -> bool:
        val = doc.get(key, default)
        return bool(val) if isinstance(val, bool) else default

    def _get_str_list(key: str, default: list[str]) -> list[str]:
        val = doc.get(key)
        if isinstance(val, list):
            return [str(x).strip() for x in val if isinstance(x, str) and x.strip()]
        return list(default)

    enabled = _get_str_list("enabled_providers", _detect_provider_ids(providers))
    user_providers = _get_str_list("user_providers", [])

    display_mode = doc.get("display_mode", "used")
    if not isinstance(display_mode, str):
        display_mode = "used"

    hw_raw = doc.get("headline_windows")
    headline_windows: dict[str, str] = {}
    if isinstance(hw_raw, dict):
        for k, v in hw_raw.items():
            if isinstance(k, str) and isinstance(v, str):
                headline_windows[k] = v

    return AppConfig(
        refresh_interval_seconds=_get_int("refresh_interval_seconds", int(DEFAULT_REFRESH_INTERVAL)),
        display_mode=display_mode,
        show_percent=_get_bool("show_percent", False),
        warning_threshold=_get_float("warning_threshold", 70.0),
        critical_threshold=_get_float("critical_threshold", 90.0),
        enabled_providers=enabled,
        user_providers=user_providers,
        headline_windows=headline_windows,
        config_path=cfg_path,
        load_error=None,
    ).normalized()


def save_config(config: AppConfig) -> bool:
    """Persist mutable settings while preserving user comments.

    Refuses to overwrite an existing file that cannot be parsed as valid TOML.
    Returns True if saved, False if skipped due to parse/IO error.
    """
    config.normalized()
    cfg_path = config.config_path

    if config.load_error is not None:
        return False

    if cfg_path.exists():
        try:
            raw = cfg_path.read_text(encoding="utf-8")
            doc = tomlkit.parse(raw)
        except (OSError, TOMLKitError) as exc:
            config.load_error = f"Invalid config.toml (not overwritten): {exc}"
            return False
    else:
        doc = _build_default_document(config)

    doc["refresh_interval_seconds"] = int(config.refresh_interval_seconds)
    doc["display_mode"] = config.display_mode
    doc["show_percent"] = bool(config.show_percent)
    doc["warning_threshold"] = config.warning_threshold
    doc["critical_threshold"] = config.critical_threshold

    enabled_arr = tomlkit.array()
    for pid in config.enabled_providers:
        enabled_arr.append(pid)
    doc["enabled_providers"] = enabled_arr

    user_arr = tomlkit.array()
    for name in config.user_providers:
        user_arr.append(name)
    doc["user_providers"] = user_arr

    if config.headline_windows or "headline_windows" in doc:
        hw = doc.get("headline_windows")
        if not isinstance(hw, dict):
            hw = tomlkit.table()
            doc["headline_windows"] = hw
        for key in list(hw.keys()):
            if key not in config.headline_windows:
                del hw[key]
        for k, v in config.headline_windows.items():
            hw[k] = v

    try:
        _atomic_write(cfg_path, tomlkit.dumps(doc))
    except OSError:
        return False
    return True
