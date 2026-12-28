import sys

import tomlkit

import token_limits


def test_environment_smoke() -> None:
    assert sys.version_info[:2] == (3, 13)
    assert hasattr(tomlkit, "parse")
    assert token_limits is not None
    if sys.platform == "darwin":
        import AppKit

        assert hasattr(AppKit, "NSStatusBar")
