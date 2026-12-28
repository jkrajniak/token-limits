cask "token-limits" do
  arch arm: "arm64", intel: "x86_64"

  version "0.1.0"
  sha256 arm:   "REPLACE_WITH_ARM64_SHA256",
         intel: "REPLACE_WITH_X86_64_SHA256"

  url "https://github.com/jkrajniak/token-limits/releases/download/v#{version}/TokenLimits-#{version}-#{arch}.dmg",
      verified: "github.com/jkrajniak/token-limits/"
  name "TokenLimits"
  desc "Menu bar ring gauges for AI usage limits (Claude, Antigravity, Cursor, OpenAI)"
  homepage "https://github.com/jkrajniak/token-limits"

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
