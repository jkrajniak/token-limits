"""Build TokenLimits.app via PyInstaller and package a drag-to-Applications .dmg."""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_NAME = "TokenLimits"
BUNDLE_ID = "com.token-limits.app"


def read_project_version() -> str:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return str(data["project"]["version"])


def current_arch() -> str:
    machine = platform.machine().lower()
    if machine in ("arm64", "aarch64"):
        return "arm64"
    return "x86_64"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_icon(icon_path: Path) -> Path:
    if not icon_path.is_file():
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "generate_icon.py"), str(icon_path)],
            check=True,
            cwd=ROOT,
        )
    return icon_path


def patch_info_plist(app_bundle: Path, *, version: str) -> None:
    plist_path = app_bundle / "Contents" / "Info.plist"
    with plist_path.open("rb") as fh:
        plist = plistlib.load(fh)

    plist["CFBundleName"] = APP_NAME
    plist["CFBundleDisplayName"] = APP_NAME
    plist["CFBundleIdentifier"] = BUNDLE_ID
    plist["CFBundleShortVersionString"] = version
    plist["CFBundleVersion"] = version
    plist["LSUIElement"] = True
    plist["NSHighResolutionCapable"] = True
    plist["LSMinimumSystemVersion"] = "13.0"

    with plist_path.open("wb") as fh:
        plistlib.dump(plist, fh, fmt=plistlib.FMT_XML)


def codesign_app(app_bundle: Path) -> None:
    identity = os.environ.get("APPLE_SIGNING_IDENTITY", "").strip()
    if identity:
        cmd = [
            "/usr/bin/codesign",
            "--force",
            "--deep",
            "--options",
            "runtime",
            "--timestamp",
            "--sign",
            identity,
            str(app_bundle),
        ]
    else:
        cmd = [
            "/usr/bin/codesign",
            "--force",
            "--deep",
            "--sign",
            "-",
            str(app_bundle),
        ]
    subprocess.run(cmd, check=True)


def create_dmg(app_bundle: Path, dmg_path: Path) -> Path:
    dmg_path.parent.mkdir(parents=True, exist_ok=True)
    if dmg_path.exists():
        dmg_path.unlink()

    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "dmg-stage"
        stage.mkdir()
        staged_app = stage / app_bundle.name
        shutil.copytree(app_bundle, staged_app, symlinks=True)
        (stage / "Applications").symlink_to("/Applications")

        subprocess.run(
            [
                "/usr/bin/hdiutil",
                "create",
                "-volname",
                APP_NAME,
                "-srcfolder",
                str(stage),
                "-ov",
                "-format",
                "UDZO",
                "-imagekey",
                "zlib-level=9",
                str(dmg_path),
            ],
            check=True,
        )
    return dmg_path


def build(
    *,
    version: str,
    arch: str,
    dist_dir: Path,
    skip_dmg: bool = False,
) -> tuple[Path, Path | None]:
    icon_path = ensure_icon(ROOT / "packaging" / f"{APP_NAME}.icns")
    build_dir = ROOT / "build" / "pyinstaller"
    spec_dir = ROOT / "build" / "spec"
    build_dir.mkdir(parents=True, exist_ok=True)
    spec_dir.mkdir(parents=True, exist_ok=True)

    pyinstaller_cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onedir",
        "--name",
        APP_NAME,
        "--icon",
        str(icon_path),
        "--osx-bundle-identifier",
        BUNDLE_ID,
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(build_dir),
        "--specpath",
        str(spec_dir),
        "--collect-submodules",
        "token_limits",
        "--hidden-import",
        "AppKit",
        "--hidden-import",
        "Foundation",
        "--hidden-import",
        "objc",
        str(ROOT / "packaging" / "entry.py"),
    ]
    subprocess.run(pyinstaller_cmd, check=True, cwd=ROOT)

    app_bundle = dist_dir / f"{APP_NAME}.app"
    if not app_bundle.is_dir():
        raise FileNotFoundError(f"Expected {app_bundle} to be created")

    patch_info_plist(app_bundle, version=version)
    codesign_app(app_bundle)

    if skip_dmg:
        return app_bundle, None

    dmg_path = dist_dir / f"{APP_NAME}-{version}-{arch}.dmg"
    create_dmg(app_bundle, dmg_path)
    digest = sha256_file(dmg_path)
    print(f"Built {dmg_path} (sha256: {digest})")
    return app_bundle, dmg_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Build TokenLimits.app and macOS .dmg")
    parser.add_argument("--version", default=read_project_version())
    parser.add_argument("--arch", default=current_arch())
    parser.add_argument("--dist-dir", type=Path, default=ROOT / "dist")
    parser.add_argument("--skip-dmg", action="store_true")
    args = parser.parse_args()

    build(
        version=args.version.lstrip("v"),
        arch=args.arch,
        dist_dir=args.dist_dir,
        skip_dmg=args.skip_dmg,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
