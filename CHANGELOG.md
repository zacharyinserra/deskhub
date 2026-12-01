# Changelog

What changed in each release of the companion and firmware. The Release workflow
uses a version's section as its GitHub release notes; a version with no section
gets notes generated from the commits instead.

Add entries under **Unreleased** as changes land. When releasing, rename it to the
new version and date (`## [0.2.0] - 2026-12-15`) and start a fresh Unreleased above it.
Group bullets under Added, Changed, Fixed or Removed, written for people using the hub.

## [Unreleased]

## [0.1.0] - 2026-11-30

First release.

### Added

- Windows installer (`DeskHub-0.1.0-setup.exe`): installs for your user without an admin prompt, adds Start menu entries and can start the companion with Windows. Settings live in `%APPDATA%\DeskHub` and are kept if you uninstall.
- Portable zip (`DeskHub-0.1.0-portable.zip`): unzip anywhere and run `deskhub.exe --tray`. Settings stay in that folder.
- `deskhub-cli.exe` runs the setup, settings page, calendars, printers, games and start-with-Windows tools without Python installed.
- Pages: Home, PC stats with an Internet view, AI (Claude Code and Codex limits), Calendar, Weather, Media (with Plex and Jellyfin), Shortcuts, 3D printer, Games, Timer and GitHub.
- Waiting alerts when a Claude Code session needs a permission or a reply.
- Settings page in the browser for Home layout, pages, shortcuts, calendars, printers, games, night mode and firmware.
- Firmware updates over Wi-Fi that install only after you tap the board.

### Notes

- Building and flashing firmware still needs this repo and ESP-IDF; the release builds show the board's firmware settings as unavailable.
