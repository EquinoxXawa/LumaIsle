# LumaIsle repository notes

- Repository: https://github.com/EquinoxXawa/LumaIsle (public)
- Author: EquinoxX
- Default branch: `main`

## Release policy

Whenever LumaIsle code changes and the task calls for publishing an update:

1. Run `packaging/release.py` from the project virtual environment:
   `.\.venv\Scripts\python.exe .\packaging\release.py`
   - It automatically increases the patch version from the latest GitHub Release (or accepts `--version X.Y.Z`).
2. Build the custom PySide6 liquid-glass installer (the standard Inno installer is only an internal payload).
3. Upload **only one release asset** named:
   `LumaIsle-<version>-windows-x64.exe`
4. Do **not** upload a separate standard Inno installer, any old `LumaIsle-Setup-Custom-*` file, or `SHA256SUMS.txt` as release assets.
5. The script commits version changes, pushes `main`, creates/pushes tag `v<version>`, creates the GitHub Release, uploads the single asset, and publishes it.
6. Release notes must directly state what changed since the previous release (the script generates bullets from `git log v<previous>..HEAD`). **All commit subjects used in GitHub updates, release notes and release titles must be written in clear, specific Chinese**; the release script rejects non-Chinese commit subjects. Do not replace release notes with a generic feature list or marketing copy.

## Other rules

- Keep `README.md` release/download instructions in sync with the single-asset policy.
- Never commit `config.json`, `.credentials.yaml`, `data/` (private data), `dist/`, `build/`, or API tokens.
- Keep `README.md` / `docs/UI.md` screenshots clean: show only LumaIsle, no desktop/other apps or personal content.
- Config files and user secrets stay untracked; use credential references for integrations.
