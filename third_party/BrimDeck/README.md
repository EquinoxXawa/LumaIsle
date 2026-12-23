# BrimDeck upstream source (Apache-2.0)

These files are copied verbatim from
https://github.com/MoFeng2223/BrimDeck (branch `main`) for reference while
bringing the system-monitor, clipboard, notices and weather interfaces to
LumaIsle.

Upstream license: Apache License 2.0 — see `LICENSE` in this directory.

The upstream implementation is C#/WPF; LumaIsle is Python/PySide6, so the
files are kept unmodified as the authoritative source of layout, colors,
timing and interaction, and their behavior is ported to the Python UI.

## Mirrored source groups

- `src/BrimDeck/Monitor*.cs`, `src/BrimDeck.Core/*Monitor.cs` — system monitor
- `src/BrimDeck/Clipboard*.cs`, `src/BrimDeck.Core/Clipboard*.cs` — clipboard
- `src/BrimDeck/Notice*.cs`, `src/BrimDeck/MainWindow.Notice*.cs`, `src/BrimDeck.Core/Notices/*.cs` — notices
- `src/BrimDeck/Weather*.cs` — weather
