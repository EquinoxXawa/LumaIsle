"""Build final LumaIsle icon assets from concept A (Liquid Wave)."""
import struct
import sys
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from make_icon_drafts import concept_a, render_icon  # noqa: E402


def png_bytes(img: QtGui.QImage) -> bytes:
    buf = QtCore.QBuffer()
    buf.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def build_ico(sizes, out_path: Path):
    frames = []
    for s in sizes:
        img = render_icon(concept_a, s)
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
    build_ico(sizes, ico)
    for s in (16, 24, 32, 48, 64, 128, 256, 512, 1024):
        render_icon(concept_a, s).save(str(ROOT / f"lumaisle_{s}.png"))
    print("ICON_ASSETS_OK", ico, ico.stat().st_size)


if __name__ == "__main__":
    main()
