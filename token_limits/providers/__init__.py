"""Usage limit providers."""

from token_limits.providers.antigravity import AntigravityProvider
from token_limits.providers.base import Provider
from token_limits.providers.claude import ClaudeProvider
from token_limits.providers.cursor import CursorProvider
from token_limits.providers.openai import OpenAIProvider


def builtin_providers() -> list[Provider]:
    """Return instances of all built-in providers in display order."""
    return [
        ClaudeProvider(),
        AntigravityProvider(),
        CursorProvider(),
        OpenAIProvider(),
    ]


__all__ = [
    "AntigravityProvider",
    "ClaudeProvider",
    "CursorProvider",
    "OpenAIProvider",
    "Provider",
    "builtin_providers",
]
