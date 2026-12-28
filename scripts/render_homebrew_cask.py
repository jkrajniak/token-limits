"""Render a Homebrew Cask formula for a specific TokenLimits release."""

from __future__ import annotations

import argparse
from pathlib import Path

TEMPLATE = '''cask "token-limits" do
  arch arm: "arm64", intel: "x86_64"

  version "{version}"
  sha256 arm:   "{arm64_sha}",
         intel: "{x86_64_sha}"

  url "https://github.com/{repo}/releases/download/v#{{version}}/TokenLimits-#{{version}}-#{{arch}}.dmg",
      verified: "github.com/{repo}/"
  name "TokenLimits"
  desc "Menu bar ring gauges for AI usage limits (Claude, Antigravity, Cursor, OpenAI)"
  homepage "https://github.com/{repo}"

  depends_on macos: ">= :ventura"

  app "TokenLimits.app"

  uninstall launchctl: "com.token-limits.app",
            quit:      "com.token-limits.app"

  zap trash: [
    "~/.config/token-limits",
    "~/Library/LaunchAgents/com.token-limits.app.plist",
  ]

  caveats <<~EOS
    TokenLimits reads existing logins from Claude Code, Cursor, Codex, and the agy CLI
    in read-only mode. macOS may prompt you to allow Keychain access for Claude or Cursor.

    If this release is ad-hoc signed (not notarized with an Apple Developer ID), run:
      xattr -cr /Applications/TokenLimits.app
  EOS
end
'''


def main() -> int:
    parser = argparse.ArgumentParser(description="Render Homebrew Cask for TokenLimits")
    parser.add_argument("--repo", required=True, help="GitHub repository (owner/repo)")
    parser.add_argument("--version", required=True, help="Release version without leading v")
    parser.add_argument("--arm64-sha", required=True, help="SHA256 of arm64 .dmg")
    parser.add_argument("--x86_64-sha", required=True, help="SHA256 of x86_64 .dmg")
    parser.add_argument("--output", type=Path, required=True, help="Destination .rb path")
    args = parser.parse_args()

    content = TEMPLATE.format(
        repo=args.repo.strip(),
        version=args.version.lstrip("v"),
        arm64_sha=args.arm64_sha.strip(),
        x86_64_sha=args.x86_64_sha.strip(),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(content, encoding="utf-8")
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
