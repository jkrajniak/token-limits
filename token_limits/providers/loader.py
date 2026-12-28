"""Opt-in loader for user-supplied providers in ~/.config/token-limits/providers/."""

from __future__ import annotations

import importlib.util
import inspect
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from token_limits.providers.base import Provider


@dataclass(frozen=True)
class UserProviderLoadError:
    """Represents a user provider entry that failed to load."""

    entry: str
    reason: str


def _resolve_provider_file(entry: str, directory: Path) -> Path:
    cleaned = entry.strip()
    if not cleaned:
        raise ValueError("Empty provider filename")
    if "/" in cleaned or "\\" in cleaned or ".." in cleaned:
        raise ValueError("Provider name must be a plain filename inside the providers directory")
    filename = cleaned if cleaned.endswith(".py") else f"{cleaned}.py"
    candidate = (directory / filename).resolve()
    base = directory.resolve()
    if candidate.parent != base:
        raise ValueError("Provider file escapes the providers directory")
    return candidate


def _extract_provider(module) -> Provider:
    explicit = getattr(module, "PROVIDER", None)
    if isinstance(explicit, Provider):
        return explicit

    factory = getattr(module, "create_provider", None)
    if callable(factory):
        instance = factory()
        if isinstance(instance, Provider):
            return instance
        raise TypeError("create_provider() must return a Provider instance")

    subclasses: list[type[Provider]] = []
    for _, obj in inspect.getmembers(module, inspect.isclass):
        if (
            issubclass(obj, Provider)
            and obj is not Provider
            and obj.__module__ == module.__name__
            and not inspect.isabstract(obj)
        ):
            subclasses.append(obj)

    if len(subclasses) == 1:
        return subclasses[0]()
    if len(subclasses) > 1:
        raise ValueError(
            "Multiple Provider subclasses found; expose PROVIDER or create_provider()"
        )
    raise ValueError("No Provider subclass, PROVIDER instance, or create_provider() found")


def load_user_providers(
    entries: Sequence[str],
    directory: Path,
    *,
    existing_ids: set[str] | None = None,
) -> tuple[list[Provider], list[UserProviderLoadError]]:
    """Load ONLY the user provider files explicitly named in `entries`.

    Files present in `directory` that are not listed in `entries` are never
    imported or executed.
    """
    loaded: list[Provider] = []
    errors: list[UserProviderLoadError] = []
    seen_ids = set(existing_ids or ())

    for entry in entries:
        try:
            path = _resolve_provider_file(entry, directory)
        except ValueError as exc:
            errors.append(UserProviderLoadError(entry=entry, reason=str(exc)))
            continue

        if not path.is_file():
            errors.append(
                UserProviderLoadError(
                    entry=entry,
                    reason=f"File not found: {path.name}",
                )
            )
            continue

        module_name = f"token_limits_user_provider_{path.stem}"
        try:
            spec = importlib.util.spec_from_file_location(module_name, path)
            if spec is None or spec.loader is None:
                raise ImportError(f"Could not create module spec for {path.name}")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            provider = _extract_provider(module)
            if not getattr(provider, "id", "").strip():
                raise ValueError("Provider must define a non-empty `id`")
            if not getattr(provider, "name", "").strip():
                raise ValueError("Provider must define a non-empty `name`")
            if not getattr(provider, "mark", "").strip():
                raise ValueError("Provider must define a non-empty `mark`")
            if provider.id in seen_ids:
                raise ValueError(f"Duplicate provider id `{provider.id}`")
        except Exception as exc:  # noqa: BLE001
            errors.append(
                UserProviderLoadError(
                    entry=entry,
                    reason=f"{type(exc).__name__}: {exc}",
                )
            )
            continue

        seen_ids.add(provider.id)
        loaded.append(provider)

    return loaded, errors
