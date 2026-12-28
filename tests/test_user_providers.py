from pathlib import Path

from token_limits.providers.loader import load_user_providers


def test_loads_valid_user_provider_and_ignores_unlisted_files(tmp_path: Path) -> None:
    marker = tmp_path / "unlisted_ran.txt"
    (tmp_path / "unlisted.py").write_text(
        f'from pathlib import Path\nPath("{marker}").write_text("executed")\n',
        encoding="utf-8",
    )

    (tmp_path / "my_custom.py").write_text(
        """
from token_limits.model import Snapshot, Window
from token_limits.providers.base import Provider


class CustomProvider(Provider):
    id = "custom"
    name = "Custom AI"
    mark = "X"

    def detect(self) -> bool:
        return True

    def fetch(self) -> Snapshot:
        return Snapshot(provider_id=self.id, windows=(Window("Daily", 42.0),))
""",
        encoding="utf-8",
    )

    loaded, errors = load_user_providers(["my_custom.py"], tmp_path)
    assert errors == []
    assert len(loaded) == 1
    assert loaded[0].id == "custom"
    assert loaded[0].name == "Custom AI"
    assert loaded[0].mark == "X"
    snap = loaded[0].fetch()
    assert snap.windows[0].used_percent == 42.0
    # Unlisted file MUST NOT have executed
    assert not marker.exists()


def test_broken_and_missing_user_providers_reported_without_crashing(tmp_path: Path) -> None:
    (tmp_path / "broken.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")
    (tmp_path / "good.py").write_text(
        """
from token_limits.model import Snapshot
from token_limits.providers.base import Provider


class GoodProvider(Provider):
    id = "good"
    name = "Good"
    mark = "Z"
    def detect(self) -> bool: return True
    def fetch(self) -> Snapshot: return Snapshot(provider_id=self.id)
""",
        encoding="utf-8",
    )

    loaded, errors = load_user_providers(
        ["broken.py", "missing.py", "../escape.py", "good"],
        tmp_path,
        existing_ids={"claude"},
    )
    assert [p.id for p in loaded] == ["good"]
    assert len(errors) == 3
    assert errors[0].entry == "broken.py"
    assert "RuntimeError" in errors[0].reason
    assert errors[1].entry == "missing.py"
    assert "not found" in errors[1].reason.lower()
    assert errors[2].entry == "../escape.py"
