"""Visual handoff from setup. Exchange only the logical screen position, never a path or command."""

from __future__ import annotations

import mmap
import os
import re
import struct
import time

from PySide6 import QtCore


def present(island):
    name = os.environ.pop("LUMAISLE_ARRIVAL", "")
    if not re.fullmatch(r"LumaIsleLanding[0-9a-f]{32}", name):
        island.show()
        return
    try:
        slot = mmap.mmap(-1, 32, tagname=name)
        if slot[:4] != b"WAIT":
            slot.close()
            island.show()
            return
    except (ValueError, OSError):
        island.show()
        return
    island.setProperty("setupArrival", True)
    timer = QtCore.QTimer(island, interval=16)
    deadline = time.monotonic() + 2.5

    def check():
        if slot[:4] == b"WAIT":
            target = island.body.center().toPoint() + island._win_origin
            slot[4:12] = struct.pack("<ii", target.x(), target.y())
            slot[:4] = b"HERE"
        if slot[:4] != b"LAND" and time.monotonic() < deadline and not island.isVisible():
            return
        timer.stop()
        island.setProperty("setupArrival", False)
        island.show()
        # Enter mid-intro: the little face has already opened its eyes in setup.
        if island.presence.active:
            island.presence.animation.setCurrentTime(400)
        from ..core.config import cfg

        if cfg.first_install:
            island.presence.guide_after_intro()
        slot[:4] = b"SEEN"
        slot.close()
        timer.deleteLater()

    timer.timeout.connect(check)
    timer.start()
