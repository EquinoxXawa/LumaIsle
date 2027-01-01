"""Build final LumaIsle icon assets from A2 (Aurora), E2 (Tide) and B (Sunrise)."""
import struct
import sys
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from tide_round2 import sample  # noqa: E402
from tide_studies import icon  # noqa: E402


def png_bytes(img: QtGui.QImage) -> bytes:
    buf = QtCore.QBuffer()
    buf.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def build_ico(sizes, out_path: Path, design):
    frames = []
    for s in sizes:
        img = sample(design, s)
        frames.append((s, png_bytes(img)))
    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    entries = []
    for s, data in frames:
        w = 0 if s >= 256 else s
        entries.append(struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32, len(data), offset))
        offset += len(data)
    out_path.write_bytes(header + b"".join(entries) + b"".join(d for _, d in frames))


def main():
    app = QtWidgets.QApplication(sys.argv)
    ico = ROOT / "lumaisle.ico"
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    build_ico(sizes, ico, 1)
    build_ico(sizes, ROOT / "lumaisle_tray.ico", 3)
    icon(1, 256).save(str(ROOT / "sunrise.png"))
    for s in (16, 24, 32, 48, 64, 128, 256, 512, 1024):
        sample(1, s).save(str(ROOT / f"lumaisle_{s}.png"))
    print("ICON_ASSETS_OK", ico, ico.stat().st_size)


if __name__ == "__main__":
    main()
